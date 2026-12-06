"""T20 function dependencies from explicit bindings and raw production flow only.

This pure projection neither opens source files nor mutates its inputs. All edge
indexes address the unchanged ``index['edges']`` array, not a workbench graph.
"""
from collections import defaultdict
from copy import deepcopy
import heapq
import json


LEVELS = ('certain', 'ambiguous', 'unresolved')
RANK = {name: rank for rank, name in enumerate(LEVELS)}
FLOW = frozenset(('handled_by', 'calls', 'implemented_by', 'registers'))
ENDPOINTS = {'handled_by': ('entrypoint', 'symbol'),
             'calls': ('symbol', 'symbol'),
             'implemented_by': ('symbol', 'symbol'),
             'registers': ('symbol', 'symbol')}
ORIGIN = 'derived:function_depends_on'


def flow_endpoints(kind, endpoints):
    # Data operations are ordinary terminal method nodes, not adapter-specific.
    if kind == 'calls':
        endpoints = tuple('symbol' if item == 'data_operation' else item for item in endpoints)
    return endpoints == ENDPOINTS.get(kind)


def _certainty(rank):
    # Keep unresolved weaker during minimax selection, but never publish it as
    # a third kind of dependency: every non-certain dependency is ambiguous.
    return 'certain' if rank == 0 else 'ambiguous'


def _stable(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=True)


def _evidences(edge):
    """Copy only supplied source locations; do not synthesize call positions."""
    values = ([edge['evidence']] if 'evidence' in edge else []) + edge.get('evidences', [])
    unique = {_stable(value): value for value in values}
    return [deepcopy(unique[key]) for key in sorted(unique)]


def _search(start, adjacency, edges, edge_keys):
    """Shortest canonical path for EACH exact minimax rank at each node.

    A single (rank, length) label per node is insufficient: an ambiguous final
    edge can make a short ambiguous prefix preferable to a long certain one.
    Separate labels preserve both candidates until the final edge is known.
    """
    best = {(start, 0): (0, (), ())}
    queue = [(0, 0, (), start, ())]
    while queue:
        rank, length, keys, source, path = heapq.heappop(queue)
        if best.get((source, rank)) != (length, keys, path):
            continue
        for edge_index in adjacency.get(source, ()):
            edge = edges[edge_index]
            target = edge['to']
            next_rank = max(rank, RANK[edge['certainty']])
            score = (length + 1, keys + (edge_keys[edge_index],), path + (edge_index,))
            previous = best.get((target, next_rank))
            if previous is None or score < previous:
                best[target, next_rank] = score
                heapq.heappush(queue, (next_rank, score[0], score[1], target, score[2]))
    return best


def _path(start, indexes, edges):
    rank = max((RANK[edges[i]['certainty']] for i in indexes), default=0)
    return {'nodes': [start, *[edges[i]['to'] for i in indexes]],
            'edgeIndexes': list(indexes), 'certainty': _certainty(rank),
            'bottleneck': LEVELS[rank]}


def _prefixes(start, target, states, edges):
    candidates = [(rank, *states[target, rank]) for rank in range(3) if (target, rank) in states]
    best = min(candidates)
    certain = states.get((target, 0))
    return (_path(start, certain[2], edges) if certain is not None else None,
            _path(start, best[3], edges))


def _edge_ref(index, edges):
    return {'edgeIndex': index, **deepcopy(edges[index])}


