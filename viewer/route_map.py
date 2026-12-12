"""T17 detail-route facts, derived from supplied graph/index bindings only.

``derive_routes`` returns a private graph with its OWN edge indexes. Original
``graph.edges``, adjacency and T16 implementation indexes are never changed.
Summary relations are not navigation facts. Explicit document bindings are;
these are labelled as bindings rather than source/analyzer relationships.

Views precompute complete business distances and unique-node type counts. The
150-node default is a presentation cap, not a reachability cap. Tests are never
business ancestors/descendants: real exercises facts form a separate coverage
scope, exposed by ``coverage`` and ``collapsedTestIds``.
"""
from collections import Counter, deque
from copy import deepcopy
import hashlib
import json
from urllib.parse import quote

if __package__:
    from .implementation import SUMMARY_KINDS, derive_implementations, select_implementation
else:
    from implementation import SUMMARY_KINDS, derive_implementations, select_implementation


NODE_TYPES = ('function', 'section', 'entry', 'task', 'method', 'table', 'config', 'test')
DEFAULT_LIMIT = 150
_MAX_SAFE_INTEGER = 2**53 - 1
_BINDING_TYPES = {'entry': ('entry', 'task'), 'method': ('method',), 'table': ('table',), 'config': ('config',)}
_BINDING_LABELS = {'entry': '文档直接绑定接口', 'method': '文档直接绑定方法', 'table': '文档直接绑定表', 'config': '功能直接绑定配置键'}


def _section_key(section):
    return section['file'] + '#' + str(section['startLine']) + ':' + section['id']


def _indexes(nodes, edges):
    adjacency = {nid: [] for nid in nodes}
    outgoing = {nid: [] for nid in nodes}
    incoming = {nid: [] for nid in nodes}
    for i, edge in enumerate(edges):
        source, target = edge['from'], edge['to']
        outgoing[source].append(i)
        incoming[target].append(i)
        adjacency[source].append(i)
        if target != source:
            adjacency[target].append(i)
    return adjacency, outgoing, incoming


def _business_edge(nodes, edge):
    """Coverage and every edge incident to a test are outside business flow."""
    return (edge.get('kind') != 'exercises' and not edge.get('mocked')
            and all(nid in nodes and nodes[nid].get('type') != 'test'
                    for nid in (edge.get('from'), edge.get('to'))))


def _distances(graph, center, direction, certain_only=False, excluded=()):
    nodes, edges = graph.get('nodes', {}), graph.get('edges', [])
    if center not in nodes or nodes[center].get('type') == 'test':
        return {}
    index = graph.get('outgoing' if direction == 'down' else 'incoming', {})
    distances, queue = {center: 0}, deque([center])
    while queue:
        source = queue.popleft()
        for i in index.get(source, ()):
            if not isinstance(i, int) or isinstance(i, bool) or not 0 <= i < len(edges):
                continue
            edge = edges[i]
            if (edge.get('from' if direction == 'down' else 'to') != source
                    or not _business_edge(nodes, edge)
                    or certain_only and edge.get('certainty') != 'certain'):
                continue
            target = edge['to' if direction == 'down' else 'from']
            if target in excluded:
                continue
            if target not in distances:
                distances[target] = distances[source] + 1
                queue.append(target)
    distances.pop(center, None)
    return dict(sorted(distances.items()))


