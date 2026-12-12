"""T88 tiny in-memory differential tests; no Java, source/index I/O or verify.

The reference below freezes the pre-T88 derive body verbatim except its name.
Helpers/validation are shared: T88 deliberately does not change those functions.
The equivalence contract is valid graph input with ordinary evidence mappings
and string file names. Malformed diagnostics (missing evidence/file or unhashable
file names) are not a supported input contract; exception timing is not asserted.
"""
import copy
from collections import defaultdict
import random
import unittest

from viewer.generate import (
    KINDS, LEVELS, RANK, RULE_KINDS, TEST_VERSIONS, derive, evidences,
    groups, overlaps, reachability, validate_graph,
)


def reference_derive(index, *, plugin_safe=False):
    """Compute navigation metadata from explicit graph/evidence only, not code."""
    nodes = validate_graph(index, plugin_safe=plugin_safe)
    adjacency = defaultdict(list)
    for edge in index['edges']:
        if edge['kind'] in KINDS:
            adjacency[edge['from']].append(edge)
    for edges in adjacency.values():
        edges.sort(key=lambda e: (e['to'], e['kind']))
    # Location association is not an inferred call relation. Include diagnostics
    # overlapping a node's evidence or an edge originating at that node.
    locations = {key: list(evidences(node)) for key, node in nodes.items()}
    for edge in index['edges']:
        locations[edge['from']].extend(evidences(edge))
    diagnostics_by_node = {
        key: [i for i, diag in enumerate(index['diagnostics'])
              if any(overlaps(diag['evidence'], ev) for ev in locations[key])]
        for key in sorted(nodes)
    }
    reverse = {key: groups() for key in sorted(nodes)}
    table_entries = {key: {op: groups() for op in ('read', 'write', 'unknown')}
                     for key in sorted(nodes) if nodes[key]['kind'] == 'table'}
    entries = {}
    for key in sorted(nodes):
        if nodes[key]['kind'] != 'entrypoint':
            continue
        best = reachability(key, adjacency)
        reach = groups()
        for target, rank in sorted(best.items()):
            if target == key:
                continue
            reach[LEVELS[rank]].append(target)
            reverse[target][LEVELS[rank]].append(key)
        methods = sorted(n for n in best if nodes[n]['kind'] in ('symbol', 'data_operation'))
        tables = []
        for target in sorted(n for n in best if nodes[n]['kind'] == 'table'):
            # Classify each operation using the path to *that access edge*, not
            # the table's overall best route (a certain read cannot certify write).
            operation_ranks = {}
            for source, rank in best.items():
                for edge in adjacency.get(source, ()):
                    if edge['kind'] != 'accesses' or edge['to'] != target:
                        continue
                    access_rank = max(rank, RANK[edge['certainty']])
                    for op in edge.get('operations') or [edge['operation']]:
                        operation_ranks[op] = min(operation_ranks.get(op, 3), access_rank)
            operation_reach = {op: LEVELS[rank] for op, rank in sorted(operation_ranks.items())}
            tables.append({'id': target, 'reach': LEVELS[best[target]],
                           'operations': sorted(operation_reach), 'operationReach': operation_reach})
            for op, level in operation_reach.items():
                table_entries[target][op][level].append(key)
        related = set(diagnostics_by_node[key])
        for method in methods:
            related.update(diagnostics_by_node[method])
        for edge in index['edges']:
            if edge['from'] == key and edge['kind'] in RULE_KINDS:
                related.update(diagnostics_by_node[edge['to']])
        entries[key] = {'reach': reach, 'methods': methods, 'tables': tables,
                        'diagnostics': sorted(related)}
    files = {ev['file']: {'methods': [], 'entries': groups()} for ev in evidences(index)}
    for key in sorted(nodes):
        node = nodes[key]
        if node['kind'] == 'symbol' and not node.get('diagnosticOnly'):
            files[node['evidence']['file']]['methods'].append(key)
    for file in sorted(files):
        best_entries = {}
        for method in files[file]['methods']:
            for rank, level in enumerate(LEVELS):
                for entry in reverse[method][level]:
                    best_entries[entry] = min(best_entries.get(entry, 3), rank)
        for entry, rank in sorted(best_entries.items()):
            files[file]['entries'][LEVELS[rank]].append(entry)
    result = {'entries': entries, 'reverse': reverse,
              'files': dict(sorted(files.items())), 'tableEntries': table_entries,
              'diagnosticsByNode': diagnostics_by_node}
    if index['schemaVersion'] in TEST_VERSIONS:
        # exercises is intentionally absent from adjacency/reverse/operationReach.
        # It links tests to first production targets, never creates entry reachability.
        tests = {key: {'targets': {'real': [], 'mocked': []},
                       'entries': {'direct': [], 'downstream': []}}
                 for key in sorted(nodes) if nodes[key]['kind'] == 'test'}
        method_tests = {key: {'real': [], 'mocked': []}
                        for key in sorted(nodes) if nodes[key]['kind'] in ('symbol', 'data_operation') and not nodes[key].get('diagnosticOnly')}
        exercise_ranks = {}
        for edge in sorted(index['edges'], key=lambda e: (e['from'], e['to'], e['kind'], e.get('mocked', False))):
            if edge['kind'] == 'exercises':
                category = 'mocked' if edge['mocked'] else 'real'
                tests[edge['from']]['targets'][category].append(edge['to'])
                method_tests[edge['to']][category].append(edge['from'])
                if not edge['mocked']:
                    exercise_ranks[edge['from'], edge['to']] = RANK[edge['certainty']]
        for key, data in entries.items():
            handlers = {edge['to'] for edge in adjacency.get(key, []) if edge['kind'] == 'handled_by'}
            reachable = set(data['methods'])
            entry_ranks = {target: RANK[level] for level, targets in data['reach'].items() for target in targets}
            data['tests'] = {'direct': [], 'downstream': []}
            for test, record in tests.items():
                targets = set(record['targets']['real']) & reachable
                for category, subset in (('direct', targets & handlers), ('downstream', targets - handlers)):
                    if subset:
                        # A certain production path cannot upgrade ambiguous test
                        # dispatch (or vice versa). Overall is the best matched target.
                        target_ranks = {target: max(entry_ranks[target], exercise_ranks[test, target])
                                        for target in sorted(subset)}
                        association = {'targets': sorted(subset), 'certainty': LEVELS[min(target_ranks.values())],
                                       'targetReach': {target: LEVELS[rank] for target, rank in target_ranks.items()}}
                        data['tests'][category].append({'id': test, **association})
                        record['entries'][category].append({'id': key, **association})
        for data in files.values():
            data['tests'] = []
        for key in tests:
            files[nodes[key]['evidence']['file']]['tests'].append(key)
        result.update(tests=tests, methodTests=method_tests)
    return result


