"""Small Python/Git/Node fixtures only; no Java, Maven, model or repository filters."""
import contextlib
import importlib.util
import json
import os
from pathlib import Path, PurePosixPath, PureWindowsPath
import subprocess
import tarfile
import tempfile
import unittest
from unittest.mock import Mock, patch

MODULE = Path(__file__).resolve().parents[1] / 'snapshot.py'
SPEC = importlib.util.spec_from_file_location('snapshot_context', MODULE)
snapshot = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(snapshot)


class IdentityTests(unittest.TestCase):
    def simulate(self, root, project, identities, directories):
        # Explicit identity mapping, NOT casefold, also models case-sensitive disks.
        def samefile(left, right):
            a, b = identities.get(str(left)), identities.get(str(right))
            return a is not None and a == b

        @contextlib.contextmanager
        def scandir(path):
            entries = []
            for name in directories.get(str(path), []):
                entry = Mock(name='directory-entry')
                entry.name = name
                entry.is_symlink.return_value = False
                entry.is_dir.return_value = True
                entries.append(entry)
            yield iter(entries)

        with patch.object(snapshot.os.path, 'samefile', side_effect=samefile), patch.object(snapshot.os, 'scandir', side_effect=scandir):
            return snapshot.repository_prefix(root, project)

    def test_apfs_root_case_and_nested_case_are_canonicalized(self):
        root = PurePosixPath('/private/tmp/Repo')
        project = PurePosixPath('/PRIVATE/tmp/REPO/module/service')
        identities = {
            str(root): 1, '/PRIVATE/tmp/REPO': 1,
            '/PRIVATE/tmp/REPO/module': 2, '/private/tmp/Repo/Module': 2,
            str(project): 3, '/private/tmp/Repo/Module/Service': 3,
        }
        self.assertEqual(self.simulate(root, project, identities, {
            str(root): ['Unrelated', 'Module'], '/private/tmp/Repo/Module': ['Service'],
        }), 'Module/Service/')
        self.assertEqual(self.simulate(root, PurePosixPath('/PRIVATE/tmp/REPO'), identities, {}), '')

    def test_windows_drive_and_nested_case_use_actual_entry_names(self):
        root = PureWindowsPath('C:/Work/Repo')
        project = PureWindowsPath('c:/work/repo/module/service')
        identities = {
            str(root): 1, str(PureWindowsPath('c:/work/repo')): 1,
            str(PureWindowsPath('c:/work/repo/module')): 2,
            str(root / 'Module'): 2, str(project): 3,
            str(root / 'Module' / 'Service'): 3,
        }
        self.assertEqual(self.simulate(root, project, identities, {
            str(root): ['Module'], str(root / 'Module'): ['Service'],
        }), 'Module/Service/')

    def test_case_sensitive_distinct_root_is_not_accepted_by_spelling(self):
        for path_class, first, second in (
                (PurePosixPath, '/work/Repo', '/work/repo'),
                (PureWindowsPath, 'C:/Work/Repo', 'C:/Work/repo')):
            root, project = path_class(first), path_class(second)
            with self.subTest(path_class=path_class), self.assertRaises(snapshot.RepositoryContextError):
                self.simulate(root, project, {str(root): 1, str(project): 2}, {})

    def test_case_sensitive_sibling_module_keeps_its_own_spelling(self):
        root, project = PurePosixPath('/repo'), PurePosixPath('/repo/module')
        self.assertEqual(self.simulate(root, project, {
            '/repo': 1, '/repo/Module': 2, '/repo/module': 3,
        }, {'/repo': ['Module', 'module']}), 'module/')

    def test_unprovable_entry_identity_fails_closed(self):
        with self.assertRaises(snapshot.RepositoryContextError):
            self.simulate(PurePosixPath('/Repo'), PurePosixPath('/Repo/Module'), {
                '/Repo': 1, '/Repo/Module': 2, '/Repo/Other': 3,
            }, {'/Repo': ['Other']})


