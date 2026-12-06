"""T23 detail frame chrome, deliberately independent of the parallel tree UI."""
DETAIL_CSS = r'''
:root{--paper:#f6f5f1;--nav:#264653;--ink:#264653;--line:#e6e3da}
body{background:#f6f5f1;font-family:Inter,-apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif}
code,pre,.t22-stat-name,.t20-node text{font-family:"JetBrains Mono",ui-monospace,SFMono-Regular,Consolas,monospace}
.workbench-bar{background:#264653}.workbench-nav>a.active{color:#fff;border-bottom-color:#e9c46a}.workbench-brand span{color:#e9c46a}
.workspace #main{max-width:none;margin:0;padding-left:0;padding-right:0}
.workspace #main:has(>.t17-map){padding-top:0}
.t17-map{height:clamp(600px,76vh,940px);width:100%;box-sizing:border-box;display:flex;flex-direction:column;border:0;border-radius:0;background:#fff;box-shadow:0 0 0 1px #e6e3da;overflow:hidden}
.t17-map .t17-map-scroll{height:auto;min-height:0;max-height:none;flex:1;overflow:auto;background:#fff}
.t17-stats.t22-stat-cards{display:grid;grid-template-columns:minmax(0,1fr) auto minmax(0,1fr);align-items:center;gap:16px;padding:14px 16px;min-height:66px;border-bottom:1px solid #e6e3da;background:#fff}
.t22-stat-card{display:flex;align-items:center;gap:10px;background:transparent;border:0;border-radius:0;padding:0;min-width:0;box-shadow:none}
.t22-stat-up{justify-content:flex-end}.t22-stat-down{justify-content:flex-start}
.t22-stat-card h2{margin:0;display:flex;align-items:center;gap:5px;white-space:nowrap;font-size:11px;color:#264653;line-height:1.5}
.t22-stat-card h2>strong{font-size:12px}.t22-stat-card h2 i{width:7px;height:7px;border-radius:50%;background:var(--tq-up);display:inline-block}.t22-stat-down h2 i{background:var(--tq-down)}
.t22-stat-types{display:flex;gap:4px 8px;flex-wrap:wrap;align-items:center}.t22-stat-up .t22-stat-types{justify-content:flex-end}
.t22-stat-types .t22-stat-type{border:0;background:none;color:#60716f;padding:0;font-size:10px;line-height:1.7;white-space:nowrap}.t22-stat-type strong{font-weight:600;color:#264653}
.t22-stat-selected{display:block;max-width:300px;background:#e9c46a;border:2px solid #264653;border-radius:20px;padding:7px 16px;box-shadow:none;order:0;color:#264653}
.t22-stat-name{font-size:13px;line-height:1.4;display:block;overflow-wrap:anywhere;font-weight:700}.t22-stat-empty{color:#84918c!important}
.t23-map-footer{display:flex;flex-wrap:wrap;align-items:center;gap:9px 14px;flex-shrink:0;padding:10px 14px;border-top:1px solid #e6e3da;color:#657773;font-size:10px;background:#fff}
.t23-key{display:inline-flex;align-items:center;gap:5px;white-space:nowrap}.t23-key>i{display:inline-block;width:19px;border-top:2px solid var(--key)}.t23-key.weak>i{border-top:1px dashed var(--tq-weak)}.t23-key svg{width:16px;height:16px}
.t23-map-footer .t23-hint{margin-left:auto;font-size:10px}.t23-map-footer button{padding:4px 10px;font-size:11px;background:white;color:#264653;border:1px solid #e6e3da;border-radius:5px}
#t19-scoped{padding:14px 16px 28px}.t23-detail-cards{display:grid;grid-template-columns:minmax(0,1.25fr) minmax(0,1fr);gap:14px;margin-bottom:14px}
.t23-detail-cards>section{min-width:0;margin:0;background:#fff;border:0;border-radius:9px;padding:16px;box-shadow:0 0 0 1px #e6e3da}
.t23-detail-cards h2{font-size:12px;line-height:1.7;margin:0 0 10px;overflow-wrap:anywhere}.t23-detail-cards h2 code{font-size:11px}
.t17-path{max-height:210px;font-size:11px;margin:0}.t17-path ol{padding-left:18px;margin:8px 0}.t17-path li{margin-bottom:7px}.t17-path code{font-size:10px}
.t23-detail-cards .t17-cards{display:flex;flex-wrap:wrap;overflow:visible;margin:0;gap:7px}.t23-detail-cards .t17-cards button{flex:none;min-width:0;border:0;border-radius:18px;padding:6px 10px;background:var(--chip-bg);color:#264653;text-align:center;box-shadow:none}.t23-detail-cards .t17-cards strong{font-size:12px}.t23-detail-cards .t17-cards span{font-size:11px}
.t23-detail-cards .t23-card-actions{margin-top:12px;display:flex;gap:8px}.t23-card-actions button{font-size:11px;padding:4px 8px;background:white;border:1px solid #e6e3da;border-radius:4px}
.tq-detail [data-t47-unresolved-calls] td{white-space:normal;overflow-wrap:anywhere}.t59-diagnostic-explanation{font-size:14px;line-height:1.7;overflow-wrap:anywhere}.t59-diagnostic-code{font-size:11px;margin:4px 0 8px}.diagnostic-expression,.t59-diagnostic-source,.t59-diagnostic-raw pre{white-space:pre-wrap;overflow-wrap:anywhere;word-break:break-word}.t59-diagnostic-unconfirmed{margin:10px 0;padding:8px 10px;border-left:3px solid #d8b660;background:#fffaf0;font-size:12px;line-height:1.7}.t59-diagnostic-confirmed{margin:10px 0;font-size:12px;line-height:1.8}.t59-diagnostic-confirmed ul{padding-left:20px}.t59-diagnostic-raw{font-size:11px;margin-top:8px}.t59-diagnostic-raw summary{cursor:pointer}
.t17-fold{border:0;box-shadow:0 0 0 1px #e6e3da;margin:9px 0}.t23-provenance{padding:16px;margin:14px;background:#fff;box-shadow:0 0 0 1px #e6e3da;border-radius:8px;overflow-wrap:anywhere}.t23-provenance h2{font-size:16px}.t23-provenance p{font-size:12px}
@media(max-width:1000px){.workspace #main{padding-left:0;padding-right:0}.t17-stats.t22-stat-cards{gap:8px;padding:10px}.t22-stat-card{gap:6px}.t22-stat-selected{max-width:240px;padding:6px 10px}.t22-stat-name{font-size:12px}}
@media(max-width:720px){.t17-stats.t22-stat-cards{grid-template-columns:minmax(0,1fr) auto minmax(0,1fr);gap:5px;padding:9px 7px;align-items:center}.t22-stat-card{display:flex;flex-direction:column;gap:3px;padding:0}.t22-stat-up{align-items:flex-end}.t22-stat-down{align-items:flex-start}.t22-stat-types{gap:2px 5px}.t22-stat-selected{display:block;max-width:135px;padding:7px 8px;border-radius:15px;order:0}.t22-stat-name{font-size:11px}.t22-stat-card h2{font-size:10px;gap:3px}.t22-stat-types .t22-stat-type{font-size:9px;white-space:normal}.t23-map-footer{gap:8px;padding:9px 8px;font-size:9px}.t23-map-footer .t23-hint{margin-left:0}.t23-detail-cards{grid-template-columns:minmax(0,1fr);gap:12px}#t19-scoped{padding:12px 8px 24px}.t23-detail-cards>section{padding:12px}}
'''

