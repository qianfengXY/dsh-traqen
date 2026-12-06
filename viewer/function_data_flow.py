"""T22b exclusive-write-point relations from unchanged production facts.

This pure projection does not open source files, run corpus code, or extend the
legacy workbench graph. Every edge index addresses the original index['edges'].
"""
from collections import defaultdict
from copy import deepcopy

if __package__:
    from .function_dependencies import (ENDPOINTS, FLOW, LEVELS, RANK, _certainty,
                                        _edge_ref, _evidences, _search, _stable,
                                        derive_function_dependencies, flow_endpoints)
else:
    from function_dependencies import (ENDPOINTS, FLOW, LEVELS, RANK, _certainty,
                                       _edge_ref, _evidences, _search, _stable,
                                       derive_function_dependencies, flow_endpoints)


ORIGIN = 'derived:function_data_flow'


def _root_levels(functions, nodes, edges, handlers):
    """Independently guard the optional T20 roots cache against wider roots.

    This only checks explicit method bindings / that entry's valid handled_by;
    it never inspects function.methods, table accessors, or derived closures.
    """
    result = {}
    for fid, function in sorted(functions.items()):
        levels = {}
        direct = {(item['kind'], item['target']) for item in function.get('directBindings', [])}
        for kind, target in sorted(direct):
            if kind == 'method' and nodes.get(target, {}).get('kind') == 'symbol':
                levels[target] = 0
            elif kind == 'entry' and nodes.get(target, {}).get('kind') == 'entrypoint':
                for ref in handlers.get(target, ()):
                    edge = edges[ref]
                    levels[edge['to']] = min(levels.get(edge['to'], 3), RANK[edge['certainty']])
        result[fid] = levels
    return result


def _checked_roots(roots, levels):
    """Accept only the complete strict root set, with its actual resolution rank."""
    if set(roots) != set(levels):
        raise ValueError('roots must be the strict function-dependency roots for these functions')
    for fid, expected in levels.items():
        actual = roots[fid]
        ids = [root['id'] for root in actual]
        if len(ids) != len(set(ids)) or set(ids) != set(expected):
            raise ValueError('roots must match explicit entry handlers or directly bound methods: ' + fid)
        for root in actual:
            rank = expected[root['id']]
            if root['bottleneck'] != LEVELS[rank] or root['certainty'] != _certainty(rank):
                raise ValueError('root certainty must retain explicit binding resolution: ' + fid)
    # Do not retain aliases into a caller-provided roots projection.
    return {fid: sorted(deepcopy(roots[fid]), key=lambda root: root['id']) for fid in sorted(levels)}


def _side(root, binding, path, access_index, level, edges):
    access = edges[access_index]
    indexes = (*path, access_index)
    path_rank = max((RANK[edges[i]['certainty']] for i in indexes), default=0)
    callbacks = [_edge_ref(i, edges) for i in path if edges[i]['kind'] == 'registers']
    return {'root': root, 'method': access['from'],
            'nodes': [root, *[edges[i]['to'] for i in indexes]],
            'edgeIndexes': list(indexes), 'accessEdgeIndex': access_index,
            'accessEdge': _edge_ref(access_index, edges),
            'evidence': deepcopy(access.get('evidence')), 'evidences': _evidences(access),
            'certainty': _certainty(level), 'bottleneck': LEVELS[level],
            'rootBindings': deepcopy(binding['bindings']),
            'rootCertainty': binding['certainty'], 'rootBottleneck': binding['bottleneck'],
            'pathCertainty': _certainty(path_rank), 'pathBottleneck': LEVELS[path_rank],
            'viaCallback': bool(callbacks), 'triggers': callbacks}


def _write_suffixes(adjacency, accesses, edges, edge_keys):
    """Enumerate calls -> implemented_by* -> write-access terminal motifs.

    Dispatch declarations and callback registrations are not direct calls.
    Enumerating the terminal motif separately from root searches preserves ALL
    write points, including those hidden by a better route to the same holder.
    Each dispatch target retains every exact bottleneck rank, just like _search.
    """
    dispatch = {method: [i for i in refs if edges[i]['kind'] == 'implemented_by']
                for method, refs in adjacency.items()}
    searches, suffixes = {}, defaultdict(list)
    for caller, refs in sorted(adjacency.items()):
        for call_index in refs:
            call = edges[call_index]
            if call['kind'] != 'calls':
                continue
            target = call['to']
            if target not in searches:
                searches[target] = _search(target, dispatch, edges, edge_keys)
            for (holder, _), (_, _, path) in sorted(searches[target].items()):
                for access_index in accesses.get(holder, ()):
                    if edges[access_index]['operation'] != 'write':
                        continue
                    suffix = (call_index, *path, access_index)
                    rank = max(RANK[edges[i]['certainty']] for i in suffix)
                    keys = tuple(edge_keys[i] for i in suffix)
                    suffixes[caller].append((holder, access_index, suffix, rank, keys))
    return suffixes


