"""T13 workbench presentation. All relationship facts come from the payload."""

if __package__:
    from .config_ui import config_template
    from .rework_ui import rework_template
    from .tree_ui import TREE_CSS, TREE_JS
else:
    from config_ui import config_template
    from rework_ui import rework_template
    from tree_ui import TREE_CSS, TREE_JS

WORKBENCH_CSS = r'''
/* T13: one top navigation, an explorer, a reading surface and source evidence. */
body{font-size:13px}.workbench-bar{height:62px;background:var(--nav);color:#c7d4df;display:flex;align-items:center;gap:28px;padding:0 24px;position:sticky;top:0;z-index:30;border-bottom:1px solid #274052}.workbench-brand{font-size:23px;font-weight:800;color:white;letter-spacing:-1px}.workbench-brand span{color:#60c7c4}.workbench-nav{display:flex;height:100%;gap:24px;align-items:stretch}.workbench-nav>a{display:flex;align-items:center;color:#b7c7d5;border-bottom:3px solid transparent;white-space:nowrap}.workbench-nav>a.active{color:#8de2d7;border-bottom-color:#62d4c6}.global-search-box{margin-left:auto;width:min(350px,30vw);position:relative}.global-search-box>input{width:100%;background:#1c3449;color:#fff;border:1px solid #3a5166;border-radius:6px;padding:7px 12px}.global-search-box>input::placeholder{color:#a0b3c3}.global-results{position:absolute;right:0;top:43px;width:min(600px,90vw);max-height:75vh;overflow:auto;background:white;color:var(--ink);border:1px solid var(--line);box-shadow:var(--shadow);padding:15px;border-radius:8px}.global-results h3{color:var(--muted);margin:12px 0 5px}.search-result{padding:8px 0;border-bottom:1px solid var(--line);display:flex;gap:10px;align-items:center}.search-result>a:first-child{flex:1;min-width:0;overflow-wrap:anywhere}.app{grid-template-columns:292px minmax(0,1fr);min-height:calc(100vh - 62px)}.workspace{min-width:0;margin-right:0!important}.explorer{background:white;border-right:1px solid var(--line);position:sticky;top:62px;height:calc(100vh - 62px);overflow:auto;display:flex;flex-direction:column;padding:18px 14px}.explorer-tabs{display:flex;gap:4px;border-bottom:1px solid var(--line);padding-bottom:12px}.explorer-tabs button{flex:1;font-size:12px;font-weight:700}.explorer-tabs button.active{background:var(--accent-bg);color:var(--accent);border-color:#9fcbd1}.explorer-filter{width:100%;margin:13px 0;padding:7px;border:1px solid var(--line);background:white;border-radius:5px}.explorer-tree{margin:4px 0 24px;overflow-wrap:anywhere}.explorer-tree details{margin:4px 0}.explorer-tree summary{cursor:pointer;padding:5px 3px;color:#354b60;font-weight:600}.explorer-tree details>div{padding-left:13px;border-left:1px solid #e8edf2;margin-left:6px}.tree-item{padding:7px 5px;margin:2px 0;border-radius:5px;display:block;font-size:12px}.tree-item.active{background:var(--accent-bg);box-shadow:inset 3px 0 var(--accent)}.tree-item .doc-state{font-size:9px;padding:0 4px}.tree-item-meta{display:flex;gap:5px;flex-wrap:wrap;margin-top:4px;color:var(--muted);font-size:10px}.tree-item-meta .http{font-size:9px;min-width:0;padding:1px 5px}.tree-explain{font-size:11px;color:var(--muted);padding:10px 4px}.explorer-bottom{margin-top:auto;border-top:1px solid var(--line);padding-top:15px}.explorer-bottom>a{display:block;padding:5px;font-size:12px}.utility-links{display:flex;flex-wrap:wrap;gap:8px;font-size:11px;margin-top:14px;border-top:1px solid var(--line);padding:12px 4px 0}.topbar{background:#fff;padding:8px 24px;min-height:42px;font-size:10px;gap:15px}.topbar .repo{font-size:10px}.header-provenance{display:inline-block;margin-left:12px}.header-provenance>div{padding:5px}.topbar .repo>strong,.topbar .repo>br{display:none}.topbar-right{margin-left:auto}#main{padding:24px 28px 60px;max-width:1600px;margin:auto}h1{font-size:24px}.page-heading{margin-bottom:20px}.stats{gap:10px;margin:18px 0}.stat{padding:14px}.stat strong{font-size:26px}.stat span{font-size:11px}.panel{box-shadow:none;margin-bottom:18px}.panel-heading{padding:14px 18px}.panel-heading h2{font-size:15px}.panel-body{padding:16px 18px}.row{padding:12px 18px}.function-actions{display:flex;gap:8px;flex-wrap:wrap;margin-bottom:18px}.function-document{border:1px solid var(--line);border-radius:8px;padding:18px;background:white;margin-bottom:18px}.function-document>h2{font-size:15px}.function-document .doc-body{font:13px/1.85 inherit;background:white;padding:0}.function-document .doc-binding{background:#fafbfc}.function-document>details>summary{cursor:pointer;color:var(--accent);font-weight:700;padding:10px 0}.function-interfaces .entry-row{grid-template-columns:60px minmax(0,1fr) minmax(120px,1fr) 100px}.function-call-group>summary{cursor:pointer;padding:12px 18px;background:#f8fafb;border-bottom:1px solid var(--line)}.function-call-group .tree{padding:16px 18px}.function-call-group+details{border-top:1px solid var(--line)}.readonly-command{width:100%;min-height:95px;border:1px solid var(--line);border-radius:6px;background:#f4f6f8;color:var(--ink);font:12px/1.7 ui-monospace,monospace;padding:12px;resize:vertical}.function-grid{display:grid;grid-template-columns:minmax(0,1fr) minmax(240px,.65fr);gap:18px}.function-grid>div{min-width:0}.function-association{background:var(--accent-bg);padding:12px 16px;border-radius:6px;margin-bottom:18px;display:flex;align-items:center;gap:12px;flex-wrap:wrap}.function-list{display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:14px}.function-card{background:white;border:1px solid var(--line);border-radius:8px;padding:18px}.function-card h2{font-size:16px;margin:10px 0}.function-card p{font-size:12px;color:var(--muted)}.graph-link{font-size:12px;white-space:nowrap}.source-panel{top:62px;bottom:0;height:calc(100vh - 62px);width:385px;z-index:25;border-left:1px solid #344658;box-shadow:none}.source-head{padding:16px}.source-code{font-size:11px}.source-line:before{width:40px;margin-right:12px;padding-right:10px}.source-title{overflow-wrap:anywhere}.source-open .app{padding-right:385px}.source-open .split{grid-template-columns:1fr}.source-open .function-grid{grid-template-columns:1fr}.source-open .function-interfaces .entry-row{grid-template-columns:60px minmax(0,1fr)}.source-open .function-interfaces .entry-handler,.source-open .function-interfaces .entry-tables{grid-column:2}.source-open .page-heading{flex-wrap:wrap}.workbench-footer{margin-top:16px;color:var(--muted);font-size:11px}.inline-function-label{font-weight:650}.unassigned-row{display:flex;gap:12px;flex-wrap:wrap;align-items:center;padding:13px 18px;border-bottom:1px solid var(--line)}
@media(min-width:1750px){.source-panel{width:460px}.source-open .app{padding-right:460px}.source-open .function-grid{grid-template-columns:minmax(0,1fr) minmax(240px,.65fr)}}
@media(max-width:1250px){.app{grid-template-columns:255px minmax(0,1fr)}#main{padding:22px 20px 45px}.source-panel{width:340px}.source-open .app{padding-right:340px}.function-grid{grid-template-columns:1fr}.function-interfaces .entry-row{grid-template-columns:55px minmax(0,1fr)}.function-interfaces .entry-handler,.function-interfaces .entry-tables{grid-column:2}.workbench-bar{gap:20px;padding:0 16px}.workbench-nav{gap:16px}}
@media(max-width:1000px){.app,.source-open .app{display:block;padding-right:0}.explorer{position:static;height:auto;max-height:390px;border-right:0;border-bottom:1px solid var(--line)}.explorer-bottom{margin-top:10px}.source-panel{position:static!important;width:100%!important;height:500px;max-height:none;border-left:0}.source-panel[hidden]{display:none}.source-code{height:390px}.workbench-bar{height:auto;min-height:62px;flex-wrap:wrap;gap:10px 20px;padding:10px 16px}.workbench-nav{height:38px;gap:18px}.global-search-box{width:100%;order:3;margin:0}.global-results{left:0;width:100%;top:38px}.workbench-brand{font-size:21px}.topbar{padding:9px 16px;flex-wrap:wrap}.topbar .repo{font-size:9px}.topbar-right{margin-left:0}#main{padding:22px 16px 40px}.function-grid,.source-open .function-grid{grid-template-columns:1fr}.stats{grid-template-columns:repeat(3,minmax(0,1fr))}.stat{padding:10px}.stat strong{font-size:22px}.stat span{font-size:10px}.function-actions{gap:6px}.workbench-nav a{font-size:12px}}
'''

