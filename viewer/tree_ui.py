"""T23 business-tree presentation only. Outline labels exist only in the DOM."""
TREE_CSS = r'''
/* Scoped tree styling; no map, detail, statistics or lane selectors. */
#explorer .t23-tree-legend{display:flex;flex-wrap:wrap;gap:5px 10px;font-size:10px;color:#687773;margin:0 0 12px}
#explorer .t23-tree-legend span{display:inline-flex;align-items:center;gap:4px}
#explorer .t23-chain-dot{display:inline-block;width:7px;height:7px;border-radius:50%;flex-shrink:0;background:#b5bdbf}
#explorer .t23-chain-dot.green{background:#2a9d8f}#explorer .t23-chain-dot.orange{background:#e76f51}
#explorer .t23-business-tree{font-family:Inter,system-ui,sans-serif}
#explorer .t23-business-tree details{margin:0;padding:0;border:0}
#explorer .t23-business-tree summary{list-style:none;padding:0;cursor:pointer}
#explorer .t23-business-tree summary::-webkit-details-marker{display:none}
#explorer .t23-tree-row{display:flex!important;align-items:center;gap:6px;padding:8px 5px;min-width:0;border-radius:5px;color:#264653;text-decoration:none;position:relative}
#explorer .t23-tree-row:hover{background:#f6f5f1}
#explorer .t23-tree-row.active,#explorer .t23-business-tree .selected>summary .t23-tree-row{background:#f1eefb;outline:0}
#explorer .t23-tree-row:focus-visible{outline:2px solid var(--tq-doc);outline-offset:-2px}
#explorer .t23-tree-arrow{width:9px;flex-shrink:0;color:#8b9693;font-size:9px;text-align:center}
#explorer details[open]>summary>.t23-tree-row>.t23-tree-arrow{transform:rotate(90deg)}
#explorer .t23-outline{font:10px 'JetBrains Mono',monospace;color:#9aaba6;flex-shrink:0}
#explorer .t23-tree-label{min-width:0;overflow-wrap:anywhere;flex:1;font-size:12px;line-height:1.5}
#explorer .t23-tree-count{font:10px 'JetBrains Mono',monospace;color:#8d9b96;margin-left:auto}
#explorer .t23-tree-children{padding-left:12px}
#explorer .t23-business-tree>details{margin-bottom:5px}
#explorer .t23-business-tree>details>summary .t23-tree-label{font-weight:700}
#explorer .t23-tree-row.selected:before{display:none}
'''

TREE_JS = r'''
  const t23ChainLabels = {green:'链路可信',orange:'待更新',gray:'无证据'};
  function t23TreeTargets() {
    const targets = new Set([main.dataset.routeId].filter(Boolean));
    if (typeof t17Current !== 'undefined' && t17Current) {
      targets.add(t17Current);
      const selected = t17State(t17Current).selected;
      if (selected) targets.add(selected);
    }
    if (main.dataset.page === 'docs') {
      const chapter = main.querySelector('[data-t17-doc-current]')?.dataset.t17DocCurrent;
      if (chapter) targets.add(chapter);
    }
    // A code station may belong to multiple functions; membership is precomputed,
    // not guessed from names or by running graph traversal in the browser.
    for (const fn of Object.values(functions)) {
      const members = [...(fn.entries || []), ...(fn.methods || []),
        ...(fn.tables || []).map(item => item.id), ...(fn.tests || []).map(item => item.id)];
      const implementation = workbench.graph?.implementations?.[fn.id];
      for (const index of implementation?.edgeIndexes || []) {
        const edge = workbench.graph.edges[index];
        if (edge?.kind === 'reads_config') members.push(edge.to);
      }
      if (members.some(id => targets.has(id))) targets.add(fn.id);
    }
    return targets;
  }
  function t23TreeCurrent(item, targets) {
    return targets.has(item.id) || targets.has(item.functionId) ||
      targets.has(item.sectionKey) || targets.has('section:' + item.sectionKey);
  }
  function t23BusinessNode(item, path, targets) {
    if (!treeNodeVisible(item)) return '';
    const children = item.children || [], active = t23TreeCurrent(item,targets);
    const contains = node => t23TreeCurrent(node,targets) || (node.children || []).some(contains);
    const document = item.type === 'document', branch = children.length > 0;
    const open = document ? (explorerState.open.has(item.id) ? explorerState.open.get(item.id) : true) || contains(item)
      : contains(item) || (explorerState.open.get(item.id) === true);
    const id = item.functionId || item.id;
    const href = item.type === 'function' ? route('function',id) : item.sectionKey ? route('doc',item.sectionKey) : null;
    const dot = document ? '<span class="t23-tree-count">' + children.length + '</span>'
      : '<span class="t23-chain-dot ' + escape(item.chainStatus || 'gray') + '" role="img" aria-label="' + escape(t23ChainLabels[item.chainStatus] || t23ChainLabels.gray) + '" title="' + escape(t23ChainLabels[item.chainStatus] || t23ChainLabels.gray) + '"></span>';
    const row = '<span class="t23-tree-arrow" aria-hidden="true">' + (branch ? '▸' : '') + '</span><span class="t23-outline" aria-hidden="true">' + path.join('.') + '</span><span class="t23-tree-label">' + escape(item.label) + '</span>' + dot;
    const label = href ? '<a class="t23-tree-row' + (active ? ' active' : '') + '" data-tree-item="' + escape(id) + '" href="' + href + '"' + (active ? ' aria-current="location"' : '') + '>' + row + '</a>' : '<span class="t23-tree-row">' + row + '</span>';
    return branch ? '<details data-tree-key="' + escape(item.id) + '"' + (open ? ' open' : '') + '><summary>' + label + '</summary><div class="t23-tree-children">' + children.map((child,i) => t23BusinessNode(child,[...path,i+1],targets)).join('') + '</div></details>' : label;
  }
  function t23BusinessTree(tree) {
    if(!tree.length&&payload.privacy?.mode==='plugin')return '<p class="muted" role="status">尚无业务功能材料。可切换 API 或从方法目录浏览。</p>';
    const targets = t23TreeTargets();
    return '<div class="t23-tree-legend" aria-label="链路状态图例">' + Object.entries(t23ChainLabels).map(([color,label]) => '<span><i class="t23-chain-dot ' + color + '" aria-hidden="true"></i>' + label + '</span>').join('') + '</div><div class="t23-business-tree">' + tree.map((item,i) => t23BusinessNode(item,[i+1],targets)).join('') + '</div>';
  }
  // Existing data-flow controls can select a function without changing routes.
  // Observe after their handlers and repaint only this tree, never the map.
  document.addEventListener('click',event => {
    if (event.target.closest?.('[data-t21-pair],[data-t21-global-edge]'))
      queueMicrotask(() => { if (explorerState.tab === 'business') renderExplorer(); });
  },true);
  // The anchor navigates, while the separate arrow toggles its sibling group.
  document.addEventListener('click',event => {
    const arrow = event.target.closest('.t23-tree-arrow');
    if (!arrow) return;
    const summary = arrow.closest('summary'), details = summary?.parentElement;
    if (details?.tagName === 'DETAILS') {event.preventDefault();event.stopPropagation();details.open = !details.open;}
  },true);
'''
