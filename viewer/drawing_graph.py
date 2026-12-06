"""T31b presentation-only feature-edge reduction; raw graph facts stay intact.

The complete reduced graph supplies finite-depth steps. A visible-node projection
rechecks redundancy, so an ancestor's binding returns when its descendant is not
actually displayed. Certain implementation components are one target identity.
"""

DRAWING_GRAPH_JS = r'''
// Page-only coverage policy. Business identity is two directed walks from the
// PAGE subject, never the inspection, test targets, ranks or an undirected cone.
function t46gCoverageContext(graph, subjectId) {
  const cache=t46gCoverageContext.cache||(t46gCoverageContext.cache=new WeakMap());
  let subjects=cache.get(graph);if(!subjects){subjects=new Map();cache.set(graph,subjects);}
  if(subjects.has(subjectId))return subjects.get(subjectId);
  const aliases=typeof t32DisplayModel==='function'?t32DisplayModel(graph).aliases:t31DepthModel(graph).aliases;
  const alias=id=>aliases.get(id)||id,subject=alias(subjectId),testSubject=graph.nodes?.[subjectId]?.type==='test';
  const coverage=selectionScope(graph,subjectId).coverage,tests=new Set([...coverage.direct,...coverage.indirect]);
  const frameworkMethods=t28CoverageModel(graph).frameworkMethods,skipFramework=!frameworkMethods.has(subjectId);
  const businessIds=new Set([...t31BusinessIds(graph,subjectId,'all')].map(alias));
  const mocked=edge=>edge.mocked===true||edge.flags?.mocked===true;
  const directTargets=new Set([subject]),rangeType=graph.nodes?.[subjectId]?.type;
  if(['entry','task','function','section'].includes(rangeType)){
    const model=t28CoverageModel(graph),features=new Set([subjectId]),queue=[subjectId];
    if(rangeType==='function')for(let i=0;i<queue.length;i++)for(const child of model.children.get(queue[i])||[])if(!features.has(child)){features.add(child);queue.push(child);}
    const bound=rangeType==='function'?[...features].flatMap(id=>[...(model.bindings.get(id)||[])]):[subjectId];
    for(const id of bound)for(const method of graph.nodes?.[id]?.type==='method'?[id]:model.handlers.get(id)||[])directTargets.add(alias(method));
  }
  const kind=edge=>{
    if(edge.kind!=='exercises'||mocked(edge))return null;
    if(testSubject)return edge.from===subjectId?'direct':'indirect';
    // Entry/task/function coverage is direct only on handler/bound methods,
    // not on every downstream target exercised by the same direct test.
    if(directTargets.has(alias(edge.to))&&businessIds.has(alias(edge.to)))return 'direct';
    return coverage.indirect.includes(edge.from)&&businessIds.has(alias(edge.to))&&(!skipFramework||!frameworkMethods.has(edge.to))?'indirect':null;
  };
  const helper=edge=>!testSubject&&edge.kind==='exercises'&&!mocked(edge)&&graph.nodes?.[edge.from]?.type==='test'&&!businessIds.has(alias(edge.to));
  const result={testSubject,alias,businessIds,coverage,tests,kind,helper};subjects.set(subjectId,result);return result;
}
function t31DrawingEdges(graph, visibleIds=null) {
  const nodes=graph.nodes||{},edges=graph.edges||[];
  const cache=t31DrawingEdges.cache||(t31DrawingEdges.cache=new WeakMap());
  let model=cache.get(graph);
  if(!model){
    const parents=new Map(Object.keys(nodes).filter(id=>nodes[id].type==='method').map(id=>[id,id]));
    const root=id=>{let key=id;while(parents.get(key)!==key)key=parents.get(key);return key;};
    for(const edge of edges)if(edge.kind==='implemented_by'&&edge.certainty==='certain'&&!edge.mocked&&parents.has(edge.from)&&parents.has(edge.to)){
      const a=root(edge.from),b=root(edge.to);if(a!==b)parents.set(a<b?b:a,a<b?a:b);
    }
    const targetKey=id=>parents.has(id)?root(id):id;
    const children=new Map(),descendants=new Map(),bindings=new Map();
    for(const edge of edges)if(edge.kind==='feature_child'){
      if(!children.has(edge.from))children.set(edge.from,new Set());children.get(edge.from).add(edge.to);
    }
    const reducible=edge=>nodes[edge.from]?.type==='function'&&['entry','task','method','table'].includes(nodes[edge.to]?.type);
    for(const edge of edges)if(reducible(edge)){
      const key=targetKey(edge.to);if(!bindings.has(key))bindings.set(key,[]);bindings.get(key).push(edge);
    }
    for(const id of Object.keys(nodes).filter(id=>nodes[id].type==='function')){
      const found=new Set(),queue=[...(children.get(id)||[])];
      for(let cursor=0;cursor<queue.length;cursor++){
        const child=queue[cursor];if(child===id||found.has(child))continue;found.add(child);
        queue.push(...(children.get(child)||[]));
      }
      descendants.set(id,found);
    }
    model={targetKey,reducible,descendants,bindings};cache.set(graph,model);
  }
  const visible=visibleIds==null?null:new Set(visibleIds);
  return edges.filter(edge=>{
    if(!model.reducible(edge)||visible&&(!visible.has(edge.from)||!visible.has(edge.to)))return true;
    const descendants=model.descendants.get(edge.from)||new Set();
    return !(model.bindings.get(model.targetKey(edge.to))||[]).some(other=>descendants.has(other.from)&&
      (!visible||visible.has(other.from)&&visible.has(other.to)));
  });
}
'''
