"""T17 linked detail surface. Relationships are precomputed, never source-inferred."""
if __package__:
    from .document_ui import DOCUMENT_CSS, DOCUMENT_JS
    from .detail_state import DETAIL_STATE_JS
    from .detail_ui import DETAIL_CSS, DETAIL_JS
    from .route_map import ROUTE_PURE_JS
    from .selection_scope import SELECTION_PURE_JS
    from .selection_ui import SELECTION_CSS, SELECTION_JS
    from .column_map import COLUMN_CSS, COLUMN_JS
    from .layered_layout import LAYERED_PURE_JS
    from .layered_ui import LAYERED_CSS, LAYERED_JS
    from .dependency_ui import DEPENDENCY_CSS, DEPENDENCY_JS
    from .data_flow_ui import DATA_FLOW_CSS, DATA_FLOW_JS
else:
    from document_ui import DOCUMENT_CSS, DOCUMENT_JS
    from detail_state import DETAIL_STATE_JS
    from detail_ui import DETAIL_CSS, DETAIL_JS
    from route_map import ROUTE_PURE_JS
    from selection_scope import SELECTION_PURE_JS
    from selection_ui import SELECTION_CSS, SELECTION_JS
    from column_map import COLUMN_CSS, COLUMN_JS
    from layered_layout import LAYERED_PURE_JS
    from layered_ui import LAYERED_CSS, LAYERED_JS
    from dependency_ui import DEPENDENCY_CSS, DEPENDENCY_JS
    from data_flow_ui import DATA_FLOW_CSS, DATA_FLOW_JS

