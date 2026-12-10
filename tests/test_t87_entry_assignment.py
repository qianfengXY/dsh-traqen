"""T87 pure ownership regressions; no model, corpus execution or cache reads."""
from copy import deepcopy
import json
from pathlib import Path
import unittest

# OWN SYNTHETIC helper closure, extracted from pinned source definitions only.
EV = {'file': 'src/main/java/C.java', 'startLine': 1, 'endLine': 8}

def edge(a, b, kind='calls', certainty='certain', **extra):
    return {'from': a, 'to': b, 'kind': kind, 'origin': 'derived',
            'certainty': certainty, 'evidence': dict(EV), **extra}

def fixture():
    nodes = [{'id': 'http:GET /x', 'kind': 'entrypoint', 'httpMethod': 'GET',
              'path': '/x', 'pathResolved': True, 'declaredPath': '/x', 'certainty': 'certain',
              'declaredIn': dict(EV), 'declarations': [dict(EV)]}]
    nodes += [{'id': name, 'kind': 'symbol', 'symbolKind': 'method',
               'className': 'C', 'methodName': name, 'paramTypes': [], 'evidence': dict(EV)}
              for name in ['a', 'b', 'c', 'd', 'orphan']]
    nodes += [{'id': 't', 'kind': 'table', 'name': 't', 'evidence': dict(EV)},
              {'id': 'rule:r', 'kind': 'rule', 'evidence': dict(EV), 'basis': [dict(EV, snippet='class C')]}]
    return {'schemaVersion': '0.2', 'source': {'repo': 'https://example.invalid/repo', 'commit': '0'*40,
            'lombokConfigs': [{'file': 'lombok.config', 'sha256': '0'*64}]},
            'analyzer': {'name': 'traqen-analyzer-java', 'version': '0.2.0'}, 'nodes': nodes,
            'edges': [edge('http:GET /x', 'a', 'handled_by'), edge('a', 'b'), edge('b', 'a'),
                      edge('a', 'c', certainty='ambiguous'), edge('c', 'd', certainty='unresolved'),
                      edge('b', 't', 'accesses', operation='read'),
                      edge('c', 't', 'accesses', operation='write'),
                      edge('http:GET /x', 'rule:r', 'path_rule')],
            'diagnostics': [{'code': 'CALL_UNRESOLVED', 'message': 'no fabricated target',
                             'evidence': dict(EV), 'expression': 'unknown()', 'reason': 'SYMBOL_UNSOLVED'}]}

def feature_fixture():
    index = fixture()
    index['source']['scanRoots'] = ['src/main/java']
    def feature(fid, parent, order, bindings=()):
        return {'id': fid, 'parent': parent, 'order': order, 'title': fid,
                'summary': 'Explicit AI-authored summary, not a class-name heuristic',
                'statements': [{'text': '<safe>', 'evidence': [
                    {'type': 'code', 'file': 'src/main/java/C.java', 'startLine': 1, 'endLine': 2},
                    {'type': 'material', 'file': 'docs/example.md', 'startLine': 2, 'endLine': 3}]}],
                'bindings': [{'node': node, 'role': role} for node, role in bindings]}
    features = [feature('f_00000001', None, 1),
                feature('f_00000002', 'f_00000001', 1),
                feature('f_00000003', 'f_00000002', 1, [('http:GET /x', 'entry')]),
                feature('f_00000004', 'f_00000002', 2, [('c', 'method')]),
                feature('f_00000005', 'f_00000001', 2, [('orphan', 'method')])]
    data = {'schemaVersion': '0.1', 'features': features, 'unassigned': {'entries': []}}
    status = {'features': [{'id': f['id'], 'status': 'verified', 'reasons': []} for f in features]}
    return index, data, status

from viewer.feature_projection import feature_entry_assignment
from viewer.generate import derive
from viewer.workbench import derive_workbench

ROOT = Path(__file__).resolve().parents[1]


