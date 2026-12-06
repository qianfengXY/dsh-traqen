"""T46 DOM-free subject-relative SCC ranks; presentation only, no scope changes."""

SUBJECT_LAYOUT_JS = r'''
// Use the complete graph, not a finite/capped drawing: inspection, reveal and
// coverage expansion cannot change a main-chain column's meaning.
const t46RankModels=new WeakMap();
function t46SubjectRanks(graph,aliases,center) {
  let model=t46RankModels.get(graph);
  if(!model){
    const nodes=graph.nodes||{},compare=(a,b)=>a<b?-1:a>b?1:0;
    const ids=[...new Set(Object.values(aliases))].sort(compare),next=new Map(ids.map(id=>[id,new Set()]));
    const kinds=new Set(['feature_child','document_function','function_entry','binds_entry','function_method','binds_method','function_table','binds_table','handled_by','calls','implemented_by','registers','accesses','reads_config']);
    for(const edge of t31DrawingEdges(graph)){
      const a=aliases[edge.from],b=aliases[edge.to];
      if(!edge.mocked&&kinds.has(edge.kind)&&a!==b&&next.has(a)&&next.has(b))next.get(a).add(b);
    }
    let serial=0;const numbers=new Map(),low=new Map(),stack=[],active=new Set(),components=[],component=new Map();
    function visit(id){
      numbers.set(id,serial);low.set(id,serial++);stack.push(id);active.add(id);
      for(const other of next.get(id)){
        if(!numbers.has(other)){visit(other);low.set(id,Math.min(low.get(id),low.get(other)));}
        else if(active.has(other))low.set(id,Math.min(low.get(id),numbers.get(other)));
      }
      if(low.get(id)===numbers.get(id)){
        const members=[];let other;
        do{other=stack.pop();active.delete(other);component.set(other,components.length);members.push(other);}while(other!==id);
        components.push(members.sort(compare));
      }
    }
    ids.forEach(id=>{if(!numbers.has(id))visit(id);});
    const down=components.map(()=>new Set()),up=components.map(()=>new Set()),code=components.map(group=>group.some(id=>nodes[id]?.type==='method'));
    for(const [id,refs]of next)for(const other of refs){const a=component.get(id),b=component.get(other);if(a!==b){down[a].add(b);up[b].add(a);}}
    const degree=up.map(refs=>refs.size),order=degree.flatMap((n,i)=>n?[]:[i]);
    for(let cursor=0;cursor<order.length;cursor++)for(const b of down[order[cursor]])if(!--degree[b])order.push(b);
    // Coverage is not a business edge. Keep a separate call-only DAG for test
    // subjects so unrelated callers never become upstream steps of a test.
    const callDown=components.map(()=>new Set());
    for(const edge of t31DrawingEdges(graph))if(!edge.mocked&&['calls','implemented_by'].includes(edge.kind)){
      const a=component.get(aliases[edge.from]),b=component.get(aliases[edge.to]);
      if(a!==undefined&&b!==undefined&&a!==b&&code[a]&&code[b])callDown[a].add(b);
    }
    model={component,components,down,up,callDown,code,order,cache:new Map()};t46RankModels.set(graph,model);
  }
  const subject=aliases[center],key=model.component.get(subject);
  if(model.cache.has(key))return model.cache.get(key);
  const {component,components,down,up,code,order}=model,n=components.length;
  const before=Array(n).fill(-Infinity),after=Array(n).fill(-Infinity);
  const testSubject=graph.nodes?.[subject]?.type==='test';
  if(testSubject){
    for(const edge of t31DrawingEdges(graph))if(!edge.mocked&&edge.kind==='exercises'&&aliases[edge.from]===subject){
      const target=component.get(aliases[edge.to]);if(target!==undefined&&code[target])after[target]=1;
    }
    for(const a of order)if(Number.isFinite(after[a]))for(const b of model.callDown[a])after[b]=Math.max(after[b],after[a]+1);
  }else if(key!==undefined){before[key]=after[key]=0;
    for(const a of [...order].reverse())if(a!==key)for(const b of down[a])if(Number.isFinite(before[b]))before[a]=Math.max(before[a],before[b]+Number(code[a]));
    for(const b of order)if(b!==key)for(const a of up[b])if(Number.isFinite(after[a]))after[b]=Math.max(after[b],after[a]+Number(code[b]));
  }
  const ranks=Array(n).fill(null),related=Array(n).fill(false);
  for(let a=0;a<n;a++)if(code[a]){
    if(a===key){ranks[a]=0;related[a]=true;}
    else if(Number.isFinite(before[a])){ranks[a]=-before[a];related[a]=true;}
    else if(Number.isFinite(after[a])){ranks[a]=after[a];related[a]=true;}
  }
  // Final user ruling: a non-cone helper is a branch BELOW its caller, not a
  // new column between the primary chain and the subject. Branch edges are
  // explicitly exempt from the primary left-to-right DAG constraint.
  const anchor=Array(n).fill(null),reason=Array(n).fill(null);
  const primary=order.filter(a=>code[a]&&related[a]);
  const anchorId=a=>components[a].filter(id=>graph.nodes[id]?.type==='method').sort()[0]||components[a][0];
  const closest=list=>[...new Set(list)].sort((a,b)=>Math.abs(ranks[a])-Math.abs(ranks[b])||ranks[a]-ranks[b]||anchorId(a).localeCompare(anchorId(b)))[0]??null;
  const fallback=closest(primary);
  // A test-only subject may have no business-cone code at all. There is then
  // no primary caller to share: retain an ordinary SCC DAG for the standalone
  // covered code instead of piling its entire call graph into one column.
  // These remain explicitly non-cone branches, never synthetic primary nodes.
  const standalone=Array(n).fill(0);
  if(!primary.length)for(const a of order)for(const b of down[a])standalone[b]=Math.max(standalone[b],standalone[a]+Number(code[a]));
  for(const a of order){
    if(code[a]&&related[a]){anchor[a]=a;continue;}
    const callers=[...up[a]].filter(p=>code[p]&&related[p]);
    const inherited=[...up[a]].map(p=>anchor[p]).filter(p=>p!==null);
    anchor[a]=closest(callers.length?callers:inherited);
    if(code[a])reason[a]=callers.length?'direct-primary-caller':anchor[a]!==null?'inherited-primary-caller':'nearest-primary-no-caller';
  }
  for(const a of order)if(code[a]&&!related[a]){
    if(anchor[a]===null)anchor[a]=fallback;
    ranks[a]=anchor[a]===null?standalone[a]:ranks[anchor[a]];
    if(!primary.length)reason[a]='no-primary-business-dag';
  }
  const result={ranks:Object.fromEntries([...component].filter(([id,a])=>code[a]).map(([id,a])=>[id,ranks[a]])),
    components:Object.fromEntries(component),auxiliary:Object.fromEntries([...component].filter(([id,a])=>code[a]).map(([id,a])=>[id,!related[a]])),
    anchors:Object.fromEntries([...component].filter(([id,a])=>code[a]&&!related[a]).map(([id,a])=>[id,{id:anchor[a]===null?null:anchorId(anchor[a]),rank:ranks[a],reason:reason[a]}])),
    unrelated:[...component].filter(([id,a])=>code[a]&&!related[a]).map(([id])=>id)};
  model.cache.set(key,result);return result;
}
'''
