"""T15-B configuration views, applied only to the current workbench templates.

Relationship lists are generator facts. Legacy directory rows retain indexed
positions; T45's linked detail/source adapters open original configuration files.
"""

CONFIG_CSS = r'''
.config-key-row{padding:14px 18px;border-bottom:1px solid var(--line);overflow-wrap:anywhere}.config-key-row:last-child{border-bottom:0}.config-key-heading{display:flex;gap:8px;align-items:center;flex-wrap:wrap}.config-key-heading>a{font-weight:650}.config-flags{font-size:11px;color:var(--muted);margin:6px 0}.config-locations{margin:8px 0}.config-location{overflow-wrap:anywhere}.config-readers{margin:10px 0 0;padding-left:18px}.config-readers>li{margin:7px 0}.config-boundary{font-size:11px;color:var(--muted)}
'''

CONFIG_JS = r'''
  // Configuration relationships are precomputed; never walk source or infer them.
  const configNodes = nodes.filter(node => node.kind === 'config').sort((a,b) => {
    const x = a.key || a.id, y = b.key || b.id;
    return x < y ? -1 : x > y ? 1 : a.id < b.id ? -1 : a.id > b.id ? 1 : 0;
  });
  const configurations = payload.configs || {};
  const configBoundary = payload.privacy?.mode==='plugin' ? '配置仅展示键名与位置；配置文件不读取，取值与配置默认值：插件版暂不展示。' : '配置关系来自索引；定义文件在原始文件中完整展示（含取值），分享前请复核敏感信息。';
  const configEmpty = '未发现配置读取；这不等于没有配置，仅表示当前索引与静态可达范围内未记录配置读取。';
  function configItems(scope, id) {
    const records = configurations[scope] || {};
    return own(records,id) && Array.isArray(records[id]) ? records[id] : [];
  }
  function configReverse(id) {
    const records = configurations.reverse || {};
    return own(records,id) ? records[id] : {methods:[],entries:[],functions:[]};
  }
  function configFlags(node) {
    if(payload.privacy?.mode==='plugin')return '<p class="config-flags">配置取值 / 配置默认值：插件版暂不展示</p>';
    return '<p class="config-flags">' + (node.dynamic ? '动态键（dynamic=true）' : '静态键（dynamic=false）')
      + (own(node,'hasDefault') ? ' · ' + (node.hasDefault ? '含默认值（hasDefault=true）' : '未声明默认值（hasDefault=false）') : ' · 未记录 hasDefault 标记') + '</p>';
  }
  function configPositions(positions, label) {
    return '<div class="config-locations"><strong class="small">' + escape(label) + '</strong>'
      + ((positions || []).length ? positions.map(ev => '<div class="config-location mono small">' + escape(ev.file) + ' · L' + escape(ev.startLine)
        + (ev.endLine && ev.endLine !== ev.startLine ? '–' + escape(ev.endLine) : '') + '</div>').join('') : '<p class="small muted">未记录位置</p>') + '</div>';
  }
  function configMetadata(node) {
    return configFlags(node) + configPositions(node.definedIn,'配置定义位置（仅文件与行号）') + configPositions(node.declarations,'Java 声明位置（仅文件与行号）');
  }
  function configReader(reader) {
    const method = byID.get(reader.id), refs = reader.evidences || [];
    const evidence = method && nodeEvidence(method);
    return '<li data-config-reader="' + escape(reader.id) + '">' + nodeLink(reader.id) + badge(reader.certainty)
      + (refs.length ? refs.map(ev => evidenceButton(ev,'读取配置源码')).join(' ') : evidenceButton(evidence,'读取方法源码')) + '</li>';
  }
  function configSummary(items) {
    return '<p class="config-boundary">' + configBoundary + '</p>' + (items.length ? items.map(item => {
      const node = byID.get(item.id);
      if (!node || node.kind !== 'config') return '';
      return '<article class="config-key-row" data-config-id="' + escape(node.id) + '"><div class="config-key-heading">' + nodeLink(node.id) + badge(item.certainty) + graphLink(node.id) + '</div>'
        + configMetadata(node) + '<strong class="small">读取方法</strong>' + ((item.readers || []).length ? '<ul class="config-readers">' + item.readers.map(configReader).join('') + '</ul>' : empty('未记录读取方法。')) + '</article>';
    }).join('') : empty(configEmpty));
  }
  function configSection(scope, id) { return panel('配置 · 静态可达读取',configSummary(configItems(scope,id))); }
  function configDirectoryRow(node) {
    const refs = configReverse(node.id);
    return '<div class="config-key-row" data-config-id="' + escape(node.id) + '"><div class="config-key-heading">' + nodeLink(node.id) + graphLink(node.id) + '</div>' + configMetadata(node)
      + '<p class="small muted">' + (refs.methods || []).length + ' 读取方法 · ' + (refs.entries || []).length + ' 可达接口 · ' + (refs.functions || []).length + ' 可达功能</p></div>';
  }
  function renderConfigs() {
    main.innerHTML = heading('DIRECTORY / CONFIGURATION','配置键目录',configBoundary)
      + '<section class="panel">' + filterDirectory(configNodes,configDirectoryRow,'搜索配置键') + (!configNodes.length ? empty(configEmpty) : '') + '</section>';
    bindDirectory(configNodes,configDirectoryRow,node => node.key + ' ' + node.id);
  }
  function renderConfig(node) {
    const refs = configReverse(node.id), methods = refs.methods || [], entries = refs.entries || [], relatedFunctions = refs.functions || [];
    main.innerHTML = crumbs('configs','配置键目录') + heading('CONFIGURATION / 配置键','<code>' + escape(node.key) + '</code>',configBoundary,graphLink(node.id))
      + panel('键属性与位置',configMetadata(node))
      + panel('读取方法 · ' + methods.length,methods.length ? '<ul class="config-readers">' + methods.map(id => {
        const method = byID.get(id);
        return '<li data-config-reader="' + escape(id) + '">' + nodeLink(id) + evidenceButton(method && nodeEvidence(method),'读取方法源码') + graphLink(id) + '</li>';
      }).join('') + '</ul>' : empty(configEmpty))
      + panel('可达接口 / 定时任务 · ' + entries.length,entries.length ? entries.map(item => '<div class="row" data-config-entry="' + escape(item.id) + '">' + nodeLink(item.id) + badge(item.certainty) + graphLink(item.id) + '</div>').join('') : empty('未记录可达接口；不由读取方法反推新关系。'),'',false)
      + panel('可达业务功能 · ' + relatedFunctions.length,relatedFunctions.length ? relatedFunctions.map(item => '<div class="row" data-config-function="' + escape(item.id) + '">' + functionLink(item.id) + badge(item.certainty) + graphLink(item.id) + '</div>').join('') : empty('未记录可达业务功能；不由接口或共用方法推断功能。'),'',false);
  }
'''


