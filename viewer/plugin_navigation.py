"""Plugin-only navigation for opaque sandboxed srcdoc; never changes 8317 output."""

PLUGIN_NAVIGATION_JS = r'''
  const t52RouteLimit=8192;
  const t52DocumentId=(()=>{
    try {if(typeof globalThis.crypto?.randomUUID==='function')return globalThis.crypto.randomUUID();}catch(_) {}
    return 'viewer-'+Date.now().toString(36)+'-'+Math.random().toString(36).slice(2);
  })();
  window.__traqenPrefsDocument=t52DocumentId;
  let t52Ready=false,t52LastReported=null,t52Restoring=false,t52RestoreState=null;
  let t67bRestoreOf=null;
  let t52LastRenderedHash=null,t52RenderOK=false,t52Checkpoint=null;
  function t52SafeRoute(value) {
    return typeof value==='string'&&value.length>=2&&value.length<=t52RouteLimit&&
      !/[\u0000-\u0020\u007f]/.test(value)&&/^#[a-z][a-z0-9-]*(?:[/?][^\s]*)?$/i.test(value);
  }
  function t52Send(type,extra={}) {
    if(window.parent===window)return;
    try {window.parent.postMessage({source:'yuanwei-viewer',type,documentId:t52DocumentId,...extra},'*');}catch(_) {}
  }
  window.addEventListener('click',event=>{
    const button=event.target?.closest?.('[data-yuanwei-update-pending],[data-yuanwei-generate-features]');
    if(!button||button.disabled||window.parent===window)return;
    event.preventDefault();event.stopImmediatePropagation();t52Send(button.hasAttribute('data-yuanwei-generate-features')?'generate-features':'update-pending');
  },true);
  function t52State() {
    return {detailOpen:typeof kitPanelOpen==='boolean'?kitPanelOpen:false};
  }
  function t52ApplyState(state) {
    if(!state||typeof kitPanelOpen!=='boolean')return;
    kitPanelOpen=state.detailOpen;
    if(typeof kitActive==='boolean'&&!kitActive)return;
    if(typeof kitPanel==='function')kitPanel(true);
    if(typeof kitMapBar==='function')kitMapBar();
    if(typeof t20Paint==='function')t20Paint(false,true);
  }
  function t67bFeaturePath(route) {
    const match=/^#function\/([^/?#]+)$/.exec(route);if(!match||typeof payload==='undefined')return null;
    const features=payload.featureData?.features||[],by=new Map(features.map(f=>[f.id,f]));let f;try{f=by.get(decodeURIComponent(match[1]));}catch(_){return null;}
    const out=[],seen=new Set();while(f&&!seen.has(f.id)&&out.length<16){seen.add(f.id);out.unshift(f.title);f=by.get(f.parent);}return out.length?out:null;
  }
  function t67cGraph(){return typeof t17Graph!=='undefined'?t17Graph:typeof payload!=='undefined'?payload.workbench?.routes:null;}
  function t67cRouteExists(route,subjectOnly=false){
    if(!t52SafeRoute(route))return false;let page,id;const part=route.slice(1).split('?')[0],slash=part.indexOf('/');page=slash<0?part:part.slice(0,slash);
    try{id=slash<0?null:decodeURIComponent(part.slice(slash+1));}catch(_){return false;}
    if(subjectOnly&&page==='methods')return false;
    if(['function','entry','method','table','config','test','doc'].includes(page)&&id){const g=t67cGraph(),key=page==='doc'?'section:'+id:id;if(g)return Object.hasOwn(g.nodes||{},key)&&Object.hasOwn(g.views||{},key);return page==='function'&&!!t67bFeaturePath(route);}
    if(id==null)return ['functions','all-functions','entries','methods','tables','configs','tests','files','docs','unassigned','about','diagnostics','graph'].includes(page);
    if(page==='graph')return ['data','dependencies'].includes(id);
    if(page==='file')return typeof fileNames!=='undefined'&&fileNames.includes(id);
    if(page==='material')return typeof payload!=='undefined'&&typeof payload.featureMaterials?.[id]==='string';
    if(page==='rule')return typeof byID!=='undefined'&&byID.has(id);
    return false;
  }
  function t67cDefaultLanding(){
    const w=typeof workbench!=='undefined'?workbench:typeof payload!=='undefined'?payload.workbench||{}:{},g=t67cGraph();
    const feature=id=>id&&t67cRouteExists('#function/'+encodeURIComponent(id))?'#function/'+encodeURIComponent(id):null;
    const firstFeature=item=>{const own=feature(item.functionId||item.id);if(own)return own;for(const child of item.children||[]){const found=firstFeature(child);if(found)return found;}return null;};
    if(w.functionTree?.length){const domain=w.functionTree[0];for(const child of domain.children||[]){const first=firstFeature(child);if(first)return first;}const first=feature(domain.functionId||domain.id);if(first)return first;}
    const fs=typeof payload!=='undefined'?payload.featureData?.features||[]:[],children=new Map();for(const f of fs){const key=f.parent||null;if(!children.has(key))children.set(key,[]);children.get(key).push(f);}
    const descend=f=>{const own=feature(f.id);if(own)return own;for(const child of children.get(f.id)||[]){const found=descend(child);if(found)return found;}return null;};
    for(const f of children.get(null)||[]){for(const child of children.get(f.id)||[]){const found=descend(child);if(found)return found;}const found=feature(f.id);if(found)return found;}
    for(const id of w.functionOrder||[]){const found=feature(id);if(found)return found;}
    const entry=items=>{for(const item of items){const n=typeof byID!=='undefined'?byID.get(item.id):null;if(['entry','task'].includes(item.type)&&n?.kind==='entrypoint'&&g?.nodes?.[n.id]&&g.views?.[n.id])return typeof nodeRoute==='function'?nodeRoute(n):'#entry/'+encodeURIComponent(n.id);const child=entry(item.children||[]);if(child)return child;}return null;};
    return entry(w.apiTree||[])||'#entries';
  }
  function t67bResolveRoute(route,names,subjectOnly=false) {
    if(t67cRouteExists(route,subjectOnly))return route;
    const fs=typeof payload!=='undefined'?payload.featureData?.features||[]:[];
    if(Array.isArray(names)&&names.length){const matches=fs.filter(f=>f.title===names.at(-1)&&t67cRouteExists('#function/'+encodeURIComponent(f.id)));const exact=matches.filter(f=>JSON.stringify(t67bFeaturePath('#function/'+encodeURIComponent(f.id)))===JSON.stringify(names));const selected=exact.length===1?exact[0]:matches.length===1?matches[0]:null;if(selected)return '#function/'+encodeURIComponent(selected.id);}
    return t67cDefaultLanding();
  }
  function t52ReportRoute() {
    // Capture panel-only actions only while the CURRENT hash still belongs to a
    // completed render. Failed/transient destinations must never become recovery
    // checkpoints, even if a ping arrives before the next successful render.
    if(!t52RenderOK||location.hash!==t52LastRenderedHash||!t52SafeRoute(t52LastRenderedHash))return;
    const route=t52LastRenderedHash,state=t52State(),key=JSON.stringify([route,state.detailOpen]);
    t52Checkpoint={route,state,...(t67bFeaturePath(route)?{featurePath:t67bFeaturePath(route)}:{})};
    if(!t52Ready){t52Ready=true;t52Send('ready',t52Checkpoint);}
    if(key!==t52LastReported||t52Restoring){
      t52Send('route',{...t52Checkpoint,...(t52Restoring?{restored:true,...(t67bRestoreOf?{requestedRoute:t67bRestoreOf}:{})}:{})});
      t52LastReported=key;
    }
    t52Restoring=false;t52RestoreState=null;t67bRestoreOf=null;
  }
  function renderRoute() {
    // Explicit plugin navigation renders synchronously. A delayed native event
    // for that SAME hash must not reset selection/source state a second time.
    if(arguments[0]?.type==='hashchange'&&t52RenderOK&&t52LastRenderedHash===location.hash)return;
    t52RenderOK=false;
    try {
      t52RenderRoute();
      if(t52Restoring)t52ApplyState(t52RestoreState);
      t52LastRenderedHash=location.hash;t52RenderOK=true;t52ReportRoute();
    } catch(_) {
      t52Restoring=false;t52RestoreState=null;t52Send('error',{code:'render-failed'});
    }
  }
  function t52RenderIfChanged() {
    if(!t52RenderOK||t52LastRenderedHash!==location.hash)renderRoute();
  }
  function t52ObserveActivation() {
    const before=location.hash;
    setTimeout(()=>{if(location.hash!==before)t52RenderIfChanged();else t52ReportRoute();},0);
  }
  // Window capture runs before older document/kit capture handlers, including
  // handlers that claim an event with stopImmediatePropagation(). Observe only:
  // their preventDefault, local selection and source actions retain ownership.
  for(const type of ['click','auxclick','dblclick','keydown'])window.addEventListener(type,t52ObserveActivation,true);
  window.addEventListener('popstate',t52RenderIfChanged);
  window.addEventListener('message',event=>{
    if(event.source!==window.parent||event.source===window)return;
    const data=event.data;
    if(!data||typeof data!=='object'||Array.isArray(data)||data.source!=='yuanwei-parent')return;
    if(data.documentId!==undefined&&data.documentId!==t52DocumentId)return;
    if(data.type==='ping'){
      t52ReportRoute();
      if(t52Checkpoint)t52Send('heartbeat',t52Checkpoint);
      return;
    }
    if(data.type!=='restore')return;
    if(!t52SafeRoute(data.route)||(data.state!==undefined&&
      (!data.state||typeof data.state!=='object'||Array.isArray(data.state)||typeof data.state.detailOpen!=='boolean'))){
      t52Send('error',{code:'invalid-restore'});return;
    }
    const resolved=t67bResolveRoute(data.route,data.featurePath,data.analysisOrigin===true);t67bRestoreOf=resolved===data.route?null:data.route;
    t52Restoring=true;t52RestoreState=data.state===undefined?null:{detailOpen:data.state.detailOpen};
    if(location.hash!==resolved)location.hash=resolved;
    renderRoute(); // Opaque srcdoc cannot be assumed to dispatch hashchange.
  });
  // These notifications never cancel unloading and never inspect/forward URLs,
  // event text, DOM, or source contents. A disposed parent is harmless.
  for(const type of ['pagehide','beforeunload'])window.addEventListener(type,()=>{
    t52ReportRoute();t52Send('loading',t52Checkpoint||{});
  });
  window.addEventListener('error',()=>t52Send('error',{code:'script-failed'}));
  window.addEventListener('unhandledrejection',()=>t52Send('error',{code:'script-failed'}));

  function t52ClaimTreeTab(event) {
    const target=event.target;
    if(event.type!=='click'||(event.button!=null&&event.button!==0)||!target||typeof target.closest!=='function')return false;
    const tab=target.closest('[data-tree-tab],[data-kit-tab]');
    // Own only the actual viewer explorer, not similarly named controls in a
    // source/detail widget. Kit and legacy generations use different datasets.
    if(!tab||!tab.closest('#explorer')||tab.disabled)return false;
    const value=tab.dataset.treeTab||tab.dataset.kitTab;
    if(value!=='business'&&value!=='api')return false;
    event.preventDefault();event.stopImmediatePropagation();
    explorerState.tab=value;renderExplorer();
    return true;
  }
  // The kit/legacy document capture listeners were registered before this
  // adapter. Claim TREE TABS at window capture so an older document listener
  // cannot swallow them with stopImmediatePropagation. Other controls retain
  // their existing selection/source ownership and the observer above stays read-only.
  window.addEventListener('click',t52ClaimTreeTab,true);

  function t52CaptureNavigation(event,shieldOnly=false) {
    const target=event.target;
    if(!target||typeof target.closest!=='function')return;
    if(!shieldOnly&&t52ClaimTreeTab(event))return;
    const anchor=target.closest('a[href]');if(!anchor)return;
    const href=anchor.getAttribute('href');if(!href)return;
    if(anchor.hasAttribute('download')&&/^(?:blob:|data:)/i.test(href))return;
    if(href[0]!=='#'){
      // The self-contained viewer never needs a network navigation. Keep the
      // sandbox and CSP unchanged, and leave blob/data downloads to the browser.
      event.preventDefault();t52Send('error',{code:'external-navigation-blocked'});return;
    }
    if(event.type==='contextmenu') {event.preventDefault();return;}
    if(event.defaultPrevented)return; // Earlier capture handlers own selection/history.
    if(event.type==='auxclick'&&event.button!==1)return;
    if(event.type==='click'&&event.button!=null&&event.button!==0)return;
    // In srcdoc, even a literal #fragment resolves against the parent's baseURI.
    // Suppress only the native default, without pre-cancelling the click: later
    // document/kit handlers must still see and own preventDefault(), source
    // opening, local chapter selection, and history semantics. Restore in the
    // next task, after native activation, then emulate the unclaimed default
    // with location.hash (which belongs to THIS document, not document.baseURI).
    const before=location.hash;
    anchor.removeAttribute('href');
    setTimeout(()=>{
      if(!anchor.hasAttribute('href'))anchor.setAttribute('href',href);
      if(location.hash!==before){t52RenderIfChanged();return;}
      if(event.defaultPrevented||href==='#')return;
      if(!t52SafeRoute(href)){t52Send('error',{code:'invalid-navigation'});return;}
      if(location.hash!==href){location.hash=href;t52RenderIfChanged();}
    },0);
  }
  // Shield the href BEFORE kit/legacy document capture can stop propagation.
  // Do not pre-cancel fragment clicks: their target handlers still own selection
  // and preventDefault, including same-hash source and modified activations.
  for(const type of ['click','auxclick','contextmenu'])window.addEventListener(type,event=>t52CaptureNavigation(event,true),true);
  document.addEventListener('click',t52CaptureNavigation,true);
  document.addEventListener('auxclick',t52CaptureNavigation,true);
  document.addEventListener('contextmenu',t52CaptureNavigation,true);
'''


