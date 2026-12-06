"""T48c page-only selected coverage and a geometry-stable test overlay.

The immutable route/index facts and ordinary business layout remain unchanged.
"""

SELECTION_COVERAGE_JS = r'''
function t48cCoverage(graph, subject, selected=subject) {
  // T48d: inspection and an independent page use exactly the same policy.
  // Keep the canonical coverage, sets and classifiers by reference; never
  // reverse-infer tests from downstream shared nodes or the enclosing page.
  const id=selected||subject;
  return {...t46gCoverageContext(graph,id),id};
}
function t48cScope(graph,subject,id,scope) {
  const coverage=t48cCoverage(graph,subject,id).coverage;
  const ids=[...new Set([...scope.ids.filter(x=>graph.nodes[x]?.type!=='test'),...coverage.direct,...coverage.indirect])].sort(t28Compare);
  return {...scope,coverage,ids,byType:{...scope.byType,test:ids.filter(x=>graph.nodes[x]?.type==='test')}};
}
function t48cCoverageForScope(policy,scope) {
  // Depth limits business geometry, not the selected node's canonical tests.
  // The list receives the same full test IDs after its business-depth filter.
  return policy;
}
function t48cCoverageLabel(policy) {
  const d=policy.coverage.direct.length,i=policy.coverage.indirect.length;
  return !policy.testSubject&&!d?'无直接测试 · 间接 '+i:'直接 '+d+' · 间接 '+i;
}
// Visibility-grid A*: only new coverage lines are routed. All business geometry
// (including its existing polyline tracks) is copied verbatim from the frame.
function t48cCoverageRoute(start,end,boxes,ordinal=0) {
  const left=end[0],right=start[0];if(left>=right)return null;
  const sx=right-4,tx=left+4;if(sx<tx)return null;
  const xs=[...new Set([tx,sx,...boxes.flatMap(b=>[b.x-4,b.x+b.width+4])].filter(x=>x>=tx&&x<=sx))].sort((a,b)=>a-b);
  const ys=[...new Set([start[1],end[1],...boxes.flatMap(b=>[b.y-4-(ordinal%3)*0.4,b.y+b.height+4+(ordinal%3)*0.4])])].sort((a,b)=>a-b);
  const nx=xs.length,key=(x,y)=>y*nx+x,at=k=>[xs[k%nx],ys[Math.floor(k/nx)]];
  const clear=(p,q)=>!boxes.some(b=>p[0]===q[0]?p[0]>b.x&&p[0]<b.x+b.width&&Math.max(p[1],q[1])>b.y&&Math.min(p[1],q[1])<b.y+b.height:p[1]>b.y&&p[1]<b.y+b.height&&Math.max(p[0],q[0])>b.x&&Math.min(p[0],q[0])<b.x+b.width);
  const from=key(xs.indexOf(sx),ys.indexOf(start[1])),to=key(xs.indexOf(tx),ys.indexOf(end[1]));
  const heap=[],push=v=>{heap.push(v);let i=heap.length-1;while(i){const p=(i-1)>>1;if(heap[p][0]<=v[0])break;heap[i]=heap[p];i=p;}heap[i]=v;},pop=()=>{const first=heap[0],last=heap.pop();if(heap.length){let i=0;while(i*2+1<heap.length){let c=i*2+1;if(c+1<heap.length&&heap[c+1][0]<heap[c][0])c++;if(heap[c][0]>=last[0])break;heap[i]=heap[c];i=c;}heap[i]=last;}return first;};
  const distance=new Map([[from*2,0]]),previous=new Map();push([0,from*2]);let finish=null;
  while(heap.length){const [,state]=pop(),node=Math.floor(state/2),axis=state%2,cost=distance.get(state),p=at(node);if(node===to){finish=state;break;}
    const x=node%nx,y=Math.floor(node/nx);
    for(const [xx,yy,nextAxis] of [[x-1,y,0],[x+1,y,0],[x,y-1,1],[x,y+1,1]]){
      if(xx<0||xx>=nx||yy<0||yy>=ys.length)continue;const next=key(xx,yy),q=at(next);if(!clear(p,q))continue;
      const ns=next*2+nextAxis,nc=cost+Math.abs(p[0]-q[0])+Math.abs(p[1]-q[1])+(axis===nextAxis?0:12);
      if(nc>=(distance.get(ns)??Infinity))continue;distance.set(ns,nc);previous.set(ns,state);push([nc+Math.abs(q[0]-tx)+Math.abs(q[1]-end[1]),ns]);
    }
  }
  if(finish==null)return null;
  const route=[];for(let state=finish;state!=null;state=previous.get(state))route.push(at(Math.floor(state/2)));route.reverse();
  const points=[start,...route,end],clean=[];for(const p of points){const a=clean.at(-2),b=clean.at(-1);if(b&&b[0]===p[0]&&b[1]===p[1])continue;if(a&&b&&(a[0]===b[0]&&b[0]===p[0]||a[1]===b[1]&&b[1]===p[1]))clean.pop();clean.push(p);}return clean;
}
function t48cProjectTests(graph,frame,policy,options={}) {
  const alias=id=>frame.aliases[id]||id,geometry=frame.geometry,nodeH=geometry.nodeH||44,pitch=geometry.rowPitch||56;
  const orderedDirect=t48DirectTests(graph,policy.coverage.direct,true),shownDirect=t48DirectTests(graph,orderedDirect,!!options.expanded);
  const tests=policy.testSubject?(options.indirect?[...policy.tests]:[policy.id]):[...shownDirect,...(options.indirect?policy.coverage.indirect:[])];
  if((policy.testSubject||policy.selectedTest)&&!tests.includes(policy.id))tests.unshift(policy.id);
  const shownTests=[...new Set(tests)],shownSet=new Set(shownTests),nodes=frame.nodes.filter(n=>n.lane!=='test').map(n=>({...n}));
  const positions=Object.fromEntries(Object.entries(frame.positions).filter(([,p])=>p.lane!=='test').map(([id,p])=>[id,{...p}]));
  const lanes=frame.lanes.filter(l=>l.key!=='test').map(l=>({...l,ids:[...(l.ids||[])],layers:(l.layers||[]).map(x=>({...x}))}));
  const columns=frame.columns.filter(c=>c.lane!==5).map(c=>({...c,ids:[...c.ids]}));
  const edges=frame.edges.filter(e=>graph.edges[e.index]?.kind!=='exercises').map(e=>({...e,points:e.points.map(p=>[...p])}));
  const previous=frame.lanes.find(l=>l.key==='test');let x=previous?.x??Math.max(0,...lanes.map(l=>l.x+l.w));
  const collapsed=!shownTests.length&&!options.indirect,width=collapsed?(geometry.stripW||44):Math.max(220,geometry.colStep||172,previous&&!previous.collapsed?previous.w:0),nodeW=Math.min(geometry.nodeMaxW||220,width-20);
  // Keep data between code and tests, and configuration permanently last.
  const hiddenStripW=!policy.testSubject&&!options.indirect&&shownDirect.length&&policy.coverage.indirect.length?(geometry.stripW||44):0;
  const oldRight=x+(previous?.w||geometry.stripW||44);if(!collapsed)x+=32;
  const shift=x+width+hiddenStripW-oldRight,config=lanes.find(l=>l.key==='config');
  if(config){config.x+=shift;for(const n of nodes)if(n.lane==='config')n.x+=shift;for(const p of Object.values(positions))if(p.lane==='config')p.x+=shift;for(const c of columns)if(c.lane===4){c.left+=shift;c.x+=shift;}}
  const tailX=Math.max(x+width+hiddenStripW,...lanes.map(l=>l.x+l.w));
  const lane={...(previous||{}),key:'test',name:'测试',index:5,x,w:width,width,count:policy.tests.size,total:policy.tests.size,empty:!policy.tests.size,collapsed,collapsible:!!options.indirect||!!policy.coverage.indirect.length,countText:t48cCoverageLabel(policy),ids:[],layers:[],displayCount:shownTests.length,hiddenCount:Math.max(0,policy.tests.size-shownTests.length),stripWidth:geometry.stripW||44};lanes.push(lane);lanes.sort((a,b)=>['doc','entry','code','data','test','config'].indexOf(a.key)-['doc','entry','code','data','test','config'].indexOf(b.key));
  const column=columns.length?Math.max(...columns.map(c=>c.index))+1:0;
  if(!collapsed)columns.push({index:column,lane:5,layer:null,left:x,width,nodeWidth:nodeW,x:x+(width-nodeW)/2,ids:shownTests});
  shownTests.forEach((id,row)=>{
    const raw=graph.nodes[id],full=String(raw.label||id),hash=full.lastIndexOf('#'),px=x+(width-nodeW)/2,py=(geometry.firstRowY||58)+(frame.firstRowOffset||0)+row*pitch;
    const p={id,x:px,y:py,width:nodeW,height:nodeH,memberIds:[id],lane:'test',laneIndex:5,row,layer:null,column};positions[id]=p;
    nodes.push({id,members:[id],type:'test',lane:'test',x:px,y:py,w:nodeW,row,column,sub:hash>0?full.slice(0,hash):'测试',main:hash>0?full.slice(hash):full,title:full});lane.ids.push(id);
  });
  const oldColumns=new Map();columns.sort((a,b)=>a.left-b.left).forEach((c,index)=>{oldColumns.set(c.index,index);c.index=index;});
  for(const n of nodes)if(oldColumns.has(n.column))n.column=oldColumns.get(n.column);
  for(const p of Object.values(positions))if(oldColumns.has(p.column))p.column=oldColumns.get(p.column);
  const anchors=[],issues=[],selected=alias(options.selected||policy.id),boxes=()=>Object.values(positions).map(p=>{const grow=p.id===selected?(geometry.curGrow||12)/2:0;return {...p,x:p.x-grow,y:p.y-grow,width:p.width+2*grow,height:p.height+2*grow};});
  const code=lanes.find(l=>l.key==='code');
  const anchorFor=id=>{
    if(!code)return null;const logical=frame.logicalLayers?.[alias(id)],rank=logical?.layer??0;
    let layer=rank<0?code.layers?.[0]:code.layers?.at(-1);if(!layer?.more&&!code.collapsed)return null;
    const key='t48c-more-code-'+(rank<0?'up':'down'),existing=positions[key];if(existing)return existing;
    const more=(options.moreAnchors||[]).find(a=>a.layer===layer?.layer)||{},p={id:key,lane:'code',laneIndex:2,x:more.x??(layer?.x??code.x)+40,y:more.y??38,width:more.width??100,height:more.height??14,row:-1,layer:rank,more:true,rawTargets:[id]};
    positions[key]=p;anchors.push(p);return p;
  };
  const targets=new Set(),pending=[],coverageChannels=[];
  graph.edges.forEach((e,index)=>{
    const kind=policy.kind(e);if(!kind||!shownSet.has(e.from))return;
    const from=alias(e.from),target=alias(e.to),a=positions[from],b=positions[target]||anchorFor(target);if(!a||!b)return;
    pending.push({e,index,kind,from,a,b});
  });
  const channelGroups=new Map();for(const item of pending){const key=item.b.id+'|'+item.kind;if(!channelGroups.has(key))channelGroups.set(key,[]);channelGroups.get(key).push(item);}
  const compact=points=>{const out=[];for(const p of points){const a=out.at(-2),b=out.at(-1);if(b&&b[0]===p[0]&&b[1]===p[1])continue;if(a&&b&&(a[0]===b[0]&&b[0]===p[0]||a[1]===b[1]&&b[1]===p[1]))out.pop();out.push(p);}return out;};
  for(const [key,items] of channelGroups){
    const b=items[0].b,targetGrow=b.id===selected?(geometry.curGrow||12)/2:0,end=[b.x+b.width+targetGrow,b.y+b.height/2];
    const busX=Math.min(...items.map(i=>i.a.x-(i.from===selected?(geometry.curGrow||12)/2:0)))-16;
    const clearance=4; // Preserve the narrow continuation/selected-outline corridor.
    const obstacles=boxes().filter(p=>!p.more).map(p=>p.id===b.id||(p.x<=b.x&&p.y<=b.y&&p.x+p.width>=b.x+b.width&&p.y+p.height>=b.y+b.height)?p:{...p,x:p.x-clearance,y:p.y-clearance,width:p.width+2*clearance,height:p.height+2*clearance});
    // Header controls are obstacles too; lane background bands are not cards.
    for(const l of lanes)if(!l.collapsed)obstacles.push({x:l.x+4,y:6,width:l.w-8,height:30});else{obstacles.push({x:l.x+4,y:8,width:l.w-8,height:112},{x:l.x,y:236,width:l.w,height:36});}
    let trunk=t48cCoverageRoute([busX,end[1]],end,obstacles,0);
    if(trunk){while(trunk.length>1&&trunk[1][0]===busX)trunk.shift();coverageChannels.push({key,target:b.id,busX,join:trunk[0],tests:items.map(i=>i.from)});}
    for(const {e,index,kind,from,a} of items){
      if(!trunk){issues.push({index,from,to:b.id,reason:'No selected coverage route'});continue;}
      const sourceGrow=from===selected?(geometry.curGrow||12)/2:0,start=[a.x-sourceGrow,a.y+a.height/2],points=compact([start,[busX,start[1]],...trunk]);
      targets.add(e.to);edges.push({...e,id:index,index,rawFrom:e.from,rawTo:e.to,from,to:b.id,displayFrom:from,displayTo:b.id,points,coverKind:kind,coverageAnchor:b.more?b.id:null});
    }
  }
  // Configuration endpoints move right of tests. Reroute those original facts
  // through the actual card/control gaps; never extend a straight line through tests.
  for(const edge of edges){const a=positions[alias(edge.from)],b=positions[alias(edge.to)];if(!a||b?.lane!=='config')continue;
    const growA=a.id===selected?(geometry.curGrow||12)/2:0,growB=b.id===selected?(geometry.curGrow||12)/2:0;
    const oldA=frame.positions[alias(edge.from)],oldB=frame.positions[alias(edge.to)],port=(old,point,p)=>old&&point?Math.max(4,Math.min(p.height-4,point[1]-old.y)):p.height/2;
    const start=[a.x+a.width+growA,a.y+port(oldA,edge.points[0],a)],end=[b.x-growB,b.y+port(oldB,edge.points.at(-1),b)];
    const obstacles=boxes().filter(p=>!p.more);for(const l of lanes)if(l.collapsed)obstacles.push({x:l.x+4,y:8,width:l.w-8,height:112},{x:l.x,y:236,width:l.w,height:36});else obstacles.push({x:l.x+4,y:6,width:l.w-8,height:30});
    const reverse=t48cCoverageRoute(end,start,obstacles,0);if(reverse)edge.points=reverse.reverse();else issues.push({index:edge.index,from:edge.from,to:edge.to,reason:'No configuration route'});
  }
  const indirectTestStrip=!policy.testSubject&&!options.indirect&&shownDirect.length&&policy.coverage.indirect.length?{index:6,key:'test',collapsed:true,count:policy.coverage.indirect.length,x:x+width,w:geometry.stripW||44}:null;
  const contentHeight=Math.max(frame.contentHeight||0,...nodes.map(n=>n.y+nodeH+40));
  return {...frame,nodes,positions,lanes,columns,edges,ids:nodes.map(n=>n.id),width:Math.max(frame.width,tailX+16,x+width+(indirectTestStrip?.w||0)+16),height:Math.max(frame.height,contentHeight,options.availableHeight||0),contentHeight,indirectTestStrip,
    indirectExpanded:!!options.indirect,coverageAnchors:anchors,coverageChannels,coverageRoutingIssues:issues,coverageSubject:policy.id,selectedCoverage:policy.coverage,testIds:shownTests,coverageTargetIds:[...targets],orderedDirect,shownDirect,hiddenDirectCount:orderedDirect.length-shownDirect.length};
}
'''