def _coverage_model(graph):
    """Index only explicit coverage, handlers, bindings and certain method pairs."""
    nodes, edges = graph.get('nodes', {}), graph.get('edges', [])
    parent = {nid: nid for nid, node in nodes.items() if node.get('type') == 'method'}

    def root(nid):
        while parent[nid] != nid:
            parent[nid] = parent[parent[nid]]
            nid = parent[nid]
        return nid

    for edge in edges:
        a, b = edge.get('from'), edge.get('to')
        if (edge.get('kind') == 'implemented_by' and edge.get('certainty') == 'certain'
                and not edge.get('mocked') and a in parent and b in parent):
            parent[root(b)] = root(a)
    groups = {}
    for nid in parent:
        groups.setdefault(root(nid), set()).add(nid)
    members = {nid: groups[root(nid)] for nid in parent}
    targets, tests, handlers, bindings, children = {}, {}, {}, {}, {}
    for edge in edges:
        a, b, kind = edge.get('from'), edge.get('to'), edge.get('kind')
        if edge.get('mocked') or a not in nodes or b not in nodes:
            continue
        if kind == 'exercises' and nodes[a].get('type') == 'test' and b in members:
            targets.setdefault(a, set()).add(b)
            tests.setdefault(b, set()).add(a)
        elif kind == 'handled_by' and nodes[a].get('type') in ('entry', 'task') and b in members:
            handlers.setdefault(a, set()).add(b)
        elif nodes[a].get('type') == 'function':
            if ((kind in ('function_entry', 'binds_entry') and nodes[b].get('type') in ('entry', 'task'))
                    or kind == 'binds_method' and b in members):
                bindings.setdefault(a, set()).add(b)
            elif kind == 'feature_child' and nodes[b].get('type') == 'function':
                children.setdefault(a, set()).add(b)
    prefixes = graph.get('coverageScope', {}).get('frameworkPathPrefixes', ())
    framework_methods = {nid for nid, node in nodes.items()
                         if node.get('type') == 'method' and not node.get('dataOperation')
                         and any(node.get('sourcePath', '').startswith(prefix) for prefix in prefixes)}
    return {'members': members, 'targets': targets, 'tests': tests, 'handlers': handlers,
            'bindings': bindings, 'children': children, 'framework_methods': framework_methods,
            'distances': {}}


def _coverage_distances(graph, id, direction, model, skip_framework=False):
    # Business distances stay unfiltered. Only the indirect-coverage walk stops
    # before framework methods, including when they lead back into business code.
    key = (id, direction, skip_framework)
    if key not in model['distances']:
        excluded = model['framework_methods'] if skip_framework else ()
        model['distances'][key] = _distances(graph, id, direction, excluded=excluded)
    return model['distances'][key]


def _coverage_members(ids, model):
    return {member for nid in ids for member in model['members'].get(nid, ())}


def _coverage_scope(graph, id, model):
    nodes = graph.get('nodes', {})
    kind = nodes.get(id, {}).get('type')
    empty = {'direct': [], 'indirect': [], 'targets': []}
    if kind is None:
        return empty
    if kind == 'test':
        return {**empty, 'targets': sorted(model['targets'].get(id, ()))}
    direct_methods = set()
    if kind == 'method':
        direct_methods.add(id)
    elif kind in ('entry', 'task'):
        direct_methods.update(model['handlers'].get(id, ()))
    elif kind == 'function':
        functions, queue = {id}, deque([id])
        while queue:
            fid = queue.popleft()
            for child in model['children'].get(fid, ()):
                if child not in functions:
                    functions.add(child)
                    queue.append(child)
        for fid in functions:
            for target in model['bindings'].get(fid, ()):
                if nodes[target].get('type') == 'method':
                    direct_methods.add(target)
                else:
                    direct_methods.update(model['handlers'].get(target, ()))
    direct_methods = _coverage_members(direct_methods, model)
    # A framework method's own page retains its complete historical coverage.
    skip_framework = id not in model['framework_methods']
    if kind in ('method', 'table', 'config'):
        # Pairs are equivalent endpoints, NOT undirected business traversal.
        subjects = model['members'].get(id, {id})
        related = {nid for subject in subjects
                   if not skip_framework or subject not in model['framework_methods']
                   for nid in _coverage_distances(graph, subject, 'up', model, skip_framework)}
    elif kind in ('entry', 'task', 'function', 'section'):
        related = set(_coverage_distances(graph, id, 'down', model, skip_framework))
    else:
        related = set()
    indirect_methods = _coverage_members(related, model)
    if skip_framework:
        indirect_methods -= model['framework_methods']
    direct = {test for mid in direct_methods for test in model['tests'].get(mid, ())}
    indirect = {test for mid in indirect_methods for test in model['tests'].get(mid, ())} - direct
    return {'direct': sorted(direct), 'indirect': sorted(indirect), 'targets': []}


def coverage_scope(graph, id):
    """Return {direct: testIds, indirect: testIds, targets: originalMethodIds}.

    Only non-mock test -> method exercises facts count. Certain implemented_by
    components are equivalent coverage endpoints; business paths remain directed.
    Function direct coverage uses explicit method/entry bindings, including child
    feature bindings, never arbitrary downstream or reverse-derived table roots.
    Sections have only indirect coverage. For test subjects direct/indirect are
    empty and targets retains the original facts, not expanded display aliases.
    """
    return _coverage_scope(graph, id, _coverage_model(graph))


def _test_background(graph, targets, model):
    seeds = _coverage_members(targets, model)
    return seeds | {nid for seed in seeds
                    for nid in _coverage_distances(graph, seed, 'down', model)}


