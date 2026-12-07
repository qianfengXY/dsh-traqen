"""Design-kit adapter, including T28's separate test coverage relation.

Design-owned assets are read verbatim, never rewritten.

The legacy stylesheet is scoped out of the kit subtree, including generic
button/input rules. Existing T17 folds retain their original stylesheet in a
separate scope. Page-owned scroll geometry is isolated in page_scroll; the
vendor asset bytes and visual styling remain unchanged.
"""
from pathlib import Path
import hashlib
import re

if __package__:
    from .preferences import PREFERENCES_JS
    from .relation_depth import RELATION_DEPTH_JS
    from .display_scope import DISPLAY_SCOPE_JS
    from .content_detail import CONTENT_DETAIL_JS
    from .below_map import BELOW_MAP_JS
    from .graph_search import GRAPH_SEARCH_JS
    from .selection_coverage import SELECTION_COVERAGE_JS
    from .top_bar import TOP_BAR_JS
    from .page_scroll import PAGE_SCROLL_JS, PAGE_SCROLL_CSS
    from .page_polish import PAGE_POLISH_CSS
else:
    from preferences import PREFERENCES_JS
    from relation_depth import RELATION_DEPTH_JS
    from display_scope import DISPLAY_SCOPE_JS
    from content_detail import CONTENT_DETAIL_JS
    from below_map import BELOW_MAP_JS
    from graph_search import GRAPH_SEARCH_JS
    from selection_coverage import SELECTION_COVERAGE_JS
    from top_bar import TOP_BAR_JS
    from page_scroll import PAGE_SCROLL_JS, PAGE_SCROLL_CSS
    from page_polish import PAGE_POLISH_CSS

KIT_DIR = Path(__file__).with_name('design_kit')
KIT_HASHES = {
    'detail-kit.css': '362867397868b93f0a53cf025ecc47838c47fe5072b01555eff0a7272e72429d',
    'detail-kit.js': 'e6113969bc608764ed28b1ae124aa098b878ca98fc518f556653bc2720d07e1b',
}


def kit_asset(name):
    data = (KIT_DIR / name).read_bytes()
    if hashlib.sha256(data).hexdigest() != KIT_HASHES[name]:
        raise ValueError('Design kit SHA-256 mismatch: ' + name)
    return data.decode('utf-8')