def _write_point(method, holder, call_index, dispatch, nodes):
    return {'method': method, 'holder': holder,
            'mode': 'root_self' if call_index is None else 'direct_call',
            'edgeIndex': call_index, 'evidence': deepcopy(nodes[method].get('evidence')),
            'dispatchEdgeIndexes': list(dispatch)}


def derive_function_data_flow(index, functions, roots=None):
    """Return roots, merged ordered relations, indexes and unknown diagnostics.

    Optional roots is the output of derive_function_dependencies on these same
    unchanged inputs. The strict root set and resolution rank are checked even
    when this cache is supplied. For each writer/reader/table enumerate every
    reachable write point, filter points reachable by the reader, then choose
    the strongest complete write path, shortest, stable. Select reads separately.
    Only accesses.operation == 'write' / 'read' counts; operations is not used.
    """
    nodes = {node['id']: node for node in index['nodes']}
    edges = index['edges']
    edge_keys = [_stable(edge) for edge in edges]
    adjacency, handlers, accesses = defaultdict(list), defaultdict(list), defaultdict(list)
    raw_unknown, eligible_unknown = [], []
    for i, edge in enumerate(edges):
        kind = edge['kind']
        if kind == 'accesses' and edge.get('operation') == 'unknown':
            raw_unknown.append(i)
        if edge.get('mocked'):
            continue
        endpoints = (nodes.get(edge['from'], {}).get('kind'), nodes.get(edge['to'], {}).get('kind'))
        if kind in FLOW and flow_endpoints(kind, endpoints):
            adjacency[edge['from']].append(i)
            if kind == 'handled_by':
                handlers[edge['from']].append(i)
        elif kind == 'accesses' and endpoints in (('symbol', 'table'), ('data_operation', 'table')):
            if edge.get('operation') in ('write', 'read', 'unknown'):
                accesses[edge['from']].append(i)
                if edge['operation'] == 'unknown':
                    eligible_unknown.append(i)
    for refs in adjacency.values():
        refs.sort(key=lambda i: (edge_keys[i], i))

    levels = _root_levels(functions, nodes, edges, handlers)
    if roots is None:
        roots = derive_function_dependencies(index, functions)['roots']
    roots = _checked_roots(roots, levels)
    owners = defaultdict(dict)
    for fid, values in roots.items():
        for binding in values:
            owners[binding['id']][fid] = binding

    # Cache one search per distinct root. Each node retains separate exact
    # bottleneck states: a weak access/root can equalize prefixes of different
    # strengths, in which case the shorter formerly-weaker prefix must survive.
    suffixes = _write_suffixes(adjacency, accesses, edges, edge_keys)
    selected, writes_by_point = {}, defaultdict(dict)
    root_writes, attributed_writes = {}, set()
    reachable = {fid: set() for fid in sorted(functions)}
    unknown_by_function = {fid: set() for fid in sorted(functions)}
    for root, root_owners in sorted(owners.items()):
        states = _search(root, adjacency, edges, edge_keys)
        # The reader's full method reach includes zero length and all ranks.
        # Point identity, unlike the obsolete root-inclusive condition, depends
        # on the terminal call motif, not on a single best path to its holder.
        for fid in root_owners:
            reachable[fid].update(method for method, _ in states)
        for (method, rank), (length, keys, path) in sorted(states.items()):
            for access_index in accesses.get(method, ()):
                access = edges[access_index]
                operation, table = access['operation'], access['to']
                if operation == 'unknown':
                    for fid in root_owners:
                        unknown_by_function[fid].add(access_index)
                    continue
                path_rank = max(rank, RANK[access['certainty']])
                for fid, binding in sorted(root_owners.items()):
                    level = max(levels[fid][root], path_rank)
                    score = (level, length + 1, root, method,
                             keys + (edge_keys[access_index],), path + (access_index,))
                    key = fid, table, operation
                    better_global = key not in selected or score < selected[key][0]
                    write_key = fid, root, access_index
                    better_root = (operation == 'write' and
                                   (write_key not in root_writes or score < root_writes[write_key][0]))
                    # If the holder is ANY explicit A root, all paths to this
                    # holder use root_self; entering it never creates extra points.
                    points = writes_by_point[fid, table]
                    better_point = (operation == 'write' and method in levels[fid] and
                                    (method not in points or score < points[method][0]))
                    if better_global or better_root or better_point:
                        candidate = score, _side(root, binding, path, access_index, level, edges)
                        if better_global:
                            selected[key] = candidate
                        if better_root:
                            root_writes[write_key] = candidate
                        if better_point:
                            points[method] = (*candidate, _write_point(method, method, None, (), nodes))
                    if operation == 'write' and method in levels[fid]:
                        attributed_writes.add(write_key)

            # Enumerate every reachable call point and every dispatch/access
            # suffix, even if another terminal call gives a better holder path.
            for holder, access_index, suffix, suffix_rank, suffix_keys in suffixes.get(method, ()):
                table = edges[access_index]['to']
                full_path = path + suffix
                path_rank = max(rank, suffix_rank)
                for fid, binding in sorted(root_owners.items()):
                    if holder in levels[fid]:
                        continue  # The explicit-root exception is authoritative.
                    attributed_writes.add((fid, root, access_index))
                    level = max(levels[fid][root], path_rank)
                    score = (level, length + len(suffix), root, holder,
                             keys + suffix_keys, full_path)
                    points = writes_by_point[fid, table]
                    if method not in points or score < points[method][0]:
                        side = _side(root, binding, full_path[:-1], access_index, level, edges)
                        point = _write_point(method, holder, suffix[0], suffix[1:-1], nodes)
                        points[method] = score, side, point

    by_table = {}
    for fid, table, operation in sorted(selected):
        data = by_table.setdefault(table, {'writers': [], 'readers': [], 'records': [], 'highFrequency': False})
        data['writers' if operation == 'write' else 'readers'].append(fid)
    pairs = defaultdict(list)
    for table, data in sorted(by_table.items()):
        # Writers/readers were built in function-ID order and contain each
        # function once per operation, including tables producing no relation.
        data['highFrequency'] = len(data['writers']) >= 5 and len(data['readers']) >= 5
        for writer in data['writers']:
            for reader in data['readers']:
                if writer == reader:
                    continue
                # Filter per pair AND per table over ALL reachable write points.
                # A shared globally best write must not hide an exclusive point
                # reached by an alternate (even weaker/longer) path from any root.
                eligible = [candidate for point, candidate in writes_by_point[writer, table].items()
                            if point not in reachable[reader]]
                if not eligible:
                    continue
                write_score, write, point = min(eligible, key=lambda candidate: candidate[0])
                read_score, read = selected[reader, table, 'read']
                level = max(write_score[0], read_score[0])
                pairs[writer, reader].append((level, {'id': table, 'certainty': _certainty(level),
                                                       'write': deepcopy(write), 'read': deepcopy(read),
                                                       'writePoint': deepcopy(point)}))

    records = []
    outgoing = {fid: [] for fid in sorted(functions)}
    incoming = {fid: [] for fid in sorted(functions)}
    involved_functions, involved_tables = set(), set()
    for (writer, reader), tables in sorted(pairs.items()):
        ref = len(records)
        record = {'from': writer, 'to': reader, 'kind': 'function_data_flow', 'origin': ORIGIN,
                  'certainty': _certainty(min(level for level, _ in tables)),
                  'tables': [table for _, table in tables]}
        records.append(record)
        outgoing[writer].append(ref)
        incoming[reader].append(ref)
        involved_functions.update((writer, reader))
        for table in record['tables']:
            involved_tables.add(table['id'])
            by_table[table['id']]['records'].append(ref)

    reachable_unknown = sorted(set().union(*unknown_by_function.values()))
    excluded_unknown = {'rawEdgeCount': len(raw_unknown), 'rawEdgeIndexes': raw_unknown,
                        'eligibleEdgeCount': len(eligible_unknown), 'eligibleEdgeIndexes': eligible_unknown,
                        'reachableEdgeCount': len(reachable_unknown), 'reachableEdgeIndexes': reachable_unknown,
                        'functionOccurrences': sum(len(refs) for refs in unknown_by_function.values()),
                        'byFunction': {fid: sorted(refs) for fid, refs in unknown_by_function.items()}}
    missing_write_points = [
        {'function': fid, 'root': root, 'holder': edges[access_index]['from'],
         'table': edges[access_index]['to'], 'accessEdgeIndex': access_index,
         'reason': 'no_actual_call_before_terminal_dispatch', 'write': deepcopy(candidate[1])}
        for (fid, root, access_index), candidate in sorted(root_writes.items())
        if (fid, root, access_index) not in attributed_writes]
    return {'roots': roots, 'records': records, 'outgoing': outgoing, 'incoming': incoming,
            'byTable': {table: data for table, data in sorted(by_table.items())},
            'writePointDiagnostics': {'missingCount': len(missing_write_points),
                                      'missing': missing_write_points},
            'summary': {'total': len(records),
                        'certain': sum(record['certainty'] == 'certain' for record in records),
                        'ambiguous': sum(record['certainty'] == 'ambiguous' for record in records),
                        'involvedFunctions': len(involved_functions), 'involvedTables': len(involved_tables),
                        'excludedUnknownAccesses': len(reachable_unknown)},
            'excludedUnknown': excluded_unknown}