def _directed_paths(graph, center, target, direction, certain_only):
    """BFS shortest edge-path count and a deterministic representative.

    Parallel facts count as distinct edge paths. Cycles cannot contribute to a
    shortest path. Queue/edge order never chooses the representative: the next
    node ID, then the route edge index, breaks ties. Paths are returned in
    center-to-target order even for an upstream traversal.
    """
    nodes, edges = graph.get('nodes', {}), graph.get('edges', [])
    if any(nid not in nodes or nodes[nid].get('type') == 'test' for nid in (center, target)):
        return None
    index = graph.get('outgoing' if direction == 'down' else 'incoming', {})
    distances, counts, previous = {center: 0}, {center: 1}, {}
    queue = deque([center])
    while queue:
        source = queue.popleft()
        if target in distances and distances[source] >= distances[target]:
            continue
        refs = []
        for i in index.get(source, ()):
            if not isinstance(i, int) or isinstance(i, bool) or not 0 <= i < len(edges):
                continue
            edge = edges[i]
            if (edge.get('from' if direction == 'down' else 'to') != source
                    or not _business_edge(nodes, edge)):
                continue
            if certain_only and edge.get('certainty') != 'certain':
                continue
            other = edge['to' if direction == 'down' else 'from']
            if other in graph.get('nodes', {}):
                refs.append((other, i))
        for other, i in sorted(refs):
            distance = distances[source] + 1
            if other not in distances:
                distances[other], counts[other] = distance, counts[source]
                previous[other] = (source, i)
                queue.append(other)
            elif distances[other] == distance:
                counts[other] += counts[source]
    if target not in distances:
        return None
    ids, refs, cursor = [target], [], target
    while cursor != center:
        cursor, ref = previous[cursor]
        ids.append(cursor)
        refs.append(ref)
    ids.reverse()
    refs.reverse()
    return {'nodes': ids, 'edges': refs, 'count': counts[target]}


def route_path(graph, center, target):
    """Return {nodes, edges, alternatives, certain} for a directed relation.

    Search certain paths in BOTH directions first, even when an ambiguous path
    is shorter. Within that class choose the shortest; downstream wins a tie.
    Only when there is no all-certain path may uncertain edges participate.
    ``alternatives`` is the exact number of other shortest edge paths in the
    chosen certainty class, counting BOTH tied directions. It is an integer up
    to JavaScript's MAX_SAFE_INTEGER (2**53 - 1), otherwise a decimal string, so
    the Python/JS JSON contract never silently rounds a count. No undirected
    zig-zag is manufactured for unrelated sibling nodes. Unknown/disconnected
    nodes return an empty record. Inputs must be the graph from derive_routes.
    """
    empty = {'nodes': [], 'edges': [], 'alternatives': 0, 'certain': False}
    nodes = graph.get('nodes', {})
    if any(nid not in nodes or nodes[nid].get('type') == 'test' for nid in (center, target)):
        return empty
    if center == target:
        return {'nodes': [center], 'edges': [], 'alternatives': 0, 'certain': True}
    for certain_only in (True, False):
        paths = [path for direction in ('down', 'up')
                 if (path := _directed_paths(graph, center, target, direction, certain_only))]
        if paths:
            shortest = min(len(path['edges']) for path in paths)
            paths = [path for path in paths if len(path['edges']) == shortest]
            alternatives = sum(path['count'] for path in paths) - 1
            return {'nodes': paths[0]['nodes'], 'edges': paths[0]['edges'],
                    'alternatives': (alternatives if alternatives <= _MAX_SAFE_INTEGER
                                     else str(alternatives)),
                    'certain': certain_only}
    return empty


def _nearest_path(graph, center, kinds, direction, distances):
    if graph['nodes'][center]['type'] in kinds:
        return [center]
    candidates = [nid for nid in distances if graph['nodes'][nid]['type'] in kinds]
    if not candidates:
        return []
    target = min(candidates, key=lambda nid: (distances[nid], nid))
    return _directed_paths(graph, center, target, direction, True)['nodes']