WORKBENCH_SHELL = r'''
<header class="workbench-bar">
  <a class="workbench-brand" href="#functions">traqen<span>.</span></a>
  <nav class="workbench-nav" id="navigation" aria-label="主导航">
    <a href="#functions" data-nav="functions">功能浏览</a><a href="#graph" data-nav="graph">关系图谱</a><a href="#docs" data-nav="docs">参考材料</a><a href="#diagnostics" data-nav="diagnostics">诊断</a>
  </nav>
  <div class="global-search-box"><input id="global-search" type="search" aria-label="全局搜索" placeholder="搜索功能、接口、方法、表、测试…" autocomplete="off" aria-controls="global-results" aria-expanded="false"><div id="global-results" class="global-results" role="region" aria-label="分组搜索结果" hidden></div></div>
</header>
<div class="app">
<aside class="explorer" id="explorer" aria-label="功能与接口导航"></aside>
<div class="workspace">
<header class="topbar"><div class="repo" id="index-identity"></div><div class="topbar-right"><span class="offline">● 离线就绪</span><a href="#about">来源 / 配置溯源 ↗</a></div></header>
<main id="main" tabindex="-1"></main>
</div>
</div>
'''

WORKBENCH_JS = r'''
  const workbench = payload.workbench || {functions:{},functionTree:[],apiTree:[],entryFunctions:{},unassignedEntries:[]};
  const functions = workbench.functions || {};
  const explorerState = globalThis.TraqenPrefs?.explorer()||{tab:'business',status:'',open:new Map()};
  function t72RememberExplorer(){globalThis.TraqenPrefs?.rememberExplorer(explorerState);}
  const graphLink = id => '<a class="graph-link" data-graph-link="' + escape(id) + '" href="' + route('graph',id) + '">在图谱中查看 ↗</a>';
  const functionLink = id => functions[id] ? '<a class="inline-function-label" href="' + route('function',id) + '">' + escape(functions[id].title) + '</a>' : escape(id);
  const entryFunctions = id => (workbench.entryFunctions || {})[id] || [];
  function functionAssociation(id) {
    const items = entryFunctions(id);
    return '<div class="function-association"><strong>所属功能</strong>' + (items.length ? items.map(functionLink).join(' / ') : '<span>无文档 · 尚未归属功能</span>') + graphLink(id) + '</div>';
  }
  function treeNodeVisible(item) {
    if (!explorerState.status) return true;
    if (item.children && item.children.length) return item.status === explorerState.status || item.children.some(treeNodeVisible);
    return item.status === explorerState.status;
  }
  function explorerNode(item, depth = 0) {
    if (!treeNodeVisible(item)) return '';
    const children = item.children || [];
    if (children.length) {
      const isOpen = explorerState.open.has(item.id) ? explorerState.open.get(item.id) : depth < 2;
      const href = item.type === 'function' ? route('function',item.functionId || item.id) : item.type === 'section' ? route('doc',item.sectionKey) : null;
      const label = href ? '<a href="' + href + '">' + escape(item.label) + '</a> ' + docBadge(item.status) : escape(item.label);
      return '<details data-tree-key="' + escape(item.id) + '"' + (isOpen ? ' open' : '') + '><summary>' + label + '</summary><div>' + children.map(child => explorerNode(child,depth + 1)).join('') + '</div></details>';
    }
    if (item.type === 'directory' || item.type === 'document' || item.type === 'group' || item.type === 'scope' || item.type === 'resource') return '';
    const id = item.functionId || item.id;
    const node = byID.get(item.id), active = main.dataset.routeId === id || main.dataset.routeId === item.sectionKey;
    const href = item.type === 'function' ? route('function',id) : item.type === 'section' ? route('doc',item.sectionKey) : node ? nodeRoute(node) : route('functions');
    const meta = item.type === 'entry' || item.type === 'task' ? (node ? entryBadge(node) : '') + (item.status === 'undocumented' ? '<span>无文档</span>' : docBadge(item.status)) + '<span>' + (item.write ? '有写表' : item.read ? '只读表' : '未追到表') + '</span>' + ((item.functions || []).length ? '<span>' + item.functions.length + ' 个功能</span>' : '') : docBadge(item.status);
    return '<a class="tree-item' + (active ? ' active' : '') + '" data-tree-item="' + escape(id) + '" href="' + href + '">' + escape(item.label) + '<span class="tree-item-meta">' + meta + '</span>' + ((item.functions || []).length ? '<span class="tree-item-meta">' + item.functions.map(fid => escape((functions[fid] || {}).title || fid)).join(' / ') + '</span>' : '') + '</a>';
  }
  function renderExplorer() {
    t72RememberExplorer();
    const explorer = $('#explorer');
    if (!explorer) return;
    const tree = explorerState.tab === 'business' ? workbench.functionTree : workbench.apiTree;
    explorer.innerHTML = '<div class="explorer-tabs" role="group" aria-label="树类型"><button type="button" data-tree-tab="business" class="' + (explorerState.tab === 'business' ? 'active' : '') + '" aria-pressed="' + (explorerState.tab === 'business') + '">业务功能树</button><button type="button" data-tree-tab="api" class="' + (explorerState.tab === 'api' ? 'active' : '') + '" aria-pressed="' + (explorerState.tab === 'api') + '">API 接口树</button></div><label class="small muted" for="tree-status">文档状态筛选</label><select id="tree-status" class="explorer-filter"><option value="">全部状态</option>' + Object.entries(docStates).concat([['undocumented','无文档']]).map(([state,label]) => '<option value="' + state + '"' + (explorerState.status === state ? ' selected' : '') + '>' + escape(label) + '</option>').join('') + '</select><div class="explorer-tree">' + ((explorerState.tab === 'business' ? t23BusinessTree(tree || []) : (tree || []).map(item => explorerNode(item)).join('')) || '<p class="tree-explain">没有匹配节点；未载入文档时仍可切换 API 接口树。</p>') + '</div><div class="explorer-bottom"><a href="#unassigned">尚未归属功能的接口 <strong>' + (workbench.unassignedEntries || []).length + '</strong> ↗</a><a href="#entries">全部接口与定时任务 ↗</a><div class="utility-links"><a href="#methods">方法目录</a><a href="#tables">表目录</a><a href="#files">文件目录</a><a href="#tests">测试目录</a><a href="#about">来源与边界</a></div><p class="workbench-footer">只展示索引与预计算事实。<br>静态可达 ≠ 运行时执行；未追到 ≠ 没有。</p></div>';
    $$('[data-tree-tab]',explorer).forEach(button => button.addEventListener('click',() => { explorerState.tab = button.dataset.treeTab; renderExplorer(); }));
    $('#tree-status').addEventListener('change',event => { explorerState.status = event.target.value; renderExplorer(); });
    explorer.addEventListener('toggle',rememberExplorerToggle,true);
  }
  function rememberExplorerToggle(event) {
    const key = event.target.dataset && event.target.dataset.treeKey;
    if (key){explorerState.open.set(key,event.target.open);t72RememberExplorer();}
  }
  function renderFunctions() {
    const items = Object.values(functions);
    if(payload.privacy?.mode==='plugin'&&!items.length){main.innerHTML=heading('WORKBENCH / 功能浏览','尚未生成功能树','插件版不加载默认功能树或文档，不根据方法名编造业务功能。')+(typeof t52Send==='function'?'<p><button type="button" data-yuanwei-generate-features>生成功能树</button></p>':'')+empty('当前快照未提供业务功能材料。可继续浏览真实索引中的接口、方法、数据表与测试；没有入口也可以从方法目录开始。')+'<p class="workbench-footer"><a href="#entries">接口与定时任务</a> · <a href="#methods">方法</a> · <a href="#tables">数据表</a> · <a href="#tests">测试</a> · <a href="#configs">配置键与位置</a> · <a href="#graph">关系图谱</a></p>';return;}
    if(workbench.featureMode){main.innerHTML=heading('BUSINESS FUNCTIONS / 业务功能','业务功能','功能来自显式功能数据；AI 撰写，程序核对。')+'<div class="function-list">'+items.map(item=>'<article class="function-card">'+docBadge(item.status)+'<h2>'+functionLink(item.id)+'</h2><p>'+escape(item.summary)+'</p></article>').join('')+'</div>';return;}
    main.innerHTML = heading('WORKBENCH / 功能浏览','从业务功能，连接文档与代码','功能来自有显式绑定的文档章节；选择左侧功能或 API 接口开始浏览。') + '<div class="stats">' + stat(items.length,'文档功能') + stat(entryNodes.length,'HTTP / 定时任务') + stat((workbench.unassignedEntries || []).length,'未归属接口',true) + stat(docStatus ? docStatus.summary.stale || 0 : '—','可能过期章节',true) + '</div><div class="function-list">' + items.map(item => '<article class="function-card" data-function-id="' + escape(item.id) + '">' + docBadge(item.status) + '<h2>' + functionLink(item.id) + '</h2><p>' + escape(item.file) + '</p><p>' + item.entries.length + ' 接口 · ' + item.methods.length + ' 方法 · ' + item.tables.length + ' 表 · ' + item.tests.length + ' 测试</p>' + graphLink(item.id) + '</article>').join('') + '</div>' + (!items.length ? empty('没有文档功能；可从 API 接口树或全部接口浏览索引。') : '') + '<p class="workbench-footer"><a href="#entries">全部接口与定时任务</a> · <a href="#methods">方法</a> · <a href="#tables">表</a> · <a href="#tests">测试</a> · <a href="#files">原始文件</a> · <a href="#about">索引来源与边界</a></p>';
  }
  function shellWord(value) { return "'" + String(value).replace(/'/g,"'\\''") + "'"; }
  function functionDocument(record) {
    const section = docByKey.get(record.sectionKey);
    if (!section) return empty('此功能的文档章节未载入。');
    const command = 'bin/traqen-docs confirm --index <本次索引.json> --repo-root <源码根目录> --doc-root <文档根目录> --section ' + shellWord(section.id) + ' --by <复核人>';
    return '<section class="function-document" id="function-document"><h2>业务文档 ' + docBadge(section.status) + '</h2><p class="small mono">' + escape(section.file) + ' · L' + section.startLine + '–' + section.endLine + ' · ' + docLink(section) + '</p>' + (section.status === 'stale' ? '<p class="notice">文档可能过期。请核对下列代码变化；分析器范围变化单列，不计为代码过期。</p>' : '') + '<pre class="doc-body">' + escape(section.body) + '</pre>' + (section.diagnostics.length ? '<ul>' + section.diagnostics.map(docDiagnostic).join('') + '</ul>' : '') + '<details id="function-changes"' + (section.status === 'stale' || section.status === 'needs_rebaseline' ? ' open' : '') + '><summary>绑定 / 改动前后源码与 L / B / C 变化明细</summary>' + section.bindings.map(renderDocBinding).join('') + '</details><details id="function-confirm"><summary>已复核，确认文档 · 查看只读命令</summary><p class="small muted">页面不会写文档或锁文件。请将占位符替换为本地路径与复核人后，在工作区执行；确认目标为章节 ID，保留工具对重复 ID 的校验。</p><textarea class="readonly-command" readonly aria-label="确认文档命令">' + escape(command) + '</textarea></details></section>';
  }
  function renderFunction(record) {
    main.innerHTML = crumbs('functions','功能浏览') + heading('BUSINESS FUNCTION / 文档绑定功能',escape(record.title),record.file,docBadge(record.status)) + '<div class="function-actions">' + graphLink(record.id) + '<button type="button" data-function-action="compare">对比改动前后</button><button type="button" data-function-action="confirm">已复核，确认文档 · 命令</button></div><div class="stats">' + stat(1,'文档章节') + stat(record.entries.length,'接口 / 定时任务') + stat(record.methods.length,'可达方法') + stat(record.tables.length,'数据表') + stat(record.tests.length,'相关测试') + stat('尚未接入','配置') + '</div>' + functionDocument(record) + panel('关联接口 / 定时任务',record.entries.length ? '<div class="function-interfaces">' + record.entries.map(id => renderEntryRow(byID.get(id))).join('') + '</div>' : empty('本功能没有显式 entry= 绑定；不由方法或表反推接口。'),'',false) + panel('调用链 · 多接口分组 / 按需展开',record.entries.length ? record.entries.map((id,i) => '<details class="function-call-group" data-function-entry="' + escape(id) + '"' + (i === 0 ? ' open' : '') + '><summary>' + escape(nodeName(byID.get(id))) + '</summary><div class="tree" data-call-container="' + escape(id) + '"></div></details>').join('') : empty('没有显式接口调用链；方法绑定自身的关联集合见方法与数据表。'),'<button type="button" id="collapse-function-trees">全部收起</button>',false) + '<div class="function-grid"><div>' + panel('数据表 · 写入优先，保留读标记',tableSummary(record.tables),'',false) + '</div><div>' + panel('相关测试 · 非 mock 静态关联',testNotice() + '<p class="small muted">去重合并接口 T11 关联与方法绑定目标的非 mock exercises；不代表运行时覆盖。</p>' + (record.tests.length ? record.tests.map(item => '<div class="row" data-test-id="' + escape(item.id) + '">' + nodeLink(item.id) + badge(item.certainty) + graphLink(item.id) + '<div class="small">关联目标：' + item.targets.map(id => nodeLink(id) + badge(item.targetReach[id])).join(' / ') + '</div></div>').join('') : empty('没有已记录的非 mock 关联；不代表没有测试。'))) + panel('配置','<p class="muted">尚未接入</p><p class="small muted">当前索引未提供配置关系，不以源码文本猜测或编造。未来配置索引接入后在此显示。</p>') + '</div></div><details class="panel"><summary class="panel-body">全部可达方法 · ' + record.methods.length + '</summary>' + methodRows(record.methods) + '</details>';
    treeSeen = new Map(); treeSerial = 0;
    const initializeGroup = group => {
      if (!group.open || group.dataset.initialized) return;
      group.dataset.initialized = 'true';
      initializeTree(byID.get(group.dataset.functionEntry),$('[data-call-container]',group),false);
    };
    $$('.function-call-group',main).forEach(group => { group.addEventListener('toggle',() => initializeGroup(group)); initializeGroup(group); });
    $('#collapse-function-trees').addEventListener('click',() => $$('.function-call-group details,.function-call-group',main).forEach(item => { item.open = false; }));
    $$('[data-function-action]',main).forEach(button => button.addEventListener('click',() => { const target = $(button.dataset.functionAction === 'compare' ? '#function-changes' : '#function-confirm'); target.open = true; target.scrollIntoView({block:'start'}); }));
  }
  function renderUnassigned() {
    const ids = workbench.unassignedEntries || [];
    main.innerHTML = heading('UNASSIGNED / 显式绑定边界','未归属接口',workbench.featureMode?'判定仅基于显式功能接口绑定；不由共用方法、数据表或调用路径推断。':'判定仅基于文档章节 entry= 绑定，不由共用方法、数据表或调用路径推断。') + panel('未归属接口 · ' + ids.length,ids.length ? ids.map(id => '<div class="unassigned-row">' + nodeLink(id) + graphLink(id) + '<span class="muted small">'+(workbench.featureMode?'未归属功能':'无文档')+'</span></div>').join('') : empty(workbench.featureMode?'全部接口均已归属功能。':'全部接口均有显式文档绑定。'),'',false);
  }
  const globalSearchGroups = [
    ['功能',Object.values(functions).map(item => ({id:item.id,label:item.title + (item.file ? ' · ' + item.file : ''),href:route('function',item.id)}))],
    ['接口 / 任务',entryNodes.map(node => ({id:node.id,label:nodeName(node),href:nodeRoute(node)}))],
    ['方法',methodNodes.map(node => ({id:node.id,label:node.id,href:nodeRoute(node)}))],
    ['数据表',tableNodes.map(node => ({id:node.id,label:node.name,href:nodeRoute(node)}))],
    ['测试',testNodes.map(node => ({id:node.id,label:nodeName(node),href:nodeRoute(node)}))]
  ];
  function updateGlobalSearch() {
    const field = $('#global-search'), result = $('#global-results'), query = field.value.trim().toLowerCase();
    result.hidden = !query; field.setAttribute('aria-expanded',String(!!query));
    if (!query) { result.textContent = ''; return; }
    let count = 0;
    result.innerHTML = globalSearchGroups.map(([name,records]) => { const found = records.filter(item => (item.label + ' ' + item.id).toLowerCase().includes(query)); count += found.length; return found.length ? '<h3>' + name + ' · ' + found.length + '</h3>' + found.map(item => '<div class="search-result"><a href="' + item.href + '">' + escape(item.label) + '</a>' + graphLink(item.id) + '</div>').join('') : ''; }).join('') || empty('没有匹配项。');
    result.setAttribute('aria-label','分组搜索结果 · ' + count + ' 项');
  }
  $('#global-search').addEventListener('input',updateGlobalSearch);
  $('#global-search').addEventListener('keydown',event => { if (event.key === 'ArrowDown') { const first = $('#global-results a'); if (first) { event.preventDefault(); first.focus(); } } if (event.key === 'Escape') { $('#global-results').hidden = true; $('#global-search').setAttribute('aria-expanded','false'); } });
  $('#global-results').addEventListener('click',event => { if (event.target.closest('a')) { $('#global-results').hidden = true; $('#global-search').setAttribute('aria-expanded','false'); } });
  document.addEventListener('click',event => { if (!event.target.closest('.global-search-box')) { $('#global-results').hidden = true; $('#global-search').setAttribute('aria-expanded','false'); } });
'''


