/* Traqen detail kit — rendering layer owned by the design (Claude). Integration must call these functions and must not restyle their output. */
(function(){
'use strict';
const SVGNS='http://www.w3.org/2000/svg';
const HAND='M18 11V6a2 2 0 0 0-4 0v5M14 10V4a2 2 0 0 0-4 0v6M10 10.5V6a2 2 0 0 0-4 0v8M18 8a2 2 0 1 1 4 0v6a8 8 0 0 1-8 8h-2c-2.8 0-4.5-.86-6-2.34l-3.6-3.6a2 2 0 0 1 2.83-2.82L7 15';
const LANE_LABEL={doc:'文档',entry:'接口',code:'代码',data:'数据',config:'配置',test:'测试'};
const ARROW={up:'#60A5FA',down:'#FB923C',write:'#F472B6',read:'#2DD4BF',grey:'#c9d1d1',weak:'#A7B1C2',cover:'#A78BFA',coverDir:'#7C3AED',coverInd:'#C4B5FD'};
function el(tag,cls,text){const e=document.createElement(tag);if(cls)e.className=cls;if(text!=null)e.textContent=String(text);return e;}
function sv(tag,attrs){const e=document.createElementNS(SVGNS,tag);for(const k in attrs)e.setAttribute(k,attrs[k]);return e;}
function hand(role){const s=sv('svg',{viewBox:'0 0 24 24',class:'tq-hand',role:'img','aria-label':role==='current'?'当前查看':'上一次查看',fill:role==='current'?'#e63946':'#f2c94c',stroke:'#264653','stroke-width':'1.6','stroke-linecap':'round','stroke-linejoin':'round'});s.dataset.hand=role;s.appendChild(sv('path',{d:HAND}));return s;}
function clear(c){while(c.firstChild)c.removeChild(c.firstChild);}

/* ---------- tree ---------- */
function renderTree(container,m){
  clear(container);
  const tree=el('div','tq-tree');tree.setAttribute('role','tree');
  for(const d of m.docs){
    const h=el('button','tq-doc');h.type='button';h.setAttribute('aria-expanded',String(d.expanded!==false));
    h.append(el('span','',d.expanded===false?'▸':'▾'),el('span','n',d.n),el('span','',d.title),el('span','c',d.count));
    h.addEventListener('click',()=>m.onToggleDoc&&m.onToggleDoc(d.id));tree.appendChild(h);
    if(d.expanded===false)continue;
    for(const f of d.functions){
      tree.appendChild(fnRow(f,false,m));
      if(f.expanded&&f.subs)for(const s of f.subs)tree.appendChild(fnRow(s,true,m));
    }
  }
  container.appendChild(tree);
}
function fnRow(f,isSub,m){
  const a=el('a','tq-fn'+(isSub?' sub':''));a.href=f.href||'#';a.dataset.treeItem=f.id;a.setAttribute('role','treeitem');
  if(f.current)a.setAttribute('aria-current','true');
  if(!isSub){const c=el('button','chev',f.subs&&f.subs.length?(f.expanded?'▾':'▸'):'');c.type='button';
    if(f.subs&&f.subs.length){c.setAttribute('aria-label',f.expanded?'收起细分':'展开细分');c.addEventListener('click',ev=>{ev.preventDefault();ev.stopPropagation();m.onToggleFn&&m.onToggleFn(f.id);});}else c.disabled=true;
    a.appendChild(c);}
  a.append(el('span','n',f.n),el('span','t',f.title));
  const dot=el('span','tq-dot '+(f.status||'none'));dot.title=((m&&m.statusLabels)||{ok:'链路可信',warn:'待复核',none:'无证据'})[f.status||'none']||'';a.appendChild(dot);
  a.addEventListener('click',ev=>{if(m.onSelect){ev.preventDefault();m.onSelect(f.id);}});
  return a;
}

/* ---------- stats strip ---------- */
function renderStats(container,m){
  clear(container);const g=el('div','tq-stats');g.id='tq-stats';
  const types=t=>t.filter(x=>x.count>0).map(x=>x.label+' '+x.count).join(' · ');
  const up=el('div','side up');
  if(m.up.total>0){up.append(el('span','types',types(m.up.types)),el('strong','',(m.up.label||'上游')+' '+m.up.total));}else up.append(el('strong','',m.up.empty||'无上游'));
  up.append(el('span','bul'),el('span','arr','←'));
  const cap=el('div','tq-cap',m.name);cap.title=m.title||m.name;
  const dn=el('div','side down');dn.append(el('span','arr','→'),el('span','bul'));
  if(m.down.total>0){dn.append(el('strong','',(m.down.label||'下游')+' '+m.down.total),el('span','types',types(m.down.types)));}else dn.append(el('strong','',m.down.empty||'无下游'));
  g.append(up,cap,dn);container.appendChild(g);
}

/* ---------- map ---------- */
function pathD(pts){return pts.map((p,i)=>(i?'L':'M')+p[0]+' '+p[1]).join(' ');}
function renderMap(container,m){
  clear(container);
  const plane=el('div','tq-plane');plane.style.width=m.width+'px';plane.style.height=m.height+'px';
  for(const L of m.lanes){
    const bg=el('div','tq-lanebg '+L.key);bg.style.left=L.x+'px';bg.style.width=L.w+'px';plane.appendChild(bg);
    if(L.collapsed){
      const sw=L.stripWidth||44;/* 1.18.0: collapsed strip width is a layout parameter (default 44, compact 36); the 32px button stays centred */
      const b=el('button','tq-strip '+L.key,(LANE_LABEL[L.key]||L.key)+' '+L.count);b.type='button';b.style.left=(L.x+Math.round((sw-32)/2))+'px';b.setAttribute('aria-label','展开'+(LANE_LABEL[L.key]||L.key)+'泳道');
      b.addEventListener('click',()=>m.onLaneToggle&&m.onLaneToggle(L.key));plane.appendChild(b);
      const n=el('div','tq-strip-note',L.count?'已收起 · 点击展开':'无');n.style.left=L.x+'px';if(sw!==44){n.style.width=sw+'px';n.style.lineHeight=sw+'px';}plane.appendChild(n);
      continue;
    }
    const p=el('div','tq-pill '+L.key);p.style.left=(L.x+6)+'px';p.style.width=(L.w-12)+'px';
    p.append(el('span','',LANE_LABEL[L.key]||L.key),el('span','c',L.countText!=null?L.countText:L.count));
    if(L.collapsible){p.style.cursor='pointer';p.addEventListener('click',()=>m.onLaneToggle&&m.onLaneToggle(L.key));}
    plane.appendChild(p);
    for(const s of (L.layers||[])){const d=el('div','tq-layer '+L.key,s.label);d.style.left=s.x+'px';
      if(s.more){d.append(' · ');const a=el('a','',s.more);a.href='#';a.addEventListener('click',ev=>{ev.preventDefault();m.onMoreLayers&&m.onMoreLayers();});d.appendChild(a);}
      plane.appendChild(d);}
  }
  const svg=sv('svg',{class:'tq-edges',width:m.width,height:m.height,viewBox:'0 0 '+m.width+' '+m.height,'aria-hidden':'true'});
  const defs=sv('defs',{});
  for(const k in ARROW){const mk=sv('marker',{id:'tq-a-'+k,viewBox:'0 0 8 8',refX:'7',refY:'4',markerWidth:'6',markerHeight:'6',orient:'auto'});mk.appendChild(sv('path',{d:'M0 0L8 4L0 8z',fill:ARROW[k]}));defs.appendChild(mk);}
  svg.appendChild(defs);
  const order={weak:0,unknown:1,call:2,cover:2,write:3,read:3};
  const edges=m.edges.slice().sort((a,b)=>(order[a.type]-order[b.type])||((a.path||a.on?1:0)-(b.path||b.on?1:0)));
  for(const e of edges){
    let cls='e-'+e.type,mk=null;
    if(e.type==='call'){if(e.path==='up'){cls+=' up';mk='up';}else if(e.path==='down'){cls+=' down';mk='down';}else mk='grey';}
    else if(e.type==='write'){mk='write';if(e.on)cls+=' on';}
    else if(e.type==='read'){mk='read';if(e.on)cls+=' on';}
    else if(e.type==='weak'){mk='weak';}
    else if(e.type==='cover'){mk='cover';if(e.on)cls+=' on';if(e.coverKind==='indirect'){cls+=' ind';mk='coverInd';}else if(e.coverKind==='direct'){cls+=' dir';mk='coverDir';}}/* 1.19.0: both kinds are code-parsed, so both are SOLID (dashed is reserved for relations that are not code-certain). coverKind 'direct' (test exercises the page subject itself) = deep purple; 'indirect' (test exercises another node on the subject's chain) = light purple; same width */
    if(e.type==='cover'&&e.mocked){cls='e-cover mock';mk='grey';}/* 1.19.0: a mocked exercise is code-parsed but is not coverage: thin grey solid (pages should normally not draw it) */
    else if(e.ambiguous||e.mocked)cls+=' e-dashed';
    if(e.ai){if(e.type==='call'&&(e.path==='up'||e.path==='down')){cls='e-call '+e.path+' e-ai-dir';mk=e.path;}else{cls='e-ai';mk='weak';}}/* 1.23.1 (user 2026-12-01): switches combine with AND — a line is drawn only when EVERY switch it belongs to is on. An AI line on the business path (e-ai-dir) belongs to its direction AND to「AI 生成」, so 上游 off hides every upstream line, solid or dashed, and「AI 生成」off hides every AI line. 1.23.0 had made AI lines ignore 上游 / 下游, which left the upstream feature-tree lines on screen after 上游 was un-ticked. *//* 1.23.0 (user 2026-11-30): dashed = AI 生成 and nothing else. EVERY AI line (e-ai grey, e-ai-dir blue / orange) is hidden by the「AI 生成」legend switch (filter key stays 'weak'); colour of an AI line on the business path is still its direction. A code-uncertain line (ambiguous implementation, e-dashed) is now DOTTED and follows 上游 / 下游 only *//* 1.21.0: AI-asserted relation ON the business path (feature-tree binding up / down the chain) keeps the direction colour and the 上游 / 下游 switch, drawn DASHED (colour = direction, dash = not code-certain); an AI relation with no direction stays a grey 弱关联 line *//* 1.18.1: relation asserted by AI (feature-tree binding), not parsed from code: drawn as a 弱关联 line (grey dashed, own arrow), shown / hidden with the 弱关联 legend switch, never with 上游 / 下游 */
    const p=sv('path',{d:pathD(e.points),class:cls});if(mk&&e.type!=='unknown')p.setAttribute('marker-end','url(#tq-a-'+mk+')');
    if(e.id!=null)p.dataset.edge=e.id;p.dataset.kind=e.kind||e.type;if(e.title){const t=sv('title',{});t.textContent=e.title;p.appendChild(t);}
    svg.appendChild(p);
  }
  plane.appendChild(svg);
  for(const n of m.nodes){
    const d=el('div','tq-node '+n.lane+(n.state&&n.state!=='other'?' '+n.state:'')+(n.hand?' has-hand':''));
    d.style.left=n.x+'px';d.style.top=n.y+'px';if(n.w)d.style.width=(n.w+(n.state==='current'?12:0))+'px';d.dataset.node=n.id;if(n.members)d.dataset.members=JSON.stringify(n.members);
    d.tabIndex=0;d.setAttribute('role','button');d.title=n.title||((n.sub?n.sub+' ':'')+n.main);
    d.append(el('div','s',n.sub||''),el('div','m',n.main||''));
    if(n.state==='up'||n.state==='down')d.appendChild(el('span','ud'));
    if(n.hand)d.appendChild(hand(n.hand));
    /* 1.20.0: unresolved calls inside this node (the parser could not tell which method is called, so the chain may be incomplete here) */
    if(n.unresolved&&n.unresolved.count&&n.lane!=='test'){const g=el('span','gap','?'+n.unresolved.count);g.title=n.unresolved.title||('此方法内有 '+n.unresolved.count+' 处调用未能解析，链路在这里可能不完整');d.appendChild(g);d.classList.add('has-gap');}
    let t=null;
    d.addEventListener('click',()=>{if(t)return;t=setTimeout(()=>{t=null;m.onClick&&m.onClick(n.id);},220);});
    d.addEventListener('dblclick',()=>{if(t){clearTimeout(t);t=null;}m.onDblClick&&m.onDblClick(n.id);});
    d.addEventListener('keydown',ev=>{if(ev.key==='Enter')m.onDblClick&&m.onDblClick(n.id);else if(ev.key===' '){ev.preventDefault();m.onClick&&m.onClick(n.id);}});
    plane.appendChild(d);
  }
  container.appendChild(plane);
}

/* ---------- legend ---------- */
const EDGE_FILTERS=['up','down','write','read','cover','coverInd','weak'];const EDGE_FILTER_KEY='traqen.edgeFilters';
/* 1.23.1: the switch state must survive a re-render even where localStorage is unavailable (the DSH plugin renders the page in a sandboxed srcdoc iframe with an opaque origin: localStorage throws there, so every re-render fell back to "all on" and un-ticking a second switch re-enabled the first). Order: localStorage -> in-memory copy (lives as long as the document) -> host-injected window.__traqenPrefs[key]. On change the kit also calls window.__traqenPrefsSet(key, jsonString) when the host provides it, so a host can persist across reloads. */
let EDGE_FILTER_MEM=null;
function edgeFilterRaw(){try{const v=localStorage.getItem(EDGE_FILTER_KEY);if(v!=null)return v;}catch(e){}if(EDGE_FILTER_MEM!=null)return EDGE_FILTER_MEM;try{const p=window.__traqenPrefs&&window.__traqenPrefs[EDGE_FILTER_KEY];if(p!=null)return typeof p==='string'?p:JSON.stringify(p);}catch(e){}return '{}';}
function edgeFilterStore(cur){const v=JSON.stringify(cur);EDGE_FILTER_MEM=v;try{localStorage.setItem(EDGE_FILTER_KEY,v);}catch(e){}try{if(typeof window.__traqenPrefsSet==='function')window.__traqenPrefsSet(EDGE_FILTER_KEY,v);}catch(e){}}
function edgeFilterState(){const st={};for(const k of EDGE_FILTERS)st[k]=true;try{const raw=JSON.parse(edgeFilterRaw()||'{}');for(const k of EDGE_FILTERS)if(raw[k]===false)st[k]=false;}catch(e){}return st;}
function applyEdgeFilters(scope,st){if(!scope)return;for(const k of EDGE_FILTERS)scope.classList.toggle('tq-hide-'+k,st[k]===false);}
function legendItems(hands){
  const mk=(node,full,short,key)=>{const s=el(key?'label':'span',key?'f':'');const t=el('b','t',full);s.append(node,t);s._full=full;s._short=short;s._t=t;s._key=key||null;return s;};
  const sw=(cls,color,full,short,key)=>{const w=el('span','sw '+cls);if(color)w.style.background=color;return mk(w,full,short,key);};
  /* hands: with m.legend.hands = {current:{name,onClick}, previous:{name,onClick}|null} the two hand items keep their plain labels (当前查看 / 上一次查看, short: 当前 / 上一次) and become buttons that jump to that node on the map; the node name is only in the tooltip */
  const hs=(role,full,short)=>{const h=hand(role);h.style.position='static';h.style.width='14px';h.style.height='14px';
    if(!hands)return mk(h,full,short,null);
    const d=hands[role];const s=el(d&&d.onClick?'button':'span','h '+role+(d&&d.name?'':' none'));const t=el('b','t');s.append(h,t);
    s._full=full;s._short=short;s._t=t;s._key=null;s._hand=role;
    s._tip=d&&d.name?full+'：'+d.name+(d.onClick?' · 点击在图上定位':''):(role==='previous'?'还没有上一次查看的节点':full);
    if(d&&d.onClick){s.type='button';s.dataset.handJump=role;s.addEventListener('click',ev=>{ev.preventDefault();d.onClick();});}
    return s;};
  return [sw('','#60A5FA','上游路径','上游','up'),sw('','#FB923C','下游路径','下游','down'),sw('','#F472B6','写入','写入','write'),sw('','#2DD4BF','读取','读取','read'),sw('','#7C3AED','直接覆盖','直接','cover'),sw('cthin',null,'间接覆盖','间接','coverInd'),sw('dash',null,'AI 生成','AI','weak'),hs('current','当前查看','当前'),hs('previous','上一次查看','上一次')];
}
function legendTools(m){
  const out=[];
  if(m.onHelp){const q=el('button','tq-help','?');q.type='button';q.setAttribute('aria-label','线路图说明');q.title='单击选中 · 双击以它为中心';q.addEventListener('click',()=>m.onHelp());out.push(q);}
  if(m.onFit){const b=el('button','tq-btn','适应窗口');b.type='button';b.addEventListener('click',()=>m.onFit());out.push(b);}
  return out;
}
function renderFoot(container,m){
  clear(container);const f=el('div','tq-mapfoot');f.append(...legendItems());
  const hint=el('span','hint','单击选中 · 双击以它为中心');f.appendChild(hint);f.append(...legendTools({onHelp:m.onHelp,onFit:m.onFit||(()=>{})}));
  container.appendChild(f);
}

/* ---------- map bar: relation depth + detail panel switch ---------- */
function renderMapBar(container,m){
  clear(container);const bar=el('div','tq-mapbar');
  if(m.depth){bar.appendChild(el('span','lbl','关联层数'));const g=el('div','tq-depth');g.setAttribute('role','group');g.setAttribute('aria-label','关联层数');
    for(const o of m.depth.options){const b=el('button','',o.label);b.type='button';b.setAttribute('aria-pressed',String(o.value===m.depth.value));if(o.disabled)b.disabled=true;
      b.addEventListener('click',()=>m.depth.onChange&&m.depth.onChange(o.value));g.appendChild(b);}
    bar.appendChild(g);if(m.depth.custom){const w=el('label','tq-depth-custom');w.appendChild(el('span','cw','自定义'));const inp=el('input');inp.type='number';inp.min='1';if(m.depth.custom.max)inp.max=String(m.depth.custom.max);inp.setAttribute('aria-label','自定义关联层数');if(m.depth.custom.value!=null){inp.value=String(m.depth.custom.value);inp.dataset.active='true';}inp.placeholder='N';const fire=()=>{const v=parseInt(inp.value,10);if(v>=1)m.depth.custom.onChange&&m.depth.custom.onChange(v);};inp.addEventListener('change',fire);inp.addEventListener('keydown',ev=>{if(ev.key==='Enter'){ev.preventDefault();fire();}});w.append(inp,'层');bar.appendChild(w);}if(m.depth.note){if(m.stats){g.title=m.depth.note;}else bar.appendChild(el('span','note',m.depth.note));}}
  /* stats: upstream / downstream counts of the selected node, placed after the depth controls and before the legend; type breakdown goes in the tooltip */
  if(m.stats){const st=el('div','tq-mapbar-stats');st.setAttribute('role','group');st.setAttribute('aria-label','上下游统计');
    for(const k of ['up','down']){const d=m.stats[k];if(!d)continue;const it=el('span','st '+k);it.append(el('i','bul'),el('span','k',d.label||(k==='up'?'上游':'下游')),el('b','v',String(d.value)));if(d.total!=null)it.appendChild(el('span','tot','/'+d.total));it.title=[(d.label||(k==='up'?'上游':'下游'))+' '+d.value+(d.total!=null?' / 共 '+d.total:''),d.title].filter(Boolean).join(' · ');it.dataset.stat=k;st.appendChild(it);}
    bar.appendChild(st);}
  if(m.legend){const tools=el('div','tq-mapbar-tools');tools.append(...legendTools(m.legend));bar.appendChild(tools);}
  if(m.panel){const b=el('button','tq-switch');b.type='button';b.setAttribute('aria-pressed',String(!!m.panel.open));b.append(el('span','',m.panel.label||'详情侧栏'),el('span','track'));
    b.addEventListener('click',()=>m.panel.onToggle&&m.panel.onToggle(!m.panel.open));bar.appendChild(b);}
  if(m.legend){const lg=el('div','tq-mapbar-legend');const its=legendItems(m.legend.hands);
    /* line-type switches: a checkbox in front of each line item shows / hides that kind of line on the map (state kept in localStorage, applied as tq-hide-* classes on the page root) */
    if(m.legend.filters!==false){const st=edgeFilterState();const scope=()=>m.legend.scope||container.closest('.tq-app')||document.documentElement;
      for(const s of its){if(!s._key)continue;const cb=el('input');cb.type='checkbox';cb.checked=st[s._key]!==false;cb.dataset.edgeFilter=s._key;cb.setAttribute('aria-label','显示'+s._full);s.classList.toggle('off',!cb.checked);s.insertBefore(cb,s.firstChild);
        cb.addEventListener('change',()=>{const cur=edgeFilterState();cur[s._key]=cb.checked;edgeFilterStore(cur);s.classList.toggle('off',!cb.checked);applyEdgeFilters(scope(),cur);m.legend.onFilter&&m.legend.onFilter(cur);});}
      applyEdgeFilters(scope(),st);requestAnimationFrame(()=>applyEdgeFilters(scope(),edgeFilterState()));}
    lg.append(...its);bar.appendChild(lg);
    /* tiers: one row with full labels -> one row with short labels -> legend on its own second row (full labels if they fit on one line, else short) */
    const items=[...lg.children];const labels=short=>{for(const s of items){s._t.textContent=short?s._short:s._full;s.title=s._hand?s._tip:s._key?(short?s._full+' · ':'')+'勾选后在图上显示这类线':(short?s._full:'');}bar.classList.toggle('short',!!short);};
    const wrapped=()=>{const first=[...bar.children].find(c=>c.offsetParent!==null&&c.offsetWidth>0),last=bar.querySelector('.tq-switch')||bar.querySelector('.tq-mapbar-tools')||lg;return !first||lg.offsetTop-first.offsetTop>12||last.offsetTop-first.offsetTop>12||lg.scrollWidth>lg.clientWidth+1;};
    /* with stats in the bar there is a third inline tier, "compact": the 关联层数 label, the word 自定义 and the "/total" part of the stats are hidden (kept in tooltips) so the legend can stay on the first row */
    const place=()=>{bar.classList.remove('compact');labels(false);bar.classList.add('inline');if(!wrapped())return;labels(true);if(!wrapped())return;
      if(m.stats){bar.classList.add('compact');if(!wrapped())return;bar.classList.remove('compact');}
      bar.classList.remove('inline');labels(false);
      /* legend on its own row: if the stats made the controls of the first row wrap (the panel switch dropping to a second line), use the compact tier there too, so the legend stays on row 2 */
      if(m.stats){const vis=[...bar.children].filter(c=>c!==lg&&c.offsetParent!==null&&c.offsetWidth>0);if(vis.length&&vis[vis.length-1].offsetTop-vis[0].offsetTop>12)bar.classList.add('compact');}
      if(items[items.length-1].offsetTop-items[0].offsetTop>6)labels(true);};
    container.appendChild(bar);place();
    if(typeof ResizeObserver!=='undefined'){let lw=-1;const ro=new ResizeObserver(()=>{if(!bar.isConnected){ro.disconnect();return;}const w=bar.clientWidth;if(w!==lw){lw=w;place();}});ro.observe(bar);}
    return;}
  container.appendChild(bar);
}

/* ---------- search: find any node / file of the project; hits that are on the current map come first ---------- */
/* renderSearch(container,{items:[{id,label,sub?,typeLabel,lane,scope?:'graph'|'project',dir?,drawn?,keys?:[...],title?}],onPick(item),placeholder?,max?,highlight?,scope?,hotkey?,onGlobal?})
   items with scope 'graph' (default) belong to the current map, items with scope 'project' are everything else in the project (they are listed under their own heading; onPick decides what picking one does, e.g. open its page).
   The kit does the matching (case-insensitive substring over label, sub and keys), shows at most `max` (10) rows - map hits first, with up to 4 rows kept for project hits - highlights the hit, handles ↑ ↓ Enter Esc and the "/" hotkey,
   and - unless highlight===false - dims the nodes of the map that do not match while a query has at least one hit on the map (class tq-searching on the page root, search-hit on matching .tq-node). */
function renderSearch(container,m){
  clear(container);const max=m.max||10;const box=el('div','tq-gsearch');box.setAttribute('role','search');
  const ico=sv('svg',{viewBox:'0 0 24 24',class:'ic',fill:'none',stroke:'currentColor','stroke-width':'2','stroke-linecap':'round','aria-hidden':'true'});ico.append(sv('circle',{cx:'11',cy:'11',r:'7'}),sv('path',{d:'M20 20l-3.5-3.5'}));
  const inp=el('input');inp.type='search';inp.placeholder=m.placeholder||'搜索整个项目：功能、接口、方法、类、文件、表、配置键';inp.setAttribute('aria-label','搜索整个项目');inp.setAttribute('role','combobox');inp.setAttribute('aria-expanded','false');inp.setAttribute('aria-autocomplete','list');inp.autocomplete='off';inp.spellcheck=false;
  const cnt=el('span','cnt');const kbd=el('kbd','',m.hotkey===false?'':'/');const pop=el('div','tq-gsearch-pop');pop.setAttribute('role','listbox');pop.hidden=true;
  box.append(ico,inp,cnt,kbd,pop);container.appendChild(box);
  const scope=()=>m.scope||container.closest('.tq-app')||document.documentElement;
  const norm=x=>String(x==null?'':x).toLowerCase();const inGraph=it=>it.scope!=='project';
  let hits=[],act=-1;
  const paint=ids=>{if(m.highlight===false)return;const sc=scope();const on=!!(ids&&ids.size);let shown=0;sc.classList.toggle('tq-searching',on);
    for(const n of sc.querySelectorAll('.tq-node[data-node]')){let hit=false;if(on){hit=ids.has(n.dataset.node);if(!hit&&n.dataset.members){try{hit=JSON.parse(n.dataset.members).some(x=>ids.has(typeof x==='string'?x:(x&&x.id)));}catch(e){}}}n.classList.toggle('search-hit',hit);if(hit)shown++;}
    /* no node drawn on the map matches (all hits are not drawn, or elsewhere in the project): leave the map as it is */
    if(on&&!shown)sc.classList.remove('tq-searching');};
  const mark=(text,q)=>{const f=document.createDocumentFragment();const i=norm(text).indexOf(q);if(q&&i>=0){f.append(text.slice(0,i));f.appendChild(el('mark','',text.slice(i,i+q.length)));f.append(text.slice(i+q.length));}else f.append(text);return f;};
  const close=()=>{pop.hidden=true;inp.setAttribute('aria-expanded','false');act=-1;};
  const rowsEl=()=>[...pop.querySelectorAll('.row')];
  const setAct=i=>{act=i;rowsEl().forEach((r,k)=>{r.classList.toggle('act',k===i);r.setAttribute('aria-selected',String(k===i));if(k===i&&r.scrollIntoView)r.scrollIntoView({block:'nearest'});});};
  const reset=()=>{inp.value='';cnt.textContent='';close();paint(null);};
  const pick=it=>{reset();inp.blur();m.onPick&&m.onPick(it);};
  const run=()=>{const q=norm(inp.value).trim();clear(pop);hits=[];act=-1;
    if(!q){cnt.textContent='';close();paint(null);return;}
    const g=[],p=[];for(const it of (m.items||[])){const l=norm(it.label);let sc=-1;if(l.startsWith(q))sc=0;else if(l.includes(q))sc=1;else if(norm(it.sub).includes(q))sc=2;else if((it.keys||[]).some(k=>norm(k).includes(q)))sc=3;if(sc>=0)(inGraph(it)?g:p).push([sc,it]);}
    const ord=(a,b)=>a[0]-b[0]||(b[1].drawn===false?0:1)-(a[1].drawn===false?0:1)||a[1].label.length-b[1].label.length||(a[1].label<b[1].label?-1:1);
    g.sort(ord);p.sort(ord);const total=g.length+p.length;
    const np=Math.min(p.length,Math.max(4,max-g.length));const ng=Math.min(g.length,max-np);
    const gs=g.slice(0,ng).map(x=>x[1]),ps=p.slice(0,np).map(x=>x[1]);hits=gs.concat(ps);
    cnt.textContent=total?(total+' 个结果'+(g.length&&p.length?'（当前图谱 '+g.length+'）':'')):'';paint(new Set(g.map(x=>x[1].id)));
    if(!total){pop.appendChild(el('div','empty','项目中没有匹配「'+inp.value.trim()+'」的内容'));
      if(m.onGlobal){const b=el('button','glob',m.globalLabel||'在全库搜索');b.type='button';b.addEventListener('mousedown',ev=>ev.preventDefault());b.addEventListener('click',()=>{const v=inp.value.trim();reset();m.onGlobal(v);});pop.appendChild(b);}}
    else{let i=0;const add=(list,head,rest)=>{if(!list.length)return;if(head)pop.appendChild(el('div','grp',head));
        for(const it of list){const k=i++;const r=el('button','row');r.type='button';r.setAttribute('role','option');r.dataset.id=it.id;r.dataset.scope=inGraph(it)?'graph':'project';
          const tag=el('span','tq-tag '+(it.lane||''),it.typeLabel||'');const nm=el('span','nm');nm.appendChild(mark(it.label,q));if(it.sub){const sb=el('small','');sb.appendChild(mark(it.sub,q));nm.appendChild(sb);}
          const meta=el('span','meta',[it.dir,it.drawn===false?'未画出':'',inGraph(it)?'':(it.hint||'')].filter(Boolean).join(' · '));r.append(tag,nm,meta);r.title=it.title||it.label;
          r.addEventListener('mousedown',ev=>ev.preventDefault());r.addEventListener('mouseenter',()=>setAct(k));r.addEventListener('click',()=>pick(it));pop.appendChild(r);}
        if(rest>0)pop.appendChild(el('div','more','还有 '+rest+' 个，继续输入以缩小范围'));};
      add(gs,p.length?'当前图谱 · '+g.length:'',g.length-gs.length);add(ps,'项目其他位置 · '+p.length,p.length-ps.length);
      pop.appendChild(el('div','keys','↑↓ 选择 · 回车打开 · Esc 关闭'));setAct(0);}
    pop.hidden=false;inp.setAttribute('aria-expanded','true');};
  inp.addEventListener('input',run);inp.addEventListener('focus',()=>{if(inp.value.trim())run();});
  inp.addEventListener('keydown',ev=>{if(ev.key==='ArrowDown'){ev.preventDefault();if(pop.hidden)run();else if(hits.length)setAct((act+1)%hits.length);}
    else if(ev.key==='ArrowUp'){ev.preventDefault();if(hits.length)setAct((act-1+hits.length)%hits.length);}
    else if(ev.key==='Enter'){ev.preventDefault();if(!pop.hidden&&hits[act])pick(hits[act]);}
    else if(ev.key==='Escape'){ev.preventDefault();if(inp.value)reset();else inp.blur();}});
  inp.addEventListener('blur',()=>{close();if(!inp.value.trim())paint(null);});
  if(m.hotkey!==false){const prev=container._tqHot;if(prev)document.removeEventListener('keydown',prev);const hot=ev=>{if(!box.isConnected){document.removeEventListener('keydown',hot);return;}if(ev.key!=='/'||ev.ctrlKey||ev.metaKey||ev.altKey)return;const t=ev.target;if(t&&(t.tagName==='INPUT'||t.tagName==='TEXTAREA'||t.tagName==='SELECT'||t.isContentEditable))return;ev.preventDefault();inp.focus();};container._tqHot=hot;document.addEventListener('keydown',hot);}
  return {focus:()=>inp.focus(),clear:reset};
}

/* ---------- detail viewer (content of the selected node, for the side panel) ---------- */
function detailTabs(container,t){
  if(!t||!t.items||!t.items.length)return;const g=el('div','tq-dv-tabs');g.setAttribute('role','tablist');
  for(const it of t.items){const b=el('button','',it.label);b.type='button';b.setAttribute('role','tab');b.setAttribute('aria-selected',String(it.key===t.active));if(it.disabled)b.disabled=true;b.addEventListener('click',()=>{if(it.key!==t.active&&t.onChange)t.onChange(it.key);});g.appendChild(b);}
  container.appendChild(g);
}
function copyBtn(text){
  const b=el('button','tq-copy','复制');b.type='button';b.setAttribute('aria-label','复制 '+text);
  b.addEventListener('click',()=>{const done=()=>{b.textContent='已复制';b.classList.add('ok');setTimeout(()=>{b.textContent='复制';b.classList.remove('ok');},1400);};
    const fb=()=>{const ta=document.createElement('textarea');ta.value=text;ta.style.position='fixed';ta.style.opacity='0';document.body.appendChild(ta);ta.select();try{document.execCommand('copy');done();}catch(e){}ta.remove();};
    if(navigator.clipboard&&navigator.clipboard.writeText)navigator.clipboard.writeText(text).then(done,fb);else fb();});
  return b;
}
const SRC_LABEL={repo:'仓库文件',parsed:'代码解析',ai:'AI 生成'};
const SRC_TIP={repo:'仓库里原样存在的文件内容',parsed:'由解析器从代码的注解与签名读出，不经 AI',ai:'由 AI 根据代码与参考材料撰写；核对只针对它引用的代码位置'};
const CHK_TIP={ok:'引用的接口、方法、表、代码位置都能在代码里对上（不代表业务描述无误）',diff:'有引用在代码里对不上，点开查看',none:'还没有做过核对',na:'内容里没有可与代码比对的引用'};
function provChips(o){
  const out=[];if(!o)return out;
  const mk=(cls,text,tip,fn)=>{const c=el(fn?'button':'span','tq-prov '+cls,text);if(fn){c.type='button';c.addEventListener('click',ev=>{ev.stopPropagation();fn();});}c.title=tip||'';return c;};
  if(o.source&&SRC_LABEL[o.source.kind])out.push(mk('src '+o.source.kind,o.source.label||SRC_LABEL[o.source.kind],o.source.title||SRC_TIP[o.source.kind],o.source.onClick));
  if(o.check){const st=o.check.state;const text=o.check.label||(st==='ok'?'与代码一致':st==='diff'?((o.check.count||'')+' 处不符').trim():st==='na'?'无法核对':'未核对');out.push(mk('chk '+st,text,o.check.title||CHK_TIP[st],o.check.onClick));}
  return out;
}
function renderDetail(container,m){
  clear(container);detailTabs(container,m.tabs);
  const head=el('div','tq-dv-head');const row=el('div','row');row.appendChild(el('span','tq-dv-type '+(m.lane||''),m.typeLabel||''));
  for(const t of (m.tags||[])){const c=el('span','tq-dv-type',typeof t==='string'?t:t.label);if(t&&t.title)c.title=t.title;row.appendChild(c);}row.append(...provChips(m));head.appendChild(row);
  head.appendChild(el('h2','tq-dv-name',m.name||''));if(m.sub)head.appendChild(el('div','tq-dv-sub',m.sub));container.appendChild(head);
  if(m.meta&&m.meta.length){const dl=el('dl','tq-dv-meta');for(const r of m.meta){dl.appendChild(el('dt','',r.k));const dd=el('dd',r.mono?'mono':'');
      if(r.href||r.onClick){const a=el('a','',r.v);a.href=r.href||'#';if(r.onClick)a.addEventListener('click',ev=>{ev.preventDefault();r.onClick();});dd.appendChild(a);}else dd.textContent=r.v;dl.appendChild(dd);}container.appendChild(dl);}
  const secs=m.sections||[];let fillAt=-1;secs.forEach((s,i)=>{if(s.kind==='code')fillAt=i;});
  secs.forEach((s,si)=>{const sec=el('section','tq-dv-sec'+(si===fillAt?' fill':''));const h=el('h3','',s.title||'');h.append(...provChips(s));if(s.loc){if(s.onLoc){const la=el('a','loc',s.loc);la.href='#';la.title=s.locTitle||s.loc;la.addEventListener('click',ev=>{ev.preventDefault();s.onLoc();});h.appendChild(la);}else{const ls=el('span','loc',s.loc);ls.title=s.locTitle||s.loc;h.appendChild(ls);}}sec.appendChild(h);
    if(s.kind==='code'){const pre=el('pre','tq-dv-code');const start=s.startLine||1;const hl=new Set(s.highlight||[]);
      (s.lines||[]).forEach((t,i)=>{const n=start+i;const ln=el('div','ln'+(hl.has(n)?' hl':''));ln.append(el('i','',String(n)),el('span','',t));pre.appendChild(ln);});sec.appendChild(pre);}
    else if(s.kind==='list'){if(!s.items||!s.items.length)sec.appendChild(el('p','tq-dv-empty',s.empty||'无'));else{const ul=el('ul','tq-dv-list');
        for(const it of s.items){const li=el('li',it.mono?'mono':'');if(it.href||it.onClick){const a=el('a','',it.label);a.href=it.href||'#';if(it.onClick)a.addEventListener('click',ev=>{ev.preventDefault();it.onClick();});li.appendChild(a);}else li.textContent=it.label;if(it.note)li.append(' ',el('span','tq-dv-sub',it.note));ul.appendChild(li);}sec.appendChild(ul);}}
    else if(s.kind==='table'){if(!s.rows||!s.rows.length)sec.appendChild(el('p','tq-dv-empty',s.empty||'无'));else{const wrap=el('div','tq-dv-tablewrap');const tb=el('table','tq-dv-table');const thead=el('thead');const hr=el('tr');for(const c of (s.columns||[]))hr.appendChild(el('th','',c.label));thead.appendChild(hr);tb.appendChild(thead);const body=el('tbody');
        for(const r of s.rows){const tr=el('tr');for(const c of (s.columns||[])){const v=r[c.key];const td=el('td',c.mono?'mono':'');if(v&&typeof v==='object'){if(v.onClick||v.href){const a2=el('a','',v.label);a2.href=v.href||'#';if(v.onClick)a2.addEventListener('click',ev=>{ev.preventDefault();v.onClick();});td.appendChild(a2);}else td.textContent=v.label==null?'':String(v.label);if(v.indent)td.style.paddingLeft=(8+v.indent*14)+'px';if(v.tag)td.append(' ',el('span','tq-dv-tag',v.tag));}else td.textContent=v==null?'':String(v);tr.appendChild(td);}body.appendChild(tr);}
        tb.appendChild(body);wrap.appendChild(tb);sec.appendChild(wrap);if(s.note)sec.appendChild(el('p','tq-dv-empty',s.note));}}
    else if(s.kind==='empty')sec.appendChild(el('p','tq-dv-empty',s.text||'无'));
    else for(const p of [].concat(s.text||[]))sec.appendChild(el('p','tq-dv-text',p));
    container.appendChild(sec);});
  if(m.actions&&m.actions.length){const a=el('div','tq-dv-actions');for(const x of m.actions){const b=el('button','tq-btn',x.label);b.type='button';b.addEventListener('click',()=>x.onClick&&x.onClick());a.appendChild(b);}container.appendChild(a);}
}

/* ---------- source viewer (a whole file in the side panel, with its full path ready to copy) ---------- */
/* file tree for the source viewer: folders expand / collapse, single-child folder chains are shown as one row */
const TREE_STATE=new WeakMap();
function renderFileTree(host,t,stateKey){
  let st=TREE_STATE.get(stateKey);if(!st){st={open:new Set(),hidden:false,scroll:0};TREE_STATE.set(stateKey,st);}
  const act=t.activePath||'';if(act){const parts=act.split('/');for(let i=1;i<parts.length;i++)st.open.add(parts.slice(0,i).join('/'));}
  const box=el('section','tq-ftree'+(st.hidden?' collapsed':''));const head=el('button','tq-ftree-head');head.type='button';head.setAttribute('aria-expanded',String(!st.hidden));
  head.append(el('span','caret'),el('span','ttl',t.title||'目录'));if(t.note)head.appendChild(el('span','note',t.note));box.appendChild(head);
  const body=el('div','tq-ftree-body');body.setAttribute('role','tree');box.appendChild(body);
  const draw=()=>{clear(body);const walk=(nodes,depth)=>{for(let n of nodes){let label=n.name;
        if(n.type==='dir'){while(n.children&&n.children.length===1&&n.children[0].type==='dir'){n=n.children[0];label+='/'+n.name;}}
        const row=el('button','tq-ftree-row '+(n.type==='dir'?'dir':'file')+(n.path===act?' active':''));row.type='button';row.setAttribute('role','treeitem');row.style.paddingLeft=(8+depth*14)+'px';row.title=n.path;
        if(n.type==='dir'){const open=st.open.has(n.path);row.setAttribute('aria-expanded',String(open));row.append(el('span','caret'),el('span','nm',label));if(n.count!=null)row.appendChild(el('span','ct',String(n.count)));
          const node=n;row.addEventListener('click',()=>{if(st.open.has(node.path))st.open.delete(node.path);else st.open.add(node.path);st.scroll=body.scrollTop;draw();body.scrollTop=st.scroll;});
          body.appendChild(row);if(open)walk(n.children||[],depth+1);}
        else{row.append(el('span','dot'),el('span','nm',label));const node=n;row.addEventListener('click',()=>{st.scroll=body.scrollTop;t.onSelect&&t.onSelect(node.path);});body.appendChild(row);}
      }};walk(t.nodes||[],0);};
  draw();
  head.addEventListener('click',()=>{st.hidden=!st.hidden;box.classList.toggle('collapsed',st.hidden);head.setAttribute('aria-expanded',String(!st.hidden));});
  body.addEventListener('scroll',()=>{st.scroll=body.scrollTop;},{passive:true});
  host.appendChild(box);
  requestAnimationFrame(()=>{const a=body.querySelector('.active');if(a){const top=a.offsetTop-body.offsetTop;if(top<body.scrollTop||top>body.scrollTop+body.clientHeight-28)body.scrollTop=Math.max(0,top-body.clientHeight/2);}else body.scrollTop=st.scroll;});
}
/* one switch per alternative file (e.g. the same config key in several environment files): only one is shown at a time */
function srcVariants(container,v){
  if(!v||!v.items||v.items.length<2)return;const box=el('div','tq-src-variants');if(v.label)box.appendChild(el('span','k',v.label));
  const g=el('div','tq-dv-tabs');g.setAttribute('role','tablist');
  for(const it of v.items){const b=el('button','',it.label);b.type='button';b.setAttribute('role','tab');b.setAttribute('aria-selected',String(!!it.active));if(it.title)b.title=it.title;
    if(it.note)b.appendChild(el('span','note',it.note));b.addEventListener('click',()=>{if(!it.active&&it.onClick)it.onClick();});g.appendChild(b);}
  box.appendChild(g);container.appendChild(box);
}
function renderSource(container,m){
  clear(container);detailTabs(container,m.tabs);
  if(m.empty){srcVariants(container,m.variants);if(m.tree)renderFileTree(container,m.tree,container);container.appendChild(el('p','tq-dv-empty',m.empty));return;}
  const head=el('div','tq-dv-head');const row=el('div','row');row.appendChild(el('span','tq-dv-type',m.typeLabel||'源码'));for(const t of (m.tags||[])){const c=el('span','tq-dv-type',typeof t==='string'?t:t.label);if(t&&t.title)c.title=t.title;row.appendChild(c);}row.append(...provChips(m));head.appendChild(row);
  head.appendChild(el('h2','tq-dv-name',m.fileName||''));container.appendChild(head);
  srcVariants(container,m.variants);
  if(m.tree)renderFileTree(container,m.tree,container);
  if(m.paths&&m.paths.length){const box=el('div','tq-src-paths');for(const p of m.paths){const r=el('div','tq-src-path');r.append(el('span','k',p.k),el('code','v',p.v));if(p.copy!==false)r.appendChild(copyBtn(p.v));box.appendChild(r);}container.appendChild(box);}
  const sec=el('section','tq-dv-sec fill');const h=el('h3','',m.title||'文件内容');if(m.rangeLabel)h.appendChild(el('span','loc',m.rangeLabel));sec.appendChild(h);
  const pre=el('pre','tq-dv-code');const start=m.startLine||1;const r=m.range||null;let firstHl=null;
  (m.lines||[]).forEach((t,i)=>{const n=start+i;const on=r&&n>=r.start&&n<=(r.end||r.start);const ln=el('div','ln'+(on?' hl':''));ln.append(el('i','',String(n)),el('span','',t));if(on&&!firstHl)firstHl=ln;pre.appendChild(ln);});
  sec.appendChild(pre);container.appendChild(sec);
  if(firstHl)requestAnimationFrame(()=>{pre.scrollTop=Math.max(0,firstHl.offsetTop-pre.offsetTop-72);});
  if(m.actions&&m.actions.length){const a=el('div','tq-dv-actions');for(const x of m.actions){const b=el('button','tq-btn',x.label);b.type='button';b.addEventListener('click',()=>x.onClick&&x.onClick());a.appendChild(b);}container.appendChild(a);}
}

/* ---------- splitter between the map column and the detail panel ---------- */
function renderSplitter(main,m){
  m=m||{};const min=m.min||320,minMap=m.minMap||360,def=m.defaultWidth||460;
  let sp=main.querySelector(':scope>.tq-splitter');
  if(!sp){sp=el('div','tq-splitter');sp.setAttribute('role','separator');sp.setAttribute('aria-orientation','vertical');sp.setAttribute('aria-label','拖动调整线路图与详情侧栏的宽度');sp.tabIndex=0;sp.title='拖动调整宽度 · 双击恢复默认';sp.appendChild(el('i'));main.appendChild(sp);}
  const limit=()=>Math.max(min,main.clientWidth-minMap-14-48);
  const clamp=w=>Math.round(Math.min(limit(),Math.max(min,w)));
  const cur=()=>{const d=main.querySelector(':scope>.tq-detail');return d?d.getBoundingClientRect().width:def;};
  const set=w=>{w=clamp(w);main.style.setProperty('--tq-detail-w',w+'px');sp.setAttribute('aria-valuenow',String(w));sp.setAttribute('aria-valuemin',String(min));sp.setAttribute('aria-valuemax',String(limit()));return w;};
  set(m.width||def);
  const cb=sp._tq={onResize:m.onResize,onCommit:m.onCommit};
  if(sp.dataset.bound)return {set,get:cur};sp.dataset.bound='1';
  /* keep the panel's bottom edge 16px above the viewport bottom at any scroll position */
  const fitH=()=>{if(!main.isConnected){window.removeEventListener('scroll',fitH);window.removeEventListener('resize',fitH);return;}const top=Math.max(16,Math.round(main.getBoundingClientRect().top)+16);main.style.setProperty('--tq-detail-offset',(top+16)+'px');};
  window.addEventListener('scroll',fitH,{passive:true});window.addEventListener('resize',fitH);fitH();
  let drag=null,raf=0;
  sp.addEventListener('pointerdown',ev=>{if(ev.button!==0)return;ev.preventDefault();drag={x:ev.clientX,w:cur()};sp.setPointerCapture(ev.pointerId);sp.classList.add('dragging');document.body.classList.add('tq-resizing');});
  sp.addEventListener('pointermove',ev=>{if(!drag)return;const w=set(drag.w-(ev.clientX-drag.x));if(!raf)raf=requestAnimationFrame(()=>{raf=0;sp._tq.onResize&&sp._tq.onResize(w);});});
  const end=ev=>{if(!drag)return;drag=null;sp.classList.remove('dragging');document.body.classList.remove('tq-resizing');try{sp.releasePointerCapture(ev.pointerId);}catch(e){}sp._tq.onCommit&&sp._tq.onCommit(clamp(cur()));};
  sp.addEventListener('pointerup',end);sp.addEventListener('pointercancel',end);
  sp.addEventListener('dblclick',()=>{const w=set(def);sp._tq.onResize&&sp._tq.onResize(w);sp._tq.onCommit&&sp._tq.onCommit(w);});
  sp.addEventListener('keydown',ev=>{const k=ev.key;if(k!=='ArrowLeft'&&k!=='ArrowRight'&&k!=='Home')return;ev.preventDefault();const w=k==='Home'?set(def):set(cur()+(k==='ArrowLeft'?24:-24));sp._tq.onResize&&sp._tq.onResize(w);sp._tq.onCommit&&sp._tq.onCommit(w);});
  return {set,get:cur};
}

/* ---------- below-map: alert strip, one-line path card, relation list ---------- */
function renderAlert(container,m){
  clear(container);if(!m||!m.items||!m.items.length)return;
  for(const it of m.items){const d=el('div','tq-alert');d.append(el('b','',it.label),document.createTextNode(it.text||''));
    if(it.onClick){const a=el('a','',it.action||'查看');a.href='#';a.addEventListener('click',ev=>{ev.preventDefault();it.onClick();});d.appendChild(a);}container.appendChild(d);}
}
function renderPathCard(container,m){
  clear(container);const c=el('div','tq-pathcard');c.appendChild(el('h3','','怎么关联到 '+m.subjectName));
  if(!m.steps||!m.steps.length){c.appendChild(el('span','tq-side-note',m.empty||'当前查看即为本页节点。'));container.appendChild(c);return;}
  m.steps.forEach((s,i)=>{if(i===0)c.appendChild(el('span','n'+(s.fromCurrent?' cur':''),s.from));
    c.appendChild(el('span','r '+s.rel.kind+(s.rel.dir?' '+s.rel.dir:''),s.rel.label+' →'));c.appendChild(el('span','n'+(s.toCurrent?' cur':''),s.to));
    if(s.loc){const a=el('a','',s.loc.label);a.href=s.loc.href||'#';if(s.loc.onClick)a.addEventListener('click',ev=>{ev.preventDefault();s.loc.onClick();});c.appendChild(a);}});
  container.appendChild(c);
}
function renderList(container,m){
  clear(container);const sec=el('section','tq-list');
  const h=el('div','tq-list-head');h.appendChild(el('h3','',m.title||'关联清单'));if(m.sub)h.appendChild(el('span','sub',m.sub));
  const tools=el('div','tq-list-tools');
  if(m.filter){const inp=el('input');inp.type='search';inp.placeholder=m.filter.placeholder||'筛选名称';inp.value=m.filter.value||'';inp.setAttribute('aria-label','筛选名称');inp.addEventListener('input',()=>m.filter.onInput&&m.filter.onInput(inp.value));tools.appendChild(inp);}
  for(const sel of [m.direction,m.sort]){if(!sel)continue;const s=el('select');s.setAttribute('aria-label',sel.label||'');for(const o of sel.options){const op=el('option','',o.label);op.value=o.value;if(o.value===sel.value)op.selected=true;s.appendChild(op);}s.addEventListener('change',()=>sel.onChange&&sel.onChange(s.value));tools.appendChild(s);}
  h.appendChild(tools);sec.appendChild(h);
  const h2=el('div','tq-list-head');const tabs=el('div','tq-tabs');
  for(const t of (m.tabs||[])){const b=el('button','tq-tab '+(t.lane||''),t.label);b.type='button';b.appendChild(el('b','',t.countText!=null?t.countText:String(t.count)));b.setAttribute('aria-pressed',String(t.key===m.activeTab));b.addEventListener('click',()=>m.onTab&&m.onTab(t.key));tabs.appendChild(b);}
  h2.appendChild(tabs);if(m.tabsNote){const n=el('span','sub',m.tabsNote);n.style.marginLeft='auto';h2.appendChild(n);}sec.appendChild(h2);
  if(!m.rows||!m.rows.length){sec.appendChild(el('div','tq-list-empty',m.empty||'没有符合条件的关联'));}
  else{const tb=el('table','tq-table');const thead=el('thead');const trh=el('tr');for(const col of m.columns)trh.appendChild(el('th','',col.label));thead.appendChild(trh);tb.appendChild(thead);const body=el('tbody');
    for(const r of m.rows){const tr=el('tr',r.selected?'sel':'');tr.tabIndex=0;if(r.onClick){tr.addEventListener('click',()=>r.onClick());tr.addEventListener('keydown',ev=>{if(ev.key==='Enter')r.onClick();});}
      for(const col of m.columns){const td=el('td');const v=r.cells[col.key];
        if(col.key==='name'){td.className='nm';td.append(v.label);if(v.tag){td.append(' ');td.appendChild(el('span','tq-tag',v.tag));}if(v.sub)td.appendChild(el('small','',v.sub));}
        else if(!v){}
        else if(v.type==='dir'){const s=el('span','tq-dir '+v.dir);s.append(el('i'),v.label||(v.dir==='up'?'上游':'下游'));td.appendChild(s);}
        else if(v.type==='link'){const a=el('a','',v.label);a.href=v.href||'#';a.addEventListener('click',ev=>{ev.stopPropagation();if(v.onClick){ev.preventDefault();v.onClick();}});td.appendChild(a);}
        else if(v.type==='tag'){if(v.onClick){const b=el('button','tq-tag btn '+(v.variant||''),v.label);b.type='button';b.addEventListener('click',ev=>{ev.stopPropagation();v.onClick();});td.appendChild(b);}else td.appendChild(el('span','tq-tag '+(v.variant||''),v.label));}
        else td.textContent=v.label!=null?v.label:String(v);
        tr.appendChild(td);}
      body.appendChild(tr);}
    tb.appendChild(body);sec.appendChild(tb);}
  if(m.foot)sec.appendChild(el('div','tq-list-foot',m.foot));
  container.appendChild(sec);
}

/* ---------- cards ---------- */
function renderCards(container,m){
  clear(container);const g=el('div','tq-cards');
  const c1=el('div','tq-card');c1.appendChild(el('h3','','怎么关联到 '+m.subjectName));
  if(!m.steps||!m.steps.length){c1.appendChild(el('p','tq-side-note','当前查看即为本页节点。'));}
  else{const ol=el('ol','tq-path');
    for(const s of m.steps){const li=el('li');li.append(s.from+' ');const r=el('span','rel '+s.rel.kind+(s.rel.dir?' '+s.rel.dir:''),s.rel.label);li.append(r,' '+s.to+' ');
      if(s.loc){const a=el('a','',s.loc.label);a.href=s.loc.href||'#';if(s.loc.onClick)a.addEventListener('click',ev=>{ev.preventDefault();s.loc.onClick();});li.appendChild(a);}ol.appendChild(li);}
    c1.appendChild(ol);}
  const c2=el('div','tq-card');c2.appendChild(el('h3','',m.currentName+' 的关联'));
  const chips=el('div','tq-chips');
  for(const c of m.chips){const a=el('a','tq-chip '+(c.lane||''),c.label);a.href=c.href||'#';if(c.onClick)a.addEventListener('click',ev=>{ev.preventDefault();c.onClick();});chips.appendChild(a);}
  c2.appendChild(chips);g.append(c1,c2);container.appendChild(g);
}


/* 1.22.3: logo = 按图寻源 monochrome line icon (user 2026-11-29: follow DSH line-icon style). stroke=currentColor; favicon uses ink. */
const LOGO_INNER='<path d="M3 6.5 9 4l6 2.5L21 4v13.5L15 20l-6-2.5L3 20Z"/><path d="M9 4v13.5"/><path d="M15 6.5V20"/><path d="M5.5 15.5 9 13.5l3 1.5 3.6-3.8"/><circle cx="17.2" cy="9.6" r="1.9"/>';
const LOGO_SVG='<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="#1F3A3F" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">'+LOGO_INNER+'</svg>';
function logoIcon(size){const w=document.createElement('span');w.className='tq-tb-icon';w.setAttribute('aria-hidden','true');w.innerHTML='<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="'+size+'" height="'+size+'" fill="none" stroke="currentColor" stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">'+LOGO_INNER+'</svg>';return w;}
function setFavicon(){let l=document.querySelector('link[rel="icon"][data-tq]');if(!l){l=document.createElement('link');l.rel='icon';l.type='image/svg+xml';l.dataset.tq='1';document.head.appendChild(l);}l.href='data:image/svg+xml,'+encodeURIComponent(LOGO_SVG);}
/* 1.22.0: top bar (user-picked option A, 2026-11-28): white bar, logo, tabs with ink underline, right side = project · module · corpus commit, evidence-check chip, analyzer chip.
   o = {tabs:[{key,label,href}], active:key, brand:'原委', tagline:'从业务读起，到源码求证', project:{name,module,commit}, evidence:{passed,total}, analyzer:'0.11.1', onTab:(key)=>{}} */
function renderTopBar(container,o){
  clear(container);o=o||{};
  const bar=el('header','tq-topbar');
  const logo=el('a','tq-tb-logo');logo.href=o.homeHref||'#';const w=el('span','tq-tb-word'+(/[\u4e00-\u9fff]/.test(o.brand||'')?' cjk':''));w.append(o.brand||'traqen');logo.appendChild(logoIcon(26));logo.appendChild(w);if(o.favicon!==false)setFavicon();if(o.tagline)logo.appendChild(el('span','tq-tb-tag',o.tagline));bar.appendChild(logo);
  const nav=el('nav','tq-tb-nav');nav.setAttribute('aria-label','主导航');
  for(const t of (o.tabs||[])){const a=el('a',t.key===o.active?'on':null,t.label);a.href=t.href||'#';if(t.key===o.active)a.setAttribute('aria-current','page');if(o.onTab)a.addEventListener('click',ev=>{ev.preventDefault();o.onTab(t.key);});nav.appendChild(a);}
  bar.appendChild(nav);
  const r=el('div','tq-tb-right');
  if(o.project&&o.project.paths&&o.project.paths.length){const pp=el('div','tq-tb-paths');for(const it of o.project.paths){const row=el('div','tq-tb-path');row.appendChild(el('b',null,it.label||''));const c=el('code',null,it.value||'');row.appendChild(c);row.title=(it.label||'')+'：'+(it.value||'');pp.appendChild(row);}r.appendChild(pp);}
  else if(o.project){const p=el('span','tq-tb-proj');p.appendChild(el('b',null,o.project.name||''));if(o.project.module)p.append(' · '+o.project.module);if(o.project.commit){p.append(' · ');p.appendChild(el('code',null,o.project.commit));}p.title=[o.project.name,o.project.module,o.project.commit].filter(Boolean).join(' · ');r.appendChild(p);}
  if(o.evidence&&o.evidence.total!=null){const ok=o.evidence.passed===o.evidence.total;const c=el('span','tq-tb-chip '+(ok?'ok':'bad'));c.appendChild(el('i','tq-tb-dot'));c.append('证据核对 '+Number(o.evidence.passed).toLocaleString('en-US')+' / '+Number(o.evidence.total).toLocaleString('en-US'));c.title=ok?'全部代码解析关系已按引用源码行核对通过':'有关系未通过源码核对，见诊断页';r.appendChild(c);}
  if(o.analyzer){const v=el('span','tq-tb-chip ver');v.append('分析器 ');v.appendChild(el('code',null,o.analyzer));r.appendChild(v);}
  bar.appendChild(r);container.appendChild(bar);return bar;
}
window.TraqenKit={version:'1.23.2',LOGO_SVG,setFavicon,renderTopBar,renderTree,renderStats,renderSearch,renderMap,renderMapBar,renderDetail,renderSource,renderSplitter,renderAlert,renderPathCard,renderList,renderFoot,renderCards,edgeFilterState,
  geometry:{nodeW:152,nodeH:44,colStep:172,laneHeaderH:58,rowPitch:56,firstRowY:58,laneInset:10,stripW:44,dataLaneW:180,curGrow:12,nodeMaxW:220,minColGap:20}};
})();