KIT_ADAPTER_JS = RELATION_DEPTH_JS + DISPLAY_SCOPE_JS + CONTENT_DETAIL_JS + BELOW_MAP_JS + GRAPH_SEARCH_JS + SELECTION_COVERAGE_JS + TOP_BAR_JS + PAGE_SCROLL_JS + r'''
  const kitTypes=['function','section','entry','task','method','table','config','test'];
  const kitLane={function:'doc',section:'doc',entry:'entry',task:'entry',method:'code',table:'data',config:'config',test:'test'};
  const kitStatuses={green:'ok',orange:'warn',gray:'none',ok:'ok',warn:'warn'};
  const kitEnabled=new Set(['ok','warn','none']);
  const kitAnchors=new Map(),kitClasses=new Map();
  let kitActive=false,kitModel=null,kitLastClick=null,kitLastDouble=null;
  let kitResizeObserver=null,kitResizeTimer=null,kitObservedCanvas=null;
  // Depth belongs to this live page session, not localStorage: reload starts all.
  let t31Depth='all',kitPanelOpen=t31PanelRead(()=>globalThis.TraqenPrefs.storage);
  let kitPanelWidth=t34PanelWidthRead(()=>globalThis.TraqenPrefs.storage),kitSplitter=null,kitDragFrame=0;
  // Kit 1.13.0 owns detail tables, panel geometry, line filters and source tree.
  function kitSyncSplitter(){
    if(!kitPanelOpen){$('.tq-splitter',main)?.remove();kitSplitter=null;return;}
    kitSplitter=TraqenKit.renderSplitter(main,{width:kitPanelWidth,onResize:()=>{
      // Native grid width tracks every pointer frame. A single anchored layout
      // preview omits crossing-search trials; release does the complete layout.
      // Kit may deliver its last queued resize frame after pointerup. Never
      // let that stale preview overwrite the committed optimized layout.
      if(!$('.tq-splitter.dragging',main))return;
      if(!kitDragFrame)kitDragFrame=requestAnimationFrame(()=>{kitDragFrame=0;if($('.tq-splitter.dragging',main))t20Paint(false,false,true);});
    },onCommit:width=>{
      cancelAnimationFrame(kitDragFrame);kitDragFrame=0;
      kitPanelWidth=t34PanelWidthWrite(()=>globalThis.TraqenPrefs.storage,width);t20Paint(false,true);
    }});
  }
  window.addEventListener('resize',()=>{if(kitActive){kitSyncSplitter();t63SyncChrome();const canvas=$('#t17-map-scroll');if(canvas&&kitModel){const size=kitCanvasSize(canvas);if(size.availableWidth!==kitModel.availableWidth||size.availableHeight!==kitModel.availableHeight)t20Paint(false,true);}}});
  function kitFullScope(id=t17State(t17Current).selected){
    if(!t19ScopeCache.has(id))t19ScopeCache.set(id,t32DisplayScope(t17Graph,t62SelectionScope(t17Graph,id)));
    return t48cScope(t17Graph,t17Current,id,t19ScopeCache.get(id));
  }
  function t19Scope(id=t17State(t17Current).selected){return t32DisplayScope(t17Graph,t48cScope(t17Graph,t17Current,id,t31LimitScope(t17Graph,id,t31Depth,kitFullScope(id))));}
  function kitPanel(reset=false){
    kitDetailSelect();
    const aside=kitDetailHost();main.classList.toggle('with-detail',kitPanelOpen);
    if(kitPanelOpen){
      // Reattach the very same host after close/open or a route's main.clear.
      // The kit keys file-tree expansion/collapse state by this DOM element.
      if(aside.parentNode!==main)main.append(aside);
      kitRenderDetail(aside,reset);
    }else aside.remove();
    kitSyncSplitter();
    // Association lists and diagnostics stay below the map, never in aside.
  }
  function kitSetDepth(value,custom=false){
    const max=t31DepthDistances(t17Graph,t17State(t17Current).selected).maxDistance;
    const next=custom?t32ClampDepth(value,max):t31NormalizeDepth(value);if(next===t31Depth)return;
    t31Depth=next;t17State(t17Current).relationDepth=t31Depth;t23Remember();t19RefreshScope();t20Paint(false,true);
  }
  function kitHandCanReveal(id){
    if(!t17Graph.nodes[id])return false;
    const {aliases}=t32DisplayModel(t17Graph),display=x=>aliases.get(x)||x;
    const scope=kitFullScope(t17Current),state=t17State(t17Current),target=display(id);
    // A selection can follow a shared neighbour beyond the subject's directed
    // scope. Already drawn/explicitly revealed nodes still belong to this map.
    const known=[t17Current,state.selected,...scope.ids,...state.extra,...(kitModel?.nodes||[]).map(node=>node.id)];
    return known.some(x=>display(x)===target)||kitRelationPath(t17Current,id).nodes.length>0;
  }
  function kitHandJump(id,role){
    const notice=$('#kit-hand-notice');
    if(notice){notice.hidden=true;notice.textContent='';}
    if(!kitHandCanReveal(id)){
      if(notice){notice.textContent=role==='previous'?'上一次查看的节点不在当前图中':'当前查看的节点不在当前图中';notice.hidden=false;}
      return;
    }
    // Same selection path as an undrawn list row: open its lane, reveal capped
    // code layers, follow details/list/history and focus without navigation.
    kitLastClick=null;t33Choose(id);
  }
  function kitMapBar(){
    // Toolbar and map live under the persistent kitShell (.tq-app). The kit
    // owns tq-hide-* on that shell; repainting replaces descendants, not it.
    const target=$('#kit-mapbar');if(!target)return;
    const selected=t17State(t17Current).selected,max=t31DepthDistances(t17Graph,selected).maxDistance;
    // Removing a focused number input can synchronously dispatch change while
    // kit.clear is removing children. Defer custom commits beyond that render;
    // kitSetDepth's same-value guard coalesces Enter + implicit blur/change.
    TraqenKit.renderMapBar(target,{depth:{value:t31Depth,options:['1','2','all'].map(value=>({value,label:value==='all'?'全部':value+' 层',disabled:value!=='all'&&Number(value)>max})),custom:{value:t31Depth!=='all'&&Number(t31Depth)>=3?Number(t31Depth):null,max,onChange:value=>queueMicrotask(()=>kitSetDepth(value,true))},note:t31Depth==='all'?undefined:'只显示与当前选中节点相隔 '+t31Depth+' 层以内的上下游',onChange:value=>kitSetDepth(value)},stats:kitMapStats(selected),legend:{hands:{current:{name:t33Short(selected),onClick:()=>kitHandJump(selected,'current')},previous:t17State(t17Current).previous?{name:t33Short(t17State(t17Current).previous),onClick:()=>kitHandJump(t17State(t17Current).previous,'previous')}:null},onHelp:t33Help,onFit:()=>t20Paint(false,true)},panel:{open:kitPanelOpen,onToggle:open=>{kitPanelOpen=t31PanelWrite(()=>globalThis.TraqenPrefs.storage,open);kitPanel(true);kitMapBar();t20Paint(false,true);}}});
    // Page-owned legend note: no changes to the immutable design-kit assets.
    const legend=$('.tq-mapbar-legend',target);
    if(legend){const note=document.createElement('span');note.dataset.t59GapLegend='';note.textContent='?N 未确定调用';note.title='仅统计未知调用；可能漏画了线，不等于代码错误。点击节点上的 ?N 查看调用与源码。';legend.append(note);}
    $('.tq-help',target).dataset.t33Help='';
    $$('.tq-depth button',target).forEach((button,i)=>button.dataset.t31Depth=['1','2','all'][i]);
    $('.tq-switch',target).dataset.t31Panel='';
    // Kit intentionally parses integers permissively. Validate the original
    // field in capture phase before its handlers, restoring invalid edits.
    const input=$('.tq-depth-custom input',target),validate=event=>{
      if(event.type==='keydown'&&event.key!=='Enter')return;
      const value=input.value,number=Number(value);
      if(!/^\d+$/.test(value)||!Number.isSafeInteger(number)||number<1){event.preventDefault();event.stopImmediatePropagation();input.value=t31Depth!=='all'&&Number(t31Depth)>=3?t31Depth:'';}
    };
    input.addEventListener('change',validate,true);input.addEventListener('keydown',validate,true);
    input.addEventListener('blur',()=>{if(input.isConnected&&input.value===''&&t31Depth!=='all'&&Number(t31Depth)>=3)input.value=t31Depth;});
  }
  function kitDepthState(ui,depth=t31Depth){
    depth=t31NormalizeDepth(depth);if(depth==='all')return ui;
    // ALL keeps its original subject cache. Each finite mode owns its rows;
    // only logical layer numbers may be shared with the default ALL layout.
    ui.depthLayouts??=Object.create(null);
    return ui.depthLayouts[depth]??={levels:Number.MAX_SAFE_INTEGER};
  }
  function kitRememberRows(ui,model){
    ui.rows=Object.assign(ui.rows||Object.create(null),Object.fromEntries(model.nodes.map(n=>[n.id,n.row])));
    const layers=Object.fromEntries(Object.entries(model.logicalLayers||{}).map(([id,slot])=>[id,{...slot,...ui.rowReservations?.[id]}]));
    ui.rowReservations=Object.assign(ui.rowReservations||Object.create(null),layers,Object.fromEntries(Object.values(model.positions).map(p=>[p.id,{lane:p.laneIndex,layer:p.layer,row:p.row}])));
  }
  function kitMoreLayers(ui,model){
    // Release only this depth mode's ordering; neither another finite mode nor
    // ALL's default anchors/code cap may be changed by this action.
    const layout=kitDepthState(ui,model.relationDepth),subject=model.aliases[t17Current]||t17Current,rows=layout.rows||{},reservations=layout.rowReservations||{};
    layout.rows=Object.hasOwn(rows,subject)?{[subject]:rows[subject]}:{};
    layout.rowReservations=Object.hasOwn(reservations,subject)?{[subject]:reservations[subject]}:{};
    layout.levels=Number.MAX_SAFE_INTEGER;t20Paint(false,true);
  }
  function kitUnwatch(){
    kitResizeObserver?.disconnect();kitResizeObserver=null;kitObservedCanvas=null;
    clearTimeout(kitResizeTimer);kitResizeTimer=null;
  }
  function kitCanvasSize(canvas){
    // client/offset sizes round to integers; the flex box can be half a pixel
    // shorter. Subtract the measured native gutter from its fractional box,
    // not a guessed 15px, so viewport fill never creates a phantom scrollbar.
    const box=canvas.getBoundingClientRect();
    return t63CanvasSize(canvas,{availableWidth:Math.max(0,Math.floor(box.width-canvas.offsetWidth+canvas.clientWidth)),
      availableHeight:Math.max(0,box.height-canvas.offsetHeight+canvas.clientHeight)});
  }
  function kitWatch(canvas){
    if(kitObservedCanvas===canvas)return;kitUnwatch();kitObservedCanvas=canvas;
    kitResizeObserver=new ResizeObserver(()=>{
      clearTimeout(kitResizeTimer);
      kitResizeTimer=setTimeout(()=>{
        kitResizeTimer=null;
        if(!kitActive||!canvas.isConnected||!canvas.clientWidth||!canvas.clientHeight||$('.tq-splitter.dragging',main))return;
        const size=kitCanvasSize(canvas);
        if(size.availableWidth!==kitModel?.availableWidth||size.availableHeight!==kitModel?.availableHeight)t20Paint(false,true);
      },100);
    });
    kitResizeObserver.observe(canvas);
  }
  const kitHost=document.createElement('div');kitHost.className='kit-host';kitHost.hidden=true;
  const kitLegacy=document.createElement('div');kitLegacy.className='kit-legacy-host';
  const legacyBar=$('#page-topbar'),legacyApp=$('.app');legacyBar.before(kitLegacy);kitLegacy.append(legacyBar,legacyApp);
  const kitShell=document.createElement('div');kitShell.className='tq-app';kitShell.style.gridTemplateRows='auto minmax(0,1fr)';kitHost.append(kitShell);
  document.body.prepend(kitHost);
  function kitMove(el,parent,before=null){
    if(!kitAnchors.has(el)){const anchor=document.createComment('legacy position');el.before(anchor);kitAnchors.set(el,anchor);kitClasses.set(el,el.className);}
    parent.insertBefore(el,before);
  }
  function kitUseShell(enabled){
    if(!enabled){t33CloseHelp();kitClearGraphSearch();}
    const side=$('#explorer');
    if(enabled&&!kitActive){
      kitMove(legacyBar,kitShell);
      kitMove(side,kitShell);side.className='tq-side';
      kitMove(main,kitShell);main.className='tq-main';
      kitLegacy.hidden=true;kitHost.hidden=false;
    }else if(!enabled&&kitActive){
      kitUnwatch();
      for(const [el,anchor] of kitAnchors){anchor.after(el);el.className=kitClasses.get(el);}
      kitLegacy.hidden=false;kitHost.hidden=true;
    }
    kitActive=enabled;
  }
  function kitDirectTargets(){
    const subject=t17Current,targets=new Set([subject]);
    if(workbench.featureMode){
      for(const fn of Object.values(functions))if((fn.ownDirectBindings||[]).some(b=>b.target===subject))targets.add(fn.id);
      return targets;
    }
    // Only explicit bindings to the SUBJECT count. Shared implementation members
    // and the current inspection selection must never highlight every function.
    for(const e of t17Graph.edges){
      if(e.to!==subject||!['function_entry','function_method','function_table','binds_entry','binds_method','binds_table'].includes(e.kind))continue;
      targets.add(e.from);
    }
    return targets;
  }
  function kitTreeModel(){
    const targets=kitDirectTargets(),routes=new Map();
    const visible=item=>kitEnabled.has(kitStatuses[item.chainStatus]||'none')||(item.children||[]).some(visible);
    const current=item=>targets.has(item.functionId||item.id)||targets.has('section:'+item.sectionKey)||targets.has(item.sectionKey);
    const contains=item=>current(item)||(item.children||[]).some(contains);
    const row=(item,n)=>{
      const id=item.functionId||item.id,href=item.type==='function'?route('function',id):item.sectionKey?route('doc',item.sectionKey):t17Route(id);
      routes.set(id,href);
      return {id,n,title:item.label,status:kitStatuses[item.chainStatus]||'none',current:current(item),expanded:explorerState.open.has(item.id)?explorerState.open.get(item.id):workbench.featureMode?false:contains(item),href,
        subs:(item.children||[]).map((child,i)=>row(child,n+'.'+(i+1))).filter((_,i)=>visible(item.children[i]))};
    };
    let docs;
    if(explorerState.tab==='business')docs=(workbench.functionTree||[]).map((d,i)=>({id:d.id,n:String(i+1),title:d.label,count:(d.children||[]).length,expanded:explorerState.open.has(d.id)?explorerState.open.get(d.id):true,
      functions:(d.children||[]).map((f,j)=>row(f,(i+1)+'.'+(j+1))).filter((_,j)=>visible(d.children[j]))})).filter((_,i)=>!workbench.featureMode||visible(workbench.functionTree[i]));
    if(explorerState.tab==='business'&&workbench.featureMode&&(workbench.unassignedEntries||[]).length){
      const ids=workbench.unassignedEntries;docs.push({id:'unassigned',n:'',title:'未归属接口',count:ids.length,expanded:explorerState.open.get('unassigned')!==false,functions:ids.map(id=>{const node=t17Graph.nodes[id];routes.set(id,t17Route(id));return {id,n:'',title:node?.label||id,status:'none',current:id===t17Current,href:t17Route(id)};})});
    }
    if(explorerState.tab!=='business'){
      // Preserve all API scope/resource/entry content in kit rows. The kit has
      // just doc/function/sub levels; deeper API groups become separate docs.
      docs=[];
      const visit=(item,path)=>{
        const children=item.children||[];
        if(children.some(c=>['entry','task'].includes(c.type))){
          const functions=children.map((c,i)=>{
            const node=byID.get(c.id),f={id:c.id,n:'',title:c.relativeLabel||c.label,status:kitStatuses[c.chainStatus]||(['fresh','verified'].includes(c.status)?'ok':c.status==='undocumented'?'none':'warn'),current:c.id===t17Current,href:node?nodeRoute(node):t17Route(c.id)};
            routes.set(f.id,f.href);return f;
          }).filter(f=>kitEnabled.has(f.status));
          const title=[...path,item.label].filter((part,i,all)=>part&&part!==all[i-1]).reduce((text,part)=>!text?part:part.startsWith('/')&&text.startsWith('/')?text.replace(/\/$/,'')+part:text+' · '+part,'');
          docs.push({id:item.id,n:'',title,count:children.length,expanded:explorerState.open.get(item.id)!==false,functions});
        }else children.forEach(c=>visit(c,[...path,item.label]));
      };
      (workbench.apiTree||[]).forEach(d=>visit(d,[]));
    }
    return {docs,statusLabels:workbench.featureMode?{ok:'与代码一致',warn:'待更新',none:''}:undefined,onSelect:id=>{const href=routes.get(id);if(href)location.hash=href;},onToggleDoc:id=>{explorerState.open.set(id,explorerState.open.get(id)===false);renderExplorer();},onToggleFn:id=>{const find=node=>node.id===id||node.functionId===id?node:(node.children||[]).map(find).find(Boolean),item=(workbench.functionTree||[]).map(find).find(Boolean);const key=item?.id||id;explorerState.open.set(key,!(explorerState.open.has(key)?explorerState.open.get(key):(workbench.featureMode?false:item&&contains(item))));renderExplorer();}};
  }
  function renderExplorer(){
    if(!kitActive&&!workbench.featureMode){t17BaseExplorer();return;}
    const side=$('#explorer'),labels=workbench.featureMode?[['ok','与代码一致'],['warn','待更新']]:[['ok','链路可信'],['warn','待更新'],['none','无证据']];
    const tree='<div class="tq-seg"><button type="button" data-kit-tab="business" aria-pressed="'+(explorerState.tab==='business')+'">业务功能</button><button type="button" data-kit-tab="api" aria-pressed="'+(explorerState.tab==='api')+'">API 接口</button></div><div class="tq-legend-dots">'+labels.map(([s,label])=>'<button type="button" data-kit-status="'+s+'" aria-pressed="'+kitEnabled.has(s)+'"><span class="tq-dot '+s+'"></span>'+label+'</button>').join('')+'</div><div id="kit-tree"></div><p class="tq-side-note">默认展开到功能；点击箭头查看细分功能。</p>'+((workbench.unassignedEntries||[]).length?'<p class="tq-side-note"><a href="#unassigned">未归属接口 '+workbench.unassignedEntries.length+' ↗</a></p>':'');
    side.innerHTML=kitActive?tree:'<div class="kit-tree-surface">'+tree+'</div>';
    TraqenKit.renderTree($('#kit-tree'),kitTreeModel());
    if(explorerState.tab==='api')$$('[data-tree-item]',side).forEach(row=>{const node=byID.get(row.dataset.treeItem);if(node)row.title=node.protocol==='job'?(node.beanName||node.className||node.id):(node.httpMethod||'')+' '+(node.path||'');});
    $$('[data-kit-tab]',side).forEach(b=>b.onclick=()=>{explorerState.tab=b.dataset.kitTab;renderExplorer();});
    $$('[data-kit-status]',side).forEach(b=>b.onclick=()=>{const s=b.dataset.kitStatus;kitEnabled.has(s)?kitEnabled.delete(s):kitEnabled.add(s);renderExplorer();});
  }
  function t17SyncTree(){renderExplorer();}
  function kitStats(id){
    const totalScope=t32DisplayScope(t17Graph,t62SelectionScope(t17Graph,id)),scope=t32DisplayScope(t17Graph,t31LimitScope(t17Graph,id,t31Depth,totalScope)),types=kitTypes.filter(t=>t!=='test');
    if(t17Graph.nodes[id]?.type==='test'){
      const count=scope.coverage.targets.length;
      return {name:t17Label(id),title:'测试不在业务流上；直接覆盖 '+count+' 个方法。业务下游仅为背景，静态可达不代表验证了它。',up:{total:0,types:[],empty:'测试不在业务流上'},down:{label:'覆盖',empty:'无覆盖',total:count,types:[{label:'方法',count}]}};
    }
    const side=d=>({total:Object.keys(scope[d]).length,types:types.map(t=>({label:t17Names[t],count:scope.stats[d][t].reachable})),...(t31Depth==='all'?{}:{totalAll:Object.keys(totalScope[d]).length})});

    return {name:t17Label(id),title:t17Label(id)+'；'+['up','down'].map(d=>(d==='up'?'上游':'下游')+'：'+types.filter(t=>scope.stats[d][t].reachable).map(t=>t17Names[t]+' 直接 '+scope.stats[d][t].direct+' / 可达 '+scope.stats[d][t].reachable).join(' · ')).join('；'),up:side('up'),down:side('down')};
  }
  function kitMapStats(id){
    // Adapt the original counters without changing their display-node/depth or
    // test-subject semantics. The kit alone owns labels and compact rendering.
    const original=kitStats(id),side=direction=>{
      const value=original[direction],title=value.types.filter(t=>t.count).map(t=>t.label+' '+t.count).join(' · ');
      return {value:value.total,...(t31Depth==='all'?{}:{total:value.totalAll??value.total}),...(title?{title}:{})};
    };
    return {up:side('up'),down:side('down')};
  }
  // A coverage explanation may use a business-DOWN suffix only; routePath's
  // bidirectional certain-first choice is intentionally not repurposed here.
  function kitCoverageSuffix(start,end,aliases){
    const display=id=>aliases[id]||id,starts=Object.keys(t17Graph.nodes).filter(id=>display(id)===display(start)),ends=new Set(Object.keys(t17Graph.nodes).filter(id=>display(id)===display(end)));
    for(const certainOnly of [true,false]){
      const queue=[...starts],previous=new Map(starts.map(id=>[id,null]));let goal=null;
      for(let cursor=0;cursor<queue.length;cursor++){
        const source=queue[cursor];if(ends.has(source)){goal=source;break;}
        for(const ref of t17Graph.outgoing[source]||[]){
          const e=t17Graph.edges[ref];if(e.kind==='exercises'||e.mocked||t17Graph.nodes[e.to]?.type==='test'||certainOnly&&e.certainty!=='certain'||previous.has(e.to))continue;
          previous.set(e.to,[source,ref]);queue.push(e.to);
        }
      }
      if(goal!==null){const nodes=[goal],edges=[];let cursor=goal;while(previous.get(cursor)){const [source,ref]=previous.get(cursor);nodes.push(source);edges.push(ref);cursor=source;}return {nodes:nodes.reverse(),edges:edges.reverse(),certain:certainOnly};}
    }
    return null;
  }
  // Coverage paths are separate explanations, never business traversal results.
  function kitRelationPath(center,selected){
    const empty={nodes:[],edges:[],direction:null};
    if(center===selected)return empty;
    const test=t17Graph.nodes[center]?.type==='test'?center:t17Graph.nodes[selected]?.type==='test'?selected:null;
    if(!test)return routePath(t17Graph,center,selected);
    const other=test===center?selected:center,c=coverageScope(t17Graph,other);
    if(!c.direct.includes(test)&&!c.indirect.includes(test))return empty;
    const aliases=kitModel?.aliases||kitLayout(t17Graph,[]).aliases,display=id=>aliases[id]||id,range=['entry','task','function','section'].includes(t17Graph.nodes[other]?.type),choices=[];
    t17Graph.edges.forEach((e,i)=>{
      if(e.kind!=='exercises'||e.from!==test||e.mocked)return;
      const same=display(e.to)===display(other),p=same?empty:kitCoverageSuffix(range?other:e.to,range?e.to:other,aliases);
      if(!p)return;
      choices.push({nodes:[test,e.to,...p.nodes],edges:[i,...p.edges],direction:'cover',certain:e.certainty==='certain'&&(same||p.certain)});
    });
    choices.sort((a,b)=>Number(b.certain)-Number(a.certain)||a.edges.length-b.edges.length||a.edges[0]-b.edges[0]);
    return choices[0]||empty;
  }
  function kitEdge(e,g,scope,aliases={},subjectId=scope.id,subjectCoverage=scope.coverage,coverageContext=null){
    if(e.kind==='exercises'){
      const policy=coverageContext||t46gCoverageContext(t17Graph,subjectId),kind=policy.kind(e);if(!kind)return null;
      // A test SUBJECT retains its existing neutral validation background.
      const on=policy.testSubject?e.from===subjectId: true;
      return {...g,type:'cover',kind:e.kind,coverKind:kind,ai:false,provenance:t46dEdgeProvenance(e),path:null,on,ambiguous:false,mocked:false,title:(on?(kind==='direct'?'直接覆盖':'间接覆盖'):'覆盖背景（不代表覆盖本页主体）')+' · '+t17Label(e.from)+' → '+t17Label(e.to)};
    }
    const display=other=>aliases[other]||other;
    const semanticScope=t32DisplayScope(t17Graph,scope);
    const provenance=t46dEdgeProvenance(e),style=t23EdgeStyle({...e,from:display(e.from),to:display(e.to)},semanticScope,g),call=provenance.ai||['handled_by','calls','implemented_by','registers','reads_config','feature_child','function_entry','binds_method','binds_table'].includes(e.kind),weak=['document_function','function_method','function_table','binds_entry','describes','documents','document_binding','binds_config'].includes(e.kind);
    const type=call?'call':e.kind==='unknown'?'unknown':e.kind==='accesses'?(['read','write'].includes(e.operation)?e.operation:'unknown'):weak?'weak':null;
    if(!type)return null;
    // AI changes certainty (dash), not business direction: no fallback direction.
    const path=call?(style.direction==='upstream'?'up':style.direction==='downstream'?'down':null):null;
    return {...g,type,kind:e.kind,...(path?{path}:{}),ai:provenance.ai,provenance,on:style.onPath,ambiguous:e.certainty!=null&&e.certainty!=='certain',mocked:e.mocked===true,title:provenance.ai?provenance.title:t17EdgeName(e)+(e.certainty!=='certain'?' · 歧义':'')};
  }
  function kitNodeUnresolved(node){
    const members=node.members||[node.id];
    // A test's internal calls are not missing business associations. Keep its
    // original unresolved-call detail table, but never project a map badge.
    if(node.lane==='test'||node.type==='test'||members.every(id=>t17Graph.nodes[id]?.type==='test'))return null;
    return t47NodeBadge(members);
  }
  function kitBadgeAction(event){
    const badge=event.target.closest('[data-t59-unresolved-node]');if(!badge)return false;
    event.preventDefault();event.stopImmediatePropagation();kitLastClick=null;kitOpenUnresolved(badge.dataset.t59UnresolvedNode);return true;
  }
  function kitOpenUnresolved(id){
    kitDetailSetView('node');
    if(!kitPanelOpen)kitPanelOpen=t31PanelWrite(()=>globalThis.TraqenPrefs.storage,true);
    t17Choose(id,false);kitPanel(true);
    const section=$('[data-t47-unresolved-calls]',kitDetailHost());
    if(section){section.setAttribute('tabindex','-1');section.scrollIntoView({block:'nearest'});section.focus({preventScroll:true});}
  }
  function kitBindUnresolvedBadges(canvas,model){
    const nodes=new Map(model.nodes.map(node=>[node.id,node]));
    for(const element of $$('.tq-node[data-node]',canvas)){
      const badge=$('.gap',element),node=nodes.get(element.dataset.node);if(!badge||!node?.unresolved)continue;
      // Two sibling actions, not a button nested inside a button. The kit's
      // existing node click/keyboard listeners still handle the name action.
      const label=$('.m',element);
      if(label){element.setAttribute('role','group');element.tabIndex=-1;label.setAttribute('role','button');label.tabIndex=0;label.setAttribute('aria-label','查看节点 '+(node.title||node.main||node.id));}
      badge.title=node.unresolved.title;badge.setAttribute('role','button');badge.tabIndex=0;
      badge.setAttribute('aria-label',badge.title);badge.dataset.t59UnresolvedNode=node.id;
      const open=event=>{event.preventDefault();event.stopPropagation();kitOpenUnresolved(node.id);};
      badge.addEventListener('click',open);
      badge.addEventListener('dblclick',event=>{event.preventDefault();event.stopPropagation();});
      badge.addEventListener('keydown',event=>{if(event.key==='Enter'||event.key===' ')open(event);});
    }
  }
  function kitEntryOrder(){
    const result=[];const walk=item=>{if(['entry','task'].includes(item.type))result.push(item.id);(item.children||[]).forEach(walk);};
    (workbench.apiTree||[]).forEach(walk);return result;
  }
  function kitFocus(p,canvas,center=false){
    if(!p)return;const grow=TraqenKit.geometry.curGrow/2;
    const left=p.x-grow,right=p.x+p.width+grow,top=p.y-grow,bottom=p.y+p.height+grow;
    if(center){canvas.scrollLeft=t17Graph.nodes[t17Current]?.type==='test'?Math.max(0,(left+right-canvas.clientWidth)/2):t48InitialScroll(p,canvas.clientWidth,grow);canvas.scrollTop=0;}
    else {
      if(left<canvas.scrollLeft)canvas.scrollLeft=Math.max(0,left);else if(right>canvas.scrollLeft+canvas.clientWidth)canvas.scrollLeft=Math.max(0,right-canvas.clientWidth);
      canvas.scrollTop=0; // Vertical revealing belongs to the page, not canvas.
    }
    // On a narrow viewport the immutable kit shell can be wider than the
    // viewport itself. Native ancestor scrolling also reveals the current
    // node there, without changing any kit styles or its measured clientWidth.
    const node=$$('.tq-node[data-node]',canvas).find(node=>node.dataset.node===p.id);
    // The route renderer resets window scroll synchronously after t17Detail;
    // reveal on the next frame so that reset cannot undo mobile visibility.
    if(node)requestAnimationFrame(()=>{if(kitActive&&node.isConnected)t63RevealNode(node,center);});
  }
  function kitToggleTests(open) {
    if(!kitActive||!t17Current)return;const s=t17State(t17Current),ui=t20State(t17Current);
    s.tests=typeof open==='boolean'?open:!s.tests;s.tests?ui.collapsed.delete('test'):ui.collapsed.add('test');
    t20Paint(false);
  }
  // Claim only the live map's test control before historical background handlers.
  // Neither a fragment navigation nor a reset/fit/depth transition belongs here.
  window.addEventListener('click',event=>{
    const target=event.target?.closest?.('.tq-strip.test,.tq-pill.test');
    if(!target||!kitActive||!target.closest('#t17-map-scroll')||(event.button!=null&&event.button!==0))return;
    event.preventDefault();event.stopImmediatePropagation();kitLastClick=null;
    kitToggleTests(target.hasAttribute('data-t48-indirect')?true:undefined);
  },true);
  function kitTestControls(canvas,model,hiddenDirect,onDirect,onIndirect){
    const plane=$('.tq-plane',canvas),lane=model.lanes.find(l=>l.key==='test');if(!plane||!lane)return;
    if(hiddenDirect>0&&!lane.collapsed){
      const line=document.createElement('div');line.className='tq-layer test';line.style.left=(lane.x+8)+'px';
      const more=document.createElement('a');more.href='#';more.textContent='还有 '+hiddenDirect+' 个直接测试';more.dataset.t48DirectMore='';
      more.addEventListener('click',event=>{event.preventDefault();onDirect();});line.append(more);plane.append(line);
    }
    if(model.indirectExpanded&&!model.selectedCoverage?.indirect.length){const note=document.createElement('div');note.className='t69-tests-empty';note.textContent='当前选中节点无间接测试 · 展开设置保留';Object.assign(note.style,{position:'absolute',left:(lane.x+10)+'px',top:(58+(model.testIds?.length||0)*56)+'px',width:(lane.w-20)+'px',fontSize:'12px',color:'var(--tq-muted)'});plane.append(note);}
    const strip=model.indirectTestStrip;if(!strip)return;
    const button=document.createElement('button');button.type='button';button.className='tq-strip test';
    button.style.left=(strip.x+Math.round((strip.w-32)/2))+'px';button.textContent='间接 '+strip.count;
    button.setAttribute('aria-label','展开间接测试 · '+strip.count);button.dataset.t48Indirect='';button.addEventListener('click',onIndirect);plane.append(button);
    const note=document.createElement('div');note.className='tq-strip-note';note.style.left=strip.x+'px';note.style.width=strip.w+'px';note.style.lineHeight=strip.w+'px';note.textContent='已收起 · 点击展开';plane.append(note);
  }
  function kitLeftLaneContinuation(canvas,model,testSubject=false){
    const viewport=canvas.parentElement;if(!viewport?.classList.contains('t48-map-viewport'))return;
    let button=$('[data-t48-left-lane]',viewport);const lane=model.lanes[0];
    const visible=!testSubject&&lane&&!lane.empty&&lane.w>0&&canvas.scrollLeft>=lane.x+lane.w;
    if(!visible){if(button)button.hidden=true;return;}
    if(!button){
      button=document.createElement('button');button.type='button';button.dataset.t48LeftLane='';
      button.style.left='6px';button.style.zIndex='3';button.title='向左查看';
      button.addEventListener('click',()=>{canvas.scrollLeft=0;button.hidden=true;canvas.onscroll?.();});viewport.append(button);
    }
    button.className='tq-strip '+lane.key;button.textContent=lane.name+' '+lane.count;
    button.setAttribute('aria-label',lane.name+' '+lane.count+' · 向左查看');button.hidden=false;
  }
  function kitCoverageMoreBounds(canvas,frame){
    const plane=$('.tq-plane',canvas);if(!plane)return [];
    const origin=plane.getBoundingClientRect(),headers=$$('.tq-layer.code',plane);
    return (frame.lanes.find(l=>l.key==='code')?.layers||[]).filter(l=>l.more).flatMap(layer=>{
      const header=headers.find(el=>el.textContent.startsWith(layer.label)),link=header?.querySelector('a');if(!link)return [];
      const r=link.getBoundingClientRect();return [{layer:layer.layer,x:r.left-origin.left,y:r.top-origin.top,width:r.width,height:r.height}];
    });
  }
  function kitSelectedCoverageLane(canvas,model,policy){
    const lane=model.lanes.find(l=>l.key==='test');if(!lane?.collapsed)return;
    const button=$('.tq-strip.test',canvas);if(!button)return;
    button.textContent=t48cCoverageLabel(policy);button.title=button.textContent;
    button.setAttribute('aria-label',button.textContent+' · 展开间接测试');button.dataset.t48cCoverage='';
  }
  function t20Paint(initial=false,fit=false,preview=false){
    const id=t17Current,canvas=$('#t17-map-scroll');if(!kitActive||!id||!canvas)return;
    const s=t17State(id),ui=t20State(id),v=t62SubjectView(t17Graph,id),selected=s.selected||id,fullScope=t48cScope(t17Graph,id,selected,t62SelectionScope(t17Graph,selected)),scope=t48cScope(t17Graph,id,selected,t31LimitScope(t17Graph,selected,t31Depth,fullScope)),finite=t31Depth!=='all',path=kitRelationPath(id,selected),old={x:canvas.scrollLeft,y:canvas.scrollTop};
    ui.visited=true;
    const previous=kitModel?.positions?.[kitModel.aliases[selected]||selected],visible=previous&&previous.x-6>=old.x&&previous.x+previous.width+6<=old.x+canvas.clientWidth&&t63VisiblePosition(previous,canvas);
    const memberAliases=t32DisplayModel(t17Graph).aliases;
    const all=new Set([id,selected,...path.nodes,...v.ids,...Object.keys(v.up),...Object.keys(v.down),...s.extra].map(other=>memberAliases.get(other)||other));
    // Test semantics follow inspection; the page's business frame stays fixed.
    const subjectScope=t62SelectionScope(t17Graph,id),coveragePolicy=t48cCoverageForScope(t48cCoverage(t17Graph,id,selected),scope),subjectCoverage=coveragePolicy.coverage,testIds=new Set([...subjectCoverage.direct,...subjectCoverage.indirect]);
    for(const x of [id,selected])if(t17Graph.nodes[x]?.type==='test')testIds.add(x);
    if(ui.coverageSelection!=null&&ui.coverageSelection!==selected)ui.directTestsExpanded=false;ui.coverageSelection=selected;
    const evidenceAliases=t32DisplayModel(t17Graph).aliases;
    const evidenceChain=t48EvidenceChain(t17Graph,id,evidenceAliases);
    const potentialCoverage=t17Graph.edges.filter(e=>e.kind==='exercises'&&testIds.has(e.from)&&coveragePolicy.kind(e));
    const realDirectIds=new Set(potentialCoverage.filter(e=>coveragePolicy.kind(e)==='direct').map(e=>e.from));
    const orderedDirect=t48DirectTests(t17Graph,subjectCoverage.direct.filter(x=>realDirectIds.has(x)),true),shownDirect=new Set(t48DirectTests(t17Graph,orderedDirect,ui.directTestsExpanded));
    const coverageEdgeIndexes=coveragePolicy.testSubject?undefined:t17Graph.edges.flatMap((e,i)=>coveragePolicy.kind(e)?[i]:[]);
    const coverage=coveragePolicy.testSubject?potentialCoverage.filter(e=>e.from===coveragePolicy.id||s.tests):potentialCoverage.filter(e=>coveragePolicy.kind(e)==='direct'?shownDirect.has(e.from):s.tests);
    const allCoverageTargets=new Set(coverage.map(e=>e.to).filter(x=>t17Graph.nodes[x]?.type==='method'));
    // Geometry-only reservations keep existing main columns stable when the
    // test lane introduces auxiliary endpoints; scope/cap/counts are unchanged.
    const reserveCodeIds=finite?[]:[...new Set(potentialCoverage.map(e=>e.to).filter(x=>t17Graph.nodes[x]?.type==='method'))];
    const fullCandidates=[...new Set([...all,...evidenceChain])].filter(x=>t17Graph.nodes[x]&&t17Graph.nodes[x].type!=='test');
    const allowed=finite?t31BusinessIds(t17Graph,selected,t31Depth):null;
    const eligibleTests=finite?t31VisibleTests(t17Graph,subjectCoverage,allowed,[id,selected].filter(x=>t17Graph.nodes[x]?.type==='test')):testIds;
    const shownTests=coveragePolicy.testSubject?eligibleTests:new Set([...eligibleTests].filter(x=>shownDirect.has(x)||s.tests&&subjectCoverage.indirect.includes(x)));
    const coverageTargets=finite?new Set([...allCoverageTargets].filter(x=>allowed.has(x))):allCoverageTargets;
    const directCoverageTargets=coverage.filter(e=>coveragePolicy.kind(e)==='direct').map(e=>e.to).filter(x=>!finite||allowed.has(x));
    const protectedEvidence=coveragePolicy.testSubject?[]:[...evidenceChain.filter(x=>!finite||allowed.has(x)),...shownDirect,...directCoverageTargets];
    const candidates=finite?[...allowed].filter(x=>t17Graph.nodes[x]?.type!=='test'):fullCandidates;
    // Keep the existing scope and ordinary cap, but never cap away a real
    // business direct neighbour of the PAGE subject; tests are a side relation.
    const directAliases=t32DisplayModel(t17Graph).aliases,subjectAlias=directAliases.get(id)||id;
    const directAllowed=new Set([...candidates,...shownTests]),subjectDirectIds=new Set();
    for(const edge of t31DrawingEdges(t17Graph)){
      if(edge.mocked||edge.kind==='exercises'||edge.kind==='function_depends_on'||!t28BusinessEdge(t17Graph.nodes,edge))continue;
      const a=directAliases.get(edge.from)||edge.from,b=directAliases.get(edge.to)||edge.to;
      const other=a===subjectAlias?edge.to:b===subjectAlias?edge.from:null;
      if(other&&directAllowed.has(other))subjectDirectIds.add(other);
    }
    const defaultCodeIds=finite?candidates:[...new Set([...candidates.slice(0,150),...subjectDirectIds,...protectedEvidence.filter(x=>t17Graph.nodes[x]?.type!=='test')])];
    const ids=[...new Set([...defaultCodeIds,...shownTests,...coverageTargets])];
    const fn=functions[id],order=fn?fn.entries:kitEntryOrder(),collapsed=new Set(ui.collapsed);if(s.tests)collapsed.delete('test');
    const baseOptions={geometry:TraqenKit.geometry,center:id,selected,coverageEdgeIndexes,evidenceIds:protectedEvidence,collapsedIndirectCount:!coveragePolicy.testSubject&&!s.tests&&shownDirect.size?subjectCoverage.indirect.length:0,reserveCodeIds,defaultCodeIds,stableTestWindow:true,fixedCodeLayers:s.tests?ui.closedTestCodeLayers:undefined,fixedCodeLevels:s.tests?ui.closedTestCodeLevels:undefined,fixedCodeWidth:s.tests?ui.closedTestCodeWidth:undefined,entryOrder:order,collapsedLanes:[...collapsed],testCount:testIds.size,testOrder:[...new Set([...orderedDirect,...subjectCoverage.indirect,...testIds])],testDirectIds:[...subjectCoverage.direct]};
    const layout=kitDepthState(ui);
    // A depth change is an explicit request for a fresh compact projection.
    // Repaints within that depth keep their anchors, and ALL is never reset.
    if(ui.depthMode!==t31Depth){if(finite){delete layout.rows;delete layout.rowReservations;}ui.depthMode=t31Depth;}
    let reservations=layout.rowReservations||{};
    if(finite){
      // Preserve ALL's logical layer labels, never its physical rows. A fresh
      // finite subject needs only a cheap layer pass, not an ALL drawing/layout.
      const canonicalIds=[...new Set([...fullCandidates.slice(0,150),...testIds,...allCoverageTargets])];
      const seed=ui.rowReservations||ui.depthLayerSeed||(ui.depthLayerSeed=kitLayout(t17Graph,canonicalIds,{...baseOptions,logicalLayersOnly:true}).logicalLayers);
      const layers=Object.fromEntries(Object.entries(seed).map(([key,slot])=>[key,{lane:slot.lane,layer:slot.layer}]));
      reservations={...layers,...reservations};
    }
    const options={...baseOptions,includeCenter:!finite,compactDepth:finite,codeDepthDistances:finite?t31DepthDistances(t17Graph,selected):null,maxCodeLayers:layout.levels,rowAnchors:layout.rows||{},rowReservations:reservations,resizePreview:preview,fitPanelLanes:kitPanelOpen,expandedLanes:[...(ui.expandedLanes||[])]};
    // Stats/foot may wrap and change canvas height. Measure their real result,
    // then converge after native scrollbars consume clientWidth/clientHeight.
    // Never reserve guessed pixels or enlarge the plane beyond the lane sum.
    kitGraphSearch?.clear();
    if(!preview){kitMapBar();kitRenderGraphSearch();}
    let model,frame,retainedContentHeight=0;
    const frameKey=JSON.stringify([t31Depth,layout.levels??3,kitPanelOpen,Math.round(canvas.getBoundingClientRect().width),[...collapsed].filter(x=>x!=='test').sort(),[...(ui.expandedLanes||[])].filter(x=>x!=='test').sort()]);
    const frozenFrame=layout.coverageFrame?.key===frameKey?layout.coverageFrame.model:null;
    const adaptiveFeature=!finite&&Number(ui.levels??3)===3;
    for(let pass=0;pass<4;pass++){
      frame=frozenFrame||kitLayout(t17Graph,ids,{...options,...kitCanvasSize(canvas)});
      model=t48cProjectTests(t17Graph,frame,coveragePolicy,{selected,indirect:s.tests,expanded:ui.directTestsExpanded,moreAnchors:kitCoverageMoreBounds(canvas,frame),availableHeight:kitCanvasSize(canvas).availableHeight});
      // Adding a default code column can require a vertical scrollbar whose
      // width then removes that column. Retain only content height within this
      // paint, so native scrollbar space converges instead of oscillating.
      // Do NOT retain viewport-fill height or persist this into user state.
      if(adaptiveFeature){retainedContentHeight=Math.max(retainedContentHeight,model.contentHeight);model.height=Math.max(model.availableHeight,retainedContentHeight);}
      model.coverage=coveragePolicy.coverage;model.subjectCoverage=subjectScope.coverage;
      model.relationDepth=t31Depth;model.totalScope=t32DisplayScope(t17Graph,fullScope);model.scope=scope===fullScope?model.totalScope:t32DisplayScope(t17Graph,scope);model.allowedIds=finite?[...allowed]:null;
      const testLane=model.lanes.find(l=>l.key==='test'),d=subjectCoverage.direct.length,i=subjectCoverage.indirect.length;
      if(testLane){testLane.total=testIds.size;testLane.count=d||i?d+'·'+i:0;testLane.countText=t48cCoverageLabel(coveragePolicy);if(s.tests||!coveragePolicy.testSubject&&i)testLane.collapsible=true;}
      model.subjectDirectIds=[...subjectDirectIds];
      model.hiddenByCapIds=finite?[]:candidates.slice(150).filter(x=>!coverageTargets.has(x)&&!subjectDirectIds.has(x)&&!protectedEvidence.includes(x));
      const hands=t23Hands(s,model.nodes.map(n=>n.id),model.aliases),display=model.aliases[selected]||selected,directTests=new Set(scope.coverage.direct),coveredMethods=new Set(scope.coverage.targets.map(x=>model.aliases[x]||x));
      for(const n of model.nodes){const members=n.members||[n.id],badge=kitNodeUnresolved(n);if(badge)n.unresolved=badge;else delete n.unresolved;n.state=n.id===display?'current':directTests.has(n.id)||coveredMethods.has(n.id)?'cover':members.some(x=>Object.hasOwn(scope.up,x))?'up':members.some(x=>Object.hasOwn(scope.down,x))?'down':'other';n.hand=n.id===hands.current?'current':n.id===hands.previous?'previous':null;}
      const raw=model.edges;model.edges=raw.map(g=>kitEdge(t17Graph.edges[g.index],g,scope,model.aliases,coveragePolicy.id,subjectCoverage,coveragePolicy)).filter(Boolean);model.unsupportedEdges=raw.filter(g=>!kitEdge(t17Graph.edges[g.index],g,scope,model.aliases,coveragePolicy.id,subjectCoverage,coveragePolicy)).map(g=>({...g,kind:t17Graph.edges[g.index].kind}));
      Object.assign(model,{onClick:x=>t17Choose(x,false),onDblClick:x=>t17Navigate(x),onLaneToggle:key=>{if(key==='test'){kitToggleTests();return;}const l=model.lanes.find(l=>l.key===key);if(l?.empty)return;const collapse=!l.collapsed;collapse?ui.collapsed.add(key):ui.collapsed.delete(key);ui.expandedLanes??=new Set();collapse?ui.expandedLanes.delete(key):ui.expandedLanes.add(key);if(key==='test')s.tests=!collapse;t20Paint(false,true);},onMoreLayers:()=>kitMoreLayers(ui,model)});
      TraqenKit.renderMap(canvas,model);
      kitBindUnresolvedBadges(canvas,model);
      kitSelectedCoverageLane(canvas,model,coveragePolicy);
      if(!coveragePolicy.testSubject)kitTestControls(canvas,model,model.hiddenDirectCount,()=>{ui.directTestsExpanded=true;t20Paint(false);},()=>kitToggleTests(true));
      const size=kitCanvasSize(canvas);
      if(size.availableWidth===model.availableWidth&&size.availableHeight===model.availableHeight)break;
    }
    if(!preview)layout.coverageFrame={key:frameKey,model:frame};
    kitModel=model;ui.layout=model;globalThis.__t24Model=model;
    // Remember the native CLOSED window, not a guessed scrollbar gutter. Test
    // expansion may overflow horizontally but must never evict/reinsert a main
    // column while native scrollbar sizes converge over the measurement passes.
    if(!finite&&!s.tests&&Number(layout.levels??3)===3){ui.closedTestCodeLayers=model.maxCodeLayers;ui.closedTestCodeLevels=[...(model.shownCodeLevels||[])];ui.closedTestCodeWidth=model.availableWidth;}
    // Preview geometry must not seed the final crossing optimizer's anchors.
    if(preview)return;
    kitRememberRows(layout,model);
    const display=model.aliases[selected]||selected;
    if(initial||fit){kitFocus(model.positions[display],canvas,true);}else{canvas.scrollLeft=old.x;canvas.scrollTop=old.y;if(t17Graph.nodes[id]?.type==='test'&&ui.selected!==selected&&!visible)kitFocus(model.positions[display],canvas);}
    // An expanded indirect-test lane must not leave half a test card clipped
    // when the current code node and that lane fit together in the viewport.
    if(s.tests&&model.testIds?.length){
      const p=model.positions[display],tests=model.nodes.filter(n=>n.lane==='test');
      const right=Math.max(p?p.x+p.width+6:0,...tests.map(n=>n.x+n.w+6))+12,left=Math.min(p?p.x-6:Infinity,...tests.map(n=>n.x-6));
      if(p&&right-left+12<=canvas.clientWidth&&(right>canvas.scrollLeft+canvas.clientWidth||left<canvas.scrollLeft))canvas.scrollLeft=Math.max(0,right-canvas.clientWidth);
    }
    ui.selected=selected;canvas.onscroll=()=>{s.scroll={x:canvas.scrollLeft,y:canvas.scrollTop};kitLeftLaneContinuation(canvas,model,coveragePolicy.testSubject);};
    kitLeftLaneContinuation(canvas,model,coveragePolicy.testSubject);
    kitWatch(canvas);kitRenderGraphSearch();
    const controls=$('#t22-map-controls');if(controls)controls.innerHTML=t20Controls(id);
    t33RenderList();
  }
  function kitSource(id){const ev=kitDetailEvidence(byID.get(id));if(!kitOpenSource(ev))t17Dialog('查看源码','<p>此节点没有可打开的源码位置；配置值不会嵌入。</p>');}
  function t19List(ids,scope){
    const displayed=t32DisplayIds(t17Graph,ids,scope.id),{members}=t32DisplayModel(t17Graph);
    return displayed.length?'<p class="t19-list-note">按图中节点去重；接口与实现合并计 1，测试覆盖独立标注。</p>'+displayed.map(id=>{
      const group=members.get(id)||[id],label=t17Label(id)+(group.length>1?'（+ 实现）':''),title=group.map(t17Label).join(' · ');
      return '<div class="t17-related-row" data-t19-related="'+escape(id)+'" title="'+escape(title)+'"><button type="button" data-t17-select="'+escape(id)+'">'+escape(label)+'</button>'+(t17Graph.nodes[id]?.type==='table'?t22TableAccessBadge(id,scope):'')+'<span class="t19-relation">'+escape(t19Relation(id,scope))+'</span><a href="'+escape(t17Route(id))+'" data-t17-open="'+escape(id)+'">打开 ↗</a></div>';
    }).join(''):'<p class="muted" data-t19-empty>无</p>';
  }
  function t22ScopeTableAccess(id,scope){
    const methods=new Set(t32MemberIds(t17Graph,[scope.id,...Object.keys(scope.down)]).filter(mid=>t17Graph.nodes[mid]?.type==='method'));
    return Object.fromEntries(Object.entries(t22TableAccess(id)).map(([operation,ids])=>[operation,t32DisplayIds(t17Graph,ids.filter(mid=>methods.has(mid)))]));
  }
  function t22TableMethods(scope){
    const access=t22TableAccess(scope.id),ops=Object.fromEntries(['write','read','unknown'].map(key=>[key,new Set(t32DisplayIds(t17Graph,access[key]))])),groups={'read-write':[],write:[],read:[],unknown:[],other:[]};
    for(const id of scope.byType.method){const key=ops.read.has(id)&&ops.write.has(id)?'read-write':ops.write.has(id)?'write':ops.read.has(id)?'read':ops.unknown.has(id)?'unknown':'other';groups[key].push(id);}
    return '<div class="t22-table-methods"><p class="t19-list-note">所有关联方法按图中节点去重，每个节点仅列一行；直接 accesses 依原始 operation 分类，其余为业务关联方法。</p>'+[['read-write','读写它的方法'],['write','写入它的方法'],['read','读取它的方法'],['unknown','读写未判定的方法'],['other','其他关联方法']].filter(([key])=>groups[key].length).map(([key,label])=>'<section data-t22-table-methods="'+key+'"><h3>'+label+' · '+groups[key].length+'</h3>'+t19List(groups[key],scope)+'</section>').join('')+'</div>';
  }
  // Do not expose legacy diagram toggles for relation types the immutable kit
  // cannot express. Their evidence/list folds remain available below.
  function t20Controls(){return '';}
  function kitDependencyLabel(scope){
    const calls=t20dCount(scope.id),flows=(t21Data().incoming[scope.id]||[]).length+(t21Data().outgoing[scope.id]||[]).length;
    if(t31Depth==='all')return '功能依赖 · 调用 '+calls+' / 数据流向 '+flows;
    const allowed=new Set([scope.id,...scope.ids]),count=relations=>[...relations.incoming,...relations.outgoing].filter(r=>allowed.has(r.from)&&allowed.has(r.to)).length;
    return '功能依赖 · 调用 '+count(t20dRelations(scope.id))+' / '+calls+' · 数据流向 '+count(t21Relations(scope.id))+' / '+flows;
  }
  function kitDepthDependencies(scope,body){
    const allowed=new Set([scope.id,...scope.ids]),parts=[];
    for(const [kind,relations,render] of [['调用依赖',t20dRelations(scope.id),(r,d)=>t20dRecord(r,r[d==='up'?'from':'to'])],['数据流向',t21Relations(scope.id),r=>t21Record(r)]])for(const [direction,label,key] of [['up','上游','incoming'],['down','下游','outgoing']]){
      const all=relations[key],shown=all.filter(r=>allowed.has(r.from)&&allowed.has(r.to));
      parts.push('<section><h3>'+kind+' · '+label+' '+shown.length+' / '+all.length+'</h3>'+shown.map(r=>render(r,direction)).join('')+'</section>');
    }
    body.innerHTML=parts.join('');
  }
  function kitDepthTableSection(scope){
    if(t31Depth==='all')return t21TableSection(scope.id);
    const all=t21Data().byTable[scope.id];if(!all)return '';
    const allowed=new Set([scope.id,...scope.ids]),writers=all.writers.filter(id=>allowed.has(id)),readers=all.readers.filter(id=>allowed.has(id));
    const records=all.records.map(i=>t21Data().records[i]).filter(r=>allowed.has(r.from)&&allowed.has(r.to));
    const owners=ids=>ids.map(id=>'<a href="'+escape(t17Route(id))+'">'+escape(t17Label(id))+'</a>').join(' · ');
    return '<section class="t21-table-summary" id="t21-table-flow"><h2>写入它的功能 → 读取它的功能</h2><strong>写入功能 · '+writers.length+' / '+all.writers.length+'</strong>'+owners(writers)+'<strong>读取功能 · '+readers.length+' / '+all.readers.length+'</strong>'+owners(readers)+'<details><summary>经本表成立的功能对 · '+records.length+' / '+all.records.length+'</summary>'+records.map(r=>t21Record(r)).join('')+'</details></section>';
  }
  function t19RefreshScope(){
    const scope=t19Scope(),s=t17State(t17Current),area=$('#t19-scoped');area.dataset.scopeId=scope.id;area.dataset.subject=t17Current;area.dataset.previous=s.previous??'';
    $('#kit-alert-details').replaceChildren();t33RenderAlerts();t33RenderList();kitPanel(true);
  }
  function t17Detail(id){
    t33CloseHelp();kitUnwatch();kitClearGraphSearch();kitUseShell(true);t17Current=id;kitLastClick=null;kitModel=null;t17State(id).tests=false;t20State(id).directTestsExpanded=false;kitDetailSelect(true);
    t31Depth=t31NormalizeDepth(t17State(id).relationDepth??t31Depth);t17State(id).relationDepth=t31Depth;
    // T49: no path-card host; the kit's normal gap separates map, alerts and list.
    t63SyncChrome();
    main.innerHTML='<section class="tq-mapcard t63-page-map" aria-label="关联线路图"><div class="t63-map-tools"><div id="kit-graph-search"></div><p id="kit-hand-notice" role="status" hidden></p><div id="kit-mapbar"></div></div><div class="t48-map-viewport" style="position:relative;flex:1;min-height:0;min-width:0;display:flex;flex-direction:column"><div class="tq-canvas" id="t17-map-scroll" tabindex="0"></div></div></section><section id="kit-alert-region" hidden><div id="kit-alerts"></div><div class="kit-folds" id="kit-alert-details"></div></section><div id="t19-scoped"><div id="kit-list"></div></div>';
    t23Remember();t19RefreshScope();t17Paint(true);renderExplorer();
  }
  // Keep T23's click/selection/history state machine, including double clicks
  // whose first click has already replaced the rendered node.
  document.addEventListener('click',event=>{
    const el=event.target.closest('.tq-node');if(!el||!kitActive)return;
    if(kitBadgeAction(event))return;
    event.preventDefault();event.stopImmediatePropagation();const id=el.dataset.node,now=performance.now(),first=kitLastClick;
    if(event.isTrusted&&event.detail>0&&first?.id===id&&now-first.at<450){kitLastClick=null;kitLastDouble={id,at:now};Object.assign(t17State(t17Current),first.before);t17Navigate(id,first.before.selected);}
    else{kitLastClick=event.isTrusted&&event.detail>0?{id,at:now,before:t23Snapshot()}:null;t17Choose(id,false);}
  },true);
  document.addEventListener('dblclick',event=>{const n=event.target.closest('.tq-node');if(!n||!kitActive)return;event.preventDefault();event.stopImmediatePropagation();if(event.target.closest('[data-t59-unresolved-node]'))return;if(kitLastDouble?.id===n.dataset.node&&performance.now()-kitLastDouble.at<500)return;t17Navigate(n.dataset.node);},true);
  globalThis.__t47Inspect=(id=t17Current?t17State(t17Current).selected:null)=>({id,kitVersion:TraqenKit.version,calls:id?t47MethodCalls(kitDetailMethodMembers(id)):[],badge:id?t47NodeBadge(kitDetailMethodMembers(id)):null,summary:t47CallSummary(diagnostics),markers:(kitModel?.nodes||[]).filter(n=>n.unresolved).map(n=>({id:n.id,members:n.members||[n.id],unresolved:n.unresolved}))});
  globalThis.__t43Inspect=()=>({subject:t17Current,selected:t17Current?t17State(t17Current).selected:null,items:kitGraphSearchData,stats:t17Current?kitMapStats(t17State(t17Current).selected):null});
  globalThis.__t43InspectFor=id=>({items:kitGraphSearchItems(id,null)});
  globalThis.__t24Inspect=()=>({subject:t17Current,selected:t17Current?t17State(t17Current).selected:null,previous:t17Current?t17State(t17Current).previous:null,scope:t17Current?t62SelectionScope(t17Graph,t17State(t17Current).selected):null,model:kitModel});
  globalThis.__t31Inspect=()=>({subject:t17Current,selected:t17Current?t17State(t17Current).selected:null,previous:t17Current?t17State(t17Current).previous:null,depth:t31Depth,panelOpen:kitPanelOpen,maxDistance:t17Current?t31DepthDistances(t17Graph,t17State(t17Current).selected).maxDistance:0,scope:kitModel?.scope,totalScope:kitModel?.totalScope,model:kitModel});
'''