def workbench_template(base, graph_css, graph_js):
    """Retain the legacy byte template, wrapping only newly generated payloads."""
    result = base.replace('</style>', WORKBENCH_CSS + TREE_CSS + graph_css + '\n</style>')
    start, end = result.index('<div class="app">'), result.index('<aside id="source-panel"')
    result = result[:start] + WORKBENCH_SHELL + result[end:]
    # Old counts are presented by the explorer/new dashboard instead of nav badges.
    result = result.replace("$('#nav-' + name).textContent = count;", "const element = $('#nav-' + name); if (element) element.textContent = count;")
    result = result.replace('function initializeTree(entry) {\n    treeSeen = new Map(); treeSerial = 0;\n    const container = $(\'#call-tree\');', 'function initializeTree(entry, target = null, reset = true) {\n    if (reset) { treeSeen = new Map(); treeSerial = 0; }\n    const container = target || $(\'#call-tree\');')
    # Keep tree helpers before rework_template's replaced global-search region.
    business_js = WORKBENCH_JS.replace('  const explorerState =', TREE_JS + '  const explorerState =')
    result = result.replace('  function renderRoute() {', business_js + graph_js + '\n  function renderRoute() {')
    result = result.replace("|| 'entries';", "|| 'functions';")
    result = result.replace("    if (page === 'entries') renderHome();", "    if (page !== 'graph') renderExplorer();\n    if (page === 'functions') renderFunctions();\n    else if (page === 'function' && functions[id]) renderFunction(functions[id]);\n    else if (page === 'unassigned') renderUnassigned();\n    else if (page === 'graph') renderGraph(id);\n    else if (page === 'entries') renderHome();")
    # New top navigation still marks the owning section for legacy deep links.
    old = "({entry:'entries',method:'methods',test:'tests',table:'tables',file:'files',doc:'docs',rule:'about'})[page]"
    new = "({function:'functions',entries:'functions',entry:'functions',methods:'functions',method:'functions',tests:'functions',test:'functions',tables:'functions',table:'functions',files:'functions',file:'functions',unassigned:'functions',about:'functions',doc:'docs',rule:'functions'})[page]"
    result = result.replace(old,new)
    result = result.replace("    document.title = 'Traqen · '", "    if (page === 'entry' && node) main.insertAdjacentHTML('afterbegin',functionAssociation(node.id));\n    if (['method','table','test'].includes(page) && node) main.insertAdjacentHTML('afterbegin','<div class=\"function-actions\">' + graphLink(node.id) + '</div>');\n    document.title = 'Traqen · '")
    return rework_template(config_template(result))