class EntryAssignmentTests(unittest.TestCase):
    def test_only_current_explicit_own_entry_bindings_assign_http_and_jobs(self):
        index = {'nodes': [{'id': name, 'kind': 'entrypoint', **extra} for name, extra in [
            ('http:GET /a', {}), ('http:GET /b', {}), ('job:nightly', {'protocol': 'job'}),
            ('http:GET /diagnostic', {'diagnosticOnly': True})]] + [
                {'id': 'method', 'kind': 'symbol'}, {'id': 'table', 'kind': 'table'}]}
        data = {'features': [
            {'id': 'parent', 'bindings': []},
            {'id': 'leaf-b', 'parent': 'parent', 'bindings': [
                {'node': 'http:GET /a', 'role': 'entry'},
                {'node': 'http:GET /a', 'role': 'entry'},
                {'node': 'http:GET /deleted', 'role': 'entry'},
                {'node': 'http:GET /diagnostic', 'role': 'entry'},
                {'node': 'table', 'role': 'entry'},
                {'node': 'method', 'role': 'method'}]},
            {'id': 'leaf-a', 'bindings': [{'node': 'http:GET /a', 'role': 'entry'},
                                        {'node': 'http:GET /b', 'role': 'method'}]}],
                'unassigned': {'entries': ['http:GET /a', 'http:GET /deleted']}}
        before = deepcopy((index, data))
        expected = {'entryFunctions': {'http:GET /a': ['leaf-a', 'leaf-b'],
                                      'http:GET /b': [], 'job:nightly': []},
                    'unassignedEntries': ['http:GET /b', 'job:nightly'],
                    'unassignedEntryCount': 2}
        self.assertEqual(expected, feature_entry_assignment(index, data))
        self.assertEqual(before, (index, data))
        index['nodes'].reverse()
        data['features'].reverse()
        self.assertEqual(expected, feature_entry_assignment(index, data))

    def test_workbench_uses_exact_canonical_collection_after_assignment_changes(self):
        index, data, status = feature_fixture()
        for bindings, expected in [([], ['http:GET /x']),
                                   ([{'node': 'http:GET /x', 'role': 'entry'}], [])]:
            with self.subTest(bindings=bindings):
                data['features'][2]['bindings'] = bindings
                # A stale authored list is not a second counting implementation.
                data['unassigned']['entries'] = ['http:GET /deleted']
                assignment = feature_entry_assignment(index, data)
                workbench = derive_workbench(index, derive(index), feature_data=data, feature_status=status)
                self.assertEqual(expected, assignment['unassignedEntries'])
                self.assertEqual(len(expected), assignment['unassignedEntryCount'])
                for field, value in assignment.items():
                    self.assertEqual(value, workbench[field], field)

    def test_added_deleted_and_job_entries_follow_current_index_only(self):
        index = {'nodes': [{'id': 'http:GET /old', 'kind': 'entrypoint'}]}
        data = {'features': [{'id': 'leaf', 'bindings': [{'node': 'http:GET /old', 'role': 'entry'}]}]}
        self.assertEqual(0, feature_entry_assignment(index, data)['unassignedEntryCount'])
        index['nodes'] = [{'id': 'job:new', 'kind': 'entrypoint', 'protocol': 'job'}]
        self.assertEqual(['job:new'], feature_entry_assignment(index, data)['unassignedEntries'])
        data['features'][0]['bindings'].append({'node': 'job:new', 'role': 'entry'})
        self.assertEqual({'job:new': ['leaf']}, feature_entry_assignment(index, data)['entryFunctions'])
        index['nodes'] = []
        self.assertEqual([], feature_entry_assignment(index, data)['unassignedEntries'])

    def test_own_synthetic_protocol_reproduces_79_bound_plus_one_unassigned(self):
        # OWN SYNTHETIC fixed protocol data; no model response/corpus/result input.
        data = {'schemaVersion': '0.1', 'features': [{'id': 'OWN_SYNTHETIC_T87',
                'bindings': [{'node': f'http:GET /OWN_SYNTHETIC/t87/{i:02d}', 'role': 'entry'}
                             for i in range(79)]}], 'unassigned': {'entries': ['http:GET /admin/test']}}
        observed = {'entries': [{'node': 'http:GET /admin/test', 'fixture': 'OWN SYNTHETIC'}]}
        bound = {b['node'] for f in data['features'] for b in f['bindings'] if b['role'] == 'entry'}
        entries = bound | {row['node'] for row in observed['entries']}
        index = {'nodes': [{'id': entry, 'kind': 'entrypoint'} for entry in sorted(entries)]}
        assignment = feature_entry_assignment(index, data)
        self.assertEqual(79, len(bound))
        self.assertEqual(80, len(assignment['entryFunctions']))
        self.assertEqual(['http:GET /admin/test'], assignment['unassignedEntries'])
        self.assertEqual(1, assignment['unassignedEntryCount'])


if __name__ == '__main__':
    unittest.main()
