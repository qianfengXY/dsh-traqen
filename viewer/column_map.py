"""T19 presentation-only column map; no relationship or selection-scope facts.

Append COLUMN_CSS after LINKED_CSS and COLUMN_JS after LINKED_JS, then have the
integrator alias t17Paint to t19Paint. Existing event data attributes are retained.
``columnLayout(graph, ids, options={})`` is DOM-free and deterministic. It returns
``{width,height,headerHeight,nodeHeight,lanes,positions,edges,ids}``; height is the
SVG body height (the sticky HTML header adds headerHeight). Positions are keyed
by node ID, lanes include x/width/count/ids/empty/collapsed, and edge records carry
original index, SVG d, start/end/control1/control2 and sameLane. Inputs are never
mutated. The caller, not geometry, owns the 150-node presentation cap.
"""

COLUMN_CSS = r'''
/* Header and SVG share a width but only the HTML header is vertically sticky. */
.t17-map-scroll{height:auto;min-height:0;max-height:min(680px,calc(100vh - 310px));scrollbar-width:thin;scroll-padding-top:42px}
.t17-map svg{min-width:0;max-width:none;overflow:visible}
.t19-column-canvas{position:relative;max-width:none}
.t19-column-heads{display:flex;height:38px;position:sticky;top:0;z-index:3;background:var(--tq-page);box-shadow:0 1px 0 var(--tq-line)}
.t19-column-head{box-sizing:border-box;flex-shrink:0;padding:3px 7px;border-right:1px solid var(--tq-line2);overflow:hidden;display:flex;flex-direction:column;justify-content:center;align-items:flex-start;line-height:14px}
.t19-column-head.alt{background:var(--tq-card)}
.t19-column-head.empty .t19-lane-title-line{flex-direction:column;align-items:flex-start;gap:0}
.t19-lane-title-line{display:flex;align-items:center;gap:4px;white-space:nowrap;max-width:100%}
.t19-lane-title-line strong{font-size:11px;color:var(--tq-ink)}
.t19-lane-count{font-size:9px;color:var(--tq-muted)}
.t19-column-head button{font:inherit;font-size:9px;line-height:12px;padding:0;border:0;background:transparent;color:var(--tq-link);white-space:nowrap;cursor:pointer;border-radius:2px;max-width:100%}
.t19-column-head button:focus-visible{outline:2px solid var(--tq-link);outline-offset:1px}
.t19-empty-label{font-size:10px;fill:var(--tq-faint)}
.t19-direction{font-size:9px;fill:var(--tq-muted)}
.t19-column-canvas .t17-station text{font-size:11px}
.t19-column-canvas .t17-station .node-caption{font-size:9px}
.t19-column-canvas .t17-station .t17-arrival{font-size:8.5px;paint-order:stroke;stroke:#fff;stroke-width:2px;fill:var(--tq-down-ink)}
.t19-column-canvas .t17-edge{stroke-linejoin:round;stroke-linecap:round}
@media(max-width:1000px){.t17-map-scroll{height:auto;min-height:0;max-height:47vh}.t19-column-heads{top:0}}
'''

