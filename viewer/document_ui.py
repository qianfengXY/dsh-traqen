"""T17 document navigation, injected inside the existing workbench IIFE.

The host supplies workbench/docSections/docByKey/docKey and presentation helpers.
This module only presents indexed sections; it neither parses Markdown nor adds
relationships. Integrators append DOCUMENT_CSS and insert DOCUMENT_JS after the
workbench declaration, before the initial renderRoute call.
"""

DOCUMENT_CSS = r'''
/* T17: one current chapter, with its document -> chapter catalogue alongside. */
.t17-doc-page-heading{display:flex;align-items:center;justify-content:space-between;gap:12px;height:48px;margin-bottom:12px}
.t17-doc-page-heading h1{font-size:20px;line-height:1.3;margin:0;white-space:nowrap}
.t17-doc-page-controls{display:flex;align-items:center;gap:10px;white-space:nowrap}
.t17-doc-help{position:relative}.t17-doc-help>summary{cursor:pointer;list-style:none;border:1px solid var(--line);border-radius:6px;padding:3px 10px}
.t17-doc-help>summary::-webkit-details-marker{display:none}.t17-doc-help>p{position:absolute;right:0;top:28px;z-index:2;width:min(320px,80vw);white-space:normal;background:var(--paper);border:1px solid var(--line);border-radius:6px;padding:12px;box-shadow:var(--shadow)}
.t17-doc-layout{display:grid;grid-template-columns:minmax(170px,230px) minmax(0,1fr);gap:18px;align-items:start;min-width:0}
.t17-doc-catalog{min-width:0;border:1px solid var(--line);border-radius:7px;background:var(--paper)}
.t17-doc-toggle{display:none;width:100%;align-items:center;justify-content:space-between;gap:10px;text-align:left;border:0;border-radius:6px}
.t17-doc-toggle-state{font-size:11px;color:var(--muted);white-space:nowrap}
.t17-doc-tree{display:block;max-height:72vh;overflow:auto;padding:12px;overscroll-behavior:contain}
.t17-doc-tree ul,.t17-doc-tree ol{list-style:none;margin:0;padding:0}.t17-doc-tree>ul{display:grid;gap:14px}
.t17-doc-tree ol{margin-top:5px;padding-left:9px;border-left:1px solid var(--line)}
.t17-doc-tree-title{display:block;font-size:12px;overflow-wrap:anywhere}
.t17-doc-choice{display:block;padding:7px 9px;border-radius:5px;font-size:12px;overflow-wrap:anywhere}
.t17-doc-choice:hover{background:var(--accent-bg);text-decoration:none}
.t17-doc-choice[aria-current="location"]{font-weight:700;color:var(--accent);background:var(--accent-bg);box-shadow:inset 3px 0 var(--accent)}
.t17-doc-choice:focus-visible,.t17-doc-toggle:focus-visible{outline:3px solid #38a5b4;outline-offset:2px}
.t17-doc-reading{min-width:0}.t17-doc-position{font-size:12px;color:var(--muted);margin:0 0 12px;overflow-wrap:anywhere}
.t17-doc-chapter-heading{display:flex;align-items:center;gap:10px;flex-wrap:wrap;margin-bottom:7px}.t17-doc-chapter-heading h2{margin:0;font-size:18px;overflow-wrap:anywhere}
.t17-doc-location{margin:0 0 12px;color:var(--muted);overflow-wrap:anywhere}
.t17-doc-reading .doc-body{white-space:pre-wrap;overflow-wrap:anywhere;word-break:break-word;font-family:inherit;font-size:13px;line-height:1.8;margin:0}
.t17-doc-empty{padding:18px;border:1px solid var(--line);border-radius:6px;color:var(--muted)}
@media(max-width:720px){
  .t17-doc-layout{grid-template-columns:minmax(0,1fr);gap:12px}
  .t17-doc-toggle{display:flex;padding:10px 12px}
  .t17-doc-tree{display:none;max-height:45vh;border-top:1px solid var(--line)}
  .t17-doc-toggle[aria-expanded="true"] + .t17-doc-tree{display:block}
  .t17-doc-page-heading{gap:8px}.t17-doc-page-controls{gap:7px;font-size:11px}
  .t17-doc-chapter-heading h2{font-size:16px}.t17-doc-reading .doc-body{padding:12px}
}
'''

