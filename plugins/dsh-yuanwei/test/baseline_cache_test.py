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
                metadata = Path(arguments[arguments.index('--project-metadata') + 1])
                self.assertEqual(output.parent / 'project-metadata.json', metadata)
                self.assertEqual('a' * 40, json.loads(metadata.read_bytes())['sourceCommit'])
                output.write_text(json.dumps({'source': {'commit': 'a' * 40}}), encoding='utf-8')
            module, replacements = self.load(java, export)
            with mock.patch.dict(sys.modules, replacements):
                index, snapshot = module.current_baseline({'source': {'indexCommit': 'a' * 40}}, {'sourceCommit': 'a' * 40}, directory, cache, root / 'repo', 'OWNED_NOT_EXECUTED')
            self.assertEqual(snapshot.parent.parent, cache)
            self.assertNotIn(directory, snapshot.parents)
            self.assertTrue(snapshot.parent.name.startswith('baseline-current-'))
            self.assertEqual(index['source']['commit'], 'a' * 40)
            self.assertEqual(calls[1], ('java', 'OWNED_NOT_EXECUTED', cache))
            replacements['xml_mapper_metadata'].write_metadata.assert_called_once_with(
                root / 'repo', 'a' * 40, snapshot.parent / 'project-metadata.json')

    def test_mismatched_commit_fails_before_snapshot_or_java(self):
        module, replacements = self.load(mock.Mock(side_effect=AssertionError('must not execute')), mock.Mock(side_effect=AssertionError('must not execute')))
        with mock.patch.dict(sys.modules, replacements):
            with self.assertRaisesRegex(ValueError, 'Accepted feature source commit mismatch'):
                module.current_baseline({'source': {'indexCommit': 'a' * 40}}, {'sourceCommit': 'b' * 40}, None, None, None, None)
        replacements['xml_mapper_metadata'].write_metadata.assert_not_called()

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
        snapshot.repository_context = mock.Mock(side_effect=lambda repo: (Path(repo), ''))
        privacy = types.ModuleType('_yuanwei_viewer.plugin_privacy')
        privacy.plugin_index = lambda value: value
        metadata = types.ModuleType('xml_mapper_metadata')
        def write_metadata(repo, commit, target):
            with target.open('x', encoding='utf-8') as stream:
                json.dump({'version': 1, 'sourceCommit': commit}, stream)
        metadata.write_metadata = mock.Mock(side_effect=write_metadata)
        replacements = {'product_incremental': product, 'snapshot': snapshot,
                        'xml_mapper_metadata': metadata, '_yuanwei_viewer.plugin_privacy': privacy}
        spec = importlib.util.spec_from_file_location('owned_feature_reuse_test', PACKAGE / 'feature_reuse.py')
        module = importlib.util.module_from_spec(spec)
        with mock.patch.object(sys, 'path', [str(PACKAGE), *sys.path]), mock.patch.dict(sys.modules, replacements):
            spec.loader.exec_module(module)
        return module, replacements


if __name__ == '__main__':
    unittest.main()