LINKED_CSS = r'''
/* A compact reading surface, not eight unrelated dashboards. */
.topbar{display:none}
.workbench-bar{height:52px;min-height:52px;padding:0 18px;gap:22px}
.workbench-brand{font-size:21px}
.workbench-nav{gap:20px}
.app{grid-template-columns:250px minmax(0,1fr);min-height:calc(100vh - 52px)}
.explorer{top:52px;height:calc(100vh - 52px);padding:12px 10px}
.workspace #main{padding:12px 18px 40px}
.explorer-filter{margin:6px 0 12px}
.explorer-bottom p{display:none}
.t17-tree-toggle{display:none}
.tree-selection{background:#edf6f6;border-radius:5px;padding:8px;margin:0 0 10px;overflow-wrap:anywhere;font-size:12px}
.tree-item{display:block!important;min-width:0;position:relative;white-space:normal;overflow:hidden;padding:7px 9px 7px 13px}
.tree-item .tree-item-meta{display:block!important;min-width:0;width:100%;white-space:normal;overflow-wrap:anywhere;margin-top:3px}
.tree-item .tree-item-meta .doc-state{display:inline-block;white-space:nowrap}
.tree-item.selected{outline:2px solid #00828a;background:#dff3f0}
.tree-item.selected:before{content:'●';color:#007e86;position:absolute;left:2px;top:7px}
.t17-title{height:48px;display:flex;align-items:center;gap:7px;min-width:0;border-bottom:1px solid var(--line);margin-bottom:5px}
.t17-title h1{font-size:17px;line-height:1.2;margin:0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;min-width:40px}
.t17-title .t17-kind{font-size:10px;color:#527078;white-space:nowrap;border:1px solid #ccdadd;padding:2px 5px;border-radius:4px}
.t17-title button{padding:4px 8px;white-space:nowrap;flex-shrink:0}
.t17-title .doc-state{white-space:nowrap}
.t17-trail{display:flex;align-items:center;gap:4px;max-width:34%;min-width:0;overflow:hidden;white-space:nowrap;font-size:11px}
.t17-trail a{max-width:90px;overflow:hidden;text-overflow:ellipsis}
.t17-title .t17-more{margin-left:auto}
.t17-stats{display:flex;gap:7px;overflow-x:auto;align-items:center;min-height:44px;white-space:nowrap;scrollbar-width:thin}
.t17-stats .direction{font-size:11px;font-weight:700;min-width:max-content}
.t17-stats button{border-radius:12px;padding:3px 7px;font-size:11px;border-color:#d8e2e5}
.t17-stats button.active{background:#007e86;color:white}
.t17-stats button:not(.active):hover,.t17-cards button:hover{background:#e2f3f1}
.t17-stats button:focus-visible,.t17-cards button:focus-visible{outline:3px solid #218899;outline-offset:2px}
.t17-map{border:1px solid #ccdce0;border-radius:7px;overflow:clip;background:#fff}
.t17-map-tools{height:34px;display:flex;align-items:center;gap:8px;padding:0 9px;border-bottom:1px solid var(--line);background:#f6f9fa;font-size:11px}
.t17-map-tools strong{font-size:12px;color:#315965}
.t17-map-tools .spacer{flex:1}
.t17-map-tools button{font-size:11px;padding:2px 6px}
.t17-map-scroll{height:calc(100vh - 320px);max-height:680px;min-height:300px;overflow:auto;position:relative;overscroll-behavior:contain}
.t17-map svg{display:block;min-width:100%;font-family:inherit}
.t17-lane-band{fill:var(--tq-page);stroke:var(--tq-line)}
.t17-lane-band.alt{fill:var(--tq-card)}
.t17-lane-label{font-size:11px;font-weight:700;fill:var(--tq-muted)}
.t17-station{cursor:pointer;outline:none}
.t17-station rect{fill:white;stroke:#9db5bf;stroke-width:1.3}
.t17-station text{font-size:12px;fill:#213f4c}
.t17-station .node-caption{font-size:9px;fill:#68818b}
.t17-station.center rect{fill:#e1f2f0;stroke:#007f86;stroke-width:2.6}
.t17-station.selected rect,.t17-station:focus rect{stroke:#d78822;stroke-width:3}
.t17-station.selected text{font-weight:700}
.t17-station.dim,.t17-edge.dim{opacity:.14}
.t17-edge{fill:none;stroke:var(--tq-callgrey);stroke-width:1.5}
.t17-edge.active{stroke-width:3;opacity:1}
.t17-edge.ambiguous{stroke-dasharray:5 4}
.t17-arrival{font-size:9px;fill:var(--tq-down-ink);font-weight:700}
.t17-map-note{font-size:10px;color:#71838a;margin:4px 3px;max-height:26px;overflow:auto}
.t17-inspector{border:1px solid #cfdee1;border-left:3px solid #00858a;border-radius:6px;margin:9px 0;padding:10px 12px;background:#fff;scroll-margin-top:64px}
.t17-inspector-head{display:flex;gap:9px;align-items:center}
.t17-inspector-head strong{font-size:13px;overflow-wrap:anywhere;min-width:0}
.t17-inspector-head button{margin-left:auto;white-space:nowrap;font-size:11px}
.t17-path{font-size:11px;line-height:1.6;margin-top:5px;max-height:120px;overflow:auto}
.t17-path ol{margin:3px 0;padding-left:22px}
.t17-path li{padding:2px 0}
.t17-path code{font-size:10px;overflow-wrap:anywhere}
.t17-path .relation{color:var(--tq-link);font-weight:700}
.t17-inspector .small{font-size:11px}
.t17-cards{display:flex;gap:6px;overflow:auto;margin:10px 0}
.t17-cards button{flex:1;min-width:78px;text-align:left;padding:7px 10px;color:#3a5966;background:white}
.t17-cards strong{font-size:15px;margin-right:5px}
.t17-cards span{font-size:10px}
.t17-fold{border:1px solid var(--line);border-radius:6px;margin:7px 0;background:white;scroll-margin-top:64px}
.t17-fold>summary{padding:10px 12px;font-size:12px;font-weight:700;cursor:pointer}
.t17-fold-body{padding:0 12px 12px}
.t17-related-row{display:flex;gap:8px;align-items:center;border-top:1px solid #e7eef0;padding:7px 0;min-width:0}
.t17-related-row>button:first-child{flex:1;min-width:0;text-align:left;overflow-wrap:anywhere;font-size:12px}
.t17-related-row a{font-size:11px;white-space:nowrap}
.t17-dialog{border:1px solid #a7bec4;border-radius:8px;max-width:min(620px,92vw);max-height:80vh;overflow:auto;box-shadow:0 15px 70px #102a4170;padding:20px}
.t17-dialog::backdrop{background:#162f4870}
.t17-dialog h2{font-size:17px;margin-top:0}
.t17-dialog p{font-size:13px;overflow-wrap:anywhere}
.t17-dialog pre{white-space:pre-wrap;overflow-wrap:anywhere}
.t17-dialog>button{float:right}
.t17-compact-heading{display:flex;align-items:center;gap:10px;height:48px;border-bottom:1px solid var(--line);margin-bottom:10px}
.t17-compact-heading h1{font-size:18px;margin:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.t17-compact-heading button{margin-left:auto}
.t17-global-explorer{padding:10px!important}
.t17-global-explorer .graph-filters-panel:not([open]){width:100%;border:0}
.t17-global-explorer .graph-filters-panel:not([open])>summary{font-size:0;text-align:center}
.t17-global-explorer .graph-filters-panel:not([open])>summary::before{content:'⚙';font-size:21px}
.t17-global-explorer .graph-filters-panel:not([open])>summary::marker{content:''}
#main[data-page="graph"] .graph-legend,#main[data-page="graph"] .graph-notices{display:none}
#main[data-page="graph"] #graph-canvas{height:calc(100vh - 250px);min-height:460px}
.t17-global-explorer:has(.graph-filters-panel:not([open])){width:64px}
.app:has(.t17-global-explorer .graph-filters-panel:not([open])){grid-template-columns:64px minmax(0,1fr)}

@media(max-width:1000px){.workbench-bar{height:82px;padding:5px 10px;gap:3px 16px;position:sticky}
.workbench-brand{font-size:18px}
.workbench-nav{height:28px;gap:14px}
.global-search-box{order:3;width:100%;height:30px}
.global-search-box>input{height:29px;padding:3px 9px;font-size:11px}
.global-results{top:30px}
.app{display:block}
.explorer{top:0;height:34px;max-height:34px;overflow:clip;position:relative;padding:0 8px}
.explorer.mobile-open{height:auto;max-height:360px;overflow:auto}
.t17-tree-toggle{display:inline-block!important;margin-left:auto}
.explorer-tabs{height:34px;padding:3px 0;border:0}
.explorer-tabs button{padding:2px 7px;font-size:10px}
.tree-selection{font-size:10px}
.workspace #main{padding:6px 8px 30px}
.t17-title{height:48px;gap:4px}
.t17-title h1{font-size:14px}
.t17-title button{padding:3px 5px;font-size:11px}
.t17-title .t17-kind{font-size:9px;padding:2px}
.t17-title .doc-state:not(.undocumented){display:none}
.t17-title .undocumented{font-size:9px;padding:2px 4px}
.t17-trail{max-width:21%;font-size:9px}
.t17-trail a{max-width:48px}
.t17-map-scroll{height:390px;min-height:280px;max-height:47vh}
.t17-stats{min-height:40px;gap:4px}
.t17-map-tools{gap:5px;padding:0 6px}
.t17-map-tools strong{font-size:11px}
.t17-map-tools .t17-node-count{font-size:9px}
.t17-inspector{padding:8px;margin:7px 0}
.t17-inspector-head{gap:4px}
.t17-inspector-head strong{font-size:11px}
.t17-path{font-size:10px;max-height:90px}
.t17-cards{margin:7px 0}
.t17-fold{scroll-margin-top:90px}
.t17-global-explorer{height:auto;max-height:38px;padding:0!important}
.t17-global-explorer .graph-filters-panel:not([open])>summary{display:flex;align-items:center;justify-content:center;height:34px;padding:0;line-height:1}
.t17-global-explorer:has(details[open]){max-height:420px;overflow:auto}
#main[data-page="graph"] #graph-canvas{height:calc(100vh - 255px);min-height:400px}
.t17-compact-heading h1{font-size:16px}
.t17-compact-heading{height:44px}
.t17-map-note{max-height:23px}
}

'''

