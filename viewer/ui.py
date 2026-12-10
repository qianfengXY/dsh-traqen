"""Self-contained, dependency-free Traqen viewer HTML.

The generator replaces the single payload marker with script-safe JSON. In
particular, escape '<' as '\\u003c' before substitution so embedded source code
cannot terminate the non-executable JSON script element. Reachability is supplied
by the generator; this template only presents the supplied derived records.
"""

if __package__:
    from .unresolved_calls import UNRESOLVED_CALLS_JS
    from .diagnostic_explanations import DIAGNOSTIC_EXPLANATIONS_JS
else:
    from unresolved_calls import UNRESOLVED_CALLS_JS
    from diagnostic_explanations import DIAGNOSTIC_EXPLANATIONS_JS

TEMPLATE = r'''<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src 'none'; font-src 'none'; connect-src 'none'; media-src 'none'; object-src 'none'; frame-src 'none'; base-uri 'none'; form-action 'none'">
<title>Traqen · 源码关系浏览器</title>
<style>
:root{color-scheme:light;--bg:#f4f6f8;--paper:#fff;--ink:#18293b;--muted:#627286;--line:#dfe6ee;--nav:#112437;--accent:#006f82;--accent-bg:#e9f5f6;--certain:#08744d;--certain-bg:#eaf7f0;--ambiguous:#835b00;--ambiguous-bg:#fff5d9;--unresolved:#a33c48;--unresolved-bg:#fff0f0;--shadow:0 12px 32px #152d4512;font-family:ui-sans-serif,-apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif;font-size:14px;line-height:1.6}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink)}a{color:var(--tq-link);text-decoration:none}a:hover{text-decoration:underline}button,input,select{font:inherit}button,select{cursor:pointer}button{border:1px solid var(--line);background:var(--paper);color:var(--ink);border-radius:6px;padding:6px 10px}button:hover{background:var(--accent-bg);border-color:#9fcbd1}button:disabled{opacity:.55;cursor:not-allowed}a:focus-visible,button:focus-visible,summary:focus-visible,input:focus-visible,select:focus-visible,[tabindex]:focus-visible{outline:3px solid #38a5b4;outline-offset:3px}code,.mono{font-family:ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;font-size:.91em}code{overflow-wrap:anywhere}h1,h2,h3,p{margin-top:0}h1{font-size:27px;line-height:1.35;letter-spacing:-.6px;margin-bottom:10px}h2{font-size:17px;margin-bottom:14px}h3{font-size:14px;margin-bottom:10px}p:last-child{margin-bottom:0}.muted{color:var(--muted)}.small{font-size:12px}.eyebrow{font-size:11px;font-weight:750;letter-spacing:2px;text-transform:uppercase;color:var(--accent);margin-bottom:8px}.app{display:grid;grid-template-columns:210px minmax(0,1fr);min-height:100vh}.sidebar{background:var(--nav);color:#b9ccdc;padding:30px 16px;position:sticky;top:0;height:100vh;display:flex;flex-direction:column}.brand{padding:0 14px 26px;border-bottom:1px solid #ffffff15;margin-bottom:20px}.brand a{color:white;font-size:24px;letter-spacing:-1px;font-weight:800}.brand-mark{color:#60c7c4}.brand p{font-size:11px;letter-spacing:1px;margin:2px 0 0}.nav-label{font-size:10px;letter-spacing:2px;color:#7f9ab2;padding:8px 14px}.nav{display:grid;gap:5px}.nav a{padding:10px 14px;border-radius:7px;color:#bdccda;display:flex;justify-content:space-between}.nav a:hover{background:#ffffff0a;text-decoration:none}.nav a.active{background:#1c4355;color:#a6ece4;box-shadow:inset 3px 0 #6dd6c8}.nav-count{font:11px ui-monospace,monospace;align-self:center;opacity:.8}.sidebar-foot{margin-top:auto;font-size:11px;line-height:1.8;padding:20px 14px 0;color:#87a2b8}.workspace{min-width:0}.topbar{padding:15px 34px;background:#ffffffd9;border-bottom:1px solid var(--line);display:flex;gap:20px;align-items:center;justify-content:space-between}.topbar .repo{overflow-wrap:anywhere;font-size:12px}.topbar-right{display:flex;align-items:center;gap:12px;flex-shrink:0}.offline{font-size:11px;color:var(--certain);white-space:nowrap}.offline:before{content:"";display:inline-block;width:6px;height:6px;background:#16a072;border-radius:50%;margin-right:6px}#main{padding:32px 34px 70px;max-width:1600px;margin:auto;min-height:80vh}.page-heading{display:flex;justify-content:space-between;gap:20px;align-items:flex-start;margin-bottom:25px}.page-heading p{color:var(--muted);margin-bottom:0}.crumb{font-size:12px;margin-bottom:14px}.panel{background:var(--paper);border:1px solid var(--line);border-radius:10px;box-shadow:0 2px 4px #18324a03;margin-bottom:20px;overflow:hidden}.panel-body{padding:22px}.panel-heading{display:flex;align-items:center;justify-content:space-between;gap:12px;padding:17px 22px;border-bottom:1px solid var(--line)}.panel-heading h2{margin:0}.stats{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:14px;margin:24px 0}.stat{background:var(--paper);padding:18px 20px;border:1px solid var(--line);border-radius:9px}.stat strong{font-size:28px;font-weight:650;line-height:1.2;display:block;font-variant-numeric:tabular-nums}.stat span{font-size:12px;color:var(--muted)}.stat.warn{border-left:3px solid #bc8f37}.notice{border:1px solid #e9dbb3;background:#fffbef;color:#715821;padding:12px 15px;border-radius:7px;margin:14px 0;font-size:12px}.notice.info{background:#edf5fa;border-color:#d7e6ef;color:#3e5c70}.legend{display:flex;gap:8px;flex-wrap:wrap;align-items:center;font-size:11px;color:var(--muted);margin:12px 0}.badge{display:inline-flex;align-items:center;gap:4px;font-size:10px;line-height:1.7;font-weight:650;border-radius:4px;padding:1px 6px;white-space:nowrap;vertical-align:middle;border:1px solid transparent}.certainty-certain{color:var(--certain);background:var(--certain-bg);border-color:#c4e8d4}.certainty-ambiguous{color:var(--ambiguous);background:var(--ambiguous-bg);border-color:#e9dca8}.certainty-unresolved{color:var(--unresolved);background:var(--unresolved-bg);border-color:#edcbd0}.http{font:700 11px ui-monospace,monospace;display:inline-flex;align-items:center;justify-content:center;border-radius:4px;padding:4px 6px;background:#eaf1f8;color:#315d85;min-width:54px}.http-POST{color:#08744d;background:#eaf7f0}.http-DELETE{color:#a33c48;background:#fff0f0}.http-PUT,.http-PATCH{color:#835b00;background:#fff5d9}.filters{padding:18px 20px;border-bottom:1px solid var(--line);display:grid;grid-template-columns:minmax(180px,1fr) 130px 145px 145px;gap:12px;align-items:end}.field{display:grid;gap:5px;font-size:11px;color:var(--muted)}input,select{width:100%;min-width:0;border:1px solid #cfdbe4;background:#fff;border-radius:6px;color:var(--ink);padding:9px 10px}input::placeholder{color:#8292a1}.results-meta{padding:10px 22px;background:#f9fbfc;font-size:11px;color:var(--muted);border-bottom:1px solid var(--line)}.entry-columns,.entry-row{display:grid;grid-template-columns:70px minmax(180px,1.4fr) minmax(140px,1fr) 125px;gap:16px;align-items:center}.entry-columns{padding:10px 22px;color:var(--muted);font-size:10px;letter-spacing:1px;border-bottom:1px solid var(--line)}.entry-row{padding:16px 22px;border-bottom:1px solid #edf1f5;transition:background .12s}.entry-row:last-child{border-bottom:0}.entry-row:hover{background:#f7fbfc}.entry-path{font:600 12px/1.6 ui-monospace,SFMono-Regular,Menlo,monospace;overflow-wrap:anywhere;display:block}.declared-path{font-size:10px;color:var(--muted);overflow-wrap:anywhere;margin-top:4px}.handler{font-size:11px;overflow-wrap:anywhere}.handler-class{color:var(--muted);font-size:10px}.handler-more{font-size:10px;color:var(--muted)}.table-count{font-size:12px;color:var(--certain)}.not-traced{display:inline-block;color:#836224;background:#fff7e3;border:1px solid #ebdfba;border-radius:5px;padding:3px 8px;font-size:11px}.empty{padding:30px 22px;color:var(--muted);text-align:center;font-size:13px}.empty-inline{color:var(--muted);padding:8px 0;font-size:12px}.row{padding:14px 20px;border-bottom:1px solid #edf1f5;display:flex;justify-content:space-between;gap:15px;align-items:flex-start}.row:last-child{border-bottom:0}.row-body{min-width:0;flex:1}.row-actions{display:flex;gap:7px;flex-wrap:wrap;align-items:center;justify-content:flex-end}.source-button{padding:2px 6px;font-size:10px;color:var(--accent);background:#f7fafb;white-space:nowrap}.source-unavailable{font-size:10px;color:var(--muted)}.file-link{font-size:10px;overflow-wrap:anywhere}.node-label{overflow-wrap:anywhere}.node-meta{display:flex;gap:8px;flex-wrap:wrap;align-items:center;margin-top:5px;color:var(--muted);font-size:11px}.split{display:grid;grid-template-columns:minmax(0,1.3fr) minmax(280px,1fr);gap:20px;align-items:start}.stack{min-width:0}.kv{display:grid;grid-template-columns:100px minmax(0,1fr);gap:10px;font-size:12px;padding:7px 0}.kv dt{color:var(--muted)}.kv dd{margin:0;overflow-wrap:anywhere}.kv-list{margin:0}.signature{font-size:15px;overflow-wrap:anywhere}.operation{display:inline-flex;gap:5px;align-items:center;margin:4px 7px 0 0;font-size:11px}.operation-name{font-weight:700}.reach-group{margin-bottom:18px}.reach-group:last-child{margin-bottom:0}.reach-title{display:flex;gap:9px;align-items:center;font-size:12px;margin-bottom:5px}.reach-row{display:flex;align-items:center;gap:10px;padding:7px 0;border-bottom:1px solid #edf1f5;font-size:11px}.reach-row:last-child{border:0}.reach-row a{overflow-wrap:anywhere}.tree{padding:13px 20px 22px;overflow:auto}.tree ul{list-style:none;margin:0;padding:0 0 0 21px;border-left:1px solid #d4e2ea}.tree>ul{padding-left:0;border-left:0}.tree li{margin:7px 0;position:relative}.tree summary{cursor:pointer;list-style:none;padding:7px 9px;border-radius:5px;background:#f7f9fb;display:flex;align-items:baseline;gap:7px;flex-wrap:wrap;font-size:11px;min-width:0}.tree summary::-webkit-details-marker{display:none}.tree summary:before{content:"▸";color:var(--accent);font-size:11px;display:inline-block;width:9px;flex-shrink:0}.tree details[open]>summary:before{content:"▾"}.tree-node-name{overflow-wrap:anywhere}.tree .edge-kind{font-size:9px;color:var(--muted);white-space:nowrap}.tree .node-evidence{display:inline-flex}.tree-leaf,.tree-repeat{padding:7px 9px;display:flex;align-items:baseline;gap:7px;flex-wrap:wrap;font-size:11px}.tree-repeat{border-left:2px solid #a9bccb;background:#f8fafb;border-radius:4px}.tree-jump{padding:1px 6px;font-size:10px;color:#557187}.tree-children{padding-left:2px}.tree-count{color:var(--muted);font-size:9px}.flash{animation:flash 1.6s ease-out}@keyframes flash{0%,40%{outline:3px solid #48aaad;outline-offset:2px}100%{outline-color:transparent}}.group{border-bottom:1px solid var(--line)}.group:last-child{border-bottom:0}.group>summary{padding:14px 20px;cursor:pointer;background:#f9fbfc;font-size:12px;font-weight:600;overflow-wrap:anywhere}.group-body{padding:0 3px}.diagnostic-message{font-size:12px;margin-top:6px}.diagnostic-expression{background:#f4f6f8;border-radius:5px;padding:8px 10px;font-size:11px;margin:9px 0;white-space:pre-wrap;overflow-wrap:anywhere}.diagnostic-related{font-size:10px;display:flex;gap:7px;flex-wrap:wrap;margin-top:7px}.rule-snippet{white-space:pre-wrap;background:#f4f7f9;border:1px solid var(--line);padding:12px;border-radius:6px;font-size:11px;overflow-wrap:anywhere}.directory-filter{padding:15px 20px;border-bottom:1px solid var(--line)}.directory-filter input{max-width:500px}.directory-count{font-size:11px;color:var(--muted);margin-left:10px}.file-tree{padding:14px 20px}.file-folder{margin:5px 0}.file-folder>summary{cursor:pointer;font-size:12px;color:#536a7c;padding:5px 0}.file-folder>div{padding-left:19px;border-left:1px solid var(--line)}.file-item{display:flex;justify-content:space-between;gap:10px;padding:6px 0;font-size:11px;overflow-wrap:anywhere}.metadata{padding:20px 22px}.metadata .kv{grid-template-columns:115px minmax(0,1fr)}.metadata-list{padding-left:18px;font-size:11px;overflow-wrap:anywhere}.header-provenance{font-size:10px;margin-top:5px;color:var(--muted)}.header-provenance>summary{cursor:pointer;color:var(--accent)}.header-provenance .lombok-record{font-size:10px;padding:6px 0}.lombok-record{padding:10px 0;font-size:11px;border-top:1px solid var(--line)}.lombok-record code{display:block;overflow-wrap:anywhere}.chips{display:flex;gap:7px;flex-wrap:wrap}.tag{font-size:10px;border:1px solid var(--line);background:#f4f7fa;color:#5b6f80;padding:2px 7px;border-radius:4px}.source-panel{position:fixed;z-index:50;right:0;top:0;bottom:0;width:min(860px,76vw);background:#142335;color:#d7e2ee;box-shadow:-15px 0 60px #0d1c3540;display:flex;flex-direction:column;border-left:1px solid #3b5269}.source-panel[hidden]{display:none}.source-head{padding:17px 20px;background:#1a2d42;border-bottom:1px solid #33475e;flex-shrink:0}.source-toolbar{display:flex;gap:12px;align-items:center;justify-content:space-between;margin-bottom:9px}.source-toolbar strong{font-size:12px;letter-spacing:1px}.source-toolbar button{background:#243b51;color:#e5edf6;border-color:#476078;padding:3px 9px}.source-title{font:11px/1.7 ui-monospace,monospace;overflow-wrap:anywhere}.source-meta{font-size:10px;color:#9bb2c6;display:flex;gap:14px;flex-wrap:wrap;margin-top:7px}.source-meta a{color:var(--tq-link)}.source-code{margin:0;padding:14px 0 25px;overflow:auto;flex:1;position:relative;font:11px/1.85 ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;tab-size:4;white-space:pre;overscroll-behavior:contain}.source-line{display:inline-block;vertical-align:top;min-width:100%;width:max-content;padding-right:22px;position:relative}.source-line:before{content:attr(data-line);display:inline-block;width:60px;text-align:right;padding-right:17px;margin-right:16px;color:#698198;border-right:1px solid #293e54;user-select:none;position:sticky;left:0;background:#142335}.source-line.highlight{background:#244848;box-shadow:inset 3px 0 #71d9c2;color:#f0fff9}.source-line.highlight:before{color:#9ce6d5;background:#244848}.source-empty{padding:24px;white-space:normal;font:12px/1.8 ui-sans-serif,sans-serif}.close-source-hint{font-size:10px;color:#94acbf}.source-backdrop{display:none}.source-open .workspace{margin-right:0}noscript{display:block;padding:30px;background:#fff0f0;color:#9b3040}body.source-open .source-toggle-hint{display:none}
@media(min-width:1750px){body.source-open .workspace{margin-right:780px}.source-panel{width:780px}.source-open .filters{grid-template-columns:minmax(160px,1fr) repeat(3,110px)}.source-open .split{grid-template-columns:1fr}}
@media(max-width:1150px){.sidebar{padding-left:10px;padding-right:10px}.app{grid-template-columns:175px minmax(0,1fr)}#main{padding:26px 23px 55px}.topbar{padding:14px 23px}.split{grid-template-columns:1fr}.entry-columns,.entry-row{grid-template-columns:60px minmax(160px,1.3fr) minmax(120px,1fr) 100px;gap:10px}.filters{grid-template-columns:minmax(160px,1fr) repeat(3,110px);gap:8px}.stats{gap:10px}.stat{padding:15px}.source-panel{width:82vw}}
@media(max-width:800px){.app{display:block}.sidebar{position:static;height:auto;padding:14px 16px}.brand{padding:0;border:0;margin:0 0 10px;display:flex;align-items:center;gap:15px}.brand a{font-size:21px}.brand p{font-size:10px}.nav{display:flex;gap:5px;flex-wrap:wrap}.nav a{padding:6px 10px;font-size:12px;gap:8px}.nav-label,.sidebar-foot{display:none}.topbar{padding:10px 18px;align-items:flex-start;gap:10px}.topbar-right{gap:6px}.topbar .repo{font-size:10px}#main{padding:23px 16px 40px}.page-heading{margin-bottom:18px}h1{font-size:23px}.stats{grid-template-columns:repeat(2,minmax(0,1fr));gap:8px;margin:18px 0}.stat strong{font-size:24px}.filters{grid-template-columns:repeat(3,minmax(0,1fr));padding:15px}.filters .field:first-child{grid-column:1/-1}.entry-columns{display:none}.entry-row{grid-template-columns:58px minmax(0,1fr);gap:8px 12px;padding:15px}.entry-row>.entry-handler{grid-column:2}.entry-row>.entry-tables{grid-column:2}.panel-heading,.panel-body,.metadata{padding:16px}.row{padding:13px 15px}.panel-heading{align-items:flex-start}.source-panel{width:96vw}.source-head{padding:13px}.source-code{font-size:10px}.source-line:before{width:45px;padding-right:10px;margin-right:10px}.source-panel .source-title{font-size:10px}.offline{display:none}.page-heading>.chips{max-width:100px}.kv{grid-template-columns:82px minmax(0,1fr)}.tree{padding:10px 12px}.tree ul{padding-left:13px}.row-actions{max-width:150px}.topbar .repo>span{display:block}.metadata .kv{grid-template-columns:90px minmax(0,1fr)}}
.doc-state{display:inline-flex;border:1px solid currentColor;border-radius:5px;padding:2px 8px;font-size:11px;font-weight:700;white-space:nowrap}.doc-fresh{color:#08744d;background:#eaf7f0}.doc-stale{color:#835b00;background:#fff5d9}.doc-broken{color:#a33c48;background:#fff0f0}.doc-unconfirmed{color:#5f558c;background:#f4f0ff}.doc-unbound{color:#627286;background:#f4f6f8}.doc-invalid{color:#912d69;background:#fff0f8}.doc-section{border-top:1px solid var(--line)}.doc-section>summary{padding:18px;cursor:pointer;overflow-wrap:anywhere}.doc-section:target,.doc-section.doc-target{outline:2px solid var(--accent);outline-offset:-2px}.doc-section-body{padding:0 18px 18px}.doc-body{white-space:pre-wrap;overflow-wrap:anywhere;font:13px/1.8 ui-monospace,SFMono-Regular,Menlo,Consolas,monospace;background:var(--bg);padding:16px;border-radius:6px}.doc-binding,.doc-change{border:1px solid var(--line);padding:12px;margin:10px 0;border-radius:6px;overflow-wrap:anywhere}.doc-change pre{white-space:pre-wrap;overflow-wrap:anywhere;font-size:11px;margin:8px 0}.doc-version{margin:8px 0}.doc-summary{display:flex;flex-wrap:wrap;gap:8px;margin:18px 0}.doc-link-row{display:flex;flex-wrap:wrap;align-items:center;gap:10px;margin:10px 0}.stats{grid-template-columns:repeat(auto-fit,minmax(145px,1fr))}@media(max-width:800px){.stats{grid-template-columns:repeat(2,minmax(0,1fr))}}
.job{background:var(--accent-bg);color:var(--accent);white-space:nowrap}.async-boundary{background:var(--accent-bg);color:var(--accent);font-weight:700}
.entry-filters{grid-template-columns:minmax(200px,1fr) repeat(4,minmax(100px,120px))}
@media(max-width:1150px){.entry-filters{grid-template-columns:repeat(4,minmax(0,1fr))}.entry-filters .field:first-child{grid-column:1/-1}}
@media(max-width:800px){.entry-filters{grid-template-columns:repeat(2,minmax(0,1fr))}}
</style>
</head>
<body>
<noscript>此离线浏览器需要启用 JavaScript。所有数据均已嵌入本文件，不会访问网络。</noscript>
<div class="app">
<aside class="sidebar" aria-label="主导航">
  <div class="brand"><a href="#entries">traqen<span class="brand-mark">.</span></a><p>源码关系 · 离线浏览器</p></div>
  <div class="nav-label">EXPLORE / 索引视图</div>
  <nav class="nav" id="navigation">
    <a href="#entries" data-nav="entries">功能接口 <span class="nav-count" id="nav-entries"></span></a>
    <a href="#methods" data-nav="methods">方法目录 <span class="nav-count" id="nav-methods"></span></a>
    <a href="#tests" data-nav="tests">测试关联 <span class="nav-count" id="nav-tests"></span></a>
    <a href="#tables" data-nav="tables">数据表 <span class="nav-count" id="nav-tables"></span></a>
    <a href="#files" data-nav="files">原始文件 <span class="nav-count" id="nav-files"></span></a>
    <a href="#docs" data-nav="docs">文档 <span class="nav-count" id="nav-docs"></span></a>
    <a href="#diagnostics" data-nav="diagnostics">诊断 <span class="nav-count" id="nav-diagnostics"></span></a>
    <a href="#about" data-nav="about">索引与边界</a>
  </nav>
  <div class="sidebar-foot">只展示索引记录的关系。<br>静态可达 ≠ 运行时执行。<br>未追到 ≠ 没有。<br><br>自包含 HTML · 无网络请求</div>
</aside>
<div class="workspace">
<header class="topbar"><div class="repo" id="index-identity"></div><div class="topbar-right"><span class="offline">离线就绪</span><a class="small" href="#about">来源 / 配置溯源 ↗</a></div></header>
<main id="main" tabindex="-1"></main>
</div>
</div>
<aside id="source-panel" class="source-panel" aria-label="源码面板" aria-labelledby="source-title" hidden>
  <div class="source-head"><div class="source-toolbar"><strong>源 码 / SOURCE</strong><div><span class="close-source-hint">Esc 关闭　</span><button type="button" id="source-close" aria-label="关闭源码面板">关闭 ×</button></div></div><div id="source-title" class="source-title"></div><div class="source-meta"><span id="source-range"></span><a id="source-file-link" href="#files">文件反查 ↗</a><span>完整文本 · 可上下滚动</span></div></div>
  <pre id="source-code" class="source-code" tabindex="0" aria-label="带行号的完整源码"></pre>
</aside>
<script id="traqen-data" type="application/json">@@PAYLOAD@@</script>
<script>
'use strict';
(() => {
  const $ = (s, root = document) => root.querySelector(s);
  const $$ = (s, root = document) => Array.from(root.querySelectorAll(s));
  const escape = value => String(value == null ? '' : value).replace(/[&<>"']/g, ch => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[ch]));
  const main = $('#main');
  let payload;
  try { payload = JSON.parse($('#traqen-data').textContent); }
  catch (error) { main.innerHTML = '<div class="panel panel-body"><h1>索引数据无法读取</h1><p>请重新生成此 HTML；嵌入 JSON 必须安全转义。</p><pre>' + escape(error.message) + '</pre></div>'; return; }
  const index = payload.index || {};
  const sources = payload.sources || {};
  const derived = payload.derived || {};
  const docStatus = payload.docStatus || null;
  const docSections = docStatus ? docStatus.sections : [];
  const docKey = section => section.file + '#' + section.startLine + ':' + section.id;
  const docByKey = new Map(docSections.map(section => [docKey(section), section]));
  const docStates = {fresh:'已确认一致',stale:'可能过期',broken:'绑定失效',unconfirmed:'尚未确认',unbound:'未绑定',invalid:'标记无效'};
  const sourceVersions = payload.sourceVersions || {};
  const versionSources = commit => commit === index.source.commit ? sources : own(sourceVersions,commit) ? sourceVersions[commit] : {};
  const nodes = index.nodes || [];
  const edges = index.edges || [];
  const diagnostics = index.diagnostics || [];
  function t87ProjectBoundaryNotice(){
    const messages={XML_SQL_NOT_PARSED:'该工程使用 XML Mapper，SQL 暂不解析，表关系缺失。',CONTROLLER_PARENT_UNRESOLVED:'控制器父接口/父类不在本次可分析源码中；继承路由可能来自构建生成代码或外部依赖，静态分析无法识别其路由。'};
    const codes=Object.keys(messages).filter(code=>diagnostics.some(d=>d.code===code));
    return codes.length?'<aside class="notice" role="note" data-t87-project-boundaries><strong>项目级静态分析边界</strong>'+codes.map(code=>'<p data-boundary-code="'+code+'">'+escape(messages[code])+' <a href="#diagnostics">查看诊断 ↗</a></p>').join('')+'</aside>':'';
  }
  const byID = new Map(nodes.map(node => [node.id, node]));
  const entryNodes = nodes.filter(node => node.kind === 'entrypoint');
  const methodNodes = nodes.filter(node => ['symbol','data_operation'].includes(node.kind));
  const tableNodes = nodes.filter(node => node.kind === 'table');
  const testNodes = nodes.filter(node => node.kind === 'test').sort((a,b) => a.id < b.id ? -1 : a.id > b.id ? 1 : 0);
  const testDisclaimer = '静态关联：表示测试代码中存在对该方法的调用路径，不代表运行时覆盖。';
  const testNotice = () => '<p class="notice test-disclaimer">' + testDisclaimer + '</p>';
  const testData = id => (derived.tests || {})[id] || {targets:{real:[],mocked:[]},entries:{direct:[],downstream:[]}};
  const mockLabel = edge => edge.kind === 'exercises' ? '<span class="tag test-mock" data-mocked="' + edge.mocked + '">' + (edge.mocked ? '模拟调用，未真实执行' : '非 mock 静态调用') + '</span>' : '';
  const outgoing = new Map(), incoming = new Map();
  edges.forEach(edge => {
    if (!outgoing.has(edge.from)) outgoing.set(edge.from, []);
    if (!incoming.has(edge.to)) incoming.set(edge.to, []);
    outgoing.get(edge.from).push(edge); incoming.get(edge.to).push(edge);
  });
  const buckets = ['certain', 'ambiguous', 'unresolved'];
  const certaintyLabels = {certain:'确定', ambiguous:'歧义', unresolved:'未解析'};
  const operationLabels = {read:'读', write:'写', unknown:'操作未知'};
  const edgeLabels = {handled_by:'处理', calls:'调用', implemented_by:'实现', registers:'注册回调', accesses:'访问表', path_rule:'路径规则', job_rule:'任务规则', exercises:'测试调用关联'};
  const own = (obj, key) => Object.prototype.hasOwnProperty.call(obj, key);
  const out = id => outgoing.get(id) || [];
  const inc = id => incoming.get(id) || [];
  const entryData = id => (derived.entries || {})[id] || {reach:{},methods:[],tables:[],diagnostics:[]};
  const reverse = id => (derived.reverse || {})[id] || {};
  const fileData = file => (derived.files || {})[file] || {methods:[],entries:{}};
  const nodeDiagnostics = id => (derived.diagnosticsByNode || {})[id] || [];
  const diagnosticNodes = new Map();
  Object.entries(derived.diagnosticsByNode || {}).forEach(([nodeID, ids]) => ids.forEach(i => {
    if (!diagnosticNodes.has(i)) diagnosticNodes.set(i, []);
    diagnosticNodes.get(i).push(nodeID);
  }));
  const fileNames = Array.from(new Set([...Object.keys(sources), ...Object.keys(derived.files || {})])).sort();
  const allDiagnostics = diagnostics.map((_, i) => i);
  const countBuckets = record => buckets.reduce((sum, c) => sum + ((record || {})[c] || []).length, 0);
  const route = (page, id) => '#' + page + (id == null ? '' : '/' + encodeURIComponent(id));
  const nodeRoute = node => route(({entrypoint:'entry',symbol:'method',data_operation:'method',table:'table',rule:'rule',test:'test'})[node.kind] || 'method', node.id);
  const badge = certainty => '<span class="badge certainty-' + escape(certainty) + '" data-certainty="' + escape(certainty) + '">' + escape(certainty) + ' · ' + escape(certaintyLabels[certainty] || '未知') + '</span>';
  const docBadge = state => ['verified','pending'].includes(state)?'<span class="doc-state" data-doc-state="'+escape(state)+'">'+(state==='verified'?'与代码一致':'待更新')+'</span>':'<span class="doc-state doc-' + escape(state) + '" data-doc-state="' + escape(state) + '">' + escape(state) + ' · ' + escape(docStates[state]) + '</span>';
  const http = method => '<span class="http http-' + escape(method) + '">' + escape(method) + '</span>';
  const shortClass = className => String(className || '').split('.').slice(-1)[0];
  const methodName = node => shortClass(node.owner || node.className) + '#' + (node.methodName || node.name) + '(' + (node.paramTypes || []).map(p => p.split('.').slice(-1)[0]).join(', ') + ')';
  const isJob = entry => entry.protocol === 'job';
  const entryProtocol = entry => isJob(entry) ? 'job' : 'http';
  const entryPath = entry => isJob(entry) ? entry.beanName : entry.path;
  const entryBadge = entry => isJob(entry) ? '<span class="http job">定时任务</span>' : http(entry.httpMethod);
  const asyncBoundary = edge => edge.kind === 'calls' && edge.async === true ? '<span class="tag async-boundary" data-async="true" title="异步边界；可能切换线程，不保证事务和异常随调用方同步传播。">异步</span>' : '';
  const registerDisclaimer = '注册回调不代表同步、立即或保证执行；若记录 trigger，其触发条件来自显式规则，不推断运行时执行。';
  const registration = edge => edge.kind !== 'registers' ? '' : '<span class="tag callback-registration">注册回调</span>' + (own(edge,'trigger') ? '<span class="tag callback-trigger">trigger: <code>' + escape(edge.trigger) + '</code></span><span class="small">规则 ' + nodeLink(edge.rule) + '</span>' : '') + '<span class="small muted callback-disclaimer">' + registerDisclaimer + '</span>';
  const nodeName = node => node.kind === 'test' ? node.className + '#' + node.methodName : ['symbol','data_operation'].includes(node.kind) ? methodName(node) : node.kind === 'entrypoint' ? (isJob(node) ? '定时任务 ' + node.beanName + ' · ' + node.className : node.httpMethod + ' ' + node.path) : node.kind === 'table' ? node.name : node.id;
  const nodeLink = (id, label) => {
    const node = byID.get(id);
    return node ? '<a class="node-label" data-node-link="' + escape(id) + '" href="' + nodeRoute(node) + '">' + escape(label == null ? nodeName(node) : label) + '</a>' : '<code>' + escape(id) + '</code>';
  };
  const evidenceButton = (evidence, label = '源码', commit = null) => {
    if (!evidence || !evidence.file) return '';
    const title = evidence.file + ':' + evidence.startLine + (evidence.endLine !== evidence.startLine ? '–' + evidence.endLine : '');
    const texts = commit == null ? sources : versionSources(commit);
    if (!own(texts, evidence.file)) return '<span class="source-unavailable" title="' + escape(title) + '">' + escape(label) + ' · 该版本源码未嵌入 · ' + escape(title) + '</span>';
    return '<button type="button" class="source-button" data-source="' + escape(evidence.file) + '" data-source-commit="' + escape(commit == null ? index.source.commit : commit) + '" data-start="' + escape(evidence.startLine || 1) + '" data-end="' + escape(evidence.endLine || evidence.startLine || 1) + '" title="' + escape(title) + '">' + escape(label) + ' L' + escape(evidence.startLine || 1) + (evidence.endLine && evidence.endLine !== evidence.startLine ? '–' + escape(evidence.endLine) : '') + '</button>';
  };
  const evidenceRow = evidence => !evidence ? '' : '<div class="node-meta"><a class="file-link mono" href="' + route('file', evidence.file) + '">' + escape(evidence.file) + '</a>' + evidenceButton(evidence) + '</div>';
  const nodeEvidence = node => node.evidence || node.declaredIn;
  const legend = () => '<div class="legend"><span>可达分类 / 边确定性：</span>' + buckets.map(badge).join('') + '</div>';
  const heading = (eyebrow, title, subtitle, extras = '') => '<div class="page-heading"><div><div class="eyebrow">' + escape(eyebrow) + '</div><h1>' + title + '</h1>' + (subtitle ? '<p>' + escape(subtitle) + '</p>' : '') + '</div>' + extras + '</div>';
  const panel = (title, content, right = '', body = true) => '<section class="panel"><div class="panel-heading"><h2>' + escape(title) + '</h2>' + right + '</div>' + (body ? '<div class="panel-body">' + content + '</div>' : content) + '</section>';
  const stat = (value, label, warn = false) => '<div class="stat' + (warn ? ' warn' : '') + '"><strong>' + escape(value) + '</strong><span>' + escape(label) + '</span></div>';
  const crumbs = (parent, label) => '<div class="crumb"><a href="' + route(parent) + '">' + escape(label) + '</a><span class="muted"> / 详情</span></div>';
  const operationBadge = (operation, certainty) => '<span class="operation" data-operation="' + escape(operation) + '" data-operation-reach="' + escape(certainty) + '"><span class="operation-name">' + escape(operationLabels[operation] || operation) + '</span>' + badge(certainty) + '</span>';
  const empty = text => '<div class="empty">' + escape(text) + '</div>';

  const source = index.source || {}, analyzer = index.analyzer || {};
  $('#index-identity').innerHTML = '<strong>源码索引</strong>　<span>' + escape(source.repo || '未记录仓库') + '</span><br><span class="muted mono">commit ' + escape(source.commit || '—') + '</span> <span class="muted small"> · 契约 ' + escape(index.schemaVersion || '—') + ' · 分析器 ' + escape(analyzer.version || '—') + '</span><details class="header-provenance" id="header-lombok"><summary>lombok.config 溯源 · ' + (source.lombokConfigs || []).length + ' 个配置（展开查看 SHA-256）</summary>' + ((source.lombokConfigs || []).map(config => '<div class="lombok-record" data-header-lombok="' + escape(config.file) + '"><strong class="mono">' + escape(config.file) + '</strong><code>sha256 ' + escape(config.sha256) + '</code></div>').join('') || '<span>索引未记录已读取的配置。</span>') + '</details>';
  [['docs',docSections.length],['entries',entryNodes.length],['methods',methodNodes.length],['tests',testNodes.length],['tables',tableNodes.length],['files',fileNames.length],['diagnostics',diagnostics.length]].forEach(([name,count]) => { $('#nav-' + name).textContent = count; });

  let homeState = {query:'',protocol:'',method:'',scope:'',table:''};
  const searchText = new Map(entryNodes.map(entry => {
    const data = entryData(entry.id);
    return [entry.id, [entry.path,entry.declaredPath,entry.beanName,entry.className,entry.id,...(data.methods || []).map(id => {
      const node = byID.get(id); return node ? [node.className,node.methodName,...(node.paramTypes || [])].join(' ') : id;
    }),...(data.tables || []).map(table => (byID.get(table.id) || {}).name || table.id)].join(' ').toLowerCase()];
  }));
  function renderEntryRow(entry) {
    const data = entryData(entry.id), handlers = out(entry.id).filter(edge => edge.kind === 'handled_by');
    const first = handlers.length ? byID.get(handlers[0].to) : null;
    const tableCount = (data.tables || []).length;
    const declaration = isJob(entry)
      ? '<div class="declared-path">Bean <code>' + escape(entry.beanName) + '</code></div>'
      : '<div class="declared-path">声明 <code>' + escape(entry.declaredPath) + '</code></div>' + (!entry.pathResolved ? '<div class="small">' + badge('unresolved') + ' 路径未解析</div>' : '');
    const handler = (first ? '<div class="handler">' + nodeLink(first.id, first.methodName + '(' + (first.paramTypes || []).map(p => p.split('.').slice(-1)[0]).join(', ') + ')') + '</div>' : '<span class="muted small">未记录处理方法</span>')
      + '<div class="handler-class">' + escape(isJob(entry) ? entry.className : first ? shortClass(first.className) : '') + '</div>';
    return '<article class="entry-row" data-entry-id="' + escape(entry.id) + '" data-protocol="' + entryProtocol(entry) + '" data-http-method="' + escape(entry.httpMethod) + '" data-table-count="' + tableCount + '"><div>' + entryBadge(entry) + '</div><div><a class="entry-path" href="' + route('entry', entry.id) + '">' + escape(entryPath(entry)) + '</a>' + declaration + '</div><div class="entry-handler">' + handler + (handlers.length > 1 ? '<div class="handler-more">共 ' + handlers.length + ' 个处理关系</div>' : '') + '</div><div class="entry-tables">' + (tableCount ? '<a class="table-count" href="' + route('entry', entry.id) + '">已追到 ' + tableCount + ' 张表 ↗</a>' : '<span class="not-traced">未追到表</span>') + '</div></article>';
  }
  function updateEntryList() {
    const query = homeState.query.trim().toLowerCase();
    const result = entryNodes.filter(entry => {
      const tableCount = (entryData(entry.id).tables || []).length;
      return (!query || searchText.get(entry.id).includes(query))
        && (!homeState.protocol || entryProtocol(entry) === homeState.protocol)
        && (!homeState.method || (!isJob(entry) && entry.httpMethod === homeState.method))
        && (!homeState.scope || (!isJob(entry) && String(entry.path || '').startsWith('/' + homeState.scope + '/')))
        && (!homeState.table || (homeState.table === 'yes' ? tableCount > 0 : tableCount === 0));
    });
    $('#entry-count').textContent = '显示 ' + result.length + ' / ' + entryNodes.length + ' 个接口';
    $('#entry-list').innerHTML = result.length ? result.map(renderEntryRow).join('') : empty('没有匹配的接口，请调整搜索或筛选。');
  }
  function renderHome() {
    const notTraced = entryNodes.filter(entry => !(entryData(entry.id).tables || []).length).length;
    const methods = Array.from(new Set(entryNodes.filter(entry => !isJob(entry)).map(entry => entry.httpMethod))).sort();
    main.innerHTML = heading('WORKSPACE / ENTRYPOINTS','从一个功能，看到关联的代码','选择 HTTP 或定时任务接口，沿索引关系浏览方法、数据表与证据。')
      + '<div class="stats">' + stat(entryNodes.length,'功能接口 · HTTP / 定时任务') + stat(methodNodes.length,'索引方法') + stat(tableNodes.length,'已识别数据表') + stat(notTraced,'接口尚未追到表',true) + stat(docStatus ? docStatus.undocumentedEntries.length : '—','无文档接口数',!!docStatus && docStatus.undocumentedEntries.length > 0) + stat(docStatus ? docStatus.summary.stale : '—','可能过期章节数',!!docStatus && docStatus.summary.stale > 0) + '</div>'
      + '<div class="notice"><strong>' + notTraced + ' 个接口尚未追到表。</strong> 这不代表没有表；未解析调用、生成实现及索引边界可能使下游关系尚未显示。</div>'
      + '<section class="panel"><div class="filters entry-filters"><label class="field">搜索路径 / Bean / 类与方法 / 表<input id="search" type="search" placeholder="例如 demo-order、payNotifyJob、PayOrderService、pay_order" autocomplete="off" value="' + escape(homeState.query) + '"></label>'
      + '<label class="field">接口类型<select id="protocol-filter"><option value="">全部类型</option><option value="http"' + (homeState.protocol === 'http' ? ' selected' : '') + '>HTTP</option><option value="job"' + (homeState.protocol === 'job' ? ' selected' : '') + '>定时任务</option></select></label>'
      + '<label class="field">HTTP 方法<select id="method-filter"><option value="">全部方法</option>' + methods.map(method => '<option value="' + escape(method) + '"' + (homeState.method === method ? ' selected' : '') + '>' + escape(method) + '</option>').join('') + '</select></label>'
      + '<label class="field">接口范围<select id="scope-filter"><option value="">全部范围</option><option value="admin-api"' + (homeState.scope === 'admin-api' ? ' selected' : '') + '>admin-api</option><option value="app-api"' + (homeState.scope === 'app-api' ? ' selected' : '') + '>app-api</option></select></label>'
      + '<label class="field">表追踪<select id="table-filter"><option value="">全部接口</option><option value="yes"' + (homeState.table === 'yes' ? ' selected' : '') + '>已追到表</option><option value="no"' + (homeState.table === 'no' ? ' selected' : '') + '>尚未追到表</option></select></label></div>'
      + '<div class="results-meta" id="entry-count" role="status" aria-live="polite"></div><div class="entry-columns"><span>类型 / 方法</span><span>有效路径 / Bean 名称</span><span>处理方法 / 实现类</span><span>可达表</span></div><div id="entry-list"></div></section>'
      + '<p class="muted small">首页不生成调用树。搜索只读取索引接口和生成器提供的可达方法与表；进入详情后才按原始边逐层展开。</p>';
    $('#search').addEventListener('input', event => { homeState.query = event.target.value; updateEntryList(); });
    [['protocol-filter','protocol'],['method-filter','method'],['scope-filter','scope'],['table-filter','table']].forEach(([id,key]) => $('#' + id).addEventListener('change', event => { homeState[key] = event.target.value; updateEntryList(); }));
    updateEntryList();
  }

  function reachGroups(record) {
    if (!countBuckets(record)) return '<p class="empty-inline">预计算索引中未记录可达接口。</p>';
    return buckets.filter(c => ((record || {})[c] || []).length).map(c => '<div class="reach-group" data-reach-group="' + c + '"><div class="reach-title">' + badge(c) + '<span class="muted">' + record[c].length + ' 个接口</span></div>' + record[c].map(id => {
      const entry = byID.get(id);
      return '<div class="reach-row" data-entry-id="' + escape(id) + '">' + (entry ? entryBadge(entry) + nodeLink(id,entryPath(entry)) + (isJob(entry) ? '<span class="small muted">' + escape(entry.className) + '</span>' : '') : escape(id)) + '</div>';
    }).join('') + '</div>').join('');
  }
  function relatedDiagnostics(ids) {
    const groups = new Map();
    t84DiagnosticRows(ids).forEach(row => { const key = row.d.code; if (!groups.has(key)) groups.set(key, []); groups.get(key).push(row); });
    if (!groups.size) return empty('当前索引范围内未关联诊断；不代表已覆盖所有运行时行为。');
    return Array.from(groups.entries()).sort(([a],[b]) => a < b ? -1 : a > b ? 1 : 0).map(([key, items]) => {
      const [code, reason] = key.split('\u0000');
      return '<details class="group diagnostic-group" data-diagnostic-code="' + escape(code) + '"' + (groups.size <= 2 ? ' open' : '') + '><summary><code>' + escape(code) + '</code>' + (reason ? ' / <code>' + escape(reason) + '</code>' : '') + ' <span class="muted">(' + items.length + ')</span></summary><div class="group-body">' + items.map(({i,d,indices}) => {
        const related = [...new Set(indices.flatMap(j=>diagnosticNodes.get(j)||[]))];
        return '<article class="row diagnostic-row" id="diagnostic-' + i + '" data-diagnostic-index="' + i + '" data-code="' + escape(d.code) + '" data-reason="' + escape(d.reason || '') + '"><div class="row-body">' + t59DiagnosticHTML(d, related) + (related.length ? '<div class="diagnostic-related"><span class="muted">位置关联：</span>' + related.map(id => nodeLink(id)).join('<span class="muted"> / </span>') + '</div>' : '') + '</div></article>';
      }).join('') + '</div></details>';
    }).join('');
  }
  function tableSummary(tables) {
    if (!tables.length) return '<div class="notice"><strong>尚未追到表，不等于没有表。</strong><br>请查看可达诊断和调用树，未解析调用下游可能还有未显示的关系。</div>';
    return tables.map(table => '<div class="row" data-table-id="' + escape(table.id) + '" data-reach="' + escape(table.reach) + '"><div class="row-body"><strong>' + nodeLink(table.id) + '</strong> ' + badge(table.reach) + '<div>' + (table.operations || []).map(operation => operationBadge(operation,(table.operationReach || {})[operation] || 'unresolved')).join('') + '</div></div><div class="row-actions">' + evidenceButton(nodeEvidence(byID.get(table.id) || {})) + '</div></div>').join('');
  }

  function resolutionDetails(edge) {
    if (edge.resolution !== 'overload_independent') return '';
    return '<details class="group overload-proof"><summary><code>overload_independent</code> · 只证明表与操作，不确定具体重载</summary><ul>' + (edge.candidates || []).map(candidate => '<li><code>' + escape(candidate) + '</code></li>').join('') + '</ul></details>';
  }
  let treeSeen = new Map(), treeSerial = 0;
  const traversalKinds = new Set(['calls','implemented_by','registers','accesses']);
  function makeTreeNode(edge) {
    const node = byID.get(edge.to), li = document.createElement('li');
    li.dataset.nodeId = edge.to; li.dataset.treeEdgeKind = edge.kind;
    if (!node) { li.textContent = edge.to; return li; }
    const edgeInfo = '<span class="edge-kind">' + escape(edge.kind) + ' · ' + escape(edgeLabels[edge.kind] || edge.kind) + '</span>' + badge(edge.certainty) + asyncBoundary(edge) + registration(edge);
    const diagCount = nodeDiagnostics(node.id).length;
    const edgeEvidences = edge.evidences && edge.evidences.length ? edge.evidences : [edge.evidence];
    const detailLinks = '<span class="tree-node-name">' + nodeLink(node.id) + '</span><span class="node-evidence">' + edgeEvidences.map((ev,i) => evidenceButton(ev,'边证据' + (edgeEvidences.length > 1 ? ' ' + (i + 1) : ''))).join(' ') + '</span>' + evidenceButton(nodeEvidence(node),'声明') + (diagCount ? '<a class="small" href="' + route('diagnostics',node.id) + '">诊断 ' + diagCount + '</a>' : '');
    if (['symbol','data_operation'].includes(node.kind) && treeSeen.has(node.id)) {
      li.className = 'tree-repeat'; li.dataset.repeatFor = node.id;
      li.innerHTML = edgeInfo + detailLinks + '<button type="button" class="tree-jump" data-jump-first="' + escape(node.id) + '">已展开 · 跳到首次出现 ↗</button>';
      return li;
    }
    if (!['symbol','data_operation'].includes(node.kind)) {
      li.className = 'tree-leaf';
      const operations = edge.operations || (edge.operation ? [edge.operation] : []);
      li.innerHTML = edgeInfo + detailLinks + operations.map(operation => '<span class="tag">' + escape(operationLabels[operation] || operation) + '</span>').join('') + resolutionDetails(edge);
      return li;
    }
    const details = document.createElement('details');
    details.className = 'tree-node'; details.dataset.nodeId = node.id; details.id = 'tree-node-' + (++treeSerial);
    const nextEdges = out(node.id).filter(item => traversalKinds.has(item.kind));
    details.innerHTML = '<summary>' + edgeInfo + detailLinks + '<span class="tree-count">' + nextEdges.length + ' 条下游边</span></summary><div class="tree-children"></div>';
    details._edges = nextEdges;
    treeSeen.set(node.id,details); li.append(details);
    return li;
  }
  function loadTreeChildren(details) {
    if (details.dataset.loaded) return;
    details.dataset.loaded = 'true';
    const container = $('.tree-children',details);
    if (!details._edges.length) { container.innerHTML = '<div class="empty-inline">索引未记录下游边；不代表没有下游行为。</div>'; return; }
    const list = document.createElement('ul');
    details._edges.forEach(edge => list.append(makeTreeNode(edge)));
    container.append(list);
  }
  function initializeTree(entry) {
    treeSeen = new Map(); treeSerial = 0;
    const container = $('#call-tree');
    const handlers = out(entry.id).filter(edge => edge.kind === 'handled_by');
    if (!handlers.length) { container.innerHTML = empty('索引未记录 handled_by 处理关系。'); return; }
    const list = document.createElement('ul'); container.append(list);
    // Register every handler before loading its first layer, including shared roots.
    const roots = handlers.map(edge => { const li = makeTreeNode(edge); list.append(li); return $('details',li); });
    roots.filter(Boolean).forEach(details => { loadTreeChildren(details); details.open = true; });
    container.addEventListener('toggle', event => { if (event.target.matches('details.tree-node') && event.target.open) loadTreeChildren(event.target); },true);
  }
  function jumpToFirst(id) {
    const target = treeSeen.get(id); if (!target) return;
    for (let parent = target.parentElement; parent; parent = parent.parentElement) if (parent.matches('details')) { parent.open = true; if (parent.matches('.tree-node')) loadTreeChildren(parent); }
    target.open = true; loadTreeChildren(target);
    target.classList.remove('flash'); void target.offsetWidth; target.classList.add('flash');
    $('summary',target).focus({preventScroll:true}); target.scrollIntoView({block:'center',behavior:'auto'});
  }
  function renderRule(node) {
    const basis = node.basis || [];
    return '<div class="row"><div class="row-body"><strong>' + nodeLink(node.id) + '</strong> <span class="tag">' + (node.valid ? '依据校验通过' : '规则失效 / 未确认') + '</span><p class="small muted">' + escape(node.description) + '</p>' + evidenceRow(node.evidence) + basis.map(item => '<div class="rule-basis">' + evidenceRow(item) + '<pre class="rule-snippet">' + escape(item.snippet) + '</pre></div>').join('') + '</div></div>';
  }
  function renderEntry(entry) {
    const data = entryData(entry.id), tables = data.tables || [], ids = data.diagnostics || [];
    const rules = out(entry.id).filter(edge => edge.kind === 'path_rule' || edge.kind === 'job_rule');
    const declarations = entry.declarations || (entry.declaredIn ? [entry.declaredIn] : []);
    const reach = data.reach || {};
    const pathDetails = '<dl class="kv-list"><div class="kv"><dt>有效路径</dt><dd><code>' + escape(entry.path) + '</code> ' + badge(entry.certainty) + '</dd></div><div class="kv"><dt>声明路径</dt><dd><code>' + escape(entry.declaredPath) + '</code></dd></div><div class="kv"><dt>路径来源</dt><dd>' + escape(entry.pathOrigin) + ' · ' + (entry.pathResolved ? '路径可解析' : '路径未解析 / 不代表最终部署路径') + '</dd></div></dl>' + declarations.map(evidenceRow).join('') + ((entry.pathInputs || []).length ? '<details class="group"><summary>未解析的原始路径分量</summary><div class="panel-body">' + entry.pathInputs.map(item => '<p class="small">类表达式 <code>' + escape(item.classExpression) + '</code><br>方法表达式 <code>' + escape(item.methodExpression) + '</code></p>' + evidenceRow(item.evidence)).join('') + '</div></details>' : '') + ((entry.pathCandidates || []).length ? '<details class="group"><summary>合并接口的全部声明路径候选</summary><div class="panel-body">' + entry.pathCandidates.map(item => '<p><code>' + escape(item.declaredPath) + '</code> <span class="tag">' + escape(item.pathOrigin) + '</span></p>' + evidenceRow(item.evidence)).join('') + '</div></details>' : '');
    const jobDetails = '<dl class="kv-list"><div class="kv"><dt>Bean 名称</dt><dd><code>' + escape(entry.beanName) + '</code> ' + badge(entry.certainty) + '</dd></div><div class="kv"><dt>实现类</dt><dd><code>' + escape(entry.className) + '</code></dd></div><div class="kv"><dt>执行计划</dt><dd><code>' + escape(entry.schedule === null ? 'null' : entry.schedule) + '</code></dd></div><div class="kv"><dt>计划说明</dt><dd>' + escape(entry.scheduleExplanation) + '</dd></div></dl>' + declarations.map(evidenceRow).join('');
    main.innerHTML = crumbs('entries','功能接口') + heading('ENTRYPOINT / 功能关系',entryBadge(entry) + ' <code>' + escape(entryPath(entry)) + '</code>','调用树来自原始索引边；摘要与可达分类直接使用生成器预计算结果。') + '<div class="stats">' + stat((data.methods || []).length,'可达源码方法') + stat(tables.length,tables.length ? '已追到数据表' : '尚未追到表',!tables.length) + stat(ids.length,'可达节点关联诊断',ids.length > 0) + stat((reach.ambiguous || []).length + (reach.unresolved || []).length,'非全 certain 可达节点') + '</div>' + panel(isJob(entry) ? '任务与声明证据' : '路径与声明证据',isJob(entry) ? jobDetails : pathDetails) + panel('显式绑定的文档章节',entryDocuments(entry.id)) + panel('相关测试（非 mock 静态关联）',entryTests(data)) + '<div class="split"><div class="stack">' + panel('调用树 · 按需逐层展开','<div class="panel-body small muted">处理方法初始展开一层。边标签只表示这条边的确定性，重复方法跳转到首次出现；诊断不会生成调用边。</div><div id="call-tree" class="tree" data-entry-id="' + escape(entry.id) + '"></div>','<button type="button" id="collapse-tree" class="small">全部收起</button>',false) + '</div><div class="stack">' + panel('可达表与操作',tableSummary(tables),'',false) + panel('可达分类',legend() + '<p class="small muted">最强现有路径：全 certain → certain；没有全 certain，但存在只含 certain / ambiguous 且含 ambiguous 的路径 → ambiguous；只能经显式 unresolved 边 → unresolved。三类互斥，path_rule / job_rule 不参与。</p><div class="chips">' + buckets.map(c => '<span class="tag">' + escape(c) + '：' + ((reach[c] || []).length) + ' 节点</span>').join('') + '</div><p class="small muted" style="margin-top:12px">每项读写操作独立使用 operationReach，不以表总体可达分类替代操作确定性。</p>') + '</div></div>' + panel('接口规则 / 路径与任务依据',rules.length ? rules.map(edge => '<div class="row"><div class="row-body"><code>' + escape(edge.kind) + '</code> ' + badge(edge.certainty) + ' ' + nodeLink(edge.to) + (edge.evidences || [edge.evidence]).map(evidenceRow).join('') + '</div></div>' + (byID.has(edge.to) ? renderRule(byID.get(edge.to)) : '')).join('') : empty('此接口未记录 path_rule / job_rule 边。'),'不参与调用可达性',false) + '<section class="panel" id="entry-diagnostics"><div class="panel-heading"><h2>可达诊断 · ' + ids.length + '</h2><a class="small" href="#diagnostics">全部诊断 ↗</a></div><div class="panel-body"><div class="notice"><strong>以下调用未能解析，下游可能还有未显示的关系。</strong><br>诊断通过源码证据区间重叠与节点关联，只表示位置关系，不会补出新的调用边。</div></div>' + relatedDiagnostics(ids) + '</section>';
    initializeTree(entry);
    $('#collapse-tree').addEventListener('click',() => $$('#call-tree details').forEach(details => { details.open = false; }));
  }

  function edgeRows(items, direction) {
    if (!items.length) return empty('索引未记录此方向的边。');
    return items.map(edge => {
      const id = direction === 'in' ? edge.from : edge.to;
      const operations = edge.operations || (edge.operation ? [edge.operation] : []);
      const evidences = edge.evidences || [edge.evidence];
      return '<div class="row edge-row" data-edge-kind="' + escape(edge.kind) + '" data-edge-from="' + escape(edge.from) + '" data-edge-to="' + escape(edge.to) + '"><div class="row-body">' + nodeLink(id) + '<div class="node-meta"><code>' + escape(edge.kind) + '</code>' + badge(edge.certainty) + asyncBoundary(edge) + registration(edge) + mockLabel(edge) + operations.map(operation => '<span class="tag">' + escape(operationLabels[operation] || operation) + '</span>').join('') + '</div>' + evidences.map(evidenceRow).join('') + resolutionDetails(edge) + '</div></div>';
    }).join('');
  }
  function testRows(ids) {
    return ids.length ? ids.map(id => '<div class="row test-row" data-test-id="' + escape(id) + '"><div class="row-body">' + nodeLink(id) + evidenceRow((byID.get(id) || {}).evidence) + '</div></div>').join('') : empty('索引未记录此类测试关联；不代表没有测试。');
  }
  function entryTests(data) {
    const record = data.tests || {direct:[],downstream:[]};
    return testNotice() + '<p class="small muted">仅匹配非 mock exercises 目标与接口可达方法；exercises 不参与调用树或 T4 可达计算。没有关联不代表没有测试。</p>' + ['direct','downstream'].map(category => '<div class="test-entry-group" data-test-category="' + category + '"><h3>' + (category === 'direct' ? '直接关联 handled_by 处理方法' : '关联接口下游方法') + '</h3>' + (record[category].length ? record[category].map(item => '<div class="row" data-test-id="' + escape(item.id) + '"><div class="row-body">' + nodeLink(item.id) + badge(item.certainty) + '<div class="small">关联目标：' + item.targets.map(id => '<span data-test-target="' + escape(id) + '">' + nodeLink(id) + badge(item.targetReach[id]) + '</span>').join(' / ') + '</div></div></div>').join('') : empty('未记录此类关联。')) + '</div>').join('');
  }
  function methodTests(id) {
    const record = (derived.methodTests || {})[id] || {real:[],mocked:[]};
    return testNotice() + '<h3>直接非 mock 静态调用</h3>' + testRows(record.real) + '<h3>模拟调用，未真实执行</h3>' + testRows(record.mocked);
  }
  function renderTest(node) {
    const data = testData(node.id);
    main.innerHTML = crumbs('tests','测试关联') + heading('TEST / 静态关联',escape(node.className + '#' + node.methodName),testDisclaimer) + panel('测试声明',evidenceRow(node.evidence)) + panel('目标方法 · 非 mock 与模拟调用分别展示',edgeRows(out(node.id).filter(edge => edge.kind === 'exercises'),'out'),'',false) + panel('相关功能接口（仅非 mock）',['direct','downstream'].map(category => '<h3>' + (category === 'direct' ? '直接关联处理方法' : '关联下游方法') + '</h3>' + (data.entries[category].length ? data.entries[category].map(item => '<div class="doc-link-row" data-test-entry="' + escape(item.id) + '">' + nodeLink(item.id) + badge(item.certainty) + '<div class="small">关联目标：' + item.targets.map(id => nodeLink(id) + badge(item.targetReach[id])).join(' / ') + '</div></div>').join('') : empty('未记录关联接口。'))).join('')) + panel('测试位置关联诊断',relatedDiagnostics(nodeDiagnostics(node.id)),'',false);
  }
  function renderTests() {
    const classes = Array.from(new Set(testNodes.map(node => node.className)));
    const renderClass = name => panel(name,testNodes.filter(node => node.className === name).map(node => '<article class="test-method" data-test-id="' + escape(node.id) + '"><div class="panel-body"><h3>' + nodeLink(node.id,node.methodName) + '</h3>' + evidenceRow(node.evidence) + '</div>' + edgeRows(out(node.id).filter(edge => edge.kind === 'exercises'),'out') + '</article>').join(''),'',false);
    main.innerHTML = heading('DIRECTORY / TESTS','测试关联',testDisclaimer) + testNotice() + '<p class="small muted">按测试类分组；只展示显式 testRoots 的索引事实，不读取未声明测试目录，不将静态关联解释为覆盖率。</p>' + (!testNodes.length ? empty('索引未记录测试节点；可能未指定 --test-root。') : filterDirectory(classes,renderClass,'搜索测试类或测试方法'));
    if (testNodes.length) bindDirectory(classes,renderClass,name => name + ' ' + testNodes.filter(node => node.className === name).map(node => node.methodName).join(' '));
  }
  function renderMethod(node) {
    const ids = nodeDiagnostics(node.id);
    main.innerHTML = crumbs('methods','方法目录') + heading('METHOD / 双向反查','<code>' + escape(node.methodName) + '(' + (node.paramTypes || []).map(escape).join(', ') + ')</code>',node.className) + panel('方法声明','<div class="signature mono">' + escape(node.id) + '</div>' + evidenceRow(node.evidence) + (node.paramTypesResolved === false ? '<div class="notice">参数类型未完全解析，身份采用索引中的保守形式。</div>' : '')) + '<div class="split"><div class="stack">' + panel('入边 · 谁调用 / 处理 / 实现 / 注册此方法',edgeRows(inc(node.id),'in'),'',false) + panel('出边 · 调用 / 注册了什么',edgeRows(out(node.id),'out'),'',false) + '</div><div class="stack">' + panel('哪些接口可达此方法',reachGroups(reverse(node.id))) + panel('被哪些 tests 直接调用',methodTests(node.id)) + '</div></div>' + panel('位置关联诊断 · ' + ids.length,relatedDiagnostics(ids),'',false);
  }
  function renderTable(node) {
    const operations = (derived.tableEntries || {})[node.id] || {};
    const accesses = inc(node.id).filter(edge => edge.kind === 'accesses');
    main.innerHTML = crumbs('tables','数据表') + heading('TABLE / 读写反查','<code>' + escape(node.name) + '</code>','表及关系均来自索引；读、写、unknown 分别使用各自预计算的接口可达分类。') + panel('表定义',evidenceRow(node.evidence) + '<p class="small muted">' + escape(node.id) + '</p>') + '<div class="split"><div class="stack">' + ['read','write','unknown'].map(operation => panel(operationLabels[operation] + ' · 可达接口',reachGroups(operations[operation] || {}),'<span class="tag">' + operation + '</span>')).join('') + '</div><div class="stack">' + panel('直接访问此表的方法',edgeRows(accesses,'in'),'<span class="tag">accesses · ' + accesses.length + '</span>',false) + panel('表总体可达接口',reachGroups(reverse(node.id))) + '</div></div>' + panel('表位置关联诊断',relatedDiagnostics(nodeDiagnostics(node.id)),'',false);
  }
  function methodRows(ids) {
    return ids.length ? ids.map(id => {
      const node = byID.get(id); if (!node) return '';
      const operationTags=node.dataOperation?'<span class="tag">数据操作</span>'+(node.declared===false?'<span class="tag" title="项目中没有这段代码，由框架提供">框架自带</span>':''):'';
      return '<div class="row method-row" data-method-id="' + escape(id) + '"><div class="row-body">' + nodeLink(id) + operationTags + '<div class="small muted">' + escape(node.owner||node.className) + '</div>' + (node.kind==='data_operation'?'<span class="small muted">调用处</span>':'') + evidenceRow(node.evidence) + '</div><div class="row-actions"><span class="tag">' + countBuckets(reverse(id)) + ' 个可达接口</span></div></div>';
    }).join('') : empty('此文件没有进入索引的方法节点。');
  }
  function renderFile(file) {
    const data = fileData(file), text = sources[file];
    const ids = allDiagnostics.filter(i => diagnostics[i].evidence && diagnostics[i].evidence.file === file);
    main.innerHTML = crumbs('files','原始文件') + heading('FILE / 文件反查','<code>' + escape(file.split('/').slice(-1)[0]) + '</code>',file) + panel('文件概览','<p class="mono small">' + escape(file) + '</p><div class="chips"><span class="tag">' + (data.methods || []).length + ' 个索引方法</span><span class="tag">' + countBuckets(data.entries || {}) + ' 个可达接口</span>' + (typeof text === 'string' ? '<span class="tag">' + text.split('\n').length + ' 行完整文本</span>' : '<span class="tag">源码未嵌入</span>') + '</div><div style="margin-top:12px">' + evidenceButton({file,startLine:1,endLine:1},'打开完整源码') + '</div><p class="small muted" style="margin-top:12px">仅显示已进入索引的方法，不声称列举文件内全部源码声明。接口集合使用生成器预计算结果。</p>') + '<div class="split"><div class="stack">' + panel('文件中进入索引的全部方法',methodRows(data.methods || []),'',false) + ((data.tests || []).length ? panel('文件中的测试方法',testRows(data.tests),'',false) : '') + '</div><div class="stack">' + panel('哪些接口可达此文件的方法',reachGroups(data.entries || {})) + '</div></div>' + panel('文件中的诊断',relatedDiagnostics(ids),'',false);
  }
  function filterDirectory(records, render, placeholder) {
    return '<div class="directory-filter"><input id="directory-search" type="search" aria-label="搜索目录" placeholder="' + escape(placeholder) + '"><span id="directory-count" class="directory-count">' + records.length + ' 项</span></div><div id="directory-list">' + records.map(render).join('') + '</div>';
  }
  function bindDirectory(records, render, text) {
    $('#directory-search').addEventListener('input', event => {
      const query = event.target.value.trim().toLowerCase();
      const result = records.filter(item => text(item).toLowerCase().includes(query));
      $('#directory-count').textContent = result.length + ' / ' + records.length + ' 项';
      $('#directory-list').innerHTML = result.length ? result.map(render).join('') : empty('没有匹配项。');
    });
  }
  function renderMethods() {
    const render = node => methodRows([node.id]);
    main.innerHTML = heading('DIRECTORY / METHODS','方法目录','从源码方法或数据操作反查入边、出边与可达接口。') + '<section class="panel">' + filterDirectory(methodNodes,render,'搜索完整类名、方法名、参数类型') + '</section>';
    bindDirectory(methodNodes,render,node => node.id);
  }
  function renderTables() {
    const render = node => '<div class="row table-row" data-table-id="' + escape(node.id) + '"><div class="row-body"><strong>' + nodeLink(node.id) + '</strong>' + evidenceRow(node.evidence) + '</div><div class="row-actions"><span class="tag">' + countBuckets(reverse(node.id)) + ' 个可达接口</span>' + ['read','write','unknown'].map(operation => '<span class="tag">' + escape(operationLabels[operation]) + ' ' + countBuckets(((derived.tableEntries || {})[node.id] || {})[operation] || {}) + '</span>').join('') + '</div></div>';
    main.innerHTML = heading('DIRECTORY / TABLES','数据表目录','按表查看读写接口及直接 accesses 证据；unknown 不会被归入已确定的读或写。') + '<section class="panel">' + filterDirectory(tableNodes,render,'搜索表名') + '</section>';
    bindDirectory(tableNodes,render,node => node.name + ' ' + node.id);
  }
  function fileTree(files) {
    const root = {folders:new Map(),files:[]};
    files.forEach(file => { const parts = file.split('/'); let branch = root; parts.slice(0,-1).forEach(part => { if (!branch.folders.has(part)) branch.folders.set(part,{folders:new Map(),files:[]}); branch = branch.folders.get(part); }); branch.files.push(file); });
    function branchHTML(branch, depth) {
      return Array.from(branch.folders.entries()).map(([name,child]) => '<details class="file-folder"' + (depth < 2 ? ' open' : '') + '><summary><span class="mono">' + escape(name) + '/</span></summary><div>' + branchHTML(child,depth + 1) + '</div></details>').join('') + branch.files.map(file => '<div class="file-item" data-file="' + escape(file) + '"><a class="mono" href="' + route('file',file) + '">' + escape(file.split('/').slice(-1)[0]) + '</a><span class="muted">' + (fileData(file).methods || []).length + ' 方法 · ' + countBuckets(fileData(file).entries || {}) + ' 接口</span></div>').join('');
    }
    return '<div class="file-tree">' + branchHTML(root,0) + '</div>';
  }
  function renderFiles() {
    main.innerHTML = heading('DIRECTORY / FILES','原始文件目录','只浏览证据引用及已嵌入的文件。lombok.config 仅在来源页展示元数据，不提供不可用源码链接。') + '<section class="panel"><div class="directory-filter"><input id="directory-search" type="search" aria-label="搜索文件路径" placeholder="搜索仓库相对文件路径"><span id="directory-count" class="directory-count">' + fileNames.length + ' 个文件</span></div><div id="directory-list">' + fileTree(fileNames) + '</div></section>';
    $('#directory-search').addEventListener('input',event => {
      const query = event.target.value.trim().toLowerCase(), result = fileNames.filter(file => file.toLowerCase().includes(query));
      $('#directory-count').textContent = result.length + ' / ' + fileNames.length + ' 个文件';
      $('#directory-list').innerHTML = result.length ? (query ? result.map(file => '<div class="row"><div class="row-body"><a class="mono small" href="' + route('file',file) + '">' + escape(file) + '</a></div></div>').join('') : fileTree(result)) : empty('没有匹配的文件。');
    });
  }
  function evidenceCheckPanel(){
    const check=payload.evidenceCheck;
    if(!check)return panel('构建时源码边证据核对','<p>当前页面未附核对结果，不作已通过声明。</p>');
    const counts=check.counts||{},codeKinds=new Set(['calls','accesses','handled_by','implemented_by','reads_config','exercises','registers']);
    const rows=Object.entries(counts.byType||{}).map(([kind,value])=>'<tr data-evidence-kind="'+escape(kind)+'"><td><code>'+escape(kind)+'</code></td><td>'+escape(codeKinds.has(kind)?'代码解析':'规则依据（非代码边）')+'</td><td>'+escape(value.total)+'</td><td>'+escape(value.passed)+'</td><td>'+escape(value.failed)+'</td></tr>').join('');
    const failures=check.failures||[],errors=check.errors||[],failureHTML=failures.length||errors.length?failures.map(item=>'<article class="row" data-evidence-failure="'+escape(item.edgeIndex)+'"><div class="row-body"><strong>'+escape(item.type)+' · '+escape(item.code)+'</strong><p>'+escape(item.from)+' → '+escape(item.to)+'</p>'+(item.reasons||[{reason:item.reason,evidence:item.evidence}]).map(reason=>'<p>'+escape(reason.reason)+'</p>'+evidenceRow(reason.evidence)).join('')+'</div></article>').join('')+errors.map((error,i)=>'<article class="row" data-evidence-error="'+i+'"><div class="row-body">'+escape(error)+'</div></article>').join(''):'<p data-evidence-failures="0">失败清单：0 条。</p>';
    return panel('构建时源码边证据核对','<div id="evidence-check" data-passed="'+String(check.passed===true)+'"><p>'+escape(check.passed?'核对通过':'核对未通过')+' · '+escape(check.checkedAt)+' · 索引 '+escape(check.index?.schemaVersion)+' / 分析器 '+escape(check.index?.analyzerVersion)+'</p><p>逐条读取固定版本源码，核对 '+escape(counts.total)+' 条关系、'+escape(counts.references)+' 个引用；通过 '+escape(counts.passed)+'，失败 '+escape(counts.failed)+'。规则依据单独列出，不冒充代码解析关系。核对存在性与局部绑定，不证明自然语言分类语义或运行时行为。</p><table><thead><tr><th>边类型</th><th>来源</th><th>条数</th><th>通过</th><th>失败</th></tr></thead><tbody>'+rows+'</tbody></table>'+failureHTML+'</div>');
  }
  function t47DiagnosticPanel(ids){
    const summary=t47CallSummary(ids.map(i=>diagnostics[i]));if(!summary.total)return '';
    const rows=['main','test'].flatMap(scope=>t47Categories().map(category=>{const count=summary[scope][category];return '<tr data-t47-scope="'+scope+'" data-t47-category="'+category+'" data-total="'+count.total+'" data-filled="'+count.filled+'" data-gaps="'+count.gaps+'"><td>'+(scope==='main'?'主代码':'测试代码')+'</td><td>'+t47CategoryLabel({category})+' <code>'+category+'</code></td><td>'+count.total+'</td><td>'+count.filled+'</td><td>'+count.gaps+'</td></tr>';})).join('');
    const gaps=summary.mainGaps.map(call=>'<article class="row" data-t47-main-gap data-category="'+escape(t47Category(call))+'" data-source-method="'+escape(call.sourceMethod||'')+'"><div class="row-body"><strong class="mono" title="'+escape(call.expression||'')+'">'+escape(t48ExpressionPreview(call.expression||'—'))+'</strong><p>'+escape(t47CategoryLabel(call))+'（'+escape(t47Category(call))+'） · '+escape(call.reason||'未记录原因')+'</p>'+(call.sourceMethod?'<p>来源方法：'+nodeLink(call.sourceMethod)+'</p>':'')+evidenceRow(call.evidence)+'</div></article>').join('');
    return panel('未解析调用分类','<div id="t47-call-summary" data-total="'+summary.total+'" data-filled="'+summary.filled+'"><p>保留 CALL_UNRESOLVED 历史诊断，按调用位置逐条计数；「已补线」仅表示分析器已提供源码关系，不抹掉原诊断。library / wrapper / accessor / query_condition 是链路叶子，不算可能漏线；generated / framework 仅未补线时计入，unknown 一律计入。</p><table><thead><tr><th>源码范围</th><th>类别</th><th>调用数</th><th>已补线</th><th>可能漏线</th></tr></thead><tbody>'+rows+'</tbody></table><h3>非测试仍可能漏线 · '+summary.mainGaps.length+'</h3><div id="t47-main-gaps" data-count="'+summary.mainGaps.length+'">'+(gaps||'<p>当前范围内没有非测试的可能漏线调用。</p>')+'</div></div>');
  }
  function renderDiagnostics(nodeID) {
    const ids = nodeID ? nodeDiagnostics(nodeID) : allDiagnostics;
    const codes = Array.from(new Set(ids.map(i => diagnostics[i].code))).sort();
    const reasons = Array.from(new Set(ids.map(i => diagnostics[i].reason).filter(Boolean))).sort();
    main.innerHTML = heading('DIAGNOSTICS / 可见的分析边界',nodeID ? '节点位置关联诊断' : '全部诊断',nodeID ? nodeID : '按文件、诊断代码与行号合并展示；原始说明保留在详情，索引与调用计数不变。') + evidenceCheckPanel() + t47DiagnosticPanel(ids) + '<div class="notice"><strong>以下保留原始分析诊断；部分调用已有可核对的补线。</strong><br>分类及已补线状态来自索引。未补线的 generated / framework 和 unknown 下游可能还有未显示的关系；诊断不会在页面生成新调用边。</div>' + (nodeID ? '<p>' + nodeLink(nodeID) + '　<a class="small" href="#diagnostics">查看全部诊断 ↗</a></p>' : '') + '<section class="panel"><div class="filters"><label class="field">搜索诊断<input id="diagnostic-search" type="search" placeholder="code、reason、表达式、文件或说明"></label><label class="field">Code<select id="diagnostic-code-filter"><option value="">全部 code</option>' + codes.map(code => '<option>' + escape(code) + '</option>').join('') + '</select></label><label class="field">Reason<select id="diagnostic-reason-filter"><option value="">全部 reason</option>' + reasons.map(reason => '<option>' + escape(reason) + '</option>').join('') + '</select></label><div id="diagnostic-count" class="small muted" role="status">' + t84DiagnosticRows(ids).length + ' 处诊断（原始 '+ids.length+' 条）</div></div><div id="diagnostic-list">' + relatedDiagnostics(ids) + '</div></section>';
    const update = () => {
      const query = $('#diagnostic-search').value.trim().toLowerCase(), code = $('#diagnostic-code-filter').value, reason = $('#diagnostic-reason-filter').value;
      const result = ids.filter(i => { const d = diagnostics[i]; return (!code || d.code === code) && (!reason || d.reason === reason) && (!query || [d.code,d.reason,d.message,d.expression,d.evidence.file].join(' ').toLowerCase().includes(query)); });
      $('#diagnostic-count').textContent = t84DiagnosticRows(result).length + ' / ' + t84DiagnosticRows(ids).length + ' 处诊断（原始 '+result.length+' / '+ids.length+' 条）'; $('#diagnostic-list').innerHTML = relatedDiagnostics(result);
    };
    ['diagnostic-search','diagnostic-code-filter','diagnostic-reason-filter'].forEach(id => $('#' + id).addEventListener(id === 'diagnostic-search' ? 'input' : 'change',update));
  }
  function docLink(section) {
    return '<a data-doc-link="' + escape(section.id) + '" href="' + route('doc',docKey(section)) + '">' + escape(section.title) + '</a>';
  }
  function entryDocuments(id) {
    if (!docStatus) return empty('未载入文档检查结果；文档覆盖情况未知。');
    const sections = docSections.filter(section => section.bindings.some(binding => binding.kind === 'entry' && binding.target === id));
    const uncovered = docStatus.undocumentedEntries.includes(id);
    return (uncovered ? '<p class="notice" data-undocumented="true"><strong>无文档</strong> · 没有有效章节显式绑定此接口。</p>' : '') + sections.map(section => '<div class="doc-link-row" data-entry-doc="' + escape(section.id) + '">' + docBadge(section.status) + docLink(section) + '<code class="small">' + escape(section.file) + ':' + section.startLine + '</code></div>').join('') + '<p class="small muted">仅列出 entry= 明确指向此接口的章节；不会由表或方法绑定反推接口关系。</p>';
  }
  function docDiagnostic(diag) {
    return '<li><code>' + escape(diag.code) + '</code> ' + escape(diag.message) + ' <span class="muted">' + escape(diag.evidence.file) + ':' + diag.evidence.startLine + '</span></li>';
  }
  function changeVersion(value, side, binding) {
    const old = side === 'before';
    const commit = old ? binding.confirmed.commit : docStatus.source.commit;
    const label = (old ? '旧版 A / 确认版本' : '当前 B / 检查版本') + ' · ' + commit;
    // Entry/table/algorithm changes have no own span: expose only evidence already
    // recorded in that side's fingerprint, explicitly labelled (never infer edges).
    const fingerprint = old ? binding.confirmed.fingerprint : binding.current;
    const refs = value && value.evidence ? [value.evidence] : [...fingerprint.methods,...fingerprint.entities].map(item => item.evidence);
    const uniqueRefs = Array.from(new Map(refs.map(ev => [JSON.stringify(ev),ev])).values());
    const links = uniqueRefs.map(ev => '<div class="small mono">' + escape(ev.file) + ':' + ev.startLine + '–' + ev.endLine + ' ' + evidenceButton(ev,old ? '查看旧版 A 源码' : '查看当前 B 源码',commit) + '</div>').join('');
    // Raw checker fields retain hashes, operation deltas, and entry path facts.
    return '<div class="doc-version" data-change-side="' + side + '"><strong class="small">' + escape(label) + '</strong>' + (uniqueRefs.length && !(value && value.evidence) ? '<p class="small muted">该版本指纹记录的源码证据（不新增图关系）</p>' : '') + links + '<pre>' + escape(JSON.stringify(value,null,2)) + '</pre></div>';
  }
  function renderDocBinding(binding) {
    const target = binding.kind === 'entry' ? nodeLink(binding.target) : '<code>' + escape(binding.target) + '</code>';
    const changes = binding.changes.map(change => '<article class="doc-change" data-change-kind="' + escape(change.kind) + '"><h3>' + escape(change.kind) + '</h3>' + (own(change,'before') ? changeVersion(change.before,'before',binding) : '') + (own(change,'after') ? changeVersion(change.after,'after',binding) : '') + (own(change,'operationsAdded') ? '<p>新增操作：<code>' + escape(JSON.stringify(change.operationsAdded)) + '</code></p>' : '') + (own(change,'operationsRemoved') ? '<p>删除操作：<code>' + escape(JSON.stringify(change.operationsRemoved)) + '</code></p>' : '') + '</article>').join('');
    return '<div class="doc-binding" data-doc-binding="' + escape(binding.kind) + '"><div class="doc-link-row"><code>' + escape(binding.kind) + '=</code>' + target + docBadge(binding.status) + '</div>' + (binding.confirmed ? '<p class="small muted">确认人 ' + escape(binding.confirmed.by) + ' · 确认提交 <code>' + escape(binding.confirmed.commit) + '</code></p>' : '') + changes + '</div>';
  }
  function renderDocuments(targetKey) {
    const selected = docByKey.get(targetKey);
    main.innerHTML = heading('DOCUMENTS / 文档检查','文档章节与代码版本','只展示 traqen-docs check 的检查结果；正文为转义的纯文本，不执行 HTML 或 Markdown 链接。') + (!docStatus ? empty('未载入文档检查结果。生成时可选传入 --doc-status。') : '<p class="small muted mono">检查提交 B · ' + escape(docStatus.source.commit) + ' · ' + escape(docStatus.algorithm) + '</p><div class="doc-summary">' + Object.keys(docStates).map(state => docBadge(state) + '<span data-doc-count="' + state + '">' + docStatus.summary[state] + '</span>').join('') + '</div>' + (docStatus.diagnostics.length ? panel('文档全局诊断','<ul>' + docStatus.diagnostics.map(docDiagnostic).join('') + '</ul>') : '') + Array.from(new Set(docSections.map(section => section.file))).sort().map(file => panel(file,docSections.filter(section => section.file === file).map(section => {
      const i = docSections.indexOf(section), isTarget = section === selected;
      return '<details class="doc-section' + (isTarget ? ' doc-target' : '') + '" id="doc-section-' + i + '" data-section-id="' + escape(section.id) + '" data-section-status="' + section.status + '"' + (section.status === 'stale' || isTarget ? ' open' : '') + '><summary>' + docBadge(section.status) + ' <strong>' + escape(section.title) + '</strong> ' + docLink(section) + '<span class="small muted"> · L' + section.startLine + '–' + section.endLine + '</span></summary><div class="doc-section-body"><p class="small mono">id: ' + escape(section.id) + '</p><pre class="doc-body">' + escape(section.body) + '</pre>' + (section.diagnostics.length ? '<ul>' + section.diagnostics.map(docDiagnostic).join('') + '</ul>' : '') + (section.bindings.length ? section.bindings.map(renderDocBinding).join('') : '<p class="muted">此章节没有绑定。</p>') + '</div></details>';
    }).join(''),'',false)).join('') + panel('无文档的接口 · ' + docStatus.undocumentedEntries.length,docStatus.undocumentedEntries.length ? docStatus.undocumentedEntries.map(id => '<div class="doc-link-row" data-undocumented-entry="' + escape(id) + '">' + nodeLink(id) + '</div>').join('') : empty('所有接口均有有效的显式 entry 绑定。')));
    if (selected) requestAnimationFrame(() => $('.doc-target').scrollIntoView({block:'start'}));
  }
  function renderAbout() {
    main.innerHTML = heading('PROVENANCE / 索引与边界','每条关系，都有出处','静态分析索引的离线视图；不加载框架、不执行被分析项目、不请求网络。') + '<section class="panel metadata"><h2>索引来源</h2><dl class="kv-list"><div class="kv"><dt>仓库</dt><dd class="mono">' + escape(source.repo) + '</dd></div><div class="kv"><dt>提交</dt><dd class="mono">' + escape(source.commit) + '</dd></div><div class="kv"><dt>契约版本</dt><dd>' + escape(index.schemaVersion) + '</dd></div><div class="kv"><dt>分析器</dt><dd>' + escape(analyzer.name) + ' / ' + escape(analyzer.version) + '</dd></div></dl><h3 style="margin-top:20px">接口扫描根</h3><ul class="metadata-list">' + (source.scanRoots || []).map(root => '<li><code>' + escape(root) + '</code></li>').join('') + '</ul><details class="group"><summary>类型来源根 / sourceRoots (' + (source.sourceRoots || []).length + ')</summary><ul class="metadata-list">' + (source.sourceRoots || []).map(root => '<li><code>' + escape(root) + '</code></li>').join('') + '</ul></details></section>' + panel('测试来源根 / testRoots','<p class="small muted">只读取这些显式目录内被索引证据引用的 Java 测试文件；不扫描目录。</p><ul class="metadata-list">' + (source.testRoots || []).map(root => '<li><code>' + escape(root) + '</code></li>').join('') + '</ul>' + testNotice()) + panel('lombok.config 溯源 · 仅元数据','<p class="small muted">配置不在嵌入源码中，此处只展示索引记录的仓库相对路径及 SHA-256，不提供源码打开按钮。</p>' + ((source.lombokConfigs || []).length ? source.lombokConfigs.map(config => '<div class="lombok-record" data-lombok-config="' + escape(config.file) + '"><strong class="mono">' + escape(config.file) + '</strong><code>sha256 ' + escape(config.sha256) + '</code></div>').join('') : '<p class="small muted">索引未记录已读取的 Lombok 配置。</p>')) + panel('可达性与操作确定性',legend() + '<p class="small">界面不重算可达性，只展示 payload.derived。生成器沿 handled_by、calls、implemented_by、registers、accesses 遍历；exercises / path_rule / job_rule 不参与。registers 表示注册回调，不代表同步、立即或保证执行；trigger 只来自显式规则。对每个节点保留最强现有路径，三类互斥：</p><ul class="small"><li><strong>certain</strong>：存在全 certain 路径。</li><li><strong>ambiguous</strong>：不存在全 certain 路径，但存在只含 certain / ambiguous 且至少一条 ambiguous 的路径。</li><li><strong>unresolved</strong>：只能经显式 unresolved 边到达。</li></ul><p class="small">read / write / unknown 的 operationReach 独立按到 accesses 来源节点的路径，加该 accesses 边的 certainty 计算。表总体 reach 不会替代某项操作的 certainty。</p><p class="small">async: true 的 calls 边仅显示异步标签，不改变确定性；异步边界；可能切换线程，不保证事务和异常随调用方同步传播。path_rule / job_rule 仅为规则依据，不推导调用或执行计划。诊断只按证据区间重叠关联节点，不会推导新边。未解析调用的下游可能仍有未显示关系；未追到表不等于没有表。certain 表示当前静态关系有确定依据，不证明运行时执行、分支选择或事务提交。</p>');
  }
  function renderMissing(id) { main.innerHTML = heading('NOT FOUND / 索引中不存在','未找到此项',id || '未知路由') + '<p><a href="#entries">返回功能接口</a></p>'; }
  function renderRoute() {
    const fragment = location.hash.slice(1), slash = fragment.indexOf('/');
    let page = (slash < 0 ? fragment : fragment.slice(0,slash)) || 'entries';
    let id;
    try { id = slash < 0 ? null : decodeURIComponent(fragment.slice(slash + 1)); } catch (_) { renderMissing(fragment); return; }
    const node = id ? byID.get(id) : null;
    $$('#navigation a').forEach(link => link.classList.toggle('active',link.dataset.nav === ({entry:'entries',method:'methods',test:'tests',table:'tables',file:'files',doc:'docs',rule:'about'})[page] || link.dataset.nav === page));
    main.dataset.page = page; if (id != null) main.dataset.routeId = id; else delete main.dataset.routeId;
    if (page === 'entries') renderHome();
    else if (page === 'entry' && node && node.kind === 'entrypoint') renderEntry(node);
    else if (page === 'method' && node && ['symbol','data_operation'].includes(node.kind)) renderMethod(node);
    else if (page === 'table' && node && node.kind === 'table') renderTable(node);
    else if (page === 'file' && fileNames.includes(id)) renderFile(id);
    else if (page === 'rule' && node && node.kind === 'rule') main.innerHTML = crumbs('about','索引与边界') + heading('ENTRY RULE / 依据','<code>' + escape(node.id) + '</code>','规则为人工声明、片段机械校验的索引事实，不参与调用可达性。') + panel('规则与全部依据',renderRule(node),'',false) + panel('关联接口 / 原始规则边',edgeRows(inc(node.id),'in'),'',false) + panel('位置关联诊断',relatedDiagnostics(nodeDiagnostics(node.id)),'',false);
    else if (page === 'test' && node && node.kind === 'test') renderTest(node);
    else if (page === 'tests') renderTests();
    else if (page === 'methods') renderMethods();
    else if (page === 'tables') renderTables();
    else if (page === 'files') renderFiles();
    else if (page === 'docs' && id == null) renderDocuments();
    else if (page === 'doc' && docByKey.has(id)) renderDocuments(id);
    else if (page === 'diagnostics') renderDiagnostics(id);
    else if (page === 'about') renderAbout();
    else renderMissing(id || page);
    document.title = 'Traqen · ' + (node ? nodeName(node) : ({entries:'功能接口',methods:'方法目录',tests:'测试关联',tables:'数据表',files:'原始文件',docs:'文档',doc:'文档章节',diagnostics:'诊断',about:'索引与边界'})[page] || page);
    window.scrollTo(0,0);
  }

  let lastSourceTrigger = null, currentSourceFile = null;
  function openSource(file,start,end,trigger,commit = index.source.commit) {
    lastSourceTrigger = trigger || document.activeElement;
    const panelElement = $('#source-panel'), code = $('#source-code');
    panelElement.hidden = false; document.body.classList.add('source-open');
    const texts = versionSources(commit), versionKey = commit + '\u0000' + file;
    $('#source-title').textContent = file + ' · ' + (commit === index.source.commit ? '当前 B' : '旧版 A') + ' · ' + commit;
    $('#source-file-link').href = route('file',file);
    $('#source-file-link').hidden = commit !== index.source.commit;
    if (!own(texts,file)) { code.innerHTML = '<span class="source-empty">此文件未嵌入，无法打开源码。请查看索引元数据或重新生成。</span>'; $('#source-range').textContent = '源码不可用'; currentSourceFile = null; return; }
    const lines = String(texts[file]).split('\n');
    start = Math.max(1,Math.min(lines.length,Number(start) || 1));
    end = Math.max(start,Math.min(lines.length,Number(end) || start));
    if (currentSourceFile !== versionKey) {
      code.textContent = '';
      const fragment = document.createDocumentFragment();
      lines.forEach((line,i) => { const span = document.createElement('span'); span.className = 'source-line'; span.id = 'source-line-' + (i + 1); span.dataset.line = i + 1; span.textContent = line; fragment.append(span); if (i < lines.length - 1) fragment.append(document.createTextNode('\n')); });
      code.append(fragment); currentSourceFile = versionKey;
    }
    $$('.source-line.highlight',code).forEach(line => { line.classList.remove('highlight'); line.removeAttribute('aria-current'); });
    for (let line = start; line <= end; line++) { const target = $('#source-line-' + line,code); target.classList.add('highlight'); target.setAttribute('aria-current','true'); }
    code.dataset.file = file; code.dataset.commit = commit; code.dataset.start = start; code.dataset.end = end;
    $('#source-range').textContent = '高亮 L' + start + (end !== start ? '–' + end : '') + ' / 共 ' + lines.length + ' 行';
    requestAnimationFrame(() => { const target = $('#source-line-' + start,code); code.scrollTop = Math.max(0,target.offsetTop - code.clientHeight / 3); code.scrollLeft = 0; code.focus({preventScroll:true}); });
  }
  function closeSource() { $('#source-panel').hidden = true; document.body.classList.remove('source-open'); if (lastSourceTrigger && lastSourceTrigger.isConnected) lastSourceTrigger.focus({preventScroll:true}); }
  document.addEventListener('click',event => {
    const sourceButton = event.target.closest('[data-source]');
    if (sourceButton) { event.preventDefault(); event.stopPropagation(); openSource(sourceButton.dataset.source,sourceButton.dataset.start,sourceButton.dataset.end,sourceButton,sourceButton.dataset.sourceCommit); return; }
    const jumpButton = event.target.closest('[data-jump-first]');
    if (jumpButton) { event.preventDefault(); jumpToFirst(jumpButton.dataset.jumpFirst); return; }
    const nodeAnchor = event.target.closest('a[data-node-link]');
    if (nodeAnchor && event.button === 0 && !event.metaKey && !event.ctrlKey && !event.shiftKey && !event.altKey) {
      const node = byID.get(nodeAnchor.dataset.nodeLink), evidence = node && nodeEvidence(node);
      if (evidence && own(sources,evidence.file)) openSource(evidence.file,evidence.startLine,evidence.endLine,nodeAnchor);
      // Keep the anchor's normal hash navigation: source and reverse view are both available.
    }
  });
  $('#source-close').addEventListener('click',closeSource);
  $('#source-file-link').addEventListener('click',closeSource);
  document.addEventListener('keydown',event => { if (event.key === 'Escape' && !$('#source-panel').hidden) { event.preventDefault(); closeSource(); } });
  window.addEventListener('hashchange',renderRoute);
  renderRoute();
})();
</script>
</body>
</html>
'''