def _view(graph, center, implementation_graph, functions, coverage_model):
    nodes, edges = graph['nodes'], graph['edges']
    up, down = (_coverage_distances(graph, center, direction, coverage_model)
                for direction in ('up', 'down'))
    coverage = _coverage_scope(graph, center, coverage_model)
    stats = {}
    for direction, distances in (('up', up), ('down', down)):
        stats[direction] = {kind: {'direct': 0, 'reachable': 0} for kind in NODE_TYPES}
        for nid, distance in distances.items():
            counts = stats[direction][nodes[nid]['type']]
            counts['reachable'] += 1
            if distance == 1:
                counts['direct'] += 1
    missing, tests, priority = [], set(coverage['direct'] + coverage['indirect']), [center]
    implementation = nodes[center]['type'] == 'function'
    selected = None
    if implementation:
        # Ask T16 for the complete depth-two candidates before applying OUR cap;
        # this preserves its shallow-method/data ordering with room for a chapter.
        selected = select_implementation(implementation_graph, {
            'centerID': center, 'depth': 2, 'limit': len(nodes)})
        chapters = sorted(nid for nid, distance in up.items()
                          if distance == 1 and nodes[nid]['type'] == 'section')
        priority.extend(sorted(nid for nid, distance in {**up, **down}.items()
                               if distance == 1 and nodes[nid]['type'] == 'function'))
        priority.extend(chapters)
        if selected:
            priority.extend(item['id'] for item in selected['instances'])
        # A direct table binding can lack an accessor: show the explicit fact,
        # rather than inventing the missing method or an entry.
        for binding in functions.get(center, {}).get('directBindings', ()):
            target = binding.get('target')
            if binding.get('kind') in ('method', 'table', 'config') and target in nodes:
                if nodes[target]['type'] == 'method' and nodes[target].get('scanned') is False:
                    continue  # Hide by T16's default; keep the explicit graph fact.
                priority.append(target)
    elif nodes[center]['type'] == 'test':
        # Validation targets and their business descendants are neutral context,
        # never the test's downstream. Other tests cannot enter this background.
        priority.extend(coverage['targets'])
        priority.extend(sorted(_test_background(graph, coverage['targets'], coverage_model)))
    else:
        certain = {direction: _distances(graph, center, direction, True) for direction in ('up', 'down')}
        targets = (('up', ('entry', 'task'), '未找到到最近接口或定时任务的上游确定路径'),
                   ('up', ('function',), '未找到到最近功能的上游确定路径'),
                   ('down', ('table',), '未找到到最近数据表的下游确定路径'),
                   ('down', ('config',), '未找到到最近配置键的下游确定路径'))
        paths = []
        for direction, kinds, explanation in targets:
            path = _nearest_path(graph, center, kinds, direction, certain[direction])
            if path:
                paths.extend(path)
            else:
                missing.append(explanation)
        # Reserve real connecting chains before high-fanout one-hop neighbors.
        # Near-center nodes precede farther nodes so a cap cannot leave a gap.
        priority.extend(sorted(set(paths), key=lambda nid: (
            min(up.get(nid, len(nodes)), down.get(nid, len(nodes))), nid)))
        neighbors = {nid for distances in (up, down) for nid, d in distances.items() if d == 1}
        priority.extend(sorted(neighbors))
    priority.extend(coverage['direct'])
    priority.extend(coverage['indirect'])
    candidates = list(dict.fromkeys(priority))
    ids = candidates[:DEFAULT_LIMIT]
    shown = set(ids)
    omitted_ids = candidates[DEFAULT_LIMIT:]
    omitted_types = dict(sorted(Counter(nodes[nid]['type'] for nid in omitted_ids).items()))
    if omitted_ids:
        missing.append('默认上限150个节点，省略' + '、'.join(
            kind + ' ' + str(count) + '个' for kind, count in omitted_types.items()))
    # derive_routes rebuilds complete outgoing indexes; sort their original
    # ordinals to retain global edge order, including self-loops/parallel facts.
    result = {'ids': ids, 'edgeIndexes': sorted(
                  i for nid in shown for i in graph['outgoing'][nid]
                  if edges[i]['to'] in shown),
              'up': up, 'down': down, 'stats': stats, 'coverage': coverage, 'missing': missing,
              'omitted': len(omitted_ids), 'omittedIds': omitted_ids, 'omittedTypes': omitted_types,
              'candidateCount': len(candidates), 'collapsedTestIds': sorted(tests),
              'testsCollapsed': True, 'implementation': implementation}
    if implementation:
        result['depth'] = 2
    return result