def ev(file='A.java', start=10, end=20):
    return {'file': file, 'startLine': start, 'endLine': end}


def node(identifier, kind, location=None, **extra):
    return {'id': identifier, 'kind': kind, 'evidence': location or ev(), **extra}


def edge(source, target, kind='calls', certainty='certain', **extra):
    return {'from': source, 'to': target, 'kind': kind, 'certainty': certainty,
            'origin': 'derived', 'evidence': ev('Edges.java', 1, 2), **extra}


def fixture():
    return {
        'schemaVersion': '0.11.0', 'source': {'testRoots': ['src/test/java']},
        'analyzer': {'name': 'synthetic', 'version': '0.11.0'},
        'nodes': [
            node('entry:z', 'entrypoint', ev('Entry.java')),
            node('entry:a', 'entrypoint', ev('Entry.java')),
            node('entry:none', 'entrypoint', ev('Entry.java')),
            node('a', 'symbol', declarations=[ev(), ev('B.java')]),
            node('b', 'symbol', ev('B.java')),
            node('c', 'symbol', ev('C.java')),
            node('d', 'data_operation', ev('D.java')),
            node('orphan', 'symbol', ev('Orphan.java')),
            node('table:z', 'table', ev('Tables.java')),
            node('table:a', 'table', ev('Tables.java')),
            node('table:orphan', 'table', ev('Tables.java')),
            node('rule:shared', 'rule', ev('Rules.java', 30, 40)),
            node('test:T#run', 'test', ev('src/test/java/T.java', 1, 2),
                 className='T', methodName='run'),
        ],
        'edges': [
            edge('entry:z', 'a', 'handled_by'),
            edge('entry:a', 'a', 'handled_by', 'ambiguous'),
            edge('a', 'b', certainty='ambiguous'),
            edge('b', 'a'),  # cycle
            edge('a', 'c', certainty='unresolved'),
            edge('a', 'd'),
            edge('a', 'table:z', 'accesses', operation='read', operations=[]),
            edge('b', 'table:z', 'accesses', operation='unknown', operations=['write', 'read']),
            edge('c', 'table:z', 'accesses', operation='write'),
            edge('d', 'table:a', 'accesses', 'unresolved', operation='unknown'),
            edge('orphan', 'table:z', 'accesses', operation='write'),
            edge('orphan', 'table:orphan', 'accesses', operation='read'),
            edge('entry:z', 'rule:shared', 'path_rule'),
            edge('entry:z', 'rule:shared', 'job_rule'),
            edge('entry:a', 'rule:shared', 'job_rule'),
            edge('test:T#run', 'a', 'exercises', mocked=False,
                 evidence=ev('src/test/java/T.java', 1, 2)),
        ],
        # Deliberately not file/line sorted. The two identical diagnostics are
        # distinct indices, while matching duplicate locations must not duplicate.
        'diagnostics': [
            {'evidence': ev('B.java', 20, 25)},
            {'evidence': ev('A.java', 1, 10)},
            {'evidence': ev('Other.java', 10, 20)},
            {'evidence': ev('A.java', 20, 22)},
            {'evidence': ev('A.java', 20, 22)},
            {'evidence': ev('A.java', 21, 22)},
            {'evidence': ev('Rules.java', 40, 45)},
            {'evidence': ev('Edges.java', 2, 3)},
        ],
    }


