"""Small synthetic stdlib tests: no Git, Java, model, analyzer or real config."""
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import snapshot as snapshot_module

SPEC = importlib.util.spec_from_file_location(
    'owned_fingerprint_bundle', Path(__file__).resolve().parents[1] / 'fingerprint_bundle.py')
bundle = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(bundle)


class FingerprintBundleTest(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix='fingerprint-bundle-test-')
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name).resolve()
        self.repo = self.root / 'repo'
        self.repo.mkdir()
        self.cache = self.root / 'cache'
        self.directory = self.cache / 'build-test'
        self.directory.mkdir(parents=True)
        self.package = self.root / 'package'
        (self.package / 'runtime').mkdir(parents=True)
        self.jar = self.package / 'runtime/traqen-java.jar'
        self.jar.write_bytes(b'not a runnable jar')
        self.scope = self.package / 'scope_signatures.py'
        self.scope.write_bytes(b'# fixture only\n')
        self.rules = self.package / 'source-rules.json'
        self.rules.write_bytes(b'{"rules": []}\n')
        self.commit = 'a' * 40
        self.index = self.directory / 'index.json'
        self.index.write_text(json.dumps({'source': {'commit': self.commit}, 'nodes': []}))
        self.snapshot = self.directory / 'snapshot'
        self.java = self.snapshot / 'module/src/main/java/Owned.java'
        self.java.parent.mkdir(parents=True)
        self.java.write_bytes(b'class Owned {}\n')
        self.proof = self.directory / 'snapshot-source.json'
        self.proof.write_text(json.dumps({'version': 1, 'root': str(self.repo), 'commit': self.commit}))
        self.output = self.directory / 'fingerprints.json'
        self.output_value = {'java:Owned#f()': 'b' * 64}
        self.output.write_text(json.dumps(self.output_value))
        self.facts = self.directory / 'file-facts.json'
        self.facts_value = {'module/src/main/java/Owned.java': {'supported': True, 'methods': []}}
        self.facts.write_text(json.dumps({'files': self.facts_value}))
        self.manifest = self.directory / 'fingerprints-manifest.json'
        self.kwargs = dict(index_path=self.index, snapshot=self.snapshot, cache_root=self.cache,
                           trusted_repo=self.repo, trusted_git_root=self.repo,
                           trusted_commit=self.commit, package_root=self.package)
        self.seal()

    def seal(self):
        identity = bundle.compute_identity(**self.kwargs)
        manifest = bundle.make_manifest(identity, directory=self.directory, cache_root=self.cache)
        self.manifest.write_text(json.dumps(manifest))
        return manifest

    def load(self, **changes):
        return bundle.load_bundle(directory=self.directory, **{**self.kwargs, **changes})

    def rejected(self, **changes):
        with self.assertRaisesRegex(bundle.BundleValidationError, '^Fingerprint bundle rejected$'):
            self.load(**changes)

    def test_roundtrip_read_only_and_never_launches(self):
        before = {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in self.directory.rglob('*') if p.is_file()}
        with patch.object(subprocess, 'run', side_effect=AssertionError('no execution')), \
                patch.object(subprocess, 'Popen', side_effect=AssertionError('no execution')):
            self.assertEqual(self.load(), (self.output_value, self.facts_value))
            identity = bundle.compute_identity(**self.kwargs)
            sealed = bundle.make_manifest(identity, directory=self.directory, cache_root=self.cache)
            self.assertEqual(sealed, json.loads(self.manifest.read_bytes()))
        after = {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in self.directory.rglob('*') if p.is_file()}
        self.assertEqual(before, after)

    def test_digest_matches_engine_convention_and_raw_bytes(self):
        value = {'z': '中文', 'a': [1, 2]}
        canonical = json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode()
        self.assertEqual(bundle._digest(value), hashlib.sha256(canonical).hexdigest())
        self.assertEqual(bundle._digest(b'x\n'), hashlib.sha256(b'x\n').hexdigest())
        identity = bundle.compute_identity(**self.kwargs)
        self.assertEqual(identity['indexSha256'], hashlib.sha256(self.index.read_bytes()).hexdigest())
        self.assertNotEqual(identity['indexSha256'], bundle._digest(json.loads(self.index.read_bytes())))
        rows = [['module/src/main/java/Owned.java', bundle._digest(self.java.read_bytes())]]
        self.assertEqual(identity['snapshotSha256'], bundle._digest(rows))

    def test_each_bound_file_tampering_is_rejected(self):
        for path in (self.index, self.jar, self.scope, self.rules, self.java,
                     self.proof, self.output, self.facts):
            with self.subTest(path=path.name):
                original = path.read_bytes()
                path.write_bytes(original + b' ')
                self.rejected()
                path.write_bytes(original)
                self.assertEqual(self.load(), (self.output_value, self.facts_value))

    def test_missing_files_rejected(self):
        for path in (self.index, self.jar, self.scope, self.rules, self.java,
                     self.proof, self.output, self.facts, self.manifest):
            with self.subTest(path=path.name):
                original = path.read_bytes()
                path.unlink()
                self.rejected()
                path.write_bytes(original)

    def test_old_unknown_and_malformed_manifest_rejected(self):
        original = json.loads(self.manifest.read_bytes())
        for change in ({'version': 3}, {'version': 5}, {'version': 4.0},
                       {'algorithm': 'old'}, {'unexpected': 1}, {'jarSha256': '0' * 64}):
            with self.subTest(change=change):
                self.manifest.write_text(json.dumps({**original, **change}))
                self.rejected()
        for invalid in (b'null', b'[]', b'{', b'{"version":4,"version":4}'):
            self.manifest.write_bytes(invalid)
            self.rejected()

    def test_caller_identity_not_proof_or_manifest_is_trusted(self):
        other = self.root / 'other-repo'
        other.mkdir()
        self.rejected(trusted_repo=other, trusted_git_root=other)
        self.rejected(trusted_commit='b' * 40)
        self.rejected(trusted_commit='HEAD')
        proof = json.loads(self.proof.read_bytes())
        proof['root'] = str(other)
        self.proof.write_text(json.dumps(proof))
        # Even copying attacker-chosen proof digest and root into manifest fails.
        manifest = json.loads(self.manifest.read_bytes())
        manifest['snapshotSourceSha256'] = bundle._digest(self.proof.read_bytes())
        manifest['sourceIdentity']['root'] = str(other)
        self.manifest.write_text(json.dumps(manifest))
        self.rejected()

    def test_case_alias_source_identity_matches_snapshot_and_manifest(self):
        project = self.repo / 'module'
        project.mkdir()
        for selected, expected_prefix in ((self.root / 'REPO', ''),
                                          (self.root / 'REPO' / 'MODULE', 'module/')):
            if not selected.exists():
                self.skipTest('case-sensitive volume; identity counterexample tested separately')
            # Only Git's reported root is mocked. Actual filesystem identity,
            # producer context, manifest sealing and bundle validation all run.
            with patch.object(snapshot_module.subprocess, 'run', return_value=Mock(stdout=(str(self.repo) + '\n').encode())):
                git_root, prefix = snapshot_module.repository_context(selected)
            self.assertEqual(prefix, expected_prefix)
            proof = {'version': 1, 'root': str(selected.resolve(strict=True)), 'commit': self.commit}
            if prefix:
                proof.update(gitRoot=str(git_root), projectSubdir=prefix.removesuffix('/'))
            self.proof.write_text(json.dumps(proof))
            self.kwargs.update(trusted_repo=selected, trusted_git_root=git_root)
            with patch.object(subprocess, 'run', side_effect=AssertionError('no execution')), \
                    patch.object(subprocess, 'Popen', side_effect=AssertionError('no execution')):
                manifest = self.seal()
                self.assertEqual(manifest['sourceIdentity'], {
                    'root': proof['root'], 'gitRoot': str(git_root),
                    'projectSubdir': prefix.removesuffix('/'), 'commit': self.commit})
                self.assertEqual(self.load(), (self.output_value, self.facts_value))
            # Artifact identity cannot replace the independently supplied Host root.
            other = self.root / 'untrusted'
            other.mkdir(exist_ok=True)
            self.rejected(trusted_repo=other, trusted_git_root=other)

    def test_source_identity_requires_real_containment_not_casefold(self):
        other = self.root / 'different-repo'
        other.mkdir()
        self.rejected(trusted_repo=other, trusted_git_root=self.repo)
        # A case-sensitive same-spelling-alias counterexample, independent of OS.
        with patch.object(snapshot_module.os.path, 'samefile', return_value=False):
            with self.assertRaises(ValueError):
                bundle._source_identity(self.repo, self.repo, self.commit)

    def test_project_subdir_and_git_root_proof(self):
        project = self.repo / 'module'
        project.mkdir()
        self.kwargs['trusted_repo'] = project
        proof = {'version': 1, 'root': str(project), 'gitRoot': str(self.repo),
                 'projectSubdir': 'module', 'commit': self.commit}
        self.proof.write_text(json.dumps(proof))
        self.seal()
        self.assertEqual(self.load(), (self.output_value, self.facts_value))
        for field, value in (('gitRoot', str(project)), ('projectSubdir', ''), ('root', str(self.repo))):
            self.proof.write_text(json.dumps({**proof, field: value}))
            self.rejected()
        self.proof.write_text(json.dumps(proof))
        outside_project = self.snapshot / 'src/test/java/Unexpected.java'
        outside_project.parent.mkdir(parents=True)
        outside_project.write_bytes(b'class Unexpected {}')
        with self.assertRaises(bundle.BundleValidationError):
            bundle.compute_identity(**self.kwargs)

    def test_snapshot_sorted_paths_and_content(self):
        extra = self.snapshot / 'a/src/test/java/Second.java'
        extra.parent.mkdir(parents=True)
        extra.write_bytes(b'class Second {}')
        self.rejected()
        self.seal()
        rows = [[p.relative_to(self.snapshot).as_posix(), bundle._digest(p.read_bytes())]
                for p in (self.java, extra)]
        self.assertEqual(bundle.compute_identity(**self.kwargs)['snapshotSha256'], bundle._digest(sorted(rows)))
        renamed = extra.with_name('Renamed.java')
        extra.rename(renamed)
        self.rejected()

    def test_non_java_configuration_is_never_read(self):
        config = self.snapshot / 'module/src/main/resources/application.yml'
        config.parent.mkdir(parents=True)
        config.write_bytes(b'synthetic secret sentinel')
        outside = self.snapshot / 'Loose.java'
        outside.write_bytes(b'not under JAVA rules')
        original = bundle._read
        def read(path, boundary):
            if Path(path) in (config, outside):
                self.fail('non-Java snapshot bytes were read')
            return original(path, boundary)
        with patch.object(bundle, '_read', side_effect=read):
            self.assertEqual(self.load(), (self.output_value, self.facts_value))

    def test_symlinks_and_hardlinks_rejected(self):
        for path in (self.index, self.jar, self.scope, self.rules, self.java,
                     self.proof, self.output, self.facts, self.manifest):
            for kind in ('symlink', 'hardlink'):
                with self.subTest(path=path.name, kind=kind):
                    original = path.read_bytes()
                    target = self.root / 'link-target'
                    target.write_bytes(original)
                    path.unlink()
                    try:
                        if kind == 'symlink':
                            path.symlink_to(target)
                        else:
                            os.link(target, path)
                        self.rejected()
                    finally:
                        path.unlink(missing_ok=True)
                        target.unlink()
                        path.write_bytes(original)

    def test_directory_link_inside_boundary_rejected(self):
        extra = self.snapshot / 'linked'
        extra.symlink_to(self.repo, target_is_directory=True)
        self.rejected()
        extra.unlink()
        # A boundary itself may not be a link, even though ancestors may be.
        alias = self.root / 'cache-alias'
        alias.symlink_to(self.cache, target_is_directory=True)
        self.rejected(cache_root=alias)

    def test_system_style_alias_above_owned_boundary_allowed(self):
        alias = self.root / 'ancestor-alias'
        alias.symlink_to(self.root, target_is_directory=True)
        changes = dict(cache_root=alias / 'cache',
                       index_path=alias / 'cache/build-test/index.json',
                       snapshot=alias / 'cache/build-test/snapshot',
                       package_root=alias / 'package')
        self.assertEqual(self.load(**changes), (self.output_value, self.facts_value))

    def test_prefix_and_path_escape_rejected(self):
        for prefix in ('../', '/tmp/', 'a/b', '..', 'a\\b'):
            with self.subTest(prefix=prefix):
                self.rejected(prefix=prefix)
        external = self.root / 'index.json'
        external.write_bytes(self.index.read_bytes())
        self.rejected(index_path=external)

    def test_prefixed_artifacts_supported(self):
        prefix = 'previous-'
        for path in (self.facts, self.output):
            path.with_name(prefix + path.name).write_bytes(path.read_bytes())
        identity = bundle.compute_identity(**self.kwargs)
        manifest = bundle.make_manifest(identity, directory=self.directory,
                                        cache_root=self.cache, prefix=prefix)
        self.manifest.with_name(prefix + self.manifest.name).write_text(json.dumps(manifest))
        self.assertEqual(self.load(prefix=prefix), (self.output_value, self.facts_value))

    def test_prefixed_artifacts_use_old_source_across_build_directories(self):
        # Real adapter layout: old source stays in its build; only derived
        # previous-/baseline- artifacts are written into the current build.
        old = self.cache / 'old-build'
        current = self.cache / 'current-build'
        old.mkdir()
        current.mkdir()
        old_index = old / 'index.json'
        old_index.write_bytes(self.index.read_bytes())
        old_snapshot = old / 'snapshot'
        relative_java = self.java.relative_to(self.snapshot)
        old_java = old_snapshot / relative_java
        old_java.parent.mkdir(parents=True)
        old_java.write_bytes(self.java.read_bytes())
        # Reuse snapshot.py's root-project proof shape (no gitRoot/subdir).
        # The explicit subproject shape is covered by the dedicated test above.
        (old / 'snapshot-source.json').write_bytes(self.proof.read_bytes())
        current_commit = 'c' * 40
        current_index = current / 'index.json'
        current_index.write_text(json.dumps({'source': {'commit': current_commit}, 'nodes': []}))
        current_snapshot = current / 'snapshot'
        current_java = current_snapshot / relative_java
        current_java.parent.mkdir(parents=True)
        current_java.write_bytes(b'class Owned { int current; }\n')
        (current / 'snapshot-source.json').write_text(json.dumps(
            {'version': 1, 'root': str(self.repo), 'commit': current_commit}))
        old_inputs = {**self.kwargs, 'index_path': old_index, 'snapshot': old_snapshot}
        expected = (self.output_value, self.facts_value)
        with patch.object(subprocess, 'run', side_effect=AssertionError('no execution')), \
                patch.object(subprocess, 'Popen', side_effect=AssertionError('no execution')):
            for prefix in ('previous-', 'baseline-'):
                with self.subTest(prefix=prefix):
                    (current / (prefix + 'fingerprints.json')).write_bytes(self.output.read_bytes())
                    (current / (prefix + 'file-facts.json')).write_bytes(self.facts.read_bytes())
                    identity = bundle.compute_identity(**old_inputs)
                    manifest = bundle.make_manifest(identity, directory=current,
                                                    cache_root=self.cache, prefix=prefix)
                    manifest_path = current / (prefix + 'fingerprints-manifest.json')
                    manifest_path.write_text(json.dumps(manifest))
                    self.assertEqual(manifest['sourceCommit'], self.commit)
                    self.assertEqual(manifest['indexSha256'], bundle._digest(old_index.read_bytes()))
                    self.assertFalse((old / (prefix + 'fingerprints-manifest.json')).exists())
                    self.assertEqual(bundle.load_bundle(directory=current, prefix=prefix,
                                                       **old_inputs), expected)
                    for changed in (
                            {'index_path': current_index},
                            {'trusted_commit': current_commit},
                            {'index_path': current_index, 'trusted_commit': current_commit},
                            {'index_path': current_index, 'trusted_commit': current_commit,
                             'snapshot': current_snapshot}):
                        with self.subTest(prefix=prefix, changed=tuple(changed)):
                            with self.assertRaises(bundle.BundleValidationError):
                                bundle.load_bundle(directory=current, prefix=prefix,
                                                   **{**old_inputs, **changed})
                    # Rejected reads neither replace the old-source seal nor
                    # damage the valid cross-directory bundle.
                    self.assertEqual(json.loads(manifest_path.read_bytes()), manifest)
                    self.assertEqual(bundle.load_bundle(directory=current, prefix=prefix,
                                                       **old_inputs), expected)

    def test_same_commit_index_snapshot_cross_build_mismatch_rejected(self):
        other = self.cache / 'build-other'
        other.mkdir()
        copied_index = other / 'index.json'
        copied_index.write_bytes(self.index.read_bytes())
        # Even byte-identical raw indexes must come from the snapshot's build.
        self.rejected(index_path=copied_index)
        with self.assertRaises(bundle.BundleValidationError):
            bundle.compute_identity(**{**self.kwargs, 'index_path': copied_index})

    def test_malformed_artifacts_cannot_be_sealed(self):
        for path, data in ((self.output, b'[]'), (self.output, b'{"x":"not-sha"}'),
                           (self.facts, b'{"files":[]}'),
                           (self.facts, b'{"files":{"../src/main/java/A.java":{}}}')):
            original = path.read_bytes()
            path.write_bytes(data)
            with self.assertRaises(bundle.BundleValidationError):
                self.seal()
            path.write_bytes(original)


if __name__ == '__main__':
    unittest.main()