def derive_routes(graph, functions, doc_sections, *, function_dependencies=None, coverage_scope=None):
    """Return a complete private T17 graph with precomputed default views.

    Required result keys: nodes, edges, adjacency, outgoing, incoming, views.
    Distances exclude the center even in cycles. Counts are unique nodes, not
    edge counts, and use the complete directed graph regardless of the cap.
    ``doc_sections`` is the doc-status sections array (a status object containing
    ``sections`` is also accepted). No source text, document body or files are
    inspected. Missing/broken bindings never manufacture target nodes.

    Retained edges carry originalIndex for traceability; new indexes belong to
    THIS return value only. Stale original global/implementation edge indexes
    are deliberately not copied. Mock exercises are not coverage relations.
    """
    nodes = {nid: deepcopy(node) for nid, node in sorted(graph.get('nodes', {}).items())
             if node.get('type') in NODE_TYPES}
    edges = []
    for i, edge in enumerate(graph.get('edges', [])):
        if (edge.get('kind') in SUMMARY_KINDS or edge.get('mocked')
                or edge.get('from') not in nodes or edge.get('to') not in nodes):
            continue
        edges.append({**deepcopy(edge), 'originalIndex': i})
    functions_by_key = {}
    for fid, function in sorted(functions.items()):
        if fid not in nodes:
            continue
        key = function.get('sectionKey') or (fid[len('function:'):] if fid.startswith('function:') else None)
        if key:
            nodes[fid]['sectionKey'] = key
            functions_by_key.setdefault(key, []).append(fid)
    sections = doc_sections.get('sections', []) if isinstance(doc_sections, dict) else doc_sections
    sections = sorted(sections or [], key=lambda item: (item['file'], item['startLine'], item['id']))
    section_evidence, binding_evidence = {}, {}

    def add_edge(source, target, kind, evidence=None, **extra):
        semantic = json.dumps([source, target, kind], ensure_ascii=False, separators=(',', ':'))
        edge = {'id': 'route:' + hashlib.sha256(semantic.encode('utf-8')).hexdigest()[:24],
                'from': source, 'to': target, 'kind': kind, 'certainty': 'certain', **extra}
        if evidence:
            edge['evidence'] = deepcopy(evidence)
        edges.append(edge)

    def binding_target(binding):
        kind, target = binding.get('kind'), binding.get('target')
        if kind not in _BINDING_TYPES or not isinstance(target, str):
            return None
        if kind == 'table' and target not in nodes:
            target = 'table:' + target
        return target if nodes.get(target, {}).get('type') in _BINDING_TYPES[kind] else None

    for section in sections:
        key, file = _section_key(section), section['file']
        sid = 'section:' + key
        evidence = {'file': file, 'startLine': section['startLine'], 'endLine': section['endLine']}
        section_evidence[key] = evidence
        document = section.get('documentTitle') or graph.get('groupTitles', {}).get(file) or file.rsplit('/', 1)[-1]
        nodes[sid] = {'id': sid, 'type': 'section', 'label': section.get('title', section['id']),
                      'route': '#doc/' + quote(key, safe="~()*!.'-_"), 'sectionKey': key,
                      'file': file, 'document': document, 'documentFile': file,
                      'startLine': section['startLine'], 'endLine': section['endLine'],
                      'status': section.get('status', 'unbound'), 'evidence': deepcopy(evidence)}
        for fid in functions_by_key.get(key, ()):
            add_edge(sid, fid, 'document_function', evidence, label='文档描述')
        for binding in sorted(section.get('bindings', ()), key=lambda item: (item.get('kind', ''), item.get('target', ''))):
            target = binding_target(binding)
            if target:
                kind = binding['kind']
                binding_evidence[key, kind, target] = deepcopy(binding.get('evidence') or evidence)
                add_edge(sid, target, 'binds_' + kind, binding_evidence[key, kind, target],
                         label=_BINDING_LABELS[kind], binding={'kind': kind, 'target': target})
    # Entry roots already have explicit function_entry edges. Do not add a
    # parallel binds_entry that would inflate shortest-path alternatives.
    for fid, function in sorted(functions.items()):
        if fid not in nodes:
            continue
        key = nodes[fid].get('sectionKey')
        for binding in sorted(function.get('directBindings', ()), key=lambda item: (item.get('kind', ''), item.get('target', ''))):
            target = binding_target(binding)
            if not target:
                continue
            kind = binding['kind']
            evidence = (binding.get('evidence') or binding_evidence.get((key, kind, target))
                        or section_evidence.get(key))
            if kind == 'entry':
                existing = [edge for edge in edges if edge['from'] == fid and edge['to'] == target
                            and edge['kind'] == 'function_entry']
                if not existing:
                    add_edge(fid, target, 'function_entry', evidence, label=_BINDING_LABELS[kind],
                             binding={'kind': kind, 'target': target})
                elif evidence:
                    for edge in existing:
                        edge.setdefault('evidence', deepcopy(evidence))
                        edge['binding'] = {'kind': kind, 'target': target}
            else:
                add_edge(fid, target, 'binds_' + kind, evidence,
                         label=('功能绑定' + {'method': '方法', 'table': '表', 'config': '配置键'}[kind]
                                if function.get('featureLevel') else _BINDING_LABELS[kind]),
                         inherited=(function.get('featureLevel') is not None and
                                    binding not in function.get('ownDirectBindings', ())),
                         binding={'kind': kind, 'target': target})
    # Approved T20 addendum only. Raw/legacy graph indexes remain untouched.
    for dependency_index, record in enumerate((function_dependencies or {}).get('records', [])):
        source, target = record['from'], record['to']
        if (record.get('kind') == 'function_depends_on'
                and record.get('origin') == 'derived:function_depends_on'
                and source != target and nodes.get(source, {}).get('type') == 'function'
                and nodes.get(target, {}).get('type') == 'function'):
            add_edge(source, target, 'function_depends_on', record.get('evidence'),
                     certainty=record['certainty'], origin='derived:function_depends_on',
                     functionDependencyIndex=dependency_index,
                     viaCallback=record.get('proof', {}).get('viaCallback', False))
    adjacency, outgoing, incoming = _indexes(nodes, edges)
    result = {'nodes': nodes, 'edges': edges, 'adjacency': adjacency,
              'outgoing': outgoing, 'incoming': incoming, 'views': {}}
    if coverage_scope is not None:
        result['coverageScope'] = deepcopy(coverage_scope)
    # Reuse T16 on the unmodified source graph; its edge indexes must not be
    # interpreted as indexes into the independently compacted route graph.
    implementation_graph = dict(graph)
    if 'implementations' not in implementation_graph:
        implementation_graph['implementations'] = derive_implementations(graph, functions)
    coverage_model = _coverage_model(result)
    result['views'] = {nid: _view(result, nid, implementation_graph, functions, coverage_model)
                       for nid in sorted(nodes)}
    return result


