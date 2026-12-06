"""T20 approved addendum: precomputed function dependencies, never browser inference."""

DEPENDENCY_CSS = r'''
.t20d-origin{display:inline-block;padding:2px 6px;border:1px solid var(--tq-callgrey);border-radius:4px;color:var(--tq-muted);background:color-mix(in srgb,var(--tq-callgrey) 10%,white);font-size:11px}
.t20d-summary{display:flex;flex-wrap:wrap;gap:8px;align-items:center;margin:9px 0;font-size:12px}
.t20d-summary strong{font-size:16px}.t20d-empty{padding:16px;border:1px dashed #b9cbd1;background:#f5f9fa;border-radius:6px;line-height:1.8}
.t20d-columns{display:grid;grid-template-columns:1fr 1fr;gap:15px}.t20d-columns h3{font-size:14px;margin:5px 0 10px}.t20d-record{border-top:1px solid #d4e1e5;padding:9px 0;overflow-wrap:anywhere}
.t20d-record>summary{cursor:pointer;font-size:12px;line-height:1.8}.t20d-proof{padding:8px;background:#f5f8fa;border-radius:4px;font-size:12px;line-height:1.7;overflow-wrap:anywhere}.t20d-proof ol{padding-left:22px}.t20d-proof code{white-space:normal;overflow-wrap:anywhere}
.t20d-record-actions{display:flex;gap:8px;align-items:center;flex-wrap:wrap;margin:5px 0;font-size:12px}.t20d-explanation{font-size:12px;line-height:1.8;color:#55727d;overflow-wrap:anywhere}
.t20d-view-switch{display:flex;flex-wrap:wrap;gap:8px;padding:8px 0;font-size:12px}.t20d-view-switch a{display:inline-block;padding:4px 9px;border:1px solid #b8cdd3;border-radius:5px}.t20d-view-switch .active{background:#e3f0f1;font-weight:700}
.t20d-global-stage{border:1px solid #c5d7dd;border-radius:6px;background:#f6fafb;overflow:auto;max-height:55vh;min-height:150px}.t20d-global-stage svg{display:block;max-width:none;font-family:inherit}.t20d-global-node{cursor:pointer;outline:none}.t20d-global-node rect{fill:#fff;stroke:var(--tq-doc);stroke-width:1.4}.t20d-global-node.selected rect,.t20d-global-node:focus rect{stroke:var(--tq-ink);stroke-width:3}.t20d-global-node text{font-size:12px;fill:var(--tq-ink)}.t20d-global-edge{fill:none;stroke:var(--tq-callgrey);stroke-width:1.7;opacity:.35}.t20d-global-edge.muted{opacity:.07}.t20d-global-edge.hot{stroke:var(--tq-callgrey);stroke-width:2.8;opacity:1}.t20d-global-edge.ambiguous{stroke-dasharray:5 4}.t20d-global-edge.cycle{stroke-dasharray:2 4}
.t20d-roots{width:100%;border-collapse:collapse;font-size:12px}.t20d-roots td,.t20d-roots th{padding:7px 8px;border-bottom:1px solid #d6e3e7;text-align:left;overflow-wrap:anywhere}.t20d-global-heading{display:flex;gap:12px;align-items:center;min-height:48px}.t20d-global-heading h1{font-size:18px;margin:0;flex:1;min-width:0}.t20d-global-heading a{font-size:12px}
.t20-layer-canvas .t20-edge.t20-dependency{stroke:var(--tq-callgrey);stroke-dasharray:none;opacity:.65}.t20-layer-canvas .t20-edge.t20-dependency.t20-hot{stroke:var(--tq-callgrey);opacity:1}
@media(max-width:720px){.t20d-columns{grid-template-columns:1fr;gap:9px}.t20d-global-heading h1{font-size:16px}.t20d-roots td,.t20d-roots th{padding:6px 3px;font-size:11px}}
'''

