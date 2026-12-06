"""T24/T25/T25b/T30/T30b design-kit geometry, exported as a DOM-free JS function.

``kitLayout(graph, ids, options={})`` does not mutate its inputs. Lane/node/edge
arrays can be passed to ``TraqenKit.renderMap``; the caller supplies semantic
styles and callbacks. ``points`` use the kit's ``[x, y]`` representation.

Certain ``implemented_by`` components are atomic display nodes. ``aliases``
resolves raw IDs, and each display position has all original ``memberIds`` for
selection/hand lookup. Edge ``id``/``index`` are indexes into graph.edges;
``rawFrom``/``rawTo`` retain graph direction; business arrows, including reads,
leave the source's right side and enter the target's left. Internal implementation edges have
no drawable geometry and are recorded in ``inlineEdges`` instead.

``hiddenIds`` contains raw candidate IDs hidden by depth OR collapsed lanes;
``hiddenLevels`` contains undisplayed signed subject-relative code ranks, on
either side of the nearest-first default window. Geometry comes from options.geometry,
otherwise the kit global, with the published constants as a DOM-free fallback.
The adapter passes measured availableWidth/availableHeight; roomy columns receive equal
extra space. Tight columns share a scale down to the 124px node floor; integer
remainder goes to the last expanded column. Data/config nodes have a 24px left
inset, with a 30px outer-frame corridor to the last code column. A first-row
current translates every row 8px down without changing logical row numbers.
rowAnchors/rowReservations preserve existing logical columns and rows when
lanes/depth/capped coverage targets change, without changing graph facts.
Every subject splits documents by absolute tree depth, labelling multi-level
views only; default code columns adapt to available width (3 / 2 / 1).
Coverage leaves test-left and enters method-right, keeping
all route points inside that interval, with distributed high-fan-in side ports.
"""

if __package__:
    from .drawing_graph import DRAWING_GRAPH_JS
    from .subject_layout import SUBJECT_LAYOUT_JS
else:
    from drawing_graph import DRAWING_GRAPH_JS
    from subject_layout import SUBJECT_LAYOUT_JS

