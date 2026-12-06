"""T23 compact six-lane canvas; route facts and navigation remain host-owned.

Inject LAYERED_CSS after COLUMN_CSS and LAYERED_JS after LAYERED_PURE_JS and
COLUMN_JS. EDGE_STYLE_PURE_JS is deliberately prepended here, so both package
and script-mode hosts get the same DOM-free edge classifier without host edits.
"""
if __package__:
    from .edge_style import EDGE_STYLE_PURE_JS
else:
    from edge_style import EDGE_STYLE_PURE_JS


LAYERED_CSS = r'''
.t17-map{height:clamp(600px,76vh,940px);width:100%;box-sizing:border-box;display:flex;flex-direction:column;min-width:0}
.t17-map>#t19-stats,.t17-map>.t17-map-tools{flex:none;min-width:0}
.t17-map-scroll{height:auto;flex:1;min-height:0;max-height:none;overflow:auto;scroll-padding-top:58px;background:white}
.t17-map-tools{display:none}
.t22-map-controls{display:block;margin:8px 0;font-size:12px;background:white;border-radius:10px;color:#52646b}
.t22-map-controls details{padding:8px 12px}.t22-map-controls summary{cursor:pointer}.t22-map-controls .t21-switches{border:0;margin:8px 0;padding:0}
.t20-layer-canvas{position:relative;max-width:none;margin:0;isolation:isolate}
.t20-layer-heads{position:sticky;top:0;z-index:4;height:58px;display:flex;align-items:stretch;background:white}
.t20-layer-head{box-sizing:border-box;flex-shrink:0;position:relative;border:0;border-radius:0;overflow:visible;background:var(--t23-pale)}
.t20-lane-title{position:absolute;top:8px;left:0;box-sizing:border-box;display:flex;align-items:center;justify-content:center;gap:6px;width:100%;height:26px;border-radius:16px;background:var(--t23-lane);color:var(--t23-ink);font-size:12px;font-weight:700;white-space:nowrap}
.t20-lane-title span{font-size:12px;font-weight:500;color:inherit}
.t20-lane-title button{position:absolute;right:5px;padding:0 4px;border:0;background:transparent;color:inherit;line-height:20px;font-size:12px}
.t20-layer-head.collapsed .t20-lane-title{left:9px;width:26px;height:auto;min-height:78px;padding:9px 4px;writing-mode:vertical-rl;gap:5px;line-height:18px;cursor:pointer}
.t20-layer-head.collapsed .t20-lane-title[aria-disabled="true"]{cursor:default}
.t20-layer-head.collapsed .t20-lane-title strong{font-size:12px;letter-spacing:1px}
.t20-subhead{position:absolute;top:36px;height:22px;display:flex;align-items:center;justify-content:flex-start;gap:5px;white-space:nowrap;overflow:hidden;color:var(--tq-ink);font-size:10px;box-sizing:border-box;padding:0 5px}
.t20-subhead>span{min-width:0;overflow:hidden;text-overflow:ellipsis}
.t20-subhead button{flex-shrink:0;font-size:10px;border:0;background:transparent;color:inherit;padding:0 3px;text-decoration:underline}
.t20-layer-canvas svg{display:block;min-width:0;max-width:none;font-family:Inter,system-ui,sans-serif;overflow:visible}
.t20-layer-canvas .t17-lane-band{stroke:none}
.t20-layer-canvas .t17-station{outline:none}
.t20-layer-canvas .t17-station rect{stroke-linejoin:round}
.t20-layer-canvas .t17-station text{fill:#264653;font-family:'JetBrains Mono',ui-monospace,monospace;font-size:12px}
.t20-layer-canvas .t17-station .t23-node-type{font-size:10px;fill:#65716f;font-weight:400}
.t20-layer-canvas .t17-station.selected rect{filter:drop-shadow(0 3px 3px #26465328)}
.t20-layer-canvas .t17-station:focus-visible rect{outline:2px solid #264653;outline-offset:3px}
.t20-layer-canvas .t17-station.t22-unrelated,.t20-layer-canvas .t17-station.dim,.t20-layer-canvas .t20-filter-dim{opacity:.5}
.t20-layer-canvas .t20-edge{fill:none;stroke-linejoin:round;stroke-linecap:round}
.t20-layer-canvas .t20-edge-label{font-size:10px;fill:#52646b;paint-order:stroke;stroke:white;stroke-width:4px;stroke-linejoin:round;visibility:hidden;pointer-events:none}
.t20-layer-canvas .t20-edge-label.t20-hot{visibility:visible}
.t20-layer-canvas .t23-hand{pointer-events:none;overflow:visible}
.t20-empty-label,.t20-related-note{font-size:11px;fill:#677575}
.t20-placeholder{cursor:pointer;outline:none}.t20-placeholder rect{fill:white;stroke:#b2bba1;stroke-width:1}
.t20-placeholder text{font-size:10px;fill:#52646b}.t20-placeholder:focus-visible rect{stroke:#264653;stroke-width:2}
.t20-map-explanation{display:none}
@media(max-width:720px){.t17-map-scroll{min-height:0;max-height:none}.t20-lane-title{font-size:11px}.t20-lane-title span{font-size:11px}}
'''