def config_template(base):
    """Extend a workbench without changing historical/legacy template semantics."""
    result = base.replace('</style>', CONFIG_CSS + '\n</style>')
    result = result.replace('  const workbench = payload.workbench', CONFIG_JS + '\n  const workbench = payload.workbench', 1)
    result = result.replace("test:'test'})[node.kind]", "test:'test',config:'config'})[node.kind]")
    result = result.replace("const nodeName = node => node.kind === 'test'", "const nodeName = node => node.kind === 'config' ? node.key : node.kind === 'test'")
    result = result.replace('const nodeEvidence = node => node.evidence || node.declaredIn;', "const nodeEvidence = node => node.kind === 'config' ? null : node.evidence || node.declaredIn;")
    result = result.replace("exercises:'测试调用关联'}", "exercises:'测试调用关联',reads_config:'读取配置'}")
    result = result.replace("stat('尚未接入','配置')", "stat(configItems('functions',record.id).length,'配置键')")
    result = result.replace("panel('配置','<p class=\"muted\">尚未接入</p><p class=\"small muted\">当前索引未提供配置关系，不以源码文本猜测或编造。未来配置索引接入后在此显示。</p>')", "configSection('functions',record.id)")
    result = result.replace('    initializeTree(entry);', "    main.insertAdjacentHTML('beforeend',configSection('entries',entry.id));\n    initializeTree(entry);", 1)
    result = result.replace("    else if (page === 'entry' &&", "    else if (page === 'configs') renderConfigs();\n    else if (page === 'config' && node && node.kind === 'config') renderConfig(node);\n    else if (page === 'entry' &&", 1)
    result = result.replace("files:'functions',file:'functions',", "files:'functions',file:'functions',configs:'functions',config:'functions',")
    result = result.replace("files:'原始文件',docs:", "files:'原始文件',configs:'配置键目录',docs:")
    result = result.replace('<a href="#tables">表目录</a>', '<a href="#tables">表目录</a><a href="#configs">配置目录</a>')
    result = result.replace('搜索功能、接口、方法、表、测试…', '搜索功能、接口、方法、表、测试、配置键…')
    search = "['测试',testNodes.map(node => ({id:node.id,label:nodeName(node),href:nodeRoute(node)}))]"
    result = result.replace(search, search + ",\n    ['配置',configNodes.map(node => ({id:node.id,label:node.key,href:nodeRoute(node)}))]")
    result = result.replace('完整文本 · 可上下滚动', '带行号文本 · 可上下滚动')
    result = result.replace('aria-label="带行号的完整源码"', 'aria-label="带行号的源码文本"')
    return result