class DeriveIndexesTest(unittest.TestCase):
    def assert_equivalent(self, index, *, plugin_safe=False):
        original = copy.deepcopy(index)
        expected = reference_derive(index, plugin_safe=plugin_safe)
        actual = derive(index, plugin_safe=plugin_safe)
        self.assertEqual(actual, expected)  # whole derived, not a projection
        self.assertEqual(index, original)  # graph/order/evidence never mutated
        return actual

    def test_diagnostic_files_closed_endpoints_dedup_and_original_order(self):
        result = self.assert_equivalent(fixture())
        self.assertEqual(result['diagnosticsByNode']['a'], [0, 1, 3, 4, 7])
        self.assertEqual(result['diagnosticsByNode']['b'], [0, 7])
        self.assertNotIn(2, result['diagnosticsByNode']['a'])
        self.assertNotIn(5, result['diagnosticsByNode']['a'])

    def test_operation_path_max_same_operation_min_fallback_and_table_sort(self):
        result = self.assert_equivalent(fixture())
        tables = result['entries']['entry:z']['tables']
        self.assertEqual([t['id'] for t in tables], ['table:a', 'table:z'])
        self.assertEqual(tables[0]['operationReach'], {'unknown': 'unresolved'})
        self.assertEqual(tables[1]['reach'], 'certain')
        self.assertEqual(tables[1]['operationReach'], {'read': 'certain', 'write': 'ambiguous'})
        self.assertEqual(result['entries']['entry:a']['tables'][1]['operationReach'],
                         {'read': 'ambiguous', 'write': 'ambiguous'})
        self.assertEqual(result['tableEntries']['table:orphan'],
                         {op: groups() for op in ('read', 'write', 'unknown')})

    def test_shared_path_job_rules_set_semantics_and_no_reachability(self):
        result = self.assert_equivalent(fixture())
        for entry in ('entry:a', 'entry:z'):
            self.assertEqual(result['entries'][entry]['diagnostics'].count(6), 1)
            self.assertNotIn('rule:shared', sum(result['entries'][entry]['reach'].values(), []))
        self.assertEqual(result['reverse']['rule:shared'], groups())
        self.assertEqual(result['entries']['entry:none']['diagnostics'], [])
        index = fixture()
        index['edges'] = [e for e in index['edges'] if e['kind'] not in RULE_KINDS]
        result = self.assert_equivalent(index)
        self.assertNotIn(6, result['entries']['entry:z']['diagnostics'])

    def test_empty_graph_diagnostics_and_legacy_without_tests(self):
        index = fixture()
        index['diagnostics'] = []
        self.assert_equivalent(index)
        index['nodes'] = []
        index['edges'] = []
        self.assert_equivalent(index)
        index = fixture()
        index['schemaVersion'] = '0.5'
        index['source'] = {}
        index['nodes'] = [n for n in index['nodes'] if n['kind'] != 'test']
        next(n for n in index['nodes'] if n['id'] == 'd')['kind'] = 'symbol'
        index['edges'] = [e for e in index['edges'] if e['kind'] != 'exercises']
        self.assertNotIn('tests', self.assert_equivalent(index))

    def test_fixed_seed_small_valid_graphs(self):
        rng = random.Random(880031)
        for case in range(100):
            index = fixture()
            for n in index['nodes']:
                if n['kind'] not in ('test',):
                    start = rng.randint(1, 25)
                    n['evidence'] = ev(rng.choice(['A.java', 'B.java', 'C.java']),
                                       start, start + rng.randint(0, 8))
            # Keep valid endpoint kinds and unique edge keys, with independent
            # ranks/aggregated ops, cycles, disconnected sources and shared rules.
            index['edges'] = [e for e in index['edges'] if rng.random() < .8]
            for e in index['edges']:
                e['certainty'] = rng.choice(LEVELS)
                if e['kind'] == 'accesses':
                    e['operation'] = rng.choice(['read', 'write', 'unknown'])
                    e.pop('operations', None)
                    if rng.random() < .7:
                        e['operations'] = rng.sample(['read', 'write', 'unknown'], rng.randrange(4))
            pairs = {(e['from'], e['to'], e['kind']) for e in index['edges']}
            for source in ('a', 'b', 'c', 'd', 'orphan'):
                for target in ('table:a', 'table:z', 'table:orphan'):
                    if (source, target, 'accesses') not in pairs and rng.random() < .3:
                        index['edges'].append(edge(source, target, 'accesses', rng.choice(LEVELS),
                                                   operation=rng.choice(['read', 'write', 'unknown'])))
            index['diagnostics'] = []
            for _ in range(rng.randrange(25)):
                start = rng.randint(1, 30)
                index['diagnostics'].append({'evidence': ev(
                    rng.choice(['A.java', 'B.java', 'C.java', 'Edges.java', 'NoNode.java']),
                    start, start + rng.randint(0, 8))})
            rng.shuffle(index['nodes'])
            rng.shuffle(index['edges'])
            rng.shuffle(index['diagnostics'])
            with self.subTest(case=case):
                self.assert_equivalent(index, plugin_safe=bool(case % 2))


if __name__ == '__main__':
    unittest.main()