ROUTE_PURE_JS = r'''
// T28: pure business paths and orthogonal coverage over explicit graph facts.
// No DOM, source analysis, presentation caps or runtime execution claims.
function routePath(graph, center, target) {
  const nodes = graph.nodes || {}, edges = graph.edges || [];
  const own = (object, key) => Object.prototype.hasOwnProperty.call(object, key);
  const empty = () => ({nodes:[], edges:[], alternatives:0, certain:false});
  if (!own(nodes, center) || !own(nodes, target) || nodes[center].type==='test' || nodes[target].type==='test') return empty();
  if (center === target) return {nodes:[center], edges:[], alternatives:0, certain:true};
  function directed(direction, certainOnly) {
    const index = graph[direction === 'down' ? 'outgoing' : 'incoming'] || {};
    const distances = new Map([[center,0]]), counts = new Map([[center,1n]]), previous = new Map();
    const queue = [center];
    for (let cursor=0; cursor<queue.length; cursor++) {
      const source = queue[cursor];
      if (distances.has(target) && distances.get(source) >= distances.get(target)) continue;
      const refs = [];
      for (const i of (index[source] || [])) {
        if (!Number.isInteger(i) || i<0 || i>=edges.length) continue;
        const edge = edges[i];
        if (edge[direction === 'down' ? 'from' : 'to'] !== source || !t28BusinessEdge(nodes,edge)) continue;
        if (certainOnly && edge.certainty !== 'certain') continue;
        const other = edge[direction === 'down' ? 'to' : 'from'];
        if (own(nodes,other)) refs.push([other,i]);
      }
      // Compare Unicode code points, matching Python str order (including
      // supplementary-plane IDs), not localeCompare or JS UTF-16 ordering.
      const compare = (a,b) => {
        const aa=Array.from(a[0]), bb=Array.from(b[0]);
        for (let j=0;j<Math.min(aa.length,bb.length);j++) {
          const diff=aa[j].codePointAt(0)-bb[j].codePointAt(0); if(diff) return diff;
        }
        return aa.length-bb.length || a[1]-b[1];
      };
      refs.sort(compare);
      for (const [other,i] of refs) {
        const distance=distances.get(source)+1;
        if (!distances.has(other)) {
          distances.set(other,distance); counts.set(other,counts.get(source));
          previous.set(other,[source,i]); queue.push(other);
        } else if (distances.get(other) === distance) {
          counts.set(other,counts.get(other)+counts.get(source));
        }
      }
    }
    if (!distances.has(target)) return null;
    const ids=[target], refs=[]; let cursor=target;
    while (cursor !== center) {
      const [source,i]=previous.get(cursor); cursor=source; ids.push(cursor); refs.push(i);
    }
    return {nodes:ids.reverse(),edges:refs.reverse(),count:counts.get(target)};
  }
  for (const certainOnly of [true,false]) {
    let paths=['down','up'].map(direction=>directed(direction,certainOnly)).filter(Boolean);
    if (paths.length) {
      const shortest=Math.min(...paths.map(path=>path.edges.length));
      paths=paths.filter(path=>path.edges.length===shortest);
      // BigInt stays internal: JSON counts remain numbers while safe, otherwise
      // exact decimal strings, matching route_path rather than rounded Numbers.
      const alternatives=paths.reduce((sum,path)=>sum+path.count,0n)-1n;
      return {nodes:paths[0].nodes,edges:paths[0].edges,
        alternatives:alternatives<=BigInt(Number.MAX_SAFE_INTEGER)?Number(alternatives):alternatives.toString(),
        certain:certainOnly};
    }
  }
  return empty();
}
'''


