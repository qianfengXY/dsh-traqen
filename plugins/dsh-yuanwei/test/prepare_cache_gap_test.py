"""Raw -> privacy projection consumes a verified v4 bundle with zero extra Java.

Real producer, method/enrichment signatures, privacy projection and bundle loader
execute over synthetic fixtures. Only Java and SQL/config Git access are mocked;
all other process launches are forbidden. prepare is inspected, not executed.
"""
import ast
import copy
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

# Keep this test's imports from writing production-tree __pycache__ artifacts.
sys.dont_write_bytecode = True
PACKAGE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PACKAGE))


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


product = load('prepare_gap_product', PACKAGE / 'product_incremental.py')
# This is a source-checkout fixture, not a prepared-bundle smoke test. The
# separately owned tiny runtime below supplies hash identity, never executable code.
privacy = load('prepare_gap_privacy', PACKAGE.parent.parent / 'viewer/plugin_privacy.py')
import fingerprint_bundle as bundle
import scope_signatures


class PrepareCacheGapTest(unittest.TestCase):
    launcher_requests = 0

    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix='prepare-cache-gap-')
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name).resolve()
        self.repo = root / 'repo'
        self.repo.mkdir()
        self.cache = root / 'cache'
        self.directory = self.cache / 'build-synthetic'
        self.snapshot = self.directory / 'snapshot'
        self.relative = 'module/src/main/java/example/Owned.java'
        self.source = self.snapshot / self.relative
        self.source.parent.mkdir(parents=True)
        self.source.write_text('package example; class Owned { void ping() {} }\n')
        package = root / 'static-package'
        runtime = package / 'runtime'
        runtime.mkdir(parents=True)
        (runtime / 'traqen-java.jar').write_bytes(b'fixture: not an executable jar')
        (package / 'scope_signatures.py').write_bytes(b'# static identity fixture only\n')
        (package / 'source-rules.json').write_text('{"rules": []}')
        self.package = package
        self.raw = {
            'schemaVersion': '0.1',
            'source': {'commit': 'a' * 40, 'repo': 'synthetic-local-repository'},
            'analyzer': {'name': 'synthetic', 'version': 'test'},
            'nodes': [{'id': 'java:example.Owned#ping()', 'kind': 'symbol',
                       'symbolKind': 'method', 'className': 'example.Owned',
                       'methodName': 'ping', 'paramTypes': [], 'sourceSet': 'main',
                       'evidence': {'file': self.relative, 'startLine': 1, 'endLine': 1}}],
            'edges': [], 'diagnostics': [],
        }
        self.index_path = self.directory / 'index.json'
        self.index_path.write_text(json.dumps(self.raw))
        (self.directory / 'snapshot-source.json').write_text(json.dumps(
            {'version': 1, 'root': str(self.repo), 'commit': self.raw['source']['commit']}))
        self.trusted = dict(trusted_repo=self.repo, trusted_git_root=self.repo,
                            trusted_commit=self.raw['source']['commit'], index_path=self.index_path)
        self.facts = {self.relative: {
            'supported': True, 'types': ['example.Owned'],
            'apiSha256': 'b' * 64, 'importsSha256': 'c' * 64,
            'methods': [{'className': 'example.Owned', 'methodName': 'ping',
                         'parameterTypes': [], 'sha256': 'd' * 64}],
        }}
        for guard in (patch.object(subprocess, 'run', side_effect=AssertionError('External process forbidden')),
                      patch.object(subprocess, 'Popen', side_effect=AssertionError('External process forbidden')),
                      patch.object(product, 'PACKAGE', package),
                      patch.object(product, 'RUNTIME', runtime),
                      patch.object(scope_signatures, 'mapper_sql_signatures', return_value={}),
                      patch.object(scope_signatures, 'referenced_config_signatures', return_value={})):
            guard.start()
            self.addCleanup(guard.stop)
        launcher = patch.object(product, 'java_run', side_effect=self.launcher_spy)
        self.launcher = launcher.start()
        self.addCleanup(launcher.stop)

    def launcher_spy(self, java, arguments, cache, heap):
        self.assertEqual(java, 'never-execute-java')
        self.assertEqual(arguments[0], 'file-facts')
        self.assertEqual(Path(arguments[arguments.index('--repo-root') + 1]), self.snapshot)
        request = Path(arguments[arguments.index('--files-file') + 1])
        self.assertEqual(json.loads(request.read_bytes()), [self.relative])
        self.assertEqual(cache, self.cache)
        self.assertEqual(heap, '2g')
        output = Path(arguments[arguments.index('--out') + 1])
        self.assertEqual(output.parent, self.directory)
        self.assertTrue(output.name.startswith('.file-facts-'))
        output.write_text(json.dumps({'files': self.facts}))
        type(self).launcher_requests += 1

    def compute(self, index):
        return product.fingerprints(index, self.snapshot, self.directory,
                                    self.cache, 'never-execute-java', **self.trusted)

    def manifest(self):
        return json.loads((self.directory / 'fingerprints-manifest.json').read_bytes())

    def artifacts(self):
        return {p.name: (p.read_bytes(), p.stat().st_mtime_ns)
                for p in self.directory.iterdir() if p.is_file()}

    def test_raw_repeat_hits_existing_cache_without_rewrite(self):
        initial = self.compute(self.raw)
        self.assertEqual(set(initial), {'java:example.Owned#ping()'})
        self.assertEqual(self.launcher.call_count, 1)
        before = self.artifacts()
        self.assertEqual(self.compute(copy.deepcopy(self.raw)), initial)
        self.assertEqual(self.launcher.call_count, 1)
        self.assertEqual(self.artifacts(), before)
        print('raw-repeat: seed_requests=1 repeat_requests=0', flush=True)

    def test_projected_same_commit_consumes_raw_bundle_without_extra_launch(self):
        original = copy.deepcopy(self.raw)
        snapshot_before = self.source.read_bytes()
        initial = self.compute(self.raw)
        raw_manifest = self.manifest()
        projected = privacy.plugin_index(self.raw)
        self.assertEqual(self.raw, original)
        self.assertEqual(projected['source']['commit'], self.raw['source']['commit'])
        self.assertNotEqual(product.digest(projected), product.digest(self.raw))
        before = self.launcher.call_count
        artifacts_before = self.artifacts()
        # A projection cannot be re-sealed as if it were the raw source index.
        with self.assertRaises(bundle.BundleValidationError):
            self.compute(projected)
        self.assertEqual(self.launcher.call_count - before, 0)
        self.assertEqual(raw_manifest['version'], 4)
        self.assertEqual(raw_manifest['indexSha256'], product.digest(self.index_path.read_bytes()))
        self.assertNotEqual(raw_manifest['indexSha256'], product.digest(projected))
        for _ in range(2):
            fingerprints, facts = bundle.load_bundle(
                directory=self.directory, snapshot=self.snapshot, cache_root=self.cache,
                package_root=self.package, **self.trusted)
            self.assertEqual(fingerprints, initial)
            self.assertEqual(facts, self.facts)
            self.assertEqual(privacy.plugin_index(self.raw), projected)
        self.assertEqual(self.compute(copy.deepcopy(self.raw)), initial)
        self.assertEqual(self.launcher.call_count, 1)
        self.assertEqual(self.manifest(), raw_manifest)
        self.assertEqual(self.source.read_bytes(), snapshot_before)
        self.assertEqual(self.artifacts(), artifacts_before)
        print('raw-to-projected: seed_requests=1 projected_requests=0 projected_repeat_requests=0', flush=True)

    def test_prepare_uses_raw_bundle_loader_never_producer(self):
        tree = ast.parse((PACKAGE / 'ai_bridge.py').read_text())
        prepare = next(node for node in tree.body
                       if isinstance(node, ast.FunctionDef) and node.name == 'prepare')
        nodes = list(ast.walk(prepare))
        self.assertFalse(any(isinstance(node, ast.ImportFrom) and node.module == 'product_incremental'
                             for node in nodes))
        calls = [node for node in nodes if isinstance(node, ast.Call)]
        self.assertFalse(any((isinstance(node.func, ast.Name) and node.func.id == 'fingerprints') or
                             (isinstance(node.func, ast.Attribute) and node.func.attr == 'fingerprints')
                             for node in calls))
        self.assertTrue(any(isinstance(node, ast.ImportFrom) and node.module == 'fingerprint_bundle'
                            and any(alias.name == 'load_bundle' for alias in node.names) for node in nodes))
        loaded = [node for node in calls if isinstance(node.func, ast.Name) and node.func.id == 'load_bundle']
        self.assertEqual(len(loaded), 1)
        keywords = {arg.arg: arg.value for arg in loaded[0].keywords}
        self.assertEqual(ast.dump(keywords['index_path']), "Name(id='index_path', ctx=Load())")
        self.assertTrue({'trusted_repo', 'trusted_git_root', 'trusted_commit', 'cache_root', 'snapshot'} <= set(keywords))
        self.assertTrue(any(isinstance(node.func, ast.Name) and node.func.id == 'plugin_index' for node in calls))
        self.assertEqual(self.launcher.call_count, 0)


if __name__ == '__main__':
    suite = unittest.defaultTestLoader.loadTestsFromTestCase(PrepareCacheGapTest)
    result = unittest.TextTestRunner(verbosity=2).run(suite)
    print('tests_passed={} launcher_requests={} real_processes=0'.format(
        result.testsRun - len(result.failures) - len(result.errors),
        PrepareCacheGapTest.launcher_requests), flush=True)
    raise SystemExit(0 if result.wasSuccessful() else 1)
