"""DOM-free compact T23 presentation geometry, exported as standalone JS.

``layeredLayout(graph, ids, options={})`` never modifies graph facts or inputs.
The caller owns the node cap. Certain implementation pairs are one display
node; ``aliases[rawId]`` resolves every graph ID (including representatives).
``positions``/``ids`` contain display IDs only. Each position has ``memberIds``,
two ``label.lines``, x/y/width/height/lane/subcolumn/layer/group and grid ``row``.
Ordinary nodes are 152×44; the current selection is 164×56. Six fixed lanes
use 172px columns and empty/default-collapsed lanes use 44px strips.

Edges retain raw from/to/index and add displayFrom/displayTo, rounded d,
points, start/end, labelPoint, markerSide (start/end/none), cycle/return/inline.
Read geometry runs table→method, write runs method→table, unknown has no
arrow. All visible raw edges survive, including inline implemented_by facts.
Groups/pairs are merged-node metadata, not enclosing frames or graph facts.
Depth-hidden IDs and lane counts retain raw-node semantics. All previous
selection, depth, dependency and presentation-edge options remain accepted.
"""

LAYERED_PURE_JS = r'''
const T20_LAYERED_LANES = [
  ['document','文档',['section','function']], ['entry','接口',['entry','task']],
  ['code','代码',['method']], ['data','数据',['table']],
  ['config','配置',['config']], ['test','测试',['test']]
];
function layeredTextWidth(text) {
  return 1.08*Array.from(String(text)).reduce((n,ch)=>n+(/[\u2e80-\uffef]/u.test(ch)?12:/[MW@#%]/.test(ch)?9:/[A-Z]/.test(ch)?7.5:/[il .,:;!|']/u.test(ch)?3.5:6.4),0);
}
function layeredSplit(text,type) {
  text=String(text);const hash=text.lastIndexOf('#');
  if(type==='method'&&hash>0)return [text.slice(0,hash),text.slice(hash)];
  const cuts=[];for(let i=1;i<text.length-1;i++)if(/[\s/._:-]/.test(text[i]))cuts.push(i+(text[i]===' '?1:0));
  if(!cuts.length)return [text];
  const cost=i=>Math.max(layeredTextWidth(text.slice(0,i)),layeredTextWidth(text.slice(i)));
  const split=cuts.reduce((best,i)=>cost(i)<cost(best)?i:best,cuts[0]);
  return [text.slice(0,split),text.slice(split)];
}
function layeredMiddle(text,width) {
  text=String(text);if(layeredTextWidth(text)<=width)return text;
  const chars=Array.from(text);let left=Math.ceil(chars.length/2),right=Math.floor(chars.length/2);
  while(left+right>0&&layeredTextWidth(chars.slice(0,left).join('')+'…'+(right?chars.slice(-right).join(''):''))>width){if(left>right)left--;else right--;}
  return chars.slice(0,left).join('')+'…'+(right?chars.slice(-right).join(''):'');
}
function layeredLabel(text,type,width,merged=false,headerWidth=width) {
  const full=String(text),hash=full.lastIndexOf('#');let parts;
  if(type==='method'||type==='test')parts=hash>0?[full.slice(0,hash)+(merged?' +实现':''),full.slice(hash)]:[type==='method'?'方法':'测试',full];
  else if(type==='entry'){
    const http=full.match(/\b(GET|POST|PUT|PATCH|DELETE|HEAD|OPTIONS|TRACE|CONNECT)\s+(\/.*)$/i);
    parts=http?[http[1].toUpperCase(),http[2]]:['HTTP',full];
  }else parts=[({section:'章节',function:'功能',task:'定时任务',table:'表',config:'配置'})[type]||type,full];
  const lines=parts.map((part,i)=>layeredMiddle(part,i===0?headerWidth:width));
  return {full,lines,truncated:lines.some((line,i)=>line!==parts[i])};
}
function layeredRounded(points,radius=6) {
  const point=p=>Number(p.x.toFixed(3))+','+Number(p.y.toFixed(3));
  let d='M'+point(points[0]);
  for(let i=1;i<points.length-1;i++){
    const a=points[i-1],b=points[i],c=points[i+1],before=Math.hypot(b.x-a.x,b.y-a.y),after=Math.hypot(c.x-b.x,c.y-b.y);
    if(!before||!after)continue;
    const r=Math.min(radius,before/2,after/2),p={x:b.x+(a.x-b.x)*r/before,y:b.y+(a.y-b.y)*r/before},q={x:b.x+(c.x-b.x)*r/after,y:b.y+(c.y-b.y)*r/after};
    d+=' L'+point(p)+' Q'+point(b)+' '+point(q);
  }
  return d+' L'+point(points[points.length-1]);
}
function layeredLayout(graph, ids, options={}) {
  const nodes=graph.nodes||{},facts=graph.edges||[],own=(o,k)=>Object.prototype.hasOwnProperty.call(o,k);
  const compare=(a,b)=>a<b?-1:a>b?1:0,center=options.center||options.centerId||options.anchorId,selected=options.selected||options.selectedId||center;
  const preserve=new Set([center,selected,...(options.preserveIds||[])].filter(id=>own(nodes,id)));
  const up=options.up||{},down=options.down||{},rank=id=>id===center?0:up[id]!=null?-Number(up[id]):down[id]!=null?Number(down[id]):1000000;
  const known=new Set(T20_LAYERED_LANES.flatMap(spec=>spec[2]));
  const candidateSet=new Set([...(ids||[]),...preserve].filter(id=>own(nodes,id)&&known.has(nodes[id].type)));
  // A cap may split a pair: completing that one display node is presentation
  // only, not a traversal or an invitation to add other reachable methods.
  const implementationFacts=facts.map((edge,index)=>({edge,index})).filter(({edge})=>edge.kind==='implemented_by'&&edge.certainty==='certain'&&nodes[edge.from]?.type==='method'&&nodes[edge.to]?.type==='method');
  let added=true;while(added){added=false;for(const {edge} of implementationFacts)if(candidateSet.has(edge.from)||candidateSet.has(edge.to))for(const id of [edge.from,edge.to])if(!candidateSet.has(id)){candidateSet.add(id);added=true;}}
  const candidates=[...candidateSet].sort(compare),methods=candidates.filter(id=>nodes[id].type==='method'),methodSet=new Set(methods);
  const aliases=Object.create(null);Object.keys(nodes).sort(compare).forEach(id=>{aliases[id]=id;});
  const relatedSet=new Set((options.relatedIds||[]).filter(id=>own(nodes,id)&&nodes[id].type==='function'&&id!==center));
  const relatedExpanded=options.expandRelated===true||options.relatedExpanded===true||options.collapsedRelated===false;
  const relatedCount=options.relatedCount==null?relatedSet.size:Math.max(0,Number(options.relatedCount)||0);
  const related={ids:[...relatedSet].sort(compare),count:relatedCount,collapsed:!relatedExpanded};
  const presentation=options.relatedEdges||options.presentationEdges||[];
  // Width hints from older callers cannot accidentally restore oversized T20
  // nodes or narrow the 44px vertical strips on mobile.
  const nodeWidth=152,nodeHeight=44,selectedExtra=12,padding=10,channel=20,laneGap=0,gap=12,pairGap=0,rowPitch=nodeHeight+gap;
  const parent=new Map(methods.map(id=>[id,id]));
  function root(id){let r=id;while(parent.get(r)!==r)r=parent.get(r);return r;}
  function unite(a,b){a=root(a);b=root(b);if(a!==b){const first=compare(a,b)<0?a:b;parent.set(first===a?b:a,first);}}
  const pairFacts=implementationFacts.filter(({edge})=>methodSet.has(edge.from)&&methodSet.has(edge.to));
  pairFacts.forEach(({edge})=>unite(edge.from,edge.to));
  const units=new Map();
  methods.forEach(id=>{const key=root(id);if(!units.has(key))units.set(key,{key,ids:[],interfaces:[],implementations:[],layer:0});units.get(key).ids.push(id);});
  pairFacts.forEach(({edge})=>{const unit=units.get(root(edge.from));unit.interfaces.push(edge.from);unit.implementations.push(edge.to);});
  for(const unit of units.values()){
    unit.interfaces=[...new Set(unit.interfaces)].sort(compare);unit.implementations=[...new Set(unit.implementations)].sort(compare);
    unit.ids.sort((a,b)=>Number(unit.interfaces.includes(b))-Number(unit.interfaces.includes(a))||compare(a,b));
    unit.displayId=unit.interfaces.find(id=>!unit.implementations.includes(id))||unit.interfaces[0]||unit.ids[0];
    unit.ids.forEach(id=>{aliases[id]=unit.displayId;});
    unit.group=unit.ids.length>1?'t23-merged:'+unit.displayId:null;
  }
  const callFacts=facts.map((edge,index)=>({edge,index})).filter(({edge})=>['calls','registers'].includes(edge.kind)&&edge.certainty==='certain'&&methodSet.has(edge.from)&&methodSet.has(edge.to));
  const outgoing=new Map([...units.keys()].map(key=>[key,[]]));
  callFacts.forEach(ref=>outgoing.get(root(ref.edge.from)).push(ref));
  for(const refs of outgoing.values())refs.sort((a,b)=>compare(root(a.edge.to),root(b.edge.to))||compare(a.edge.from,b.edge.from)||compare(a.edge.to,b.edge.to)||a.index-b.index);
  const state=new Map(),cycles=new Set();
  function visit(key){
    state.set(key,1);
    for(const {edge,index} of outgoing.get(key)){
      const target=root(edge.to);
      if(target===key){if(edge.from===edge.to||!units.get(key).group)cycles.add(index);continue;}
      if(state.get(target)===1)cycles.add(index);else if(!state.get(target))visit(target);
    }
    state.set(key,2);
  }
  [...units.keys()].sort(compare).forEach(key=>{if(!state.get(key))visit(key);});
  const degree=new Map([...units.keys()].map(key=>[key,0]));
  callFacts.forEach(({edge,index})=>{if(!cycles.has(index)&&root(edge.from)!==root(edge.to))degree.set(root(edge.to),degree.get(root(edge.to))+1);});
  const queue=[...units.keys()].filter(key=>!degree.get(key)).sort(compare);
  while(queue.length){
    const key=queue.shift(),unit=units.get(key);
    for(const {edge,index} of outgoing.get(key)){
      const target=root(edge.to);if(cycles.has(index)||target===key)continue;
      units.get(target).layer=Math.max(units.get(target).layer,unit.layer+1);
      degree.set(target,degree.get(target)-1);if(!degree.get(target)){queue.push(target);queue.sort(compare);}
    }
  }
  // Depth is a presentation window, never a reachability or global-node cap.
  let cap=options.maxCodeLayers==null?(options.depthLimit==null?3:options.depthLimit):options.maxCodeLayers;
  cap=cap===Infinity?Infinity:Math.max(1,Math.floor(Number(cap)||1));
  const levels=[...new Set([...units.values()].map(unit=>unit.layer))].sort((a,b)=>a-b);
  const focus=methodSet.has(center)?units.get(root(center)).layer:levels[0]||0;
  const start=methodSet.has(center)&&Number.isFinite(cap)?Math.max(0,focus-Math.floor((cap-1)/2)):0;
  const visibleLevels=new Set(levels.filter(level=>level>=start&&level<start+cap));
  for(const id of preserve)if(methodSet.has(id))visibleLevels.add(units.get(root(id)).layer);
  // Keep the accepted subject range on first paint. Complete true reachability
  // is used to stabilize layers and count expansions, not to inject orphan
  // downstream roots into the default visible range.
  const display=options.displayIds==null?null:new Set([...(options.displayIds||[]),...preserve]);
  const displayUnits=display?new Set(methods.filter(id=>display.has(id)).map(root)):null;
  const displayed=id=>displayUnits?displayUnits.has(root(id)):visibleLevels.has(units.get(root(id)).layer);
  const displayedLevels=new Set(methods.filter(displayed).map(id=>units.get(root(id)).layer));
  const hiddenIds=methods.filter(id=>!displayed(id));
  const hiddenLevels=levels.filter(level=>!displayedLevels.has(level));
  const collapsedSpec=options.collapsedLanes==null?['test']:options.collapsedLanes,forceSpec=options.forceCollapsedLanes||[];
  const lanes=T20_LAYERED_LANES.map(([key,name,types],index)=>{
    const allIds=candidates.filter(id=>types.includes(nodes[id].type));
    const matches=value=>value===key||value===name||value===index||value===String(index);
    const requested=collapsedSpec.some(matches),forcedCollapsed=forceSpec.some(matches);
    // Only an explicit user collapse may hide a selected/center node. Default
    // collapsing and depth limits retain the caller's semantic selection.
    const collapsed=allIds.length===0||forcedCollapsed||(key!=='code'&&requested&&!allIds.some(id=>preserve.has(id)));
    return {index,key,name,types:[...types],x:0,width:0,count:allIds.length,memberCount:allIds.length,displayCount:0,ids:[],allIds,empty:allIds.length===0,collapsed,forcedCollapsed,subcolumns:[]};
  });
  function column(lane,key,name,columnIds,layer=null,collapsed=false,count=columnIds.length){
    const actual=collapsed?columnIds.filter(id=>preserve.has(id)):columnIds;
    const result={index:lane.subcolumns.length,key,name,label:name,x:0,width:0,count,ids:actual,layer,depth:layer,collapsed:collapsed&&!actual.length,empty:count===0,units:[]};
    lane.subcolumns.push(result);return result;
  }
  const documents=lanes[0].allIds;
  const dependencyColumns=options.functionDependencies===true;
  const dependencyUp=new Set((options.dependencyUpIds||[]).filter(id=>id!==center));
  const dependencyDown=new Set((options.dependencyDownIds||[]).filter(id=>id!==center));
  // Chapter, feature and expanded dependencies share one physical document
  // column. Semantic up/down/related roles must not add horizontal lanes.
  const documentIds=documents.filter(id=>!relatedSet.has(id)||relatedExpanded||preserve.has(id)||(dependencyColumns&&(dependencyUp.has(id)||dependencyDown.has(id))));
  if(documents.length)column(lanes[0],'document','章节 / 业务功能',documentIds,null,false,documents.length);
  column(lanes[1],'entry','接口',lanes[1].allIds);
  for(const level of [...displayedLevels].sort((a,b)=>a-b))column(lanes[2],'layer:'+level,'第 '+(level+1)+' 层'+(level===0?' · 处理方法':''),methods.filter(id=>displayed(id)&&units.get(root(id)).layer===level),level);
  if(!lanes[2].subcolumns.length)column(lanes[2],'layer:0','第 1 层 · 处理方法',[],0);
  if(hiddenIds.length){const more=column(lanes[2],'morelevels',hiddenLevels.length?'还有 '+hiddenLevels.length+' 层 · 展开':'还有 '+hiddenIds.length+' 方法 · 展开',[],null,false,hiddenIds.length);more.placeholder=true;}
  column(lanes[3],'data','数据',lanes[3].allIds);
  column(lanes[4],'config','配置',lanes[4].allIds);
  column(lanes[5],'test','测试',lanes[5].allIds);
  const allColumns=[];
  for(const lane of lanes){
    lane.columns=lane.subcolumns;
    for(const col of lane.subcolumns){
      if(lane.collapsed)col.ids=[];
      const keys=new Set();
      for(const id of col.ids){
        const key=nodes[id].type==='method'?root(id):id;if(keys.has(key))continue;keys.add(key);
        col.units.push(nodes[id].type==='method'?units.get(key):{key,displayId:id,ids:[id],interfaces:[],implementations:[],group:null,layer:null});
      }
      col.units.sort((a,b)=>Math.min(...a.ids.map(rank))-Math.min(...b.ids.map(rank))||compare(a.key,b.key));
      col.memberCount=col.ids.length;
      col.width=col.placeholder?0:nodeWidth;
      col.globalIndex=allColumns.length;allColumns.push(col);
    }
  }
  // Four deterministic bidirectional barycenter sweeps keep pair units atomic.
  const unitById=new Map();allColumns.forEach(col=>col.units.forEach(unit=>unit.ids.forEach(id=>unitById.set(id,unit))));
  const neighbor=new Map([...unitById.keys()].map(id=>[id,[]]));
  for(const edge of [...facts,...presentation])if(neighbor.has(edge.from)&&neighbor.has(edge.to)&&edge.from!==edge.to){neighbor.get(edge.from).push(edge.to);neighbor.get(edge.to).push(edge.from);}
  function sweep(reverse){
    const locations=new Map();allColumns.forEach(col=>col.units.forEach((unit,i)=>unit.ids.forEach(id=>locations.set(id,{column:col.globalIndex,row:i}))));
    for(const col of (reverse?[...allColumns].reverse():allColumns)){
      const scores=new Map();
      col.units.forEach((unit,i)=>{
        const rows=unit.ids.flatMap(id=>(neighbor.get(id)||[]).filter(other=>reverse?locations.get(other).column>col.globalIndex:locations.get(other).column<col.globalIndex).map(other=>locations.get(other).row));
        scores.set(unit.key,rows.length?rows.reduce((a,b)=>a+b,0)/rows.length:i);
      });
      col.units.sort((a,b)=>scores.get(a.key)-scores.get(b.key)||compare(a.key,b.key));
      col.units.forEach((unit,i)=>unit.ids.forEach(id=>locations.set(id,{column:col.globalIndex,row:i})));
    }
  }
  for(let pass=0;pass<4;pass++){sweep(false);sweep(true);}
  // Start at the busiest call-chain column, then align its neighbors outward.
  // A shared row grid (including selection enlargement) makes uncomplicated
  // entry→controller→service→mapper chains exactly horizontal. Barycenters
  // order branches; the nearest free row prevents same-column overlap.
  const flowNeighbor=new Map([...unitById.values()].map(unit=>[unit.key,new Set()]));
  for(const edge of facts)if(['handled_by','calls','registers'].includes(edge.kind)&&edge.certainty==='certain'){
    const a=unitById.get(edge.from),b=unitById.get(edge.to);if(a&&b&&a!==b){flowNeighbor.get(a.key).add(b);flowNeighbor.get(b.key).add(a);}
  }
  const rows=new Map(),activeColumns=allColumns.filter(col=>col.units.length);
  const callColumns=activeColumns.filter(col=>col.units.some(unit=>['entry','task','method'].includes(nodes[unit.displayId].type)));
  const anchor=(callColumns.length?callColumns:activeColumns).reduce((best,col)=>!best||col.units.length>best.units.length?col:best,null);
  if(anchor){
    anchor.units.forEach((unit,i)=>rows.set(unit.key,i));
    function align(col){
      const targets=col.units.map((unit,i)=>{
        let adjacent=[...(flowNeighbor.get(unit.key)||[])].filter(other=>rows.has(other.key)).map(other=>rows.get(other.key));
        if(!adjacent.length)adjacent=unit.ids.flatMap(id=>(neighbor.get(id)||[]).map(other=>unitById.get(other))).filter(other=>other&&other!==unit&&rows.has(other.key)).map(other=>rows.get(other.key));
        return {unit,index:i,known:adjacent.length>0,row:adjacent.length?adjacent.reduce((a,b)=>a+b,0)/adjacent.length:i};
      });
      const occupied=new Set();
      targets.sort((a,b)=>Number(b.known)-Number(a.known)||a.row-b.row||a.index-b.index);
      for(const target of targets){
        let row=Math.max(0,Math.round(target.row)),distance=0;
        while(occupied.has(row)){distance++;const lower=Math.round(target.row)-distance,upper=Math.round(target.row)+distance;row=lower>=0&&!occupied.has(lower)?lower:upper;}
        occupied.add(row);rows.set(target.unit.key,row);
      }
      col.units.sort((a,b)=>rows.get(a.key)-rows.get(b.key)||compare(a.key,b.key));
    }
    const at=allColumns.indexOf(anchor);
    for(let i=at-1;i>=0;i--)align(allColumns[i]);
    for(let i=at+1;i<allColumns.length;i++)align(allColumns[i]);
  }
  let width=0;
  for(const lane of lanes){
    lane.x=width;
    if(lane.collapsed){lane.width=44;lane.subcolumns.forEach(col=>{col.x=lane.x+padding;col.width=0;});}
    else{
      let x=lane.x+padding;
      lane.subcolumns.filter(col=>!col.placeholder).forEach(col=>{col.x=x;x+=nodeWidth+channel;});
      lane.width=Math.max(nodeWidth+2*padding,x-lane.x-padding);
      // More-level expansion lives in the last layer's small header, not in a
      // fourth phantom column which would undo the compact three-layer design.
      lane.subcolumns.filter(col=>col.placeholder).forEach(col=>{col.x=lane.x+lane.width-padding-nodeWidth/2;});
    }
    const more=lane.subcolumns.find(col=>col.key==='morelevels');
    if(more)lane.moreLevelsPoint={x:more.x,y:24};
    width+=lane.width+laneGap;
  }
  width=Math.max(1,width-laneGap);
  const positions=Object.create(null),groups=[],top=12;
  let bottom=top+nodeHeight;
  for(const lane of lanes)for(const col of lane.subcolumns){
    for(const unit of col.units){
      const id=unit.displayId,current=aliases[selected]===id,extra=current?selectedExtra:0,row=rows.get(unit.key)||0;
      const p={id,memberIds:[...unit.ids],x:col.x-extra/2,y:top+row*rowPitch-extra/2,width:nodeWidth+extra,height:nodeHeight+extra,label:layeredLabel(nodes[id].label||id,nodes[id].type,nodeWidth+extra-20,!!unit.group,nodeWidth+extra-(current?35:40)),lane:lane.index,subcolumn:col.index,column:col.index,layer:unit.layer,depth:unit.layer,group:unit.group,row};
      if(lane.index===0)p.documentRoles=[nodes[id].type,...(dependencyColumns&&dependencyUp.has(id)?['dependency-up']:[]),...(dependencyColumns&&dependencyDown.has(id)?['dependency-down']:[]),...(relatedSet.has(id)?['related']:[])];
      positions[id]=p;bottom=Math.max(bottom,p.y+p.height);
      if(unit.group)groups.push({id:unit.group,displayId:id,merged:true,ids:[...unit.ids],interfaceIds:[...unit.interfaces],implementationIds:[...unit.implementations],x:p.x,y:p.y,width:p.width,height:p.height,lane:lane.index,subcolumn:col.index,layer:unit.layer});
    }
    col.ids=col.units.map(unit=>unit.displayId);col.displayCount=col.ids.length;
    // Internal units are not a second graph API.
    delete col.units;
  }
  lanes.forEach(lane=>{lane.ids=lane.subcolumns.flatMap(col=>col.ids);lane.displayCount=lane.ids.length;delete lane.allIds;});
  const visibleColumns=allColumns.filter(col=>col.ids.length).sort((a,b)=>a.x-b.x),columnFor=id=>lanes[positions[id].lane].subcolumns[positions[id].subcolumn];
  const records=[...facts.map((edge,index)=>({edge,index,related:false})).filter(({edge})=>options.hideCallDependencies!==true||edge.kind!=='function_depends_on'),...(options.functionDataEdges||[]).map(edge=>({edge,index:'data:'+edge.dataFlowIndex,related:false})),...presentation.map((edge,index)=>({edge,index:'related:'+index,related:true}))];
  const edges=[];let rail=0;
  for(const {edge,index,related:isRelated} of records){
    // T22: read arrows describe data moving table→method. Original edge/index
    // remain untouched for scopes, provenance and route traversal.
    const accessOperation=edge.kind==='accesses'?edge.operation:null;
    const displayFrom=aliases[accessOperation==='read'?edge.to:edge.from],displayTo=aliases[accessOperation==='read'?edge.from:edge.to];
    const a=positions[displayFrom],b=positions[displayTo];if(!a||!b)continue;
    const cycle=!isRelated&&cycles.has(index),inline=edge.kind==='implemented_by'&&!!a.group&&a.group===b.group;
    const sameLane=a.lane===b.lane,back=cycle||(sameLane&&a.lane===2&&!inline&&b.layer<=a.layer);
    let points,markerSide=isRelated||inline?'none':'end';
    if(inline){
      points=[{x:a.x+a.width/2,y:a.y+a.height/2}];
    }else if(a.lane===b.lane&&a.subcolumn===b.subcolumn){
      const self=a.id===b.id,ca=columnFor(a.id),side=ca.x+ca.width+8;
      const first={x:a.x+a.width,y:a.y+a.height/2-(self?10:0)},last={x:b.x+b.width,y:b.y+b.height/2+(self?10:0)};
      points=[first,{x:side,y:first.y},{x:side,y:last.y},last];
    }else{
      const left=a.x<b.x?a:b,right=left===a?b:a,lc=columnFor(left.id),rc=columnFor(right.id);
      if(left!==a&&!isRelated)markerSide='start';
      const dataEdge=edge.kind==='function_data_flow',port=dataEdge?(edge.from===center?11:-11):0;
      const first={x:left.x+left.width,y:left.y+left.height/2+port},last={x:right.x,y:right.y+right.height/2+port};
      const between=visibleColumns.some(col=>col.x>lc.x&&col.x<rc.x);
      if(between){
        const lx=lc.x+lc.width+8,rx=rc.x-8,ty=2+(rail++%2)*2;
        points=[first,{x:lx,y:first.y},{x:lx,y:ty},{x:rx,y:ty},{x:rx,y:last.y},last];
      }else{
        const offset=((rail++%3)-1)*3,middle=Math.max(first.x+1,Math.min(last.x-1,(first.x+last.x)/2+offset));
        points=[first,{x:middle,y:first.y},{x:middle,y:last.y},last];
      }
    }
    points=points.filter((p,i)=>!i||p.x!==points[i-1].x||p.y!==points[i-1].y);
    points=points.filter((p,i,a)=>!i||i===a.length-1||!((a[i-1].x===p.x&&p.x===a[i+1].x)||(a[i-1].y===p.y&&p.y===a[i+1].y)));
    if(points.length===1)points.push({...points[0]});
    let longest=-1,labelPoint={...points[0]};
    for(let i=1;i<points.length;i++){
      const p=points[i-1],q=points[i],length=Math.hypot(q.x-p.x,q.y-p.y);
      if(length>longest){longest=length;labelPoint={x:(p.x+q.x)/2,y:(p.y+q.y)/2};}
    }
    if(edge.kind==='function_data_flow'&&a.x!==b.x){const dep=a.id===center?b:a,other=dep===a?b:a,left=dep.x<other.x;labelPoint={x:left?dep.x+dep.width+88:dep.x-88,y:dep.y+dep.height/2+(edge.from===center?11:-11)};}
    if(edge.kind==='accesses'&&!['read','write'].includes(accessOperation))markerSide='none';
    const startPoint=points[0],endPoint=points[points.length-1],markerPoint=markerSide==='start'?startPoint:markerSide==='end'?endPoint:null;
    edges.push({...edge,index,from:edge.from,to:edge.to,displayFrom,displayTo,accessOperation,d:inline?'':layeredRounded(points),points:inline?[]:points,start:startPoint,end:endPoint,labelPoint,labelPosition:labelPoint,label:own(edge,'label')?edge.label:labelPoint,labelText:edge.labelText||(typeof edge.label==='string'?edge.label:undefined),markerPoint,markerSide,markerAt:markerSide,sameLane,cycle,return:back,backEdge:back,inline,pairEdge:inline,group:inline?a.group:null,related:isRelated,directed:!isRelated});
  }
  const height=Math.ceil(bottom+20);
  lanes.forEach(lane=>{lane.height=height;});
  return {width,height,headerHeight:58,aliases,positions,ids:lanes.flatMap(lane=>lane.ids),lanes,edges,groups,pairs:groups,hiddenLevels,hiddenIds,hiddenByDepth:hiddenIds,related,spacing:{padding,channel,laneGap,gapY:gap,pairGap,rowPitch},maxCodeLayers:cap===Infinity?null:cap};
}
'''
