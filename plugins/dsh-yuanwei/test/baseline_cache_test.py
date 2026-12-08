"""Owned deterministic tests: no Java, corpus, model, profile or Git execution."""
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest import mock

PACKAGE = Path(__file__).resolve().parents[1]


class BaselineCacheTest(unittest.TestCase):
    def test_baseline_uses_same_private_cache_not_nested_projection(self):
        with tempfile.TemporaryDirectory(prefix='baseline-cache-test-') as temporary:
            root = Path(temporary).resolve()
            cache = root / 'private-cache'
            directory = cache / 'pending-projections' / 'build-owned'
            directory.mkdir(parents=True)
            calls = []
            def export(repo, commit, target):
                calls.append(('snapshot', target))
                target.mkdir()
            def java(executable, arguments, cache_root):
                calls.append(('java', executable, cache_root))
                output = Path(arguments[arguments.index('--out') + 1])
                output.write_text(json.dumps({'source': {'commit': 'a' * 40}}), encoding='utf-8')
            module, replacements = self.load(java, export)
            with mock.patch.dict(sys.modules, replacements):
                index, snapshot = module.current_baseline({'source': {'indexCommit': 'a' * 40}}, {'sourceCommit': 'a' * 40}, directory, cache, root / 'repo', 'OWNED_NOT_EXECUTED')
            self.assertEqual(snapshot.parent.parent, cache)
            self.assertNotIn(directory, snapshot.parents)
            self.assertTrue(snapshot.parent.name.startswith('baseline-current-'))
            self.assertEqual(index['source']['commit'], 'a' * 40)
            self.assertEqual(calls[1], ('java', 'OWNED_NOT_EXECUTED', cache))

    def test_mismatched_commit_fails_before_snapshot_or_java(self):
        module, replacements = self.load(mock.Mock(side_effect=AssertionError('must not execute')), mock.Mock(side_effect=AssertionError('must not execute')))
        with mock.patch.dict(sys.modules, replacements):
            with self.assertRaisesRegex(ValueError, 'Accepted feature source commit mismatch'):
                module.current_baseline({'source': {'indexCommit': 'a' * 40}}, {'sourceCommit': 'b' * 40}, None, None, None, None)

    def test_unexpected_scratch_target_fails_before_snapshot_or_java(self):
        with tempfile.TemporaryDirectory(prefix='baseline-cache-guard-') as temporary:
            root = Path(temporary).resolve()
            cache = root / 'cache'
            cache.mkdir()
            outside = root / 'baseline-current-outside'
            module, replacements = self.load(mock.Mock(side_effect=AssertionError('must not execute')), mock.Mock(side_effect=AssertionError('must not execute')))
            with mock.patch.dict(sys.modules, replacements), mock.patch.object(module.tempfile, 'mkdtemp', return_value=str(outside)):
                with self.assertRaisesRegex(ValueError, 'Private baseline cache path required'):
                    module.current_baseline({'source': {'indexCommit': 'a' * 40}}, {'sourceCommit': 'a' * 40}, cache / 'nested', cache, root / 'repo', 'OWNED_NOT_EXECUTED')

    def load(self, java, export):
        product = types.ModuleType('product_incremental')
        product.fingerprints = mock.Mock(side_effect=AssertionError('not requested'))
        product.java_run, product.PACKAGE = java, PACKAGE
        snapshot = types.ModuleType('snapshot')
        snapshot.snapshot = export
        privacy = types.ModuleType('_yuanwei_viewer.plugin_privacy')
        privacy.plugin_index = lambda value: value
        replacements = {'product_incremental': product, 'snapshot': snapshot, '_yuanwei_viewer.plugin_privacy': privacy}
        spec = importlib.util.spec_from_file_location('owned_feature_reuse_test', PACKAGE / 'feature_reuse.py')
        module = importlib.util.module_from_spec(spec)
        with mock.patch.dict(sys.modules, replacements):
            spec.loader.exec_module(module)
        return module, replacements


if __name__ == '__main__':
    unittest.main()