DOCUMENT_JS = r'''
  // Only order and present indexed sections. Business relationships stay precomputed.
  function t17DocumentGroups() {
    const files = new Map();
    docSections.forEach(section => {
      if (!files.has(section.file)) files.set(section.file, []);
      files.get(section.file).push(section);
    });
    return Array.from(files, ([file, chapters]) => {
      chapters.sort((a,b) => Number(a.startLine) - Number(b.startLine) || (a.id < b.id ? -1 : a.id > b.id ? 1 : 0));
      const names = workbench.documentNames || {};
      const h1 = chapters.find(section => section.level === 1);
      const title = (Object.prototype.hasOwnProperty.call(names,file) && names[file]) || (h1 && h1.title) || String(file).split('/').pop();
      return {file, title, chapters};
    }).sort((a,b) => a.file < b.file ? -1 : a.file > b.file ? 1 : 0);
  }
  function t17DocumentView(sectionKey) {
    const groups = t17DocumentGroups();
    const selected = docByKey.get(sectionKey) || (groups[0] && groups[0].chapters[0]);
    if (!selected) return null;
    const key = docKey(selected), current = groups.find(group => group.file === selected.file);
    if (!current) return null;
    const ordinal = current.chapters.findIndex(section => docKey(section) === key) + 1;
    const position = current.title + ' › ' + selected.title + ' · 第 ' + ordinal + ' 节，共 ' + current.chapters.length + ' 节';
    const catalogue = groups.map(group => '<li data-t17-doc-file="' + escape(group.file) + '"><strong class="t17-doc-tree-title">' + escape(group.title) + '</strong><ol>' + group.chapters.map(section => {
      const chapterKey = docKey(section), active = chapterKey === key;
      return '<li><a class="t17-doc-choice' + (active ? ' active' : '') + '" data-t17-doc-key="' + escape(chapterKey) + '" href="' + escape(route('doc',chapterKey)) + '"' + (active ? ' aria-current="location"' : '') + '>' + escape(section.title) + '</a></li>';
    }).join('') + '</ol></li>').join('');
    const text = (workbench.sectionText || {})[key] ?? selected.body ?? '';
    const html = '<aside class="t17-doc-catalog"><button type="button" class="t17-doc-toggle" data-t17-doc-toggle aria-expanded="false"><span>文档目录</span><span class="t17-doc-toggle-state">展开</span></button><nav class="t17-doc-tree" aria-label="文档章节目录"><ul>' + catalogue + '</ul></nav></aside>'
      + '<article class="t17-doc-reading" data-t17-doc-section="' + escape(key) + '"><p class="t17-doc-position" role="status" aria-live="polite">' + escape(position) + '</p><header class="t17-doc-chapter-heading"><h2>' + escape(selected.title) + '</h2>' + docBadge(selected.status) + '</header><p class="t17-doc-location mono small">' + escape(selected.file) + ' · L' + escape(selected.startLine) + '–' + escape(selected.endLine) + '</p><pre class="doc-body">' + escape(text) + '</pre></article>';
    return {key, html};
  }
  function t17Document(sectionKey) {
    const view = t17DocumentView(sectionKey);
    if(!view&&typeof payload!=='undefined'&&payload.privacy?.mode==='plugin')return '<div class="t17-doc-empty" role="status">当前快照未提供参考材料。插件版不加载默认项目文档，也不生成业务文档。</div>';
    return view ? '<section class="t17-doc-layout" data-t17-doc-current="' + escape(view.key) + '">' + view.html + '</section>' : '<div class="t17-doc-empty" role="status">未载入文档章节。</div>';
  }
  function t17RenderDocuments(sectionKey = null) {
    main.innerHTML = '<header class="t17-doc-page-heading"><h1>参考材料</h1><div class="t17-doc-page-controls"><span class="muted">' + t17DocumentGroups().length + ' 文档 · ' + docSections.length + ' 章节</span><details class="t17-doc-help"><summary aria-label="文档说明">？</summary><p>目录按文件与章节行号排列。正文只展示当前章节，使用转义纯文本；不会执行 HTML 或 Markdown 链接。状态来自文档检查结果，不推断代码行为。</p></details></div></header>' + t17Document(sectionKey);
    if (typeof renderExplorer === 'function') renderExplorer();
  }
  function t26RenderMaterial(file,start=1,end=start) {
    const text=payload.featureMaterials?.[file];
    if(typeof text!=='string'){main.innerHTML='<h1>参考材料</h1><p>未嵌入该材料：'+escape(file)+'</p><a href="#docs">返回参考材料</a>';return;}
    const lines=text.split('\n');start=Math.max(1,Math.min(lines.length,Number.isSafeInteger(start)?start:1));end=Math.max(start,Math.min(lines.length,Number.isSafeInteger(end)?end:start));
    main.innerHTML='<header class="t17-doc-page-heading"><h1>参考材料</h1><a href="#docs">材料目录 ↗</a></header><article class="t17-doc-reading"><h2>'+escape(file.split('/').pop())+'</h2><p class="mono">'+escape(file)+':'+start+'–'+end+'</p><pre class="doc-body">'+lines.map((line,i)=>'<span id="material-line-'+(i+1)+'" data-material-line="'+(i+1)+'">'+(i+1>=start&&i+1<=end?'<mark>'+escape(line)+'</mark>':escape(line))+'</span>').join('\n')+'</pre></article>';
    renderExplorer();requestAnimationFrame(()=>document.getElementById('material-line-'+start)?.scrollIntoView({block:'center'}));
  }
  document.addEventListener('click',event => {
    if (event.defaultPrevented || !event.target || typeof event.target.closest !== 'function') return;
    const toggle = event.target.closest('[data-t17-doc-toggle]');
    if (toggle && toggle.closest('.t17-doc-layout')) {
      event.preventDefault();
      const expanded = toggle.getAttribute('aria-expanded') !== 'true';
      toggle.setAttribute('aria-expanded',String(expanded));
      const label = toggle.querySelector('.t17-doc-toggle-state');
      if (label) label.textContent = expanded ? '收起' : '展开';
      return;
    }
    const choice = event.target.closest('[data-t17-doc-key]');
    if (!choice || (event.button != null && event.button !== 0) || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    const layout = choice.closest('.t17-doc-layout'), key = choice.dataset.t17DocKey;
    if (!layout || !docByKey.has(key)) return;
    const view = t17DocumentView(key);
    if (!view) return;
    event.preventDefault(); event.stopPropagation();
    // Replace only this reading layout, not main, its foldout, or the page shell.
    const previousToggle = layout.querySelector('[data-t17-doc-toggle]');
    const expanded = previousToggle && previousToggle.getAttribute('aria-expanded') === 'true';
    layout.dataset.t17DocCurrent = view.key;
    layout.innerHTML = view.html;
    const nextToggle = layout.querySelector('[data-t17-doc-toggle]');
    if (expanded && nextToggle) {
      nextToggle.setAttribute('aria-expanded','true');
      const label = nextToggle.querySelector('.t17-doc-toggle-state');
      if (label) label.textContent = '收起';
    }
    const active = layout.querySelector('.t17-doc-choice[aria-current="location"]');
    if (active) active.focus({preventScroll:true});
    // T23: synchronize only the business navigation after a local chapter switch.
    if (typeof renderExplorer === 'function') renderExplorer();
  });
'''
