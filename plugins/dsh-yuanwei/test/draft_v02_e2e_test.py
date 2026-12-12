"""Real tiny Git -> snapshot -> v4 -> prepare 0.2 -> draft verify, no Java/model.

Only the code-phase Java file-facts producer response is synthetic. Source/evidence verification,
privacy projection, input hydration/digest, bundle checks and packing remain real.
"""
import copy
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parents[3]
PACKAGE = ROOT / 'plugins/dsh-yuanwei'
sys.path[:0] = [str(PACKAGE), str(ROOT)]
import ai_bridge as ai
import analysis_bridge as analysis
import product_incremental as product
from snapshot import snapshot
from viewer.tests.test_t58c_analysis_bridge import graph, draft, JAVA, TEXT


class DraftV02EndToEndTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix='draft-v02-e2e-')
        self.addCleanup(temporary.cleanup)
        self.base = Path(temporary.name).resolve()
        self.repo = self.base / 'repo'
        self.repo.mkdir()
        self.cache = self.base / 'cache'
        self.directory = self.cache / 'build-fixture'
        self.directory.mkdir(parents=True)
        self.snapshot = self.directory / 'snapshot'
        # Hard fail before any non-Git process can start, even if a production
        # regression bypasses our Java adapter stub. No network/model adapter.
        popen = subprocess.Popen
        def git_only(argv, *args, **kwargs):
            if not isinstance(argv, (list, tuple)) or Path(argv[0]).name != 'git':
                raise AssertionError('Only tiny fixture Git processes are allowed')
            return popen(argv, *args, **kwargs)
        guard = patch.object(subprocess, 'Popen', side_effect=git_only)
        guard.start()
        self.addCleanup(guard.stop)
        self.git('init')
        source = self.repo / JAVA
        source.parent.mkdir(parents=True)
        source.write_text(TEXT)
        (self.repo / 'README.md').write_text('Fixture documentation.\n')
        self.git('add', '.')
        self.git('-c', 'user.name=Fixture', '-c', 'user.email=fixture@example.invalid',
                 '-c', 'commit.gpgsign=false', 'commit', '-m', 'fixture')
        self.commit = self.git('rev-parse', 'HEAD')
        snapshot(self.repo, self.commit, self.snapshot)
        self.index = graph()
        self.index['source']['commit'] = self.commit
        self.index_path = self.write('index.json', self.index)
        self.data = draft()
        self.data['source']['indexCommit'] = self.commit
        self.write('ai-features.json', self.data)
        self.args = SimpleNamespace(index=str(self.index_path), snapshot=str(self.snapshot),
                                    out=str(self.directory / 'view.html'), cache_root=str(self.cache),
                                    repo=str(self.repo), mode='draft', expected_commit=self.commit,
                                    input=str(self.directory / 'ai-input.json'))
        self.calls = []
        # Bind producer and consumer to the same tiny owned package identity;
        # do not depend on an untracked prepared runtime or a real JAR. The real
        # bundle validator still checks every hash, source proof and commit.
        import fingerprint_bundle as bundle
        package = self.base / 'static-package'
        runtime = package / 'runtime'
        runtime.mkdir(parents=True)
        (runtime / 'traqen-java.jar').write_bytes(b'not executable: synthetic identity only')
        for name in ('scope_signatures.py', 'source-rules.json'):
            (package / name).write_bytes((PACKAGE / name).read_bytes())
        load_bundle = bundle.load_bundle
        def owned_bundle(**kwargs):
            return load_bundle(**{**kwargs, 'package_root': package})
        for guard in (patch.object(product, 'PACKAGE', package),
                      patch.object(product, 'RUNTIME', runtime),
                      patch.object(bundle, 'load_bundle', side_effect=owned_bundle)):
            guard.start()
            self.addCleanup(guard.stop)
        producer = patch.object(product, 'java_run', side_effect=self.producer)
        producer.start()
        self.addCleanup(producer.stop)
        product.fingerprints(self.index, self.snapshot, self.directory, self.cache,
                             'never-execute-java', trusted_repo=self.repo,
                             trusted_git_root=self.repo, trusted_commit=self.commit,
                             index_path=self.index_path)
        self.assertEqual(self.calls, ['file-facts'])
        ai.prepare(self.args)
        self.inputs = json.loads((self.directory / 'ai-input.json').read_text())
        self.assertEqual(self.inputs['schemaVersion'], '0.2')
        self.assertNotIn('index', self.inputs)
        self.assertIn('indexRef', self.inputs)
        self.assertEqual(self.calls, ['file-facts'])

    def git(self, *args):
        return subprocess.run(['git', '-c', 'core.hooksPath=/dev/null', '-c', 'core.fsmonitor=false',
                               '-C', str(self.repo), *args], check=True, capture_output=True,
                              text=True, timeout=10).stdout.strip()

    def write(self, name, value):
        target = self.directory / name
        target.write_text(json.dumps(value))
        return target

    def producer(self, _java, arguments, _cache, heap='2g'):
        operation = arguments[0]
        self.assertEqual(operation, 'file-facts', 'Model verification must not launch Java')
        self.calls.append(operation)
        self.assertEqual(Path(arguments[arguments.index('--repo-root') + 1]), self.snapshot)
        request = Path(arguments[arguments.index('--files-file') + 1])
        self.assertEqual(json.loads(request.read_text()), [JAVA])
        methods = [{'className': 'example.C', 'methodName': name, 'parameterTypes': [],
                    'startLine': line, 'endLine': line, 'sha256': char * 64}
                   for name, line, char in [('first', 2, 'b'), ('second', 5, 'c')]]
        row = {'supported': True, 'file': JAVA, 'types': [], 'methods': methods,
               'apiSha256': 'd' * 64, 'importsSha256': 'e' * 64}
        value = {'files': {JAVA: row}}
        Path(arguments[arguments.index('--out') + 1]).write_text(json.dumps(value))

    def test_prepared_v02_hydrates_and_verifies_real_draft(self):
        immutable = ['ai-input.json', 'index.json', 'snapshot-source.json',
                     'fingerprints.json', 'file-facts.json', 'fingerprints-manifest.json']
        before = {name: (self.directory / name).read_bytes() for name in immutable}
        result = analysis.verify(self.args)
        self.assertTrue(result['ok'], result)
        self.assertTrue(result['hasAI'])
        self.assertEqual(result['sourceCommit'], self.commit)
        self.assertEqual(result['pendingCount'], 0)
        self.assertEqual(result['errorCount'], 0)
        self.assertEqual(result['issueCount'], 0)
        self.assertEqual(result['summary']['verified'], len(self.data['features']))
        self.assertEqual(self.calls, ['file-facts'])
        self.assertEqual(before, {name: (self.directory / name).read_bytes() for name in immutable})
        from _yuanwei_viewer.packing import unpack
        payload = unpack(json.loads((self.directory / 'analysis-payload.json').read_text()))
        self.assertEqual(payload['featureData'], self.data)
        self.assertFalse((self.cache / 'ai-last-good.json').exists())

    def test_raw_presentation_released_before_packed_validation(self):
        import weakref
        from unittest.mock import patch
        from _yuanwei_viewer import packed_artifact
        _generate, plugin, *_rest = analysis.ai.authorized(self.args)
        original_make, original_validate = plugin.make_plugin_payload, packed_artifact.validate
        watched = {}
        class TrackedPayload(dict):
            pass
        def make(*args, **kwargs):
            result = TrackedPayload(original_make(*args, **kwargs))
            watched['payload'] = weakref.ref(result)
            return result
        def validate(value, *args, **kwargs):
            if 'payload' in watched:
                self.assertIsNone(watched['payload']())
                watched['validated_after_release'] = True
            return original_validate(value, *args, **kwargs)
        with patch.object(plugin, 'make_plugin_payload', make), patch.object(packed_artifact, 'validate', validate):
            result = analysis.verify(self.args)
        self.assertTrue(result['ok'])
        self.assertTrue(watched.get('validated_after_release'))
        self.assertIn('unassignedEntryCount', result)

    def test_v02_still_rejects_bad_digest_and_wrong_host_commit(self):
        bad = copy.deepcopy(self.inputs)
        bad['inputDigest'] = '0' * 64
        self.write('ai-input.json', bad)
        result = analysis.verify(self.args)
        self.assertFalse(result['ok'])
        # Hydration rejects the digest before draft_status/source verification.
        self.assertEqual(result['issues'][0]['code'], 'DRAFT_JSON')
        self.write('ai-input.json', self.inputs)
        self.args.expected_commit = '0' * 40
        self.assertFalse(analysis.verify(self.args)['ok'])
        self.assertEqual(self.calls, ['file-facts'])

    def test_v02_reference_checks_raw_index_bytes_not_only_graph_equality(self):
        self.index_path.write_bytes(self.index_path.read_bytes() + b'\n')
        result = analysis.verify(self.args)
        self.assertFalse(result['ok'])
        self.assertEqual(result['issues'][0]['code'], 'DRAFT_JSON')
        self.assertEqual(self.calls, ['file-facts'])

    def test_v02_still_checks_actual_committed_evidence_ranges(self):
        bad = copy.deepcopy(self.data)
        bad['features'][2]['statements'][0]['evidence'][0]['startLine'] = 999
        bad['features'][2]['statements'][0]['evidence'][0]['endLine'] = 999
        self.write('ai-features.json', bad)
        result = analysis.verify(self.args)
        self.assertFalse(result['ok'])
        self.assertGreater(result['issueCount'], 0)
        self.assertEqual(self.calls, ['file-facts'])


if __name__ == '__main__':
    unittest.main()