# Choose a useful first subject only for a genuinely hash-less plugin load.
# Keep this outside renderRoute: explicit routes (including parent restores and
# later visits to #functions) retain the linked viewer's existing semantics.
PLUGIN_INITIAL_LANDING_JS = r'''
  function t55InitialLanding() {
    if(location.hash)return;const target=t67cDefaultLanding();explorerState.tab=target.startsWith('#function/')?'business':'api';
    t52ReplaceHistoryState(history.state,'',target);
  }

'''


# Layout is also plugin-only: the immutable kit hides its side tree below 760px,
# while the legacy explorer clips it to 34px without the kit's missing toggle.
# Keep one session preference across tree/route repaints; wide layouts ignore it.
PLUGIN_LAYOUT_JS = r'''
  let t53TreeOpen=true;
  function t53LayoutExplorer() {
    const side=$('#explorer');
    if(!side||!side.querySelector('[data-tree-tab],[data-kit-tab]'))return;
    side.dataset.t53TreeOpen=String(t53TreeOpen);
    let toggle=side.querySelector('[data-t53-tree-toggle]');
    if(!toggle){
      toggle=document.createElement('button');toggle.type='button';
      toggle.setAttribute('data-t53-tree-toggle','');
      toggle.setAttribute('aria-controls','explorer');side.prepend(toggle);
    }
    toggle.setAttribute('aria-expanded',String(t53TreeOpen));
    toggle.textContent=t53TreeOpen?'收起导航树 ▴':'展开导航树 ▾';
  }
  const t53BaseRenderExplorer=renderExplorer;
  renderExplorer=function(){t53BaseRenderExplorer();t53LayoutExplorer();};
  window.addEventListener('click',event=>{
    const toggle=event.target?.closest?.('[data-t53-tree-toggle]');
    if(!toggle||!toggle.closest('#explorer')||(event.button!=null&&event.button!==0))return;
    event.preventDefault();event.stopImmediatePropagation();
    t53TreeOpen=!t53TreeOpen;t53LayoutExplorer();
  },true);
'''