KIT_LAYOUT_JS = DRAWING_GRAPH_JS + SUBJECT_LAYOUT_JS + r'''
// T48 page evidence projection: stop each upstream branch at its nearest
// authored function; retain the real connecting path, never its ancestors.
function t48EvidenceChain(graph,center,aliases={}) {
  const nodes=graph.nodes||{},alias=id=>aliases instanceof Map?(aliases.get(id)||id):(aliases[id]||id);
  if(nodes[center]?.type==='test')return [];
  const kinds=new Set(['handled_by','calls','implemented_by','registers','accesses','reads_config',
    'function_entry','binds_entry','binds_method','function_method','binds_table','function_table','binds_config']);
  const up=new Map(),toward=new Map(),add=(map,a,b)=>{if(!map.has(a))map.set(a,new Set());map.get(a).add(b);};
  for(const edge of t31DrawingEdges(graph))if(kinds.has(edge.kind)&&!edge.mocked&&edge.flags?.mocked!==true){
    const a=alias(edge.from),b=alias(edge.to);if(a!==b)add(up,b,a);
  }
  const subject=alias(center),seen=new Set([subject]),queue=[subject],features=[];
  for(let i=0;i<queue.length;i++){
    const id=queue[i];if(nodes[id]?.type==='function'){features.push(id);continue;}
    for(const parent of up.get(id)||[]){add(toward,parent,id);if(!seen.has(parent)){seen.add(parent);queue.push(parent);}}
  }
  const kept=new Set(features),paths=[...features];
  for(let i=0;i<paths.length;i++)for(const id of toward.get(paths[i])||[])if(!kept.has(id)){kept.add(id);paths.push(id);}
  return [...kept].sort();
}
function t48DirectTests(graph,ids,expanded=false) {
  const ordered=[...new Set(ids)].filter(id=>graph.nodes?.[id]?.type==='test')
    .sort((a,b)=>String(graph.nodes[a].label||a).localeCompare(String(graph.nodes[b].label||b))||a.localeCompare(b));
  return expanded?ordered:ordered.slice(0,5);
}
function t48InitialScroll(p,width,grow=6) {
  if(!p)return 0;
  // The smallest offset that shows the complete subject also preserves the
  // largest possible portion of the leftmost lane (zero whenever feasible).
  return Math.max(0,p.x+p.width+grow-width);
}
function kitLayout(graph, ids, options={}) {
  graph=graph||{};options=options||{};
  const raw=graph.nodes||{},facts=graph.edges||[];
  const own=(object,key)=>Object.prototype.hasOwnProperty.call(object,key);
  const compare=(a,b)=>a<b?-1:a>b?1:0;
  const defaults={nodeW:152,nodeH:44,colStep:172,laneHeaderH:58,rowPitch:56,
    firstRowY:58,laneInset:10,stripW:44,dataLaneW:180,curGrow:12,nodeMaxW:220,minColGap:20};
  const supplied=options.geometry||(typeof TraqenKit!=='undefined'&&TraqenKit.geometry)||{};
  const geometry={...defaults,...supplied};
  for(const key of Object.keys(defaults))if(!Number.isFinite(geometry[key])||geometry[key]<=0)geometry[key]=defaults[key];
  const H=geometry.nodeH,step=geometry.colStep;
  const pitch=geometry.rowPitch;
  const center=options.center||options.centerId||null;
  const specs=[['doc','文档',['section','function']],['entry','接口',['entry','task']],
    ['code','代码',['method']],['data','数据',['table']],['config','配置',['config']],['test','测试',['test']]];
  const laneOf=type=>specs.findIndex(spec=>spec[2].includes(type));
  const allIds=Object.keys(raw).filter(id=>laneOf(raw[id].type)>=0).sort(compare);

  // Union the complete certain implementation component before applying the
  // caller's candidate cap. A split interface/implementation is still one node.
  const parent=new Map(allIds.filter(id=>raw[id].type==='method').map(id=>[id,id]));
  function root(id){let r=id;while(parent.get(r)!==r)r=parent.get(r);while(id!==r){const next=parent.get(id);parent.set(id,r);id=next;}return r;}
  function unite(a,b){a=root(a);b=root(b);if(a!==b)parent.set(compare(a,b)<0?b:a,compare(a,b)<0?a:b);}
  const implementation=facts.filter(e=>e.kind==='implemented_by'&&e.certainty==='certain'&&parent.has(e.from)&&parent.has(e.to));
  implementation.forEach(e=>unite(e.from,e.to));
  const components=new Map();
  for(const id of parent.keys()){const key=root(id);if(!components.has(key))components.set(key,[]);components.get(key).push(id);}
  const interfaceIds=new Set(implementation.map(e=>e.from)),implementationIds=new Set(implementation.map(e=>e.to));
  const aliases=Object.create(null),members=new Map();
  for(const id of allIds)aliases[id]=id;
  for(const component of components.values()){
    component.sort((a,b)=>Number(interfaceIds.has(b)&&!implementationIds.has(b))-Number(interfaceIds.has(a)&&!implementationIds.has(a))||
      Number(interfaceIds.has(b))-Number(interfaceIds.has(a))||compare(a,b));
    const id=component[0];members.set(id,component);component.forEach(member=>{aliases[member]=id;});
  }
  const candidateSet=new Set(Array.from(ids||[]).filter(id=>own(aliases,id)));
  if(options.includeCenter!==false&&center&&own(aliases,center))candidateSet.add(center);
  for(const id of [...candidateSet])for(const member of members.get(aliases[id])||[id])candidateSet.add(member);
  const candidates=[...candidateSet].sort(compare);
  const units=new Map();
  for(const id of candidates){
    const display=aliases[id];if(units.has(display))continue;
    units.set(display,{id:display,members:[...(members.get(display)||[display])],type:raw[display].type,
      lane:laneOf(raw[display].type),layer:0,row:null,column:null});
  }
  const unitFor=id=>units.get(aliases[id]);
  // Keep this projection aligned with the adapter's renderable kinds. A hidden
  // historical relation cannot keep an otherwise disconnected card on screen.
  const drawableKinds=new Set(['handled_by','calls','implemented_by','registers','reads_config','feature_child',
    'function_entry','binds_method','binds_table','accesses','exercises','unknown','document_function',
    'function_method','function_table','binds_entry','describes','documents','document_binding','binds_config']);
  // Mock relations remain facts/list evidence, not default map coverage. The
  // same predicate drives context, connectivity and final geometry, so a mock
  // cannot keep an otherwise isolated node visible through an invisible line.
  // Undefined preserves the standalone layout API (and test-subject pages).
  // An explicit empty list means no coverage is drawable in this page context.
  const allowedCoverage=options.coverageEdgeIndexes==null?null:new Set(options.coverageEdgeIndexes.map(i=>facts[i]));
  const hiddenCoverage=edge=>edge.kind==='exercises'&&(edge.mocked||edge.flags?.mocked===true||allowedCoverage&&!allowedCoverage.has(edge));
  const drawable=edge=>drawableKinds.has(edge.kind)&&!hiddenCoverage(edge);
  const projectedFacts=t31DrawingEdges(graph,[...units.values()].flatMap(u=>u.members)).filter(drawable);
  const methodIds=[...units.values()].filter(unit=>unit.lane===2).map(unit=>unit.id).sort(compare);
  const calls=new Map(methodIds.map(id=>[id,[]]));
  const chainKinds=new Set(['handled_by','calls','implemented_by','registers']);
  const flow=new Map([...units.keys()].map(id=>[id,[]]));
  const methodRefs=[];
  facts.forEach((edge,index)=>{
    const a=unitFor(edge.from),b=unitFor(edge.to);if(!a||!b||a===b)return;
    if(chainKinds.has(edge.kind)&&a.lane>=1&&a.lane<=2&&b.lane===2){
      if(!flow.get(a.id).some(ref=>ref.id===b.id))flow.get(a.id).push({id:b.id,index});
      if(a.lane===2){calls.get(a.id).push({id:b.id,index,cost:edge.kind==='implemented_by'?0:1});methodRefs.push({a:a.id,b:b.id,index});}
    }
  });
  for(const refs of flow.values())refs.sort((a,b)=>a.index-b.index||compare(a.id,b.id));
  for(const refs of calls.values())refs.sort((a,b)=>a.index-b.index||compare(a.id,b.id));

  // T46: one complete-graph SCC/longest-path rank for every depth mode.
  // Row reservations preserve rows, never override the meaning of a column.
  const rankModel=t46SubjectRanks(graph,aliases,center),cycleIndexes=new Set();
  for(const id of methodIds)units.get(id).layer=rankModel.ranks[id]??1;
  facts.forEach((edge,index)=>{const a=aliases[edge.from],b=aliases[edge.to];
    if(a!==b&&raw[a]?.type==='method'&&raw[b]?.type==='method'&&rankModel.components[a]===rankModel.components[b])cycleIndexes.add(index);
  });
  const current=aliases[options.selected||options.selectedId||center];
  const subject=unitFor(center),focus=unitFor(options.selected||options.selectedId||center)||subject;
  // The caller owns scope/capping. Protect renderable BUSINESS direct neighbours
  // already in that scope, and report out-of-scope endpoints without injecting
  // them (finite inspection must not silently acquire unrelated business ids).
  // Tests are not business neighbours. A test page still protects its own lane
  // and the non-mocked methods it directly exercises, just like any subject.
  const projectionSubject=subject||focus,subjectProtected=new Set(projectionSubject?[projectionSubject.id]:[]),missingDirectIds=new Set();
  for(const edge of projectedFacts){
    const a=aliases[edge.from],b=aliases[edge.to];if(edge.mocked||!projectionSubject||a===b)continue;
    const other=a===projectionSubject.id?b:b===projectionSubject.id?a:null;if(!other||raw[other]?.type==='test')continue;
    if(units.has(other))subjectProtected.add(other);else if(raw[other])missingDirectIds.add(other);
  }
  // Document depth belongs to the authored tree, never the page subject or
  // current inspection. A missing ancestor in a capped/finite view leaves an
  // absolute gap rather than renumbering its descendants.
  const featureParents=new Map(facts.filter(e=>e.kind==='feature_child').map(e=>[e.to,e.from]));
  function featureLayer(id,seen=new Set()){
    const level=raw[id]?.featureLevel;
    if(Number.isInteger(level)&&level>0)return level-1;
    if(seen.has(id)||!featureParents.has(id))return 0;
    seen.add(id);return featureLayer(featureParents.get(id),seen)+1;
  }
  for(const unit of units.values())if(unit.lane===0)unit.layer=featureLayer(unit.id);
  const auxiliary=id=>!!rankModel.auxiliary[id];
  const logicalSlot=u=>({lane:u.lane,layer:u.layer,rank:u.lane===2?u.layer:null,auxiliary:u.lane===2&&auxiliary(u.id),branchAnchor:rankModel.anchors[u.id]||null,component:rankModel.components[u.id]});
  if(options.logicalLayersOnly)return {logicalLayers:Object.fromEntries([...units.values()].map(u=>[u.id,logicalSlot(u)]))};
  const documentLevels=[...new Set([...units.values()].filter(u=>u.lane===0).map(u=>u.layer))].sort((a,b)=>a-b);
  const focusLayer=focus&&focus.lane===2?focus.layer:0;
  const requestedCap=options.maxCodeLayers==null?3:options.maxCodeLayers;
  // Explicit "more layers" requests bypass width adaptation, also on resize.
  // The default width budget is shared by every page subject.
  let cap=requestedCap===Infinity?Infinity:Math.max(1,Math.floor(Number(requestedCap)||3));
  const activeLevels=[...new Set(methodIds.map(id=>units.get(id).layer))];
  const reservedIds=options.compactDepth?[]:[...new Set((options.reserveCodeIds||[]).map(id=>aliases[id]).filter(id=>raw[id]?.type==='method'))];
  // Branches reuse primary columns. Their potential coverage targets cannot
  // create empty intermediary columns or displace the closest accessor.
  const reserveLevels=reservedIds.filter(id=>!auxiliary(id)).map(id=>rankModel.ranks[id]);
  const levels=[...new Set([...activeLevels,...reserveLevels])].sort((a,b)=>a-b);
  const primaryRanks=new Set(Object.keys(rankModel.ranks).filter(id=>!auxiliary(id)).map(id=>rankModel.ranks[id]));
  const auxLevels=new Set(activeLevels.filter(level=>!primaryRanks.has(level)));
  // Keep main columns first in the adaptive budget. Opening tests must not
  // evict the nearest subject-relative column in favour of a coverage helper.
  // Equally near main columns alternate upstream/downstream (upstream first).
  const methodDefault=Number(requestedCap)===3&&!options.compactDepth&&subject?.lane===2;
  const defaultIds=options.defaultCodeIds?.map(id=>aliases[id]).filter(id=>raw[id]?.type==='method');
  const defaultLevels=defaultIds?[...new Set(defaultIds.map(id=>rankModel.ranks[id]))]:activeLevels;
  const windowLevels=Number(requestedCap)===3?(methodDefault?defaultLevels:activeLevels):levels;
  const nearestLevels=[...windowLevels].sort((a,b)=>(methodDefault?0:Number(auxLevels.has(a))-Number(auxLevels.has(b)))||Math.abs(a)-Math.abs(b)||a-b);
  const evidenceProtected=new Set((options.evidenceIds||[]).map(id=>aliases[id]).filter(id=>units.has(id)));
  const mandatoryIds=new Set([...subjectProtected,...evidenceProtected]);
  const subjectCodeLevels=[...new Set([...mandatoryIds].map(id=>units.get(id)).filter(u=>u.lane===2).map(u=>u.layer))];
  const subjectLanes=new Set([...mandatoryIds].map(id=>units.get(id).lane));
  const takeLevels=count=>[...new Set([...nearestLevels.slice(0,count),...subjectCodeLevels])].sort((a,b)=>a-b);
  const collapseOption=options.collapsedLanes==null?['test']:options.collapsedLanes;
  function requested(key,index){
    const aliases=key==='doc'?['doc','document','文档',index,String(index)]:[key,specs[index][1],index,String(index)];
    if(collapseOption instanceof Set)return aliases.some(value=>collapseOption.has(value));
    if(Array.isArray(collapseOption))return aliases.some(value=>collapseOption.includes(value));
    return !!(collapseOption&&typeof collapseOption==='object'&&aliases.some(value=>collapseOption[value]));
  }
  const lanes=specs.map(([key,name,types],index)=>{
    const laneUnits=[...units.values()].filter(unit=>unit.lane===index);
    const count=index===5&&options.testCount!=null?Math.max(laneUnits.length,Number(options.testCount)||0):laneUnits.length;
    const empty=count===0;
    // Even an explicit collapse cannot hide the subject/direct evidence floor.
    const protectedSubject=[...subjectProtected].some(id=>units.get(id).lane===index);
    const protectedEvidence=[...evidenceProtected].some(id=>units.get(id).lane===index),protectedLane=protectedSubject||protectedEvidence;
    return {key,name,index,types:[...types],x:0,w:0,width:0,count,memberCount:laneUnits.reduce((n,u)=>n+u.members.length,0),
      collapsed:empty||(requested(key,index)&&!protectedLane),empty,collapsible:!empty&&!protectedLane,
      protectedSubject,protectedEvidence,layers:[],ids:[]};
  });
  // Measure in the adapter, allocate here: collapsed lanes never receive extra
  // space. Rows below are independent of this horizontal geometry, so a resize
  // cannot reorder nodes or change the subject/inspection state.
  const columns=[],slots=[],nodeMinW=124;
  const indirectTestStrip=options.collapsedIndirectCount>0?{index:6,key:'test',collapsed:true,count:options.collapsedIndirectCount,x:0,w:0}:null;
  const indirectWidth=()=>indirectTestStrip?geometry.stripW:0;
  let shownDocumentLevels=[...documentLevels];
  const columnLevels=(lane,codeLevels)=>lane.index===2?(codeLevels.length?codeLevels:[0]):
    lane.index===0?(shownDocumentLevels.length?shownDocumentLevels:[0]):[null];
  let shownLevels=takeLevels(cap);
  const widthReclaims=[];
  let mandatoryCodeLevels=[],directCodeLanes=[],codeGap=geometry.minColGap,compactStage=0,defaultColumnBudget=null;
  const columnPadding=lane=>lane.index===3||lane.index===4?32:lane.index===2?codeGap:geometry.minColGap;
  // Every shown code column keeps its directly attached business evidence.
  // Test adjacency alone never acquires a lane. T48 pages explicitly protect
  // their capped direct tests through evidenceIds; indirect tests stay optional.
  function contextFor(codeLevels){
    // A non-code subject with no direct code may explicitly close that lane.
    // Hidden code cannot acquire/protect context or reopen itself merely because
    // its logical rank remains in the candidate window.
    const codeVisible=!lanes[2].collapsed||subjectLanes.has(2);
    const seed=new Set([projectionSubject?.id,...methodIds.filter(id=>codeVisible&&codeLevels.includes(units.get(id).layer))]);
    const ids=new Set(mandatoryIds);
    for(const edge of projectedFacts){const a=unitFor(edge.from),b=unitFor(edge.to);if(edge.mocked||!a||!b||a===b)continue;
      if(seed.has(a.id)&&b.lane!==2&&b.lane!==5)ids.add(b.id);
      if(seed.has(b.id)&&a.lane!==2&&a.lane!==5)ids.add(a.id);
    }
    return {ids,lanes:new Set([...(codeVisible&&codeLevels.length?[2]:[]),...subjectLanes,...[...ids].map(id=>units.get(id).lane)]),
      documents:new Set([...ids].map(id=>units.get(id)).filter(u=>u.lane===0).map(u=>u.layer))};
  }
  function openContext(context){
    for(const index of context.lanes){const lane=lanes[index];if(lane.empty)continue;lane.collapsed=false;delete lane.autoCollapsed;}
    shownDocumentLevels=[...new Set([...shownDocumentLevels,...context.documents])].sort((a,b)=>a-b);
  }
  if(methodDefault&&Number.isFinite(options.availableWidth)){
    const available=Math.max(0,Math.floor(options.availableWidth));
    mandatoryCodeLevels=[...new Set([...[-1,0,1].filter(level=>windowLevels.includes(level)),...subjectCodeLevels])].sort((a,b)=>a-b);
    // Match the closed window's context as well as its code ranks. A native
    // scrollbar may remove 16px, but must not fold one more lane and shift all
    // primary column ordinals. Allocation below still uses the actual width.
    const sameWindow=!Number.isFinite(options.fixedCodeWidth)||Math.abs(available-options.fixedCodeWidth)<=16;
    const locked=sameWindow&&options.stableTestWindow&&Array.isArray(options.fixedCodeLevels)&&options.fixedCodeLevels.length?options.fixedCodeLevels:
      sameWindow&&options.stableTestWindow&&Number.isInteger(options.fixedCodeLayers)?takeLevels(Math.max(mandatoryCodeLevels.length,options.fixedCodeLayers)):null;
    const budgetAvailable=locked&&Number.isFinite(options.fixedCodeWidth)?Math.max(0,Math.floor(options.fixedCodeWidth)):available;
    const minimum=codeLevels=>{
      const protectedTest=contextFor(codeLevels).lanes.has(5);
      return indirectWidth()+lanes.reduce((sum,lane)=>sum+(lane.collapsed||options.stableTestWindow&&lane.index===5&&!protectedTest?
        geometry.stripW:columnLevels(lane,codeLevels).length*(nodeMinW+columnPadding(lane))),0);
    };
    const explicit=new Set(options.expandedLanes||[]);
    // The same reclaim order serves mandatory columns and trials of the next
    // nearest column. A failed trial is rolled back, including its doc window.
    function reclaimContext(codeLevels){
      const context=contextFor(codeLevels);openContext(context);
      if(minimum(codeLevels)>budgetAvailable&&!lanes[0].collapsed&&!explicit.has('doc')&&shownDocumentLevels.length>1){
        const kept=[...context.documents].sort((a,b)=>a-b);
        if(!kept.length)kept.push(documentLevels.at(-1));
        if(kept.length<shownDocumentLevels.length){
          shownDocumentLevels=kept;
          widthReclaims.push(kept.length===1?{stage:2,lane:'doc',keptLevel:kept[0]}:{stage:2,lane:'doc',keptLevels:kept});
        }
      }
      for(const index of [5,4,0,1,3]){
        if(minimum(codeLevels)<=budgetAvailable)break;
        const lane=lanes[index];
        // A stable test window is already charged only its closed strip above;
        // folding it cannot reclaim width and would undo the user's test toggle.
        if(lane.collapsed||context.lanes.has(index)||explicit.has(lane.key)||options.stableTestWindow&&index===5)continue;
        lane.collapsed=true;lane.autoCollapsed=true;widthReclaims.push({stage:3,lane:lane.key});
      }
    }
    shownLevels=[...mandatoryCodeLevels];
    // Reclaim presentation width before removing any existing adjacent code
    // column. Counts, ids, logical ranks and scope remain complete.
    for(const lane of lanes)if(!lane.collapsed&&!explicit.has(lane.key)&&![...units.values()].some(u=>u.lane===lane.index&&(lane.index!==2||shownLevels.includes(u.layer)))){
      lane.collapsed=true;lane.autoCollapsed=true;widthReclaims.push({stage:1,lane:lane.key});
    }
    reclaimContext(shownLevels);
    const normalMandatoryMinWidth=minimum(shownLevels);
    // T46c compact tiers are ONLY for the mandatory window. Stop at the first
    // fitting tier; never compact just to buy an optional fourth column.
    if(minimum(shownLevels)>budgetAvailable){geometry.stripW=Math.min(geometry.stripW,36);compactStage=1;}
    if(minimum(shownLevels)>budgetAvailable){codeGap=Math.min(codeGap,16);compactStage=2;}
    // T46d: a genuine evidence floor may exceed the viewport. Do not fold
    // directly connected context to manufacture a zero-scroll result.
    const mandatoryMinWidth=minimum(shownLevels);
    let nextLevel=null,nextMinWidth=null,nextTrialReclaims=[];
    if(locked){
      shownLevels=[...new Set([...mandatoryCodeLevels,...locked.filter(level=>windowLevels.includes(level))])].sort((a,b)=>a-b);
      reclaimContext(shownLevels);
    }
    else for(const level of nearestLevels){
      if(shownLevels.includes(level))continue;
      const candidate=[...shownLevels,level].sort((a,b)=>a-b);
      const before={documents:[...shownDocumentLevels],lanes:lanes.map(l=>[l.collapsed,l.autoCollapsed]),reclaims:widthReclaims.length};
      reclaimContext(candidate);
      if(minimum(candidate)>budgetAvailable){
        nextLevel=level;nextMinWidth=minimum(candidate);nextTrialReclaims=widthReclaims.slice(before.reclaims);
        shownDocumentLevels=before.documents;lanes.forEach((lane,index)=>{lane.collapsed=before.lanes[index][0];if(before.lanes[index][1]===undefined)delete lane.autoCollapsed;else lane.autoCollapsed=before.lanes[index][1];});
        widthReclaims.length=before.reclaims;break;
      }
      shownLevels=candidate;
    }
    if(locked){
      nextLevel=nearestLevels.find(level=>!shownLevels.includes(level))??null;
      if(nextLevel!==null){
        const before={documents:[...shownDocumentLevels],lanes:lanes.map(l=>[l.collapsed,l.autoCollapsed]),reclaims:widthReclaims.length};
        const candidate=[...shownLevels,nextLevel];reclaimContext(candidate);
        nextMinWidth=minimum(candidate);nextTrialReclaims=widthReclaims.slice(before.reclaims);
        shownDocumentLevels=before.documents;lanes.forEach((lane,index)=>{lane.collapsed=before.lanes[index][0];if(before.lanes[index][1]===undefined)delete lane.autoCollapsed;else lane.autoCollapsed=before.lanes[index][1];});
        widthReclaims.length=before.reclaims;
      }
    }
    directCodeLanes=[...contextFor(shownLevels).lanes].sort((a,b)=>a-b);
    defaultColumnBudget={eligibleLevels:[...new Set([...windowLevels,...subjectCodeLevels])].sort((a,b)=>a-b),nearestLevels:[...nearestLevels],normalMandatoryMinWidth,mandatoryMinWidth,nextLevel,nextMinWidth,nextTrialReclaims,availableWidth:available,planningWidth:budgetAvailable,locked:!!locked,protectedDirectLanes:directCodeLanes.map(index=>lanes[index].key)};
    cap=shownLevels.length||1;
  }else if(Number(requestedCap)===3&&Number.isFinite(options.availableWidth)){
    // Count only real columns and fixed collapsed strips, with the SAME hard
    // floors used by allocation below. Never shrink documents or facts to fit.
    // Keep the columns nearest the page subject; inspection cannot change ranks.
    // Explicit list/search/hand reveals use the existing show-all action.
    const available=Math.max(0,Math.floor(options.availableWidth));
    // Opening tests is an explicit expansion: allow horizontal scrolling rather
    // than silently evicting an already visible primary code column.
    const budgetWidth=(lane,codeLevels)=>lane.collapsed||options.stableTestWindow&&lane.index===5&&!subjectLanes.has(5)?geometry.stripW:
      columnLevels(lane,codeLevels).length*(nodeMinW+(lane.index===3||lane.index===4?32:geometry.minColGap));
    // Width affects how many nearest columns fit, never their logical ranks.
    const protectedLanes=new Set([...subjectLanes,subject?.lane,focus?.lane,...(options.expandedLanes||[]).map(key=>lanes.find(l=>l.key===key)?.index)]);
    // Three document columns plus five fixed 44px strips already need 652px.
    // If even the protected-lane floor cannot fit, window document levels too,
    // retaining the subject AND inspection levels and the existing more action.
    if(options.fitPanelLanes&&protectedLanes.has(0)&&!(options.expandedLanes||[]).includes('doc')){
      const required=[...new Set([...mandatoryIds].map(id=>units.get(id)).concat([subject,focus]).filter(u=>u?.lane===0).map(u=>u.layer))];
      const last=Math.max(0,...required.map(level=>documentLevels.indexOf(level)));
      for(let count=documentLevels.length;count>=1;count--){
        const start=Math.max(0,last-count+1),candidate=documentLevels.slice(start,start+count);
        if(!required.every(level=>candidate.includes(level)))break;
        shownDocumentLevels=candidate;
        const floor=indirectWidth()+lanes.reduce((sum,lane)=>sum+(lane.collapsed||!protectedLanes.has(lane.index)||options.stableTestWindow&&lane.index===5&&!subjectLanes.has(5)?geometry.stripW:
          columnLevels(lane,[focusLayer]).length*(nodeMinW+(lane.index===3||lane.index===4?32:geometry.minColGap))),0);
        if(floor<=available)break;
      }
    }
    // A detail panel can leave less room than the fixed floors of all six
    // lanes (documents alone may occupy three columns). Preserve node floors
    // and both focus nodes; fold only non-focus, non-explicitly-open lanes.
    // This is a drawing projection only: scope, counts and list ids are intact.
    // Native horizontal-scrollbar appearance may transiently remove 15px in
    // both axes. Once tests open, retain the CLOSED window exactly: allowing
    // either 3→2 or 2→3 here shifts primary columns and can oscillate scrollbars.
    const budgets=options.stableTestWindow&&Number.isInteger(options.fixedCodeLayers)?
      [Math.max(1,Math.min(3,options.fixedCodeLayers))]:[3,2,1];
    for(;;){
      let minimum=0;
      const before={documents:[...shownDocumentLevels],lanes:lanes.map(l=>[l.collapsed,l.autoCollapsed])};
      for(const count of budgets){
        // A rejected wider window must not leave its acquired context open.
        // Otherwise the final narrow trial folds that lane, the next 3-column
        // trial reopens it, and this reclaim loop never makes progress.
        shownDocumentLevels=[...before.documents];lanes.forEach((lane,index)=>{lane.collapsed=before.lanes[index][0];if(before.lanes[index][1]===undefined)delete lane.autoCollapsed;else lane.autoCollapsed=before.lanes[index][1];});
        shownLevels=takeLevels(count);openContext(contextFor(shownLevels));
        minimum=indirectWidth()+lanes.reduce((sum,lane)=>sum+budgetWidth(lane,shownLevels),0);
        if(minimum<=available)break;
      }
      if(minimum<=available||!options.fitPanelLanes)break;
      const context=contextFor(shownLevels);
      const next=[0,1,4,3,2,5].map(index=>lanes[index]).find(l=>!l.collapsed&&!protectedLanes.has(l.index)&&!context.lanes.has(l.index)&&!(options.stableTestWindow&&l.index===5));
      if(!next)break;
      next.collapsed=true;next.autoCollapsed=true;
    }
    // Keep signed ranks; cap now reports the number of visible code columns.
    // Hidden levels on either side are advertised on that side's outer title.
    cap=shownLevels.length||1;
  }
  openContext(contextFor(shownLevels));
  directCodeLanes=[...contextFor(shownLevels).lanes].sort((a,b)=>a-b);
  // Folded paths must not leave free-standing cards. Decide visibility before
  // row/routing work, using the SAME visible-aware reduction as final lines.
  // Candidate units and their lane counts stay intact; only drawing changes.
  const plannedUnits=[...units.values()].filter(u=>!lanes[u.lane].collapsed&&columnLevels(lanes[u.lane],shownLevels).some(level=>level===null||level===u.layer));
  const plannedIds=new Set(plannedUnits.map(u=>u.id)),incidentIds=new Set();
  for(const edge of t31DrawingEdges(graph,plannedUnits.flatMap(u=>u.members)).filter(drawable)){
    const a=aliases[edge.from],b=aliases[edge.to];if(a!==b&&plannedIds.has(a)&&plannedIds.has(b)){incidentIds.add(a);incidentIds.add(b);}
  }
  const connectivityHidden=plannedUnits.filter(u=>u.id!==projectionSubject?.id&&!incidentIds.has(u.id));
  const hiddenByConnectivityIds=connectivityHidden.flatMap(u=>u.members);
  const visibleDisplayIds=new Set(plannedUnits.filter(u=>u.id===projectionSubject?.id||incidentIds.has(u.id)).map(u=>u.id));
  for(const lane of lanes){lane.protectedContext=directCodeLanes.includes(lane.index);lane.stripWidth=geometry.stripW;}
  const hiddenDocumentLevels=documentLevels.filter(level=>!shownDocumentLevels.includes(level));
  const hiddenDocumentNodeCount=[...units.values()].filter(u=>u.lane===0&&hiddenDocumentLevels.includes(u.layer)).length;
  const hiddenLevels=activeLevels.filter(level=>!shownLevels.includes(level)).sort((a,b)=>a-b);
  // Display units, not raw members: a merged interface + implementation hidden
  // in one code level is one additional node. Lane collapse is not code depth.
  const hiddenNodeCount=methodIds.filter(id=>hiddenLevels.includes(units.get(id).layer)||connectivityHidden.some(u=>u.id===id)).length;
  // Stable semantic lane IDs; one immutable physical order on every page.
  for(const lane of [0,1,2,3,5,4].map(index=>lanes[index])){
    if(lane.collapsed){slots.push({lane,baseWidth:geometry.stripW,minWidth:geometry.stripW});if(lane.index===5&&indirectTestStrip)slots.push({lane:indirectTestStrip,baseWidth:geometry.stripW,minWidth:geometry.stripW});continue;}
    const access=lane.index===3||lane.index===4,padding=columnPadding(lane);
    for(const level of columnLevels(lane,shownLevels))slots.push({lane,level,padding,
      baseWidth:access?geometry.dataLaneW:step,minWidth:nodeMinW+padding});
    if(lane.index===5&&indirectTestStrip)slots.push({lane:indirectTestStrip,baseWidth:geometry.stripW,minWidth:geometry.stripW});
  }
  const baseMinWidth=slots.reduce((sum,slot)=>sum+slot.baseWidth,0);
  const minWidth=slots.reduce((sum,slot)=>sum+slot.minWidth,0);
  const availableWidth=Number.isFinite(options.availableWidth)?Math.max(0,Math.floor(options.availableWidth)):baseMinWidth;
  const expanded=slots.filter(slot=>!slot.lane.collapsed),fits=minWidth<=availableWidth;
  const widthMode=availableWidth>=baseMinWidth?'expanded':fits?'compressed':'minimum';
  const extra=widthMode==='expanded'&&expanded.length?availableWidth-baseMinWidth:0;
  const share=expanded.length?Math.floor(extra/expanded.length):0,lastExpanded=expanded[expanded.length-1];
  // A single scale shrinks every expanded column, clamping each at its own
  // 124px-node floor. Fixed collapsed strips never take part in compression.
  let compressionScale=widthMode==='minimum'?0:1;
  if(widthMode==='compressed'){
    let low=0,high=1;
    for(let i=0;i<60;i++){
      const mid=(low+high)/2,total=slots.reduce((sum,slot)=>sum+
        (slot.lane.collapsed?slot.minWidth:Math.max(slot.minWidth,slot.baseWidth*mid)),0);
      if(total<=availableWidth)low=mid;else high=mid;
    }
    compressionScale=low;
  }
  for(const slot of slots)slot.width=slot.lane.collapsed?slot.minWidth:
    widthMode==='expanded'?slot.baseWidth+share+(slot===lastExpanded?extra-share*expanded.length:0):
    Math.floor(Math.max(slot.minWidth,slot.baseWidth*compressionScale)+1e-7);
  if(widthMode==='compressed'&&lastExpanded)lastExpanded.width+=availableWidth-slots.reduce((sum,slot)=>sum+slot.width,0);
  let width=0;
  for(const slot of slots){
    const {lane,level}=slot,colWidth=slot.width;
    if(!lane.w)lane.x=width;
    lane.w+=colWidth;lane.width=lane.w;
    if(!lane.collapsed){
      const nodeWidth=Math.min(colWidth-slot.padding,geometry.nodeMaxW);
      const x=width+(lane.index===3||lane.index===4?24:(colWidth-nodeWidth)/2);
      const column={index:columns.length,lane:lane.index,layer:level,rank:lane.index===2?level:null,auxiliary:lane.index===2&&auxLevels.has(level),left:width,width:colWidth,nodeWidth,x,ids:[],nextRow:0,occupied:new Set()};
      columns.push(column);
      for(const unit of units.values())if(visibleDisplayIds.has(unit.id)&&unit.lane===lane.index&&(level===null||unit.layer===level)){
        unit.column=column;column.ids.push(unit.id);
      }
      if(lane.index===2)column.auxiliary=column.ids.length>0&&column.ids.every(auxiliary);
      if(lane.index===2)lane.layers.push({x,label:subject?.lane===5?'测试 '+Math.max(1,level)+' 步':level===0?'当前':(level<0?'上游 ':'下游 ')+Math.abs(level)+' 步',layer:level,rank:level,auxiliary:column.auxiliary});
      if(lane.index===0&&documentLevels.length>1)lane.layers.push({x,
        label:'第 '+(level+1)+' 层 · '+(['业务域','模块','功能'][level]||'功能'),layer:level});
    }
    width+=colWidth;
  }
  // Keep the table/config arrow corridor clear of the current node's +6px
  // box and immutable 3px outline. At tight widths this shifts the LAST code
  // column at most 5px left; other columns retain their centered placement.
  const lastCode=columns.filter(column=>column.lane===2).at(-1),currentOuter=geometry.curGrow/2+3;
  if(lastCode){
    for(const target of columns.filter(column=>column.lane===3||column.lane===4)){
      const rightGrow=lastCode.ids.includes(current)?currentOuter:0,leftGrow=target.ids.includes(current)?currentOuter:0;
      lastCode.x=Math.min(lastCode.x,target.x-leftGrow-30-lastCode.nodeWidth-rightGrow);
    }
    for(const layer of lanes[2].layers)layer.x=columns.find(column=>column.lane===2&&column.layer===layer.layer).x;
  }
  for(const lane of lanes){
    if(lane.index===2&&lane.layers.length&&hiddenLevels.length){
      for(const side of [-1,1]){
        const hidden=hiddenLevels.filter(level=>side<0?level<0:level>=0);if(!hidden.length)continue;
        const count=methodIds.filter(id=>hidden.includes(units.get(id).layer)).length;
        const title=side<0?lane.layers[0]:lane.layers.at(-1),more='还有 '+hidden.length+' 层 · '+count+' 个';
        title.more=title.more?title.more+' / '+more:more;
      }
    }
    if(lane.index===0&&lane.layers.length&&hiddenDocumentLevels.length)lane.layers[lane.layers.length-1].more='还有 '+hiddenDocumentLevels.length+' 层 · '+hiddenDocumentNodeCount+' 个';
    const disconnected=connectivityHidden.filter(u=>u.lane===lane.index).length;
    if(disconnected&&lane.layers.length){const title=lane.layers.at(-1),more='还有 '+disconnected+' 个（连接路径未显示）';title.more=title.more?title.more+' / '+more:more;}
  }

  // Reduction is a drawing projection, not a mutation of business facts. Only
  // actually displayed descendants suppress an ancestor binding; collapsed or
  // depth-hidden descendants must not silently remove its remaining connection.
  const visibleRawIds=[...units.values()].filter(u=>u.column).flatMap(u=>u.members);
  const drawingSet=new Set(t31DrawingEdges(graph,visibleRawIds).filter(drawable));
  // The extra raw-budget candidate reserves the accepted old tracks first;
  // reduction is applied to its final lines, never to business facts.
  const drawingFacts=options._t31RawBudget?facts.filter(edge=>!hiddenCoverage(edge)):facts.filter(edge=>drawingSet.has(edge));

  // Place roots in the caller's API-tree / direct-binding order, then follow
  // depth first: first child shares its parent's row, later children descend.
  let bottomRow=-1;
  // Reserve known rows before DFS: a newly revealed branch must not push an
  // existing node down or take a hidden node's former row. Aliases are stable
  // display IDs; the current logical column is resolved afresh on every pass.
  // A new selection can merge former distance columns. Keep stable rows only
  // when their code column still means the same distance; otherwise reflow it.
  const sameCodeColumn=id=>raw[aliases[id]]?.type!=='method'||!options.rowReservations?.[id]||
    rankModel.ranks[aliases[id]]===options.rowReservations[id].layer;
  const rowAnchors=Object.fromEntries(Object.entries(options.rowAnchors||{}).filter(([id])=>sameCodeColumn(id)&&!auxiliary(aliases[id]))),rowAnchorIssues=[],anchorOwners=new Map();
  // Also retain rows for candidates temporarily absent from the 150-node view.
  // Otherwise a newly shown node could steal a returning node's old row.
  for(const [id,slot] of Object.entries(options.rowReservations||{})){
    if(slot.lane===2&&(!units.has(aliases[id])||!sameCodeColumn(id)||auxiliary(aliases[id])))continue;
    const column=columns.find(column=>column.lane===slot.lane&&column.layer===slot.layer);
    if(column&&Number.isInteger(slot.row)&&slot.row>=0)column.occupied.add(slot.row);
  }
  for(const unit of units.values())if(unit.column&&Number.isInteger(rowAnchors[unit.id])&&rowAnchors[unit.id]>=0){
    unit.row=rowAnchors[unit.id];const key=unit.column.index+':'+unit.row;
    if(anchorOwners.has(key))rowAnchorIssues.push({id:unit.id,other:anchorOwners.get(key),row:unit.row,column:unit.column.index});
    anchorOwners.set(key,unit.id);unit.column.occupied.add(unit.row);bottomRow=Math.max(bottomRow,unit.row);
  }
  function occupy(unit,wanted){
    if(!unit||!unit.column||unit.row!=null)return unit&&unit.row;
    const column=unit.column;let row=Math.max(0,Math.round(wanted)||0);
    row=Math.max(row,column.nextRow);while(column.occupied.has(row))row++;
    unit.row=row;column.occupied.add(row);column.nextRow=row+1;bottomRow=Math.max(bottomRow,row);return row;
  }
  const traversed=new Set();
  function dfs(id,parentRow){
    const unit=units.get(id);if(!unit||traversed.has(id)||auxiliary(id))return;traversed.add(id);
    // A depth-hidden controller must not disconnect a visible service from
    // the entry row. Hidden/collapsed nodes are transparent to DFS scheduling.
    const row=unit.column?occupy(unit,parentRow):parentRow;let childIndex=0;
    for(const ref of flow.get(id)||[]){if(traversed.has(ref.id))continue;dfs(ref.id,row+childIndex++);}
  }
  const preferred=[];
  for(const id of options.entryOrder||[]){const unit=unitFor(id);if(unit&&unit.lane===1&&!preferred.includes(unit.id))preferred.push(unit.id);}
  const entryIds=[...units.values()].filter(unit=>unit.lane===1).map(unit=>unit.id).sort(compare);
  const roots=[...preferred,...entryIds.filter(id=>!preferred.includes(id))];
  let nextRootRow=0;
  for(const id of roots){dfs(id,nextRootRow);nextRootRow=bottomRow+1;}
  const codeRoots=methodIds.filter(id=>!methodRefs.some(ref=>ref.b===id&&!cycleIndexes.has(ref.index)));
  for(const id of [...codeRoots,...methodIds])if(!auxiliary(id)&&!traversed.has(id)&&units.get(id).column){dfs(id,nextRootRow);nextRootRow=bottomRow+1;}
  // Branches never insert a horizontal step. Append them after every primary
  // in their caller's existing column, leaving primary row anchors untouched.
  for(const id of methodIds.filter(auxiliary).sort(compare)){
    const unit=units.get(id);if(!unit.column)continue;
    const floor=1+Math.max(-1,...unit.column.ids.filter(x=>!auxiliary(x)).map(x=>units.get(x).row??-1));
    occupy(unit,floor);
  }

  // Document features align to their first bound entry (entryOrder wins when
  // supplied); sections align to their first already-placed feature/entry.
  const entryRank=new Map(roots.map((id,index)=>[id,index]));
  const docs=[...units.values()].filter(unit=>unit.lane===0&&unit.column);
  function documentTarget(unit){
    const refs=[];
    drawingFacts.forEach((edge,index)=>{const a=unitFor(edge.from),b=unitFor(edge.to);if(a===unit&&b&&b!==unit&&b.row!=null&&
      ['function_entry','binds_entry','function_method','binds_method','document_function','function_table','binds_table'].includes(edge.kind))refs.push({unit:b,index});});
    refs.sort((a,b)=>Number(b.unit.lane===1)-Number(a.unit.lane===1)||
      (a.unit.lane===1&&b.unit.lane===1?(entryRank.get(a.unit.id)??Infinity)-(entryRank.get(b.unit.id)??Infinity):0)||a.index-b.index);
    return refs.length?refs[0].unit.row:null;
  }
  // Unlike DFS columns, document alignment fills the requested row even when
  // a prior feature was anchored farther down. Conflicts only move downward.
  function occupyNear(unit,wanted){
    if(unit.row!=null)return unit.row;
    const column=unit.column;let row=Math.max(0,Math.round(wanted)||0);
    while(column.occupied.has(row))row++;
    unit.row=row;column.occupied.add(row);column.nextRow=Math.max(column.nextRow,row+1);bottomRow=Math.max(bottomRow,row);
  }
  const features=docs.filter(unit=>unit.type==='function');
  const chapters=docs.filter(unit=>unit.type!=='function');
  for(const list of [features,chapters]){
    const targets=list.map(unit=>({unit,row:documentTarget(unit)})).sort((a,b)=>(a.row??Infinity)-(b.row??Infinity)||compare(a.unit.id,b.unit.id));
    for(const target of targets)occupyNear(target.unit,target.row==null?0:target.row);
  }

  // Data/configuration use the median accessor row, never a barycenter sweep.
  // Dedup accessors after interface merging so a pair cannot bias the median.
  for(const laneIndex of [3,4]){
    const targets=[...units.values()].filter(unit=>unit.lane===laneIndex&&unit.column).map(unit=>{
      const accessorRows=new Map(),otherRows=new Map();
      for(const edge of facts){
        const a=unitFor(edge.from),b=unitFor(edge.to);if(!a||!b||a===b)continue;
        const other=b===unit?a:a===unit?b:null;if(!other||other.row==null)continue;
        otherRows.set(other.id,other.row);
        if(other.lane===2&&['accesses','reads_config'].includes(edge.kind))accessorRows.set(other.id,other.row);
      }
      const rows=[...(accessorRows.size?accessorRows:otherRows).values()].sort((a,b)=>a-b);
      const row=rows.length?Math.round((rows[Math.floor((rows.length-1)/2)]+rows[Math.floor(rows.length/2)])/2):0;
      return {unit,row};
    }).sort((a,b)=>a.row-b.row||compare(a.unit.id,b.unit.id));
    targets.forEach(target=>occupyNear(target.unit,target.row));
  }
  // Direct coverage precedes indirect coverage. Use the accessor's median as
  // a preferred row, but never insert an indirect test above a direct one.
  const testRank=new Map((options.testOrder||[]).map((id,i)=>[id,i]));
  let lastTestRow=-1;
  const tests=[...units.values()].filter(unit=>unit.lane===5&&unit.column).sort((a,b)=>(testRank.get(a.id)??Infinity)-(testRank.get(b.id)??Infinity)||compare(a.id,b.id));
  for(const unit of tests){
    const rows=drawingFacts.filter(e=>e.kind==='exercises'&&unitFor(e.from)===unit).map(e=>unitFor(e.to)).filter(u=>u&&u.row!=null).map(u=>u.row).sort((a,b)=>a-b);
    occupyNear(unit,Math.max(lastTestRow+1,rows.length?rows[Math.floor((rows.length-1)/2)]:0));
    lastTestRow=unit.row;
  }
  // T31b: row coordinates themselves are variables. Pair main-chain neighbors
  // instead of merely swapping the inherited sparse DFS slots. Subject and
  // supplied anchors are immutable; unanchored nodes may cross the subject row.
  const rowTrials=[];
  const linkWeight=edge=>edge.kind==='handled_by'?12:['function_entry','binds_entry','binds_method','function_method'].includes(edge.kind)?10:
    edge.kind==='calls'?6:edge.kind==='feature_child'?3:edge.kind==='accesses'?2:edge.kind==='exercises'?0.25:1;
  if(!options._t31Candidate&&!options.resizePreview){
    const placed=[...units.values()].filter(u=>u.column&&u.row!=null),initialRows=Object.fromEntries(placed.map(u=>[u.id,u.row]));
    const pinned=new Set(placed.filter(u=>u.id===aliases[center]&&!options.compactDepth||Number.isInteger(rowAnchors[u.id])).map(u=>u.id));
    const directTests=new Set(options.testDirectIds||[]),links=new Map(placed.map(u=>[u.id,[]])),groups=new Map();
    for(const edge of drawingFacts){
      let a=unitFor(edge.from),b=unitFor(edge.to);if(!a?.column||!b?.column||a===b||!links.has(a.id)||!links.has(b.id))continue;
      const weight=linkWeight(edge);links.get(a.id).push({other:b,weight,edge});links.get(b.id).push({other:a,weight,edge});
      if(a.column.index>b.column.index)[a,b]=[b,a];if(a.column===b.column)continue;
      const key=a.column.index+':'+b.column.index;if(!groups.has(key))groups.set(key,[]);groups.get(key).push([a.id,b.id]);
    }
    const seen=new Set(),snapshots=[];
    function remember(rows,sequence){
      const snapshot=Object.fromEntries(placed.map(u=>[u.id,rows[u.id]])),key=JSON.stringify(snapshot);if(seen.has(key))return;seen.add(key);
      let estimate=0,alignment=0;for(const group of groups.values())for(let i=0;i<group.length;i++)for(let j=i+1;j<group.length;j++){
        const [a,b]=group[i],[c,d]=group[j];if(a!==c&&b!==d&&(rows[a]-rows[c])*(rows[b]-rows[d])<0)estimate++;
      }
      for(const [id,refs]of links)for(const ref of refs)alignment+=Math.abs(rows[id]-rows[ref.other.id])*ref.weight;
      snapshots.push({rows:snapshot,estimate,alignment,span:Math.max(0,...Object.values(snapshot)),sequence});
    }
    function assign(column,rows,targets){
      const fixed=new Set(placed.filter(u=>u.column===column&&pinned.has(u.id)).map(u=>rows[u.id]));
      // Direct tests are present on every expansion. A newly revealed indirect
      // test may target an earlier method, but cannot jump above that fixed group.
      const directFloor=column.lane===5?Math.max(-1,...placed.filter(u=>u.column===column&&pinned.has(u.id)&&directTests.has(u.id)).map(u=>rows[u.id])):-1;
      const list=placed.filter(u=>u.column===column&&!pinned.has(u.id)).sort((a,b)=>(column.lane===2?Number(auxiliary(a.id))-Number(auxiliary(b.id)):column.lane===5?Number(!directTests.has(a.id))-Number(!directTests.has(b.id)):0)||targets[a.id]-targets[b.id]||rows[a.id]-rows[b.id]||compare(a.id,b.id));
      // Isotonic least-squares with one-row separation. Pooling target-i avoids
      // putting an entire fanout below its parent just because it was visited first.
      const blocks=[];list.forEach((unit,index)=>{
        blocks.push({first:index,last:index,sum:targets[unit.id]-index,count:1});
        while(blocks.length>1&&blocks.at(-2).sum/blocks.at(-2).count>blocks.at(-1).sum/blocks.at(-1).count){
          const b=blocks.pop(),a=blocks.pop();blocks.push({first:a.first,last:b.last,sum:a.sum+b.sum,count:a.count+b.count});
        }
      });
      let previous=-1;for(const block of blocks)for(let index=block.first;index<=block.last;index++){
        const groupFloor=column.lane===2&&auxiliary(list[index].id)?1+Math.max(-1,...placed.filter(u=>u.column===column&&!auxiliary(u.id)).map(u=>rows[u.id])):
          column.lane===5&&!directTests.has(list[index].id)?directFloor+1:0;
        let row=Math.max(groupFloor,0,previous+1,Math.round(block.sum/block.count)+index);while(fixed.has(row))row++;
        rows[list[index].id]=row;previous=row;
      }
    }
    remember(initialRows,0);
    if(pinned.size<placed.length){
      const dense={...initialRows};for(const column of columns){const targets={};placed.filter(u=>u.column===column).sort((a,b)=>initialRows[a.id]-initialRows[b.id]||compare(a.id,b.id)).forEach((u,i)=>{targets[u.id]=i;});assign(column,dense,targets);}
      remember(dense,1);
      let sequence=2;
      for(const seed of [dense,initialRows])for(const median of [true,false]){
        const rows={...seed};
        for(let sweep=0;sweep<8;sweep++){
          for(const column of sweep%2?[...columns].reverse():columns){
            const targets={};for(const unit of placed.filter(u=>u.column===column)){
              let refs=links.get(unit.id);const access=refs.filter(ref=>ref.other.lane===2&&['accesses','reads_config'].includes(ref.edge.kind));
              if((column.lane===3||column.lane===4)&&access.length)refs=[...new Map(access.map(ref=>[ref.other.id,ref])).values()];
              if(!refs.length){targets[unit.id]=rows[unit.id];continue;}
              const samples=refs.map(ref=>({row:rows[ref.other.id],weight:ref.weight})).sort((a,b)=>a.row-b.row),weight=samples.reduce((n,s)=>n+s.weight,0);
              if(median&&column.lane!==3&&column.lane!==4){let total=0;targets[unit.id]=samples.at(-1).row;for(const sample of samples){total+=sample.weight;if(total>=weight/2){targets[unit.id]=sample.row;break;}}}
              else targets[unit.id]=samples.reduce((n,s)=>n+s.row*s.weight,0)/weight;
            }
            assign(column,rows,targets);
          }
          if(sweep%2)remember(rows,sequence++);
        }
      }
    }
    snapshots.sort((a,b)=>a.estimate-b.estimate||a.alignment-b.alignment||a.span-b.span||a.sequence-b.sequence);
    const limit=placed.length>120?2:6,chosen=snapshots.slice(0,limit),straightest=[...snapshots].sort((a,b)=>a.alignment-b.alignment||a.estimate-b.estimate||a.span-b.span||a.sequence-b.sequence)[0];
    if(straightest&&!chosen.includes(straightest)){chosen.pop();chosen.push(straightest);}
    const primary=chosen.shift();if(primary){for(const unit of placed)unit.row=primary.rows[unit.id];rowTrials.push(...chosen,{rows:initialRows});}
    // Compact a fresh finite projection globally, not independently per column:
    // removing an empty row must preserve horizontal alignment across all lanes.
    if(options.compactDepth&&!Object.keys(rowAnchors).length){
      const used=[...new Set(placed.map(u=>u.row))].sort((a,b)=>a-b),rank=new Map(used.map((row,i)=>[row,i]));
      placed.forEach(unit=>{unit.row=rank.get(unit.row);});
      for(const trial of rowTrials){const occupied=[...new Set(Object.values(trial.rows))].sort((a,b)=>a-b),compact=new Map(occupied.map((row,i)=>[row,i]));trial.rows=Object.fromEntries(Object.entries(trial.rows).map(([id,row])=>[id,compact.get(row)]));}
    }
    bottomRow=Math.max(-1,...placed.map(u=>u.row));
  }
  // Row IDs and pitch stay fixed. Keep a first-row current's 8px translation
  // even while its lane is collapsed, so other visible rows never jump. The
  // stored logical anchor still identifies that row without a visible column.
  const currentUnit=units.get(current),currentRow=currentUnit?.row??rowAnchors[current];
  const firstRowOffset=currentRow===0?8:0;
  const firstY=geometry.firstRowY+firstRowOffset;
  const positions=Object.create(null),nodes=[];
  function label(unit){
    const source=raw[unit.id],full=String(source.label||source.name||unit.id),hash=full.lastIndexOf('#');
    if(source.dataOperation)return {sub:(auxiliary(unit.id)?'旁支 · ':'')+'数据操作'+(source.declared===false?' · 框架自带':''),main:full};
    if(unit.type==='function')return {sub:['业务域','模块','功能'][featureLayer(unit.id)]||'功能',main:full};
    if(unit.type==='method'||unit.type==='test')return {sub:(auxiliary(unit.id)?'旁支 · ':'')+(hash>0?full.slice(0,hash):unit.type==='test'?'测试':'方法')+(unit.members.length>1?' +实现':''),main:hash>0?full.slice(hash):full};
    if(unit.type==='entry'){
      const http=full.match(/\b(GET|POST|PUT|PATCH|DELETE|HEAD|OPTIONS|TRACE|CONNECT)\s+(\/.*)$/i);
      return http?{sub:http[1].toUpperCase(),main:http[2]}:{sub:'HTTP',main:full};
    }
    return {sub:({section:'章节',function:'功能',task:'定时任务',table:'表',config:'配置'})[unit.type]||unit.type,main:full};
  }
  for(const lane of lanes){
    for(const unit of [...units.values()].filter(u=>u.lane===lane.index&&u.row!=null).sort((a,b)=>a.column.index-b.column.index||a.row-b.row||compare(a.id,b.id))){
      const x=unit.column.x,w=unit.column.nodeWidth,y=firstY+pitch*unit.row,memberIds=[...unit.members];
      positions[unit.id]={id:unit.id,x,y,width:w,height:H,memberIds,lane:lane.key,laneIndex:lane.index,
        row:unit.row,layer:unit.column.layer,rank:unit.lane===2?unit.layer:null,auxiliary:unit.lane===2&&auxiliary(unit.id),branchAnchor:rankModel.anchors[unit.id]||null,column:unit.column.index};
      nodes.push({id:unit.id,members:memberIds,lane:lane.key,x,y,w,...label(unit),
        title:memberIds.map(id=>String(raw[id].label||raw[id].name||id)).join('\n'),type:unit.type,
        row:unit.row,layer:unit.column.layer,rank:unit.lane===2?unit.layer:null,auxiliary:unit.lane===2&&auxiliary(unit.id),branchAnchor:rankModel.anchors[unit.id]||null,column:unit.column.index});
      lane.ids.push(unit.id);
    }
    lane.displayCount=lane.ids.length;
    lane.hiddenCount=Math.max(0,[...units.values()].filter(u=>u.lane===lane.index).length-lane.displayCount);
    lane.hiddenByConnectivityIds=connectivityHidden.filter(u=>u.lane===lane.index).map(u=>u.id);
  }
  const contentHeight=(bottomRow<0?firstY+H:firstY+pitch*bottomRow+H)+40;
  const availableHeight=Number.isFinite(options.availableHeight)?Math.max(0,options.availableHeight):0;
  const height=Math.max(contentHeight,availableHeight);
  const hiddenIds=candidates.filter(id=>!own(positions,aliases[id]));

  // Occupancy uses each column's ordinary width; current adds 12x12 with a
  // -6px margin on each leading axis (immutable kit). Route against the real
  // box, including when the selected raw ID is an implementation alias.
  const routingBoxes=new Map(Object.values(positions).map(position=>{
    const grow=position.id===current?geometry.curGrow:0;
    return [position.id,{...position,x:position.x-grow/2,y:position.y-grow/2,
      width:position.width+grow,height:position.height+grow}];
  }));
  // Orthogonal routing uses LOCAL inter-column gaps and the source row's
  // bottom+6 corridor, not a top-of-map rail. Rectangles are tested as open
  // interiors: a short boundary segment is a legal port escape for high fanout.
  const visibleColumns=columns.filter(column=>column.ids.some(id=>own(positions,id))).sort((a,b)=>a.x-b.x);
  const bounds=new Map(),rowBounds=new Map();
  for(const box of routingBoxes.values()){
    const bounds=rowBounds.get(box.row)||{top:box.y,bottom:box.y+box.height};
    bounds.top=Math.min(bounds.top,box.y);bounds.bottom=Math.max(bounds.bottom,box.y+box.height);rowBounds.set(box.row,bounds);
  }
  const columnBounds=visibleColumns.map(column=>{
    const boxes=column.ids.map(id=>routingBoxes.get(id)).filter(Boolean);
    return {left:Math.min(...boxes.map(box=>box.x)),right:Math.max(...boxes.map(box=>box.x+box.width))};
  });
  visibleColumns.forEach((column,index)=>{
    const ownBounds=columnBounds[index],left=index?columnBounds[index-1].right:0,right=index+1<visibleColumns.length?columnBounds[index+1].left:width;
    bounds.set(column.index,{...ownBounds,leftGap:ownBounds.left-left,rightGap:right-ownBounds.right});
  });
  const inlineEdges=[],records=[];
  facts.forEach((edge,index)=>{
    if(hiddenCoverage(edge)||!options._t31RawBudget&&!drawingSet.has(edge))return;
    const rawFrom=aliases[edge.from],rawTo=aliases[edge.to];
    if(!own(positions,rawFrom)||!own(positions,rawTo))return;
    if(rawFrom===rawTo&&edge.kind==='implemented_by'){inlineEdges.push({index,id:index,rawFrom:edge.from,rawTo:edge.to,displayId:rawFrom});return;}
    const read=edge.kind==='accesses'&&edge.operation==='read';
    records.push({edge,index,from:rawFrom,to:rawTo,read});
  });
  const ports=new Map();
  function portKey(id,side){return id+'\u0000'+side;}
  for(const record of records){
    const a=positions[record.from],b=positions[record.to];
    const rightToLeft=record.edge.kind==='exercises';
    record.sourceSide=rightToLeft?'left':'right';record.targetSide=rightToLeft?'right':'left';
    for(const [id,side] of [[a.id,record.sourceSide],[b.id,record.targetSide]]){
      const key=portKey(id,side);if(!ports.has(key))ports.set(key,[]);ports.get(key).push(record.index);
    }
  }
  // T31: a gap is one routing problem, not an edge-index lottery. Normalize
  // read/coverage direction to physical left/right and order ports by the other
  // endpoint. For non-inverted pairs, downward tracks run right-to-left in
  // source order and upward tracks left-to-right; opposite slopes are disjoint.
  const localGaps=new Map();
  for(const record of records){
    const a=positions[record.from],b=positions[record.to],ai=visibleColumns.findIndex(c=>c.index===a.column),bi=visibleColumns.findIndex(c=>c.index===b.column);
    const forward=record.sourceSide==='right'&&record.targetSide==='left'&&bi===ai+1;
    const backward=record.sourceSide==='left'&&record.targetSide==='right'&&ai===bi+1;
    if(!forward&&!backward)continue;
    record.localLeft=forward?a:b;record.localRight=forward?b:a;
    record.localKey=record.localLeft.column+':'+record.localRight.column;
    if(!localGaps.has(record.localKey))localGaps.set(record.localKey,[]);
    localGaps.get(record.localKey).push(record);
  }
  for(const [key,refs] of options._t31Ports===false||options._t31Baseline?[]:ports){
    const [id]=key.split('\u0000');
    refs.sort((a,b)=>{const ea=records.find(r=>r.index===a),eb=records.find(r=>r.index===b),pa=positions[ea.from===id?ea.to:ea.from],pb=positions[eb.from===id?eb.to:eb.from];return pa.y-pb.y||pa.column-pb.column||a-b;});
  }
  function endpoint(record,source,escape=false,attempt=0){
    const id=source?record.from:record.to,p=routingBoxes.get(id),side=source?record.sourceSide:record.targetSide;
    const refs=ports.get(portKey(id,side)),ordinal=refs.indexOf(record.index),count=refs.length;
    let offset=0;
    // 8px-spaced data/config anchor ports, centered on the node. More than five
    // ordinary-node accesses reuse anchors but get distinct escape heights.
    if((p.lane==='data'||p.lane==='config')&&count>1){const slots=Math.max(1,Math.min(count,Math.floor((p.height-8)/8)+1));offset=(ordinal%slots-(slots-1)/2)*8;}
    if(options._t31Ports!==false&&!options._t31Baseline&&record.localKey&&count>1&&p.lane!=='data'&&p.lane!=='config')offset=4+(p.height-8)*(ordinal+0.37)/count-p.height/2;
    // Coverage has dedicated left/right side ports. Distribute dense fan-in
    // along that edge so every test leaves horizontally to the left, without
    // a shared long lead or an escape around either node's bottom/left side.
    if(record.edge.kind==='exercises'&&count>1)offset=4+(p.height-8)*(ordinal+0.37)/count-p.height/2;
    if(escape&&count>1)offset=4+(p.height-8)*(ordinal+0.37)/count-p.height/2;
    if(escape&&attempt)offset=Math.max(-p.height/2+1,Math.min(p.height/2-1,offset+attempt*0.137));
    return [side==='right'?p.x+p.width:p.x,p.y+p.height/2+offset];
  }
  const referenceTracks=options._t31ThroughOrder==='reference'||options._t31Baseline;
  const routingGaps=new Map(),columnRank=new Map(visibleColumns.map((c,i)=>[c.index,i]));
  function track(gap,record,key,leftY,rightY){if(!routingGaps.has(gap))routingGaps.set(gap,[]);routingGaps.get(gap).push({record,key,leftY,rightY});}
  for(const record of records){
    const start=endpoint(record,true),end=endpoint(record,false);
    if(record.localKey&&!options._t31Baseline){const forward=record.from===record.localLeft.id;track(columnRank.get(record.localRight.column),record,'localTrack',forward?start[1]:end[1],forward?end[1]:start[1]);continue;}
    if(referenceTracks)continue;
    const source=positions[record.from],low=Math.max(source.y+H,rowBounds.get(source.row)?.bottom??source.y+H),high=Math.min(source.y+pitch,rowBounds.get(source.row+1)?.top??source.y+pitch),channel=Math.max(low,Math.min(high,source.y+H+(pitch-H)/2));
    for(const [p,side,y,key]of [[source,record.sourceSide,start[1],'sourceTrack'],[positions[record.to],record.targetSide,end[1],'targetTrack']]){
      const gap=columnRank.get(p.column)+(side==='right'?1:0);track(gap,record,key,side==='right'?y:channel,side==='right'?channel:y);
    }
  }
  // Adjacent-column tracks always use endpoint order. For through-corridors,
  // compare this joint ordering against the accepted T30 reservation: mixed
  // incoming/outgoing corridors need not share a single two-column ordering.
  // Choose using complete final geometry, never the inversion estimate alone.
  for(const [gap,group]of routingGaps){
    group.sort((a,b)=>{const ad=a.rightY>=a.leftY,bd=b.rightY>=b.leftY;return Number(ad)-Number(bd)||(ad?b.leftY-a.leftY||b.rightY-a.rightY:a.leftY-b.leftY||a.rightY-b.rightY)||a.record.index-b.record.index||a.key.localeCompare(b.key);});
    const left=gap?bounds.get(visibleColumns[gap-1].index).right:0,right=gap<visibleColumns.length?bounds.get(visibleColumns[gap].index).left:width;
    // Dense channels must still leave a visible horizontal port stub (T30's
    // strict >.05px leftward coverage rule); ranking alone can approach zero.
    const margin=Math.min(0.5,(right-left)/4);
    group.forEach((item,rank)=>{item.record[item.key]=left+margin+(right-left-2*margin)*(rank+1)/(group.length+1);});
  }
  if(referenceTracks)for(const record of records)for(const [id,side,ordinal,key]of [[record.from,record.sourceSide,record.index*2,'sourceTrack'],[record.to,record.targetSide,record.index*2+1,'targetTrack']]){
    const column=bounds.get(positions[id].column),gap=column[side==='right'?'rightGap':'leftGap'],margin=Math.min(0.5,gap/4),distance=margin+Math.max(0,gap-2*margin)*((0.5+ordinal*0.6180339887498949)%1);
    record[key]=side==='right'?column.right+distance:column.left-distance;
  }
  const EPS=1e-7,round=value=>Math.round(value*1e6)/1e6;
  function clean(points){
    const result=[];
    for(const point of points){const p=[round(point[0]),round(point[1])],last=result[result.length-1];if(!last||p[0]!==last[0]||p[1]!==last[1])result.push(p);}
    for(let i=1;i<result.length-1;){
      const a=result[i-1],b=result[i],c=result[i+1];
      // Only erase a collinear middle point when it does NOT encode a turnback.
      if((a[0]===b[0]&&b[0]===c[0]&&(b[1]-a[1])*(c[1]-b[1])>=0)||
         (a[1]===b[1]&&b[1]===c[1]&&(b[0]-a[0])*(c[0]-b[0])>=0))result.splice(i,1);else i++;
    }
    return result;
  }
  const rectangles=[...routingBoxes.values()];
  function clearOfNodes(points){
    for(let i=1;i<points.length;i++){
      const a=points[i-1],b=points[i];if(a[0]!==b[0]&&a[1]!==b[1])return false;
      for(const p of rectangles){
        if(a[1]===b[1]&&a[1]>p.y+EPS&&a[1]<p.y+p.height-EPS&&Math.max(a[0],b[0])>p.x+EPS&&Math.min(a[0],b[0])<p.x+p.width-EPS)return false;
        if(a[0]===b[0]&&a[0]>p.x+EPS&&a[0]<p.x+p.width-EPS&&Math.max(a[1],b[1])>p.y+EPS&&Math.min(a[1],b[1])<p.y+p.height-EPS)return false;
      }
    }
    return true;
  }
  const horizontal=new Map(),vertical=new Map();
  function horizontalSegments(points){
    const result=[];for(let i=1;i<points.length;i++)if(points[i-1][1]===points[i][1]&&Math.abs(points[i-1][0]-points[i][0])>EPS)
      result.push({y:points[i][1],left:Math.min(points[i-1][0],points[i][0]),right:Math.max(points[i-1][0],points[i][0])});
    return result;
  }
  function verticalSegments(points,portBoxes){
    const result=[];
    for(let i=1;i<points.length;i++)if(points[i-1][0]===points[i][0]&&Math.abs(points[i-1][1]-points[i][1])>EPS){
      const x=points[i][0],left=Math.min(points[i-1][1],points[i][1]),right=Math.max(points[i-1][1],points[i][1]);
      // Fixed midpoint anchors legitimately share short boundary escapes. Only
      // exempt a whole segment inside this edge's own endpoint box boundary;
      // a long gutter track, even at that x, is never exempt.
      if(portBoxes.some(box=>(Math.abs(x-box.x)<EPS||Math.abs(x-box.x-box.width)<EPS)&&left>=box.y-EPS&&right<=box.y+box.height+EPS))continue;
      result.push({y:x,left,right});
    }
    return result;
  }
  function makesBus(points,portBoxes){
    for(const [segments,used] of [[horizontalSegments(points),horizontal],[verticalSegments(points,portBoxes),vertical]])for(const segment of segments){
      const events=[];
      for(const other of used.get(segment.y)||[]){
        const left=Math.max(segment.left,other.left),right=Math.min(segment.right,other.right);
        if(right-left>EPS){events.push([left,1,other.edge],[right,-1,other.edge]);}
      }
      events.sort((a,b)=>a[0]-b[0]||a[1]-b[1]);
      const active=new Map();let count=0;
      for(let i=0;i<events.length;){
        const x=events[i][0];let j=i;
        while(j<events.length&&events[j][0]===x){const [,delta,id]=events[j++],before=active.get(id)||0,after=before+delta;active.set(id,after);if(!before&&after)count++;else if(before&&!after)count--;}
        if(count>=3&&j<events.length&&events[j][0]-x>EPS)return true;i=j;
      }
    }
    return false;
  }
  const gapUsage=new Map(),rowUsage=new Map();
  for(const record of records){const row=positions[record.from].row;rowUsage.set(row,(rowUsage.get(row)||0)+1);}
  const rowOrdinals=new Map(),edges=[],routingIssues=[];
  for(const record of records){
    const {edge,index,from,to}=record,a=positions[from],b=positions[to];
    const start=endpoint(record,true),end=endpoint(record,false),gapKey=a.column+':'+b.column+':'+record.sourceSide+':'+record.targetSide;
    const stagger=gapUsage.get(gapKey)||0;gapUsage.set(gapKey,stagger+1);
    const sx=record.sourceTrack??record.localTrack,tx=record.targetTrack??record.localTrack;
    const local=record.sourceSide==='right'&&record.targetSide==='left'&&a.x+a.width<b.x&&
      !visibleColumns.some(column=>column.x>a.x&&column.x<b.x);
    const reverseLocal=record.sourceSide==='left'&&record.targetSide==='right'&&b.x+b.width<a.x&&
      !visibleColumns.some(column=>column.x>b.x&&column.x<a.x);
    let points=null;
    const portBoxes=[routingBoxes.get(from),routingBoxes.get(to)];
    const coverage=edge.kind==='exercises';
    const accept=candidate=>{
      candidate=clean(candidate);
      if(candidate.length<2||!clearOfNodes(candidate)||makesBus(candidate,portBoxes))return false;
      if(coverage){
        if(candidate.some(p=>p[0]<round(end[0])-EPS||p[0]>round(start[0])+EPS))return false;
        const first=candidate[1],last=candidate[candidate.length-2];
        if(first[0]>=start[0]||first[1]!==round(start[1])||last[0]<=end[0]||last[1]!==round(end[1]))return false;
      }
      points=candidate;return true;
    };
    if((local||reverseLocal)&&start[1]===end[1])accept([start,end]);
    if(!points&&(local||reverseLocal)){
      const left=Math.min(start[0],end[0]),right=Math.max(start[0],end[0]);
      const mid=options._t31Baseline?Math.max(left+0.5,Math.min(right-0.5,(left+right)/2+[0,4,-4,8,-8][stagger%5])):record.localTrack??(left+right)/2;
      accept([start,[mid,start[1]],[mid,end[1]],end]);
    }
    const ordinal=rowOrdinals.get(a.row)||0;rowOrdinals.set(a.row,ordinal+1);
    const rowCount=rowUsage.get(a.row),gapHeight=Math.max(1,pitch-H);
    // The selected box can consume 6px of either side of a nominal 12px row
    // gap. Keep unique bus-avoidance tracks inside the remaining open strip;
    // merely rejecting crossings would otherwise leave dense edges unrouted.
    const corridorLow=Math.max(a.y+H,rowBounds.get(a.row)?.bottom??a.y+H);
    const corridorHigh=Math.min(a.y+pitch,rowBounds.get(a.row+1)?.top??a.y+pitch);
    const corridorHeight=Math.max(0,corridorHigh-corridorLow),margin=Math.min(1,corridorHeight/4);
    const baseChannel=Math.max(corridorLow,Math.min(corridorHigh,a.y+H+gapHeight/2));
    const uniqueChannel=corridorLow+margin+(corridorHeight-2*margin)*(ordinal+0.37)/rowCount;
    const channels=[baseChannel,uniqueChannel];
    for(const channel of channels){if(points)break;accept([start,[sx,start[1]],[sx,channel],[tx,channel],[tx,end[1]],end]);}
    if(!points){
      // Fanout >=4 cannot all leave the fixed midpoint horizontally without a
      // shared segment. Escape along the endpoint border, then route normally.
      // All source/target endpoints stay exactly at the prescribed anchors.
      for(let attempt=0;attempt<8&&!points;attempt++){
        const escapeStart=endpoint(record,true,true,attempt),escapeEnd=endpoint(record,false,true,attempt);
        const channel=uniqueChannel+(attempt?attempt*0.00001:0);
        accept([start,escapeStart,[sx,escapeStart[1]],[sx,channel],[tx,channel],[tx,escapeEnd[1]],escapeEnd,end]);
      }
    }
    if(!points&&coverage){
      // A covered branch can sit below every primary in its column. The old
      // single source-row corridor may then be saturated by earlier coverage.
      // Try distinct endpoint gutters and the target's OPEN row gaps as well;
      // the same node, bus and strict left-going coverage guards still apply.
      const sourceBounds=bounds.get(a.column),targetBounds=bounds.get(b.column);
      const targetGaps=[
        [rowBounds.get(b.row-1)?.bottom??b.y-(pitch-H),rowBounds.get(b.row)?.top??b.y],
        [rowBounds.get(b.row)?.bottom??b.y+H,rowBounds.get(b.row+1)?.top??b.y+pitch]
      ];
      for(let attempt=0;attempt<12&&!points;attempt++){
        const fraction=(record.index*0.6180339887498949+attempt*0.137)%1;
        const sourceX=sourceBounds.left-Math.min(sourceBounds.leftGap/3,0.5+fraction*3);
        const targetX=targetBounds.right+Math.min(targetBounds.rightGap/3,0.5+(1-fraction)*3);
        const [low,high]=targetGaps[attempt%2];if(high<low)continue;
        const channel=low+(high-low)*(0.1+fraction*0.8);
        // Coverage must leave and enter horizontally at its ORIGINAL ports;
        // a vertical endpoint-border escape would violate that invariant.
        accept([start,[sourceX,start[1]],[sourceX,channel],[targetX,channel],[targetX,end[1]],end]);
      }
    }
    if(!points){
      // This is only reachable for invalid custom geometry (e.g. no row gap).
      // Never return a knowingly node-crossing polyline as if it were valid.
      routingIssues.push({index,from,to,reason:'No obstacle-free, non-bus route in supplied geometry'});continue;
    }
    for(const [segments,used] of [[horizontalSegments(points),horizontal],[verticalSegments(points,portBoxes),vertical]])for(const segment of segments){
      if(!used.has(segment.y))used.set(segment.y,[]);used.get(segment.y).push({...segment,edge:index});
    }
    edges.push({...edge,id:index,index,factId:edge.id,rawFrom:edge.from,rawTo:edge.to,from,to,
      displayFrom:from,displayTo:to,points,cycle:cycleIndexes.has(index),
      branchEdge:auxiliary(from)||auxiliary(to),sameColumnBranch:(auxiliary(from)||auxiliary(to))&&a.column===b.column,
      accessOperation:edge.kind==='accesses'?edge.operation:null});
  }
  const visibleEdges=edges.filter(edge=>drawingSet.has(facts[edge.index]));
  const neighbours=new Map(nodes.map(node=>[node.id,new Set()]));
  for(const edge of visibleEdges){neighbours.get(edge.from)?.add(edge.to);neighbours.get(edge.to)?.add(edge.from);}
  const orphanIds=nodes.filter(node=>node.id!==projectionSubject?.id&&!neighbours.get(node.id).size).map(node=>node.id);
  const drawingComponents=[],visited=new Set();
  for(const node of nodes){if(visited.has(node.id))continue;const component=[],queue=[node.id];visited.add(node.id);
    for(let i=0;i<queue.length;i++){const id=queue[i];component.push(id);for(const other of neighbours.get(id)||[])if(!visited.has(other)){visited.add(other);queue.push(other);}}
    drawingComponents.push(component);
  }
  const result={width,height,baseMinWidth,minWidth,availableWidth,availableHeight,contentHeight,fits,indirectTestStrip,
    widthMode,compressionScale,firstRowOffset,
    shownCodeLevels:[...shownLevels],mandatoryCodeLevels,widthReclaims,
    fitGeometry:{stripW:geometry.stripW,codeGap,nodeMinW,compactStage},defaultColumnBudget,
    overflowReason:fits?null:{reason:'protected-evidence-exceeds-viewport',availableWidth,minWidth,mandatoryCodeLevels,
      protectedDirectLanes:directCodeLanes.map(index=>lanes[index]?.key).filter(Boolean),
      expandedLanes:lanes.filter(lane=>!lane.collapsed).map(lane=>lane.key),widthReclaims},
    columns:columns.map(({occupied,nextRow,...column})=>column),
    lanes:[0,1,2,3,5,4].map(index=>lanes[index]),nodes,
    // Count only lines that the adapter actually draws. Historical hidden
    // kinds may reserve ports, but cannot distort the visual objective.
    edges:visibleEdges,
    protectedSubjectIds:[...subjectProtected],protectedEvidenceIds:[...evidenceProtected],missingDirectIds:[...missingDirectIds],hiddenByConnectivityIds,orphanIds,
    disconnectedComponents:drawingComponents.filter(component=>!component.includes(projectionSubject?.id)),
    positions,aliases,hiddenIds,hiddenLevels,hiddenNodeCount,inlineEdges,routingIssues,rowAnchorIssues,
    unrelatedCodeIds:methodIds.filter(id=>rankModel.unrelated.includes(id)),
    prunedEdges:facts.flatMap((edge,index)=>!drawingSet.has(edge)?[index]:[]),
    rows:{...rowAnchors,...Object.fromEntries(nodes.map(node=>[node.id,node.row]))},
    ids:nodes.map(node=>node.id),geometry,maxCodeLayers:cap===Infinity?null:cap,
    routingStrategy:options._t31RawBudget?'T30b-raw-budget':options._t31Baseline?'T30b-budget':referenceTracks?'ordered-local/reference-through':'ordered-gaps',
    logicalLayers:Object.fromEntries([...units.values()].map(u=>[u.id,logicalSlot(u)]))};
  if(options._t31Candidate||options.resizePreview)return result;
  function crossingCost(model){
    let crossings=0,unnecessary=0,strict=0,alignment=0,businessCrossings=0,businessStrict=0;
    const businessKinds=new Set(['handled_by','calls','implemented_by','registers','feature_child','function_entry','binds_method','binds_table','function_method','function_table','binds_entry','binds_config','accesses','reads_config']);
    const business=edge=>businessKinds.has(edge.kind)&&!edge.mocked&&raw[edge.rawFrom||edge.from]?.type!=='test'&&raw[edge.rawTo||edge.to]?.type!=='test';
    for(const edge of model.edges)alignment+=linkWeight(edge)*Math.abs(model.positions[edge.from].row-model.positions[edge.to].row);
    const adjacent=new Map(model.columns.filter(c=>c.ids.some(id=>model.positions[id])).map((c,i)=>[c.index,i]));
    const records=model.edges.map(edge=>{
      const segments=[];for(let i=1;i<edge.points.length;i++){const p=edge.points[i-1],q=edge.points[i],axis=p[1]===q[1]?0:1;if(p[axis]===q[axis])continue;segments.push({axis,fixed:p[1-axis],lo:Math.min(p[axis],q[axis]),hi:Math.max(p[axis],q[axis])});}
      return {edge,segments,left:Math.min(...edge.points.map(p=>p[0])),right:Math.max(...edge.points.map(p=>p[0])),top:Math.min(...edge.points.map(p=>p[1])),bottom:Math.max(...edge.points.map(p=>p[1]))};
    });
    for(let i=0;i<records.length;i++)for(let j=i+1;j<records.length;j++){
      const first=records[i],second=records[j],a=first.edge,b=second.edge;if(a.from===b.from||a.from===b.to||a.to===b.from||a.to===b.to||first.right<second.left-EPS||second.right<first.left-EPS||first.bottom<second.top-EPS||second.bottom<first.top-EPS)continue;
      const hits=new Map(),strictHits=new Set(),overlaps=[];
      for(const p of first.segments)for(const q of second.segments){
        if(p.axis===q.axis){if(Math.abs(p.fixed-q.fixed)>EPS)continue;const lo=Math.max(p.lo,q.lo),hi=Math.min(p.hi,q.hi);if(lo>hi+EPS)continue;if(hi-lo>EPS)overlaps.push({axis:p.axis,fixed:p.fixed,lo,hi});else{const point=p.axis===0?[lo,p.fixed]:[p.fixed,lo];hits.set(point.map(round).join(':'),point);}continue;}
        const h=p.axis===0?p:q,v=p.axis===1?p:q,hx=v.fixed,hy=h.fixed;
        if(hx>=h.lo-EPS&&hx<=h.hi+EPS&&hy>=v.lo-EPS&&hy<=v.hi+EPS)hits.set(round(hx)+':'+round(hy),[hx,hy]);
        // Final points are rounded to 1e-6; a full quantum inside a segment
        // is strict interior, not an endpoint tolerance hit.
        if(hx>h.lo+1e-7&&hx<h.hi-1e-7&&hy>v.lo+1e-7&&hy<v.hi-1e-7)strictHits.add(round(hx)+':'+round(hy));
      }
      overlaps.sort((a,b)=>a.axis-b.axis||a.fixed-b.fixed||a.lo-b.lo);const merged=[];
      for(const interval of overlaps){const last=merged.at(-1);if(last&&last.axis===interval.axis&&Math.abs(last.fixed-interval.fixed)<EPS&&interval.lo<=last.hi+EPS)last.hi=Math.max(last.hi,interval.hi);else merged.push({...interval});}
      for(const [key,p]of hits)if(merged.some(v=>Math.abs(p[1-v.axis]-v.fixed)<=EPS&&p[v.axis]>=v.lo-EPS&&p[v.axis]<=v.hi+EPS))hits.delete(key);
      const pairCount=hits.size+merged.length;crossings+=pairCount;strict+=strictHits.size;
      if(business(a)&&business(b)){businessCrossings+=pairCount;businessStrict+=strictHits.size;}
      if(!pairCount)continue;
      const endpoints=e=>[model.positions[e.from],model.positions[e.to]].sort((a,b)=>a.column-b.column),[al,ar]=endpoints(a),[bl,br]=endpoints(b);
      if(al.column===bl.column&&ar.column===br.column&&adjacent.get(ar.column)===adjacent.get(al.column)+1&&(al.y-bl.y)*(ar.y-br.y)>0)unnecessary+=pairCount;
    }
    const directTests=new Set(options.testDirectIds||[]),testNodes=model.nodes.filter(n=>n.type==='test');
    const directRows=testNodes.filter(n=>directTests.has(n.id)).map(n=>n.row),indirectRows=testNodes.filter(n=>!directTests.has(n.id)).map(n=>n.row);
    const testOrderIssues=directRows.length&&indirectRows.length&&Math.max(...directRows)>=Math.min(...indirectRows)?1:0;
    return {crossings,strict,businessCrossings,businessStrict,unnecessary,alignment,testOrderIssues,issues:model.routingIssues.length+model.rowAnchorIssues.length+testOrderIssues};
  }
  let best=result,bestCost=crossingCost(result);const before={...bestCost};
  const consider=candidate=>{
    // Prefer fewer visible BUSINESS intersections before ancillary coverage or
    // local inversion aesthetics; use the actual final polyline geometry.
    const cost=crossingCost(candidate),keys=['issues','businessStrict','businessCrossings','unnecessary','strict','crossings','alignment'];
    const first=keys.find(key=>cost[key]!==bestCost[key]);if(first&&cost[first]<bestCost[first]){best=candidate;bestCost=cost;}
  };
  // An already clean reference page is a crossing budget, not a license to
  // reintroduce needless crossings. This candidate is rejected if it has any.
  if(bestCost.crossings){
    consider(kitLayout(graph,ids,{...options,_t31Candidate:true,_t31Baseline:true,_t31Ports:false}));
    consider(kitLayout(graph,ids,{...options,_t31Candidate:true,_t31Baseline:true,_t31RawBudget:true,_t31Ports:false}));
  }
  for(const [trialIndex,trial]of [{rows:rowAnchors},...rowTrials].entries())for(const distributed of [true,false])for(const through of ['endpoint','reference']){
    if(!bestCost.issues&&!bestCost.unnecessary&&!bestCost.crossings&&!bestCost.alignment)break;
    if(trialIndex===0&&distributed&&through==='endpoint')continue;
    consider(kitLayout(graph,ids,{...options,_t31Candidate:true,_t31Ports:distributed,_t31ThroughOrder:through,rowAnchors:{...rowAnchors,...trial.rows}}));
  }
  // A bounded adjacent-swap refinement closes local barycentre minima in the
  // DEFAULT window. Never move user row anchors, the subject, or a branch
  // above a primary; score the fully rerouted business polylines, not inversions.
  let swapTrials=0;
  if(requestedCap<=3&&bestCost.businessCrossings){
    for(let pass=0;pass<2&&swapTrials<24;pass++){
      const previous=best;
      for(const column of best.columns.filter(c=>c.lane===2)){
        const ordered=best.nodes.filter(n=>n.column===column.index).sort((a,b)=>a.row-b.row||compare(a.id,b.id));
        for(let i=1;i<ordered.length&&swapTrials<24;i++){
          const a=ordered[i-1],b=ordered[i];
          if(a.auxiliary||b.auxiliary||a.id===aliases[center]||b.id===aliases[center]||own(rowAnchors,a.id)||own(rowAnchors,b.id))continue;
          const fixed=Object.fromEntries(best.nodes.map(n=>[n.id,n.row]));
          const previousRow=fixed[a.id];fixed[a.id]=fixed[b.id];fixed[b.id]=previousRow;swapTrials++;
          for(const distributed of [true,false])for(const through of ['endpoint','reference'])
            consider(kitLayout(graph,ids,{...options,_t31Candidate:true,_t31Ports:distributed,_t31ThroughOrder:through,rowAnchors:{...rowAnchors,...fixed}}));
        }
      }
      if(best===previous||!bestCost.businessCrossings)break;
    }
  }
  // Adjacent transpositions cannot escape a three-node rotation minimum.
  // A second bounded sifting pass rotates contiguous PRIMARY groups, retaining
  // the same occupied rows, nodes, facts, anchors and branch-below invariant.
  let siftTrials=0;
  if(requestedCap<=3&&bestCost.businessCrossings){
    const codeColumns=best.columns.filter(c=>c.lane===2);
    const maximum=Math.max(0,...codeColumns.map(c=>best.nodes.filter(n=>n.column===c.index&&!n.auxiliary).length));
    for(let distance=2;distance<maximum&&siftTrials<24;distance++)for(const column of codeColumns){
      const ordered=best.nodes.filter(n=>n.column===column.index&&!n.auxiliary).sort((a,b)=>a.row-b.row||compare(a.id,b.id));
      for(let i=0;i+distance<ordered.length&&siftTrials<24;i++){
        const group=ordered.slice(i,i+distance+1);
        if(group.some(n=>n.id===aliases[center]||own(rowAnchors,n.id)))continue;
        for(const direction of [1,-1]){
          if(siftTrials>=24)break;
          const fixed=Object.fromEntries(best.nodes.map(n=>[n.id,n.row])),values=group.map(n=>fixed[n.id]);
          group.forEach((n,j)=>{fixed[n.id]=values[(j+direction+values.length)%values.length];});siftTrials++;
          for(const distributed of [true,false])for(const through of ['endpoint','reference'])
            consider(kitLayout(graph,ids,{...options,_t31Candidate:true,_t31Ports:distributed,_t31ThroughOrder:through,rowAnchors:{...rowAnchors,...fixed}}));
        }
      }
    }
  }
  best.crossingOptimization={before,after:bestCost,candidates:rowTrials.length,swapTrials,siftTrials};return best;
}
'''