LINKED_JS = r'''
  function renderExplorer() {
    t17BaseExplorer();
    const tabs=$('#explorer .explorer-tabs');
    if(tabs)tabs.insertAdjacentHTML('beforeend','<button type="button" class="t17-tree-toggle" data-t17-tree-toggle aria-expanded="'+$('#explorer').classList.contains('mobile-open')+'">导航树 ▾</button>');
  }
  const t17Graph = workbench.routes || {nodes:{},edges:[],views:{},incoming:{},outgoing:{}};
  const t17Names = {function:'功能',section:'章节',entry:'接口',task:'任务',method:'方法',table:'表',config:'配置',test:'测试'};
  const t17Lanes = [['文档',['function','section']],['接口',['entry','task']],['代码',['method']],['数据',['table']],['配置',['config']],['测试',['test']]];
  const t17Rel = {...graphRelationLabels,binds_entry:'文档描述',binds_method:'文档绑定方法',binds_table:'文档绑定表',document_function:'章节描述功能',exercises:'测试覆盖',function_depends_on:'依赖 · 由代码调用推导'};
  const t17Memory = new Map();
  let t17Current = null, t17Trail = [], t17Position = -1, t17LastHash = null, t17Navigating = false;
  const t17Lombok = $('#index-identity .header-lombok')?.outerHTML || '';
  $$('.header-lombok').forEach(el=>el.remove());
  function t17Label(id) { return t17Graph.nodes[id]?.label || id; }
  function t17Route(id) { return t17Graph.nodes[id]?.route || '#functions'; }
  function t17State(id) { if(!t17Memory.has(id)) t17Memory.set(id,{subject:id,selected:id,previous:null,filter:null,extra:new Set(),tests:false,folds:new Set(['description']),scroll:null}); return t17Memory.get(id); }
  function t23Snapshot() { if(!t17Current)return null;const s=t17State(t17Current);return {subject:t17Current,selected:s.selected,previous:s.previous}; }
  function t23Remember() {const state=t23Snapshot();if(!state)return;if(t17Trail[t17Position])t17Trail[t17Position].detail=state;history.replaceState({...history.state,t23Detail:state},'',location.hash);}
  let t23Pending=null;
  function t17Navigate(id,previous) {
    if(!t17Graph.nodes[id])return;
    const state=t23Transition(t23Snapshot(),{type:'navigate',id,previous});t23Remember();t23Pending=state;t17Navigating=true;
    if(location.hash===t17Route(id)){Object.assign(t17State(id),state);t23Pending=null;t17Detail(id);t23Remember();}else location.hash=t17Route(id);
  }
  const t17Session = String(Date.now())+'-'+Math.random().toString(36).slice(2);
  function t17History(id) {
    const hash=location.hash, state=history.state;
    if(hash!==t17LastHash){
      if(state?.t17Session===t17Session&&Number.isInteger(state.t17Index)&&t17Trail[state.t17Index]?.hash===hash)t17Position=state.t17Index;
      else {t17Trail=t17Trail.slice(0,t17Position+1);t17Trail.push({id,hash,label:id?t17Label(id):({graph:'关系图谱',docs:'文档',diagnostics:'诊断',about:'来源与边界'}[hash.slice(1)]||hash.slice(1))});t17Position=t17Trail.length-1;history.replaceState({t17Session,t17Index:t17Position},'',hash);}
      t17LastHash=hash;t17Navigating=false;
    }
    if(id){
      const saved=history.state?.t17Session===t17Session?history.state.t23Detail:null;
      const next=t23Pending?.subject===id?t23Pending:saved?.subject===id?t23Transition(null,{type:'restore',state:saved}):t23Transition(null,{type:'enter',id});
      Object.assign(t17State(id),next);t23Pending=null;
      t17Trail[t17Position].detail=next;history.replaceState({...history.state,t23Detail:next},'',hash);
    }
  }
  function t17Title(id) {
    const n=t17Graph.nodes[id],trail=t17Trail.slice(Math.max(0,t17Position-4),t17Position+1);
    return '<header class="t17-title"><button type="button" data-t17-back aria-label="后退"'+(t17Position<1?' disabled':'')+'>←</button><button type="button" data-t17-forward aria-label="前进"'+(t17Position>=t17Trail.length-1?' disabled':'')+'>→</button><nav class="t17-trail" aria-label="来路">'+trail.map((s,i)=>'<a data-t17-step="'+(Math.max(0,t17Position-4)+i)+'" title="'+escape(s.label)+'" href="'+escape(s.hash)+'">'+escape(s.label)+'</a>').join('<span>›</span>')+'</nav><span class="t17-kind">'+t17Names[n.type]+'</span><h1 title="'+escape(n.signature||n.label)+'">'+escape(n.label)+'</h1>'+(['entry','task'].includes(n.type)&&!t17Graph.views[id].stats.up.function.reachable?'<span class="doc-state undocumented">'+(workbench.featureMode?'无功能归属':'无文档描述')+'</span>':n.status?docBadge(n.status):'')+'<button type="button" class="t17-more" data-t17-about>关于</button></header>';
  }
  function t17Stats(id) { return t21Stats(id); }
  function t17Color(e) { return e.certainty!=='certain'?'var(--tq-weak)':({function_entry:'var(--tq-weak)',binds_entry:'var(--tq-weak)',binds_method:'var(--tq-weak)',binds_table:'var(--tq-weak)',document_function:'var(--tq-weak)',function_depends_on:'var(--tq-callgrey)',handled_by:'var(--tq-callgrey)',calls:'var(--tq-callgrey)',implemented_by:'var(--tq-callgrey)',accesses:e.write?'var(--tq-write)':'var(--tq-read)',reads_config:'var(--tq-read)',registers:'var(--tq-callgrey)',exercises:'var(--tq-cover)'})[e.kind]||'var(--tq-callgrey)'; }
  function t17EdgeName(e) { if(e.kind==='function_depends_on')return '依赖 · 由代码调用推导'+(e.viaCallback?' · 经回调':'');return e.kind==='accesses'?(e.write?'写入'+(e.read?' / 读取':''):'读取'):(t17Rel[e.kind]||e.kind); }
  function t17EdgeDash(e) {return e.certainty!=='certain'?'5 4':e.kind.startsWith('binds_')||e.kind==='document_function'||e.kind==='function_entry'?'2 4':e.kind==='implemented_by'?'8 4':e.kind==='registers'?'6 4':e.kind==='exercises'?'2 5':e.kind==='accesses'&&!e.write?'5 5':'';}
  function t17Short(label,max=28) { return label.length<=max?label:label.slice(0,Math.ceil((max-1)/2))+'…'+label.slice(-Math.floor((max-1)/2)); }
  function t17StationLabel(n) {const at=n.label.lastIndexOf('#');return n.type==='method'&&at>0?t17Short(n.label.slice(0,at),11)+'#'+t17Short(n.label.slice(at+1),16):t17Short(n.label,23);}
  function t17Choose(id,scroll=true) {
    if(!t17Current||!t17Graph.nodes[id])return;
    const s=t17State(t17Current),aliases=typeof t20State==='function'?t20State(t17Current).layout?.aliases||{}:{};
    const next=t23Transition(s,{type:'select',id,aliases});if(next===s)return;Object.assign(s,next);t23Remember();
    const p=routePath(t17Graph,t17Current,id);p.nodes.forEach(x=>s.extra.add(x));s.extra.add(id);if(t17Graph.nodes[id].type==='test')s.tests=true;
    t19RefreshScope();t17Paint(false);t17SyncTree(id);
    if(scroll)$('#t19-scoped').scrollIntoView({block:'nearest'});
  }
  function t17SyncTree(id) {
    const n=t17Graph.nodes[id];
    if(['entry','task'].includes(n.type))explorerState.tab='api';
    else if(['function','section'].includes(n.type))explorerState.tab='business';
    explorerState.status='';renderExplorer();const explorer=$('#explorer');
    $('.explorer-tabs',explorer).insertAdjacentHTML('afterend','<div class="tree-selection">当前选中：'+escape(t17Names[n.type])+' · '+escape(n.label)+'</div>');
    const target=n.type==='section'?n.sectionKey:id;
    $$('[data-tree-item], [data-tree-key]',explorer).forEach(el=>{if(el.dataset.treeItem===target||el.dataset.treeItem===id||el.dataset.treeKey===target||el.dataset.treeKey===id){el.classList.add('selected');el.setAttribute('aria-current','true');let p=el.parentElement;while(p&&p!==explorer){if(p.tagName==='DETAILS')p.open=true;p=p.parentElement;}if(innerWidth>1000)el.scrollIntoView({block:'nearest'});}});
  }
  function t17Paint(initial=false) { return t20Paint(initial); }
  function t17Evidence(edge) {
    if(edge.kind==='function_depends_on'&&typeof t20dProof==='function'){const record=workbench.functionDependencies?.records[edge.functionDependencyIndex];if(record)return t20dProof(record);}
    const refs=edge.evidence?[edge.evidence]:edge.evidences||[];
    const evs=Array.isArray(refs)?refs:[refs];
    if(evs.length)return evs.map(ev=>ev.file?'<code>'+escape(ev.file)+':'+(ev.startLine||'?')+'</code> '+(own(sources,ev.file)?evidenceButton(ev):''):'').join(' ');
    const n=byID.get(edge.from)||byID.get(edge.to),ev=n&&nodeEvidence(n);
    return ev?'<span class="muted">节点位置（非独立边证据）</span> '+evidenceButton(ev):'<span class="muted">索引未记录源码位置</span>';
  }
  function t17List(ids) { return ids.length?ids.map(id=>'<div class="t17-related-row"><button type="button" data-t17-select="'+escape(id)+'">'+escape(t17Label(id))+'</button><a href="'+escape(t17Route(id))+'" data-t17-open="'+escape(id)+'">打开 ↗</a></div>').join(''):empty('索引未记录此类关联；不代表不存在。'); }
  function t17SectionIds(type) { return t19Scope().byType[type]||[]; }
  function t17FoldHTML(name,label,count) { const s=t17State(t17Current);return '<details class="t17-fold" id="t17-fold-'+name+'" data-t17-fold="'+name+'"'+(s.folds.has(name)?' open':'')+'><summary>'+label+' · '+count+'</summary><div class="t17-fold-body" data-t17-lazy="'+name+'"></div></details>'; }
  function t17RememberFold(el) { const s=t17State(t17Current);el.open?s.folds.add(el.dataset.t17Fold):s.folds.delete(el.dataset.t17Fold);t17FillFold(el); }
  function t17FillFold(el) { if(!el.open||el.dataset.initialized)return;t19FillFold(el); }
  function t17Detail(id) {
    t17Current=id;const s=t17State(id);
    // A previous selection never expands the new subject graph merely to show a hand.
    main.innerHTML='<section class="t17-map" aria-label="关联线路图"><div id="t19-stats"></div><div class="t17-map-scroll" id="t17-map-scroll" tabindex="0"></div>'+t23Footer()+'</section><div id="t19-scoped"></div>';
    t23Remember();
    t19RefreshScope();t17Paint(true);t17SyncTree(s.selected);
  }
  function t17Dialog(title,html) { $('#t17-dialog')?.remove();document.body.insertAdjacentHTML('beforeend','<dialog id="t17-dialog" class="t17-dialog"><button type="button" data-t17-close>关闭 ×</button><h2>'+escape(title)+'</h2>'+html+'</dialog>');$('#t17-dialog').showModal(); }
  function t17Compact() {
    const h=$('.page-heading,.graph-heading',main);if(!h)return;const title=$('h1',h)?.textContent||document.title,help=h.textContent;
    const controls=$('.graph-toolbar',h)?.outerHTML||'';h.outerHTML='<header class="t17-compact-heading"><h1>'+escape(title)+'</h1>'+controls+'<button type="button" data-t17-page-help="'+escape(help)+'">？</button></header>';
    $$('.stats .stat',main).forEach((card,i)=>{card.tabIndex=0;card.setAttribute('role','button');card.title='定位对应内容';card.dataset.t17Stat=String(i);});
  }
  // Repainting stations replaces SVG elements, so track trusted same-station
  // clicks rather than relying on the browser retaining an identical DOM target.
  let t17LastStationClick=null,t23LastDouble=null;
  document.addEventListener('click',event=>{
    const el=event.target.closest('[data-t17-node],[data-t17-select],[data-t17-center],[data-t17-expand],[data-t17-filter],[data-t17-card],[data-t17-back],[data-t17-forward],[data-t17-about],[data-t17-help],[data-t17-legend],[data-t17-close],[data-t17-reset],[data-t17-page-help],[data-t17-stat],[data-t17-open],[data-t17-step],[data-t17-tree-toggle]');
    if(el){
      if(el.hasAttribute('data-t17-tree-toggle')){const open=$('#explorer').classList.toggle('mobile-open');el.setAttribute('aria-expanded',String(open));return;}
      if(el.hasAttribute('data-t17-step')){event.preventDefault();history.go(Number(el.dataset.t17Step)-t17Position);return;}
      if(el.hasAttribute('data-t17-open')){event.preventDefault();t17Navigate(el.dataset.t17Open);return;}
      if(el.dataset.t17Node){const id=el.dataset.t17Node,now=performance.now(),first=t17LastStationClick,double=event.isTrusted&&event.detail>0&&first?.id===id&&now-first.at<450;if(double){t17LastStationClick=null;t23LastDouble={id,at:now};Object.assign(t17State(t17Current),first.before);t17Navigate(id,first.before.selected);}else{t17LastStationClick=event.isTrusted&&event.detail>0?{id,at:now,before:t23Snapshot()}:null;t17Choose(id,false);}return;}if(el.dataset.t17Select){t17Choose(el.dataset.t17Select);return;}if(el.dataset.t17Center){t17Navigate(el.dataset.t17Center);return;}
      if(el.hasAttribute('data-t17-back')){history.back();return;}if(el.hasAttribute('data-t17-forward')){history.forward();return;}
      if(el.hasAttribute('data-t17-close')){$('#t17-dialog').close();return;}
      if(el.hasAttribute('data-t17-about')){t17Dialog('关于此离线索引',(payload.deployment?'<p data-deployment-commit>页面提交：'+escape(payload.deployment.shortCommit)+'</p><p data-deployment-time>生成时间：'+escape(payload.deployment.generatedAt)+'</p>'+(payload.deployment.worktreeDirty?'<p>包含未提交的工作树更改。</p>':''):'')+'<p>语料仓库：'+escape(source.repo)+'</p><p>语料提交：'+escape(source.commit)+'</p><p>契约 '+escape(index.schemaVersion)+' · 分析器 '+escape(analyzer.name)+' '+escape(analyzer.version)+'</p><p>只展示索引与预计算事实；静态可达不等于运行时执行。'+(payload.privacy?.mode==='plugin'?'配置仅展示键名与位置；配置取值与配置默认值：插件版暂不展示；本机 Java 源码、诊断与表达式正常展示，不因此发送给模型。':'配置定义文件原样完整展示（含取值），分享前请复核敏感信息。')+'</p><a href="#about" data-t17-close>完整来源与边界 ↗</a>');return;}
      if(el.hasAttribute('data-t17-help')){t17Dialog('线路图操作','<p>固定文档、接口、代码、数据、测试、配置六大泳道，泳道内按层分子列。确定调用从左向右；接口与实现同层成组，回边不参与分层。测试覆盖等逆泳道关系保留原箭头，不把测试伪造成生产调用。</p><p>单击选中与路径联动；双击或“以它为中心”进入详情。悬停仅强调该节点直接连线及主体路径，不改变选中范围。Alt+← / Alt+→ 使用浏览器历史。</p><p>统计、卡片与下方全部分区跟随选中节点。点空白、回到主体或 Esc 恢复。泳道标题可收窄与恢复，+N 层展开真实后续调用；测试默认收起。宽度与字号优先于一屏看全，横向滚动或适应窗口（最小 11px），最多150节点。相关功能只展示既有共用记录：无方向，仅表示共用，不表示功能依赖。有向功能依赖独立按 function_depends_on 预计算：由代码调用推导，可在功能依赖折叠分区查看根、路径、调用位置与回调 trigger。</p>');return;}
      if(el.hasAttribute('data-t17-legend')){t17Dialog('线路图图例','<p>默认浅灰细线；选择后相关路径用主色、箭头与关系名强调，其余约30%透明。写入为橙色2px实线，实心箭头指向表；读取为蓝色1.5px虚线，箭头从表指向方法；读写未判定为灰色点线、无箭头。淡化时仍保留读写颜色。读箭头只改变展示，不改变原始索引或可达统计。测试覆盖保持测试指向方法。</p><p>醒目程度：页面主体（主色实心、白字、阴影） &gt; 当前选中（主色3px粗框、浅主色底） &gt; 上一次查看（仅小灰角标，节点样式不变）。上游冷色、下游暖色与上方统计色块一致；同时为上下游时优先上游色。同层细框组合为接口与实现。相关功能用无箭头虚线标注共用数据 / 共用方法：无方向，仅表示共用。功能依赖为有向实线箭头，标注 derived:function_depends_on、由代码调用推导；经过 registers 的路径另标经回调。静态可达与测试关联均不表示运行时已执行。</p>');return;}
      if(el.hasAttribute('data-t17-page-help')){t17Dialog('页面说明','<p>'+escape(el.dataset.t17PageHelp)+'</p>');return;}
      if(el.hasAttribute('data-t17-stat')){const label=el.textContent,href=/诊断/.test(label)?'#diagnostics':/配置/.test(label)?'#configs':/测试/.test(label)?'#tests':/方法/.test(label)?'#methods':/表/.test(label)?'#tables':/文档|章节/.test(label)?'#docs':/未归属/.test(label)?'#unassigned':'#entries';location.hash=href;return;}
      if(!t17Current)return;const s=t17State(t17Current),v=t17Graph.views[t17Current];
      if(el.hasAttribute('data-t17-filter')){s.filter=s.filter===el.dataset.t17Filter?null:el.dataset.t17Filter;t17Paint();const canvas=$('#t17-map-scroll'),match=s.filter&&$$('.t17-station',canvas).find(e=>!e.classList.contains('dim')&&t17Graph.nodes[e.dataset.t17Node].type===s.filter);if(match){const p=match.transform.baseVal.consolidate().matrix;canvas.scrollLeft=Math.max(0,p.e-canvas.clientWidth/2+104);canvas.scrollTop=Math.max(0,p.f-canvas.clientHeight/2+19);}canvas.scrollIntoView({block:'nearest'});return;}
      if(el.hasAttribute('data-t17-reset')){Object.assign(s,t23Transition(s,{type:'select',id:t17Current}));t23Remember();s.filter=null;s.extra.clear();s.tests=false;s.scroll=null;t20Reset(t17Current);t19RefreshScope();t17Paint(true);t17SyncTree(t17Current);return;}
      if(el.hasAttribute('data-t17-card')){const fold=$('#t17-fold-'+el.dataset.t17Card);fold.open=true;t17FillFold(fold);fold.scrollIntoView({block:'start'});return;}
      if(el.hasAttribute('data-t17-expand')){const lane=Number(el.dataset.t17Expand),types=t17Lanes[lane][1];if(lane===5){s.tests=true;(v.collapsedTestIds||[]).forEach(x=>s.extra.add(x));}const all=new Set([...v.ids,...s.extra]),candidates=Object.entries({...v.up,...v.down}).filter(([x])=>!all.has(x)&&types.includes(t17Graph.nodes[x]?.type)),next=Math.min(...candidates.map(([,d])=>d));candidates.filter(([,d])=>d===next).forEach(([x])=>{routePath(t17Graph,t17Current,x).nodes.forEach(y=>s.extra.add(y));s.extra.add(x);});t17Paint();return;}
    }
    const anchor=event.target.closest('a[data-node-link]');if(anchor&&t17Current&&functions[t17Current]&&t17Graph.nodes[anchor.dataset.nodeLink]){event.preventDefault();event.stopImmediatePropagation();t17Choose(anchor.dataset.nodeLink);}
  },true);
  document.addEventListener('dblclick',event=>{const n=event.target.closest('[data-t17-node]');if(n&&!(t23LastDouble?.id===n.dataset.t17Node&&performance.now()-t23LastDouble.at<500))t17Navigate(n.dataset.t17Node);});
  document.addEventListener('keydown',event=>{
    if(event.altKey&&event.key==='ArrowLeft'){event.preventDefault();history.back();}if(event.altKey&&event.key==='ArrowRight'){event.preventDefault();history.forward();}
    const el=event.target.closest('[data-t17-node],[data-t17-expand],[data-t17-stat]');if(el&&(event.key==='Enter'||event.key===' ')){event.preventDefault();el.click();}
  });
'''

