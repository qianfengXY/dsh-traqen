"""T13 navigation and relation facts, computed from validated JSON only.

No files are opened here. Production closure is the T4 minimax closure, never
exercises or rule edges. Existing ``derived`` data is read, not extended/mutated.
Graph adjacency is undirected navigation over explicit, precomputed relations;
it is NOT a new production reachability definition.
"""
from collections import defaultdict
from copy import deepcopy
import hashlib
import json
import re
from urllib.parse import quote

if __package__:
    from .implementation import derive_implementations
    from .route_map import derive_routes
    from .function_dependencies import derive_function_dependencies
    from .function_data_flow import derive_function_data_flow
    from .tree_status import aggregate_functions, business_tree, document_names
    from .feature_projection import project_features, feature_entry_assignment
else:
    from implementation import derive_implementations
    from route_map import derive_routes
    from function_dependencies import derive_function_dependencies
    from function_data_flow import derive_function_data_flow
    from tree_status import aggregate_functions, business_tree, document_names
    from feature_projection import project_features, feature_entry_assignment


LEVELS = ('certain', 'ambiguous', 'unresolved')
RANK = {name: rank for rank, name in enumerate(LEVELS)}
STATES = ('invalid', 'broken', 'needs_rebaseline', 'stale', 'unconfirmed', 'fresh', 'unbound')


def section_key(section):
    return section['file'] + '#' + str(section['startLine']) + ':' + section['id']


def _route(kind, identifier):
    return '#' + kind + '/' + quote(identifier, safe="~()*!.'-_")


def _best_state(states):
    if any(state in ('verified', 'pending') for state in states):
        return 'pending' if 'pending' in states else 'verified'
    return min(states, key=lambda state: STATES.index(state)) if states else 'undocumented'


def _put(ranks, key, rank):
    ranks[key] = min(ranks.get(key, 3), rank)


def _table_record(identifier, rank, operation_ranks, binding_only=False):
    result = {'id': identifier, 'reach': LEVELS[rank],
              'operations': sorted(operation_ranks),
              'operationReach': {op: LEVELS[level] for op, level in sorted(operation_ranks.items())},
              'write': 'write' in operation_ranks, 'read': 'read' in operation_ranks}
    if binding_only:
        result['bindingOnly'] = True
    return result


def document_text(body):
    """Presentation only: remove binding lines and inline Markdown link targets.

    No HTML is generated. The UI must still escape the resulting plain text.
    Paragraph separators survive; status/body/fingerprints remain untouched.
    """
    body = re.sub(r'(?ms)^[ \t]*<!--[ \t]*traqen:.*?-->[ \t]*(?:\r?\n|$)', '', body)
    links = re.compile(r'!?\[((?:\\.|[^\]\\\n])*)\]\(\s*(?:<[^>\n]*>|(?:\\.|[^()\\\n]|\([^()\n]*\))*)\s*\)')
    return links.sub(lambda match: re.sub(r'\\([\\\[\]()])', r'\1', match.group(1)), body).strip('\r\n')


def _entry_label(node):
    if node.get('protocol') == 'job':
        return node.get('beanName') or node.get('className') or node['id']
    return node.get('httpMethod', '') + ' ' + node.get('path', '')


