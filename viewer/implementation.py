"""T16 directed implementation views over supplied graph facts only.

No source/corpus files are opened, no production closure is extended. Function
methodReach is the authority for methods; direct bindings provide roots, never
reverse-derive an entry. Edge indexes refer to the unchanged graph.edges array.
The browser selector has the same frozen-fixture contract as select_implementation.
"""
from collections import defaultdict, deque


CALL_KINDS = frozenset(('calls', 'implemented_by', 'registers'))
SUMMARY_KINDS = frozenset(('function_method', 'function_table', 'function_test',
                           'entry_table', 'shared_data', 'shared_methods'))


def _incident(graph, identifier):
    edges = graph.get('edges', [])
    return sorted({i for i in graph.get('adjacency', {}).get(identifier, [])
                   if isinstance(i, int) and not isinstance(i, bool) and 0 <= i < len(edges)
                   and identifier in (edges[i]['from'], edges[i]['to'])})


def _write(edge):
    return edge.get('write') is True or 'write' in edge.get('operations', [edge.get('operation')])


def _allowed(edge, filters):
    if 'relations' in filters and edge['kind'] not in filters['relations']:
        return False
    if edge.get('mocked') and not filters.get('showMocked'):
        return False
    operations = edge.get('operations', [edge.get('operation')])
    write = _write(edge)
    read = not write and (edge['kind'] == 'reads_config' or edge.get('read') is True or 'read' in operations)
    if (write and filters.get('showWrite') is False) or (read and filters.get('showRead') is False):
        return False
    if filters.get('certainOnly'):
        if edge.get('certainty') != 'certain':
            return False
        op = 'write' if write else 'read' if read else None
        if op and edge.get('operationReach', {}).get(op, 'certain') != 'certain':
            return False
    return True


def derive_implementations(graph, functions):
    """Return {functionID: record}; accepts entries/methodReach/directBindings.

    Root edges reuse existing function_entry/function_method facts. A
    function_method is used ONLY for a directly bound method or a direct table's
    explicit accessor, and is labelled as a binding in the implementation view.
    All other summary edges are excluded, including function_table.
    """
    nodes, edges = graph.get('nodes', {}), graph.get('edges', [])
    result = {}
    for fid, function in sorted(functions.items()):
        if fid not in nodes:
            continue
        methods = {mid for mid in function.get('methodReach', {})
                   if nodes.get(mid, {}).get('type') == 'method' and nodes[mid].get('scanned') is not False}
        entries = {eid for eid in function.get('entries', [])
                   if nodes.get(eid, {}).get('type') in ('entry', 'task')}
        bindings = function.get('directBindings', [])
        root_methods = {item['target'] for item in bindings
                        if item.get('kind') == 'method' and item.get('target') in methods}
        direct_tables = {item['target'] for item in bindings
                         if item.get('kind') == 'table' and nodes.get(item.get('target'), {}).get('type') == 'table'}
        for table in direct_tables:
            root_methods.update(edges[i]['from'] for i in _incident(graph, table)
                                if edges[i]['kind'] == 'accesses' and edges[i]['to'] == table
                                and edges[i]['from'] in methods)
        root_edges = [i for i in _incident(graph, fid) if edges[i]['from'] == fid
                      and ((edges[i]['kind'] == 'function_entry' and edges[i]['to'] in entries)
                           or (edges[i]['kind'] == 'function_method' and edges[i]['to'] in root_methods))]
        refs, seen, queue = set(root_edges), set(), deque(sorted(entries | root_methods))
        while queue:
            source = queue.popleft()
            if source in seen:
                continue
            seen.add(source)
            for i in _incident(graph, source):
                edge = edges[i]
                if edge['from'] != source or edge.get('mocked'):
                    continue
                target, kind = edge['to'], edge['kind']
                if ((source in entries and kind == 'handled_by' and target in methods)
                        or (source in methods and kind in CALL_KINDS and target in methods)):
                    refs.add(i)
                    queue.append(target)
                elif source in methods and ((kind == 'accesses' and nodes.get(target, {}).get('type') == 'table')
                                             or (kind == 'reads_config' and nodes.get(target, {}).get('type') == 'config')):
                    refs.add(i)
        result[fid] = {'entries': sorted(entries), 'rootMethods': sorted(root_methods),
                       'directTables': sorted(direct_tables), 'edgeIndexes': sorted(refs),
                       'rootEdgeIndexes': sorted(root_edges)}
    return result