COVERAGE_PURE_JS = r'''
function t28Compare(a,b) {
  const aa=Array.from(a),bb=Array.from(b);
  for(let i=0;i<Math.min(aa.length,bb.length);i++){
    const diff=aa[i].codePointAt(0)-bb[i].codePointAt(0);if(diff)return diff;
  }
  return aa.length-bb.length;
}
function t28BusinessEdge(nodes,edge) {
  const own=(object,key)=>Object.prototype.hasOwnProperty.call(object,key);
  return edge.kind!=='exercises'&&!edge.mocked&&[edge.from,edge.to].every(id=>own(nodes,id)&&nodes[id].type!=='test');
}
function t28Distances(graph,id,direction,excluded=new Set()) {
  const nodes=graph.nodes||{},edges=graph.edges||[],own=(object,key)=>Object.prototype.hasOwnProperty.call(object,key);
  if(!own(nodes,id)||nodes[id].type==='test')return {};
  const index=graph[direction==='down'?'outgoing':'incoming']||{},found=new Map([[id,0]]),queue=[id];
  for(let cursor=0;cursor<queue.length;cursor++){
    const source=queue[cursor];
    for(const i of (own(index,source)?index[source]:[])){
      if(!Number.isInteger(i)||i<0||i>=edges.length)continue;
      const edge=edges[i];
      if(edge[direction==='down'?'from':'to']!==source||!t28BusinessEdge(nodes,edge))continue;
      const other=edge[direction==='down'?'to':'from'];
      if(excluded.has(other))continue;
      if(!found.has(other)){found.set(other,found.get(source)+1);queue.push(other);}
    }
  }
  found.delete(id);
  return Object.fromEntries([...found].sort((a,b)=>t28Compare(a[0],b[0])));
}
function t28CoverageModel(graph) {
  const nodes=graph.nodes||{},edges=graph.edges||[],own=(object,key)=>Object.prototype.hasOwnProperty.call(object,key);
  const parent=new Map(Object.keys(nodes).filter(id=>nodes[id].type==='method').map(id=>[id,id]));
  function root(id){while(parent.get(id)!==id){parent.set(id,parent.get(parent.get(id)));id=parent.get(id);}return id;}
  for(const edge of edges)if(edge.kind==='implemented_by'&&edge.certainty==='certain'&&!edge.mocked&&parent.has(edge.from)&&parent.has(edge.to))parent.set(root(edge.to),root(edge.from));
  const groups=new Map(),members=new Map();
  for(const id of parent.keys()){const key=root(id);if(!groups.has(key))groups.set(key,new Set());groups.get(key).add(id);}
  for(const id of parent.keys())members.set(id,groups.get(root(id)));
  const targets=new Map(),tests=new Map(),handlers=new Map(),bindings=new Map(),children=new Map();
  const add=(map,key,value)=>{if(!map.has(key))map.set(key,new Set());map.get(key).add(value);};
  for(const edge of edges){
    const a=edge.from,b=edge.to,kind=edge.kind;
    if(edge.mocked||!own(nodes,a)||!own(nodes,b))continue;
    if(kind==='exercises'&&nodes[a].type==='test'&&members.has(b)){add(targets,a,b);add(tests,b,a);}
    else if(kind==='handled_by'&&['entry','task'].includes(nodes[a].type)&&members.has(b))add(handlers,a,b);
    else if(nodes[a].type==='function'){
      if((['function_entry','binds_entry'].includes(kind)&&['entry','task'].includes(nodes[b].type))||(kind==='binds_method'&&members.has(b)))add(bindings,a,b);
      else if(kind==='feature_child'&&nodes[b].type==='function')add(children,a,b);
    }
  }
  const prefixes=graph.coverageScope?.frameworkPathPrefixes||[];
  const frameworkMethods=new Set(Object.keys(nodes).filter(id=>nodes[id].type==='method'&&!nodes[id].dataOperation&&prefixes.some(prefix=>(nodes[id].sourcePath||'').startsWith(prefix))));
  return {members,targets,tests,handlers,bindings,children,frameworkMethods,distances:new Map()};
}
function t28CoverageMembers(ids,model) {
  return new Set([...ids].flatMap(id=>[...(model.members.get(id)||[])]));
}
function t28CoverageDistances(graph,id,direction,model,skipFramework=false) {
  if(!model.distances.has(id))model.distances.set(id,new Map());
  const cached=model.distances.get(id),key=direction+(skipFramework?':indirect':'');
  if(!cached.has(key))cached.set(key,t28Distances(graph,id,direction,skipFramework?model.frameworkMethods:new Set()));
  return cached.get(key);
}
function t28CoverageScope(graph,id,model) {
  const nodes=graph.nodes||{},own=(object,key)=>Object.prototype.hasOwnProperty.call(object,key),empty=()=>({direct:[],indirect:[],targets:[]});
  if(!own(nodes,id))return empty();
  const kind=nodes[id].type;
  if(kind==='test')return {direct:[],indirect:[],targets:[...(model.targets.get(id)||[])].sort(t28Compare)};
  let directMethods=new Set();
  if(kind==='method')directMethods.add(id);
  else if(['entry','task'].includes(kind))directMethods=new Set(model.handlers.get(id)||[]);
  else if(kind==='function'){
    const functions=new Set([id]),queue=[id];
    for(let cursor=0;cursor<queue.length;cursor++)for(const child of (model.children.get(queue[cursor])||[]))if(!functions.has(child)){functions.add(child);queue.push(child);}
    for(const fid of functions)for(const target of (model.bindings.get(fid)||[])){
      if(nodes[target].type==='method')directMethods.add(target);
      else for(const mid of (model.handlers.get(target)||[]))directMethods.add(mid);
    }
  }
  directMethods=t28CoverageMembers(directMethods,model);
  const related=new Set(),skipFramework=!model.frameworkMethods.has(id);
  if(['method','table','config'].includes(kind)){
    for(const subject of (model.members.get(id)||[id])){
      if(skipFramework&&model.frameworkMethods.has(subject))continue;
      for(const nid of Object.keys(t28CoverageDistances(graph,subject,'up',model,skipFramework)))related.add(nid);
    }
  }else if(['entry','task','function','section'].includes(kind)){
    for(const nid of Object.keys(t28CoverageDistances(graph,id,'down',model,skipFramework)))related.add(nid);
  }
  const direct=new Set([...directMethods].flatMap(mid=>[...(model.tests.get(mid)||[])]));
  const indirectMethods=[...t28CoverageMembers(related,model)].filter(mid=>!skipFramework||!model.frameworkMethods.has(mid));
  const indirectIds=[...new Set(indirectMethods.flatMap(mid=>[...(model.tests.get(mid)||[])]))].filter(tid=>!direct.has(tid));
  return {direct:[...direct].sort(t28Compare),indirect:indirectIds.sort(t28Compare),targets:[]};
}
function coverageScope(graph,id) {
  return t28CoverageScope(graph,id,t28CoverageModel(graph));
}
function t28TestBackground(graph,targets,model) {
  const seeds=t28CoverageMembers(targets,model),ids=new Set(seeds);
  for(const seed of seeds)for(const nid of Object.keys(t28CoverageDistances(graph,seed,'down',model)))ids.add(nid);
  return ids;
}
'''

ROUTE_PURE_JS += COVERAGE_PURE_JS