COLUMN_JS = r'''
  const T19_COLUMN_LANES = [['文档',['function','section']],['接口',['entry','task']],['代码',['method']],['数据',['table']],['配置',['config']],['测试',['test']]];
  // Deliberately independent of browser fonts, locale, canvas APIs and DOM size.
  function columnTextWidth(text) {
    // Reserve room for the selected node's heavier font, not just normal text.
    return 1.12*Array.from(String(text)).reduce((sum,ch)=>sum+(/[\u2e80-\uffef]/u.test(ch)?11:/[MW@#%]/.test(ch)?8:/[A-Z]/.test(ch)?6.8:/[il .,:;!|']/u.test(ch)?3.1:5.8),0);
  }
  function columnMiddle(text,width) {
    const chars=Array.from(String(text));
    if(columnTextWidth(text)<=width)return String(text);
    let left=Math.ceil(chars.length/2),right=Math.floor(chars.length/2);
    while(left+right>0&&columnTextWidth(chars.slice(0,left).join('')+'…'+(right?chars.slice(-right).join(''):''))>width){
      if(left>right)left--;else right--;
    }
    return chars.slice(0,left).join('')+'…'+(right?chars.slice(-right).join(''):'');
  }
  function columnSplit(label,type) {
    const text=String(label),hash=text.lastIndexOf('#');
    if(type==='method'&&hash>0)return [text.slice(0,hash),text.slice(hash)];
    const points=[];
    for(let i=1;i<text.length-1;i++)if(/[\s/._:-]/.test(text[i]))points.push(i+(text[i]===' '?1:0));
    if(!points.length)return [text];
    const split=points.reduce((best,i)=>Math.max(columnTextWidth(text.slice(0,i)),columnTextWidth(text.slice(i)))<Math.max(columnTextWidth(text.slice(0,best)),columnTextWidth(text.slice(best)))?i:best,points[0]);
    return [text.slice(0,split),text.slice(split)];
  }
  function columnLabel(label,type,width) {
    const full=String(label),parts=columnTextWidth(full)<=width?[full]:columnSplit(full,type);
    const lines=parts.map(part=>columnMiddle(part,width));
    return {full,lines,truncated:lines.some((line,i)=>line!==parts[i])};
  }
  function columnEdgeName(edge) {
    if(edge.kind==='accesses')return edge.write?'写入'+(edge.read?' / 读取':''):'读取';
    return ({function_entry:'文档描述 · 接口',binds_entry:'文档描述',binds_method:'文档绑定方法',binds_table:'文档绑定表',document_function:'章节描述功能',handled_by:'处理',calls:'调用',implemented_by:'实现',registers:'注册回调',reads_config:'读取配置',exercises:'测试覆盖'})[edge.kind]||edge.kind;
  }
  // Only internal SVG IDs are accepted; this is a local fragment, not a resource.
  function columnMarkerReference(id) {
    if(!/^t19-arrow-\d+$/.test(id))throw Error('Invalid local arrow marker');
    return ['url','(#',id,')'].join('');
  }
  function columnEdgePath(a,b,lane) {
    const sameLane=a.lane===b.lane;
    let start,end,control1,control2;
    if(sameLane){
      const self=a.id===b.id,rail=lane.x+lane.width-4;
      start={x:a.x+a.width,y:a.y+a.height/2-(self?8:0)};
      end={x:b.x+b.width,y:b.y+b.height/2+(self?8:0)};
      control1={x:rail,y:start.y-(self?12:0)};
      control2={x:rail,y:end.y+(self?12:0)};
    }else{
      const right=b.x>a.x,sign=right?1:-1;
      start={x:a.x+(right?a.width:0),y:a.y+a.height/2};
      end={x:b.x+(right?0:b.width),y:b.y+b.height/2};
      const bend=Math.max(20,Math.abs(end.x-start.x)/2);
      control1={x:start.x+sign*bend,y:start.y};
      control2={x:end.x-sign*bend,y:end.y};
    }
    const point=p=>p.x+','+p.y;
    return {d:'M'+point(start)+' C'+point(control1)+' '+point(control2)+' '+point(end),start,end,control1,control2,sameLane};
  }
  function columnLayout(graph, ids, options={}) {
    const specs=options.lanes||T19_COLUMN_LANES,nodes=graph.nodes||{},up=options.up||{},down=options.down||{};
    const center=options.center,available=Math.max(1,Math.floor(Number(options.available)||1130));
    const nodeHeight=44,step=52,padding=8,gutter=26,headerHeight=38;
    const order=(a,b)=>a<b?-1:a>b?1:0;
    const rank=id=>id===center?0:up[id]!=null?-up[id]:down[id]!=null?down[id]:999999;
    const knownTypes=new Set(specs.flatMap(lane=>lane[1]));
    const inputIds=[...new Set(ids)].filter(id=>nodes[id]&&knownTypes.has(nodes[id].type));
    const unique=inputIds.filter(id=>!(options.collapsedTests&&nodes[id].type==='test'));
    const suppliedTests=options.testCount==null?inputIds.filter(id=>nodes[id].type==='test').length:options.testCount;
    const lanes=specs.map(([name,types],index)=>{
      const laneIds=unique.filter(id=>types.includes(nodes[id].type)).sort((a,b)=>rank(a)-rank(b)||order(a,b));
      const collapsed=index===5&&!!options.collapsedTests;
      const count=collapsed?Math.max(0,Number(suppliedTests)||0):laneIds.length;
      const min=laneIds.length?126:collapsed&&count?66:44;
      const wanted=laneIds.reduce((width,id)=>{
        const n=nodes[id],label=String(n.label||id),natural=columnTextWidth(label);
        const preferred=natural>220?Math.max(...columnSplit(label,n.type).map(columnTextWidth)):natural;
        return Math.max(width,Math.ceil(Math.min(280,preferred))+2*padding+gutter+18);
      },min);
      return {index,name,types:[...types],ids:laneIds,count,empty:count===0,collapsed,min,wanted,width:wanted,gutter};
    });
    const minimum=lanes.reduce((sum,lane)=>sum+lane.min,0),wanted=lanes.reduce((sum,lane)=>sum+lane.wanted,0);
    if(wanted>available&&wanted>minimum){
      const budget=Math.max(minimum,available)-minimum,extra=wanted-minimum;
      lanes.forEach(lane=>{lane.width=lane.min+Math.floor((lane.wanted-lane.min)*budget/extra);});
      let remainder=Math.max(minimum,available)-lanes.reduce((sum,lane)=>sum+lane.width,0);
      for(const lane of lanes)if(remainder>0&&lane.width<lane.wanted){lane.width++;remainder--;}
    }
    const positions=Object.create(null);let width=0,maxRows=0;
    lanes.forEach(lane=>{
      lane.x=width;width+=lane.width;maxRows=Math.max(maxRows,lane.ids.length);
      lane.ids.forEach((id,row)=>{
        const n=nodes[id],nodeWidth=lane.width-2*padding-gutter;
        positions[id]={id,lane:lane.index,x:lane.x+padding,y:10+row*step,width:nodeWidth,height:nodeHeight,label:columnLabel(n.label||id,n.type,nodeWidth-18)};
      });
    });
    const height=maxRows?20+nodeHeight+(maxRows-1)*step:56;
    const edges=(graph.edges||[]).flatMap((edge,index)=>{
      const a=positions[edge.from],b=positions[edge.to];
      return a&&b?[{index,from:edge.from,to:edge.to,...columnEdgePath(a,b,lanes[a.lane])}]:[];
    });
    return {width,height,headerHeight,nodeHeight,lanes,positions,edges,ids:lanes.flatMap(lane=>lane.ids)};
  }
  function t19Paint(initial=false) {
    const id=t17Current,canvas=$('#t17-map-scroll');
    if(!id||!canvas||!t17Graph.views[id])return;
    const s=t17State(id),v=t17Graph.views[id],selected=s.selected||id;
    const path=routePath(t17Graph,id,selected),activeNodes=new Set(path.nodes),activeEdges=new Set(path.edges);
    const all=new Set([id,selected,...path.nodes,...v.ids,...s.extra]);
    const candidates=[...all].filter(x=>t17Graph.nodes[x]&&(s.tests||x===id||x===selected||t17Graph.nodes[x].type!=='test'));
    const shown=candidates.slice(0,150),collapsedTests=!s.tests&&t17Graph.nodes[id].type!=='test'&&!shown.some(x=>t17Graph.nodes[x].type==='test');
    const testCount=new Set([...(v.collapsedTestIds||[]),...Object.keys(v.up||{}),...Object.keys(v.down||{}),...all].filter(x=>t17Graph.nodes[x]?.type==='test')).size;
    // Scope is supplied by the integrator. Never substitute all nodes of a type.
    const scope=s.filter?selectionScope(t17Graph,selected):null;
    const highlight=new Set(s.filter?(scope.byType[s.filter]||[]):[]);
    // Narrow screens scroll a readable map instead of squeezing every label.
    const layout=columnLayout(t17Graph,shown,{lanes:t17Lanes,center:id,up:v.up,down:v.down,available:Math.max(960,canvas.clientWidth),collapsedTests,testCount});
    const old={x:canvas.scrollLeft,y:canvas.scrollTop};
    let headers='',bands='',nodes='',edges='',defs='';
    for(const lane of layout.lanes){
      const more=Object.keys({...v.up,...v.down}).filter(x=>!all.has(x)&&lane.types.includes(t17Graph.nodes[x]?.type)).length;
      const expand=lane.collapsed&&lane.count?lane.count:more;
      headers+='<div class="t19-column-head '+(lane.index%2?'alt ':'')+(lane.empty?'empty':'')+'" data-t19-lane="'+lane.index+'" style="width:'+lane.width+'px"><div class="t19-lane-title-line"><strong>'+escape(lane.name)+'</strong><span class="t19-lane-count">'+(lane.empty?'无':lane.count)+'</span></div>'+(expand?'<button type="button" data-t17-expand="'+lane.index+'" title="'+(lane.collapsed?'展开静态关联测试':'展开下一步关联')+'" aria-label="展开'+escape(lane.name)+'，'+expand+'个关联">+'+expand+' 展开</button>':'')+'</div>';
      bands+='<rect class="t17-lane-band '+(lane.index%2?'alt':'')+'" x="'+lane.x+'" y="0" width="'+lane.width+'" height="'+layout.height+'"/>';
      if(lane.empty||lane.collapsed)bands+='<text class="t19-empty-label" x="'+(lane.x+lane.width/2)+'" y="26" text-anchor="middle">'+(lane.empty?'无':'已折叠')+'</text>';
    }
    for(const geometry of layout.edges){
      const i=geometry.index,e=t17Graph.edges[i],color=t17Color(e);
      const dim=s.filter?![e.from,e.to].some(x=>highlight.has(x)):selected!==id&&path.nodes.length>0&&!activeEdges.has(i);
      const marker='t19-arrow-'+i;
      defs+='<marker id="'+marker+'" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" markerUnits="userSpaceOnUse" orient="auto"><path d="M0,1 L9,5 L0,9 Z" fill="'+color+'"/></marker>';
      edges+='<path data-t17-edge="'+i+'" class="t17-edge '+(activeEdges.has(i)?'active ':'')+(e.certainty!=='certain'?'ambiguous ':'')+(dim?'dim':'')+'" style="stroke:'+color+';stroke-dasharray:'+t17EdgeDash(e)+'" marker-end="'+columnMarkerReference(marker)+'" d="'+geometry.d+'"><title>'+escape(columnEdgeName(e)+(e.certainty!=='certain'?' · 歧义':''))+'</title></path>';
    }
    for(const x of layout.ids){
      const p=layout.positions[x],n=t17Graph.nodes[x];
      const dim=s.filter?!highlight.has(x)&&x!==selected&&x!==id:selected!==id&&path.nodes.length>0&&!activeNodes.has(x);
      const previous=t17Trail[t17Position-1]?.id===x;
      const directions=x===id?[]:[...(v.up[x]!=null?['上游']:[]),...(v.down[x]!=null?['下游']:[])];
      const caption=previous&&p.width<145?(x===id?'主体':directions.length===2?'上/下游':directions[0]||t17Names[n.type]):t17Names[n.type]+(x===id?' · 当前主体':directions.length?' · '+directions.join('/'):'');
      const lineY=p.label.lines.length===1?[18]:[14,26];
      nodes+='<g class="t17-station '+(x===id?'center ':'')+(x===selected?'selected ':'')+(dim?'dim':'')+'" transform="translate('+p.x+','+p.y+')" data-t17-node="'+escape(x)+'" role="button" tabindex="0" aria-label="'+escape(t17Names[n.type]+' '+n.label+(directions.length?' · '+directions.join('/') :''))+'"><title>'+escape(n.signature||n.label)+' · 单击选中，双击以它为中心</title><rect width="'+p.width+'" height="'+p.height+'" rx="5"/>'+p.label.lines.map((line,i)=>'<text x="9" y="'+lineY[i]+'">'+escape(line)+'</text>').join('')+'<text class="node-caption'+(directions.length?' t19-direction':'')+'" x="9" y="38">'+escape(caption)+'</text>'+(previous?'<text class="t17-arrival" x="'+(p.width-7)+'" y="38" text-anchor="end">来自这里</text>':'')+'</g>';
    }
    canvas.innerHTML='<div class="t19-column-canvas" style="width:'+layout.width+'px"><div class="t19-column-heads" role="group" aria-label="固定泳道标题">'+headers+'</div><svg width="'+layout.width+'" height="'+layout.height+'" aria-label="竖列关联线路图，箭头表示关系方向，节点标明主体的上下游"><defs>'+defs+'</defs>'+bands+edges+nodes+'</svg></div>';
    const counter=$('#t17-node-count');
    if(counter){counter.textContent=shown.length+' 节点 · '+(s.filter?t17Names[s.filter]+' 关联高亮':'全类型')+(candidates.length>150?' · 另 '+(candidates.length-150)+' 个因150上限省略':'');counter.title='显示最多150节点；主体、选中与选择路径优先。未显示类型：'+Object.entries(candidates.slice(150).reduce((counts,x)=>{const type=t17Names[t17Graph.nodes[x].type];counts[type]=(counts[type]||0)+1;return counts;},{})).map(([type,count])=>type+' '+count).join('、');}
    $$('[data-t17-filter]').forEach(button=>button.classList.toggle('active',button.dataset.t17Filter===s.filter));
    if(initial){
      const p=layout.positions[id];canvas.scrollLeft=p?Math.max(0,p.x-canvas.clientWidth/2+p.width/2):0;canvas.scrollTop=p?Math.max(0,p.y-canvas.clientHeight/2+layout.headerHeight):0;
      if(s.scroll){canvas.scrollLeft=s.scroll.x;canvas.scrollTop=s.scroll.y;}
    }else{canvas.scrollLeft=old.x;canvas.scrollTop=old.y;}
    canvas.onscroll=()=>{s.scroll={x:canvas.scrollLeft,y:canvas.scrollTop};};
  }
'''