ROUTE_JS = r'''
  function renderRoute() {
    if(!location.hash||location.hash==='#functions') {const first=(workbench.functionOrder||Object.keys(functions))[0];history.replaceState(null,'',first?route('function',first):'#all-functions');}
    const rawFragment=location.hash.slice(1),fragment=rawFragment.split('?')[0],query=new URLSearchParams(rawFragment.includes('?')?rawFragment.slice(rawFragment.indexOf('?')+1):''),slash=fragment.indexOf('/');let page=slash<0?fragment:fragment.slice(0,slash),id;
    try{id=slash<0?null:decodeURIComponent(fragment.slice(slash+1));}catch(_){kitUseShell(false);renderMissing(fragment);kitRenderTopBar(page);document.title='按图寻源 · 未找到主体';return;}
    const center=page==='doc'?'section:'+id:id;
    main.dataset.page=page;main.dataset.id=id||'';main.dataset.routeId=id||'';
    t17Current=null;t17LastStationClick=null;closeSource();t17History(t17Graph.nodes[center]?center:null);
    $$('#navigation a').forEach(a=>a.classList.toggle('active',a.dataset.nav===(['graph','docs','doc','material','diagnostics'].includes(page)?['doc','material'].includes(page)?'docs':page:'functions')));
    $('#explorer').classList.remove('t17-global-explorer','mobile-open');
    if(t17Graph.nodes[center]&&t17Graph.views[center])t17Detail(center);
    else if(page==='docs'||(page==='doc'&&workbench.featureMode)) {renderExplorer();t17RenderDocuments(id);}
    else if(page==='material'){renderExplorer();t26RenderMaterial(id,Number(query.get('line')||1),Number(query.get('end')||query.get('line')||1));}
    else if(page==='graph'){if(id==='data')t21RenderGlobal();else if(id==='dependencies'){t20dRenderGlobal();$('.t20d-view-switch',main)?.insertAdjacentHTML('beforeend',t21GlobalLink());}else{renderGraph(null);$('#explorer').classList.add('t17-global-explorer');const d=$('.graph-filters-panel');if(d)d.open=false;t17Compact();t21InstallGlobalMode();}}
    else {renderExplorer();const node=byID.get(id);
      if(page==='all-functions')renderFunctions();else if(page==='entries')renderHome();else if(page==='methods')renderMethods();else if(page==='tables')renderTables();else if(page==='tests')renderTests();else if(page==='configs')renderConfigs();else if(page==='files')renderFiles();else if(page==='file'&&fileNames.includes(id))renderFile(id);else if(page==='unassigned')renderUnassigned();else if(page==='about')renderAbout();else if(page==='diagnostics'){renderDiagnostics(id);main.insertAdjacentHTML('beforeend',t23Provenance()+'<details class="t17-fold"><summary>Lombok 配置溯源 · '+(source.lombokConfigs||[]).length+'</summary><div class="t17-fold-body">'+(source.lombokConfigs||[]).map(c=>'<p><code>'+escape(c.file)+'</code><br><code>sha256 '+escape(c.sha256)+'</code></p>').join('')+'</div></details>');}else if(page==='rule'&&node)main.innerHTML=renderRule(node);else renderMissing(id||page);t17Compact();
    }
    if(!main.querySelector('[data-t87-project-boundaries]')) {const boundary=t87ProjectBoundaryNotice();if(boundary)main.insertAdjacentHTML('afterbegin',boundary);}
    if(innerWidth<=1000)$('#explorer').scrollTop=0;
    kitRenderTopBar(page);
    document.title='按图寻源 · '+(t17Graph.nodes[center]?t17Label(center):({functions:'功能浏览','all-functions':'功能浏览',graph:'关系图谱',docs:'参考材料',doc:'参考材料',material:id,diagnostics:'诊断',about:'索引与边界',files:'原始文件',file:id,entries:'功能接口',methods:'方法目录',tables:'数据表',tests:'测试关联',configs:'配置',unassigned:'未归类'})[page]||page);window.scrollTo(0,0);
    if(page==='diagnostics'&&query.get('section')==='evidence-check')kitScrollEvidence();
  }
'''


