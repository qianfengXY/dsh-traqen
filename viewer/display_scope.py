"""Shared display-node scope and projection; raw facts and coverage are immutable.

Certain implementation members are one display endpoint: gather each member's
directed scope before projection and capping. No extra business edges are added.
"""

DISPLAY_SCOPE_JS = r'''
  const t32DisplayModels=new WeakMap();
  function t32DisplayModel(graph){
    if(t32DisplayModels.has(graph))return t32DisplayModels.get(graph);
    const nodes=graph.nodes||{},coverage=t28CoverageModel(graph),aliases=new Map(),members=new Map();
    const pairs=(graph.edges||[]).filter(e=>e.kind==='implemented_by'&&e.certainty==='certain'&&!e.mocked),interfaces=new Set(pairs.map(e=>e.from)),implementations=new Set(pairs.map(e=>e.to));
    const rank=id=>interfaces.has(id)?implementations.has(id)?1:0:2;
    for(const id of Object.keys(nodes)){
      const group=[...(coverage.members.get(id)||[id])].sort((a,b)=>rank(a)-rank(b)||t28Compare(a,b)),key=group[0];
      aliases.set(id,key);if(!members.has(key))members.set(key,group);
    }
    const model={aliases,members};t32DisplayModels.set(graph,model);return model;
  }
  function t32DisplayIds(graph,ids,exclude=null){
    const {aliases}=t32DisplayModel(graph),center=aliases.get(exclude);
    return [...new Set([...ids].map(id=>aliases.get(id)).filter(id=>id&&id!==center))].sort(t28Compare);
  }
  function t32MemberIds(graph,ids){
    const {aliases,members}=t32DisplayModel(graph);
    return [...new Set([...ids].flatMap(id=>members.get(aliases.get(id))||[id]))];
  }
  // A display node is one endpoint: inspect every certain member before
  // projection. Keep raw graph facts and the canonical coverage policy intact.
  function t62SelectionScope(graph,id){
    const cache=t62SelectionScope.cache??=new WeakMap();
    if(!cache.has(graph))cache.set(graph,new Map());
    const saved=cache.get(graph);if(saved.has(id))return saved.get(id);
    const base=selectionScope(graph,id),{aliases,members}=t32DisplayModel(graph);
    const group=members.get(aliases.get(id))||[id];
    if(group.length===1){saved.set(id,base);return base;}
    const scopes=group.map(member=>selectionScope(graph,member)),result={...base,stats:{}};
    for(const direction of ['up','down']){
      const found={};
      for(const scope of scopes)for(const [other,distance] of Object.entries(scope[direction]))
        if(!group.includes(other))found[other]=Math.min(found[other]??Infinity,distance);
      result[direction]=Object.fromEntries(Object.entries(found).sort(([a],[b])=>t28Compare(a,b)));
      result.stats[direction]=Object.fromEntries(Object.keys(base.stats[direction]).map(type=>[type,{direct:0,reachable:0}]));
      for(const [other,distance] of Object.entries(found)){
        const count=result.stats[direction][graph.nodes[other].type];count.reachable++;if(distance===1)count.direct++;
      }
    }
    result.ids=[...new Set([...group,...scopes.flatMap(scope=>scope.ids)])].sort(t28Compare);
    result.byType=Object.fromEntries(Object.keys(base.byType).map(type=>[type,result.ids.filter(other=>graph.nodes[other].type===type)]));
    saved.set(id,result);return result;
  }
  function t62SubjectView(graph,id){
    const {aliases,members}=t32DisplayModel(graph),group=members.get(aliases.get(id))||[id];
    if(group.length===1)return graph.views[id];
    // Retain existing contextual candidates; only merged subjects need the union.
    return {...t62SelectionScope(graph,id),ids:[...new Set(group.flatMap(member=>graph.views[member]?.ids||[]))].sort(t28Compare)};
  }
  function t32DisplayScope(graph,scope){
    const {aliases}=t32DisplayModel(graph),center=aliases.get(scope.id),types=['function','section','entry','task','method','table','config','test'];
    const result={...scope,id:center||scope.id,stats:{}};
    for(const direction of ['up','down']){
      const found={};
      for(const [id,distance] of Object.entries(scope[direction])){
        const key=aliases.get(id);if(!key||key===center)continue;
        found[key]=Math.min(found[key]??Infinity,distance);
      }
      result[direction]=Object.fromEntries(Object.entries(found).sort(([a],[b])=>t28Compare(a,b)));
      result.stats[direction]=Object.fromEntries(types.map(type=>[type,{direct:0,reachable:0}]));
      for(const [id,distance] of Object.entries(found)){
        const count=result.stats[direction][graph.nodes[id].type];count.reachable++;if(distance===1)count.direct++;
      }
    }
    result.ids=t32DisplayIds(graph,scope.ids,scope.id);
    result.byType=Object.fromEntries(types.map(type=>[type,result.ids.filter(id=>graph.nodes[id].type===type)]));
    // Deliberately retain the very same coverage object and raw membership in
    // the caller; tests are an orthogonal relation, never contracted counts.
    return result;
  }
'''