LAYERED_JS = EDGE_STYLE_PURE_JS + r'''
  const t20Memory=new Map();
  const t23LaneColors=['var(--tq-doc)','var(--tq-entry)','var(--tq-code)','var(--tq-data)','var(--tq-config)','var(--tq-test)'];
  const t23LaneInks=['#ffffff','#ffffff','var(--tq-ink)','var(--tq-ink)','#ffffff','var(--tq-ink)'];
  let t20HoverId=null,t20FocusId=null;
  function t20State(id) {
    if(!t20Memory.has(id))t20Memory.set(id,{collapsed:new Set(['test']),forced:new Set(),levels:3,related:false,scale:1,visited:false,layout:null});
    return t20Memory.get(id);
  }
  function t20Reset(id=t17Current) {if(id){t20Memory.delete(id);t20State(id);}t20HoverId=null;t20FocusId=null;}
  function t20MarkerReference(index) {
    if(typeof index==='string'&&/^data:[0-9]+$/.test(index))return ['url','(#t21-lane-arrow-',index.slice(5),')'].join('');
    if(!Number.isInteger(index)||index<0)throw Error('Invalid local layered arrow marker');
    return ['url','(#t20-arrow-',index,')'].join('');
  }
  // Shared records are presentation-only, never navigation or scope facts.
  function t20Related(primaryIds) {
    const primary=new Set(primaryIds),ids=new Set(),edges=[],seen=new Map();
    for(const [recordsKey,reverseKey,kind,label] of [['sharedData','sharedDataByFunction','shared_data','共用数据'],['sharedMethods','sharedMethodsByFunction','shared_methods','共用方法']]){
      const records=workbench[recordsKey]||[],reverse=workbench[reverseKey]||{};
      for(const from of primary)for(const index of reverse[from]||[]){
        const record=records[index];if(!record||record.symmetric!==true)continue;
        const other=record.from===from?record.to:record.to===from?record.from:null;
        if(!other||other===from||!t17Graph.nodes[other]||t17Graph.nodes[other].type!=='function')continue;
        const key=[from,other].sort().join('\u0000'),existing=seen.get(key);
        if(existing){if(!existing.factKinds.includes(kind)){existing.factKinds.push(kind);existing.labels.push(label);existing.label=existing.labels.join('／');existing.facts.push({recordsKey,index,kind});if(record.certainty!=='certain')existing.certainty='ambiguous';}continue;}
        if(!primary.has(other))ids.add(other);
        const edge={from,to:other,kind,label,labels:[label],factKinds:[kind],facts:[{recordsKey,index,kind}],directed:false,symmetric:true,certainty:record.certainty||'certain'};
        seen.set(key,edge);edges.push(edge);
      }
    }
    return {ids:[...ids].sort(),edges};
  }
  function t20EdgeLabel(geometry) {
    if(geometry.related)return (geometry.labelText||geometry.labelName||({shared_data:'共用数据',shared_methods:'共用方法'})[geometry.kind]||'共用')+' · 无方向';
    const edge=t21Edge(geometry.index);if(!edge)return '';
    if(edge.kind==='accesses')return edge.operation==='write'?'写入 · 方法 → 表':edge.operation==='read'?'读取 · 表 → 方法':'读写未判定';
    if(edge.kind==='function_data_flow')return t21RecordLabel(edge);
    return t17EdgeName(edge)+(edge.certainty&&edge.certainty!=='certain'?' · 歧义':'')+(edge.mocked?' · 模拟':'')+(geometry.cycle?' · 回边（原向）':'');
  }
  function t22ColorScope(id) {
    // Exactly T19's complete route-graph direction. Display caps, subject paths,
    // aliases and optional dependency projections must not redefine membership.
    return selectionScope(t17Graph,id);
  }
  function t20Emphasis() {
    const target=t17State(t17Current).selected||t17Current,scope=t22ColorScope(target),edgeIds=new Set(),nodeIds=new Set([target,...Object.keys(scope.up),...Object.keys(scope.down)]);
    for(const geometry of t20State(t17Current).layout?.edges||[]){const edge=geometry.related?geometry:t21Edge(geometry.index);if(edge&&t23EdgeStyle(edge,scope,geometry).onPath)edgeIds.add(String(geometry.index));}
    return {target,scope,edgeIds,nodeIds};
  }
  function t20ApplyEmphasis() {
    // Hover/focus may expose an existing label, but never recolor or reweight an
    // edge. Its style remains a pure function of the last selected raw node.
    if(!t17Current)return;const canvas=$('#t17-map-scroll');if(!canvas)return;
    const inspect=t20HoverId||t20FocusId;
    const extra=new Set((t20State(t17Current).layout?.edges||[]).filter(e=>e.from===inspect||e.to===inspect).map(e=>String(e.index)));
    $$('[data-t20-edge-label]',canvas).forEach(el=>el.classList.toggle('t20-hot',extra.has(el.dataset.t20EdgeLabel)));
  }
  function t20FocusPosition(position,canvas,scale=1) {
    if(!position)return;
    // Reveal only an obscured side; an already visible selection never pans.
    const left=position.x*scale,right=(position.x+position.width)*scale,top=58+position.y*scale,bottom=58+(position.y+position.height)*scale;
    if(left<canvas.scrollLeft)canvas.scrollLeft=left;
    else if(right>canvas.scrollLeft+canvas.clientWidth)canvas.scrollLeft=Math.max(0,right-canvas.clientWidth);
    if(top<canvas.scrollTop+58)canvas.scrollTop=Math.max(0,top-58);
    else if(bottom>canvas.scrollTop+canvas.clientHeight)canvas.scrollTop=Math.max(0,bottom-canvas.clientHeight);
  }
  function t20Controls(id=t17Current) {
    return t21Controls(id); // Host owns the folded, below-frame container.
  }
  function t20Note() {
    return '上下游按当前查看的完整有向关联统计；读取与写入始终保持各自颜色，箭头展示不改变原始索引方向。共用数据／共用方法无方向；数据流由表读写推导，不代表调用或执行顺序。';
  }
  function t23Hand(kind,p,scale=1) {
    const size=16/scale,color=kind==='current'?'#e63946':'#f2c94c';
    return '<svg class="t23-hand" data-t23-hand="'+kind+'" x="'+(p.width-size-5)+'" y="5" width="'+size+'" height="'+size+'" viewBox="0 0 24 24" aria-label="'+(kind==='current'?'当前查看':'上一次查看')+'"><path d="M6 13V7a2 2 0 0 1 4 0V4a2 2 0 0 1 4 0v2a2 2 0 0 1 4 0v2a2 2 0 0 1 4 0v6a8 8 0 0 1-8 8h-2c-2.8 0-4.5-.86-6-2.34l-3.6-3.6a2 2 0 0 1 2.83-2.82L7 15" fill="'+color+'" stroke="#264653" stroke-width="1.5" stroke-linejoin="round"/><path d="M10 6v5m4-5v5m4-3v4" fill="none" stroke="#264653" stroke-width="1.2" stroke-linecap="round"/></svg>';
  }
  function t20Paint(initial=false) {
    const id=t17Current,canvas=$('#t17-map-scroll');if(!id||!canvas||!t17Graph.views[id])return;
    t20HoverId=null;t20FocusId=null;
    const s=t17State(id),ui=t20State(id),v=t17Graph.views[id],selected=s.selected||id,path=routePath(t17Graph,id,selected),old={x:canvas.scrollLeft,y:canvas.scrollTop};
    const prior=ui.layout?.positions[ui.layout?.aliases?.[selected]||selected],priorScale=Number(canvas.dataset.scale)||1;
    const wasVisible=prior&&prior.x*priorScale>=old.x&&(prior.x+prior.width)*priorScale<=old.x+canvas.clientWidth&&prior.y*priorScale>=old.y&&58+(prior.y+prior.height)*priorScale<=old.y+canvas.clientHeight;
    const dependencyIds=t21CanvasModel(id),baseIds=[id,selected,...path.nodes,...dependencyIds.ids,...v.ids,...s.extra],all=new Set(baseIds);
    const methodCandidates=Object.keys({...v.up,...v.down}).filter(x=>t17Graph.nodes[x]?.type==='method').sort((a,b)=>Math.min(v.up[a]??Infinity,v.down[a]??Infinity)-Math.min(v.up[b]??Infinity,v.down[b]??Infinity)||a.localeCompare(b));
    methodCandidates.forEach(x=>all.add(x));
    const real=[...all].filter(x=>t17Graph.nodes[x]&&(s.tests||x===id||x===selected||t17Graph.nodes[x].type!=='test'));
    const related=t20Related(real.filter(x=>t17Graph.nodes[x].type==='function'&&(x!==selected||x===id)));
    related.ids=related.ids.filter(x=>!dependencyIds.ids.includes(x));related.edges=related.edges.filter(e=>!dependencyIds.ids.includes(e.from)&&!dependencyIds.ids.includes(e.to));
    const expandedRelated=ui.related||related.ids.includes(selected),candidates=[...new Set([...real,...(expandedRelated?related.ids:[])])],shown=candidates.slice(0,150);
    const codeReachableCount=candidates.filter(x=>t17Graph.nodes[x]?.type==='method').length;
    const testCount=new Set([...(v.collapsedTestIds||[]),...Object.keys(v.up||{}),...Object.keys(v.down||{}),...all].filter(x=>t17Graph.nodes[x]?.type==='test')).size;
    const collapsed=new Set(ui.collapsed);if(s.tests)collapsed.delete('test');
    const scope=s.filter?t21Scope(selected):null,highlight=new Set(scope?.byType[s.filter]||[]);
    const layout=layeredLayout(t17Graph,shown,{center:id,selected,up:v.up,down:v.down,preserveIds:path.nodes,maxCodeLayers:ui.levels,displayIds:ui.levels===Number.MAX_SAFE_INTEGER?null:baseIds,collapsedLanes:[...collapsed],forceCollapsedLanes:[...ui.forced],testCount,relatedIds:related.ids,relatedCount:related.ids.length,expandRelated:expandedRelated,relatedEdges:related.edges,functionDependencies:!!workbench.functionDependencies,compactDependencyColumns:true,hideCallDependencies:!t21State(id).calls,functionDataEdges:dependencyIds.edges,dependencyUpIds:Object.keys(dependencyIds.up),dependencyDownIds:Object.keys(dependencyIds.down)});
    // No automatic lane folding or zoom-out on first paint. Wide graphs scroll.
    ui.layout=layout;const scale=Math.max(11/12,Math.min(1,ui.scale)),canvasHeight=Math.max(layout.height,Math.max(0,canvas.clientHeight-58)/scale),aliases=layout.aliases||{},display=x=>Object.prototype.hasOwnProperty.call(aliases,x)?aliases[x]:x;
    canvas.dataset.scale=String(scale);canvas.dataset.layoutWidth=String(layout.width);canvas.dataset.layoutHeight=String(layout.height);
    const emphasis=t20Emphasis(),active=emphasis.edgeIds,colorScope=emphasis.scope;
    const hands=t23Hands(s,Object.keys(layout.positions),aliases),selectedDisplay=display(selected);
    let headers='',bands='',nodes='',edges='',defs='',placeholders='';
    for(const lane of layout.lanes){
      const color=t23LaneColors[lane.index],ink=t23LaneInks[lane.index],count=lane.index===2?codeReachableCount:lane.index===5?Math.max(testCount,lane.count):lane.count,displayCount=lane.displayCount??lane.ids.length;
      const narrow=lane.collapsed||lane.empty,canExpand=count>0;
      const collapseButton='data-t20-control data-t20-collapse="'+lane.key+'" aria-expanded="'+(!lane.collapsed)+'" aria-label="'+(lane.collapsed?'展开':'收起')+escape(lane.name)+'泳道"';
      const countText=lane.index===2&&!narrow?displayCount+' / '+count:String(count);
      headers+='<div class="t20-layer-head '+(narrow?'collapsed':'')+'" data-t20-lane="'+lane.key+'" style="--t23-lane:'+color+';--t23-pale:'+('color-mix(in srgb, '+color+' 8%, transparent)')+';--t23-ink:'+ink+';width:'+lane.width*scale+'px;margin-right:'+(lane.index===5?0:layout.spacing.laneGap*scale)+'px"><div class="t20-lane-title" '+(narrow?(canExpand?collapseButton+' role="button" tabindex="0"':'aria-disabled="true"'):'')+'><strong>'+escape(lane.name)+'</strong><span>'+countText+'</span>'+(narrow?'':'<button type="button" '+collapseButton+' title="收起泳道">−</button>')+'</div>';
      const columns=(lane.subcolumns||[]).filter(column=>column.width>0&&column.key!=='more_levels');
      if(!narrow)for(const column of columns){
        const codeLabel=lane.index===2&&column.layer!=null?'第 '+(column.layer+1)+' 层':column.name||'';
        headers+='<div class="t20-subhead" style="left:'+(column.x-lane.x)*scale+'px;width:'+column.width*scale+'px"><span title="'+escape(codeLabel)+'">'+escape(codeLabel)+'</span>'+(lane.index===2&&column===columns.at(-1)&&layout.hiddenIds.length?'<button type="button" data-t20-control data-t20-morelevels aria-label="展开后续 '+layout.hiddenLevels.length+' 层、'+layout.hiddenIds.length+' 个代码方法">'+(layout.hiddenLevels.length?'还有 '+layout.hiddenLevels.length+' 层':'更多 '+layout.hiddenIds.length+' 方法')+' ▸</button>':'')+(column.key==='related'||lane.index===0&&column===columns.at(-1)&&related.ids.length&&!columns.some(c=>c.key==='related')?'<button type="button" data-t20-control data-t20-related aria-expanded="'+expandedRelated+'" aria-label="'+(expandedRelated?'收起':'展开')+'相关功能 '+related.ids.length+' 个，无方向，仅表示共用">'+(expandedRelated?'收起共用':'共用 '+related.ids.length+' · 展开')+'</button>':'')+'</div>';
      }
      headers+='</div>';
      bands+='<rect class="t17-lane-band" x="'+lane.x+'" y="0" width="'+lane.width+'" height="'+canvasHeight+'" fill="'+color+'" fill-opacity=".08"/>';
      if(narrow)bands+='<text class="t20-empty-label" x="'+(lane.x+lane.width/2)+'" y="'+Math.min(165,Math.max(108,layout.height-12))+'" text-anchor="start" style="writing-mode:vertical-rl">'+(count?'已收起 · 点击展开':'无')+'</text>';
    }
    for(const lane of layout.lanes)if(!lane.collapsed)for(const column of lane.subcolumns||[]){
      if(column.key==='related'&&column.collapsed&&related.ids.length){const x=column.x+5,w=Math.max(34,column.width-10);placeholders+='<g class="t20-placeholder" data-t20-control data-t20-related role="button" tabindex="0" aria-label="展开相关功能 '+related.ids.length+' 个，无方向，仅表示共用" transform="translate('+x+',10)"><rect width="'+w+'" height="44" rx="8"/><text x="'+w/2+'" y="18" text-anchor="middle">共用 '+related.ids.length+'</text><text x="'+w/2+'" y="33" text-anchor="middle">展开 ▸</text></g>';}
    }
    // groups/pairs are merge metadata only: never draw an enclosing pair box.
    for(const geometry of layout.edges){
      const i=geometry.index,e=geometry.related?geometry:t21Edge(i);if(!e)continue;
      const style=t23EdgeStyle(e,colorScope,geometry),hot=style.onPath,marker=style.arrow?t20MarkerReference(i):'',markerId=e.kind==='function_data_flow'?'t21-lane-arrow-'+e.dataFlowIndex:'t20-arrow-'+i;
      if(marker)defs+='<marker id="'+markerId+'" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" markerUnits="userSpaceOnUse" orient="auto-start-reverse"><path d="M0,1 L9,5 L0,9 Z" fill="'+style.color+'"/></marker>';
      const label=t20EdgeLabel(geometry),point=geometry.labelPoint||geometry.start||{x:0,y:0},tooltip=e.kind==='function_depends_on'&&typeof t20dTooltip==='function'?t20dTooltip(e):label;
      // Inline CSS is intentional: the old host/data-flow CSS must never change
      // the classifier's colors, width, opacity, solid/weak or arrow rules.
      edges+='<path '+(!geometry.related?'data-t17-edge="'+escape(i)+'" ':'')+'data-t20-edge="'+escape(i)+'" data-from="'+escape(geometry.displayFrom||e.from)+'" data-to="'+escape(geometry.displayTo||e.to)+'" data-operation="'+escape(style.operation||'')+'" data-kind="'+escape(e.kind)+'" data-t23-path="'+style.direction+'" data-t20-cycle="'+!!geometry.cycle+'" data-t20-return="'+!!geometry.return+'" data-t20-inline="'+!!geometry.inline+'" data-t20-reverse="'+(style.markerSide==='start')+'" data-t20-from="'+escape(e.from)+'" data-t20-to="'+escape(e.to)+'" data-t20-direction="'+(geometry.related?'undirected':style.markerSide)+'" class="t17-edge t20-edge '+(hot?'t20-hot ':'')+(e.kind==='accesses'?'t20-rw ':'')+(geometry.related?'t20-related ':'')+(e.kind==='function_data_flow'?'t21-data-edge ':'')+(e.kind==='function_depends_on'?'t20-dependency ':'')+'" style="fill:none;stroke:'+style.color+';stroke-width:'+style.width+';stroke-dasharray:'+style.dash+';opacity:'+style.opacity+';marker-start:'+(marker&&style.markerSide==='start'?marker:'none')+';marker-end:'+(marker&&style.markerSide==='end'?marker:'none')+'"'+(marker?' marker-'+style.markerSide+'="'+marker+'"':'')+' d="'+geometry.d+'"><title>'+escape(tooltip)+'</title></path>';
      if(!geometry.inline)edges+='<text data-t20-edge-label="'+escape(i)+'" class="t20-edge-label" x="'+point.x+'" y="'+(point.y-7)+'" text-anchor="middle">'+escape(label)+'</text>';
    }
    for(const x of layout.ids){
      const p=layout.positions[x],n=t17Graph.nodes[x];if(!p||!n)continue;
      const members=p.memberIds||[x],isSelected=x===selectedDisplay,upstream=members.some(raw=>Object.prototype.hasOwnProperty.call(colorScope.up,raw)),downstream=!upstream&&members.some(raw=>Object.prototype.hasOwnProperty.call(colorScope.down,raw));
      const color=t23LaneColors[p.lane],ink=isSelected?t23LaneInks[p.lane]:'#264653',unrelated=!isSelected&&!upstream&&!downstream,isRelated=members.some(raw=>related.ids.includes(raw));
      const dim=s.filter&&!members.some(raw=>highlight.has(raw))&&!isSelected;
      const stroke=isSelected?'#264653':upstream?'var(--tq-up)':downstream?'var(--tq-down)':color,fill=isSelected?color:unrelated?'#ffffff':'color-mix(in srgb, '+color+' 15%, white)',width=isSelected?3:unrelated?1:1.5;
      const lines=p.label.lines,firstY=isSelected?21:16,secondY=isSelected?39:32,hand=hands.current===x?'current':hands.previous===x?'previous':null;
      nodes+='<g class="t17-station '+(isSelected?'selected ':'')+(!isSelected&&upstream?'t22-up ':'')+(!isSelected&&downstream?'t22-down ':'')+(unrelated?'t22-unrelated ':'')+(dim?'dim t20-filter-dim':'')+'" style="opacity:'+(unrelated||dim?0.5:1)+'" transform="translate('+p.x+','+p.y+')" data-t17-node="'+escape(x)+'" data-t23-members="'+escape(JSON.stringify(members))+'" data-t20-lane="'+p.lane+'" data-t20-layer="'+(p.layer==null?'':p.layer)+'"'+(isRelated?' data-t20-related-node="true"':'')+' role="button" tabindex="0" aria-label="'+escape(t17Names[n.type]+' '+(p.label.full||n.label)+(isRelated?' · 无方向，仅表示共用':''))+'"><title>'+escape(n.signature||p.label.full||n.label)+' · 单击选中，双击以它为中心</title><rect width="'+p.width+'" height="'+p.height+'" rx="'+(n.type==='entry'||n.type==='task'?22:8)+'" style="fill:'+fill+';stroke:'+stroke+';stroke-width:'+width+'"/><text class="t23-node-type" x="10" y="'+firstY+'" style="font-size:'+(10/scale)+'px;fill:'+(isSelected?ink:n.type==='entry'?'var(--tq-entry)':'#65716f')+';font-weight:'+(n.type==='entry'?700:400)+'">'+escape(lines[0]||'')+'</text><text x="10" y="'+secondY+'" style="font-size:'+Math.max(12,11/scale)+'px;fill:'+ink+';font-weight:'+(isSelected?700:500)+'">'+escape(lines[1]||'')+'</text>';
      if(!isSelected&&(upstream||downstream))nodes+='<circle class="t23-direction-dot" cx="'+(p.width-(hand?31:12))+'" cy="11" r="'+3.5/scale+'" fill="'+stroke+'"/>';
      if(hand)nodes+=t23Hand(hand,p,scale);nodes+='</g>';
    }
    const controls=$('#t22-map-controls');if(controls){controls.innerHTML=t20Controls(id);const frame=controls.closest?.('.t17-map');if(frame&&frame.parentElement)frame.insertAdjacentElement('afterend',controls);}
    canvas.innerHTML='<div class="t20-layer-canvas" style="width:'+layout.width*scale+'px"><div class="t20-layer-heads" data-t20-control role="group" aria-label="固定六泳道及层级标题">'+headers+'</div><svg width="'+layout.width*scale+'" height="'+canvasHeight*scale+'" viewBox="0 0 '+layout.width+' '+canvasHeight+'" aria-label="分层关联线路图；读表箭头指向方法；共享功能无方向"><defs>'+defs+'</defs>'+bands+edges+nodes+placeholders+'</svg></div>';
    const counter=$('#t17-node-count');if(counter){counter.textContent=layout.ids.length+' 节点'+(candidates.length>150?' · 另 '+(candidates.length-150)+' 个因150上限省略':'')+(layout.hiddenIds.length?' · 待展开 '+layout.hiddenLevels.length+' 层 / '+layout.hiddenIds.length+' 方法':'');counter.title='最多150节点；接口与实现合并显示，不改变原始节点、边与统计。超宽横向滚动；缩放 '+Math.round(scale*100)+'%。';}
    const note=$('#t19-map-note');if(note){note.textContent=[(v.missing||[]).join('；'),t20Note()].filter(Boolean).join(' · ');note.title=note.textContent;}
    $$('[data-t17-filter]').forEach(button=>button.classList.toggle('active',button.dataset.t17Filter===s.filter));
    const viewport={width:canvas.clientWidth,height:canvas.clientHeight},viewportChanged=ui.scrollViewport&&(ui.scrollViewport.width!==viewport.width||ui.scrollViewport.height!==viewport.height),selectionChanged=ui.selected!=null&&ui.selected!==selected;
    // Selection statistics can reflow and change canvas height without a window
    // resize. That must not override a visible click's preserved viewport.
    if(initial||(viewportChanged&&!selectionChanged)){
      // Start as far left as possible while showing the whole current node.
      // Never restore an old horizontal pan on entry: it can hide both left
      // lanes even when document, entry and current would fit together.
      canvas.scrollLeft=0;canvas.scrollTop=s.scroll&&!viewportChanged?s.scroll.y:0;
      t20FocusPosition(layout.positions[selectedDisplay],canvas,scale);
    }
    else{
      canvas.scrollLeft=old.x;canvas.scrollTop=old.y;
      if(selectionChanged&&!wasVisible)t20FocusPosition(layout.positions[selectedDisplay],canvas,scale);
    }
    ui.selected=selected;ui.visited=true;ui.scrollViewport=viewport;canvas.onscroll=()=>{s.scroll={x:canvas.scrollLeft,y:canvas.scrollTop};};
  }
  globalThis.addEventListener?.('resize',()=>{
    if(!t17Current)return;const canvas=$('#t17-map-scroll'),viewport=t20State(t17Current).scrollViewport;
    if(canvas&&viewport&&(viewport.width!==canvas.clientWidth||viewport.height!==canvas.clientHeight))t20Paint();
  });
  document.addEventListener('click',event=>{
    const el=event.target.closest('[data-t20-collapse],[data-t20-morelevels],[data-t20-related],[data-t20-fit],[data-t20-code],[data-t20-subject],[data-t20-selected]');if(!el||!t17Current)return;
    event.preventDefault();const ui=t20State(t17Current),s=t17State(t17Current),canvas=$('#t17-map-scroll');
    if(el.hasAttribute('data-t20-collapse')){const key=el.dataset.t20Collapse,collapse=!ui.layout.lanes.find(lane=>lane.key===key)?.collapsed;if(collapse){ui.collapsed.add(key);ui.forced.add(key);}else{ui.collapsed.delete(key);ui.forced.delete(key);}if(key==='test'&&!collapse){s.tests=true;(t17Graph.views[t17Current].collapsedTestIds||[]).forEach(x=>s.extra.add(x));}else if(key==='test')s.tests=false;}
    else if(el.hasAttribute('data-t20-morelevels'))ui.levels=Number.MAX_SAFE_INTEGER;
    else if(el.hasAttribute('data-t20-related'))ui.related=!ui.related;
    else if(el.hasAttribute('data-t20-fit'))ui.scale=Math.max(11/12,Math.min(1,canvas.clientWidth/Math.max(1,ui.layout.width)));
    else if(el.hasAttribute('data-t20-code')){ui.collapsed.delete('code');ui.forced.delete('code');t20Paint();t20FocusPosition(Object.values(ui.layout.positions).find(p=>p.lane===2),canvas,ui.scale);return;}
    else if(el.hasAttribute('data-t20-subject')||el.hasAttribute('data-t20-selected')){const target=el.hasAttribute('data-t20-selected')?s.selected:t17Current,lane=ui.layout.lanes.find(l=>l.types.includes(t17Graph.nodes[target]?.type));if(lane){ui.collapsed.delete(lane.key);ui.forced.delete(lane.key);}t20Paint();const aliases=ui.layout.aliases||{},displayTarget=Object.prototype.hasOwnProperty.call(aliases,target)?aliases[target]:target;t20FocusPosition(ui.layout.positions[displayTarget],canvas,ui.scale);return;}
    t20Paint();
  });
  document.addEventListener('keydown',event=>{const el=event.target.closest('[data-t20-control][role="button"]');if(el&&(event.key==='Enter'||event.key===' ')){event.preventDefault();el.click();}});
  document.addEventListener('mouseover',event=>{const node=event.target.closest('[data-t17-node]');if(!node||!t17Current||node.dataset.t17Node===t20HoverId)return;t20HoverId=node.dataset.t17Node;t20ApplyEmphasis();});
  document.addEventListener('mouseout',event=>{const node=event.target.closest('[data-t17-node]');if(!node||!t17Current)return;const next=event.relatedTarget?.closest?.('[data-t17-node]');if(next===node)return;t20HoverId=next?.dataset.t17Node||null;t20ApplyEmphasis();});
  document.addEventListener('focusin',event=>{const node=event.target.closest('[data-t17-node]');if(!node||!t17Current)return;t20FocusId=node.dataset.t17Node;t20ApplyEmphasis();});
  document.addEventListener('focusout',event=>{const node=event.target.closest('[data-t17-node]');if(!node||!t17Current)return;t20FocusId=event.relatedTarget?.closest?.('[data-t17-node]')?.dataset.t17Node||null;t20ApplyEmphasis();});
'''