def _proof(a_root, b_root, a_binding, b_binding, path, states, edges):
    final_index = path[-1]
    final = edges[final_index]
    # implemented_by evidence is a declaration/dispatch fact, not the source
    # invocation. Walk only the trailing dispatch chain to the real invocation.
    call_offset = len(path) - 1
    while call_offset >= 0 and edges[path[call_offset]]['kind'] == 'implemented_by':
        call_offset -= 1
    call_index = path[call_offset] if call_offset >= 0 else None
    call_site = _edge_ref(call_index, edges) if call_index is not None else None
    caller = call_site['from'] if call_site is not None else None
    if caller is not None:
        certain_prefix, best_prefix = _prefixes(a_root, caller, states, edges)
        actual_prefix = _path(a_root, path[:call_offset], edges)
        explanation = (None if certain_prefix is not None else
                       'No all-certain A-root-to-caller prefix exists; bestPrefix is the best ambiguous prefix.')
    else:
        certain_prefix = best_prefix = actual_prefix = None
        explanation = ('The entering edge is interface dispatch without a preceding invocation; '
                       'no actual caller or source call position is available.')
    callbacks = [_edge_ref(i, edges) for i in path if edges[i]['kind'] == 'registers']
    result = {'aRoot': a_root, 'bRoot': b_root,
              'aRootCertainty': a_binding['certainty'], 'bRootCertainty': b_binding['certainty'],
              'aRootBindings': deepcopy(a_binding['bindings']),
              'bRootBindings': deepcopy(b_binding['bindings']),
              'nodes': [a_root, *[edges[i]['to'] for i in path]],
              'edgeIndexes': list(path),
              'pathCertainty': _path(a_root, path, edges)['certainty'],
              'pathBottleneck': _path(a_root, path, edges)['bottleneck'],
              'entryEdgeIndex': final_index, 'entryEdge': _edge_ref(final_index, edges),
              'callSite': call_site, 'caller': caller,
              'dispatchEdgeIndexes': [i for i in path if edges[i]['kind'] == 'implemented_by'],
              'certainPrefix': certain_prefix, 'bestPrefix': best_prefix,
              'actualPrefix': actual_prefix,
              'missingCertainPrefix': certain_prefix is None,
              'prefixExplanation': explanation,
              'viaCallback': bool(callbacks), 'triggers': callbacks}
    # No invented trigger for a registers edge whose original index has none.
    # Each trigger entry contains the original edgeIndex and actual trigger, if
    # supplied, so the UI can say "via callback" even without a named trigger.
    if call_site is not None and 'evidence' in call_site:
        result['callSiteEvidences'] = _evidences(call_site)
    return result


