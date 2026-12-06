"""T15-C presentation only: no new business relationships or source analysis."""

REWORK_CSS = r'''
/* T15: keep tree status in its own column and preserve escaped paragraphs. */
.explorer-tree .tree-item{display:grid;grid-template-columns:minmax(0,1fr) max-content;align-items:center;gap:6px;padding:9px 7px}
.tree-item-label{min-width:0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.explorer-tree .tree-item-meta{margin:0;display:flex;justify-content:flex-end;align-items:center;gap:3px;flex-wrap:wrap;max-width:150px}
.explorer-tree .tree-item-meta:last-child:not(:nth-child(2)){grid-column:1/-1;justify-content:flex-start}
.explorer-tree .doc-state{font-size:11px;white-space:nowrap}
.explorer-tree .tree-item.active{background:#e2f3f2;border-left:3px solid #007e86;color:#00636c}
.explorer-tree>details>summary{font-weight:700;padding:9px 2px;overflow-wrap:anywhere}
.function-document .doc-body{white-space:pre-wrap;overflow-wrap:anywhere;word-break:break-word;font-family:inherit;font-size:13px;line-height:1.8}
.search-group{border-bottom:1px solid var(--line);padding-bottom:8px}
.search-group h3{display:flex;justify-content:space-between;gap:8px;font-size:12px}
.search-group h3 small{font-size:11px;font-weight:400}
.search-result>a[role=option]{display:block;padding:7px 8px;border-radius:4px}
.search-result>a[aria-selected=true]{background:#def3f1;outline:2px solid #16868b;color:#005f68}
.global-results{overscroll-behavior:contain}
@media(max-width:1000px){.source-open .app{padding-right:0!important}.source-panel{box-sizing:border-box;max-width:100vw}.source-title{overflow-wrap:anywhere}.explorer-tree .tree-item-meta{max-width:170px}}
'''

REWORK_JS = r'''
  // UI source choice uses explicit evidence/handled_by and precomputed config readers.
  function nodeSourceEvidence(node) {
    if (!node) return null;
    if (node.kind === 'entrypoint') {
      const handler = out(node.id).find(edge => edge.kind === 'handled_by');
      if (handler) return nodeEvidence(byID.get(handler.to) || {}) || null;
    }
    if (node.kind === 'config') {
      for (const id of configReverse(node.id).methods || []) {
        const ev = nodeEvidence(byID.get(id) || {});
        if (ev && own(sources,ev.file)) return ev;
      }
      return null; // Never open definedIn YAML/properties.
    }
    return nodeEvidence(node) || null;
  }
  function showNodeSource(node) {
    const ev = nodeSourceEvidence(node);
    if (ev && own(sources,ev.file)) { openSource(ev.file,ev.startLine,ev.endLine); return; }
    const code = $('#source-code');
    $('#source-panel').hidden = false; document.body.classList.add('source-open');
    $('#source-title').textContent = '源码证据未提供';
    $('#source-range').textContent = '未记录可打开的 Java 位置';
    $('#source-file-link').hidden = true;
    code.textContent = node && node.kind === 'config' ? '未记录可打开的读取方法；配置文件不会嵌入或打开。' : '当前索引未提供可打开的源码证据。';
    for (const key of ['file','commit','start','end']) delete code.dataset[key];
    currentSourceFile = null;
  }
  function showFunctionSource(record) {
    if (record.entries.length) showNodeSource(byID.get(record.entries[0]));
    else if (record.methods.length) showNodeSource(byID.get(record.methods[0]));
    else showNodeSource(null);
  }
  document.addEventListener('click',event=>{
    if (event.target.closest('[data-scroll-source]')) {
      $('#source-panel').scrollIntoView({block:'start'});
      window.scrollBy(0,-$('.workbench-bar').getBoundingClientRect().height-10);
    }
  });
  const globalSearchGroups = [
    ['功能',Object.values(functions).map(item => ({id:item.id,label:item.title+(item.file?' · '+item.file:''),href:route('function',item.id)}))],
    ['接口',entryNodes.filter(node => node.protocol !== 'job').map(node => ({id:node.id,label:nodeName(node),href:nodeRoute(node)}))],
    ['任务',entryNodes.filter(node => node.protocol === 'job').map(node => ({id:node.id,label:nodeName(node),href:nodeRoute(node)}))],
    ['方法',methodNodes.map(node => ({id:node.id,label:node.id,href:nodeRoute(node)}))],
    ['表',tableNodes.map(node => ({id:node.id,label:node.name,href:nodeRoute(node)}))],
    ['测试',testNodes.map(node => ({id:node.id,label:nodeName(node),href:nodeRoute(node)}))],
    ['配置',configNodes.map(node => ({id:node.id,label:node.key,href:nodeRoute(node)}))]
  ];
  const searchState = {index:-1,items:[]};
  function closeGlobalSearch() {
    $('#global-results').hidden = true;
    $('#global-search').setAttribute('aria-expanded','false');
    $('#global-search').removeAttribute('aria-activedescendant');
  }
  function updateGlobalSearch() {
    const field=$('#global-search'),result=$('#global-results'),query=field.value.trim().toLowerCase();
    searchState.index=-1; searchState.items=[];
    field.removeAttribute('aria-activedescendant');
    result.hidden=!query; field.setAttribute('aria-expanded',String(!!query));
    if (!query) {result.textContent='';return;}
    let total=0;
    result.innerHTML=globalSearchGroups.map(([name,records],group)=>{
      const found=records.filter(item=>(item.label+' '+item.id).toLowerCase().includes(query));
      total+=found.length;
      const rows=found.slice(0,8).map(item=>{
        const i=searchState.items.push(item)-1;
        return '<div class="search-result"><a id="global-result-'+i+'" role="option" aria-selected="false" tabindex="-1" data-search-index="'+i+'" href="'+escape(item.href)+'">'+escape(item.label)+'</a>'+graphLink(item.id)+'</div>';
      }).join('');
      return '<section class="search-group" role="group" aria-labelledby="search-group-'+group+'"><h3 id="search-group-'+group+'">'+name+' <small>共 '+found.length+' 项 · 显示 '+Math.min(8,found.length)+'</small></h3>'+rows+'</section>';
    }).join('');
    if (!total) result.innerHTML=empty('没有匹配项。请尝试其它功能、接口、任务、方法、表、测试或配置键。');
    result.setAttribute('aria-label','七组搜索结果 · 共 '+total+' 项');
  }
  function selectSearchResult(index) {
    if (!searchState.items.length) return;
    searchState.index=(index+searchState.items.length)%searchState.items.length;
    $$('[data-search-index]',$('#global-results')).forEach(el=>el.setAttribute('aria-selected',String(Number(el.dataset.searchIndex)===searchState.index)));
    const id='global-result-'+searchState.index,el=$('#'+id);
    $('#global-search').setAttribute('aria-activedescendant',id);
    if (el) el.scrollIntoView({block:'nearest'});
  }
  $('#global-search').addEventListener('input',updateGlobalSearch);
  $('#global-search').addEventListener('keydown',event=>{
    if (event.key==='Escape') {event.preventDefault();event.stopPropagation();closeGlobalSearch();return;}
    if (event.key==='ArrowDown'||event.key==='ArrowUp') {
      event.preventDefault();event.stopPropagation();
      if ($('#global-results').hidden) updateGlobalSearch();
      selectSearchResult(searchState.index<0 ? (event.key==='ArrowDown'?0:searchState.items.length-1) : searchState.index+(event.key==='ArrowDown'?1:-1));
    } else if (event.key==='Enter'&&!$('#global-results').hidden&&searchState.items.length) {
      event.preventDefault();event.stopPropagation();
      const item=searchState.items[Math.max(0,searchState.index)];closeGlobalSearch();location.hash=item.href;
    }
  });
  $('#global-results').addEventListener('click',event=>{if(event.target.closest('a'))closeGlobalSearch();});
  document.addEventListener('click',event=>{if(!event.target.closest('.global-search-box'))closeGlobalSearch();});
'''