def _t10_template():
    """Add L/B/C views without changing the base template selected for old payloads."""
    template = TEMPLATE.replace("broken:'绑定失效',", "broken:'绑定失效',needs_rebaseline:'需要分析器基线',")
    template = template.replace('</style>', '''
.doc-needs_rebaseline{color:#245792;background:#edf4ff;border-style:dashed}
.doc-baseline-required{border-left:4px solid #245792;background:#edf4ff;padding:12px;white-space:pre-wrap;overflow-wrap:anywhere}
.doc-analyzer-scope{border:1px dashed #69869f;background:#f5f9fc;padding:12px;margin:12px 0;border-radius:6px}
.doc-analyzer-scope>h3{font-size:14px;color:#315772}
</style>''')
    start = template.index('  function changeVersion(')
    end = template.index('  function renderDocuments(', start)
    template = template[:start] + r'''  function changeVersion(value, side, binding, scope = false) {
    const old = side === 'before';
    const baseline = binding.baseline;
    const record = scope ? (old ? binding.confirmed : baseline) : (old ? (baseline || binding.confirmed) : null);
    const commit = record ? record.commit : docStatus.source.commit;
    const version = scope ? (old ? 'L / 确认版本' : 'B / 基线版本') : (old ? (baseline ? 'B / 基线版本' : 'L / 确认版本') : 'C / 检查版本');
    const fingerprint = record ? record.fingerprint : binding.current;
    const refs = value && value.evidence ? [value.evidence] : fingerprint ? [...fingerprint.methods,...fingerprint.entities].map(item => item.evidence) : [];
    const uniqueRefs = Array.from(new Map(refs.map(ev => [JSON.stringify(ev),ev])).values());
    const links = uniqueRefs.map(ev => '<div class="small mono">' + escape(ev.file) + ':' + ev.startLine + '–' + ev.endLine + ' ' + evidenceButton(ev,'查看 ' + version + ' 源码',commit) + '</div>').join('');
    return '<div class="doc-version" data-change-side="' + side + '" data-change-version="' + version[0] + '"><strong class="small">' + escape(version + ' · ' + commit) + '</strong>' + (uniqueRefs.length && !(value && value.evidence) ? '<p class="small muted">该版本指纹记录的源码证据（不新增图关系）</p>' : '') + links + '<pre>' + escape(JSON.stringify(value,null,2)) + '</pre></div>';
  }
  function renderDocChanges(changes, binding, scope = false) {
    return changes.map(change => '<article class="doc-change" data-change-kind="' + escape(change.kind) + '"><h3>' + escape(change.kind) + '</h3>' + (own(change,'before') ? changeVersion(change.before,'before',binding,scope) : '') + (own(change,'after') ? changeVersion(change.after,'after',binding,scope) : '') + (own(change,'operationsAdded') ? '<p>新增操作：<code>' + escape(JSON.stringify(change.operationsAdded)) + '</code></p>' : '') + (own(change,'operationsRemoved') ? '<p>删除操作：<code>' + escape(JSON.stringify(change.operationsRemoved)) + '</code></p>' : '') + '</article>').join('');
  }
  function renderDocBinding(binding) {
    const target = binding.kind === 'entry' ? nodeLink(binding.target) : '<code>' + escape(binding.target) + '</code>';
    const confirmed = binding.confirmed;
    const identity = confirmed ? (confirmed.analyzer ? confirmed.analyzer.name + ' / ' + confirmed.analyzer.version + ' · 索引 ' + confirmed.schemaVersion : '未知（历史确认未声明分析器及索引版本）') : '';
    const confirmation = confirmed ? '<p class="small muted">确认人 ' + escape(confirmed.by) + ' · 确认提交 <code>' + escape(confirmed.commit) + '</code> · ' + escape(identity) + '</p>' : '';
    const required = binding.status === 'needs_rebaseline' ? '<div class="doc-baseline-required" data-needs-rebaseline="true" role="note"><strong>需要分析器基线，尚不能判定代码是否过期</strong><p>' + escape(binding.message) + '</p><code>--baseline-index ' + escape(binding.requiredBaselineCommit) + '=&lt;index&gt;</code></div>' : '';
    const baseline = binding.baseline;
    const scope = baseline ? '<section class="doc-analyzer-scope" data-analyzer-scope="true"><h3>分析器升级导致的范围变化（不计为过期）</h3><p class="small muted">L → B · 同一历史提交 <code>' + escape(baseline.commit) + '</code> · 基线分析器 ' + escape(baseline.analyzer.name + ' / ' + baseline.analyzer.version) + ' · 索引 ' + escape(baseline.schemaVersion) + '</p>' + (baseline.fingerprint === null ? '<p>基线目标不存在：按空指纹比较；保留 baseline.fingerprint=null。</p>' : '') + (binding.analyzerScopeChanges.length ? renderDocChanges(binding.analyzerScopeChanges,binding,true) : '<p class="small muted">分析范围没有变化。</p>') + '</section>' : '';
    const codeChanges = binding.changes.length ? '<section data-code-changes="true"><h3>代码变化（' + (baseline ? 'B → C' : 'L → C') + '）</h3>' + renderDocChanges(binding.changes,binding) + '</section>' : '';
    return '<div class="doc-binding" data-doc-binding="' + escape(binding.kind) + '"><div class="doc-link-row"><code>' + escape(binding.kind) + '=</code>' + target + docBadge(binding.status) + '</div>' + confirmation + required + scope + codeChanges + '</div>';
  }
''' + template[end:]
    template = template.replace("section.status === 'stale' || isTarget", "section.status === 'stale' || section.status === 'needs_rebaseline' || isTarget")
    template = template.replace("docStatus.summary[state] +", "(docStatus.summary[state] || 0) +")
    template = template.replace('检查提交 B · ', '检查提交 C · ')
    template = template.replace("? '当前 B' : '旧版 A'", "? '当前 C / 检查版本' : '旧版 / 确认或基线版本'")
    return template