def kit_template(result, layout_js):
    # T45: historical workbench/rework templates still compose the old search.
    # Remove it at the final page boundary, before adapter code or vendor assets
    # are added. Keep source helpers before it and all graph helpers after it.
    search_start = result.index('  const globalSearchGroups = [')
    graph_start = result.index('  // T13_GRAPH_PURE_START', search_start)
    result = result[:search_start] + result[graph_start:]
    shell_start = result.index('  <div class="global-search-box">')
    shell_end = result.index('\n', shell_start)
    result = result[:shell_start] + result[shell_end + 1:]
    # One kit-generated top bar moves with the existing detail/legacy shells.
    shell_start = result.index('<header class="workbench-bar">')
    shell_end = result.index('</header>', shell_start) + len('</header>')
    result = result[:shell_start] + '<div id="page-topbar" class="page-topbar"></div>' + result[shell_end:]
    result = result.replace('<title>Traqen · ', '<title>按图寻源 · ')
    result = result.replace("img-src 'none'", 'img-src data:')
    result = result.replace("$('.workbench-bar').getBoundingClientRect().height",
                            "$('#page-topbar').getBoundingClientRect().height")
    start = result.index('<style>') + len('<style>')
    end = result.index('</style>', start)
    legacy = re.sub(r'\.(?:global-search-box|global-results|search-group|search-result)(?![\w-])[^{}]*\{[^{}]*\}', '', result[start:end])
    # Scope boundaries also exclude generic legacy selectors, not just .tq-*.
    styles = ('body{margin:0}\n@scope (:root) to (.tq-app,.kit-tree-surface,.page-topbar){' + legacy + '\n'
              '.app{min-height:calc(100vh - 56px)}@media(min-width:1001px){.explorer{top:56px;height:calc(100vh - 56px)}}\n}\n'
              '@scope (.kit-folds){' + legacy + '\n}\n'
              '.kit-legacy-host{display:contents}.kit-legacy-host[hidden],.kit-host[hidden]{display:none}\n'
              '.page-topbar{grid-column:1/-1}.kit-legacy-host>.page-topbar{position:sticky;top:0;z-index:30}\n')
    result = result[:start] + styles + result[end:]
    result = result.replace('</head>', '<style id="traqen-design-kit">' + kit_asset('detail-kit.css') + '</style>\n<style id="t63-page-scroll">' + PAGE_SCROLL_CSS + '</style>\n<style id="t68-coverage-layering">.tq-plane{isolation:isolate}.tq-plane>.tq-lanebg{z-index:0}.tq-plane>.tq-edges{z-index:1}.tq-plane>.tq-node{z-index:2}.tq-plane>.tq-strip,.tq-plane>.tq-pill,.tq-plane>.tq-layer,.tq-plane>.tq-strip-note{z-index:3}</style>\n</head>')
    # Separate script, byte-exact contents, outside the host strict-mode closure.
    result = result.replace('</head>', '<style id="t80-page-polish">' + PAGE_POLISH_CSS + '</style>\n</head>')
    result = result.replace('<body>', '<body>\n<script id="traqen-preferences">' + PREFERENCES_JS + '</script>\n<script id="traqen-design-kit-js">' + kit_asset('detail-kit.js') + '</script>')
    insertion = result.index('\n  let lastSourceTrigger')
    result = result[:insertion] + layout_js + KIT_ADAPTER_JS + result[insertion:]
    # A trusted selection is meaningful even when T23 keeps the same red hand:
    # clear temporary location overrides without changing the chosen view.
    result = result.replace("const next=t23Transition(s,{type:'select',id,aliases});if(next===s)return;Object.assign(s,next);t23Remember();",
                            "const next=t23Transition(s,{type:'select',id,aliases});if(next===s){kitDetailSelect(true);kitPanel(true);return;}Object.assign(s,next);kitDetailSelect(true);t23Remember();")
    result = result.replace("Object.assign(s,t23Transition(s,{type:'select',id:r.from===t17Current?r.to:r.from}));t23Remember();",
                            "Object.assign(s,t23Transition(s,{type:'select',id:r.from===t17Current?r.to:r.from}));kitDetailSelect(true);t23Remember();")
    result = result.replace("if(t17Graph.nodes[id].type==='test')s.tests=true;", '')
    result = result.replace('return {subject:t17Current,selected:s.selected,previous:s.previous};', 'return {subject:t17Current,selected:s.selected,previous:s.previous,relationDepth:t31Depth};')
    result = result.replace('Object.assign(t17State(id),next);t23Pending=null;', 't31Depth=t31NormalizeDepth(next.relationDepth??t31Depth);next.relationDepth=t31Depth;Object.assign(t17State(id),next);t23Pending=null;')
    result = result.replace("    t17Current=null;t17LastStationClick=null;closeSource();", "    kitUseShell(false);t17Current=null;t17LastStationClick=null;closeSource();")
    result = result.replace("if(canvas&&!event.target.closest('[data-t17-node],[data-t17-expand],.t19-column-heads,[data-t20-control],.t20-layer-heads'))", "if(canvas&&!event.target.closest('[data-node],[data-t17-node],[data-t17-expand],.tq-strip,.tq-pill,.tq-layer,.t19-column-heads,[data-t20-control],.t20-layer-heads'))")
    # Explicit source-view action is the only new navigation: retain file-page
    # reverse lookup and locate its whole-file source with the existing renderer.
    result = result.replace("    if(innerWidth<=1000)$('#explorer').scrollTop=0;",
                            "    if(page==='file'&&query.has('line')&&!kitDetailIsConfig(id)&&typeof sources[id]==='string')openSource(id,Number(query.get('line')),Number(query.get('end')||query.get('line')));\n    if(innerWidth<=1000)$('#explorer').scrollTop=0;")
    # Existing detail-only proof controls still locate the association region.
    result = result.replace("$('#t17-inspector').scrollIntoView", "$('#kit-list').scrollIntoView")
    return result