def rework_template(base):
    """Apply C after the B configuration view; reject missing integration anchors."""
    result = base.replace('</style>', REWORK_CSS + '\n</style>')
    start = result.index('  const globalSearchGroups = [')
    end = result.index('  // T13_GRAPH_PURE_START', start)
    result = result[:start] + REWORK_JS + '\n' + result[end:]
    result = result.replace('role="region" aria-label="分组搜索结果"', 'role="listbox" aria-label="七组搜索结果"')
    result = result.replace('id="global-search" type="search"', 'id="global-search" type="search" role="combobox" aria-autocomplete="list"')
    result = result.replace('搜索功能、接口、方法、表、测试、配置键…', '搜索功能、接口、任务、方法、表、测试、配置键…')
    result = result.replace("    const fragment = location.hash.slice(1)", "    if (!location.hash || location.hash === '#functions') {\n      const first = (workbench.functionOrder || Object.keys(functions)).find(id => functions[id]);\n      location.hash = first ? route('function',first) : '#all-functions';\n    }\n    const fragment = location.hash.slice(1)", 1)
    result = result.replace("if (page === 'functions') renderFunctions();", "if (page === 'all-functions') renderFunctions();")
    result = result.replace("    if (page !== 'graph') renderExplorer();", "    main.dataset.id = id || '';\n    if (page === 'graph' || page === 'all-functions') closeSource();\n    if (page !== 'graph') renderExplorer();")
    result = result.replace("({function:'functions',entries:", "({'all-functions':'functions',function:'functions',entries:")
    result = result.replace("    document.title = 'Traqen · '", "    if (page === 'function' && functions[id]) showFunctionSource(functions[id]);\n    else if (node && ['entry','method','table','test','config'].includes(page)) showNodeSource(node);\n    document.title = 'Traqen · '", 1)
    result = result.replace("escape(section.body)", "escape((workbench.sectionText || {})[docKey(section)] ?? section.body)")
    result = result.replace("(section.status === 'stale' || section.status === 'needs_rebaseline' ? ' open' : '')", "''")
    result = result.replace('<div class="function-actions">', '<div class="function-actions"><button type="button" data-scroll-source>源码已载入 · 查看源码</button>')
    result = result.replace('<div class="explorer-bottom">', '<div class="explorer-bottom"><a href="#all-functions">全部功能 ↗</a>')
    result = result.replace("+ '\" href=\"' + href + '\">' + escape(item.label) + '<span class=\"tree-item-meta\">'", "+ '\"' + (active ? ' aria-current=\"page\"' : '') + ' href=\"' + href + '\"><span class=\"tree-item-label\" title=\"' + escape(item.label) + '\">' + escape(item.label) + '</span><span class=\"tree-item-meta\">'")
    return result