# Pure aggregation is shared by both historical diagnostics and the kit adapter.
TEMPLATE = TEMPLATE.replace('  function t47DiagnosticPanel(', UNRESOLVED_CALLS_JS + DIAGNOSTIC_EXPLANATIONS_JS + '\n  function t47DiagnosticPanel(', 1)
T10_TEMPLATE = _t10_template()

# Keep historical templates unchanged; new payloads opt into the T13 shell.
if __package__:
    from .workbench_ui import workbench_template
    from .graph_ui import GRAPH_CSS, GRAPH_JS
else:
    from workbench_ui import workbench_template
    from graph_ui import GRAPH_CSS, GRAPH_JS

if __package__:
    from .linked_ui import linked_template
    from .kit_ui import kit_template
    from .kit_layout import KIT_LAYOUT_JS
else:
    from linked_ui import linked_template
    from kit_ui import kit_template
    from kit_layout import KIT_LAYOUT_JS

WORKBENCH_TEMPLATE = workbench_template(TEMPLATE, GRAPH_CSS, GRAPH_JS)
WORKBENCH_T10_TEMPLATE = workbench_template(T10_TEMPLATE, GRAPH_CSS, GRAPH_JS)

# T17 is opt-in so historical viewers and their offline VM contracts stay intact.
LINKED_TEMPLATE = kit_template(linked_template(WORKBENCH_TEMPLATE), KIT_LAYOUT_JS)
LINKED_T10_TEMPLATE = kit_template(linked_template(WORKBENCH_T10_TEMPLATE), KIT_LAYOUT_JS)
# Historical pages receive the same explanation helper; linked pages already
# carry it inside CONTENT_DETAIL_JS. Keep the kit adapter intact, not duplicated.
if LINKED_TEMPLATE.count(DIAGNOSTIC_EXPLANATIONS_JS) > 1:
    LINKED_TEMPLATE = LINKED_TEMPLATE.replace(DIAGNOSTIC_EXPLANATIONS_JS, '', 1)
if LINKED_T10_TEMPLATE.count(DIAGNOSTIC_EXPLANATIONS_JS) > 1:
    LINKED_T10_TEMPLATE = LINKED_T10_TEMPLATE.replace(DIAGNOSTIC_EXPLANATIONS_JS, '', 1)