class GitFixtureTests(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix='snapshot-context-')
        self.base = Path(self.temporary.name).resolve(strict=True)
        self.repo = self.base / 'Repo'
        self.repo.mkdir()
        self.git('init', '--template=')
        self.git('config', 'user.name', 'Synthetic Test')
        self.git('config', 'user.email', 'synthetic@example.invalid')
        self.project = self.repo / 'Module' / 'Service'
        source = self.project / 'src/main/java/Example.java'
        source.parent.mkdir(parents=True)
        source.write_text('class Example {}\n')
        other = self.repo / 'Sibling/src/main/java/Other.java'
        other.parent.mkdir(parents=True)
        other.write_text('class Other {}\n')
        self.git('add', '.')
        self.git('commit', '-m', 'synthetic fixture')
        self.commit = self.git('rev-parse', 'HEAD').strip()

    def tearDown(self):
        # Only our unique fixture root: exported directories/files are read-only.
        for base, directories, files in os.walk(self.base):
            Path(base).chmod(0o700)
            for name in directories:
                candidate = Path(base, name)
                if not candidate.is_symlink():
                    candidate.chmod(0o700)
            for name in files:
                candidate = Path(base, name)
                if not candidate.is_symlink():
                    candidate.chmod(0o600)
        self.temporary.cleanup()

    def git(self, *args):
        result = subprocess.run(['git', *snapshot.GIT_OPTIONS, '-C', str(self.repo), *args],
                                env=snapshot.git_environment(), stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, check=True, timeout=10)
        return result.stdout.decode('utf8')

    def test_root_nested_tuple_and_java_only_export(self):
        self.assertEqual(snapshot.repository_context(self.repo), (self.repo, ''))
        self.assertEqual(snapshot.repository_context(self.project), (self.repo, 'Module/Service/'))
        out = self.base / 'export'
        snapshot.snapshot(self.project, self.commit, out)
        self.assertEqual([p.relative_to(out).as_posix() for p in out.rglob('*.java')],
                         ['Module/Service/src/main/java/Example.java'])

    def test_actual_volume_case_behavior(self):
        alias = self.base / 'rEPO' / 'mODULE' / 'sERVICE'
        if alias.exists() and os.path.samefile(alias, self.project):
            self.assertEqual(snapshot.repository_context(alias), (self.repo, 'Module/Service/'))
            snapshot.snapshot(alias, self.commit, self.base / 'case-export')
        else:
            # On Linux/case-sensitive APFS this is a genuinely missing path.
            with self.assertRaises(FileNotFoundError):
                snapshot.repository_context(alias)

    def test_actual_snapshot_proof_roundtrips_v4_with_case_alias(self):
        selected = self.base / 'rEPO' / 'mODULE' / 'sERVICE'
        if not selected.exists():
            selected = self.project
        self.bundle_roundtrip(selected)

    def test_node_host_canonical_root_roundtrips_snapshot_and_bundle(self):
        alias = self.base / 'rEPO' / 'mODULE' / 'sERVICE'
        if not alias.exists():
            alias = self.project
        result = subprocess.run(['node', '-e',
                                 "require('node:fs/promises').realpath(process.argv[1]).then(p => process.stdout.write(p))",
                                 str(alias)], stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                check=True, timeout=10)
        canonical = Path(result.stdout.decode('utf8'))
        self.assertEqual(canonical, self.project)
        self.bundle_roundtrip(canonical)

    def bundle_roundtrip(self, selected):
        import sys
        sys.path.insert(0, str(MODULE.parent))
        import fingerprint_bundle as bundle
        git_root, prefix = snapshot.repository_context(selected)
        out = self.base / 'bundle-snapshot'
        snapshot.snapshot(selected, self.commit, out)
        proof = json.loads((self.base / 'snapshot-source.json').read_text())
        package = self.base / 'package'
        (package / 'runtime').mkdir(parents=True)
        (package / 'runtime/traqen-java.jar').write_bytes(b'not executable')
        (package / 'scope_signatures.py').write_text('# fixture')
        (package / 'source-rules.json').write_text('{}')
        index = self.base / 'index.json'
        index.write_text(json.dumps({'source': {'commit': self.commit}}))
        (self.base / 'fingerprints.json').write_text('{}')
        (self.base / 'file-facts.json').write_text('{"files":{}}')
        kwargs = dict(index_path=index, snapshot=out, cache_root=self.base,
                      trusted_repo=selected, trusted_git_root=git_root,
                      trusted_commit=self.commit, package_root=package)
        with patch.object(subprocess, 'run', side_effect=AssertionError('bundle must not launch')), \
                patch.object(subprocess, 'Popen', side_effect=AssertionError('bundle must not launch')):
            identity = bundle.compute_identity(**kwargs)
            self.assertEqual(identity['sourceIdentity'], {
                'root': proof['root'], 'gitRoot': proof['gitRoot'],
                'projectSubdir': prefix.removesuffix('/'), 'commit': self.commit})
            manifest = bundle.make_manifest(identity, directory=self.base, cache_root=self.base)
            (self.base / 'fingerprints-manifest.json').write_text(json.dumps(manifest))
            self.assertEqual(bundle.load_bundle(directory=self.base, **kwargs), ({}, {}))

    def test_distinct_case_sensitive_repository_is_not_git_root(self):
        other = self.base / 'repo'
        if other.exists():
            self.skipTest('fixture volume is case-insensitive; simulated counterexample still runs')
        other.mkdir()
        with patch.object(snapshot.subprocess, 'run', return_value=Mock(stdout=(str(self.repo) + '\n').encode())):
            with self.assertRaises(snapshot.RepositoryContextError):
                snapshot.repository_context(other)

    def test_git_metadata_symlink_remains_rejected(self):
        linked = self.base / 'linked'
        linked.mkdir()
        try:
            (linked / '.git').symlink_to(self.repo / '.git', target_is_directory=True)
        except (OSError, NotImplementedError):
            self.skipTest('symlink creation unavailable')
        with self.assertRaisesRegex(ValueError, 'Git metadata links unsupported'):
            snapshot.repository_context(linked)

    def test_alternate_object_store_still_rejected_specifically(self):
        (self.repo / '.git/objects/info/alternates').write_text(str(self.repo / '.git/objects') + '\n')
        with self.assertRaises(snapshot.ExternalObjectStoreError):
            snapshot.snapshot(self.project, self.commit, self.base / 'blocked-export')
        self.assertFalse((self.base / 'blocked-export').exists())

    def test_cli_missing_path_does_not_claim_external_object_store(self):
        import sys
        result = subprocess.run([sys.executable, '-B', str(MODULE), '--repo', str(self.base / 'SECRET_MISSING'),
                                 '--commit', self.commit, '--out', str(self.base / 'missing-export')],
                                stdout=subprocess.PIPE, stderr=subprocess.PIPE, check=False, timeout=10)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, b'')
        message = result.stderr.decode('utf8')
        self.assertIn('文件系统访问失败', message)
        self.assertNotIn('外部对象库', message)
        self.assertNotIn('SECRET_MISSING', message)
        self.assertNotIn('Traceback', message)