DETAIL_JS = r'''
  function t23HandIcon(color) {return '<svg viewBox="0 0 16 16" aria-hidden="true"><path d="M5.8 8V3.5c0-1.3 1.8-1.3 1.8 0v3-4c0-1.3 1.8-1.3 1.8 0v4-3c0-1.2 1.8-1.2 1.8 0v3.7-2.1c0-1.2 1.8-1.2 1.8 0v4.8c0 2.9-1.9 4.5-4.5 4.5-1.8 0-2.7-.9-3.7-2.2L2.5 9.3c-.8-1.1.5-2.3 1.4-1.4l1.9 1.8Z" fill="'+color+'" stroke="#264653" stroke-width=".9" stroke-linejoin="round"/></svg>';}
  function t23Footer(){return '<footer class="t23-map-footer">'+[['var(--tq-up)','上游路径'],['var(--tq-down)','下游路径'],['var(--tq-write)','写入'],['var(--tq-read)','读取']].map(([c,t])=>'<span class="t23-key" style="--key:'+c+'"><i></i>'+t+'</span>').join('')+'<span class="t23-key weak" title="虚线 = AI 生成的关系，颜色表示方向；点线 = 代码无法确定具体实现"><i></i>AI 生成</span><span class="t23-key">'+t23HandIcon('#e63946')+'当前查看</span><span class="t23-key">'+t23HandIcon('#f2c94c')+'上一次查看</span><span class="t23-hint">单击选中 · 双击以它为中心</span><button type="button" data-t20-control data-t20-fit>适应窗口</button></footer>';}
  function t23Provenance(){return '<section class="t23-provenance"><h2>来源与边界</h2>'+(payload.deployment?'<p>页面提交：'+escape(payload.deployment.shortCommit)+' · 生成时间：'+escape(payload.deployment.generatedAt)+(payload.deployment.worktreeDirty?' · 含未提交更改':'')+'</p>':'')+'<p>语料仓库：'+escape(source.repo)+' · 提交：'+escape(source.commit)+'</p><p>契约 '+escape(index.schemaVersion)+' · 分析器 '+escape(analyzer.name)+' '+escape(analyzer.version)+'</p><p>只展示索引与预计算事实；静态可达不等于运行时执行。'+(payload.privacy?.mode==='plugin'?'仅配置取值（含配置键的代码默认值）隐藏；诊断说明、调用表达式、Java 源码与方法签名正常展示。':'配置定义文件原样完整展示（含取值），分享前请复核敏感信息。')+'</p><a href="#about">完整来源与边界 ↗</a></section>';}
'''