DEPENDENCY_JS = r'''
  // All dependency records/proofs originate in the generator. No source/graph
  // inference happens here; projection only indexes those authorized records.
  function dependencyProjection(graph,data) {
    const records=data?.records||[],nodes={},edges=[],outgoing={},incoming={},adjacency={};
    for(const id of Object.keys(graph.nodes||{}).sort())if(graph.nodes[id].type==='function'){nodes[id]=graph.nodes[id];outgoing[id]=[];incoming[id]=[];adjacency[id]=[];}
    records.forEach((record,recordIndex)=>{if(record.kind!=='function_depends_on'||record.origin!=='derived:function_depends_on'||record.from===record.to||!nodes[record.from]||!nodes[record.to])return;const i=edges.length;edges.push({...record,functionDependencyIndex:recordIndex});outgoing[record.from].push(i);incoming[record.to].push(i);adjacency[record.from].push(i);adjacency[record.to].push(i);});
    return {nodes,edges,outgoing,incoming,adjacency};
  }
  function t20dData(){return workbench.functionDependencies||{roots:{},records:[],incoming:{},outgoing:{},summary:{}};}
  function t20dGraph(){return dependencyProjection(t17Graph,t20dData());}
  function t20dRelations(id){const graph=t20dGraph(),scope=selectionScope(graph,id);return {graph,scope,incoming:(graph.incoming[id]||[]).map(i=>graph.edges[i]),outgoing:(graph.outgoing[id]||[]).map(i=>graph.edges[i])};}
  function t20dLocations(edge){const refs=edge?.evidences||(edge?.evidence?[edge.evidence]:[]);return refs.length?refs.map(ev=>'<code>'+escape(ev.file)+':'+escape(ev.startLine)+'</code> '+(own(sources,ev.file)?evidenceButton(ev):'')).join(' · '):'<span class="muted">索引未记录独立调用位置；不以声明位置替代。</span>';}
  function t20dPath(path){
    if(!path)return '<p class="muted">无全确定前缀。</p>';
    const refs=path.edgeIndexes||[];
    if(!refs.length)return '<p>调用方就是 A 的根方法（零段前缀）。'+escape((path.nodes||[]).map(t17Label).join(' → '))+'</p>';
    return '<ol>'+refs.map(i=>{const e=index.edges[i];return e?'<li>'+escape(t17Label(e.from))+' — '+escape(t17EdgeName(e))+(e.certainty!=='certain'?'（歧义）':'')+' → '+escape(t17Label(e.to))+'<br>'+t20dLocations(e)+'</li>':'';}).join('')+'</ol>';
  }
  function t20dProof(record){
    const p=record.proof||{},enter=index.edges[p.entryEdgeIndex],call=p.callSite?.edge||p.callSite;
    return '<div class="t20d-proof"><span class="t20d-origin">derived:function_depends_on · 由代码调用推导</span><p>'+escape(t17Label(record.from))+' → '+escape(t17Label(record.to))+' · '+(record.certainty==='certain'?'确定':'歧义')+(p.viaCallback?' · 经回调':'')+'</p><p>A 根：'+escape(t17Label(p.aRoot||''))+'<br>B 根：'+escape(t17Label(p.bRoot||''))+'</p><p>根解析确定性：A '+escape(p.aRootCertainty)+' · B '+escape(p.bRootCertainty)+'</p><details class="t20d-proof-path"><summary>实际选中 flow 证据链 · '+(p.edgeIndexes||[]).length+' 段</summary>'+t20dPath({nodes:p.nodes,edgeIndexes:p.edgeIndexes})+'</details><p><strong>实际调用方：</strong>'+escape(p.caller?t17Label(p.caller):'无独立静态调用方；仅有已记录的分派关系')+'<br>'+t20dLocations(call)+'</p><p><strong>进入 B 根的原始关系：</strong>'+escape(enter?t17EdgeName(enter):'未记录')+'<br>'+t20dLocations(enter)+'</p><strong>从 A 根到调用方的最短确定路径</strong>'+(!p.caller?'<p>没有实际调用方，调用方前缀不适用；以上仅为真实分派关系，不是源码调用位置。</p>':p.certainPrefix?t20dPath(p.certainPrefix):'<p>不存在全确定前缀；以下仅展示最佳实际歧义前缀，不能当作确定路径。</p>'+t20dPath(p.bestPrefix))+(p.viaCallback?'<p>经回调 · trigger：<code>'+escape(JSON.stringify(p.triggers||[]))+'</code></p>':'')+'<p class="muted">静态可达不表示运行时必然执行。共用下层方法、共用表以及外部 HTTP 不会自动成为功能依赖。</p></div>';
  }
  function t20dTooltip(edge){const r=t20dData().records[edge.functionDependencyIndex],p=r?.proof;if(!p)return '由代码调用推导';const call=p.callSite?.edge||p.callSite,ev=call?.evidence||p.entryEdge?.evidence;return 'derived:function_depends_on · 由代码调用推导'+(p.viaCallback?' · 经回调':'')+'\n'+(p.nodes||[]).map(t17Label).join(' → ')+'\n'+(ev?ev.file+':'+ev.startLine:'无独立调用位置；仅记录分派证据');}
  function t20dRecord(record,other){return '<details class="t20d-record" data-t20d-record="'+escape(record.from+' → '+record.to)+'"><summary>'+escape(t17Label(other))+' · '+(record.certainty==='certain'?'确定':'歧义')+(record.proof?.viaCallback?' · 经回调':'')+' <span class="t20d-origin">由代码调用推导</span></summary><div class="t20d-record-actions"><button type="button" '+(t17Current?'data-t17-select':'data-t20d-select')+'="'+escape(other)+'">选中关联</button><a href="'+escape(t17Route(other))+'" data-t17-open="'+escape(other)+'">打开功能 ↗</a></div>'+t20dProof(record)+'</details>';}
  function t20dLists(id){
    const {scope,incoming,outgoing}=t20dRelations(id);
    return '<div class="t20d-columns">'+[['outgoing','我依赖的',outgoing,'down','to'],['incoming','依赖我的',incoming,'up','from']].map(([name,label,records,d,other])=>'<section data-t20d-direction="'+d+'"><h3>'+label+' · 直接 '+records.length+' / 可达 '+scope.stats[d].function.reachable+'</h3>'+(records.length?records.map(r=>t20dRecord(r,r[other])).join(''):'<p class="muted" data-t20d-empty>无</p>')+'</section>').join('')+'</div><p class="t20d-explanation">可达按功能依赖图去重，含直接关系；循环中自身不计入统计。每条直接依赖均有独立根方法命中及代码路径证据，不把共用关系当依赖。</p>';
  }
  function t20dFillDependencies(scope,body){const roots=t20dData().roots[scope.id]||[];body.innerHTML='<p class="t20d-origin">derived:function_depends_on · 由代码调用推导</p><p class="t20d-explanation">本功能有 '+roots.length+' 个显式方法根。'+(roots.length?'未成立的方向均如实显示无；只有真实进入另一个功能根的允许代码流才计为依赖。':'没有方法根；表绑定不从表访问方法反推根。')+'</p>'+t20dLists(scope.id);}
  function t20dCount(id){const data=t20dData();return (data.incoming[id]||[]).length+(data.outgoing[id]||[]).length;}
  function t20dGlobalLink(){return '<a href="#graph/dependencies" data-t20d-global-link>功能 → 功能（依赖）</a>';}
  function t20dInstallGlobalMode(){
    const toolbar=$('.graph-toolbar',main);if(toolbar&&!$('[data-t20d-global-link]',toolbar))toolbar.insertAdjacentHTML('beforeend',t20dGlobalLink());
    const filters=$('.graph-filters',document);if(filters&&!$('[data-t20d-global-link]',filters))filters.insertAdjacentHTML('afterbegin','<nav class="t20d-view-switch">'+t20dGlobalLink()+'</nav>');
  }
  function t20dGlobalGeometry(graph){
    const ids=Object.keys(graph.nodes).filter(id=>graph.adjacency[id].length).sort(),visited=new Set(),active=new Set(),back=new Set(),order=[];
    function visit(id){visited.add(id);active.add(id);for(const i of graph.outgoing[id]||[]){const to=graph.edges[i].to;if(active.has(to))back.add(i);else if(!visited.has(to))visit(to);}active.delete(id);order.push(id);}
    ids.forEach(id=>{if(!visited.has(id))visit(id);});
    const levels=Object.fromEntries(ids.map(id=>[id,0]));for(const from of [...order].reverse())for(const i of graph.outgoing[from]||[])if(!back.has(i))levels[graph.edges[i].to]=Math.max(levels[graph.edges[i].to],levels[from]+1);
    const rows={},positions={};for(const id of ids){const layer=levels[id],row=rows[layer]||0;rows[layer]=row+1;positions[id]={x:28+layer*392,y:30+row*106,width:320,height:70};}
    return {ids,positions,back,width:Math.max(480,Math.max(0,...Object.values(levels))*392+376),height:Math.max(180,Math.max(0,...Object.values(rows))*106+50)};
  }
  function t20dGlobalHighlight(id){
    const graph=t20dGraph();$$('[data-t20d-global-edge]',main).forEach(el=>{const e=graph.edges[Number(el.dataset.t20dGlobalEdge)],hot=!!id&&(e.from===id||e.to===id);el.classList.toggle('hot',hot);el.classList.toggle('muted',!!id&&!hot);});
  }
  function t20dGlobalChoose(id){
    const graph=t20dGraph(),scope=selectionScope(graph,id);main.dataset.t20dSelected=id;$$('[data-t20d-node]',main).forEach(n=>n.classList.toggle('selected',n.dataset.t20dNode===id));t20dGlobalHighlight(id);
    $('#t20d-global-selection').innerHTML='<h2>'+escape(t17Label(id))+'</h2><p>功能上游 '+scope.stats.up.function.direct+' / '+scope.stats.up.function.reachable+' · 功能下游 '+scope.stats.down.function.direct+' / '+scope.stats.down.function.reachable+'</p><a href="'+escape(t17Route(id))+'">打开功能详情 ↗</a>'+t20dLists(id);
  }
  function t20dRenderGlobal(){
    delete main.dataset.t20dSelected;renderExplorer();const data=t20dData(),graph=t20dGraph(),records=graph.edges,geometry=t20dGlobalGeometry(graph),all=Object.keys(graph.nodes),rooted=all.filter(id=>(data.roots[id]||[]).length),certain=records.filter(r=>r.certainty==='certain').length;
    const explanation='<p class="t20d-explanation">仅当 A 的显式接口处理方法或直接绑定方法，经 handled_by / calls / implemented_by / registers 的真实路径进入 B 根，才推导 A → B。仅共用下层方法或数据表不算依赖；不跨外部 HTTP、数据库或运行时事件猜测。</p>';
    let edges='',nodes='',defs='';records.forEach((e,i)=>{const a=geometry.positions[e.from],b=geometry.positions[e.to];if(!a||!b)return;const back=geometry.back.has(i),x1=a.x+a.width,y1=a.y+a.height/2,x2=b.x,y2=b.y+b.height/2,rail=back?Math.max(x1,x2+b.width)+38:Math.round((x1+x2)/2),d=back?'M'+x1+','+y1+' H'+rail+' V'+(Math.max(y1,y2)+48)+' H'+(x2-18)+' V'+y2+' H'+x2:'M'+x1+','+y1+' H'+rail+' V'+y2+' H'+x2;
      defs+='<marker id="t20-arrow-'+i+'" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto"><path d="M0,1 L9,5 L0,9 Z" fill="var(--tq-callgrey)"/></marker>';
      edges+='<path class="t20d-global-edge '+(e.certainty!=='certain'?'ambiguous ':'')+(back?'cycle':'')+'" data-t20d-global-edge="'+i+'" data-from="'+escape(e.from)+'" data-to="'+escape(e.to)+'" d="'+d+'" marker-end="'+t20MarkerReference(i)+'"><title>'+escape(t17Label(e.from)+' → '+t17Label(e.to)+' · 由代码调用推导'+(e.proof?.viaCallback?' · 经回调':''))+'</title></path>';
    });
    geometry.ids.forEach(id=>{const p=geometry.positions[id];nodes+='<g class="t20d-global-node" role="button" tabindex="0" data-t20d-node="'+escape(id)+'" transform="translate('+p.x+','+p.y+')"><rect width="320" height="70" rx="6"/><title>'+escape(t17Label(id))+' · 单击选中，双击打开</title><text x="11" y="28">'+escape(layeredMiddle(t17Label(id),298))+'</text><text x="11" y="52">由代码调用推导</text></g>';});
    main.innerHTML='<header class="t20d-global-heading"><h1>功能 → 功能（依赖）</h1><a href="#graph">其他全局图谱</a></header><nav class="t20d-view-switch"><a href="#graph">既有全局视图</a><a href="#graph/dependencies" class="active" aria-current="page">功能 → 功能（依赖）</a></nav><div class="t20d-summary" data-t20d-total="'+records.length+'"><strong>'+records.length+' 条依赖</strong><span>确定 '+certain+' · 歧义 '+(records.length-certain)+' · 涉及 '+geometry.ids.length+' 个功能</span><span class="t20d-origin">derived:function_depends_on · 由代码调用推导</span></div>'+explanation+(records.length?'<div class="t20d-global-stage" tabindex="0" aria-label="全局功能依赖线路图"><svg width="'+geometry.width+'" height="'+geometry.height+'" viewBox="0 0 '+geometry.width+' '+geometry.height+'"><defs>'+defs+'</defs>'+edges+nodes+'</svg></div><section id="t20d-global-selection"><p class="muted">单击功能查看其上下游、路径与证据；双击打开功能详情。</p></section>':'<section class="t20d-empty" data-t20d-global-empty><strong>没有符合规则的静态功能依赖。</strong><p>'+all.length+' 个有绑定功能中，'+rooted.length+' 个有接口处理方法或直接绑定方法根，'+(all.length-rooted.length)+' 个没有方法根。当前方法根之间未命中允许的代码流路径。结果为 0，不把共用方法或表改造成依赖。</p></section>')+'<details class="t17-fold"><summary>功能根核对 · '+all.length+' 个功能</summary><div class="t17-fold-body"><table class="t20d-roots"><thead><tr><th>功能</th><th>根方法数量</th><th>判定边界</th></tr></thead><tbody>'+all.map(id=>'<tr><td><a href="'+escape(t17Route(id))+'">'+escape(t17Label(id))+'</a></td><td>'+(data.roots[id]||[]).length+'</td><td>'+((data.roots[id]||[]).length?'仅显式绑定接口的处理方法 / 直接方法':'没有显式方法根；表绑定不反推根')+'</td></tr>').join('')+'</tbody></table></div></details>';
  }
  for(const name of ['pointerover','focusin'])document.addEventListener(name,event=>{const node=event.target.closest('[data-t20d-node]');if(node)t20dGlobalHighlight(node.dataset.t20dNode);});
  for(const name of ['pointerout','focusout'])document.addEventListener(name,event=>{const node=event.target.closest('[data-t20d-node]');if(node&&!node.contains(event.relatedTarget))t20dGlobalHighlight(main.dataset.t20dSelected||null);});
  document.addEventListener('click',event=>{const select=event.target.closest('[data-t20d-select]');if(select){event.preventDefault();t20dGlobalChoose(select.dataset.t20dSelect);return;}const node=event.target.closest('[data-t20d-node]');if(node){event.preventDefault();t20dGlobalChoose(node.dataset.t20dNode);}});
  document.addEventListener('dblclick',event=>{const node=event.target.closest('[data-t20d-node]');if(node)t17Navigate(node.dataset.t20dNode);});
  document.addEventListener('keydown',event=>{const node=event.target.closest('[data-t20d-node]');if(node&&(event.key==='Enter'||event.key===' ')){event.preventDefault();t20dGlobalChoose(node.dataset.t20dNode);}});
'''