class FailureClassificationTests(unittest.TestCase):
    def test_error_formatting_never_invokes_exception_string_hooks(self):
        class Hostile(ValueError):
            def __str__(self):
                raise AssertionError('must not stringify')
        self.assertIn('快照输入或安全校验失败', snapshot.failure_message(Hostile()))

    def test_fixed_categories_never_print_exception_payload(self):
        secret = 'SECRET_CONFIG_STDERR'
        cases = [
            (snapshot.ExternalObjectStoreError(secret), '不支持外部对象库'),
            (snapshot.RepositoryContextError(secret), 'Git 工程目录身份校验失败'),
            (subprocess.TimeoutExpired(secret, 1, stderr=secret), 'Git 操作超时'),
            (subprocess.CalledProcessError(1, secret, stderr=secret), 'Git 操作失败'),
            (OSError(secret), '文件系统访问失败'),
            (UnicodeError(secret), 'Git 元数据编码无效'),
            (tarfile.ReadError(secret), 'Git 归档读取失败'),
            (ValueError(secret), '快照输入或安全校验失败'),
            (RuntimeError(secret), '内部处理失败'),
        ]
        for error, category in cases:
            message = snapshot.failure_message(error)
            self.assertIn(category, message)
            self.assertNotIn(secret, message)
            self.assertEqual('外部对象库' in message, isinstance(error, snapshot.ExternalObjectStoreError))


if __name__ == '__main__':
    unittest.main()