def derive_function_dependencies(index, functions):
    """Return JSON-ready roots, directed records, indexes and strict diagnostics.

    Only ``function.directBindings`` can establish roots. Entry roots are that
    exact entry's handled_by symbol targets, method roots are the bound symbols,
    and table bindings have none. Root-resolution certainty participates in the
    minimax score on both sides; metadata retains the original three levels.

    A != B and an actual nonempty flow path entering B's root are mandatory.
    Shared roots alone are diagnostic, never zero-length code calls. A genuine
    cycle back into a shared root DOES satisfy the nonempty-path requirement.
    """
    nodes = {node['id']: node for node in index['nodes']}
    edges = index['edges']
    edge_keys = [_stable(edge) for edge in edges]
    adjacency, incoming, handlers = defaultdict(list), defaultdict(list), defaultdict(list)
    for i, edge in enumerate(edges):
        kind = edge['kind']
        if kind not in FLOW or edge.get('mocked'):
            continue
        if not flow_endpoints(kind, (nodes.get(edge['from'], {}).get('kind'), nodes.get(edge['to'], {}).get('kind'))):
            continue
        adjacency[edge['from']].append(i)
        incoming[edge['to']].append(i)
        if kind == 'handled_by':
            handlers[edge['from']].append(i)
    for refs in adjacency.values():
        refs.sort(key=lambda i: (edge_keys[i], i))

    roots, root_ranks, owners = {}, {}, defaultdict(dict)
    for fid, function in sorted(functions.items()):
        bindings = defaultdict(dict)
        direct = {(item['kind'], item['target']) for item in function.get('directBindings', [])}
        for kind, target in sorted(direct):
            if kind == 'method' and nodes.get(target, {}).get('kind') == 'symbol':
                bindings[target][kind, target] = {'kind': kind, 'target': target,
                                                 'certainty': 'certain', 'bottleneck': 'certain',
                                                 'edgeIndexes': [], 'evidences': []}
            elif kind == 'entry' and nodes.get(target, {}).get('kind') == 'entrypoint':
                for i in sorted(handlers.get(target, ()), key=lambda ref: (edge_keys[ref], ref)):
                    edge, key = edges[i], (kind, target)
                    record = bindings[edge['to']].setdefault(
                        key, {'kind': kind, 'target': target, 'certainty': 'ambiguous',
                              'bottleneck': 'unresolved', 'edgeIndexes': [], 'evidences': []})
                    rank = min(RANK[record['bottleneck']], RANK[edge['certainty']])
                    record.update(certainty=_certainty(rank), bottleneck=LEVELS[rank])
                    record['edgeIndexes'].append(i)
                    record['evidences'] = _evidences({'evidences': record['evidences'] + _evidences(edge)})
        roots[fid] = []
        root_ranks[fid] = {}
        for root, by_binding in sorted(bindings.items()):
            values = [value for _, value in sorted(by_binding.items())]
            rank = min(RANK[value['bottleneck']] for value in values)
            record = {'id': root, 'certainty': _certainty(rank), 'bottleneck': LEVELS[rank], 'bindings': values}
            roots[fid].append(record)
            root_ranks[fid][root] = rank
            owners[root][fid] = record

    # Preserve shared roots independently of whether a real returning cycle
    # also creates directed records for these same two functions.
    shared_pairs = defaultdict(list)
    for root, functions_at_root in sorted(owners.items()):
        ids = sorted(functions_at_root)
        for i, left in enumerate(ids):
            for right in ids[i + 1:]:
                shared_pairs[left, right].append(root)
    shared = [{'from': left, 'to': right, 'roots': values, 'symmetric': True,
               'reason': 'shared_root_alone_is_not_a_call'}
              for (left, right), values in sorted(shared_pairs.items())]

    selected = {}
    for a_root, a_functions in sorted(owners.items()):
        states = _search(a_root, adjacency, edges, edge_keys)
        for b_root, b_functions in sorted(owners.items()):
            # Enumerating an actual FINAL edge (rather than just node reach)
            # preserves real cycles into the starting root and rejects length 0.
            for last in incoming.get(b_root, ()):
                entering = edges[last]
                for rank in range(3):
                    prefix = states.get((entering['from'], rank))
                    if prefix is None:
                        continue
                    length, keys, indexes = prefix
                    path_rank = max(rank, RANK[entering['certainty']])
                    path = indexes + (last,)
                    for left, a_binding in sorted(a_functions.items()):
                        for right, b_binding in sorted(b_functions.items()):
                            if left == right:
                                continue
                            level = max(root_ranks[left][a_root], path_rank, root_ranks[right][b_root])
                            score = (level, length + 1, a_root, b_root, keys + (edge_keys[last],), path)
                            pair = left, right
                            if pair in selected and selected[pair][0] <= score:
                                continue
                            proof = _proof(a_root, b_root, a_binding, b_binding, path, states, edges)
                            record = {'from': left, 'to': right, 'kind': 'function_depends_on',
                                      'certainty': _certainty(level), 'origin': ORIGIN, 'proof': proof}
                            source = proof['callSite'] or proof['entryEdge']
                            if 'evidence' in source:
                                record['evidence'] = deepcopy(source['evidence'])
                                record['evidences'] = _evidences(source)
                            selected[pair] = score, record

    records = [record for _, (_, record) in sorted(selected.items())]
    outgoing = {fid: [] for fid in sorted(functions)}
    incoming_by_function = {fid: [] for fid in sorted(functions)}
    involved = set()
    for i, record in enumerate(records):
        outgoing[record['from']].append(i)
        incoming_by_function[record['to']].append(i)
        involved.update((record['from'], record['to']))
    return {'roots': roots, 'records': records, 'outgoing': outgoing, 'incoming': incoming_by_function,
            'sharedRootPairs': shared,
            'summary': {'total': len(records),
                        'certain': sum(record['certainty'] == 'certain' for record in records),
                        'ambiguous': sum(record['certainty'] == 'ambiguous' for record in records),
                        'involvedFunctions': len(involved), 'functionCount': len(functions),
                        'functionsWithRoots': sum(bool(values) for values in roots.values()),
                        'sharedRootPairs': len(shared),
                        'viaCallback': sum(record['proof']['viaCallback'] for record in records),
                        'origin': ORIGIN,
                        'boundary': 'A nonempty raw flow path entering a B root is required; shared roots alone never imply a call.'}}
