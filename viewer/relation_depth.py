"""T31 pure directed relation-depth projection, independent of DOM and layout.

The all branch returns its caller's complete T28/T21 scope unchanged. Finite
traversal contracts certain implementation components before two separate BFS
walks over the complete reduced drawable business graph; it never traverses
coverage, mocked facts, legacy-hidden function_depends_on facts,
or a mixed-direction path. Configuration reads are directed business steps. These finite-only exclusions do not change ALL.
"""

RELATION_DEPTH_JS = r'''
  function t31NormalizeDepth(value) {
    if(value==='all')return 'all';
    const text=String(value),number=Number(text);
    return /^\d+$/.test(text)&&Number.isSafeInteger(number)&&number>=1?String(number):'all';
  }
  function t32ClampDepth(value,max) {
    const normalized=t31NormalizeDepth(value);
    return normalized==='all'?'all':String(Math.max(1,Math.min(Number(normalized),Math.max(1,max))));
  }
  const t31DepthModels=new WeakMap();
  function t31DepthModel(graph) {
    if(t31DepthModels.has(graph))return t31DepthModels.get(graph);
    const nodes=graph.nodes||{},coverage=t28CoverageModel(graph),aliases=new Map(),members=new Map();
    for(const id of Object.keys(nodes)){
      const group=[...(coverage.members.get(id)||[id])].sort(t28Compare),key=group[0];
      aliases.set(id,key);if(!members.has(key))members.set(key,group);
    }
    const up=new Map(),down=new Map(),add=(map,a,b)=>{if(!map.has(a))map.set(a,new Set());map.get(a).add(b);};
    // Reduction must precede BFS: an inherited parent binding is not a
    // one-hop shortcut past the feature children that own the same target.
    // Configuration reads are drawable directed business edges in every depth.
    // Unsupported legacy kinds never filter the caller's ALL facts/scope.
    for(const edge of t31DrawingEdges(graph)){
      if(!t28BusinessEdge(nodes,edge)||edge.kind==='function_depends_on')continue;
      const a=aliases.get(edge.from),b=aliases.get(edge.to);if(a===b)continue;
      add(down,a,b);add(up,b,a);
    }
    const model={aliases,members,up,down,cache:new Map()};t31DepthModels.set(graph,model);return model;
  }
  function t31DepthDistances(graph,id) {
    const model=t31DepthModel(graph),key=model.aliases.get(id);
    if(model.cache.has(key))return model.cache.get(key);
    const result={up:{},down:{},maxDistance:0};
    if(!graph.nodes?.[id]||graph.nodes[id].type==='test')return result;
    for(const direction of ['up','down']){
      const found=new Map([[key,0]]),queue=[key];
      for(let cursor=0;cursor<queue.length;cursor++){
        const source=queue[cursor];
        for(const other of model[direction].get(source)||[])if(!found.has(other)){
          found.set(other,found.get(source)+1);queue.push(other);
        }
      }
      found.delete(key);
      for(const [other,distance] of found)for(const member of model.members.get(other)||[]){
        result[direction][member]=distance;result.maxDistance=Math.max(result.maxDistance,distance);
      }
    }
    model.cache.set(key,result);return result;
  }
  function t31BusinessIds(graph,id,depth) {
    const normalized=t31NormalizeDepth(depth),distances=t31DepthDistances(graph,id),limit=normalized==='all'?Infinity:Number(normalized),model=t31DepthModel(graph);
    const ids=new Set(model.members.get(model.aliases.get(id))||[id]);
    for(const direction of ['up','down'])for(const [other,distance] of Object.entries(distances[direction]))if(distance<=limit)ids.add(other);
    return ids;
  }
  function t31VisibleTests(graph,coverage,businessIds,extra=[]) {
    const result=new Set([...coverage.direct,...extra]),indirect=new Set(coverage.indirect);
    for(const edge of graph.edges||[])if(edge.kind==='exercises'&&!edge.mocked&&indirect.has(edge.from)&&businessIds.has(edge.to))result.add(edge.from);
    return result;
  }
  function t31LimitScope(graph,id,depth,fullScope) {
    depth=t31NormalizeDepth(depth);if(depth==='all')return fullScope;
    const distances=t31DepthDistances(graph,id),allowed=t31BusinessIds(graph,id,depth),types=Object.keys(fullScope.byType),stats={};
    const up={},down={};
    for(const [direction,found] of [['up',up],['down',down]]){
      stats[direction]=Object.fromEntries(types.map(type=>[type,{direct:0,reachable:0}]));
      for(const [other,distance] of Object.entries(distances[direction]))if(distance<=Number(depth)){
        found[other]=distance;const counts=stats[direction][graph.nodes[other].type];counts.reachable++;if(distance===1)counts.direct++;
      }
    }
    const tests=t31VisibleTests(graph,fullScope.coverage,allowed),associated=new Set([...allowed,...tests]);associated.delete(id);
    const ids=[...associated].sort(t28Compare),byType=Object.fromEntries(types.map(type=>[type,ids.filter(other=>graph.nodes[other]?.type===type)]));
    return {id,up,down,stats,ids,byType,depth,coverage:fullScope.coverage};
  }
  function t31PanelRead(getStorage) {
    try{return getStorage().getItem('traqen.detailPanel.open')==='open';}catch(_){return false;}
  }
  function t31PanelWrite(getStorage,open) {
    try{getStorage().setItem('traqen.detailPanel.open',open?'open':'closed');}catch(_){}return !!open;
  }
  function t34PanelWidthRead(getStorage) {
    try{const w=Number(getStorage().getItem('traqen.detailPanel.width'));if(Number.isFinite(w)&&w>=320)return Math.round(w);}catch(_){}
    return 460;
  }
  function t34PanelWidthWrite(getStorage,width) {
    try{getStorage().setItem('traqen.detailPanel.width',String(width));}catch(_){}return width;
  }
'''