def _api_tree(nodes, entry_functions, functions, derived):
    groups = {}
    for identifier in sorted(derived['entries']):
        node = nodes[identifier]
        job = node.get('protocol') == 'job'
        path = node.get('path', '')
        segments = [part for part in path.split('/') if part]
        scope = 'jobs' if job else '/' + segments[0] if path.startswith('/') and segments else 'other'
        label = {'jobs': '定时任务', 'other': '其他'}.get(scope, scope)
        if scope not in groups:
            groups[scope] = {'id': 'api-scope:' + scope, 'type': 'scope', 'label': label, 'children': {}}
        relative = path[len(scope):] if scope.startswith('/') else path
        # The first TWO resource segments, not the first two slash characters.
        resource_parts = [part for part in relative.split('/') if part][:2]
        resource = '定时任务' if job else '/' + '/'.join(resource_parts) if resource_parts else '根路径'
        prefix = (scope if scope.startswith('/') else '') + ('/' + '/'.join(resource_parts) if resource_parts else '')
        children = groups[scope]['children']
        if resource not in children:
            children[resource] = {'id': 'api-resource:' + scope + ':' + resource,
                                  'type': 'resource', 'label': resource, 'pathPrefix': prefix, 'children': []}
        owned = entry_functions[identifier]
        tables = derived['entries'][identifier]['tables']
        children[resource]['children'].append({
            'id': identifier, 'type': 'task' if job else 'entry', 'label': _entry_label(node),
            'relativeLabel': (_entry_label(node) if job else node.get('httpMethod', '') + ' ' + (path[len(prefix):] or '/')),
            'functions': owned, 'status': _best_state([functions[fid]['status'] for fid in owned]),
            'write': any('write' in table['operations'] for table in tables),
            'read': any('read' in table['operations'] for table in tables), 'children': []})
    result = []
    for scope in sorted(groups, key=lambda key: (key in ('other', 'jobs'), key)):
        group = groups[scope]
        group['children'] = [value for _, value in sorted(group['children'].items())]
        result.append(group)
    return result