# The design kit remains immutable. This constrained plugin-only view has a much
# smaller viewport than the standalone viewer, so keep each tab's CJK label on
# one line and let the nav strip scroll instead of shrinking words vertically.
PLUGIN_NAVIGATION_CSS = r'''
#page-topbar .tq-topbar{min-width:0;max-width:100%;gap:16px;padding-inline:14px;flex-wrap:nowrap;overflow:hidden}
#page-topbar .tq-tb-logo{flex:0 0 auto}
#page-topbar .tq-tb-nav{flex:0 1 auto;min-width:0;gap:2px;overflow-x:auto;overflow-y:hidden;white-space:nowrap;scrollbar-width:thin}
#page-topbar .tq-tb-nav a{flex:0 0 auto;white-space:nowrap;word-break:normal;overflow-wrap:normal;padding-inline:10px}
#page-topbar .tq-tb-right{flex:1 1 120px;min-width:0;justify-content:flex-end}
#explorer>[data-t53-tree-toggle]{display:none}
@media(max-width:1000px){
  .kit-host>.tq-app{grid-template-columns:minmax(0,1fr);grid-template-rows:auto auto minmax(0,1fr)!important}
  #explorer{display:flex;position:relative;top:auto;box-sizing:border-box;width:auto;min-width:0;height:auto;max-height:min(42vh,360px);overflow:auto;gap:8px;padding:8px 10px;border-right:0;border-bottom:1px solid var(--tq-line)}
  #explorer>[data-t53-tree-toggle]{display:block;flex:0 0 auto;position:sticky;top:0;z-index:1;align-self:stretch;min-height:30px;border:1px solid var(--tq-line);border-radius:6px;padding:4px 10px;background:var(--tq-card);color:var(--tq-ink);font:600 12px var(--tq-sans);text-align:left;cursor:pointer}
  #explorer>[data-t53-tree-toggle]:focus-visible{outline:2px solid var(--tq-link);outline-offset:2px}
  #explorer[data-t53-tree-open="false"]{max-height:none;overflow:visible}
  #explorer[data-t53-tree-open="false"]>[data-t53-tree-toggle]~*{display:none}
  #explorer .t17-tree-toggle{display:none!important}
  #explorer .tq-seg,#explorer .explorer-tabs{flex:0 0 auto;min-height:34px}
  #explorer [data-kit-tab],#explorer [data-tree-tab]{min-width:0;white-space:nowrap}
  .kit-host .tq-main.with-detail{display:flex;flex-direction:column}
  .kit-host .tq-main.with-detail>.tq-splitter{display:none}
  .kit-host .tq-detail{position:static;width:100%;height:auto;max-height:none}
  .kit-host .tq-main{padding:12px;min-width:0}
}
@media(max-width:900px){
  #page-topbar .tq-topbar{gap:10px;padding-inline:10px}
  #page-topbar .tq-tb-nav a{font-size:13px;padding-inline:8px}
  #page-topbar .tq-tb-proj{max-width:120px}
}
@media(max-width:640px){
  #page-topbar .tq-tb-right{display:none}
  #page-topbar .tq-tb-nav{flex:1 1 auto}
  #page-topbar .tq-tb-word.cjk{font-size:18px;letter-spacing:1px}
}
'''


def plugin_navigation_template(template):
    """Wrap only the plugin linked renderer, after all original event bindings."""
    declaration = '  function renderRoute() {'
    initialization = '  renderRoute();'
    if template.count(declaration) != 1 or template.count(initialization) != 1:
        raise ValueError('Expected one plugin route renderer and initialization')
    adapted = template.replace(declaration, '  function t52RenderRoute() {', 1).replace(
        initialization, PLUGIN_NAVIGATION_JS + '\n' + PLUGIN_LAYOUT_JS + '\n'
        + PLUGIN_INITIAL_LANDING_JS + '\n  t55InitialLanding();\n' + initialization, 1)
    if adapted.count('</head>') != 1:
        raise ValueError('Expected one plugin head for navigation layout')
    return adapted.replace('</head>', '<style data-yuanwei-plugin-navigation>\n'
                           + PLUGIN_NAVIGATION_CSS + '\n</style>\n</head>', 1)
