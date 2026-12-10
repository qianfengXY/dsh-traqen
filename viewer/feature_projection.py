"""T26 pure presentation projection of explicitly authored feature facts.

No source reads, AI drafting or class-name/title heuristics live here. Verification
is a separate read-only API; absent verification is always shown as pending.
"""
from collections import defaultdict
from copy import deepcopy
import heapq

if __package__:
    from .feature_verify import collect_feature_bindings
else:
    from feature_verify import collect_feature_bindings

LEVELS = ('certain', 'ambiguous', 'unresolved')
RANK = {value: i for i, value in enumerate(LEVELS)}
FLOW = frozenset(('handled_by', 'calls', 'implemented_by', 'registers', 'accesses', 'reads_config'))
KINDS = {'entry': 'entrypoint', 'method': 'symbol', 'table': 'table', 'config': 'config'}


def feature_entry_assignment(index, data):
    """Canonical current entry ownership, independent of pending/model work.

    Only explicit own entry bindings assign an entry. Descendant aggregation,
    method/table reachability and a stale authored ``unassigned`` list cannot
    add owners or resurrect entries absent from the current source index.
    """
    owners = {node['id']: set() for node in index['nodes']
              if node.get('kind') == 'entrypoint' and not node.get('diagnosticOnly')}
    for feature in data.get('features', []):
        for binding in feature.get('bindings', []):
            target = binding.get('node')
            if binding.get('role') == 'entry' and target in owners:
                owners[target].add(feature['id'])
    entry_functions = {entry: sorted(owners[entry]) for entry in sorted(owners)}
    unassigned = [entry for entry, owned in entry_functions.items() if not owned]
    return {'entryFunctions': entry_functions, 'unassignedEntries': unassigned,
            'unassignedEntryCount': len(unassigned)}


def project_features(data, status, index):
    """Return functions/tree/dependency scopes from feature IDs, never documents."""
    features = data.get('features', [])
    by_id = {item['id']: item for item in features}
    if len(by_id) != len(features):
        raise ValueError('Duplicate feature ID')
    children = defaultdict(list)
    for feature in features:
        parent = feature.get('parent')
        if parent is not None and parent not in by_id:
            raise ValueError('Unknown feature parent: ' + str(parent))
        children[parent].append(feature['id'])
    for ids in children.values():
        ids.sort(key=lambda fid: (by_id[fid]['order'], fid))
    levels, order = {}, []

    def visit(fid, depth):
        if fid in levels or depth > 3:
            raise ValueError('Feature tree must be acyclic and at most three levels')
        levels[fid] = depth
        order.append(fid)
        for child in children[fid]:
            visit(child, depth + 1)
    for fid in children[None]:
        visit(fid, 1)
    if len(order) != len(features):
        raise ValueError('Feature tree contains a cycle')

    states = {item['id']: item for item in (status or {}).get('features', [])}
    nodes = {node['id']: node for node in index['nodes'] if not node.get('diagnosticOnly')}
    adjacency, tests = defaultdict(list), defaultdict(list)
    for edge in index['edges']:
        if edge['kind'] in FLOW:
            adjacency[edge['from']].append(edge)
        elif edge['kind'] == 'exercises' and not edge.get('mocked'):
            tests[edge['to']].append(edge)

    def valid_bindings(bindings):
        return [{'kind': item['role'], 'target': item['node']}
                for item in bindings if item.get('role') in KINDS and
                (nodes.get(item.get('node'), {}).get('kind') == KINDS[item['role']] or
                 (item['role'] == 'method' and nodes.get(item.get('node'), {}).get('kind') == 'data_operation'))]

    def facts(bindings):
        # Table/config bindings are facts, not reverse call roots. Method roots
        # get the same complete forward implementation graph as entry roots.
        best = {item['target']: 0 for item in bindings}
        queue = [(rank, nid) for nid, rank in best.items()]
        heapq.heapify(queue)
        while queue:
            rank, source = heapq.heappop(queue)
            if best[source] != rank:
                continue
            for edge in adjacency[source]:
                target = edge['to']
                level = max(rank, RANK[edge['certainty']])
                if level < best.get(target, 3):
                    best[target] = level
                    heapq.heappush(queue, (level, target))
        methods = {nid: rank for nid, rank in best.items() if nodes[nid]['kind'] in ('symbol', 'data_operation')}
        operations = defaultdict(dict)
        for source, rank in methods.items():
            for edge in adjacency[source]:
                if edge['kind'] != 'accesses':
                    continue
                for op in edge.get('operations') or [edge['operation']]:
                    current = operations[edge['to']].get(op, 3)
                    operations[edge['to']][op] = min(current, max(rank, RANK[edge['certainty']]))
        tables = []
        for nid in sorted(best):
            if nodes[nid]['kind'] != 'table':
                continue
            ops = operations[nid]
            table = {'id': nid, 'reach': LEVELS[best[nid]], 'operations': sorted(ops),
                     'operationReach': {op: LEVELS[rank] for op, rank in sorted(ops.items())},
                     'write': 'write' in ops, 'read': 'read' in ops}
            if not ops:
                table['bindingOnly'] = True
            tables.append(table)
        test_targets = defaultdict(dict)
        for mid, rank in methods.items():
            for edge in tests[mid]:
                targets = test_targets[edge['from']]
                targets[mid] = min(targets.get(mid, 3), max(rank, RANK[edge['certainty']]))
        return {'entries': sorted(item['target'] for item in bindings if item['kind'] == 'entry'),
                'methods': sorted(methods),
                'methodReach': {nid: LEVELS[rank] for nid, rank in sorted(methods.items())},
                'tables': tables,
                'configs': sorted(nid for nid in best if nodes[nid]['kind'] == 'config'),
                'tests': [{'id': nid, 'targets': sorted(targets), 'certainty': LEVELS[min(targets.values())],
                           'targetReach': {mid: LEVELS[rank] for mid, rank in sorted(targets.items())}}
                          for nid, targets in sorted(test_targets.items())]}

    functions, dependency_functions = {}, {}
    for fid in order:
        feature = by_id[fid]
        own = valid_bindings(feature.get('bindings', []))
        bindings = valid_bindings(collect_feature_bindings(data, fid, include_descendants=True))
        verified = states.get(fid, {}).get('status') == 'verified'
        reasons = list(states.get(fid, {}).get('reasons', []))
        if not states.get(fid):
            reasons.append('尚无程序核对结果')
        functions[fid] = {'id': fid, 'title': feature['title'], 'file': '', 'sectionKey': None,
                          'featureLevel': levels[fid], 'parent': feature.get('parent'),
                          'order': feature['order'], 'summary': feature.get('summary', ''),
                          'statements': deepcopy(feature.get('statements', [])),
                          'status': 'verified' if verified else 'pending', 'reasons': reasons,
                          'ownDirectBindings': own, 'directBindings': bindings, **facts(bindings)}
        if levels[fid] == 2:
            # T26 relations use only second-level features and their descendant
            # entry roots. Direct method/table/config roots must not widen them.
            entry_bindings = [binding for binding in bindings if binding['kind'] == 'entry']
            dependency_functions[fid] = {'id': fid, 'directBindings': entry_bindings,
                                         **facts(entry_bindings)}

    def tree_node(fid):
        function = functions[fid]
        return {'id': fid, 'functionId': fid, 'type': 'function', 'label': function['title'],
                'level': levels[fid], 'order': function['order'], 'status': function['status'],
                'chainStatus': 'ok' if function['status'] == 'verified' else 'warn',
                'children': [tree_node(child) for child in children[fid]]}
    return functions, [tree_node(fid) for fid in children[None]], dependency_functions