PLUGIN_HISTORY_JS = r'''
  function t52ReplaceHistoryState(state,title,hash) {
    // srcDoc inherits its parent's baseURI but owns an opaque about:srcdoc URL.
    // A relative #fragment would resolve against that unrelated parent URL.
    try {
      const url=new URL(location.href);url.hash=hash;
      history.replaceState(state,title,url.href);
    } catch(_) {
      // Some sandbox engines also reject the absolute URL. Fragment navigation
      // stays within this document; the URL-less write preserves caller state.
      if(location.hash!==hash)location.hash=hash;
      try {history.replaceState(state,title);}catch(_) {}
    }
  }
'''


def plugin_history_template(template):
    """Adapt only plugin renders; historical 8317 templates stay byte-identical."""
    anchor = '  function renderRoute() {'
    if template.count('history.replaceState(') != 4 or template.count(anchor) != 1:
        raise ValueError('Expected linked history routes for the plugin viewer')
    if __package__:
        from .plugin_navigation import plugin_navigation_template
    else:
        from plugin_navigation import plugin_navigation_template
    adapted = template.replace('history.replaceState(', 't52ReplaceHistoryState(').replace(
        anchor, PLUGIN_HISTORY_JS + '\n' + anchor, 1)
    return plugin_navigation_template(adapted)


def linked_template(base):
    result = base.replace('</style>', DOCUMENT_CSS + LINKED_CSS + SELECTION_CSS + COLUMN_CSS + LAYERED_CSS + DEPENDENCY_CSS + DATA_FLOW_CSS + DETAIL_CSS + '\n</style>')
    result = result.replace('  function renderExplorer() {', '  function t17BaseExplorer() {')
    start = result.index('  function renderRoute() {')
    end = result.index('\n  let lastSourceTrigger', start)
    result = result[:start] + DOCUMENT_JS + ROUTE_PURE_JS + SELECTION_PURE_JS + DETAIL_STATE_JS + DETAIL_JS + LINKED_JS + SELECTION_JS + COLUMN_JS + LAYERED_PURE_JS + LAYERED_JS + DEPENDENCY_JS + DATA_FLOW_JS + ROUTE_JS + result[end:]
    # Detail source is explicit, not an automatic panel stealing map width.
    result = result.replace("      if (evidence && own(sources,evidence.file)) openSource(evidence.file,evidence.startLine,evidence.endLine,nodeAnchor);", '')
    return result