def select_implementation(graph, options):
    """Select directed implementation paths; equivalent to graphImplementationSelect.

    Call depth zero is the handler/direct method. Writes-only is reverse
    reachability over the full filtered implementation, BEFORE the depth/cap.
    Shallow methods precede deeper ones; attached data shares its accessor's
    priority, while remaining in the physical rightmost column.
    """
    fid = options.get('centerID')
    record = graph.get('implementations', {}).get(fid)
    if not record:
        return None
    nodes, edges = graph.get('nodes', {}), graph.get('edges', [])
    filters = options.get('filters', {})
    depth = max(0, min(12, int(options.get('depth', 2))))
    limit = max(0, int(options.get('limit', 150)))
    writes_only = bool(options.get('writesOnly'))

    def node_allowed(identifier):
        node = nodes.get(identifier)
        return bool(node) and (identifier == fid or (
            ('types' not in filters or node['type'] in filters['types'])
            and not (node['type'] == 'method' and node.get('scanned') is False)))

    refs = [i for i in record['edgeIndexes'] if 0 <= i < len(edges)
            and _allowed(edges[i], filters) and node_allowed(edges[i]['from']) and node_allowed(edges[i]['to'])]
    outgoing, reverse = defaultdict(list), defaultdict(list)
    for i in refs:
        outgoing[edges[i]['from']].append(i)
        reverse[edges[i]['to']].append(i)
    reachable, full_depths, queue = {fid}, {}, deque([fid])
    while queue:
        source = queue.popleft()
        for i in outgoing[source]:
            edge, target = edges[i], edges[i]['to']
            if nodes[target]['type'] == 'method':
                # Interface dispatch resolves the same invocation, not another call.
                next_depth = (full_depths.get(source, 0) if edge['kind'] == 'implemented_by'
                              else full_depths.get(source, -1) + 1 if edge['kind'] in CALL_KINDS else 0)
                if target not in full_depths or next_depth < full_depths[target]:
                    full_depths[target] = next_depth
                    queue.append(target)
            elif target not in reachable:
                queue.append(target)
            reachable.add(target)
    keep = set(reachable)
    if writes_only:
        keep, queue = set(), deque()
        for i in refs:
            edge = edges[i]
            if edge['kind'] == 'accesses' and _write(edge) and edge['from'] in reachable:
                keep.update((edge['from'], edge['to']))
                queue.append(edge['from'])
        while queue:
            target = queue.popleft()
            for i in reverse[target]:
                source = edges[i]['from']
                if source in reachable and source not in keep:
                    keep.add(source)
                    queue.append(source)
    keep.add(fid)
    visible = {fid}
    visible.update(mid for mid, level in full_depths.items() if level <= depth and mid in keep)
    visible.update(eid for eid in record['entries'] if eid in reachable and eid in keep)
    data_depths = {}
    for i in refs:
        edge = edges[i]
        if edge['from'] not in visible or edge['kind'] not in ('accesses', 'reads_config'):
            continue
        if writes_only and (edge['kind'] != 'accesses' or not _write(edge)):
            continue
        target = edge['to']
        visible.add(target)
        data_depths[target] = min(data_depths.get(target, 99), full_depths.get(edge['from'], 0))
    related, shared_refs = set(), []
    if options.get('showRelated'):
        for i in _incident(graph, fid):
            edge = edges[i]
            other = edge['to'] if edge['from'] == fid else edge['from']
            if edge['kind'] == 'shared_data' and nodes.get(other, {}).get('type') == 'function' and node_allowed(other) and _allowed(edge, filters):
                related.add(other)
                shared_refs.append(i)
    offset = 1 if related else 0
    data_level = 3 + max([depth, *[full_depths[mid] for mid in visible if mid in full_depths]]) + offset
    instances = []
    for identifier in visible | related:
        kind = nodes[identifier]['type']
        if identifier == fid:
            level, priority, layer = offset, -3, 'function'
        elif identifier in related:
            level, priority, layer = 0, 10000, 'related'
        elif kind in ('entry', 'task'):
            level, priority, layer = 1 + offset, -2, 'entry'
        elif kind == 'method':
            call_depth = full_depths[identifier]
            level, priority, layer = 2 + call_depth + offset, call_depth * 2, 'method:' + str(call_depth)
        else:
            call_depth = data_depths[identifier]
            level, priority, layer = data_level, call_depth * 2 + 1, 'data:' + str(call_depth)
        item = {'key': 'point:' + identifier, 'id': identifier, 'side': 'point', 'level': level,
                'priority': priority, 'layer': layer}
        if identifier in full_depths:
            item['callDepth'] = full_depths[identifier]
        instances.append(item)
    instances.sort(key=lambda item: (item['priority'], item['id']))
    shown = instances[:limit]
    shown_ids = {item['id'] for item in shown}
    selected_refs = [i for i in refs + shared_refs if edges[i]['from'] in shown_ids and edges[i]['to'] in shown_ids
                     and (not writes_only or edges[i]['kind'] != 'reads_config')
                     and (not writes_only or edges[i]['kind'] != 'accesses' or _write(edges[i]))]
    omitted_layers = defaultdict(int)
    for item in instances[limit:]:
        omitted_layers[item['layer']] += 1
    return {'instances': shown, 'edgeIndexes': sorted(set(selected_refs)),
            'candidateCount': len(instances), 'omitted': len(instances) - len(shown),
            'levels': {item['id']: item['level'] for item in instances},
            'implementation': True, 'depth': depth, 'dataLevel': data_level,
            'rootEdgeIndexes': record['rootEdgeIndexes'],
            'omittedLayers': dict(sorted(omitted_layers.items()))}