def derive_workbench(index, derived, doc_status=None, *, document_titles=None,
                     feature_data=None, feature_status=None, coverage_scope=None):
    """Return deterministic T13 payload without reading Markdown or mutating inputs.

    Entry bindings union existing T4 closures. In line with docbinding's own
    definitions, method bindings include only the bound method; table bindings
    include the table, its direct accessor methods and explicit operations.
    Neither kind reverse-derives entries or expands accessor/method callees.
    Operation certainty is minimized independently per access operation. Real
    exercises targets are intersected with the resulting methods, using the
    weaker production/exercises level per target and strongest matched target
    for an overall association. Shared relations are canonical unordered pairs;
    both endpoints index the same record so symmetry never doubles storage.
    """
    # T47 test-helper declarations own diagnostics only, never graph/coverage facts.
    nodes = {node['id']: node for node in index['nodes'] if not node.get('diagnosticOnly')}
    # Enrich private copies only; title syntax must not alter serialized doc-status.
    sections = [{**section, **(document_titles or {}).get(section['file'], {})}
                for section in (doc_status or {}).get('sections', [])]
    names = document_names(sections)
    accesses, real_tests = defaultdict(list), defaultdict(list)
    for edge in index['edges']:
        if edge['kind'] == 'accesses':
            accesses[edge['to']].append(edge)
        elif edge['kind'] == 'exercises' and not edge['mocked']:
            real_tests[edge['to']].append(edge)
    functions = {}
    entry_functions = {key: [] for key in sorted(derived['entries'])}
    for section in ([] if feature_data is not None else
                    sorted(sections, key=lambda item: (item['file'], item['startLine'], item['id']))):
        if not section['bindings']:
            continue
        key, method_ranks, table_ranks, operations = section_key(section), {}, {}, defaultdict(dict)
        identifier = 'function:' + key
        entries, direct_tables, direct_bindings = set(), set(), []
        for binding in section['bindings']:
            kind, target = binding['kind'], binding['target']
            if kind == 'table' and target not in nodes:
                target = 'table:' + target
            node = nodes.get(target)
            if node is None or node['kind'] != {'entry': 'entrypoint', 'method': 'symbol', 'table': 'table'}[kind]:
                continue  # Broken/invalid bindings remain visible, never manufacture nodes.
            direct_bindings.append({'kind': kind, 'target': target})
            if kind == 'entry':
                entries.add(target)
                data = derived['entries'][target]
                ranks = {nid: RANK[level] for level, ids in data['reach'].items() for nid in ids}
                for method in data['methods']:
                    _put(method_ranks, method, ranks[method])
                for table in data['tables']:
                    _put(table_ranks, table['id'], RANK[table['reach']])
                    for operation, level in table['operationReach'].items():
                        _put(operations[table['id']], operation, RANK[level])
            elif kind == 'method':
                _put(method_ranks, target, 0)
            else:
                direct_tables.add(target)
                _put(table_ranks, target, 0)
                for edge in accesses.get(target, ()):
                    level = RANK[edge['certainty']]
                    _put(method_ranks, edge['from'], level)
                    for operation in edge.get('operations') or [edge['operation']]:
                        _put(operations[target], operation, level)
        tests = {}
        for method, rank in sorted(method_ranks.items()):
            for edge in real_tests.get(method, ()):
                targets = tests.setdefault(edge['from'], {})
                _put(targets, method, max(rank, RANK[edge['certainty']]))
        functions[identifier] = {
            'id': identifier, 'title': section['title'], 'file': section['file'],
            'sectionKey': key, 'status': section['status'], 'entries': sorted(entries),
            'directBindings': sorted(direct_bindings, key=lambda item: (item['kind'], item['target'])),
            'methods': sorted(method_ranks),
            'methodReach': {nid: LEVELS[rank] for nid, rank in sorted(method_ranks.items())},
            'tables': [_table_record(nid, rank, operations[nid], nid in direct_tables and not operations[nid])
                       for nid, rank in sorted(table_ranks.items())],
            'tests': [{'id': test, 'targets': sorted(targets),
                       'certainty': LEVELS[min(targets.values())],
                       'targetReach': {nid: LEVELS[rank] for nid, rank in sorted(targets.items())}}
                      for test, targets in sorted(tests.items())]}
    # Keep own facts for confidence; structural children enrich association sets
    # only, without changing each section's independent document status.
    feature_tree = None
    dependency_functions = None
    if feature_data is not None:
        functions, feature_tree, dependency_functions = project_features(feature_data, feature_status, index)
    own_functions = deepcopy(functions)
    if feature_data is None:
        aggregate_functions(functions, sections)
    if feature_data is not None:
        assignment = feature_entry_assignment(index, feature_data)
        entry_functions = assignment['entryFunctions']
    else:
        for identifier, function in functions.items():
            for entry in function['entries']:
                entry_functions[entry].append(identifier)
        for owned in entry_functions.values():
            owned.sort()
        unassigned = [entry for entry, owned in entry_functions.items() if not owned]
        assignment = {'entryFunctions': entry_functions, 'unassignedEntries': unassigned,
                      'unassignedEntryCount': len(unassigned)}

    # Inverted indexes enumerate only pairs with an actual common item, rather
    # than repeatedly intersecting every pair of large method arrays.
    table_functions, method_functions = defaultdict(list), defaultdict(list)
    scan_roots = index['source'].get('scanRoots', [])
    scanned = {nid: any(node.get('evidence', {}).get('file', '').startswith(root + '/')
                        for root in scan_roots) for nid, node in nodes.items() if node['kind'] in ('symbol', 'data_operation')}
    relation_functions = dependency_functions if feature_data is not None else functions
    for fid, function in relation_functions.items():
        for table in function['tables']:
            table_functions[table['id']].append((fid, table))
        for method, level in function['methodReach'].items():
            if scanned[method]:
                method_functions[method].append((fid, level))
    data_pairs, method_pairs = defaultdict(list), defaultdict(dict)
    for table, owners in sorted(table_functions.items()):
        owners.sort(key=lambda item: item[0])
        for i, (left, left_table) in enumerate(owners):
            for right, right_table in owners[i + 1:]:
                certainty = LEVELS[max(RANK[left_table['reach']], RANK[right_table['reach']])]
                data_pairs[left, right].append({'id': table, 'left': left_table, 'right': right_table,
                                                'certainty': certainty})
    for method, owners in sorted(method_functions.items()):
        owners.sort(key=lambda item: item[0])
        for i, (left, left_level) in enumerate(owners):
            for right, right_level in owners[i + 1:]:
                method_pairs[left, right][method] = LEVELS[max(RANK[left_level], RANK[right_level])]
    shared_data, shared_methods = [], []
    for (left, right), tables in sorted(data_pairs.items()):
        op_ranks = {}
        for table in tables:
            for side, other in (('left', 'right'), ('right', 'left')):
                for operation, level in table[side]['operationReach'].items():
                    _put(op_ranks, operation, max(RANK[level], RANK[table[other]['reach']]))
        shared_data.append({'from': left, 'to': right, 'tables': tables, 'symmetric': True,
                            'certainty': min((table['certainty'] for table in tables), key=RANK.__getitem__),
                            'operations': sorted(op_ranks),
                            'operationReach': {op: LEVELS[rank] for op, rank in sorted(op_ranks.items())},
                            'write': 'write' in op_ranks, 'read': 'read' in op_ranks})
    for (left, right), methods in sorted(method_pairs.items()):
        shared_methods.append({'from': left, 'to': right, 'methods': sorted(methods),
                               'methodReach': methods, 'count': len(methods), 'symmetric': True,
                               'certainty': min(methods.values(), key=RANK.__getitem__)})
    shared_data_by_function = {fid: [] for fid in functions}
    shared_methods_by_function = {fid: [] for fid in functions}
    for records, reverse in ((shared_data, shared_data_by_function), (shared_methods, shared_methods_by_function)):
        for i, record in enumerate(records):
            reverse[record['from']].append(i)
            reverse[record['to']].append(i)

    graph_nodes, graph_edges = {}, []
    for nid, node in sorted(nodes.items()):
        kind = node['kind']
        if kind == 'rule':
            continue
        node_type = {'entrypoint': 'task' if node.get('protocol') == 'job' else 'entry',
                     'symbol': 'method', 'data_operation': 'method', 'table': 'table', 'test': 'test', 'config': 'config'}[kind]
        label = (_entry_label(node) if kind == 'entrypoint' else node['key'] if kind == 'config'
                 else node.get('name', nid) if kind == 'table'
                 else node.get('owner', '').rsplit('.', 1)[-1] + '#' + node.get('name', '') if kind == 'data_operation'
                 else node.get('className', '').rsplit('.', 1)[-1] + '#' + node.get('methodName', '') )
        graph_nodes[nid] = {'id': nid, 'type': node_type, 'label': label,
                            'route': _route('entry' if kind == 'entrypoint' else node_type, nid),
                            'scanned': scanned.get(nid, True)}
        if node.get('dataOperation'):
            graph_nodes[nid].update(dataOperation=True, declared=node.get('declared', True))
        if kind in ('symbol', 'data_operation', 'test'):
            graph_nodes[nid]['signature'] = nid
        if kind == 'entrypoint':
            owned = entry_functions[nid]
            files = sorted({functions[fid]['file'] for fid in owned if functions[fid]['file']})
            tables = derived['entries'][nid]['tables']
            graph_nodes[nid].update(functions=owned,
                status=_best_state([functions[fid]['status'] for fid in owned]),
                document=(functions[owned[0]]['title'] if feature_data is not None and owned else
                          names[files[0]] if files else '未归属接口'),
                documentFile=files[0] if files else '', documents=[names[file] for file in files],
                write=any('write' in table['operations'] for table in tables),
                read=any('read' in table['operations'] for table in tables))
    for fid, function in functions.items():
        graph_nodes[fid] = {'id': fid, 'type': 'function', 'label': function['title'],
                            'route': _route('function', fid), 'scanned': True,
                            'document': names.get(function['file'], function['title']), 'documentFile': function['file'],
                            'status': function['status'],
                             **({'featureLevel': function['featureLevel']} if feature_data is not None else {})}

    def add_edge(source, target, kind, certainty='certain', **extra):
        semantic = json.dumps([source, target, kind, extra.get('mocked'), extra.get('operation')],
                              ensure_ascii=False, separators=(',', ':'))
        edge_id = 'relation:' + hashlib.sha256(semantic.encode('utf-8')).hexdigest()[:24]
        graph_edges.append({'id': edge_id, 'from': source, 'to': target, 'kind': kind,
                            'certainty': certainty, **extra})
        return len(graph_edges) - 1

    route_evidence = {}
    for edge in sorted(index['edges'], key=lambda item: (item['from'], item['to'], item['kind'], item.get('mocked', False))):
        if edge['from'] not in graph_nodes or edge['to'] not in graph_nodes:
            continue
        extra = {key: edge[key] for key in ('mocked', 'async', 'trigger', 'rule') if key in edge}
        if edge['kind'] == 'accesses':
            ops = edge.get('operations') or [edge['operation']]
            extra.update(operation=edge['operation'], operations=sorted(ops),
                         operationReach={op: edge['certainty'] for op in sorted(ops)},
                         write='write' in ops, read='read' in ops)
        ref = add_edge(edge['from'], edge['to'], edge['kind'], edge['certainty'], **extra)
        # Track the emitted index, not the semantic edge id: parallel raw facts
        # may share an id but have distinct evidence. Keep the legacy graph exact.
        route_evidence[ref] = {key: edge[key] for key in ('evidence', 'evidences') if key in edge}
    global_edges = {name: [] for name in ('functionTables', 'sharedData', 'sharedMethods', 'entryTables')}
    for fid, function in functions.items():
        for entry in function['entries']:
            add_edge(fid, entry, 'function_entry', **({'inherited': not any(
                binding['kind'] == 'entry' and binding['target'] == entry
                for binding in function['ownDirectBindings'])} if feature_data is not None else {}))
        for method, level in function['methodReach'].items():
            ref = add_edge(fid, method, 'function_method', level)
            if len(method_functions.get(method, ())) >= 2:
                global_edges['sharedMethods'].append(ref)
        for table in function['tables']:
            extra = {key: table[key] for key in ('operations', 'operationReach', 'write', 'read')}
            global_edges['functionTables'].append(add_edge(fid, table['id'], 'function_table', table['reach'], **extra))
        for i, test in enumerate(function['tests']):
            add_edge(fid, test['id'], 'function_test', test['certainty'], associationIndex=i)
    if feature_data is not None:
        for fid, function in functions.items():
            if function['parent']:
                add_edge(function['parent'], fid, 'feature_child', label='子功能')
    for i, record in enumerate(shared_data):
        extra = {key: record[key] for key in ('operations', 'operationReach', 'write', 'read')}
        global_edges['sharedData'].append(add_edge(record['from'], record['to'], 'shared_data',
            record['certainty'], symmetric=True, sharedDataIndex=i, tableCount=len(record['tables']), **extra))
    for i, record in enumerate(shared_methods):
        add_edge(record['from'], record['to'], 'shared_methods', record['certainty'],
                 symmetric=True, sharedMethodsIndex=i, methodCount=record['count'])
    for entry, data in sorted(derived['entries'].items()):
        for table in data['tables']:
            extra = {key: table[key] for key in ('operations', 'operationReach')}
            extra.update(write='write' in table['operations'], read='read' in table['operations'])
            global_edges['entryTables'].append(add_edge(entry, table['id'], 'entry_table', table['reach'], **extra))
    graph_adjacency = {nid: [] for nid in graph_nodes}
    for i, edge in enumerate(graph_edges):
        graph_adjacency[edge['from']].append(i)
        if edge['to'] != edge['from']:
            graph_adjacency[edge['to']].append(i)
    # Reuse existing source-proven handler edges; no new inferred graph relation.
    global_edges['entryCode'] = [i for i, edge in enumerate(graph_edges) if edge['kind'] == 'handled_by']
    global_modes = {name: {'left': sorted({graph_edges[i]['from'] for i in refs}),
                           'right': sorted({graph_edges[i]['to'] for i in refs}), 'edges': refs}
                    for name, refs in global_edges.items()}
    graph = {'nodes': graph_nodes, 'edges': graph_edges, 'adjacency': graph_adjacency,
             'global': global_modes, 'groupTitles': names}
    graph['implementations'] = derive_implementations(graph, functions)
    # Routes need source evidence, but existing graph edges/indexes are an
    # accepted public contract. Enrich a private copy without reordering edges.
    route_graph = deepcopy(graph)
    # Page-only source identity for the configurable indirect-coverage boundary.
    # Do not enrich or mutate the accepted graph/index or infer from class names.
    for nid, node in route_graph['nodes'].items():
        if node.get('type') == 'method':
            node['sourcePath'] = nodes[nid].get('evidence', {}).get('file', '')
            if nodes[nid].get('kind') == 'data_operation':
                node['dataOperation'] = True
    for ref, evidence in route_evidence.items():
        route_graph['edges'][ref].update(deepcopy(evidence))
    relation_functions = functions if dependency_functions is None else dependency_functions
    function_dependencies = derive_function_dependencies(index, relation_functions)
    function_data_flow = derive_function_data_flow(index, relation_functions, roots=function_dependencies['roots'])
    tree = (business_tree(sections, functions, own_functions, graph, names)
            if feature_tree is None else feature_tree)
    return {'functions': functions, 'functionTree': tree,
            'featureMode': feature_data is not None,
            'featureStatus': deepcopy(feature_status) if feature_data is not None else None,
            'statusLabels': {'ok': '依据已核对', 'warn': '待处理', 'none': ''} if feature_data is not None else {},
            'functionOrder': list(functions), 'documentNames': names,
            'documentTitleSources': {file: next((section['documentTitleSource'] for section in sections
                                                 if section['file'] == file and section.get('documentTitleSource')),
                                                'h1' if any(section['file'] == file and section['level'] == 1
                                                            for section in sections) else 'filename')
                                     for file in names},
            'titleFallbacks': sorted(file for file in names
                                     if not any(section['file'] == file and
                                                (section.get('documentTitleSource') in ('marker', 'h1') or section['level'] == 1)
                                                for section in sections)),
            'sectionText': {section_key(section): document_text(section['body']) for section in sections},
            'apiTree': _api_tree(nodes, entry_functions, functions, derived),
            **assignment,
            'sharedData': shared_data, 'sharedMethods': shared_methods,
            'sharedDataByFunction': shared_data_by_function, 'sharedMethodsByFunction': shared_methods_by_function,
            'functionDependencies': function_dependencies,
            'functionDataFlow': function_data_flow,
            'graph': graph, 'routes': derive_routes(route_graph, functions, [] if feature_data is not None else sections,
                                                   function_dependencies=function_dependencies,
                                                   coverage_scope=coverage_scope),
            'rules': {
                'functionReach': ('显式接口或方法绑定沿 handled_by/calls/implemented_by/registers 完整前向闭包；含后代功能绑定，并收集闭包访问表与读取配置键；表或配置直接绑定只含实体，不反推访问方法或接口。' if feature_data is not None else '显式接口绑定的 T4 可达集合并集；方法绑定只含该方法自身；表绑定含该表、直接访问方法及显式操作；后两种不扩调用闭包、不反推接口。'),
                'certainty': '路径取最弱边；多路径取最好等级；每种访问操作独立计算。',
                'tests': '仅非 mock exercises 目标与功能可达方法相交；逐目标取生产路径与测试边较弱等级，整体取最好目标；不代表运行时覆盖。',
                'sharedData': ('仅第二层功能含子接口的闭包；' if feature_data is not None else '') + '功能表集合交集；每个无向功能对只存一次，保留两端逐表读写与操作确定性。',
                'sharedMethods': ('仅第二层功能含子接口的闭包；' if feature_data is not None else '') + '功能可达方法交集，只含 evidence.file 位于 source.scanRoots 内的方法；不使用 sourceRoots 扩大范围。',
                'functionDependsOn': ('仅第二层功能（含子功能）的显式接口处理方法为根，按允许的代码流进入另一第二层功能根；由代码调用推导，非共用关系。' if feature_data is not None else '仅显式接口处理方法或直接绑定方法为根，按允许的代码流进入另一功能根；由代码调用推导，非共用关系。'),
                'functionDataFlow': ('仅第二层功能（含子功能）的显式接口处理方法为根。' if feature_data is not None else '') + '由数据表读写推导：A 写入、B 读取，且 A 全部可达写入点中至少一个从 B 根不可达；写入点为原始 write 持有方法的真实直接 calls 调用方（末尾 implemented_by 仅作分派），持有方法本身是 A 显式根时取自身；每对功能逐表筛选所有写入点，不代表调用或执行顺序；排除 unknown 操作。' + ('' if feature_data is not None else '仅显式接口处理方法或直接绑定方法为根。'),
                'graph': '无向 adjacency 只用于图谱浏览，不改变生产调用方向或可达性；规则与诊断不产生调用关系。'}}
