"""Pure T28 selection scope: business direction plus orthogonal test coverage.

No default view, presentation cap, sibling walk or collapsedTestIds participates.
Tests may be associated items but never business ancestors/descendants. A test's
associated items are its original validation targets and their business context.
"""
if __package__:
    from .route_map import (COVERAGE_PURE_JS, NODE_TYPES, _coverage_distances,
                            _coverage_model, _coverage_scope, _test_background)
else:
    from route_map import (COVERAGE_PURE_JS, NODE_TYPES, _coverage_distances,
                           _coverage_model, _coverage_scope, _test_background)


def selection_scope(graph, id):
    """Return {id, up, down, stats, byType, ids, coverage}, without file access.

    ``graph`` is the result of ``derive_routes``. All eight types are present in
    ``stats`` and ``byType``, including zero/empty records. ``reachable`` includes
    direct neighbors and counts each node once per direction. A cyclic node can
    be upstream AND downstream, but appears only once in ``byType`` and ``ids``.
    IDs use Python's Unicode code-point ordering, also implemented in JS below.
    Unknown centers return the same empty shape, retaining the requested ID.
    """
    nodes, model = graph.get('nodes', {}), _coverage_model(graph)
    up, down = (_coverage_distances(graph, id, direction, model) for direction in ('up', 'down'))
    coverage = _coverage_scope(graph, id, model)
    stats = {}
    for direction, distances in (('up', up), ('down', down)):
        stats[direction] = {kind: {'direct': 0, 'reachable': 0} for kind in NODE_TYPES}
        for nid, distance in distances.items():
            counts = stats[direction][nodes[nid]['type']]
            counts['reachable'] += 1
            if distance == 1:
                counts['direct'] += 1
    associated = set(up) | set(down) | set(coverage['direct']) | set(coverage['indirect'])
    if nodes.get(id, {}).get('type') == 'test':
        associated.update(_test_background(graph, coverage['targets'], model))
    associated.discard(id)
    ids = sorted(associated)
    by_type = {kind: [nid for nid in ids if nodes[nid]['type'] == kind]
               for kind in NODE_TYPES}
    return {'id': id, 'up': up, 'down': down, 'stats': stats,
            'byType': by_type, 'ids': ids, 'coverage': coverage}


# Keep this exported snippet independently executable for small synthetic users.
SELECTION_PURE_JS = COVERAGE_PURE_JS + r'''
// T28: directed business scope plus separate coverage, with no presentation cap.
function selectionScope(graph, id) {
  const nodes=graph.nodes||{},types=['function','section','entry','task','method','table','config','test'];
  const model=t28CoverageModel(graph),coverage=t28CoverageScope(graph,id,model);
  const up=t28CoverageDistances(graph,id,'up',model),down=t28CoverageDistances(graph,id,'down',model),stats={};
  for(const [direction,found] of [['up',up],['down',down]]){
    stats[direction]=Object.fromEntries(types.map(type=>[type,{direct:0,reachable:0}]));
    for(const [nid,distance] of Object.entries(found)){
      const counts=stats[direction][nodes[nid].type];counts.reachable++;
      if(distance===1)counts.direct++;
    }
  }
  const associated=new Set([...Object.keys(up),...Object.keys(down),...coverage.direct,...coverage.indirect]);
  if(Object.prototype.hasOwnProperty.call(nodes,id)&&nodes[id].type==='test')for(const nid of t28TestBackground(graph,coverage.targets,model))associated.add(nid);
  associated.delete(id);
  const ids=[...associated].sort(t28Compare);
  const byType=Object.fromEntries(types.map(type=>[type,ids.filter(nid=>nodes[nid].type===type)]));
  return {id,up,down,stats,byType,ids,coverage};
}
'''
