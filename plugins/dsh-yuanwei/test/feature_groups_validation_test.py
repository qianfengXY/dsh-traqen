"""Bounded schema regressions; no Java, analyzer, model or corpus execution."""
import copy
import importlib.util
from pathlib import Path
import sys
import types
import unittest
from unittest import mock

PACKAGE = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('owned_feature_groups_validation', PACKAGE / 'feature_groups.py')
groups = importlib.util.module_from_spec(spec)
spec.loader.exec_module(groups)


class FeatureGroupsValidationTest(unittest.TestCase):
    def setUp(self):
        self.inputs = {'sourceCommit': 'a' * 40, 'index': {
            'analyzer': {'version': 'owned-test'},
            'nodes': [{'id': 'entry'}, {'id': 'outside'}],
            'edges': [{'from': 'entry', 'to': 'entry'}, {'from': 'entry', 'to': 'outside'}]}}
        self.group = {'id': 'g_owned', 'entryIds': ['entry'], 'scopeNodeIds': ['entry'],
                      'bindingEvidence': {'entry': {'file': 'owned.java', 'startLine': 1}}}
        self.leaf = {'id': 'f_owned001', 'parent': 'old', 'order': 0,
                     'title': 'Owned leaf', 'summary': 'Verified content',
                     'bindings': [{'node': 'entry', 'role': 'entry'}],
                     'statements': [{'text': 'Owned statement', 'evidence': {'file': 'owned.java'}}]}
        self.response = {'features': [copy.deepcopy(self.leaf)], 'unassigned': {'entries': []}}
        self.ai = types.ModuleType('ai_bridge')
        self.ai.strict_source = mock.Mock(return_value=object())
        self.ai.verification_issues = mock.Mock(return_value=([
            {'code': 'OWNED_ERROR', 'message': 'Rejected', 'private': 'not forwarded'}], None))
        self.verifier = types.ModuleType('_yuanwei_viewer.feature_verify')
        self.verifier.verify_generic_features = mock.Mock(return_value={'errors': [], 'summary': {'pending': 0}})
        patcher = mock.patch.dict(sys.modules, {
            'ai_bridge': self.ai, '_yuanwei_viewer.feature_verify': self.verifier})
        patcher.start()
        self.addCleanup(patcher.stop)

    def validate(self):
        return groups.validate_group(self.response, self.group, self.inputs, Path('owned-not-read'))

    def test_malformed_bindings_return_issues_without_verifier(self):
        for bindings in (None, {}, [None], [1], [True], ['entry'], [[]], [{}],
                         [{'node': [], 'role': 'entry'}],
                         [{'node': {}, 'role': 'entry'}],
                         [{'node': 'outside', 'role': 'entry'}],
                         [{'node': 'entry', 'role': 'calls'}],
                         [self.leaf['bindings'][0], None]):
            with self.subTest(bindings=bindings):
                self.response['features'][0]['bindings'] = bindings
                result = self.validate()
                self.assertFalse(result['ok'])
                self.assertEqual(result['issues'], ['Only this group entry bindings are allowed'])
        self.verifier.verify_generic_features.assert_not_called()
        self.ai.strict_source.assert_not_called()

    def test_valid_group_still_uses_strict_verifier_and_scoped_graph(self):
        before = copy.deepcopy(self.response)
        result = self.validate()
        self.assertTrue(result['ok'])
        self.assertEqual(self.response, before)
        self.assertEqual(result['anchors'], self.group['bindingEvidence'])
        leaf = result['features'][0]
        for key in ('title', 'summary', 'bindings', 'statements'):
            self.assertEqual(leaf[key], self.leaf[key])
        self.assertEqual(leaf['id'], 'f_' + groups.digest(['g_owned', 0, ['entry']])[:8])
        self.assertEqual(leaf['parent'], 'f_t66mod00')
        self.verifier.verify_generic_features.assert_called_once()
        args, kwargs = self.verifier.verify_generic_features.call_args
        self.assertEqual(args[1]['nodes'], [{'id': 'entry'}])
        self.assertEqual(args[1]['edges'], [{'from': 'entry', 'to': 'entry'}])
        self.assertIs(kwargs['source_factory'], self.ai.strict_source.return_value)
        self.ai.strict_source.assert_called_once_with()

    def test_errors_pending_and_malformed_citations_are_not_accepted(self):
        verify = self.verifier.verify_generic_features
        for status in ({'errors': ['error'], 'summary': {'pending': 0}},
                       {'errors': [], 'summary': {'pending': 1}}):
            with self.subTest(status=status):
                verify.return_value = status
                self.assertEqual(self.validate(), {'ok': False, 'issues': [
                    {'code': 'OWNED_ERROR', 'message': 'Rejected'}]})
        for error in (ValueError, TypeError, KeyError, OSError, AttributeError):
            with self.subTest(error=error):
                verify.side_effect = error('owned invalid citation')
                self.assertEqual(self.validate(), {'ok': False, 'issues': [
                    'Malformed group structure or source citation']})

    def compose(self, ids):
        aggregation = {'domains': [{'title': 'Owned domain', 'modules': [
            {'title': 'Owned module', 'features': ids}]}]}
        results = [{'ok': True, 'features': [copy.deepcopy(self.leaf)],
                    'unassigned': {'entries': [{'node': 'unassigned'}]}}]
        before = copy.deepcopy((results, aggregation, self.inputs))
        data, valid = groups.compose(results, aggregation, self.inputs)
        self.assertEqual((results, aggregation, self.inputs), before)
        output_leaf = next(f for f in data['features'] if f['id'] == self.leaf['id'])
        self.assertEqual({k: v for k, v in output_leaf.items() if k != 'parent'},
                         {k: v for k, v in self.leaf.items() if k != 'parent'})
        self.assertEqual(output_leaf['parent'], data['features'][1]['id'])
        self.assertEqual(data['unassigned'], results[0]['unassigned'])
        return data, valid

    def test_invalid_aggregation_ids_fall_back_deterministically(self):
        expected, _ = self.compose(['unknown'])
        for ids in ([{}], [[]], [None], [1], [True], [['f_owned001']],
                    ['f_owned001', {}], [], ['unknown'], ['f_owned001', 'f_owned001']):
            with self.subTest(ids=ids):
                data, valid = self.compose(ids)
                self.assertFalse(valid)
                self.assertEqual(data, expected)
        self.assertEqual(expected['features'][0]['title'], '已核对功能')
        self.assertEqual(expected['features'][1]['title'], '待业务归并')

    def test_valid_aggregation_preserves_names_and_verified_leaves(self):
        data, valid = self.compose(['f_owned001'])
        self.assertTrue(valid)
        self.assertEqual(data['features'][0]['title'], 'Owned domain')
        self.assertEqual(data['features'][1]['title'], 'Owned module')


if __name__ == '__main__':
    unittest.main()
