// BEGIN GENERATED T76 SHARED VIEW
/* Shared T76 view. Source of truth for 8317 and the generated DSH client prelude. */
(function(root){
'use strict';
const zh={title:'分析进度',source:'来源',missingAudit:'旧记录未逐次保存原始响应；仅显示已保留的安全诊断，不补造内容。',overview:'总览',current:'当前分析',history:'分析记录',result:'单次结果统计',analyzed:'已分析',latest:'最新提交',analyzer:'分析器',automatic:'自动',manual:'手动',auto:'自动增量更新',incremental:'增量分析',full:'全量重新分析',close:'关闭分析进度',scale:'代码规模',features:'功能树',recent:'最近一次分析',usage:'模型用量（累计）',files:'文件',classes:'类',methods:'方法',http:'HTTP 接口',tables:'表',tests:'测试',verified:'已核对',total:'总数',own:'本节点',descendant:'下级',unassigned:'未归类入口',pending:'待更新',noHistory:'暂无记录（从本版本开始记录）',noRunning:'当前没有分析在运行',unknown:'解析后确定',reason:'查看原因',next:'下次增量预估',initial:'首轮最多',upper:'总上界（含补救）',calls:'模型调用',tokens:'tokens',input:'输入',output:'输出',failedUsage:'失败消耗',duration:'耗时',startEnd:'起止时间',status:'状态',stage:'阶段',elapsed:'已用',eta:'预计剩余',stop:'停止',task:'模型任务',kind:'类型',entries:'入口 / 功能数',notes:'说明',changedFiles:'变化 Java 文件',affectedMethods:'内容变化方法',newEntries:'新增入口',parent:'上级合并评估',concurrency:'并发',failures:'失败',retries:'重试',circuit:'同类失败连续 2 次停止后续付费任务；每项实际尝试最多 2 次',allKinds:'全部类型',allOutcomes:'全部结果',start:'开始时间',project:'项目',trigger:'触发',commit:'提交',details:'详情',code:'代码变化（不用模型）',tree:'功能树变化（模型）',compare:'前后对比',before:'之前',after:'之后',updated:'功能更新',assigned:'新入口归类',nodeDelta:'节点增 / 减',edgeDelta:'边增 / 减',noResult:'尚无可查看的运行结果',perCall:'查看每次调用',retry:'只重试失败的组',retryHint:'只对当前提交的当前失败任务开放；仍须经过原有确认',codePath:'代码图计算路径',noModel:'本次不调用模型',allCached:'本次不调用模型（全部命中缓存）',partialHint:'已核对批次保持发布；取消不会回滚',netOnly:'旧记录仅有净变化，增减明细未知',readOnly:'只读状态快照 · 操作不执行分析',error:'运行记录读取失败；未使用空记录掩盖错误',loadingEstimate:'预估尚未读取；请使用已有确认预览',historyNote:'最近 200 条；累计用量仅统计本版本保存的记录',success:'成功',failed:'失败',partial:'部分成功',cancelled:'已取消',ready:'成功',running:'进行中',queued:'排队',done:'完成',passed:'通过',cached:'命中缓存',calling:'调用中',verifying:'核对中',repairing:'修复中',retrying:'退避重试',stopped:'已停止',complete:'完成',interrupted:'已中断',fullKind:'全量',incrementalKind:'增量',generationKind:'功能树生成',reanalyzeKind:'重新分析',retryKind:'只重试失败组'};
const en={title:'Analysis progress',source:'Source',missingAudit:'Legacy responses were not archived per call; only retained safe diagnostics are available.',overview:'Overview',current:'Current analysis',history:'Run history',result:'Run result',analyzed:'Analyzed',latest:'Latest commit',analyzer:'Analyzer',automatic:'Automatic',manual:'Manual',auto:'Automatic incremental update',incremental:'Incremental analysis',full:'Full reanalysis',close:'Close progress',scale:'Code scale',features:'Feature tree',recent:'Latest analysis',usage:'Model usage (recorded)',files:'Files',classes:'Classes',methods:'Methods',http:'HTTP endpoints',tables:'Tables',tests:'Tests',verified:'Verified',total:'Total',own:'Own',descendant:'Descendants',unassigned:'Unassigned entries',pending:'Pending',noHistory:'No records (recording starts with this version)',noRunning:'No analysis is running',unknown:'Determined after parsing',reason:'View reason',next:'Next incremental estimate',initial:'Initial calls up to',upper:'Upper bound (including remedies)',calls:'Model calls',tokens:'tokens',input:'Input',output:'Output',failedUsage:'Failed-call tokens',duration:'Duration',startEnd:'Start / end',status:'Status',stage:'Stage',elapsed:'Elapsed',eta:'Estimated remaining',stop:'Stop',task:'Model task',kind:'Type',entries:'Entries / features',notes:'Notes',changedFiles:'Changed Java files',affectedMethods:'Content-changed methods',newEntries:'New entries',parent:'Batched parent review',concurrency:'Concurrency',failures:'Failures',retries:'Retries',circuit:'Stop further paid tasks after two consecutive same-category failures; at most two actual attempts per item',allKinds:'All types',allOutcomes:'All outcomes',start:'Started',project:'Project',trigger:'Trigger',commit:'Commit',details:'Details',code:'Code changes (no model)',tree:'Feature changes (model)',compare:'Before / after',before:'Before',after:'After',updated:'Features updated',assigned:'New entries assigned',nodeDelta:'Nodes added / removed',edgeDelta:'Edges added / removed',noResult:'No run result available',perCall:'View each call',retry:'Retry failed groups only',retryHint:'Only the current failed run at the current commit; the existing confirmation is required',codePath:'Code computation path',noModel:'No model call this run',allCached:'No model call this run (all groups cached)',partialHint:'Verified batches remain published; cancellation never rolls them back',netOnly:'Legacy record has net deltas only',readOnly:'Read-only status snapshot; actions never analyze',error:'Cannot read history; errors are not hidden as empty history',loadingEstimate:'Estimate not loaded; use the existing confirmation preview',historyNote:'Latest 200 runs; totals include only records saved by this version',success:'Success',failed:'Failed',partial:'Partial success',cancelled:'Cancelled',ready:'Success',running:'Running',queued:'Queued',done:'Done',passed:'Passed',cached:'Cached',calling:'Calling',verifying:'Verifying',repairing:'Repairing',retrying:'Backing off',stopped:'Stopped',complete:'Complete',interrupted:'Interrupted',fullKind:'Full',incrementalKind:'Incremental',generationKind:'Feature tree',reanalyzeKind:'Reanalyze',retryKind:'Failed groups only'};
zh.sinceVersion='自本版本起';en.sinceVersion='Since this version';
const canClose=e=>e.key==='Escape'&&!e.isComposing&&!e.target?.closest?.('input,textarea,select,[contenteditable]:not([contenteditable="false"]),[role="textbox"]');
const kinds={'full':'fullKind','incremental':'incrementalKind','feature-generation':'generationKind','reanalyze':'reanalyzeKind','retry-failed':'retryKind'};
const stages={'parse-registration':['解析登记','Parse / register'],'symbol-linking':['符号关联','Symbol linking'],'entry-data':['接口与数据操作','Endpoints / data'],coverage:['覆盖计算','Coverage'],evidence:['证据核对','Evidence verification'],page:['页面生成','Page generation'],features:['功能树更新','Feature updates']};
const n=v=>Number.isFinite(v)?v.toLocaleString('en-US'):'—';
const duration=v=>!Number.isFinite(v)?'—':v<1000?`${Math.max(0,Math.round(v))} ms`:v<60000?`${(v/1000).toFixed(1)}s`:`${Math.floor(v/60000)}m ${Math.floor(v%60000/1000)}s`;
const stamp=v=>Number.isFinite(v)?new Date(v).toLocaleString():'—';
const sum=(rows,key)=>rows.reduce((s,r)=>s+(Number.isFinite(key(r))?key(r):0),0);
const css=`
.ap-page{--ap-bg:rgb(from var(--dsw-specific-menu,#f4f5f7) r g b / 1);--ap-card:rgb(from var(--dsw-specific-menu,#fff) r g b / 1);--ap-line:var(--dsw-alias-border-l2,#dce1e7);--ap-text:var(--dsw-alias-label-primary,#1f2937);--ap-muted:var(--dsw-alias-label-secondary,#596477);--ap-blue:var(--dsw-alias-label-link,#1d4ed8);box-sizing:border-box;color:var(--ap-text);background:var(--ap-bg);font:14px/1.55 system-ui,'PingFang SC',sans-serif;padding:24px;min-width:0;font-variant-numeric:tabular-nums}
.ap-page *{box-sizing:border-box}.ap-page [hidden]{display:none!important}.ap-page h1,.ap-page h2,.ap-page h3,.ap-page p{margin:0}.ap-page h1{font-size:21px}.ap-page h2{font-size:17px}.ap-page h3{font-size:14px}.ap-header,.ap-actions,.ap-row{display:flex;align-items:center;flex-wrap:wrap;gap:12px}.ap-header{justify-content:space-between;align-items:flex-start}.ap-muted{color:var(--ap-muted)}.ap-page button,.ap-page select{font:inherit;color:inherit;border:1px solid var(--ap-line);background:var(--ap-card);border-radius:7px;padding:6px 11px;cursor:pointer}.ap-page button:disabled{opacity:.5;cursor:not-allowed}.ap-page button:focus-visible,.ap-page select:focus-visible,.ap-page input:focus-visible{outline:2px solid var(--ap-blue);outline-offset:2px}.ap-page button.ap-primary{color:var(--ap-blue);font-weight:600}.ap-page .ap-close{width:32px;height:32px;display:inline-flex;align-items:center;justify-content:center;flex-shrink:0;padding:0;border-color:transparent;background:transparent}.ap-page .ap-close:hover{background:color-mix(in srgb,var(--ap-muted) 16%,transparent)}.ap-tabs{display:flex;gap:4px;border-bottom:1px solid var(--ap-line);margin:20px 0;overflow-x:auto}.ap-tabs button{border:0;border-radius:0;white-space:nowrap;background:transparent;padding:10px 15px}.ap-tabs [aria-selected=true]{border-bottom:2px solid var(--ap-blue);color:var(--ap-blue);font-weight:700}.ap-section{display:flex;flex-direction:column;gap:16px}.ap-cards{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px}.ap-three{grid-template-columns:repeat(3,minmax(0,1fr))}.ap-card{background:var(--ap-card);border:1px solid var(--ap-line);border-radius:10px;padding:16px;min-width:0;display:flex;flex-direction:column;gap:9px}.ap-number{font-size:25px;font-weight:700;font-variant-numeric:tabular-nums}.ap-notice{border:1px solid var(--ap-line);border-left:4px solid #d18a28;padding:12px 16px;border-radius:7px;display:flex;flex-wrap:wrap;align-items:center;justify-content:space-between;gap:12px;background:var(--ap-card)}.ap-table{max-width:100%;overflow:auto;border:1px solid var(--ap-line);border-radius:9px;background:var(--ap-card)}.ap-table table{border-collapse:collapse;width:100%;font-size:13px}.ap-table th,.ap-table td{text-align:left;vertical-align:top;white-space:nowrap;border-bottom:1px solid var(--ap-line);padding:9px 11px}.ap-table th{color:var(--ap-muted);font-weight:600}.ap-table tr:last-child td{border-bottom:0}.ap-table td:last-child{white-space:normal;min-width:100px;max-width:420px;overflow-wrap:anywhere}.ap-table details p{white-space:normal;overflow-wrap:anywhere}.ap-state{font-weight:600}.ap-state[data-state=success],.ap-state[data-state=passed],.ap-state[data-state=done],.ap-state[data-state=cached],.ap-state[data-state=ready]{color:#168252}.ap-state[data-state=failed],.ap-state[data-state=partial],.ap-state[data-state=stopped]{color:#b86814}.ap-state[data-state=running],.ap-state[data-state=calling]{color:var(--ap-blue)}.ap-stages{display:grid;grid-template-columns:repeat(7,minmax(110px,1fr));gap:8px;overflow-x:auto}.ap-stages>div{border:1px solid var(--ap-line);border-radius:7px;padding:10px;background:var(--ap-card)}.ap-stages [data-state=running]{border:2px solid var(--ap-blue)}.ap-page progress{width:100%;height:10px;accent-color:var(--ap-blue)}.ap-page dl{display:flex;flex-wrap:wrap;gap:20px;margin:0}.ap-page dt{color:var(--ap-muted)}.ap-page dd{margin:0;font-weight:600}.ap-close{margin-left:auto}.ap-actions label,.ap-actions button{white-space:nowrap;flex-shrink:0}.ap-actions input[type=checkbox]{width:16px;height:16px;margin:0;flex:none}.ap-page label{display:flex;gap:7px;align-items:center}.ap-message{margin-top:8px}.ap-page [role=tabpanel]{scroll-margin-top:10px}
@media(max-width:1000px){.ap-cards{grid-template-columns:repeat(2,minmax(0,1fr))}.ap-three{grid-template-columns:1fr}}@media(max-width:600px){.ap-page{padding:14px}.ap-cards{grid-template-columns:1fr}.ap-header{gap:16px}.ap-tabs button{padding:9px}.ap-actions{gap:8px}}@media(prefers-color-scheme:dark){.ap-page{--ap-bg:rgb(from var(--dsw-specific-menu,#20242b) r g b / 1);--ap-card:rgb(from var(--dsw-specific-menu,#292e37) r g b / 1);--ap-text:var(--dsw-alias-label-primary,#e9edf5);--ap-muted:var(--dsw-alias-label-secondary,#b6c0ce);--ap-line:var(--dsw-alias-border-l2,#454c58);--ap-blue:var(--dsw-alias-label-link,#8ab4ff)}.ap-state[data-state=failed],.ap-state[data-state=partial],.ap-state[data-state=stopped]{color:#ffc273}.ap-state[data-state=success],.ap-state[data-state=passed],.ap-state[data-state=done],.ap-state[data-state=cached],.ap-state[data-state=ready]{color:#7cdda9}}`;
function render(h,{status={},runs=[],estimate=null,ui={},setUI=()=>{},onAction=()=>{},language='zh',readOnly=false,close=null,actionsDisabled=false}){
 const L=language==='en'?en:zh,t=k=>L[k]??k,a=status.analysis??{},p=a.progress??{},scale=(a.state==='running'&&!a.codePublished?(a.publishedScale??status.publishedScale??p.scale):(p.scale??a.publishedScale??status.publishedScale))??{},summary=a.featureSummary??{},running=a.state==='running',tab=ui.tab??'overview';
 const sorted=[...runs].sort((a,b)=>b.startedAt-a.startedAt),latest=sorted[0],selected=sorted.find(r=>r.runId===ui.runId)??latest;
 const knownTokens=sorted.every(r=>!(r.model?.calls>0)||Number.isFinite(r.model?.usage?.totalTokens)),knownFailedTokens=sorted.every(r=>!(r.model?.failures>0)||Number.isFinite(r.model?.failedTokens));
 const label=v=>{const key=String(v??'').replace(/^repair:/,'');return t(kinds[key]??({'update-feature':'updated','assign-entry':'assigned','review-parents':'parent','review-module':'parent','review-domain':'parent','generate':'generationKind'}[key])??key);},state=v=>h('span',{className:'ap-state','data-state':v},t(v));
 const btn=(text,action,attrs={})=>h('button',{type:'button',onClick:action,...attrs},text);
 const table=(headers,rows,attrs={})=>h('div',{className:'ap-table',...attrs},h('table',null,h('thead',null,h('tr',null,...headers.map((x,i)=>h('th',{key:i,scope:'col'},x)))),h('tbody',null,...rows.map((row,i)=>h('tr',{key:row.key??i},...row.map((x,j)=>h('td',{key:j},x)))))));
 const card=(title,value,detail)=>h('article',{className:'ap-card'},h('h3',null,title),h('div',{className:'ap-number'},value),h('div',{className:'ap-muted'},detail));
 const boundaryMessages={XML_SQL_NOT_PARSED:language==='en'?'This project uses XML Mappers. XML SQL is not parsed; table relationships are missing.':'该工程使用 XML Mapper，SQL 暂不解析，表关系缺失。',CONTROLLER_PARENT_UNRESOLVED:language==='en'?'Controller parent sources are unavailable. Inherited routes may come from generated code or dependencies and cannot be extracted statically.':'控制器父接口/父类不在本次可分析源码中；继承路由可能来自构建生成代码或外部依赖，静态分析无法识别其路由。'};
 const boundaryNotice=value=>{const rows=Array.isArray(value)?value.filter(w=>Object.hasOwn(boundaryMessages,w?.code)):[];return rows.length?h('aside',{className:'ap-notice',role:'note','data-project-boundaries':true},h('div',null,h('strong',null,language==='en'?'Project-level static limitations':'项目级静态分析边界'),...rows.map(w=>h('p',{'data-boundary-code':w.code},boundaryMessages[w.code])))):null;};
 const countsText=`${t('pending')}: ${t('own')} ${n(summary.ownPending??(a.featurePendingCount===0?0:null))} · ${t('descendant')} ${n(summary.descendantPending??(a.featurePendingCount===0?0:null))} · ${t('unassigned')} ${n(a.unassignedEntryCount)}`;
 const pending=(a.featurePendingCount??summary.pending??0)>0||(a.newEntryCount??0)>0;
 const plan=estimate?.generationPlan??estimate;
 const estimateText=plan?`${t('initial')} ${n(plan.initialCalls??plan.breakdown?.length)} · ${t('upper')} ${n(plan.estimatedCalls)} · ${t('input')} ${n(plan.initialInputTokens)}–${n(plan.estimatedInputTokens)} tokens`:t('loadingEstimate');
 const showRun=run=>setUI({...ui,tab:'result',runId:run.runId});
 const canRetry=selected&&selected.runId===a.runId&&selected.commit===(status.desiredCommit??status.analyzedCommit)&&!running&&['failed','partial','cancelled'].includes(selected.outcome)&&p.groups?.some(g=>!['passed','cached'].includes(g.status));
 const stageName=s=>stages[s.id]?.[language==='en'?1:0]??s.name??s.id;
 const groupRows=(p.groups??[]).map((g,i,all)=>{
  const duplicates=all.filter(x=>x.name===g.name).length,name=(g.name??g.id)+(duplicates>1?` · ${all.slice(0,i+1).filter(x=>x.name===g.name).length}/${duplicates}`:'');
  return[name,label(g.kind??(g.id?.startsWith('assign-entry:')?'assigned':g.id?.startsWith('review-')?'parent':'updated')),state(g.status),n(g.entries??g.features),duration(g.elapsedMs??(g.startedAt!=null?Math.max(0,(g.finishedAt??a.finishedAt??a.startedAt+(a.elapsedMs??0))-g.startedAt):null)),`${n(g.usage?.inputTokens??(g.status==='cached'?0:null))} / ${n(g.usage?.outputTokens??(g.status==='cached'?0:null))}`,g.reason?h('details',{'data-yuanwei-failure-reason':true},h('summary',null,t('reason')),h('p',null,g.reason),h('pre',{style:{whiteSpace:'pre-wrap',overflowWrap:'anywhere'}},g.auditSummary?JSON.stringify(g.auditSummary,null,2):t('missingAudit'))):g.retryAt?stamp(g.retryAt):'—'];
 });
 const currentSummary=status.featureTreeUnavailable?a.featureWarning:latest?`${t(latest.outcome)} · ${label(latest.kind)} · ${t(latest.trigger)} · ${latest.model?.calls??0} ${t('calls')} · ${duration(latest.durationMs)}`:a.runId?`${t(a.state)} · ${label(a.featureMode==='update'?'incremental':a.featureMode==='generate'?'feature-generation':'reanalyze')} · ${t(a.automatic?'automatic':'manual')} · ${p.model?.callsCompleted??0} ${t('calls')} · ${duration(a.elapsedMs)}`:t('noHistory');
 const historyRows=sorted.filter(r=>(!ui.kind||r.kind===ui.kind)&&(!ui.outcome||r.outcome===ui.outcome)).map(r=>{const row=[stamp(r.startedAt),r.project,t(r.trigger),label(r.kind),r.commit?.slice(0,8)??'—',duration(r.durationMs),`${r.model?.calls??0} (${t('failures')} ${r.model?.failures??0})`,n(r.model?.usage?.totalTokens),state(r.outcome),btn(t('details'),()=>showRun(r),{'data-run-detail':r.runId})];row.key=r.runId;return row;});
 const groupSummary=groups=>groups?.length?h('p',{'data-yuanwei-group-summary':true},language==='en'?`Completed ${groups.filter(g=>['passed','cached'].includes(g.status)).length} / ${groups.length} groups (reused ${groups.filter(g=>g.status==='cached').length})`:`已完成 ${groups.filter(g=>['passed','cached'].includes(g.status)).length} / ${groups.length} 组（复用 ${groups.filter(g=>g.status==='cached').length} 组）`):null;
  const retryButton=()=>btn(t('retry'),()=>onAction('retry'),{disabled:actionsDisabled||!canRetry,title:t('retryHint'),'data-yuanwei-retry-groups':true});

 return h('article',{className:'ap-page','data-analysis-progress-page':true},h('style',null,css),
 h('header',{className:'ap-header'},h('div',null,h('h1',null,t('title'),' · ',status.workspaceTitle??status.project??'—'),h('div',{className:'ap-muted'},`${t('analyzed')} ${status.analyzedCommit?.slice(0,8)??'—'} · ${t('latest')} ${status.desiredCommit?.slice(0,8)??'—'} · ${t('analyzer')} ${status.analyzerVersion??'—'}`)),close&&btn(h('svg',{width:18,height:18,viewBox:'0 0 24 24',fill:'none',stroke:'currentColor',strokeWidth:2,'aria-hidden':true},h('path',{d:'M6 6l12 12M18 6L6 18'})),close,{className:'ap-close','aria-label':t('close'),title:t('close')+' (Esc)'})),
 readOnly&&h('p',{className:'ap-muted'},t('readOnly')),status.runHistoryError&&h('p',{role:'alert'},t('error')),ui.error&&h('p',{role:'alert'},ui.error),
 h('nav',{className:'ap-tabs',role:'tablist','aria-label':t('title')},...['overview','current','history','result'].map(id=>h('button',{type:'button',key:id,id:'ap-tab-'+id,role:'tab','aria-selected':tab===id,'aria-controls':'ap-'+id,tabIndex:tab===id?0:-1,onClick:()=>setUI({...ui,tab:id}),onKeyDown:e=>{if(['ArrowRight','ArrowLeft','Home','End'].includes(e.key)){e.preventDefault();const ids=['overview','current','history','result'],index=ids.indexOf(id),next=ids[e.key==='Home'?0:e.key==='End'?3:(index+(e.key==='ArrowRight'?1:3))%4];setUI({...ui,tab:next});e.currentTarget.parentElement.querySelector('#ap-tab-'+next)?.focus();}}},t(id)))),
 h('section',{id:'ap-overview',role:'tabpanel','aria-labelledby':'ap-tab-overview',hidden:tab!=='overview',className:'ap-section'},
 h('div',{className:'ap-cards'},card(t('scale'),`${n(scale.javaFiles)} ${t('files')}`,`${n(scale.classes)} ${t('classes')} · ${n(scale.methods)} ${t('methods')} · ${n(scale.httpEndpoints)} ${t('http')} · ${n(scale.tables)} ${t('tables')} · ${n(scale.tests)} ${t('tests')}`),card(t('features'),`${n(summary.verified??summary.verifiedCount)} / ${n(summary.features??summary.total??summary.featureCount)}`,countsText),card(t('recent'),state(status.featureTreeUnavailable?'partial':a.state==='failed'&&!(latest?.startedAt>a.startedAt)?'failed':latest?.outcome??a.state??'queued'),currentSummary),card(t('usage'),`${n(knownTokens?sum(sorted,r=>r.model?.usage?.totalTokens):null)} tokens`,`${t('sinceVersion')} · ${sum(sorted,r=>r.model?.calls)} ${t('calls')} · ${t('failedUsage')} ${n(knownFailedTokens?sum(sorted,r=>r.model?.failedTokens):null)} tokens`)),
 boundaryNotice(a.projectWarnings),h('p',{className:'ap-muted'},t('historyNote')),pending&&h('aside',{className:'ap-notice','data-progress-pending':true},h('div',null,h('strong',null,countsText),h('div',null,t('next'),': ',estimateText)),btn(t('reason'),()=>onAction('reason')))),
 h('section',{id:'ap-current',role:'tabpanel','aria-labelledby':'ap-tab-current',hidden:tab!=='current',className:'ap-section'},
 h('h2',null,t('current')),!running&&h('p',{'data-progress-idle':true},t('noRunning'),' · ',currentSummary),
 h('div',{className:'ap-card'},h('div',{className:'ap-row'},h('b',{'data-yuanwei-total-progress':true},`${p.percent??0}%`),h('span',{'data-yuanwei-analysis-source':true},t('source'),language==='en'?': ':'：',t(a.automatic?'automatic':'manual'),' · ',t('elapsed'),' ',duration(a.elapsedMs??p.elapsedMs),' · ',t('eta'),' ',duration(p.etaMs)),btn(t('stop'),()=>onAction('stop'),{disabled:!running||actionsDisabled,'data-yuanwei-analysis-cancel':true})),h('progress',{max:100,value:p.percent??0,'aria-label':t('current')}),
 h('div',{className:'ap-stages'},...Object.keys(stages).map(id=>{const s=p.stages?.find(s=>s.id===id)??{id,state:'queued'};return h('div',{key:id,'data-state':s.state},h('b',null,stageName(s)),h('div',null,state(s.state),' · ',duration(s.startedAt!=null?Math.max(0,(s.finishedAt??a.startedAt+(a.elapsedMs??0))-s.startedAt):null)),id==='features'&&h('div',null,`${t('calls')} ${p.model?.callsCompleted??0}/${p.model?.callsEstimated??0}`));})),
 h('p',null,p.model?.callsEstimated===0&&p.groups?.length?t('allCached'):a.willCallModel===false?t('noModel'):`${t('calls')} ${p.model?.callsCompleted??0} / ${p.model?.callsEstimated??'—'}`),
 groupSummary(p.groups),boundaryNotice(a.projectWarnings),h('dl',{'data-yuanwei-progress-scale':true},...Object.entries({javaFiles:'files',classes:'classes',methods:'methods',httpEndpoints:'http',tables:'tables',tests:'tests'}).map(([key,l])=>h('div',{key},h('dt',null,t(l)),h('dd',null,n(scale[key]))))),
 h('p',{'data-yuanwei-progress-incremental':true},`${t('changedFiles')}: ${n(p.incremental?.changedJavaFiles)} · ${t('affectedMethods')}: ${n(p.incremental?.affectedMethods)} · ${t('pending')} ${t('own')} ${n(p.incremental?.ownPendingFeatures)} / ${t('descendant')} ${n(p.incremental?.descendantPendingFeatures)} · ${t('newEntries')}: ${n(p.incremental?.newEntries)} · ${t('parent')}: ${n(p.incremental?.parentReviews)}`),
 h('p',null,`${t('concurrency')}: ${p.effectiveConcurrency??p.concurrency??'—'} / ${p.concurrency??'—'} · ${t('failures')}: ${p.model?.failures??0} · ${t('retries')}: ${p.model?.retries??0} · ${t('input')}: ${n(p.model?.usage?.inputTokens)} / ${t('output')}: ${n(p.model?.usage?.outputTokens)} tokens`),h('p',{className:'ap-muted'},t('circuit')),h('p',null,t('codePath'),': ',a.computation?.path??'—'),
 table([t('stage'),t('status'),t('startEnd'),t('duration')],(p.stages??[]).flatMap(s=>[...(s.runs??[]),s]).map(s=>[stageName(s)+` · ${s.invocations??1}`,state(s.state),`${stamp(s.startedAt)} → ${stamp(s.finishedAt)}`,duration(s.startedAt!=null?Math.max(0,(s.finishedAt??a.startedAt+(a.elapsedMs??0))-s.startedAt):null)])),
 table([t('task'),t('kind'),t('status'),t('entries'),t('duration'),`${t('input')} / ${t('output')} tokens`,t('notes')],groupRows,{'data-yuanwei-progress-groups':true}),h('p',{className:'ap-muted'},t('partialHint')))),
 h('section',{id:'ap-history',role:'tabpanel','aria-labelledby':'ap-tab-history',hidden:tab!=='history',className:'ap-section'},h('div',{className:'ap-row'},h('h2',null,t('history')),h('select',{'aria-label':t('allKinds'),value:ui.kind??'',onChange:e=>setUI({...ui,kind:e.target.value})},h('option',{value:''},t('allKinds')),...Object.keys(kinds).map(k=>h('option',{key:k,value:k},label(k)))),h('select',{'aria-label':t('allOutcomes'),value:ui.outcome??'',onChange:e=>setUI({...ui,outcome:e.target.value})},h('option',{value:''},t('allOutcomes')),...['success','failed','partial','cancelled'].map(k=>h('option',{key:k,value:k},t(k))))),!sorted.length?h('p',null,t('noHistory')):table([t('start'),t('project'),t('trigger'),t('kind'),t('commit'),t('duration'),`${t('calls')} (${t('failures')})`,t('tokens'),t('status'),t('details')],historyRows,{'data-run-history':true})),
 h('section',{id:'ap-result',role:'tabpanel','aria-labelledby':'ap-tab-result',hidden:tab!=='result',className:'ap-section'},h('h2',null,t('result'),selected?' · '+selected.project+' · '+label(selected.kind):''),!selected?h('p',null,t('noResult')):h('div',{className:'ap-section'},groupSummary(selected.groups),boundaryNotice(selected.projectWarnings),
 h('div',{className:'ap-cards ap-three'},h('article',{className:'ap-card'},h('h3',null,t('code')),h('p',null,`${t('changedFiles')} ${n(selected.codeChanges?.changedJavaFiles)} · ${t('affectedMethods')} ${n(selected.codeChanges?.affectedMethods)}`),h('p',null,`${t('newEntries')} ${n(selected.codeChanges?.newEntries)}`),h('p',null,`${t('nodeDelta')} ${n(selected.codeChanges?.nodesAdded)} / ${n(selected.codeChanges?.nodesRemoved)}`),h('p',null,`${t('edgeDelta')} ${n(selected.codeChanges?.edgesAdded)} / ${n(selected.codeChanges?.edgesRemoved)}`),selected.codeChanges?.deltaIsNet&&h('p',{className:'ap-muted'},t('netOnly'))),
 h('article',{className:'ap-card'},h('h3',null,t('tree')),...[['updated','updated'],['assigned','assigned'],['parents','parent']].map(([key,l])=>h('p',{key},t(l),` ${selected.featureChanges?.[key]?.success??0} / ${selected.featureChanges?.[key]?.planned??0}`))),
 h('article',{className:'ap-card'},h('h3',null,t('compare')),table(['',t('before'),t('after')],[['features','features'],['verified','verified'],['ownPending','own'],['descendantPending','descendant'],['unassignedEntries','unassigned']].map(([key,l])=>[t(l),n(selected.before?.[key]),n(selected.after?.[key])])))),
 h('div',{className:'ap-notice'},h('div',null,state(selected.outcome),selected.failureSummary?' · '+selected.failureSummary:null,h('p',null,`${n(selected.model?.usage?.totalTokens)} tokens · ${t('duration')} ${duration(selected.durationMs)}`)),selected.outcome!=='success'&&selected.groups?.some(g=>g.status==='failed')&&retryButton()),
 h('details',null,h('summary',null,t('perCall')),table([t('kind'),t('status'),t('duration'),`${t('input')} / ${t('output')} tokens`,t('reason')],(selected.calls??[]).map(c=>[label(c.kind),state(c.state),duration(c.durationMs),`${n(c.usage?.inputTokens)} / ${n(c.usage?.outputTokens)}`,c.reason??'—']))))));
}
// Small keyed DOM adapter for the standalone site; DSH calls the exact same view with React.h.
function mount(target,initial){
 let data=initial,ui={tab:'overview'},tree,element;
 const h=(type,props,...children)=>({type,props:props??{},children:children.flat(Infinity).filter(x=>x!=null&&x!==false&&x!==true)});
 function attr(el,key,value,old){if(key==='key')return;if(key.startsWith('on')){el[key.toLowerCase()]=value;return;}if(key==='className')key='class';key=({'strokeWidth':'stroke-width','strokeLinecap':'stroke-linecap','strokeLinejoin':'stroke-linejoin'})[key]??key;if(key.startsWith('aria-')){if(value==null)el.removeAttribute(key);else el.setAttribute(key,String(value));return;}if(key==='value'||key==='checked'){if(el[key]!==value)el[key]=value;return;}if(value===false||value==null){el.removeAttribute(key);return;}el.setAttribute(key,value===true?'':String(value));}
 function make(v){if(typeof v!=='object')return document.createTextNode(String(v));const el=['svg','path','circle','g','rect','line','polyline'].includes(v.type)?document.createElementNS('http://www.w3.org/2000/svg',v.type):document.createElement(v.type);for(const [k,x]of Object.entries(v.props))attr(el,k,x);v.children.forEach(c=>el.append(make(c)));return el;}
 function patch(el,old,v){if(typeof old!==typeof v||typeof v==='object'&&(old.type!==v.type||old.props.key!==v.props.key)){const next=make(v);el.replaceWith(next);return next;}if(typeof v!=='object'){if(String(old)!==String(v))el.data=String(v);return el;}for(const k of Object.keys(old.props))if(!(k in v.props))attr(el,k,null,old.props[k]);for(const [k,x]of Object.entries(v.props))if(x!==old.props[k])attr(el,k,x,old.props[k]);for(let i=0;i<Math.max(old.children.length,v.children.length);i++){if(i>=v.children.length){while(el.childNodes.length>v.children.length)el.lastChild.remove();break;}if(i>=old.children.length)el.append(make(v.children[i]));else patch(el.childNodes[i],old.children[i],v.children[i]);}return el;}
 function draw(){const next=render(h,{...data,ui,setUI:v=>{ui=v;draw();}});if(element)element=patch(element,tree,next);else{element=make(next);target.append(element);}tree=next;}
 draw();return{update(next){data={...data,...next};draw();},getState:()=>({...ui}),setState(next){ui={...ui,...next};draw();},destroy(){element?.remove();}};
}
root.TraqenAnalysisProgress={render,mount,css,labels:{zh,en},duration,canClose};
})(globalThis);
// END GENERATED T76 SHARED VIEW
window.__ModuleLoader__.load({ id: 'dsh-yuanwei', factory(require) {
  const React = require('react'); const h = React.createElement;
  const NS = 'dsh-yuanwei'; const FRONTEND_VERSION='t88-live-ui-1';
  const zh = { graphReadError: '按图寻源图谱读取失败', statusReadError: '按图寻源状态读取失败', title: '按图寻源', guide: '从业务读起，到源码求证 · 按需全量分析', choose: '选择工程文件夹', path: '工程绝对路径', bind: '绑定工程', rebuild: '重新分析', current: '已是最新', queued: '等待全量重建', analyzing: '分析中', failed: '失败', unbound: '选择工程文件夹', stale: '过期图谱 · 保留上次成功结果', root: '工程', commit: '分析提交', analyzer: '分析器', duration: '耗时', loading: '正在读取按图寻源状态…', empty: '仅分析已提交的 Java Maven / Gradle 工程。不会分析脏工作树，不会修改工程。', noWorkspace: '当前会话没有 DSH 工作区。请先在 DSH 中选择工程文件夹。', config: '配置取值：插件版暂不展示', mode: '按需全量分析 · 自动更新仅核对代码与已有功能树，不调用模型', error: '无法连接按图寻源；保留已有图谱，连接恢复后自动对账。', close: '取消', working: '正在绑定…', graph: '按图寻源 Java 图谱', workspace: '当前 DSH 工作区', browser: '从 DSH 工作区选择…', command: '按图寻源命令：/yuanwei（DSH 暂不支持中文命令名）' };
  const en = { graphReadError: 'Could not load 按图寻源 graph', statusReadError: 'Could not refresh 按图寻源 status', title: '按图寻源', guide: 'From business to source · Analyze on demand', choose: 'Choose project folder', path: 'Absolute project path', bind: 'Bind project', rebuild: 'Reanalyze', current: 'Up to date', queued: 'Rebuild queued', analyzing: 'Analyzing', failed: 'Failed', unbound: 'Choose project folder', stale: 'Stale graph · last successful result retained', root: 'Project', commit: 'Analyzed commit', analyzer: 'Analyzer', duration: 'Duration', loading: 'Reading 按图寻源 status…', empty: 'Committed Java Maven / Gradle projects only. Dirty worktrees are never analyzed or modified.', noWorkspace: 'This session has no DSH workspace. Choose a project folder in DSH first.', config: 'Configuration values are not shown in plugin v1', mode: 'Analyze on demand · Auto-update checks code and the existing feature tree without model calls', error: 'Cannot reach 按图寻源. Existing graph is retained; reconnect reconciles HEAD.', close: 'Cancel', working: 'Binding…', graph: '按图寻源 Java graph', workspace: 'Current DSH workspace', browser: 'Choose from DSH workspaces…', command: '按图寻源 command: /yuanwei (DSH command names are ASCII only)' };
  Object.assign(zh,{projectBoundary:'工程静态边界',xmlSqlNotParsed:'该工程使用 XML Mapper，SQL 暂不解析，表关系缺失',controllerParentMissing:'控制器父接口/父类不在本次源码中；继承路由可能缺失'});
  Object.assign(en,{projectBoundary:'Project analysis boundary',xmlSqlNotParsed:'This project uses XML Mappers. SQL is not parsed; table relations are incomplete.',controllerParentMissing:'Controller parent is outside this source snapshot; inherited routes may be missing.'});
  Object.assign(zh,{confirmIncrementalButton:'确认增量分析',confirmReanalyzeButton:'确认重新分析',confirmFullButton:'确认全量分析'});
  Object.assign(en,{confirmIncrementalButton:'Confirm incremental analysis',confirmReanalyzeButton:'Confirm reanalysis',confirmFullButton:'Confirm full analysis'});
  Object.assign(zh, { panelError: '按图寻源面板出错', retry: '重试面板', errorHint: '错误已隔离，不会自动反复重挂载。可重试或切换会话。' });
  Object.assign(en, { panelError: '按图寻源 panel error', retry: 'Retry panel', errorHint: 'The error is isolated. No automatic remount loop; retry or switch sessions.' });
  Object.assign(zh,{viewFailure:'查看原因',missingFailureAudit:'旧记录未逐次保存原始响应；可能已被覆盖，仅有错误摘要',groupStopped:'已停止以避免浪费用量',allCallsFailed:'{n} 次调用全部失败 · 已花 {tokens} tokens',callUpperHint:'预计为含一次输出超限重试的上界；条件父级、缓存和止损会减少实调次数，不把上界改成实际次数。'});
  Object.assign(en,{viewFailure:'View reason',missingFailureAudit:'Original response was not retained by the older version',groupStopped:'Stopped to avoid wasted usage',allCallsFailed:'All {n} calls failed · {tokens} tokens spent',callUpperHint:'Estimate is an upper bound including one output-limit retry. Conditional parents, caches and circuit breaking may reduce actual calls.'});
  Object.assign(zh, { details: '查看详情', reason: '原因', restore: '恢复图谱', restoreFailed: '图谱持续未响应，自动恢复已停止。可手动恢复，原导航位置和详情侧栏会保留。', restoreNavigationFailed: '图谱已响应，但未能恢复原导航位置和详情侧栏。可重试恢复。' });
  Object.assign(en, { details: 'View details', reason: 'Reason', restore: 'Restore graph', restoreFailed: 'The visible graph did not respond for an extended period. Automatic recovery has stopped. Restore manually to keep your last route and details panel.', restoreNavigationFailed: 'The graph is responding, but its last route and details panel could not be restored. Try restoring again.' });
  Object.assign(zh, { analysisBadge: '⚠ 源码', analysisProfile: '分析契约', analysisBoundary: '源码静态分析：未加载项目依赖 JAR、XML SQL 或配置值，入口 URL 前缀可能缺省。已支持 JPA 实体表、Spring Data Repository 的继承 CRUD／派生查询／静态 @Query，以及 MockMvc／WebTestClient 静态路由到 handler 的直接测试关联。框架规则仍是有证据的静态推断；动态路径仅诊断，测试关联不代表测试已执行或运行覆盖。仍不推断 MVC 隐式回调、级联写入（如保存 Owner 级联写 pets / visits）、fetch／事务、反射与动态分派；本次 petclinic 快照的 pets、visits、specialties 暂无读写线。0 表不代表没有表，未关联测试不代表没有测试。' });
  Object.assign(en, { analysisBadge: '⚠ Static', analysisProfile: 'Analysis contract', analysisBoundary: 'Source-only static analysis: project dependency JARs, XML SQL and configuration values are not loaded; entry URL prefixes may be absent. Supports JPA entity tables, Spring Data Repository inherited CRUD / derived queries / static @Query, and direct handler test links from static MockMvc / WebTestClient routes. Framework rules remain evidence-based inferences; dynamic paths produce diagnostics only, and test links are not executed tests or runtime coverage. Implicit MVC lifecycle calls, cascade writes (such as saving Owner cascading to pets / visits), fetch / transactions, reflection and dynamic dispatch are not inferred. The accepted petclinic snapshot currently has no read/write lines for pets, visits or specialties. Zero tables does not mean no tables, and missing test links do not mean no tests.' });
  Object.assign(zh, { unboundTitle: '这个工作区还没有绑定 Java 工程', boundProjects: '或直接打开已绑定工程', openProject: '打开' });
  Object.assign(en, { unboundTitle: 'This workspace has no Java project bound yet', boundProjects: 'Or open a bound project', openProject: 'Open' });
  Object.assign(zh, { closeDetails: '关闭状态详情' });
  Object.assign(en, { closeDetails: 'Close status details' });
  Object.assign(zh, { settings: '设置', modelSettings: '模型设置', settingsLoading: '正在读取 DSH 模型目录…', provider: '提供商', model: '模型', reasoning: '推理档位', modelDefault: '模型默认', saveSettings: '保存设置', savingSettings: '正在保存…', settingsHint: '使用 DSH 已公布的模型；仅保存模型标识，不读取或保存密钥。保存设置不会调用模型。', catalogFailures: '部分模型目录不可用', noModels: '没有可用模型，请检查 DSH 模型配置后重试。', unavailableModel: '当前模型不在可用目录中，请重新选择。', settingsError: '无法读取或保存模型设置。', settingsSaved: '模型设置已保存' });
  Object.assign(en, { settings: 'Settings', modelSettings: 'Model settings', settingsLoading: 'Reading the DSH model catalog…', provider: 'Provider', model: 'Model', reasoning: 'Reasoning effort', modelDefault: 'Model default', saveSettings: 'Save settings', savingSettings: 'Saving…', settingsHint: 'Uses the published DSH model catalog. Only model IDs are saved; credentials are never read or stored. Saving does not call a model.', catalogFailures: 'Some model catalogs are unavailable', noModels: 'No models available. Check DSH model configuration, then retry.', unavailableModel: 'The current model is unavailable. Choose another model.', settingsError: 'Cannot read or save model settings.', settingsSaved: 'Model settings saved' });
  Object.assign(zh, { followDefault: '跟随 DSH 默认模型', });
  Object.assign(en, { followDefault: 'Follow the DSH default model', });
  Object.assign(zh, { usagePrefix: '本次用', usageInput: '输入', usageOutput: '输出', unknownModel: '未提供模型' });
  Object.assign(en, { usagePrefix: 'This run used', usageInput: 'input', usageOutput: 'output', unknownModel: 'Model unavailable' });
  Object.assign(zh, { startAnalysis: '开始分析', analysisConfirm: '确认全量分析', confirmAnalysis: '确认开始分析', previewLoading: '正在读取当前提交与模型…', previewError: '无法读取分析确认信息；未调用模型。', analysisError: '分析请求失败；保留上次成功结果。', analysisStarting: '正在开始分析…', cancelAnalysis: '取消分析', cancelingAnalysis: '正在取消…', analysisCancelled: '分析已取消 · 保留上次成功结果', notAnalyzed: '尚未分析 · 点击开始分析', analyzed: '已分析', elapsed: '已用时间', stage_parse: '代码解析', stage_ai: 'AI 生成功能树', stage_verify: '程序核对 + 文档关联', stage_render: '生成页面', inProgress: '进行中', keepResult: '保留上次成功结果', autoUpdate: '自动更新', autoUpdateHint: '默认关闭。开启后，新提交仅更新代码图，并把受影响的功能标为待更新，不调用模型。', projectSettings: '工程文件夹', preferencesError: '无法读取或保存自动更新设置。', confirmText: '将对 {project} 当前提交 {commit} 做全量分析，会调用 {model} 生成功能树', newCommit: '有新提交 {commit}，点击开始分析更新', analysisFailed: '{stage}失败 · 保留上次成功结果' });
  Object.assign(en, { startAnalysis: 'Start analysis', analysisConfirm: 'Confirm full analysis', confirmAnalysis: 'Confirm and start', previewLoading: 'Reading the current commit and model…', previewError: 'Cannot read analysis confirmation. No model was called.', analysisError: 'Analysis request failed. The last successful result is retained.', analysisStarting: 'Starting analysis…', cancelAnalysis: 'Cancel analysis', cancelingAnalysis: 'Canceling…', analysisCancelled: 'Analysis canceled · Last successful result retained', notAnalyzed: 'Not analyzed · Click Start analysis', analyzed: 'Analyzed', elapsed: 'Elapsed', stage_parse: 'Code parsing', stage_ai: 'AI feature tree', stage_verify: 'Verification + document links', stage_render: 'Render page', inProgress: 'In progress', keepResult: 'Last successful result retained', autoUpdate: 'Auto-update', autoUpdateHint: 'Off by default. New commits update only the code graph and mark affected features as pending update, without model calls.', projectSettings: 'Project folder', preferencesError: 'Cannot read or save auto-update preferences.', confirmText: 'Analyze {project} at current commit {commit} in full, using {model} to generate the feature tree', newCommit: 'New commit {commit} · Click Start analysis to update', analysisFailed: '{stage} failed · Last successful result retained' });
  Object.assign(zh, { regenerateFeatures: '重新生成功能树', regenerateHint: '次要操作：使用已保存的模型设置重新生成功能树，会调用模型；不会回滚已发布的代码图。', featureTree: '功能树', confirmReuse: '已有功能树与当前提交一致，本次只做代码解析与核对，不调用模型。工程：{project} · 提交 {commit}', confirmRegenerate: '将对 {project} 当前提交 {commit} 重新解析代码，并调用 {model} 重新生成功能树', stage_reuse: '沿用已有功能树（不调用模型）', stage_repair: '修复不合格功能项（最多一次）', codePublished: '代码图已更新', codeKept: '已发布的代码图不受影响', previousFeaturesKept: '已保留上一版功能树（若有）', featureFailed: '功能树生成未通过核对，可重试', analysisCancelledPublished: '分析已取消 · 保留已更新代码图', issueList: '功能树核对不合格项', noModelCall: '本次未调用模型', repairOnce: '已进行一次定向修复', pendingFeatures: '部分功能待更新' });
  Object.assign(en, { regenerateFeatures: 'Regenerate feature tree', regenerateHint: 'Secondary action: calls the saved model to regenerate the feature tree, without rolling back the published code graph.', featureTree: 'Feature tree', confirmReuse: 'The existing feature tree matches this commit. Only parse code and recheck the tree; no model call. Project: {project} · Commit {commit}', confirmRegenerate: 'Parse {project} at commit {commit} and call {model} to regenerate the feature tree', stage_reuse: 'Reuse existing feature tree (no model call)', stage_repair: 'Repair rejected features (one attempt maximum)', codePublished: 'Code graph updated', codeKept: 'The published code graph is unaffected', previousFeaturesKept: 'Previous feature tree retained, if available', featureFailed: 'Feature tree verification failed; you can retry', analysisCancelledPublished: 'Analysis canceled · Updated code graph retained', issueList: 'Feature tree verification issues', noModelCall: 'No model called this run', repairOnce: 'One targeted repair attempted', pendingFeatures: 'Some features need updating' });
  Object.assign(zh, { featureItem: '第 {index} 项功能', treeIssues: '整棵功能树 / 来源信息', expected: '期望', actual: '实际', bindingItem: '绑定 {index}', statementItem: '陈述 {index}', evidenceItem: '依据 {index}', issueLocation: '定位', lineRange: '行 {start}–{end}', regenerateLocation: '设置 → 功能树 → 重新生成功能树；也可从本状态详情进入。', legacyScopeIssue: '历史核对记录：未能唯一确定绑定方法的实现范围。再次开始分析后将按当前规则重新核对。', legacyChildIssue: '子功能存在待处理项；此处是父级汇总，不单独代表方法内容变化。' });
  Object.assign(en, { featureItem: 'Feature {index}', treeIssues: 'Whole tree / source metadata', expected: 'Expected', actual: 'Actual', bindingItem: 'Binding {index}', statementItem: 'Statement {index}', evidenceItem: 'Evidence {index}', issueLocation: 'Location', lineRange: 'Lines {start}–{end}', regenerateLocation: 'Settings → Feature tree → Regenerate feature tree; also available in these status details.', legacyScopeIssue: 'Historical verification could not resolve the bound implementation range. Start analysis again to recheck with the current rules.', legacyChildIssue: 'A child feature needs attention; this is a parent roll-up, not an independent source change.' });
  Object.assign(zh, { guide: '从业务读起，到源码求证 · 按需分析', mode: '默认全量计算代码图 · 增量核对已有说明，受影响功能待更新', incrementalAnalysis: '增量分析', incrementalConfirm: '确认增量分析', updatePending: '更新待更新功能（调用模型）', autoUpdate: '自动增量分析', autoUpdateHint: '默认关闭。仅已分析工程的新提交自动更新代码图与待更新标记，不调用模型。', autoFeatures: '自动更新功能（调用模型）', autoFeaturesHint: '默认关闭。代码核对后，仅定向更新待更新功能并经程序验证；未受影响说明保持不变。此开关会产生模型费用。', experimental: '增量引擎（实验，带全量对照）', experimentalHint: '默认关闭：实际仍全量计算代码图。开启才使用缓存引擎与全量影子对照；对照可能更慢，不承诺加速。', confirmReuse: '工程：{project} · 提交 {commit}。更新代码图，沿用已有功能说明；按方法内容指纹核对，只把受影响功能标为待更新，不调用模型。', confirmAutoReuse: '工程：{project} · 提交 {commit}。先更新代码图并核对内容指纹；你已开启自动更新功能，如有待更新项将调用已保存模型定向更新。', confirmUpdate: '工程：{project} · 提交 {commit}。调用 {model} 仅更新待更新功能，并经程序核对；其余说明保持不变。', newCommit: '有新提交 · 待增量分析 · {commit}', computeFull: '实际计算路径：全量计算代码图', computeExperimental: '实际计算路径：实验引擎（带全量对照）', pendingReason: '待更新原因', shadowEqual: '全量对照一致', shadowFallback: '对照不一致，已采用全量', shadowSkipped: '本次走全量回退，未复用候选结果' });
  Object.assign(en, { incrementalAnalysis: 'Incremental analysis', incrementalConfirm: 'Confirm incremental analysis', updatePending: 'Update pending features (model call)', autoUpdate: 'Automatic incremental analysis', autoUpdateHint: 'Off by default. Only analyzed projects follow new commits; updates code and pending markers without model calls.', autoFeatures: 'Automatically update features (model calls)', autoFeaturesHint: 'Off by default. Update only pending features after code checks; preserve unaffected prose. Model charges apply.', experimental: 'Incremental engine (experimental, full shadow)', experimentalHint: 'Off by default: compute the entire graph. Enabled only for cached analysis plus a full shadow oracle; may be slower.', confirmReuse: 'Project: {project} · Commit: {commit}. Update code, retain prose and mark affected features using content fingerprints. No model call.', confirmAutoReuse: 'Project: {project} · Commit: {commit}. Check code and fingerprints first. Automatic feature updates are enabled: pending features may trigger model calls.', confirmUpdate: 'Project: {project} · Commit: {commit}. Use {model} to update only pending features, then verify; preserve unaffected prose.', newCommit: 'New commit · Incremental analysis pending · {commit}', computeFull: 'Actual computation: full graph', computeExperimental: 'Actual computation: experimental engine with full shadow', pendingReason: 'Pending update reason', shadowEqual: 'Full oracle matched', shadowFallback: 'Oracle mismatch; full result adopted', shadowSkipped: 'Full fallback; no candidate reuse' });
  Object.assign(zh, { pendingCounts: '自身待更新：{own} · 下级待更新：{children}' });
  Object.assign(en, { pendingCounts: 'Own changes: {own} · Child roll-ups: {children}' });
  Object.assign(zh,{scaleCallEstimate:'按上次代码规模粗估（每个 HTTP 或定时入口一次，另加一次汇总），实际分组和缓存命中在解析后确定。'});
  Object.assign(en,{scaleCallEstimate:'Rough estimate from the previous code scale: one call per HTTP or scheduled entry plus one summary. Actual groups and cache hits depend on parsing.'});
  Object.assign(zh, { progressDetails: '分析进度', autoFeaturePlanned: '已开启自动更新：存在待更新功能时可能调用模型', modelPlanned: '本次将调用模型', modelUnknown: '模型计划等待后端确认', computePlanned: '代码图计算路径（计划）', computeFullPlanned: '全量计算代码图', computeExperimentalPlanned: '实验引擎与全量对照', computeUnknown: '代码图计算路径等待后端确认', stage_code_only: '不生成功能树（仅代码解析）', stage_no_model: '功能树核对（不调用模型）', confirmCodeOnly: '工程：{project} · 提交：{commit}。只做代码解析，不生成功能树（可在设置里生成），不调用模型。', cancelledReason: '用户取消或任务已中断' });
  Object.assign(en, { progressDetails: 'Analysis progress', autoFeaturePlanned: 'Automatic feature updates may call a model if features need updating', modelPlanned: 'This run will call a model', modelUnknown: 'Waiting for the backend model plan', computePlanned: 'Code graph computation path (planned)', computeFullPlanned: 'Full graph', computeExperimentalPlanned: 'Experimental engine with full shadow', computeUnknown: 'Waiting for the backend computation path', stage_code_only: 'Code only; no feature tree generated', stage_no_model: 'Feature check (no model call)', confirmCodeOnly: 'Project: {project} · Commit: {commit}. Parse code only; no feature tree will be generated (generate it in Settings). No model call.', cancelledReason: 'Canceled by the user or interrupted' });
  Object.assign(zh,{progressPanel:'分析进度',closeProgress:'关闭分析进度',progressUnknown:'暂无结构化记录；下一次分析会记录完整子阶段。',progressEstimate:'估计剩余',progressCalls:'模型调用：已完成 {done} / 预计 {total}',retryGroups:'只重试失败的组',retryGroupsHint:'只重试未完成或失败组；已通过组复用缓存，缓存缺失不会扩大付费范围。',confirmRetryGroups:'工程：{project} · 提交 {commit}。调用 {model} 仅重试失败或未完成的组；成功组复用已核对缓存。',modelConcurrency:'模型调用并发上限',concurrencyHint:'默认 2，范围 1–8。定向功能补丁按顺序合并，避免互相覆盖。',scaleJava:'Java 文件',scaleClass:'类',scaleMethods:'方法',scaleHttp:'HTTP 接口',scaleJobs:'定时任务',scaleTables:'表',scaleTests:'测试',scaleInterfaces:'Java 接口',parsedFiles:'已解析文件',deltaFiles:'变化 Java 文件',deltaMethods:'内容变化方法',deltaPending:'待更新功能',stageTimes:'阶段与起止时间',groupsTable:'功能分组',groupQueue:'排队',groupCalling:'调用中',groupVerifying:'核对中',groupRepairing:'修复中',groupPassed:'通过',groupFailed:'失败',groupCached:'命中缓存',groupRetrying:'退避重试',groupCancelled:'已取消',groupEntries:'入口 / 功能数',groupDuration:'耗时',groupTokens:'输入 / 输出 tokens',tokenTotal:'累计 token',progressRetries:'失败 / 重试',sub_parse:'解析登记',sub_symbol:'符号关联',sub_entry:'接口与数据操作识别',sub_coverage:'覆盖计算',sub_evidence:'证据核对',sub_page:'页面生成',sub_features:'功能树生成',activeGroups:'当前处理组',progressNoAutoResume:'上次任务已中断；不会自动续跑或调用模型。',progressPartial:'每批已核对结果独立发布；取消不会回滚已发布功能。'});
  Object.assign(en,{progressPanel:'Analysis progress',closeProgress:'Close analysis progress',progressUnknown:'No structured record yet; the next run records sub-stages.',progressEstimate:'Estimated remaining',progressCalls:'Model calls: completed {done} / estimated {total}',retryGroups:'Retry failed groups only',retryGroupsHint:'Retry unfinished/failed groups only. Missing successful caches never widen billing.',confirmRetryGroups:'Project {project} · Commit {commit}. Use {model} to retry unfinished or failed groups only; reuse verified successes.',modelConcurrency:'Model concurrency limit',concurrencyHint:'Default 2, range 1–8. Targeted patches merge sequentially to prevent overwrites.',scaleJava:'Java files',scaleClass:'Classes',scaleMethods:'Methods',scaleHttp:'HTTP endpoints',scaleJobs:'Scheduled jobs',scaleTables:'Tables',scaleTests:'Tests',scaleInterfaces:'Java interfaces',parsedFiles:'Parsed files',deltaFiles:'Changed Java files',deltaMethods:'Content-changed methods',deltaPending:'Pending features',stageTimes:'Stage timestamps',groupsTable:'Feature groups',groupQueue:'Queued',groupCalling:'Calling',groupVerifying:'Verifying',groupRepairing:'Repairing',groupPassed:'Passed',groupFailed:'Failed',groupCached:'Cached',groupRetrying:'Backing off',groupCancelled:'Cancelled',groupEntries:'Entries / features',groupDuration:'Elapsed',groupTokens:'Input / output tokens',tokenTotal:'Total tokens',progressRetries:'Failures / retries',sub_parse:'Parse / register',sub_symbol:'Symbol linking',sub_entry:'Endpoint / data recognition',sub_coverage:'Coverage',sub_evidence:'Evidence verification',sub_page:'Page generation',sub_features:'Feature generation',activeGroups:'Active groups',progressNoAutoResume:'Interrupted; no automatic resumption or model call.',progressPartial:'Verified batches publish independently; cancellation preserves them.'});
  const analysisStages = ['parse', 'ai', 'verify', 'render'];
  Object.assign(zh,{statusColumn:'状态',stageInterval:'起止时间',stageRepeat:'第 {n} 次',allCacheNoModel:'本次不调用模型（全部命中缓存）',durationAfterParse:'预计耗时：解析后确定',cacheGenerationChoice:'同时生成功能树（本次复用缓存，不调用模型）',confirmCacheOnly:'工程：{project} · 提交：{commit}。本次使用已核对的分组缓存，不调用模型；若缓存失效，将停止并要求重新确认。',refreshVersion:'有新版本，请刷新 DSH 页面'});
  Object.assign(en,{statusColumn:'Status',stageInterval:'Start / end',stageRepeat:'Run {n}',allCacheNoModel:'No model call this run (all groups cached)',durationAfterParse:'Estimated duration: available after parsing',cacheGenerationChoice:'Generate features (cached; no model call this run)',confirmCacheOnly:'Project: {project} · Commit: {commit}. Uses verified group caches without model calls. Invalid caches stop the run and require confirmation.',refreshVersion:'A new version is available. Refresh DSH.'});
  Object.assign(zh,{autoFeaturePlanned:'按内容指纹核对：仅待更新功能调用模型，无待更新则 0 次',autoUpdate:'自动增量更新',autoUpdateHint:'默认关闭。开启后，已分析过的工作区一有新提交就自动更新代码图，并让模型重写受影响的功能说明（会消耗模型用量，此开关会产生模型费用）；关闭时需手动点「增量分析」。打开或切换工作区不会触发分析。',migrationNotice:'设置已迁移：仅旧「自动增量分析」和「自动更新功能」都开启时，才开启新的「自动增量更新」。当前：{state}。迁移本身不会分析或调用模型。',enabled:'开启',disabled:'关闭',updateAlongside:'同时更新受影响的功能（会调用模型：{model}）',confirmIncremental:'工程：{project} · 提交 {commit}。更新代码图 → 按方法内容指纹找出待更新功能 → 调用 {model} 仅重写受影响说明并经程序核对 → 发布。无待更新功能不调用模型，不重新生成整棵树。',confirmIncrementalCode:'工程：{project} · 提交 {commit}。只更新代码图并按内容指纹标记待更新功能，不调用模型。',afterParse:'解析后确定',estimatedPending:'预计待更新功能',estimatedModelCalls:'预计模型调用次数',sourceAuto:'来源：自动',sourceManual:'来源：手动',queuedLatest:'新提交已排队，当前任务结束后只处理最新提交',mode:'默认全量计算代码图；增量仅重写受影响功能，不重新生成整棵树'});
  Object.assign(en,{autoFeaturePlanned:'Compare content fingerprints; only pending features call the model, otherwise zero calls',autoUpdate:'Automatic incremental update',autoUpdateHint:'Off by default. New commits in analyzed workspaces update code and use the model to rewrite affected feature descriptions (consumes model usage). When off, click Incremental analysis manually. Opening or switching workspaces never starts analysis.',migrationNotice:'Settings migrated: automatic updates are enabled only when both old auto-analysis and auto-feature switches were enabled. Current: {state}. Migration never analyzes or calls models.',enabled:'on',disabled:'off',updateAlongside:'Also update affected features (calls model: {model})',confirmIncremental:'Project: {project} · Commit {commit}. Update code → compare method content fingerprints → rewrite affected features with {model} and verify → publish. No pending features means no model call; never regenerate the whole tree.',confirmIncrementalCode:'Project: {project} · Commit {commit}. Update code and mark affected features pending using content fingerprints, without model calls.',afterParse:'Available after parsing',estimatedPending:'Estimated pending features',estimatedModelCalls:'Estimated model calls',sourceAuto:'Source: automatic',sourceManual:'Source: manual',queuedLatest:'New commit queued; only the latest runs after the current task',mode:'Full code computation by default; incremental updates rewrite affected features only'});
  const preciseDuration = ms => !Number.isFinite(ms)?'—':ms<1000?`${Math.max(0,Math.round(ms))} ms`:`${(Math.max(0,ms)/1000).toFixed(1)}s`;
  const formatDuration = value => `${Math.floor(Math.max(0, Number(value) || 0) / 1000)}s`;
  function tokenCount(value, chinese) {
    if (chinese && value >= 10000) return `${(value / 10000).toFixed(1)}万`;
    if (value >= 1000000 && !chinese) return `${(value / 1000000).toFixed(1)}M`;
    if (value >= 1000) return `${(value / 1000).toFixed(1)}${chinese ? '千' : 'K'}`;
    return String(value);
  }
  function modelLabel(value) { return ({ 'gpt-6.1-sol': 'GPT-6.1 Sol', 'gpt-6-sol': 'GPT-6 Sol', 'gpt-6-luna': 'GPT-6 Luna', 'gpt-6-astra': 'GPT-6 Astra', 'deepseek-flash': 'DeepSeek Flash', 'deepseek-pro': 'DeepSeek Pro' })[value] || value; }
  function modelSelection(payload, settings = payload?.settings ?? {}) {
    const catalog = payload?.catalog ?? {}, fallback = catalog.default ?? {}, groups = catalog.groups ?? [];
    const provider = settings.provider ?? fallback.provider ?? groups[0]?.id ?? '';
    const group = groups.find(item => item.id === provider);
    const model = settings.model ?? (provider === fallback.provider ? fallback.model : undefined) ?? group?.models?.[0]?.id ?? '';
    const selected = group?.models?.find(item => item.id === model);
    const reasoningEffort = settings.reasoningEffort ?? (provider === fallback.provider && model === fallback.model ? fallback.reasoningEffort : undefined) ?? selected?.reasoning?.defaultEffort ?? '';
    return { provider, model, reasoningEffort, followDefault: !settings.provider };
  }
  // Opaque sandbox events do not bubble to the parent. Keep this bridge confined
  // to our admitted srcDoc; the receiver still checks the current iframe source.
  Object.assign(zh,{resumeCodeFeatures:'代码图已是最新，本次只生成功能树',resumeCodeOnly:'代码图已是最新，本次仅核对已有结果，不调用模型',computeReused:'复用已核对代码图（不重新解析）'});
  Object.assign(en,{resumeCodeFeatures:'The code graph is current; only generate the feature tree',resumeCodeOnly:'The code graph is current; only recheck existing results, without model calls',computeReused:'Reuse verified code graph (no parsing)'});
  Object.assign(zh,{reanalyzeConfirm:'确认重新分析',sameCodeAnalysis:'代码与上次分析相同（提交 {commit}），不会有功能变化；只重算代码图并沿用功能树，不调用模型。通常只在升级了分析器或页面后才需要。'});
  Object.assign(en,{reanalyzeConfirm:'Confirm reanalysis',sameCodeAnalysis:'Code is unchanged since the last analysis (commit {commit}). No feature changes: recompute only the code graph and reuse the feature tree, without model calls. Usually needed only after analyzer or page upgrades.'});
  Object.assign(zh,{autoUpdateHint:'默认关闭。开启后，已分析过的工作区的新提交自动更新代码图；模型会看受影响功能、新增入口、受影响的上级说明（消耗模型用量）。此开关会产生模型费用。关闭后需手动分析。',confirmIncremental:'工程：{project} · 提交 {commit}。代码解析不用模型；解析后模型评估受影响功能、新增入口和受影响的上级说明，经程序核对后发布；不重建整棵树。',newEntryCount:'新增入口 {n} 个',parentReviewCount:'上级说明评估上界 {n} 次（业务域仅模块说明实际改变后调用）'});
  Object.assign(en,{autoUpdateHint:'Off by default. New commits update code, then the model reviews affected features, new entries and affected parent summaries. Model usage applies.',confirmIncremental:'Project {project} · Commit {commit}. Parse code without a model, then review affected features, new entries and affected parent summaries with the model, and verify scoped patches. Never regenerate the entire tree.',newEntryCount:'New entries: {n}',parentReviewCount:'Parent summary review upper bound: {n} (domains only when module prose changes)'});
  const frameDismissBridge = `<script>for(const type of ['pointerdown','keydown'])window.addEventListener(type,event=>{if(type==='pointerdown'||event.key==='Escape')window.parent.postMessage({source:'yuanwei-viewer',type:'dismiss-status',reason:type==='keydown'?'escape':'outside'},'*');},true);<\/script>`;
  const identitySelector = value => value;
  Object.assign(zh,{pendingCounts:'待更新 自身 {own} · 下级连带 {children}',noPlannedModel:'本次不调用模型',modelAfterParse:'解析后确定',modelSettingsHint:'需要调用模型时，请到右上角「设置」选择可用模型；也可取消同时更新，仅解析代码。',regenerateConfirm:'确认重新生成功能树'});
  Object.assign(en,{pendingCounts:'Pending: own {own} · descendant roll-ups {children}',noPlannedModel:'No model call this run',modelAfterParse:'Determined after parsing',modelSettingsHint:'For model calls, choose an available model in Settings at the top right; or uncheck feature updates for code only.',regenerateConfirm:'Confirm feature tree regeneration'});
  const buttonStyle = { color: 'inherit', background: 'transparent', border: '1px solid var(--dsw-alias-border-l2)', borderRadius: 'var(--dsw-radius-sm)', padding: '5px 9px', cursor: 'pointer', font: 'inherit' };
  Object.assign(zh, { noFeatureTree: '尚未生成功能树', generateFeatures: '生成功能树', confirmGenerateOnly: '将对 {project} 当前提交 {commit} 解析代码，调用 {model} 生成功能树，并进行程序核对；失败不回滚已发布的代码图。', generationModelUnavailable: '模型暂不可用', generateAlongside: '同时生成功能树（会调用模型：{model}）', confirmGenerateChoice: '已勾选：代码解析 + 调用 {model} 生成功能树 + 程序核对。取消勾选则只做代码解析，不调用模型。工程：{project} · 提交 {commit}', confirmCodeChoice: '未勾选：只做代码解析，不调用模型，不生成功能树。勾选后将调用模型生成功能树并由程序核对。工程：{project} · 提交 {commit}' });
  Object.assign(en, { noFeatureTree: 'No feature tree generated yet', generateFeatures: 'Generate feature tree', confirmGenerateOnly: 'Parse {project} at commit {commit}, call {model} to generate a feature tree, then verify it. Failure never rolls back the published code graph.', generationModelUnavailable: 'Model unavailable', generateAlongside: 'Also generate a feature tree (calls model: {model})', confirmGenerateChoice: 'Checked: parse code + call {model} to generate a feature tree + program verification. Uncheck for code parsing only, without a model call. Project: {project} · Commit {commit}', confirmCodeChoice: 'Unchecked: code parsing only; no model call and no new feature tree. Checking calls the model to generate and verify a tree. Project: {project} · Commit {commit}' });
  Object.assign(zh, { groupedUpdatePlan:'仅待更新功能：{groups} 批，首次调用最多 {calls} 次，输入约 {tokens} 万 tokens；缓存命中会减少，重试另计。', groupedPlan: '工程较大，将分 {groups} 组生成，预计调用模型约 {calls} 次，输入约 {tokens} 万 tokens；缓存命中 {cached} 组。失败组最多另修复一次。', groupedUnknown: '首次解析后才能确定工程规模与分组数；若超出单次预算将自动分组，逐组核对并缓存。', groupedStage: '生成功能树 {done} / {total} 组', groupedResults: '分组结果', group_queued: '排队', group_calling: '调用中', group_verifying: '核对中', group_repairing: '修复中', group_passed: '通过', group_failed: '失败', group_cached: '命中缓存', groupEntries: '入口', groupUsage: '累计模型用量', groupPartial: '通过的组已保留；失败组入口列为未归属，可再次生成以复用通过组的缓存。' });
  Object.assign(en, { groupedUpdatePlan:'Pending features only: {groups} batches, at most {calls} initial calls, about {tokens} × 10k input tokens. Cache hits reduce calls; retries are additional.', groupedPlan: 'Large project: {groups} groups, approximately {calls} model calls and {tokens} × 10k input tokens; {cached} cached groups. Failed groups may require one repair each.', groupedUnknown: 'Project size and group count become available after parsing. Inputs over budget are grouped, checked and cached.', groupedStage: 'Generate features {done} / {total} groups', groupedResults: 'Group results', group_queued: 'Queued', group_calling: 'Calling', group_verifying: 'Verifying', group_repairing: 'Repairing', group_passed: 'Passed', group_failed: 'Failed', group_cached: 'Cached', groupEntries: 'Entries', groupUsage: 'Cumulative model usage', groupPartial: 'Verified groups retained; failed entries are explicitly unassigned. Retry reuses successful caches.' });
  const panelCSS = `
    .yuanwei-panel { position:relative; box-sizing:border-box; padding-top:var(--dsh-frame-top-clearance,0px); container: yuanwei / inline-size; }
    .yuanwei-panel button:hover { background:var(--dsw-alias-interactive-bg-hover); }
    .yuanwei-panel button:focus-visible,.yuanwei-panel select:focus-visible,.yuanwei-panel input:focus-visible { outline:2px solid var(--dsw-alias-label-primary); outline-offset:-2px; }
    .yuanwei-panel button:disabled { opacity:.5; cursor:not-allowed; }
    .yuanwei-dialog { position:absolute; top:calc(54px + var(--dsh-frame-top-clearance,0px)); right:12px; z-index:4; box-sizing:border-box; width:min(440px,calc(100% - 24px)); max-height:calc(100% - 78px - var(--dsh-frame-top-clearance,0px)); overflow:auto; padding:16px; border:1px solid var(--dsw-alias-border-l2); border-radius:var(--dsw-radius-sm); color:var(--dsw-alias-label-primary); background:var(--dsw-specific-menu); box-shadow:var(--dsw-elevation-panel); backdrop-filter:var(--dsw-menu-backdrop-filter); overflow-wrap:anywhere; }
    .yuanwei-dialog h2 { margin:0; font-size:15px; }
    .yuanwei-setting { display:grid; gap:6px; margin-top:14px; }
    .yuanwei-setting select,.yuanwei-setting input { box-sizing:border-box; width:100%; min-width:0; padding:7px 8px; border:1px solid var(--dsw-alias-border-l2); border-radius:var(--dsw-radius-sm); background:var(--dsw-alias-interactive-bg-normal,transparent); color:inherit; font:inherit; }
    .yuanwei-follow-default { display:flex; align-items:center; gap:8px; margin-top:14px; cursor:pointer; }
    .yuanwei-follow-default input { margin:0; accent-color:var(--dsw-alias-label-primary); }
    .yuanwei-actions { display:flex; flex-wrap:wrap; justify-content:flex-end; gap:8px; margin-top:16px; }
    .yuanwei-notice { margin:10px 0 0; white-space:pre-wrap; overflow-wrap:anywhere; }
    .yuanwei-progress { flex-shrink:0; padding:10px 12px; border-bottom:1px solid var(--dsw-alias-border-l2); }
    .yuanwei-progress-heading { display:flex; align-items:center; justify-content:space-between; gap:12px; }
    .yuanwei-phases { display:flex; flex-wrap:wrap; gap:6px 16px; list-style:none; padding:0; margin:0 0 8px; }
    .yuanwei-phases [aria-current=step] { font-weight:600; }
    .yuanwei-phases [data-phase-state=pending] { opacity:.55; }
    .yuanwei-progress progress { width:100%; height:8px; margin:8px 0 0; accent-color:var(--dsw-alias-label-primary); }
    .yuanwei-spinner { display:inline-block; width:10px; height:10px; margin-right:6px; border:2px solid var(--dsw-alias-border-l2); border-top-color:currentColor; border-radius:50%; animation:yuanwei-spin 1s linear infinite; }
    @keyframes yuanwei-spin { to { transform:rotate(360deg); } }
    @media(prefers-reduced-motion:reduce) { .yuanwei-spinner { animation:none; } }
    .yuanwei-header { flex:0 0 48px; display:flex; align-items:center; gap:10px; padding:0 12px; border-bottom:1px solid var(--dsw-alias-border-l2); white-space:nowrap; min-width:0; overflow:visible; }
    .yuanwei-icon-button{width:32px;height:32px;display:inline-flex;align-items:center;justify-content:center;padding:0!important;border:1px solid transparent!important;background:transparent;color:inherit;border-radius:8px;flex-shrink:0;-webkit-app-region:no-drag}.yuanwei-icon-button:hover{background:var(--dsw-alias-interactive-bg-hover)}.yuanwei-icon-button.is-active{color:var(--dsw-alias-label-link);background:var(--dsw-alias-interactive-bg-hover)}
    .yuanwei-progress-anchor>.yuanwei-primary{border-radius:6px 0 0 6px}.yuanwei-panel button.yuanwei-split{padding:0 8px!important;border-left:0!important;border-radius:0 6px 6px 0;display:flex;align-items:center;justify-content:center}.yuanwei-split svg{width:12px;height:12px}
    .yuanwei-analysis-menu{position:absolute;right:84px;top:calc(50px + var(--dsh-frame-top-clearance,0px));z-index:18;width:min(350px,calc(100% - 24px));padding:6px;border:1px solid var(--dsw-alias-border-l2);border-radius:8px;background:rgb(from var(--dsw-specific-menu,#fff) r g b / 1);color:var(--dsw-alias-label-primary);box-shadow:var(--dsw-elevation-panel)}.yuanwei-analysis-menu button{display:block;width:100%;text-align:left;padding:9px 10px;border:0;background:transparent;border-radius:6px;color:inherit}.yuanwei-analysis-menu button:hover,.yuanwei-analysis-menu button:focus-visible{background:var(--dsw-alias-interactive-bg-hover)}.yuanwei-analysis-menu small{display:block;white-space:normal;margin-top:4px;color:var(--dsw-alias-label-secondary)}
    .yuanwei-heading { display:flex; align-items:center; gap:6px; flex-shrink:0; font-weight:600; }
    .yuanwei-workspace { min-width:100px; max-width:240px; width:20%; padding:5px 8px; font:inherit; color:inherit; background:var(--dsw-alias-interactive-bg-normal,transparent); border:1px solid var(--dsw-alias-border-l2); border-radius:var(--dsw-radius-sm); }
    .yuanwei-status { flex:1; min-width:0; }
    .yuanwei-status-summary { display:flex; align-items:center; gap:8px; width:100%; height:34px; overflow:hidden; white-space:nowrap; text-align:left; }
    .yuanwei-details-heading { display:flex; align-items:center; justify-content:space-between; gap:12px; }
    .yuanwei-status-summary,.yuanwei-details { -webkit-app-region:no-drag; }
    .yuanwei-status-summary>* { flex-shrink:0; }
    .yuanwei-status-label { display:flex; min-width:0; overflow:hidden; flex-shrink:1; }.yuanwei-status-core{min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.yuanwei-status-auto{flex-shrink:0;white-space:nowrap}
    .yuanwei-details { position:absolute; top:calc(48px + var(--dsh-frame-top-clearance,0px)); left:12px; right:12px; z-index:3; max-height:calc(100% - 108px); overflow:auto; padding:12px; border:1px solid var(--dsw-alias-border-l2); border-radius:var(--dsw-radius-sm); background:var(--dsw-specific-menu); color:var(--dsw-alias-label-primary); box-shadow:var(--dsw-elevation-panel); backdrop-filter:var(--dsw-menu-backdrop-filter); white-space:normal; }
    .yuanwei-header>button { flex-shrink:0; }
    .yuanwei-progress-anchor>.yuanwei-primary:disabled { pointer-events:none; }
    .yuanwei-progress-anchor { display:inline-flex; flex-shrink:0; -webkit-app-region:no-drag; }
    .yuanwei-progress-anchor:focus-visible { outline:2px solid var(--dsw-alias-label-primary); outline-offset:2px; }
    .yuanwei-progress-popover { position:absolute; right:12px; top:calc(48px + var(--dsh-frame-top-clearance,0px)); z-index:5; width:min(460px,calc(100% - 24px)); max-height:calc(100% - 160px); box-sizing:border-box; overflow:auto; padding:14px; border:1px solid var(--dsw-alias-border-l2); border-radius:var(--dsw-radius-sm); background:var(--dsw-specific-menu); color:var(--dsw-alias-label-primary); box-shadow:var(--dsw-elevation-panel); backdrop-filter:var(--dsw-menu-backdrop-filter); white-space:normal; overflow-wrap:anywhere; }
    .yuanwei-progress-page {position:absolute;z-index:12;inset:calc(52px + var(--dsh-frame-top-clearance,0px)) 0 0;overflow:auto;overscroll-behavior:contain;box-sizing:border-box;background:rgb(from var(--dsw-specific-menu,#fff) r g b / 1);color:var(--dsw-alias-label-primary,#17212d);}.yuanwei-progress-page .ap-page {min-height:100%;}
    .yuanwei-progress-panel {position:absolute;z-index:12;inset:64px 12px 12px;max-width:1000px;margin-left:auto;padding:16px;display:flex;flex-direction:column;gap:10px;overflow:auto;box-sizing:border-box;border:1px solid var(--dsw-alias-border-l2);border-radius:var(--dsw-radius-sm);background:var(--dsw-specific-menu);box-shadow:var(--dsw-elevation-panel);color:var(--dsw-alias-label-primary);}
    .yuanwei-progress-panel header {display:flex;align-items:center;justify-content:space-between;}
    .yuanwei-progress-panel progress {width:100%;flex-shrink:0;}
    .yuanwei-progress-panel dl {display:grid;grid-template-columns:repeat(auto-fit,minmax(140px,1fr));gap:8px;margin:0;}
    .yuanwei-progress-panel dt {font-size:12px;opacity:.8;}
    .yuanwei-progress-panel dd {margin:2px 0;}
    .yuanwei-progress-table {max-height:42vh;min-height:70px;overflow:auto;flex-shrink:0;}
    .yuanwei-progress-panel table {width:100%;border-collapse:collapse;font-size:12px;}
    .yuanwei-progress-panel th {position:sticky;top:0;background:var(--dsw-specific-menu);text-align:left;}
    .yuanwei-progress-panel th,.yuanwei-progress-panel td {padding:6px;border-bottom:1px solid var(--dsw-alias-border-l2);overflow-wrap:anywhere;vertical-align:top;}
    .yuanwei-progress-panel,.yuanwei-progress-popover {background:#fff;color:#17212d;background:rgb(from var(--dsw-specific-menu,#fff) r g b / 1);color:var(--dsw-alias-label-primary,#17212d);backdrop-filter:none;}
    .yuanwei-dialog,.yuanwei-details,.yuanwei-progress-panel,.yuanwei-progress-popover {background:#fff;color:#17212d;background:rgb(from var(--dsw-specific-menu,#fff) r g b / 1);color:rgb(from var(--dsw-alias-label-primary,#17212d) r g b / 1);backdrop-filter:none;}
    .yuanwei-dialog .yuanwei-notice,.yuanwei-details .yuanwei-notice,.yuanwei-progress-popover .yuanwei-notice,.yuanwei-progress-panel .yuanwei-notice {color:inherit;}
    .yuanwei-dialog select,.yuanwei-dialog option {background:rgb(from var(--dsw-specific-menu,#fff) r g b / 1);color:inherit;}
    .yuanwei-progress-panel th {background:inherit;background:rgb(from var(--dsw-specific-menu,#fff) r g b / 1);color:inherit;}
    .yuanwei-progress-popover h3 { font-size:14px; margin:0 0 10px; }
    .yuanwei-progress-popover p { margin:8px 0; }
    .yuanwei-empty { padding:32px clamp(16px,5vw,64px); flex:1; min-height:0; overflow:auto; }
    .yuanwei-empty h2 { font-size:24px; line-height:1.4; margin:0 0 12px; }
    /* Fixed ink/surface pairs stay legible when host theme tokens invert independently. */
    .yuanwei-panel button.yuanwei-primary { background:#f9fafb!important; color:#111827!important; border-color:#9ca3af!important; opacity:1!important; font-weight:600!important; padding:10px 16px!important; }
    .yuanwei-panel button.yuanwei-primary:hover { background:#e5e7eb!important; }
    .yuanwei-panel button.yuanwei-primary:disabled { background:#d1d5db!important; color:#374151!important; opacity:1!important; }
    .yuanwei-shortcuts { display:flex; flex-wrap:wrap; gap:8px; margin-bottom:24px; }
    .yuanwei-issue-group { margin-top:10px; padding:8px 10px; border:1px solid var(--dsw-alias-border-l2); border-radius:var(--dsw-radius-sm); }
    .yuanwei-issue-group h4 { margin:0 0 6px; font-size:12px; }
    .yuanwei-issue-group ol { margin:0; padding-left:20px; }
    .yuanwei-issue-group li+li { margin-top:10px; }
    .yuanwei-issue-group p { margin:4px 0; }
    .yuanwei-issue-group dl { display:grid; grid-template-columns:auto minmax(0,1fr); gap:4px 8px; margin:4px 0; }
    .yuanwei-issue-group dd { margin:0; }
    .yuanwei-frame { display:block; width:100%; height:100%; min-height:0; flex:1 1 0; border:0; background:transparent; }
    @media(max-width:900px) { .yuanwei-header { gap:6px; padding-inline:8px; } .yuanwei-workspace { max-width:160px; } }
    @container yuanwei (max-width:780px) {
      .yuanwei-header { display:grid; grid-template-columns:minmax(0,1fr) auto auto auto; flex:0 0 auto; gap:6px; padding:8px; overflow:visible; }
      .yuanwei-icon-button{width:32px;height:32px;display:inline-flex;align-items:center;justify-content:center;padding:0!important;border:1px solid transparent!important;background:transparent;color:inherit;border-radius:8px;flex-shrink:0;-webkit-app-region:no-drag}.yuanwei-icon-button:hover{background:var(--dsw-alias-interactive-bg-hover)}.yuanwei-icon-button.is-active{color:var(--dsw-alias-label-link);background:var(--dsw-alias-interactive-bg-hover)}
    .yuanwei-progress-anchor>.yuanwei-primary{border-radius:6px 0 0 6px}.yuanwei-panel button.yuanwei-split{padding:0 8px!important;border-left:0!important;border-radius:0 6px 6px 0;display:flex;align-items:center;justify-content:center}.yuanwei-split svg{width:12px;height:12px}
    .yuanwei-analysis-menu{position:absolute;right:84px;top:calc(50px + var(--dsh-frame-top-clearance,0px));z-index:18;width:min(350px,calc(100% - 24px));padding:6px;border:1px solid var(--dsw-alias-border-l2);border-radius:8px;background:rgb(from var(--dsw-specific-menu,#fff) r g b / 1);color:var(--dsw-alias-label-primary);box-shadow:var(--dsw-elevation-panel)}.yuanwei-analysis-menu button{display:block;width:100%;text-align:left;padding:9px 10px;border:0;background:transparent;border-radius:6px;color:inherit}.yuanwei-analysis-menu button:hover,.yuanwei-analysis-menu button:focus-visible{background:var(--dsw-alias-interactive-bg-hover)}.yuanwei-analysis-menu small{display:block;white-space:normal;margin-top:4px;color:var(--dsw-alias-label-secondary)}
    .yuanwei-heading { grid-column:1; grid-row:1; min-width:0; }
      .yuanwei-header>[data-yuanwei-start-analysis],.yuanwei-header>.yuanwei-progress-anchor { grid-column:2; grid-row:1; }
      .yuanwei-header>[data-yuanwei-open-progress] {grid-column:3;grid-row:1;}
      .yuanwei-header>button:last-child { grid-column:4; grid-row:1; }
      .yuanwei-analysis-menu{top:calc(54px + var(--dsh-frame-top-clearance,0px));right:8px}
      .yuanwei-progress-page {top:calc(138px + var(--dsh-frame-top-clearance,0px));}
      .yuanwei-workspace { grid-column:1/-1; grid-row:2; width:100%; min-width:0; max-width:none; }
      .yuanwei-status { grid-column:1/-1; grid-row:3; min-width:0; }
      .yuanwei-details { top:calc(138px + var(--dsh-frame-top-clearance,0px)); max-height:calc(100% - 162px); }
    }
  `;
  Object.assign(zh,{pickerUnavailable:'DSH 工程选择器暂不可用或未挂载；请手动填写工程绝对路径，再点击「绑定工程」。',pickerInvalid:'所选 DSH 工作区已不可用或没有本机路径；请手动填写工程绝对路径。',moreAnalysis:'更多分析方式',fullReanalysis:'全量重新分析',incrementalMenuHint:'只更新新提交影响的部分；有待更新说明时可能调用模型',fullMenuHint:'重新解析整个工程并重建功能树',autoOn:'开',autoOff:'关',selectedModel:'所选模型',confirmFullReanalysis:'确认全量重新分析'});
  Object.assign(en,{pickerUnavailable:'The DSH workspace picker is unavailable. Enter the absolute project path and click Bind project.',pickerInvalid:'The selected workspace is unavailable or has no local path. Enter the absolute project path.',moreAnalysis:'More analysis options',fullReanalysis:'Full reanalysis',incrementalMenuHint:'Update changed parts; pending descriptions may use a model',fullMenuHint:'Parse the whole project and rebuild the feature tree',autoOn:'On',autoOff:'Off',selectedModel:'the selected model',confirmFullReanalysis:'Confirm full reanalysis'});
  Object.assign(zh,{forceCode:'强制重算代码（保留功能树）',forceCodeHint:'跳过代码复用，重新解析全部代码；保留功能树，不调用模型',confirmForceCode:'确认强制重算代码',confirmForceCodeText:'工程：{project} · 提交 {commit}。强制重新解析全部代码并核对已有功能树；保留功能说明，将受影响项标为待更新，不调用模型。'});
  Object.assign(en,{forceCode:'Force code recomputation (keep feature tree)',forceCodeHint:'Bypass code reuse and parse all code; keep the tree without model calls',confirmForceCode:'Confirm forced code recomputation',confirmForceCodeText:'Project: {project} · Commit {commit}. Force a complete code parse and verify the existing feature tree. Keep descriptions and mark affected items pending, without model calls.'});
  const icon=kind=>h('svg',{width:18,height:18,viewBox:'0 0 24 24',fill:'none',stroke:'currentColor',strokeWidth:1.8,strokeLinecap:'round',strokeLinejoin:'round','aria-hidden':true},...(kind==='progress'?[h('path',{d:'M4 20V10M10 20V4M16 20v-7M22 20H2'})]:kind==='chevron'?[h('path',{d:'M6 9l6 6 6-6'})]:[h('circle',{cx:12,cy:12,r:3}),h('path',{d:'M12 3v3m0 12v3M3 12h3m12 0h3M5.6 5.6l2.1 2.1m8.6 8.6 2.1 2.1M5.6 18.4l2.1-2.1m8.6-8.6 2.1-2.1'}),h('circle',{cx:12,cy:12,r:7})]));
  const isSafeRoute = route => typeof route === 'string' && route.length >= 2 && route.length <= 8192 && !/[\u0000-\u0020\u007f]/.test(route) && /^#[a-z][a-z0-9-]*(?:[/?][^\s]*)?$/i.test(route);
  // The supplied monochrome navigation mark inherits Sidebar selection/hover colors.
  function NavIcon({ size = 16 }) {
    return h('svg', { width: size, height: size, viewBox: '0 0 24 24', fill: 'none', stroke: 'currentColor', strokeWidth: 1.6, strokeLinecap: 'round', strokeLinejoin: 'round', 'aria-hidden': true },
      h('path', { d: 'M3 6.5 9 4l6 2.5L21 4v13.5L15 20l-6-2.5L3 20Z' }),
      h('path', { d: 'M9 4v13.5' }),
      h('path', { d: 'M15 6.5V20' }),
      h('path', { d: 'M5.5 15.5 9 13.5l3 1.5 3.6-3.8' }),
      h('circle', { cx: 17.2, cy: 9.6, r: 1.9 }));
  }
  class PanelErrorBoundary extends React.Component {
    constructor(props) { super(props); this.state = { error: null }; }
    static getDerivedStateFromError(error) {
      let reason = 'Unknown panel error';
      try { if (typeof error?.message === 'string') reason = `${error.name || 'Error'}: ${error.message}`.slice(0, 400); } catch { /* fail closed */ }
      return { error: reason };
    }
    render() {
      if (!this.state.error) return this.props.children;
      const label = key => { try { return this.props.t?.(key) || zh[key]; } catch { return zh[key]; } };
      return h('section', { 'data-yuanwei-error': true, role: 'alert', style: { padding: 16, color: 'inherit', overflowWrap: 'anywhere' } },
        h('h3', null, label('panelError')), h('pre', { style: { whiteSpace: 'pre-wrap', font: 'inherit' } }, this.state.error),
        h('p', null, label('errorHint')), h('button', { type: 'button', style: buttonStyle, onClick: () => this.setState({ error: null }) }, label('retry')));
    }
  }
  async function api(workspaceId, file, body, signal, asText = false) {
    const [resource, query = ''] = file.split('?'), params = new URLSearchParams(query);
    const suffix = ['session', 'version', 'regenerate', 'update', 'generate','retry','full'].filter(key => params.has(key)).map(key => `&${key}=${encodeURIComponent(params.get(key))}`).join('');
    const url = `/api/yuanwei?workspace=${encodeURIComponent(workspaceId)}&file=${encodeURIComponent(resource)}${suffix}`;
    const controller = new AbortController(), cancel = () => controller.abort();
    // Preview includes bounded proof validation and preparation; cancellation waits
    // for owned workers to drain. Neither is a 15-second status request.
    const timeoutMs = ['analysis-preview.json','analyze'].includes(resource) ? 240000 : resource === 'analysis-cancel' ? 120000 : asText ? 60000 : 15000;
    let timedOut = false;
    const timer = setTimeout(() => { timedOut = true; cancel(); }, timeoutMs); signal?.addEventListener('abort', cancel, { once: true });
    if (signal?.aborted) cancel();
    try {
      // DSH handles this exact endpoint through its supported Web/Desktop request transport.
      const response = await fetch(url, { credentials: 'same-origin', cache: 'no-store', ...(resource==='view-preferences.json'?{keepalive:true}:{}), signal: controller.signal, ...(body === undefined ? {} : { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }) });
      const value = asText ? await response.text() : await response.json();
      if (!response.ok) {const error=new Error(!asText && value?.error || `HTTP ${response.status}`);if(!asText && Array.isArray(value?.projectCandidates))error.projectCandidates=value.projectCandidates.slice(0,64).filter(item=>typeof item?.root==='string' && typeof item?.label==='string');throw error;} return value;
    } catch (error) {
      if (timedOut && !signal?.aborted) throw new Error(resource === 'analysis-cancel' ? '取消请求仍在等待任务退出，请查看进度状态；无需重复开始分析。' : resource === 'analysis-preview.json' ? '大工程预览准备超时，请稍后重试；未启动代码分析或模型调用。' : '无法连接按图寻源：请求超时，请刷新进度确认实际状态后重试。');
      throw error;
    } finally { clearTimeout(timer); signal?.removeEventListener('abort', cancel); }
  }
  function serialPoll(task, initialDelay = 2000) {
    let closed = false, pending = false, timer = null, delay = 2000, lastStart = -Infinity, nextAllowed = Date.now() + initialDelay;
    const schedule = () => {
      if (closed || pending || timer !== null) return;
      timer = setTimeout(() => { timer = null; void tick(); }, Math.max(0, nextAllowed - Date.now()));
    };
    const tick = async () => {
      if (closed || pending) return;
      if (Date.now() < nextAllowed) { schedule(); return; }
      pending = true; lastStart = Date.now();
      try { await task(); delay = 2000; } catch { delay = Math.min(60000, delay * 2); }
      finally { pending = false; nextAllowed = Math.max(lastStart + 2000, Date.now() + delay); schedule(); }
    };
    if (initialDelay === 0) void tick(); else schedule();
    return {
      wake: schedule,
      reset() { delay = 2000; nextAllowed = Math.max(lastStart + 2000, Date.now() + 2000); if (timer !== null) clearTimeout(timer); timer = null; schedule(); },
      dispose() { closed = true; if (timer !== null) clearTimeout(timer); timer = null; },
    };
  }

  return { inject: ['slots', 'layout', 'sidebarRight', 'workspaces', 'locale', 'uiWorkspace'], apply(ctx) {
    const t = ctx.locale.bind(NS);
    // Public plugin-owned memory only: shared across main-page remounts, never DSH storage.
    // main selection unmounts the conversation, so capture its workspace while mounted.
    let chosenWorkspaceId, activeWorkspaceId, activeSessionId;
    const captureWorkspace = () => {
      const sessionId = ctx.sidebarRight.mounted.getSnapshot();
      if (sessionId) { activeSessionId = sessionId; activeWorkspaceId = undefined; }
      const workspace = ctx.workspaces.list.getSnapshot().items.find(w => w.sessionIds.includes(activeSessionId));
      if (workspace) activeWorkspaceId = workspace.workspaceId;
    };
    ctx.effect(() => {
      captureWorkspace();
      const subscriptions = [ctx.sidebarRight.mounted.subscribe(captureWorkspace), ctx.workspaces.list.subscribe(captureWorkspace)];
      return () => { for (const unsubscribe of subscriptions) unsubscribe(); };
    });
    // Migrate only our obsolete page kind through the public mounted-session API.
    // A saved session is cleaned when visited. Never read/write DSH layout storage.
    const retireLegacyTabs = () => {
      const sessionId = ctx.sidebarRight.mounted.getSnapshot();
      if (!sessionId) return;
      for (const tab of ctx.sidebarRight.openTabs.getSnapshot()) {
        if (tab.kind !== 'yuanwei' || tab.sessionId !== sessionId || ctx.sidebarRight.mounted.getSnapshot() !== sessionId) continue;
        try { ctx.sidebarRight.close(tab.tabId); } catch { /* React may not have adopted this session yet; retry on the normal poll. */ }
      }
    };
    ctx.effect(() => {
      let timer;
      const schedule = () => {
        const sessionId = ctx.sidebarRight.mounted.getSnapshot();
        if (!sessionId || !ctx.sidebarRight.openTabs.getSnapshot().some(tab => tab.kind === 'yuanwei' && tab.sessionId === sessionId)) return;
        if (timer === undefined) timer = setTimeout(() => { timer = undefined; retireLegacyTabs(); }, 0);
      };
      const subscriptions = [ctx.sidebarRight.mounted.subscribe(schedule), ctx.sidebarRight.openTabs.subscribe(schedule)];
      schedule();
      return () => { clearTimeout(timer); for (const unsubscribe of subscriptions) unsubscribe(); };
    });
    const lastRoutes = new Map(),viewPreferenceWrites=new Map();
    const rememberRoute = (owner, checkpoint) => { lastRoutes.delete(owner); lastRoutes.set(owner, checkpoint); if (lastRoutes.size > 128) lastRoutes.delete(lastRoutes.keys().next().value); };
    // A run's origin is separate from temporary publication/recovery routes.
    const analysisOrigins=new Map(),originRuns=new Map();
    const safeOrigin=value=>{if(!value||!isSafeRoute(value.route))return null;const out={route:value.route};if(value.state!==undefined){if(typeof value.state?.detailOpen!=='boolean')return null;out.state={detailOpen:value.state.detailOpen};}if(Array.isArray(value.featurePath)&&value.featurePath.length<=16&&value.featurePath.every(x=>typeof x==='string'&&x.length<=256))out.featurePath=[...value.featurePath];return out;};
    const pinOrigin=(owner,value,runId=null)=>{const safe=safeOrigin(value);if(!safe)return;analysisOrigins.delete(owner);analysisOrigins.set(owner,safe);originRuns.set(owner,runId);if(analysisOrigins.size>32){const first=analysisOrigins.keys().next().value;analysisOrigins.delete(first);originRuns.delete(first);}};
    ctx.effect(() => () => {lastRoutes.clear();analysisOrigins.clear();originRuns.clear();});
    function Body({ useWorkspaceList, renderFactorySlot, t }) {
      // Observable slot hooks require a selector. Explicit selection survives main navigation.
      const list = useWorkspaceList(identitySelector);
      const [selectedWorkspaceId, setSelectedWorkspaceId] = React.useState(() => chosenWorkspaceId ?? activeWorkspaceId ?? list.items[0]?.workspaceId);
      const automaticSelection = React.useRef(!chosenWorkspaceId), defaultSessionId = React.useRef(activeSessionId), availableWorkspaces = React.useRef(list.items); availableWorkspaces.current = list.items;
      const texts = React.useRef(t); texts.current = t;
      const workspace = list.items.find(w => w.workspaceId === (selectedWorkspaceId ?? activeWorkspaceId)); const workspaceId = workspace?.workspaceId;
      const selectWorkspace = id => { automaticSelection.current = false; chosenWorkspaceId = id; setSelectedWorkspaceId(id); };
      const [snapshot, setSnapshot] = React.useState(null), [error, setError] = React.useState(''), [statusError, setStatusError] = React.useState(''), [graphError, setGraphError] = React.useState('');
      const [choosing, setChoosing] = React.useState(false), [root, setRoot] = React.useState(''), [busy, setBusy] = React.useState(false), [picker, setPicker] = React.useState(false), [projectChoices,setProjectChoices] = React.useState([]);
      const [graphDocument, setGraphDocument] = React.useState(null), [graphAttempt, setGraphAttempt] = React.useState(0);
      const pickerAnchorRef=React.useRef(null),rootInputRef=React.useRef(null),pickerOwner=React.useRef(null);
      function openWorkspacePicker(event){setChoosing(true);setError('');if(typeof renderFactorySlot!=='function'){setPicker(false);setError(t('pickerUnavailable'));rootInputRef.current?.focus();return;}pickerAnchorRef.current=event?.currentTarget??pickerAnchorRef.current;if(!pickerAnchorRef.current){setError(t('pickerUnavailable'));return;}pickerOwner.current=workspaceId;setPicker(true);}
      function workspacePicker(){if(!picker)return null;const owner=workspaceId;try{return renderFactorySlot('workspace.picker',{open:true,anchorRef:pickerAnchorRef,selectedId:workspaceId,onClose:()=>{if(pickerOwner.current===owner){setPicker(false);pickerOwner.current=null;}},onPick:id=>{if(pickerOwner.current!==owner)return;setPicker(false);pickerOwner.current=null;const chosen=ctx.workspaces.list.getSnapshot().items.find(w=>w.workspaceId===id);if(typeof chosen?.path==='string'&&chosen.path){setRoot(chosen.path);setChoosing(true);setError('');rootInputRef.current?.focus();}else setError(t('pickerInvalid'));}})??h('p',{role:'alert'},t('pickerUnavailable'));}catch{return h('p',{role:'alert'},t('pickerUnavailable'));}}
      React.useEffect(()=>{pickerOwner.current=null;setPicker(false);},[workspaceId]);
      const anchorRef = React.useRef(null), generation = React.useRef(0), statusEpoch = React.useRef(0), requests = React.useRef(new Set()), graphNeedsRetry = React.useRef(false);
      const iframeRef = React.useRef(null), frameLife = React.useRef(null);
      const [frameRevision, setFrameRevision] = React.useState(0), [frameIssue, setFrameIssue] = React.useState('');
      const [expandedStatus, setExpandedStatus] = React.useState(null);
      const [progressPanel,setProgressPanel]=React.useState(null);
      const [progressData,setProgressData]=React.useState(null),[progressPageUI,setProgressPageUI]=React.useState(null);
      const [analysisMenu,setAnalysisMenu]=React.useState(null),analysisMenuRef=React.useRef(null),analysisMenuButtonRef=React.useRef(null);
      const [settingsDialog, setSettingsDialog] = React.useState(null), [settingsNotice, setSettingsNotice] = React.useState(null);
      const settingsButtonRef = React.useRef(null), settingsDialogRef = React.useRef(null), settingsRequest = React.useRef(null);
      const visibleSettings = settingsDialog?.workspaceId === workspaceId ? settingsDialog : null;
      function closeSettings(restoreFocus = true) {
        settingsRequest.current?.abort(); settingsRequest.current = null; setSettingsDialog(null);
        if (restoreFocus) settingsButtonRef.current?.focus();
      }
      React.useEffect(() => {
        setSettingsDialog(null); setSettingsNotice(null);
        return () => { settingsRequest.current?.abort(); settingsRequest.current = null; };
      }, [workspaceId]);
      React.useEffect(() => {
        if (!visibleSettings) return;
        const key = event => { if (event.key === 'Escape') { event.preventDefault?.(); closeSettings(); } };
        window.addEventListener('keydown', key, true);
        settingsDialogRef.current?.querySelector('select,button')?.focus();
        return () => window.removeEventListener('keydown', key, true);
      }, [!!visibleSettings]);
      async function openSettings() {
        if (!workspaceId) return;
        setProgressPanel(null);setAnalysisMenu(null);closeDetails(); closeAnalysisPreview(false); closeSettings(false); setSettingsNotice(null);
        const request = new AbortController(), gen = generation.current; settingsRequest.current = request; requests.current.add(request);
        setSettingsDialog({ workspaceId, phase: 'loading' });
        try {
          const [payload, preferences] = await Promise.all([api(workspaceId, 'settings.json', undefined, request.signal), api(workspaceId, 'preferences.json', undefined, request.signal)]);
          if (settingsRequest.current === request && generation.current === gen) setSettingsDialog({ workspaceId, phase: 'ready', payload, migrationNotice:preferences.migrationNotice, draft: { ...modelSelection(payload), autoIncrementalUpdate: preferences.autoIncrementalUpdate === true,modelConcurrency:preferences.modelConcurrency??2,initialConcurrency:preferences.modelConcurrency??2 } });
          if(preferences.migrationNotice&&settingsRequest.current===request&&generation.current===gen){try{await api(workspaceId,'preferences.json',{ackMigration:true},request.signal);}catch{/* A failed acknowledgment keeps the server notice for the next settings visit. */}}
        } catch (cause) {
          if (settingsRequest.current === request && generation.current === gen) setSettingsDialog({ workspaceId, phase: 'error', error: cause.message || texts.current('settingsError') });
        } finally { request.abort(); requests.current.delete(request); if (settingsRequest.current === request) settingsRequest.current = null; }
      }
      function updateSettings(patch) { setSettingsDialog(value => value?.workspaceId === workspaceId ? { ...value, error: '', draft: { ...value.draft, ...patch } } : value); }
      async function saveSettings() {
        if (!visibleSettings?.draft || visibleSettings.phase !== 'ready') return;
        const draft = visibleSettings.draft;
        const model = visibleSettings.payload?.catalog?.groups?.find(group => group.id === draft.provider)?.models?.find(item => item.id === draft.model);
        if (!draft.followDefault && (!model || (draft.reasoningEffort && !model.reasoning?.efforts?.some(effort => effort.id === draft.reasoningEffort)))) { setSettingsDialog(value => ({ ...value, error: texts.current('unavailableModel') })); return; }
        const request = new AbortController(), gen = generation.current; settingsRequest.current = request; requests.current.add(request);
        setSettingsDialog(value => ({ ...value, phase: 'saving', error: '' }));
        try {
          await api(workspaceId, 'settings.json', { ...(!draft.followDefault ? { provider: draft.provider, model: draft.model, ...(draft.reasoningEffort ? { reasoningEffort: draft.reasoningEffort } : {}) } : {}) }, request.signal);
          if (request.signal.aborted || settingsRequest.current !== request || generation.current !== gen) return;
          await api(workspaceId, 'preferences.json', { autoIncrementalUpdate: draft.autoIncrementalUpdate === true,...(draft.modelConcurrency!==draft.initialConcurrency?{modelConcurrency:draft.modelConcurrency}:{}) }, request.signal);
          if (settingsRequest.current === request && generation.current === gen) { setSnapshot(value => value?.workspaceId === workspaceId ? { ...value, value: { ...value.value, autoIncrementalUpdate: draft.autoIncrementalUpdate === true, autoUpdate: draft.autoIncrementalUpdate === true } } : value); settingsRequest.current = null; closeSettings(); setSettingsNotice({ workspaceId, text: texts.current('settingsSaved') }); }
        } catch (cause) {
          if (settingsRequest.current === request && generation.current === gen) setSettingsDialog(value => ({ ...value, phase: 'ready', error: cause.message || texts.current('settingsError') }));
        } finally { requests.current.delete(request); if (settingsRequest.current === request) settingsRequest.current = null; }
      }
      const statusButtonRef = React.useRef(null), statusDetailsRef = React.useRef(null), detailsOpenRef = React.useRef(false);
      function closeDetails(restoreFocus = false) { const wasOpen = detailsOpenRef.current; detailsOpenRef.current = false; setExpandedStatus(null); if (restoreFocus && wasOpen) statusButtonRef.current?.focus(); }
      // Owner tags hide another workspace/root before effects run or HTML arrives.
      const status = snapshot && snapshot.workspaceId === workspaceId ? snapshot.value : null;
      const panelOpen=!!progressPanel&&progressPanel.workspaceId===workspaceId&&progressPanel.root===status?.root;
      const showProgressPanel=()=>{setAnalysisMenu(null);closeDetails();closeSettings(false);closeAnalysisPreview(false);setProgressPanel({workspaceId,root:status?.root});};
      const hideProgressPanel=()=>{setProgressPanel(null);statusButtonRef.current?.focus();};
      React.useEffect(()=>{if(!panelOpen)return;const key=e=>{if(globalThis.TraqenAnalysisProgress.canClose(e)){e.preventDefault?.();hideProgressPanel();}};window.addEventListener('keydown',key,true);return()=>window.removeEventListener('keydown',key,true);},[panelOpen]);
      const detailsOpen = !!expandedStatus && expandedStatus.workspaceId === workspaceId && expandedStatus.root === status?.root; detailsOpenRef.current = detailsOpen;
      const [analysisPreview, setAnalysisPreview] = React.useState(null), [analysisAction, setAnalysisAction] = React.useState(null), [analysisError, setAnalysisError] = React.useState(null);
      const analysisButtonRef = React.useRef(null), analysisDialogRef = React.useRef(null), previewRequest = React.useRef(null), analysisActionRequest = React.useRef(null), analysisReturnFocus = React.useRef(null);
      const headCommit = status?.desiredCommit ?? status?.headCommit ?? status?.head ?? status?.currentCommit ?? status?.commit;
      const analysisOwner = JSON.stringify([workspaceId, status?.root, headCommit, status?.analyzedCommit, status?.graphVersion]);
      const analysisOwnerRef = React.useRef(analysisOwner); analysisOwnerRef.current = analysisOwner;
      const visiblePreview = analysisPreview?.owner === analysisOwner ? analysisPreview : null, visibleAction = analysisAction?.owner === analysisOwner ? analysisAction : null;
      const menuOpen=analysisMenu===analysisOwner;
      React.useEffect(()=>{setAnalysisMenu(null);},[analysisOwner]);
      React.useEffect(()=>{if(!menuOpen)return;analysisMenuRef.current?.querySelector('[role="menuitem"]:not(:disabled)')?.focus();const outside=e=>{if(!analysisMenuRef.current?.contains(e.target)&&!analysisMenuButtonRef.current?.contains(e.target))setAnalysisMenu(null);},key=e=>{if(e.key==='Escape'){e.preventDefault?.();setAnalysisMenu(null);analysisMenuButtonRef.current?.focus();}};window.addEventListener('pointerdown',outside,true);window.addEventListener('keydown',key,true);return()=>{window.removeEventListener('pointerdown',outside,true);window.removeEventListener('keydown',key,true);};},[menuOpen]);
      const visibleAnalysisError = analysisError?.owner === analysisOwner ? analysisError.message : '';
      const previewRef = React.useRef(null); previewRef.current = visiblePreview;
      const analysis = status?.analysis, analysisRunning = analysis?.state === 'running', analysisPending = !!visibleAction || analysisRunning;
      const canAnalyze = !!workspaceId && !!status?.root && !busy && !analysisPending;
      const progressOwner=JSON.stringify([workspaceId,status?.root]);
      const visibleProgressData=progressData?.owner===progressOwner?progressData:null;
      const visibleProgressUI=progressPageUI?.owner===progressOwner?progressPageUI.value:{tab:'overview'};
      React.useEffect(()=>{
        if(!panelOpen||!workspaceId||!status?.root)return;
        const request=new AbortController(),gen=generation.current,owner=progressOwner;requests.current.add(request);
        setProgressData(old=>old?.owner===owner?{...old,loading:true,error:''}:{owner,runs:[],loading:true});
        const pending=!analysisRunning&&status.hasFeatureTree!==false&&((analysis?.featurePendingCount??0)>0||(analysis?.newEntryCount??0)>0);
        void api(workspaceId,'runs.json',undefined,request.signal).then(history=>{
          if(request.signal.aborted||generation.current!==gen)return;
          if(history?.workspaceId!==workspaceId||!Array.isArray(history.runs))throw Error('运行记录响应不匹配');
          setProgressData(old=>({...(old?.owner===owner?old:{}),owner,runs:history.runs,loading:false,error:history.error||''}));
        }).catch(()=>{if(!request.signal.aborted&&generation.current===gen)setProgressData(old=>({...(old?.owner===owner?old:{owner,runs:[]}),loading:false,error:'运行记录读取失败；原文件未覆盖'}));}).finally(()=>{if(!pending)requests.current.delete(request);});
        if(pending)void api(workspaceId,'analysis-preview.json?update=1',undefined,request.signal).then(estimate=>{if(!request.signal.aborted&&generation.current===gen)setProgressData(old=>old?.owner===owner?{...old,estimate}:old);}).catch(()=>{}).finally(()=>requests.current.delete(request));
        return()=>{request.abort();requests.current.delete(request);};
      },[panelOpen,progressOwner,status?.runHistoryRevision,analysisRunning,status?.graphVersion,analysis?.featurePendingCount,analysis?.newEntryCount]);
      function progressAction(action,value){
        if(action==='stop'){void runAnalysis(true);return;}
        if(action==='reason'){setProgressPageUI({owner:progressOwner,value:{...visibleProgressUI,tab:'current'}});return;}
        if(action==='retry'){hideProgressPanel();void openAnalysisPreview('retry',statusButtonRef.current);}
      }
      const navigationOwner=JSON.stringify([workspaceId,status?.root]),navigationStatus=React.useRef(null);
      navigationStatus.current={owner:navigationOwner,runId:analysis?.runId,running:analysisPending,terminal:['ready','failed','cancelled','interrupted'].includes(analysis?.state),version:`${status?.graphVersion??''}:${status?.finishedAt??''}:${status?.analyzedCommit??''}`};
      React.useEffect(()=>{if(!analysisRunning)return;const previous=originRuns.get(navigationOwner);if(!analysisOrigins.has(navigationOwner)||(previous&&analysis?.runId&&previous!==analysis.runId))pinOrigin(navigationOwner,lastRoutes.get(navigationOwner),analysis?.runId);else if(analysis?.runId&&!previous)originRuns.set(navigationOwner,analysis.runId);},[navigationOwner,analysisRunning,analysis?.runId]);
      // Only presentation (hover/focus) is local. Run/stage/elapsed always come
      // from the current workspace status, including on a completely fresh mount.
      const [progressHover, setProgressHover] = React.useState(null);
      const progressAnchorRef = React.useRef(null), progressPopoverRef = React.useRef(null), progressCloseTimer = React.useRef(null);
      const progressOpen = analysisRunning && progressHover?.workspaceId === workspaceId && progressHover.root === status?.root;
      const closeProgress = () => { clearTimeout(progressCloseTimer.current); progressCloseTimer.current = null; setProgressHover(null); };
      function openProgress(event) {
        if (!analysisRunning) return;
        clearTimeout(progressCloseTimer.current); progressCloseTimer.current = null;
        const anchor = event?.currentTarget ?? progressAnchorRef.current;
        const panel = anchor?.closest?.('[data-yuanwei-panel]')?.getBoundingClientRect?.(), header = anchor?.closest?.('header')?.getBoundingClientRect?.();
        setProgressHover({ workspaceId, root: status.root, ...(panel && header ? { top: Math.max(0, header.bottom - panel.top + 4) } : {}) });
      }
      function leaveProgress() {
        clearTimeout(progressCloseTimer.current);
        progressCloseTimer.current = setTimeout(() => {
          const focused = window.document?.activeElement;
          if (focused && (progressAnchorRef.current?.contains(focused) || progressPopoverRef.current?.contains(focused))) return;
          setProgressHover(null); progressCloseTimer.current = null;
        }, 180);
      }
      React.useEffect(() => {
        closeProgress();
        return () => { clearTimeout(progressCloseTimer.current); progressCloseTimer.current = null; };
      }, [workspaceId, status?.root, analysisRunning]);
      React.useEffect(() => {
        if (!progressOpen) return;
        const key = event => { if (event.key === 'Escape') { progressAnchorRef.current?.focus(); closeProgress(); } };
        window.addEventListener('keydown', key, true);
        return () => window.removeEventListener('keydown', key, true);
      }, [progressOpen]);
      function closeAnalysisPreview(restoreFocus = true) {
        previewRequest.current?.abort(); previewRequest.current = null; previewRef.current = null; setAnalysisPreview(null);
        if (restoreFocus) (analysisReturnFocus.current || analysisButtonRef.current)?.focus();
      }
      React.useEffect(() => {
        setAnalysisPreview(null); setAnalysisAction(null); setAnalysisError(null);
        return () => { previewRequest.current?.abort(); previewRequest.current = null; analysisActionRequest.current?.abort(); analysisActionRequest.current = null; };
      }, [analysisOwner]);
      React.useEffect(() => {
        if (!visiblePreview) return;
        const key = event => { if (event.key === 'Escape') { event.preventDefault?.(); closeAnalysisPreview(); } };
        window.addEventListener('keydown', key, true); analysisDialogRef.current?.querySelector('button')?.focus();
        return () => window.removeEventListener('keydown', key, true);
      }, [!!visiblePreview]);
      async function openAnalysisPreview(regenerate = false, returnFocus = null, generateFeatures, intent = visiblePreview?.intent) {
        if (!canAnalyze || analysisActionRequest.current || analysisOwnerRef.current !== analysisOwner) return;
        const optionModelName = visiblePreview?.preview?.modelName || visiblePreview?.optionModelName;
        setProgressPanel(null);setAnalysisMenu(null);closeProgress();closeDetails(); closeSettings(false); closeAnalysisPreview(false); setAnalysisError(null); setSettingsNotice(null);
        analysisReturnFocus.current = returnFocus || (regenerate ? settingsButtonRef.current : analysisButtonRef.current);
        const owner = analysisOwner, gen = generation.current, request = new AbortController(); previewRequest.current = request; requests.current.add(request);
        setAnalysisPreview({ owner, phase: 'loading', regenerate, generateFeatures, intent });
        try {
          const preview = await api(workspaceId, `analysis-preview.json${intent==='incremental'?`?incremental=1${generateFeatures===false?'&generate=0':''}`:intent === 'full-code'?'?full=1&generate=0':regenerate === 'retry'?'?retry=1':regenerate === 'update' ? '?update=1' : regenerate ? (intent==='full'?'?regenerate=1&full=1':'?regenerate=1') : typeof generateFeatures === 'boolean' ? `?generate=${generateFeatures ? 1 : 0}` : ''}`, undefined, request.signal);
          // The server owns the plan. Reuse must work without a model service, while
          // a paid plan must identify its selected model before it can be confirmed.
          const mode = preview?.featureMode, paid = preview?.willCallModel;
          if (!preview || preview.root !== status.root || typeof preview.commit !== 'string' || !preview.commit || !['reuse', 'generate', 'regenerate', 'update'].includes(mode) || typeof paid !== 'boolean' || paid !== (mode !== 'reuse'||preview.autoFeatureUpdate===true) || !preview.confirmation || preview.confirmation.root !== preview.root || preview.confirmation.commit !== preview.commit || preview.confirmation.featureMode !== mode || (headCommit && preview.commit !== headCommit) || (regenerate === true && mode !== 'regenerate') || (['full','full-code'].includes(intent) && preview.confirmation.forceFull !== true) || (intent === 'full-code' && (paid !== false || mode !== 'reuse' || preview.confirmation.generateFeatures === true)) || (preview.codeReused === true && (preview.confirmation.codeReused !== true || preview.confirmation.forceFull === true)) || (regenerate === 'update' && mode !== 'update') || (paid ? !preview.modelName || !preview.confirmation.provider || !preview.confirmation.model : !([preview.confirmation.existingTree, preview.confirmation.codeBaseline].some(value => typeof value === 'string' && value) || preview.confirmation.generateFeatures === false))) throw new Error(texts.current('previewError'));
          if (previewRequest.current === request && generation.current === gen && analysisOwnerRef.current === owner) setAnalysisPreview({ owner, phase: 'ready', preview, regenerate, generateFeatures, intent, optionModelName: preview.modelName || optionModelName });
        } catch (cause) {
          if (previewRequest.current === request && generation.current === gen && analysisOwnerRef.current === owner) setAnalysisPreview({ owner, phase: 'error', regenerate, generateFeatures, intent, optionModelName, error: cause.message || texts.current('previewError') });
        } finally { requests.current.delete(request); if (previewRequest.current === request) previewRequest.current = null; }
      }
      async function runAnalysis(cancel = false) {
        // Only explicit confirmation starts analysis; the admitted plan may reuse
        // an existing tree without a model call, or explicitly generate/repair it.
        if (!workspaceId || analysisActionRequest.current || analysisOwnerRef.current !== analysisOwner || (!cancel && (!canAnalyze || previewRef.current !== visiblePreview || visiblePreview?.phase !== 'ready')) || (cancel && !analysisRunning)) return;
        const confirmation = visiblePreview?.preview?.confirmation;
        if(!cancel)pinOrigin(JSON.stringify([workspaceId,status.root]),lastRoutes.get(JSON.stringify([workspaceId,status.root])));
        const originOwner=JSON.stringify([workspaceId,status.root]),originCheckpoint=analysisOrigins.get(originOwner);
        const owner = analysisOwner, gen = generation.current, epoch = ++statusEpoch.current, request = new AbortController(); analysisActionRequest.current = request; requests.current.add(request);
        closeAnalysisPreview(false); setAnalysisError(null); setAnalysisAction({ owner, kind: cancel ? 'canceling' : 'starting' });
        try {
          const next = await api(workspaceId, cancel ? 'analysis-cancel' : 'analyze', cancel ? {} : { confirmation }, request.signal);
          if(!cancel&&originCheckpoint&&typeof next?.analysis?.runId==='string'&&analysisOrigins.get(originOwner)===originCheckpoint)originRuns.set(originOwner,next.analysis.runId);
          if (analysisActionRequest.current === request && generation.current === gen && analysisOwnerRef.current === owner && statusEpoch.current === epoch) setSnapshot({ workspaceId, value: next });
        } catch (cause) {
          if (analysisActionRequest.current === request && generation.current === gen && analysisOwnerRef.current === owner && statusEpoch.current === epoch) setAnalysisError({ owner, message: cause.message || texts.current('analysisError') });
        } finally {
          requests.current.delete(request);
          if (analysisActionRequest.current === request) { analysisActionRequest.current = null; if (generation.current === gen && analysisOwnerRef.current === owner) { setAnalysisAction(null); if (statusEpoch.current === epoch) statusEpoch.current++; } }
        }
      }
      const generateActionRef = React.useRef(null); generateActionRef.current = () => void openAnalysisPreview(true, statusButtonRef.current);
      const pendingActionRef = React.useRef(null); pendingActionRef.current = () => void openAnalysisPreview('update', statusButtonRef.current);
      const [analysisClock, setAnalysisClock] = React.useState(() => Date.now());
      React.useEffect(() => {
        if (!analysisRunning) return;
        let timer, live = true;
        const tick = () => { if (!live) return; setAnalysisClock(Date.now()); timer = setTimeout(tick, 1000); };
        tick(); return () => { live = false; clearTimeout(timer); };
      }, [analysisRunning, analysis?.runId]);
      const dismissDialogs = React.useRef(null);
      dismissDialogs.current = restoreFocus => { if (visibleSettings) closeSettings(restoreFocus); if (visiblePreview) closeAnalysisPreview(restoreFocus); };
      React.useEffect(() => { closeDetails(); }, [workspaceId, status?.root]);
      React.useEffect(() => {
        if (!detailsOpen) return;
        const outside = event => {
          if (statusButtonRef.current?.contains(event.target) || statusDetailsRef.current?.contains(event.target)) return;
          closeDetails();
        };
        const key = event => { if (event.key === 'Escape') closeDetails(true); };
        const route = () => closeDetails();
        window.addEventListener('pointerdown', outside, true); window.addEventListener('keydown', key, true);
        window.addEventListener('hashchange', route); window.addEventListener('popstate', route);
        return () => { window.removeEventListener('pointerdown', outside, true); window.removeEventListener('keydown', key, true); window.removeEventListener('hashchange', route); window.removeEventListener('popstate', route); };
      }, [detailsOpen]);
      const document = graphDocument && graphDocument.workspaceId === workspaceId && graphDocument.root === status?.root ? graphDocument : null;
      const connectionError = graphError || statusError;
      React.useEffect(() => {
        const gen = ++generation.current; statusEpoch.current++; let live = true;
        setSnapshot(null); setError(''); setStatusError(''); setGraphError(''); setGraphDocument(null); graphNeedsRetry.current = false;
        setChoosing(false); setRoot(''); setPicker(false); setBusy(false);setProjectChoices([]);
        const poll = async () => {
          if (!workspaceId) return;
          const epoch = statusEpoch.current, request = new AbortController(); requests.current.add(request);
          try {
            const next = await api(workspaceId, 'status.json', undefined, request.signal);
            if (live && generation.current === gen && statusEpoch.current === epoch) {
              if (automaticSelection.current) {
                const recent = next.boundWorkspaces?.find(item => availableWorkspaces.current.some(w => w.workspaceId === item.workspaceId));
                const sessionWorkspaceId = availableWorkspaces.current.find(w => w.sessionIds.includes(defaultSessionId.current))?.workspaceId;
                if ((!next.root || workspaceId !== sessionWorkspaceId) && recent && recent.workspaceId !== workspaceId) { automaticSelection.current = false; setSelectedWorkspaceId(recent.workspaceId); return; }
                if (next.root) automaticSelection.current = false;
              }
              setSnapshot({ workspaceId, value: next }); setStatusError('');
              if (graphNeedsRetry.current) { graphNeedsRetry.current = false; setGraphAttempt(value => value + 1); }
            }
          } catch (cause) {
            if (live && generation.current === gen && statusEpoch.current === epoch) setStatusError(texts.current('statusReadError'));
            throw cause;
          } finally { requests.current.delete(request); }
        };
        const poller = serialPoll(poll, 0), focus = () => poller.wake(); window.addEventListener('online', focus); window.addEventListener('focus', focus);
        return () => { live = false; generation.current++; poller.dispose(); for (const request of requests.current) request.abort(); requests.current.clear(); window.removeEventListener('online', focus); window.removeEventListener('focus', focus); };
      }, [workspaceId]);
      React.useEffect(() => {
        if (!workspaceId || !status?.root) return;
        const request = new AbortController(); requests.current.add(request);
        // Best-effort recency is separate from serial status polling and its backoff.
        void api(workspaceId, 'opened', {}, request.signal).catch(() => {}).finally(() => requests.current.delete(request));
        return () => { request.abort(); requests.current.delete(request); };
      }, [workspaceId, status?.root]);
      React.useEffect(() => {
        if (!workspaceId || !status?.hasGraph) { setGraphDocument(null); setGraphError(''); graphNeedsRetry.current = false; return; }
        const gen = generation.current, request = new AbortController(); let live = true;
        const version = `${status.graphVersion ?? ''}:${status.finishedAt ?? ''}:${status.analyzedCommit ?? ''}`;
        const resource = status.graphVersion == null ? 'view.html' : `view.html?version=${encodeURIComponent(status.graphVersion)}`;
        graphNeedsRetry.current = false; requests.current.add(request);
        const load = async () => {
          try {
            await viewPreferenceWrites.get(workspaceId)?.catch(()=>{});
            const html = await api(workspaceId, resource, undefined, request.signal, true);
            if (typeof html !== 'string' || !html.trim()) throw new Error('Empty graph document');
            if (live && generation.current === gen) { setGraphDocument({ workspaceId, root: status.root, version, html: html.includes('</head>') ? html.replace('</head>', frameDismissBridge + '</head>') : html + frameDismissBridge }); setGraphError(''); }
          } catch {
            if (live && generation.current === gen) { graphNeedsRetry.current = true; setGraphError(texts.current('graphReadError')); }
          } finally { requests.current.delete(request); }
        };
        void load();
        return () => { live = false; request.abort(); requests.current.delete(request); };
      }, [workspaceId, status?.root, status?.hasGraph, status?.finishedAt, status?.analyzedCommit, status?.graphVersion, graphAttempt]);
      React.useEffect(() => {
        setFrameIssue('');
        if (!document) { frameLife.current = null; return; }
        const owner = JSON.stringify([workspaceId, document.root]);
        const life = { live: true, ready: false, loading: true, attempts: 0, timer: null, pendingRestore: null, restoreSince: null, route: null, documentId: null, seenDocuments: new Set(), silentSince: null, lastTick: Date.now(), resizeUntil: 0, warned: false, issueKind: null };
        frameLife.current = life;
        const hostDocument = window.document;
        const clearWatch = () => { if (life.timer !== null) clearTimeout(life.timer); life.timer = null; };
        const checkpoint = data => {
          if (!isSafeRoute(data.route)) return null;
          if (data.state === undefined) return { route: data.route };
          if (!data.state || typeof data.state !== 'object' || Array.isArray(data.state) || typeof data.state.detailOpen !== 'boolean') return null;
          return { route: data.route, state: { detailOpen: data.state.detailOpen },...(Array.isArray(data.featurePath)&&data.featurePath.length<=16&&data.featurePath.every(x=>typeof x==='string'&&x.length<=256)?{featurePath:data.featurePath}:{}) };
        };
        const matches = (a, b) => a.route === b.route && (!b.state || a.state?.detailOpen === b.state.detailOpen);
        const healthy = (accepted = false) => {
          life.silentSince = Date.now(); life.lastTick = Date.now();
          if (accepted || life.issueKind !== 'navigation') { life.warned = false; life.issueKind = null; setFrameIssue(''); }
          if (accepted) life.attempts = 0;
        };
        const post = message => {
          try { iframeRef.current?.contentWindow?.postMessage({ source: 'yuanwei-parent', ...message, ...(life.documentId ? { documentId: life.documentId } : {}) }, '*'); }
          catch { /* A navigating document is not evidence of a frozen graph. */ }
        };
        const watch = () => {
          if (life.timer !== null || !life.live) return;
          life.timer = setTimeout(() => {
            life.timer = null;
            if (!life.live || frameLife.current !== life) return;
            const now = Date.now(), frame = iframeRef.current;
            const dimensions = frame && typeof frame.clientWidth === 'number' && typeof frame.clientHeight === 'number' ? `${frame.clientWidth}:${frame.clientHeight}` : null;
            if (dimensions !== null && dimensions !== life.dimensions) { life.dimensions = dimensions; life.resizeUntil = now + 2000; }
            const hidden = hostDocument?.hidden === true || hostDocument?.visibilityState === 'hidden' || frame?.isConnected === false || dimensions?.startsWith('0:') || dimensions?.endsWith(':0');
            // Parent timer clamping / suspension is not iframe silence. Count only
            // uninterrupted visible, loaded, stable-size time (at least 20s).
            if (hidden || life.loading || now < life.resizeUntil || now - life.lastTick > 5000) { life.silentSince = null; life.restoreSince = null; }
            else {
              // Older saved viewers have no ping protocol: an idle legacy page
              // must never be diagnosed as frozen just for lacking heartbeats.
              if (life.ready && !life.documentId) life.silentSince = null;
              else life.silentSince ??= now;
              if (life.pendingRestore) life.restoreSince ??= now; else life.restoreSince = null;
              if (!life.warned && life.silentSince !== null && now - life.silentSince >= 20000) life.recover(false);
              else if (!life.warned && life.restoreSince !== null && now - life.restoreSince >= 20000) life.recover(false, 'navigation');
            }
            life.lastTick = now;
            if (!hidden && !life.loading) post({ type: 'ping' });
            watch();
          }, 2000);
        };
        const suspend = () => { life.silentSince = null; life.restoreSince = null; life.lastTick = Date.now(); };
        const resized = () => { suspend(); life.resizeUntil = Date.now() + 2000; };
        let resizeObserver;
        const observeFrame = () => {
          if (typeof window.ResizeObserver !== 'function' || !iframeRef.current) return;
          resizeObserver?.disconnect(); resizeObserver = new window.ResizeObserver(resized); resizeObserver.observe(iframeRef.current);
        };
        life.recover = (manual = false, kind = 'unresponsive') => {
          if (!life.live || frameLife.current !== life) return;
          if (manual) life.attempts = 0;
          else if (life.attempts >= 2) { life.warned = true; life.issueKind = kind; setFrameIssue(texts.current(kind === 'navigation' ? 'restoreNavigationFailed' : 'restoreFailed')); return; }
          else life.attempts++;
          life.previousSource = iframeRef.current?.contentWindow;
          life.ready = false; life.loading = true; life.pendingRestore = null; life.documentId = null;
          suspend(); life.warned = false; life.issueKind = null; setFrameIssue(''); setFrameRevision(value => value + 1); watch();
        };
        life.load = () => {
          // An ordinary in-frame navigation keeps its WindowProxy and must not
          // consume recovery attempts. Its ready handshake restores the checkpoint.
          life.loading = false; suspend(); observeFrame(); watch();
        };
        const accept = (value, restored = false, requestedRoute=null) => {
          if (life.pendingRestore && (!restored || !matches(value, life.pendingRestore)&&(requestedRoute!==life.pendingRestore.route||life.pendingRestore.state&&value.state?.detailOpen!==life.pendingRestore.state.detailOpen))) return;
          if (life.route !== value.route) { closeDetails(); dismissDialogs.current?.(false); }
          const current=navigationStatus.current;if(restored&&life.origin&&current?.owner===owner&&!current.running&&current.terminal&&current.version===document.version&&originRuns.get(owner)===current.runId&&analysisOrigins.get(owner)===life.origin){analysisOrigins.delete(owner);originRuns.delete(owner);life.origin=null;}
          life.route = value.route; life.pendingRestore = null; life.restoreSince = null; rememberRoute(owner, value); healthy(true);
        };
        life.restoreAnalysisOrigin=()=>{const origin=analysisOrigins.get(owner);if(!life.live||!life.ready||!origin)return;life.origin=origin;life.pendingRestore=origin;life.restoreSince=Date.now();post({type:'restore',...origin,analysisOrigin:true});};
        const receive = event => {
          const frame = iframeRef.current;
          // srcDoc has opaque origin "null". Source identity, not origin, owns this channel.
          if (!life.live || frameLife.current !== life || !frame || !frame.contentWindow || event.source !== frame.contentWindow || event.source === life.previousSource) return;
          const data = event.data;
          if (!data || typeof data !== 'object' || Array.isArray(data) || data.source !== 'yuanwei-viewer') return;
          if(data.type==='client-version-check'){post({type:'client-version',version:FRONTEND_VERSION});return;}
          if (data.type === 'dismiss-status') {
            if (data.reason === 'outside' || data.reason === 'escape') { closeDetails(data.reason === 'escape'); dismissDialogs.current?.(data.reason === 'escape'); }
            return;
          }
          if (data.documentId !== undefined && (typeof data.documentId !== 'string' || !/^[a-z0-9_.:-]{1,128}$/i.test(data.documentId))) return;
          if (data.type === 'ready' || (data.type === 'heartbeat' && !life.ready && !life.loading)) {
            const value = checkpoint(data); if (!value) return;
            if (life.ready && data.documentId === (life.documentId ?? undefined)) { healthy(); return; }
            if (data.documentId && life.seenDocuments.has(data.documentId)) return;
            if (data.documentId) { life.seenDocuments.add(data.documentId); if (life.seenDocuments.size > 32) life.seenDocuments.delete(life.seenDocuments.values().next().value); }
            life.documentId = data.documentId ?? null; life.ready = true; life.loading = false; healthy();
            const origin=analysisOrigins.get(owner),saved=origin||lastRoutes.get(owner);
            if (saved) { life.origin=origin;life.pendingRestore = saved; life.restoreSince = Date.now(); post({ type: 'restore', ...saved,...(origin?{analysisOrigin:true}:{}) }); }
            else accept(value);
            watch(); return;
          }
          if (life.documentId && data.documentId !== life.documentId) return;
          if(data.type==='view-preference'){if(life.ready&&['traqen.edgeFilters','traqen.detailPanel.open','traqen.detailPanel.width','traqen.detailView','traqen.explorer'].includes(data.key)&&typeof data.value==='string'&&data.value.length<=2048){const pending=(viewPreferenceWrites.get(workspaceId)||Promise.resolve()).catch(()=>{}).then(()=>api(workspaceId,'view-preferences.json',{key:data.key,value:data.value}));viewPreferenceWrites.set(workspaceId,pending);pending.catch(()=>{if(life.live)setFrameIssue('显示偏好保存失败；当前页仍保留，可稍后重试。');});}return;}
          if (data.type === 'generate-features') { if (life.ready) generateActionRef.current?.(); return; }
          if (data.type === 'update-pending') { if (life.ready) pendingActionRef.current?.(); return; }
          if (data.type === 'loading') { life.loading = true; life.ready = false; suspend(); watch(); }
          else if ((data.type === 'route' || data.type === 'heartbeat') && life.ready) {
            const value = checkpoint(data); if (!value) return;
            healthy(); accept(value, data.restored === true,data.requestedRoute);
            if (life.pendingRestore && data.type === 'heartbeat') post({ type: 'restore', ...life.pendingRestore,...(life.origin?{analysisOrigin:true}:{}) });
            watch();
          }
          // A transient render exception is not a heartbeat timeout. A genuinely
          // silent loaded page follows the same visible 20s rule as all others.
        };
        window.addEventListener('message', receive); window.addEventListener('resize', resized);
        hostDocument?.addEventListener('visibilitychange', suspend);
        if (iframeRef.current?.contentWindow) { observeFrame(); watch(); }
        return () => { life.live = false; clearWatch(); resizeObserver?.disconnect(); window.removeEventListener('message', receive); window.removeEventListener('resize', resized); hostDocument?.removeEventListener('visibilitychange', suspend); if (frameLife.current === life) frameLife.current = null; };
      }, [workspaceId, document?.root, document?.version, document?.html]);
      React.useEffect(()=>{if(!analysisRunning&&['ready','failed','cancelled','interrupted'].includes(analysis?.state))frameLife.current?.restoreAnalysisOrigin?.();},[workspaceId,status?.root,analysis?.state,analysis?.runId,document?.version]);
      const act = async (file, body) => {
        if (!workspaceId) return; setBusy(true); setError('');
        const gen = generation.current, epoch = ++statusEpoch.current, request = new AbortController(); requests.current.add(request);
        try {
          const next = await api(workspaceId, file, body, request.signal);
          if (gen === generation.current && statusEpoch.current === epoch) { setSnapshot({ workspaceId, value: next }); setError(''); setChoosing(false);setProjectChoices([]); }
        } catch(e) {
          if (gen === generation.current && statusEpoch.current === epoch) {setError(e.name === 'AbortError' ? t('error') : e.message);setProjectChoices(e.projectCandidates??[]);}
        } finally {
          requests.current.delete(request);
          // Reject polls begun before or during this operation, including failures.
          if (gen === generation.current && statusEpoch.current === epoch) { statusEpoch.current++; setBusy(false); }
        }
      };
      const btn = (label, onClick, extra = {}) => h('button', { type: 'button', style: buttonStyle, onClick, ...extra }, label);
      const startedAt = typeof analysis?.startedAt === 'number' ? analysis.startedAt : Date.parse(analysis?.startedAt);
      const elapsedMs = Math.max(analysis?.elapsedMs ?? status?.durationMs ?? 0, analysisRunning && Number.isFinite(startedAt) ? analysisClock - startedAt : 0);
      const duration = status?.durationMs == null && analysis?.elapsedMs == null ? '—' : formatDuration(elapsedMs);
      const stageIndex = analysisStages.includes(analysis?.stage) ? analysisStages.indexOf(analysis.stage) : Math.min(3, Math.max(0, analysis?.stageIndex ?? 0));
      const hasFeatureTree = typeof analysis?.hasFeatureTree === 'boolean' ? analysis.hasFeatureTree : status?.ai?.state === 'idle' ? false : null;
      const groupProgress = analysis?.groupProgress ?? status?.ai?.groupProgress;
      const stageText = stage => stage === 'ai' && groupProgress?.mode === 'grouped' && analysis?.willCallModel !== false ? t('groupedStage').replace('{done}', groupProgress.completed ?? 0).replace('{total}', groupProgress.total ?? 0) : stage === 'ai' && analysis?.willCallModel === false ? t(hasFeatureTree === false ? 'stage_code_only' : hasFeatureTree === true ? 'stage_reuse' : 'stage_no_model') : stage === 'ai' && analysis?.repairAttempted ? t('stage_repair') : t(`stage_${stage}`);
      const stageLabel = stageText(analysisStages[stageIndex]);
      const stagePercent = typeof analysis?.percent === 'number' && Number.isFinite(analysis.percent) ? Math.min(100, Math.max(0, analysis.percent)) : null;
      const failedStage = stageText(analysis?.error?.stage || analysis?.stage || 'parse');
      const codePublished = analysis?.codePublished === true;
      const retainedLabel = codePublished ? `${t('codeKept')} · ${t('previousFeaturesKept')}` : t('keepResult');
      const verificationIssues = Array.isArray(analysis?.issues) ? analysis.issues.slice(0, 100).filter(issue => issue && typeof issue === 'object') : [];
      const issueIndex = (issue, field, segment) => {
        const value = issue[field]; if (Number.isSafeInteger(value) && value >= 0 && value < 100000) return value;
        const match = typeof issue.path === 'string' ? issue.path.match(new RegExp(`/${segment}/([0-9]+)(?:/|$)`)) : null;
        const parsed = match ? Number(match[1]) : NaN; return Number.isSafeInteger(parsed) && parsed < 100000 ? parsed : null;
      };
      const issueGroups = new Map();
      for (const issue of verificationIssues) {
        const id = typeof issue.featureId === 'string' && issue.featureId ? issue.featureId : null, index = issueIndex(issue, 'featureIndex', 'features');
        const key = id === null ? index === null ? 'tree' : `row:${index}` : `id:${id}`;
        if (!issueGroups.has(key)) issueGroups.set(key, { key, id, index, title: typeof issue.title === 'string' ? issue.title.slice(0, 160) : '', issues: [] });
        issueGroups.get(key).issues.push(issue);
      }
      const issueHeading = group => group.index !== null || group.id ? `${group.index === null ? t('featureTree') : t('featureItem').replace('{index}', group.index + 1)}${group.id ? ` · ${group.id}` : ''}${group.title ? ` · ${group.title}` : ''}` : t('treeIssues');
      const issuePosition = issue => [['bindingIndex', 'bindings', 'bindingItem'], ['statementIndex', 'statements', 'statementItem'], ['evidenceIndex', 'evidence', 'evidenceItem']].flatMap(([field, segment, label]) => { const index = issueIndex(issue, field, segment); return index === null ? [] : [t(label).replace('{index}', index + 1)]; }).join(' · ');
      const issueMessage = issue => {
        const message = typeof issue.message === 'string' ? issue.message : typeof issue.reason === 'string' ? issue.reason : '';
        const legacy = issue.code === 'IMPLEMENTATION_SCOPE' ? 'legacyScopeIssue' : issue.code === 'CHILD_PENDING' ? 'legacyChildIssue' : null;
        return legacy && !/[\u3400-\u9fff]/.test(message) ? t(legacy) : message.slice(0, 800) || String(issue.code || t('failed'));
      };
      const issueRange = range => range && Number.isSafeInteger(range.startLine) && Number.isSafeInteger(range.endLine) && range.startLine > 0 && range.endLine >= range.startLine ? t('lineRange').replace('{start}', range.startLine).replace('{end}', range.endLine) : '';
      const issueFact = (issue, field) => [typeof issue[field] === 'string' ? issue[field].slice(0, 600) : '', issueRange(issue[`${field}Range`])].filter(Boolean).join(' · ');
      const newCommit = !!headCommit && headCommit !== status?.analyzedCommit && status?.autoIncrementalUpdate !== true && !!status?.analyzedCommit;
      const analysisKind = !status?.analyzedCommit ? 'startAnalysis' : headCommit && headCommit !== status.analyzedCommit ? 'incrementalAnalysis' : 'rebuild';
      const terminalReason = analysis?.state === 'failed' ? analysis.error?.message || analysis.featureWarning || status?.reason : analysis?.cancelReason || analysis?.featureWarning || t('cancelledReason');
      // Terminal outcomes remain server-backed and visible until a later run,
      // including when HEAD changes or a different iframe route is selected.
      const treeNotice = status?.featureTreeUnavailable ? analysis?.featureWarning : t('noFeatureTree');
      const noFeatureTree = !!status?.root && (status.hasFeatureTree === false || status.hasFeatureTree === undefined && status.ai?.state === 'idle');
      const settledCalls=(analysis?.usageCalls??[]).filter(c=>['complete','failed'].includes(c.state)),failureGroups=analysis?.progress?.groups??[];
      const allCallsFailed=analysis?.failureSummary?.allFailed||(settledCalls.length>0&&failureGroups.length>0&&failureGroups.every(g=>['failed','stopped'].includes(g.status)));
      const allFailureText=t('allCallsFailed').replace('{n}',analysis?.failureSummary?.total??settledCalls.length).replace('{tokens}',analysis?.failureSummary?.tokens??analysis?.usage?.totalTokens??((analysis?.usage?.inputTokens??0)+(analysis?.usage?.outputTokens??0)));
      const baseStateLabel = !status ? t('loading') : allCallsFailed&&!analysisRunning?allFailureText : analysisRunning ? `${t('analyzing')} · ${stageLabel} · ${t('elapsed')} ${formatDuration(elapsedMs)}` : visibleAction ? t('analysisStarting') : analysis?.state === 'failed' ? `${codePublished ? `${t('featureFailed')} · ${t('codePublished')}` : t('analysisFailed').replace('{stage}', failedStage)}${terminalReason ? ` · ${terminalReason}` : ''}` : analysis?.state === 'cancelled' ? `${t(codePublished ? 'analysisCancelledPublished' : 'analysisCancelled')} · ${terminalReason}` : newCommit ? t('newCommit').replace('{commit}', headCommit.slice(0, 7)) : status.hasGraph && status.analyzedCommit ? `${t('analyzed')} · ${status.analyzedCommit.slice(0, 7)} · ${duration}${verificationIssues.length || analysis?.featurePendingCount > 0 ? ` · ${t('pendingFeatures')}` : ''}` : status.root ? t('notAnalyzed') : t('unbound');
      const sourceText=typeof analysis?.automatic==='boolean'?t(analysis.automatic?'sourceAuto':'sourceManual'):'';
      const autoMeter=analysis?.automatic&&analysis?.progress?.model?` · ${t('progressCalls').replace('{done}',analysis.progress.model.callsCompleted??0).replace('{total}',analysis.progress.model.callsEstimated??'—')} · tokens ${analysis.progress.model.usage?.totalTokens??(analysis.progress.model.callsCompleted?'—':0)}`:'';
      const failedRows=analysis?.progress?.groups?.filter(g=>g.status==='failed')??[];
      const pendingOwn=analysis?.featureSummary?.ownPending??analysis?.progress?.incremental?.ownPendingFeatures??((analysis?.featurePendingCount??0)===0?0:null),pendingChildren=analysis?.featureSummary?.descendantPending??analysis?.progress?.incremental?.descendantPendingFeatures??((analysis?.featurePendingCount??0)===0?0:null);
       const pendingText=(own,children)=>t('pendingCounts').replace('{own}',own??t('afterParse')).replace('{children}',children??t('afterParse'));
       const pendingLabel=(analysis?.featurePendingCount??0)>0?' · '+pendingText(pendingOwn,pendingChildren)+(failedRows.length?' · '+String(failedRows[0].reason??t('failed')).slice(0,240):''):'';
      const boundaryLabels={XML_SQL_NOT_PARSED:'xmlSqlNotParsed',CONTROLLER_PARENT_UNRESOLVED:'controllerParentMissing'};
      const projectBoundaryText=Array.isArray(analysis?.projectWarnings)?[...new Set(analysis.projectWarnings.map(value=>value&&Object.hasOwn(boundaryLabels,value.code)?boundaryLabels[value.code]:null).filter(Boolean))].map(key=>t(key)).join('；'):'';
      const stateText = baseStateLabel+pendingLabel+(projectBoundaryText?' · ⚠ '+projectBoundaryText:'')+(sourceText?' · '+sourceText:'')+autoMeter+(status?.queuedCommit?' · '+t('queuedLatest'):'') + (noFeatureTree && !analysisRunning ? ` · ${treeNotice}` : '');
      const autoStateText=status?` · ${t('autoUpdate')}: ${t(status.autoIncrementalUpdate?'autoOn':'autoOff')}`:'',stateLabel=stateText+autoStateText;
      const fields = status ? [[t('workspace'), workspace?.title], [t('root'), status.root ?? workspace?.path], [t('commit'), status.analyzedCommit ?? '—'], [t('analyzer'), status.analyzerVersion ?? '—'], [t('analysisProfile'), status.analysisProfile ?? '—'], [t('duration'), duration], [t('reason'), analysis?.error?.message || analysis?.featureWarning || status.reason || '—'], ...(projectBoundaryText?[[t('projectBoundary'),projectBoundaryText]]:[])] : [];
      const statusTitle = `${stateLabel} · ${t('details')}`;
      const settingsGroups = visibleSettings?.payload?.catalog?.groups ?? [];
      const settingsGroup = settingsGroups.find(group => group.id === visibleSettings?.draft?.provider);
      const settingsModel = settingsGroup?.models?.find(model => model.id === visibleSettings?.draft?.model);
      const settingsEfforts = settingsModel?.reasoning?.efforts ?? [];
      const settingsLocked = visibleSettings?.phase !== 'ready';
      const preview = visiblePreview?.preview;
      const projectName = preview?.root || status?.root || workspace?.title;
      const previewCodeOnly = preview?.willCallModel === false && (preview.hasFeatureTree === false || !preview.confirmation?.existingTree);
      const offerIncremental=visiblePreview?.intent!=='full-code'&&!visiblePreview?.regenerate&&!!status?.analyzedCommit&&(preview?.incrementalAnalysis||headCommit!==status.analyzedCommit||(analysis?.featurePendingCount??0)>0||(preview?.incrementalPlan?.ownPendingFeatures??0)>0||(analysis?.newEntryCount??0)>0||analysis?.sourceChanged===true)&&(preview?.hasFeatureTree===true||preview?.incrementalAnalysis&&preview?.hasFeatureTree!==false||!preview&&status?.hasFeatureTree===true);
      const offerGeneration = visiblePreview?.intent!=='full-code'&&!status?.analyzedCommit&&!offerIncremental&&!preview?.incrementalAnalysis&&!visiblePreview?.regenerate && (preview?.hasFeatureTree === false || visiblePreview && status?.hasFeatureTree === false);
      const generationChoiceLabel = t('generateAlongside').replace(/\s*[:：]\s*\{model\}/,'');
      const updateChoiceLabel=t('updateAlongside').replace(/\s*[:：]\s*\{model\}/,'');
      const previewHasTree=preview?.hasFeatureTree??(typeof preview?.confirmation?.existingTree==='string'?true:status?.hasFeatureTree===true);
       const previewTitle=visiblePreview?.intent==='full-code'?'confirmForceCode':visiblePreview?.intent==='incremental'?'incrementalConfirm':visiblePreview?.intent==='full'?'confirmFullReanalysis':visiblePreview?.regenerate===true&&previewHasTree?'regenerateConfirm':!status?.analyzedCommit?'analysisConfirm':(preview?.commit??headCommit)!==status.analyzedCommit?'incrementalConfirm':'reanalyzeConfirm';
       const plannedCalls=preview?.incrementalPlan?.estimatedCalls??preview?.generationPlan?.estimatedCalls;
       const previewNoModel=preview?.willCallModel===false||plannedCalls===0;
       const previewModelText=previewNoModel?t('noPlannedModel'):t('model')+': '+(preview?.modelName||visiblePreview?.optionModelName||t('modelAfterParse'));
       let confirmationText = preview ? t(offerIncremental?preview.autoFeatureUpdate?'confirmIncremental':'confirmIncrementalCode':visiblePreview.regenerate==='retry'?'confirmRetryGroups':offerGeneration ? preview.willCallModel ? 'confirmGenerateChoice' : 'confirmCodeChoice' : preview.hasFeatureTree === false && visiblePreview.regenerate === true ? 'confirmGenerateOnly' : preview.featureMode === 'update' ? 'confirmUpdate' : preview.willCallModel === false ? previewCodeOnly ? 'confirmCodeOnly' : preview.autoFeatureUpdate ? 'confirmAutoReuse' : 'confirmReuse' : preview.featureMode === 'regenerate' ? 'confirmRegenerate' : 'confirmText').replace('{project}', projectName).replace('{commit}', preview.shortCommit || preview.commit.slice(0, 7)).replace('{model}', t('selectedModel')) : '';
      const noEntries = preview?.generationPlan?.diagnostic === 'NO_ENTRYPOINTS';
      if(!offerIncremental&&!noEntries&&preview?.generationPlan?.estimatedCalls===0)confirmationText=t('confirmCacheOnly').replace('{project}',projectName).replace('{commit}',preview.shortCommit||preview.commit.slice(0,7));
      if(!status?.featureTreeUnavailable&&!visiblePreview?.regenerate&&status?.analyzedCommit&&(preview?.commit??headCommit)===status.analyzedCommit&&preview?.willCallModel===false&&!offerIncremental)confirmationText=t('sameCodeAnalysis').replace('{commit}',preview.shortCommit||preview.commit.slice(0,7));
      if(preview&&visiblePreview?.intent==='full-code')confirmationText=t('confirmForceCodeText').replace('{project}',projectName).replace('{commit}',preview.shortCommit||preview.commit.slice(0,7));
      if(preview?.codeReused===true)confirmationText=t(preview.willCallModel?'resumeCodeFeatures':'resumeCodeOnly')+' · '+projectName+' · '+(preview.shortCommit||preview.commit.slice(0,7))+(['retry','update'].includes(visiblePreview?.regenerate)?' · '+confirmationText:'');
      const usage = analysis?.runId ? analysis.usage : (analysis?.usage ?? status?.ai?.usage);
      const hasUsage = typeof usage?.inputTokens === 'number' && Number.isFinite(usage.inputTokens) && usage.inputTokens >= 0 && typeof usage?.outputTokens === 'number' && Number.isFinite(usage.outputTokens) && usage.outputTokens >= 0;
      const usageText = hasUsage ? `${t('usagePrefix')} ${modelLabel(usage.model || analysis?.model || status?.ai?.model) || t('unknownModel')} · ${t('usageInput')}${t('usageInput') === '输入' ? '' : ' '}${tokenCount(usage.inputTokens, t('usageInput') === '输入')} / ${t('usageOutput')}${t('usageOutput') === '输出' ? '' : ' '}${tokenCount(usage.outputTokens, t('usageInput') === '输入')} tokens` : '';
      const phases = () => h('ol', { className: 'yuanwei-phases', 'aria-label': t('analyzing') }, ...analysisStages.map((stage, index) => h('li', { key: stage, 'aria-current': index === stageIndex ? 'step' : undefined, 'data-phase-state': index < stageIndex ? 'complete' : index === stageIndex ? 'current' : 'pending' }, `${index + 1}. ${stageText(stage)}`)));
      const cancelButton = origin => btn(visibleAction?.kind === 'canceling' ? t('cancelingAnalysis') : t('cancelAnalysis'), () => void runAnalysis(true), { disabled: !analysisRunning || !!visibleAction, 'data-yuanwei-analysis-cancel': true, 'data-yuanwei-cancel-origin': origin });
      const progressModelText = !analysisRunning&&(analysis?.progress?.model?.callsCompleted??analysis?.usageCalls?.length)===0?t('noModelCall'):(groupProgress?.total>0&&groupProgress.callsEstimated===0||analysis?.progress?.groups?.length>0&&analysis.progress.model?.callsEstimated===0)?t('allCacheNoModel'):t(analysis?.autoFeatureUpdate&&analysisRunning&&!analysis?.usageCalls?.length?'autoFeaturePlanned':analysis?.willCallModel === true ? 'modelPlanned' : analysis?.willCallModel === false ? 'noModelCall' : 'modelUnknown');
      const computation = analysis?.computation;
      const computeText = computation?.path === 'reused-verified-code' ? t('computeReused') : computation ? `${computation.planned ? `${t('computePlanned')} · ${t(computation.path === 'experimental-shadow' ? 'computeExperimentalPlanned' : 'computeFullPlanned')}` : t(computation.path === 'experimental-shadow' ? 'computeExperimental' : 'computeFull')}${computation.engineMode ? ` · ${computation.engineMode}` : ''}${computation.reason ? ` · ${computation.reason}` : ''}${!computation.planned && computation.path === 'experimental-shadow' ? ' · ' + t(computation.shadow?.checked ? computation.shadow.equal ? 'shadowEqual' : 'shadowFallback' : 'shadowSkipped') : ''}` : t('computeUnknown');
      const structured=analysis?.progress,number=v=>Number.isFinite(v)?v:'—';
      const subLabels={'parse-registration':'sub_parse','symbol-linking':'sub_symbol','entry-data':'sub_entry',coverage:'sub_coverage',evidence:'sub_evidence',page:'sub_page',features:'sub_features'};
      const groupLabels={queued:'groupQueue',calling:'groupCalling',verifying:'groupVerifying',repairing:'groupRepairing',passed:'groupPassed',failed:'groupFailed',cached:'groupCached',retrying:'groupRetrying',cancelled:'groupCancelled',stopped:'groupStopped'};
      const canRetryGroups=!analysisPending&&structured?.commit===headCommit&&structured?.groups?.some(g=>!['passed','cached'].includes(g.status));
      const table=(headers,rows,attrs={})=>h('div',{className:'yuanwei-progress-table',...attrs},h('table',null,h('thead',null,h('tr',null,...headers.map((v,i)=>h('th',{key:i},v)))),h('tbody',null,...rows.map((values,i)=>h('tr',{key:i},...values.map((v,j)=>h('td',{key:j},v)))))));
      const recordPanel=panelOpen&&h('section',{className:'yuanwei-progress-page',role:'region','aria-label':t('progressPanel'),'data-yuanwei-progress-panel':true},
        globalThis.TraqenAnalysisProgress.render(h,{
          status:{...status,workspaceTitle:workspace?.title||workspace?.path||status.root,analyzerVersion:status.analyzerVersion??status.analysis?.analyzerVersion},
          runs:visibleProgressData?.runs??[],estimate:visibleProgressData?.estimate,
          ui:{...visibleProgressUI,error:visibleProgressUI.error||visibleProgressData?.error},
          setUI:value=>setProgressPageUI({owner:progressOwner,value}),
          onAction:progressAction,close:hideProgressPanel,language:t('usageInput')==='输入'?'zh':'en',
          actionsDisabled:busy||!!visibleAction
        }));
      return h('section', { className: 'yuanwei-panel', 'data-yuanwei-panel': true, style: { height: '100%', minHeight: 0, minWidth: 0, display: 'flex', flexDirection: 'column', color: 'inherit', fontSize: 12 } },
        h('style', null, panelCSS),
        h('header', { className: 'yuanwei-header', 'data-window-drag': true },
          h('span', { className: 'yuanwei-heading' }, h(NavIcon, { size: 18 }), t('title')),
          h('select', { className: 'yuanwei-workspace', 'aria-label': t('workspace'), title: workspace?.path || t('workspace'), value: workspaceId ?? '', onChange: event => selectWorkspace(event.target.value) },
            !workspaceId && h('option', { value: '', disabled: true }, t('workspace')), ...list.items.map(item => h('option', { key: item.workspaceId, value: item.workspaceId }, item.title || item.path))),
          h('div', { className: 'yuanwei-status' },
            btn(h(React.Fragment, null, h('span', { className: 'yuanwei-status-label', role: 'status', 'aria-live': analysisRunning ? 'off' : 'polite' }, h('span',{className:'yuanwei-status-core'},stateText),h('span',{className:'yuanwei-status-auto'},autoStateText)), status?.analysisLimits?.length > 0 && h('span', { 'data-yuanwei-analysis-warning': true, title: t('analysisProfile'), 'aria-label': t('analysisProfile') }, t('analysisBadge')), h('span', { 'aria-hidden': true }, detailsOpen ? '⌃' : '⌄')),
              () => { if(analysis?.progress){showProgressPanel();return;}closeSettings(false); closeAnalysisPreview(false); if (detailsOpen) closeDetails(); else setExpandedStatus({ workspaceId, root: status?.root }); }, { ref: statusButtonRef, className: 'yuanwei-status-summary', title: statusTitle, 'aria-label': `${t('details')} · ${stateLabel}`, 'aria-expanded': detailsOpen, 'aria-controls': 'yuanwei-status-details' })),
          h('span', { ref: progressAnchorRef, className: 'yuanwei-progress-anchor', 'data-yuanwei-progress-anchor': true, tabIndex: analysisRunning ? 0 : undefined, role: analysisRunning ? 'group' : undefined, 'aria-label': analysisRunning ? t('progressDetails') : undefined, 'aria-expanded': progressOpen, 'aria-controls': analysisRunning ? 'yuanwei-analysis-popover' : undefined, onClick:()=>{if(analysisRunning)showProgressPanel();},onKeyDown:e=>{if(analysisRunning&&['Enter',' '].includes(e.key)){e.preventDefault?.();showProgressPanel();}},onMouseEnter: openProgress, onMouseLeave: leaveProgress, onFocusCapture: openProgress, onBlurCapture: leaveProgress },
            btn(analysisPending ? h(React.Fragment, null, h('span', { className: 'yuanwei-spinner', 'aria-hidden': true, 'data-yuanwei-button-spinner': true }), t(analysisRunning ? 'analyzing' : 'analysisStarting')) : t(analysisKind), () => void openAnalysisPreview(), { ref: analysisButtonRef, className: 'yuanwei-primary', disabled: !canAnalyze || !!visiblePreview, title: t(analysisRunning ? 'progressDetails' : analysisKind), 'aria-busy': analysisPending, 'aria-expanded': progressOpen || !!visiblePreview, 'aria-controls': analysisRunning ? 'yuanwei-analysis-popover' : 'yuanwei-analysis-preview', 'data-yuanwei-start-analysis': true }),btn(icon('chevron'),()=>setAnalysisMenu(menuOpen?null:analysisOwner),{ref:analysisMenuButtonRef,className:'yuanwei-primary yuanwei-split',disabled:!canAnalyze||!!visiblePreview,'aria-label':t('moreAnalysis'),title:t('moreAnalysis'),'aria-haspopup':'menu','aria-expanded':menuOpen,'aria-controls':'yuanwei-analysis-menu','data-yuanwei-analysis-menu-toggle':true})),
          btn(icon('progress'),showProgressPanel,{className:'yuanwei-icon-button'+(panelOpen?' is-active':''),disabled:!workspaceId||!status?.root,'aria-label':t('progressPanel'),title:t('progressPanel'),'data-yuanwei-open-progress':true,'aria-expanded':panelOpen,'aria-pressed':panelOpen}),
          btn(icon('settings'), () => visibleSettings ? closeSettings() : void openSettings(), { className:'yuanwei-icon-button','aria-label':t('settings'),ref: settingsButtonRef, disabled: !workspaceId, title: t('settings'), 'aria-expanded': !!visibleSettings, 'aria-controls': 'yuanwei-model-settings' })),
        status?.frontendVersion&&status.frontendVersion!==FRONTEND_VERSION&&h('p',{role:'status','data-yuanwei-refresh-version':true},t('refreshVersion')),
        recordPanel,
        menuOpen&&h('div',{id:'yuanwei-analysis-menu',className:'yuanwei-analysis-menu',role:'menu','aria-label':t('moreAnalysis'),ref:analysisMenuRef,onKeyDown:e=>{if(['ArrowDown','ArrowUp','Home','End'].includes(e.key)){e.preventDefault?.();const items=Array.from(analysisMenuRef.current?.querySelectorAll('[role="menuitem"]:not(:disabled)')??[]),i=items.indexOf(e.target);items[e.key==='Home'?0:e.key==='End'?items.length-1:(i+(e.key==='ArrowDown'?1:items.length-1))%items.length]?.focus();}}},analysisKind!=='incrementalAnalysis'&&btn(h(React.Fragment,null,t('incrementalAnalysis'),h('small',null,t('incrementalMenuHint'))),()=>void openAnalysisPreview(false,analysisMenuButtonRef.current,undefined,'incremental'),{role:'menuitem','aria-label':t('incrementalAnalysis'),disabled:!canAnalyze||!status?.analyzedCommit,'data-yuanwei-menu-incremental':true}),btn(h(React.Fragment,null,t('forceCode'),h('small',null,t('forceCodeHint'))),()=>void openAnalysisPreview(false,analysisMenuButtonRef.current,false,'full-code'),{role:'menuitem','aria-label':t('forceCode'),disabled:!canAnalyze,'data-yuanwei-menu-force-code':true}),btn(h(React.Fragment,null,t('fullReanalysis'),h('small',null,t('fullMenuHint'))),()=>void openAnalysisPreview(true,analysisMenuButtonRef.current,undefined,'full'),{role:'menuitem','aria-label':t('fullReanalysis'),disabled:!canAnalyze,'data-yuanwei-menu-full':true})),
        progressOpen && h('div', { id: 'yuanwei-analysis-popover', ref: progressPopoverRef, className: 'yuanwei-progress-popover', role: 'region', 'aria-label': t('progressDetails'), 'data-yuanwei-progress-popover': true, ...(progressHover.top === undefined ? {} : { style: { top: progressHover.top, maxHeight: `calc(100% - ${progressHover.top + 12}px)` } }), onMouseEnter: () => { clearTimeout(progressCloseTimer.current); progressCloseTimer.current = null; }, onMouseLeave: leaveProgress, onFocusCapture: () => { clearTimeout(progressCloseTimer.current); progressCloseTimer.current = null; }, onBlurCapture: leaveProgress },
          h('h3', null, t('progressDetails')), phases(), h('p', { 'data-yuanwei-progress-stage': true }, stageLabel), h('p', null, `${t('elapsed')} ${formatDuration(elapsedMs)}`),
          h('p', { 'data-yuanwei-progress-model': true }, progressModelText),
          h('p', { 'data-yuanwei-progress-computation': true }, computeText), cancelButton('popover')),
        visibleSettings && h('div', { id: 'yuanwei-model-settings', ref: settingsDialogRef, className: 'yuanwei-dialog', role: 'dialog', 'aria-label': t('settings'), 'data-yuanwei-settings': true, 'aria-busy': settingsLocked },
          h('div', { className: 'yuanwei-details-heading' }, h('h2', null, t('settings')), btn('×', () => closeSettings(), { 'aria-label': t('close'), title: t('close') })),
          h('p', null, t('settingsHint')),
          visibleSettings.migrationNotice&&h('p',{role:'status','data-yuanwei-migration-notice':true},t('migrationNotice').replace('{state}',t(visibleSettings.migrationNotice.autoIncrementalUpdate?'enabled':'disabled'))),
          h('div', { className: 'yuanwei-setting' }, h('b', null, t('featureTree')), h('p', { className: 'yuanwei-notice' }, t('regenerateHint')), btn(t('updatePending'), () => void openAnalysisPreview('update'), { disabled: !canAnalyze || !(analysis?.featurePendingCount > 0 || analysis?.newEntryCount > 0 || analysis?.sourceChanged), 'data-yuanwei-update-pending': true }), btn(t('regenerateFeatures'), () => void openAnalysisPreview(true), { disabled: !canAnalyze || visibleSettings.phase === 'saving', 'data-yuanwei-regenerate-features': true, 'data-yuanwei-regenerate-origin': 'settings' })),
          h('div',{className:'yuanwei-setting'},h('label',null,t('modelConcurrency'),h('select',{'aria-label':t('modelConcurrency'),value:visibleSettings.draft?.modelConcurrency??2,disabled:settingsLocked,onChange:e=>updateSettings({modelConcurrency:Number(e.target.value)})},...[1,2,3,4,5,6,7,8].map(n=>h('option',{key:n,value:n},n)))),h('p',{className:'yuanwei-notice'},t('concurrencyHint'))),
          h('div', { className: 'yuanwei-setting' }, h('b', null, t('projectSettings')), h('span', null, status?.root || workspace?.path), btn(t('choose'), () => { closeSettings(false); setChoosing(true); setRoot(status?.root ?? ''); }, { ref: anchorRef, disabled: busy || analysisPending })),
          visibleSettings.phase === 'loading' && h('p', { role: 'status' }, t('settingsLoading')),
          visibleSettings.draft && h(React.Fragment, null,
            h('div',null,h('label',{className:'yuanwei-follow-default'},h('input',{type:'checkbox',role:'switch','aria-label':t('autoUpdate'),'aria-checked':visibleSettings.draft.autoIncrementalUpdate,checked:visibleSettings.draft.autoIncrementalUpdate,disabled:settingsLocked,onChange:e=>updateSettings({autoIncrementalUpdate:e.target.checked})}),t('autoUpdate')),h('p',{className:'yuanwei-notice'},t('autoUpdateHint'))),
            h('label', { className: 'yuanwei-follow-default' }, h('input', { type: 'checkbox', 'aria-label': t('followDefault'), checked: visibleSettings.draft.followDefault, disabled: settingsLocked, onChange: event => updateSettings({ ...modelSelection(visibleSettings.payload, {}), followDefault: event.target.checked }) }), t('followDefault')),
            h('label', { className: 'yuanwei-setting' }, t('provider'), h('select', { 'aria-label': t('provider'), value: visibleSettings.draft.provider, disabled: settingsLocked || visibleSettings.draft.followDefault, onChange: event => updateSettings(modelSelection(visibleSettings.payload, { provider: event.target.value })) },
              !settingsGroup && h('option', { value: visibleSettings.draft.provider, disabled: true }, visibleSettings.draft.provider || '—'),
              ...settingsGroups.map(group => h('option', { key: group.id, value: group.id }, group.name || group.id)))),
            h('label', { className: 'yuanwei-setting' }, t('model'), h('select', { 'aria-label': t('model'), value: visibleSettings.draft.model, disabled: settingsLocked || visibleSettings.draft.followDefault || !settingsGroup?.models?.length, onChange: event => updateSettings(modelSelection(visibleSettings.payload, { provider: visibleSettings.draft.provider, model: event.target.value })) },
              !settingsModel && h('option', { value: visibleSettings.draft.model, disabled: true }, visibleSettings.draft.model || '—'),
              ...(settingsGroup?.models ?? []).map(model => h('option', { key: model.id, value: model.id }, model.name || model.id)))),
            settingsEfforts.length > 0 && h('label', { className: 'yuanwei-setting' }, t('reasoning'), h('select', { 'aria-label': t('reasoning'), value: visibleSettings.draft.reasoningEffort, disabled: settingsLocked || visibleSettings.draft.followDefault, onChange: event => updateSettings({ reasoningEffort: event.target.value }) },
              h('option', { value: '' }, t('modelDefault')), ...settingsEfforts.map(effort => h('option', { key: effort.id, value: effort.id }, effort.name || effort.id)))),
            !settingsGroups.some(group => group.models?.length) && h('p', { role: 'alert' }, t('noModels')),
            !!settingsGroups.length && !settingsModel && h('p', { role: 'alert' }, t('unavailableModel'))),
          (visibleSettings.payload?.catalog?.failures?.length > 0) && h('div', { className: 'yuanwei-notice', role: 'status' }, h('strong', null, t('catalogFailures')), ...visibleSettings.payload.catalog.failures.map(failure => h('p', { key: failure.id }, `${failure.name || failure.id}: ${failure.message}`))),
          visibleSettings.error && h('p', { className: 'yuanwei-notice', role: 'alert' }, visibleSettings.error),
          h('div', { className: 'yuanwei-actions' }, visibleSettings.phase === 'error' ? btn(t('retry'), () => void openSettings()) : btn(visibleSettings.phase === 'saving' ? t('savingSettings') : t('saveSettings'), () => void saveSettings(), { disabled: settingsLocked || (!visibleSettings.draft?.followDefault && !settingsModel) }), btn(t('close'), () => closeSettings()))),
        visiblePreview && h('div', { id: 'yuanwei-analysis-preview', ref: analysisDialogRef, className: 'yuanwei-dialog', role: 'dialog', 'aria-label': t(previewTitle), 'aria-busy': visiblePreview.phase === 'loading', 'data-yuanwei-analysis-preview': true },
          h('div', { className: 'yuanwei-details-heading' }, h('h2', null, t(previewTitle)), btn('×', () => closeAnalysisPreview(), { 'aria-label': t('close'), title: t('close') })),
          visiblePreview.phase === 'loading' && h('p', { role: 'status' }, t('previewLoading')),
          preview && h('p', { 'data-yuanwei-analysis-confirmation': true }, noEntries ? `${preview.generationPlan.estimateNote} ${t('estimatedModelCalls')}: 0` : confirmationText),
          (preview?.incrementalPlan||offerIncremental)&&h('p', {'data-yuanwei-new-entry-estimate':true},t('newEntryCount').replace('{n}',preview?.incrementalPlan?.newEntries??t('afterParse')),' · ',t('parentReviewCount').replace('{n}',preview?.incrementalPlan?.parentReviews??t('afterParse'))),
           preview&&h('p',{'data-yuanwei-preview-model':true},previewModelText),
          (preview?.incrementalPlan||offerIncremental)&&h('p',{'data-yuanwei-incremental-estimate':true},t('deltaFiles'),': ',preview?.incrementalPlan?.changedJavaFiles??t('afterParse'),' · ',pendingText(preview?.incrementalPlan?.ownPendingFeatures??preview?.incrementalPlan?.pendingFeatures,preview?.incrementalPlan?.descendantPendingFeatures),' · ',t('estimatedModelCalls'),': ',preview?.incrementalPlan?.estimatedCalls??t('afterParse')),
          offerIncremental&&h('label',{className:'yuanwei-follow-default'},h('input',{type:'checkbox',checked:preview?preview.autoFeatureUpdate===true:visiblePreview.generateFeatures!==false,disabled:visiblePreview.phase==='loading','aria-label':updateChoiceLabel,'data-yuanwei-update-choice':true,onChange:e=>void openAnalysisPreview(false,analysisReturnFocus.current,e.target.checked)}),updateChoiceLabel),
          preview?.generationPlan?.scale&&h('p',{'data-yuanwei-preview-scale':true},t('scaleJava'),': ',number(preview.generationPlan.scale.javaFiles),' · ',t('scaleHttp'),': ',number(preview.generationPlan.scale.httpEndpoints),' · ',t('scaleJobs'),': ',number(preview.generationPlan.scale.scheduledJobs)),
          preview?.knownScale && h('p',{'data-yuanwei-confirmation-scale':true},[['javaFiles','scaleJava'],['methods','scaleMethods'],['httpEndpoints','scaleHttp'],['scheduledJobs','scaleJobs'],['tables','scaleTables'],['tests','scaleTests']].map(([key,label])=>`${t(label)} ${preview.knownScale[key]??'—'}`).join(' / ')),
           preview?.willCallModel && preview?.generationPlan?.budgetBreakdown && h('p',{'data-yuanwei-budget-breakdown':true},`功能更新 ${preview.generationPlan.functionUpdateCalls} 次 + 新入口归类 ${preview.generationPlan.entryAssignmentCalls} 次 + 上级合并评估最多 ${preview.generationPlan.parentReviews} 次；每项最多补救 1 次；合计上界 ${preview.generationPlan.estimatedCalls} 次。输入约 ${preview.generationPlan.estimatedInputTokens} tokens（含补救及上级新摘要余量）。`),
          preview?.willCallModel && !preview?.generationPlan?.budgetBreakdown && h('p', { 'data-yuanwei-group-plan': true, className: 'yuanwei-notice' }, preview.generationPlan?.mode === 'scale' ? t('scaleCallEstimate') : preview.generationPlan?.mode === 'grouped-update' ? t('groupedUpdatePlan').replace('{groups}',preview.generationPlan.groupCount).replace('{calls}',preview.generationPlan.estimatedCalls).replace('{tokens}',(preview.generationPlan.estimatedInputTokens/10000).toFixed(1)) : preview.generationPlan?.mode === 'grouped' ? t('groupedPlan').replace('{groups}', preview.generationPlan.groupCount).replace('{calls}', preview.generationPlan.estimatedCalls).replace('{tokens}', ((preview.generationPlan.estimatedInputTokens ?? 0) / 10000).toFixed(1)).replace('{cached}', preview.generationPlan.cacheHits ?? 0) : !preview.generationPlan ? t('groupedUnknown') : ''),
          h('p',{'data-yuanwei-duration-estimate':true},preview?.generationPlan?.estimatedDurationMs!=null?'预计耗时：'+formatDuration(preview.generationPlan.estimatedDurationMs):t('durationAfterParse')),
          offerGeneration && h('label', { className: 'yuanwei-follow-default' }, h('input', { type: 'checkbox', checked: preview ? noEntries || preview.willCallModel : visiblePreview.generateFeatures !== false, disabled: visiblePreview.phase === 'loading', 'aria-label': !noEntries&&preview?.generationPlan?.estimatedCalls===0?t('cacheGenerationChoice'):generationChoiceLabel, 'data-yuanwei-generate-choice': true, onChange: event => void openAnalysisPreview(false, analysisReturnFocus.current, event.target.checked) }), !noEntries&&preview?.generationPlan?.estimatedCalls===0?t('cacheGenerationChoice'):generationChoiceLabel),
          visiblePreview.error && h('p', { role: 'alert', className: 'yuanwei-notice' }, visiblePreview.error),
           visiblePreview.phase==='error'&&h('p',{'data-yuanwei-model-settings-hint':true},t('modelSettingsHint'),btn(t('settings'),()=>void openSettings(),{'data-yuanwei-preview-settings':true})),
          h('div', { className: 'yuanwei-actions' }, visiblePreview.phase === 'error' && btn(t('retry'), () => void openAnalysisPreview(visiblePreview.regenerate, analysisReturnFocus.current, visiblePreview.generateFeatures)), btn(t('close'), () => closeAnalysisPreview()), btn(t(previewTitle==='incrementalConfirm'?'confirmIncrementalButton':previewTitle==='reanalyzeConfirm'?'confirmReanalyzeButton':previewTitle==='analysisConfirm'?'confirmFullButton':'confirmAnalysis'), () => void runAnalysis(), { disabled: noEntries || visiblePreview.phase !== 'ready' || !canAnalyze, 'data-yuanwei-analysis-confirm': true }))),
        (analysisRunning || visibleAction) && h('div', { className: 'yuanwei-progress', 'data-yuanwei-analysis-progress': true },
          phases(), h('p', { 'data-yuanwei-stage-model': true }, progressModelText),
          h('div', { className: 'yuanwei-progress-heading' }, h('span', { role: 'status', 'aria-live': 'polite' }, stagePercent === null && h('span', { className: 'yuanwei-spinner', 'aria-hidden': true }), `${visibleAction?.kind === 'starting' ? t('analysisStarting') : stageLabel} · ${stagePercent === null ? t('inProgress') : `${Math.round(stagePercent)}%`}`), h('span', { 'aria-live': 'off' }, ` · ${t('elapsed')} ${formatDuration(elapsedMs)}`), cancelButton('bar')),
          h('progress', { max: 100, ...(stagePercent === null ? {} : { value: stagePercent }), 'aria-label': stageLabel, 'aria-valuetext': stagePercent === null ? t('inProgress') : `${stageLabel} ${Math.round(stagePercent)}%` }),
          codePublished && h('p', { 'data-yuanwei-code-published': true }, t('codePublished'))),
        (visibleAnalysisError || analysis?.state === 'failed') && h('div', { role: 'alert', className: 'yuanwei-notice', style: { padding: '6px 12px', flexShrink: 0 } }, analysis?.state === 'failed' ? `${codePublished ? t('featureFailed') : failedStage}: ${analysis.error?.message || t('failed')} · ${retainedLabel}` : `${visibleAnalysisError} · ${retainedLabel}`),
        settingsNotice && settingsNotice.workspaceId === workspaceId && h('div', { role: 'status', style: { flexShrink: 0, padding: '6px 10px' } }, settingsNotice.text),
        detailsOpen && h('div', { id: 'yuanwei-status-details', ref: statusDetailsRef, className: 'yuanwei-details', role: 'region', 'aria-label': t('details'), style: { overflowWrap: 'anywhere' } },
          h('div', { className: 'yuanwei-details-heading' }, h('strong', null, t('title')), btn('×', () => closeDetails(true), { 'aria-label': t('closeDetails'), title: t('closeDetails') })),
          analysis?.computation && h('p', { className: 'yuanwei-notice', 'data-yuanwei-computation': true }, t(analysis.computation.path === 'experimental-shadow' ? 'computeExperimental' : 'computeFull'), ' · ', analysis.computation.engineMode ?? 'full', ' · ', formatDuration(analysis.computation.elapsedMs), analysis.computation.reason ? ` · ${analysis.computation.reason}` : '', analysis.computation.path === 'experimental-shadow' ? ' · ' + t(analysis.computation.shadow?.checked ? analysis.computation.shadow.equal ? 'shadowEqual' : 'shadowFallback' : 'shadowSkipped') : ''),
          groupProgress?.groups?.length > 0 && h('section', { 'data-yuanwei-group-results': true }, h('h3', null, t('groupedResults')), groupProgress.partial && h('p', { className: 'yuanwei-notice' }, t('groupPartial')),
            h('p', null, `${groupProgress.callsCompleted ?? 0} / ~${groupProgress.callsEstimated ?? 0} · ${t('groupUsage')} ${groupProgress.usage?.inputTokens ?? 0} / ${groupProgress.usage?.outputTokens ?? 0} tokens`),
            h('div', { style: { maxHeight: 280, overflow: 'auto' } }, h('table', null, h('tbody', null, ...groupProgress.groups.map(row => h('tr', { key: row.id }, h('th', { scope: 'row' }, row.name), h('td', null, t('group_' + row.status)), h('td', null, `${row.entries} ${t('groupEntries')}`), h('td', null, row.startedAt==null?'—':preciseDuration(row.elapsedMs)), h('td', null, `${row.usage?.inputTokens ?? 0} / ${row.usage?.outputTokens ?? 0}`), h('td', null, row.reason ?? ''))))))),
          analysis?.featureSummary?.ownPending !== undefined && h('p', { 'data-yuanwei-pending-counts': true }, t('pendingCounts').replace('{own}', analysis.featureSummary.ownPending).replace('{children}', analysis.featureSummary.descendantPending ?? 0)),
          (analysis?.pendingFeatures ?? []).length > 0 && h('div', { 'data-yuanwei-pending-reasons': true }, h('b', null, t('pendingReason')), h('ul', null, ...analysis.pendingFeatures.map(row => h('li', { key: row.id }, row.id, ' · ', (row.reasons ?? []).join('；'))))),
          h('div', { className: 'yuanwei-setting', 'data-yuanwei-feature-actions': true }, h('b', null, t('featureTree')), h('p', { className: 'yuanwei-notice' }, t('regenerateLocation')), btn(t('updatePending'), () => void openAnalysisPreview('update'), { disabled: !canAnalyze || !(analysis?.featurePendingCount > 0 || analysis?.newEntryCount > 0 || analysis?.sourceChanged), 'data-yuanwei-update-pending': true }), btn(t('regenerateFeatures'), () => void openAnalysisPreview(true, statusButtonRef.current), { disabled: !canAnalyze, 'data-yuanwei-regenerate-features': true, 'data-yuanwei-regenerate-origin': 'details' })),
          ...fields.map(([label, value]) => h('div', { key: label, style: { marginTop: 6 } }, h('b', null, `${label}：`), value ?? '—')), status?.stale && h('p', null, t('stale')), h('p', null, t('mode')), h('p', null, t('config')),
          analysis?.willCallModel === false && h('p', { 'data-yuanwei-no-model-call': true }, t('noModelCall')),
          hasUsage && h('p', { 'data-yuanwei-analysis-usage': true }, usageText),
          analysis?.repairAttempted && h('p', { 'data-yuanwei-repair-attempted': true }, t('repairOnce')),
          verificationIssues.length > 0 && h('section', { 'data-yuanwei-verification-issues': true }, h('h3', null, t('issueList')), ...[...issueGroups.values()].map(group => h('section', { key: group.key, className: 'yuanwei-issue-group', 'data-yuanwei-issue-group': group.id || group.key, 'aria-label': issueHeading(group) }, h('h4', null, issueHeading(group)), h('ol', null, ...group.issues.map((issue, index) => h('li', { key: `${issue.code || 'issue'}:${index}` },
            (issuePosition(issue) || typeof issue.location === 'string' && issue.location) && h('b', null, issuePosition(issue) || issue.location.slice(0, 200)),
            h('p', null, issueMessage(issue)),
            (issueFact(issue, 'expected') || issueFact(issue, 'actual')) && h('dl', null,
              issueFact(issue, 'expected') && h(React.Fragment, null, h('dt', null, `${t('expected')}：`), h('dd', null, issueFact(issue, 'expected'))),
              issueFact(issue, 'actual') && h(React.Fragment, null, h('dt', null, `${t('actual')}：`), h('dd', null, issueFact(issue, 'actual')))),
            issue.code && h('small', null, ` (${issue.code})`))))))),
          status?.analysisLimits?.length > 0 && h('p', { 'data-yuanwei-analysis-limits': true }, t('analysisBoundary')), h('small', null, t('command'))),
        (error || connectionError) && h('div', { role: 'alert', style: { flexShrink: 0, padding: '6px 10px', maxHeight: 84, overflow: 'auto', overflowWrap: 'anywhere', borderBottom: '1px solid var(--dsw-alias-border-l2)' } }, error || connectionError),
        !workspaceId && h('p', { style: { padding: 12 } }, t('noWorkspace')),
        (choosing || status?.state === 'unbound') && h('div', { className: status?.state === 'unbound' ? 'yuanwei-empty' : undefined, style: status?.state === 'unbound' ? undefined : { padding: 12, flexShrink: 0, maxHeight: '55%', overflow: 'auto' } },
          status?.state === 'unbound' && h('div', { 'data-yuanwei-unbound': true }, h('h2', null, t('unboundTitle')), h('p', null, t('empty')), btn(t('choose'), openWorkspacePicker, { className: 'yuanwei-primary' }),
            (status.boundWorkspaces || []).some(item => list.items.some(w => w.workspaceId === item.workspaceId)) && h('div', null, h('h3', null, t('boundProjects')), h('div', { className: 'yuanwei-shortcuts' }, ...(status.boundWorkspaces || []).filter(item => list.items.some(w => w.workspaceId === item.workspaceId)).map(item => btn(`${t('openProject')} ${item.title || item.root}`, () => selectWorkspace(item.workspaceId), { key: item.workspaceId, title: item.root }))))),
          h('p', null, status?.reason || t('empty')),
          (projectChoices.length?projectChoices:status?.projectCandidates??[]).length>0 && h('div',{'data-yuanwei-project-candidates':true,role:'group','aria-label':'选择 Java 工程根'},...(projectChoices.length?projectChoices:status?.projectCandidates??[]).map(item=>btn('选择 '+item.label,()=>{setRoot(item.root);setChoosing(true);setError('');},{key:item.root,title:item.root,'data-yuanwei-project-candidate':item.root}))),
          h('label', null, t('path'), h('input', { ref:rootInputRef, 'aria-label': t('path'), placeholder: workspace?.path, value: root, onChange: e => { setRoot(e.target.value); setError(''); }, style: { display: 'block', boxSizing: 'border-box', width: '100%', padding: 8, margin: '6px 0', color: 'inherit', background: 'transparent', border: '1px solid var(--dsw-alias-border-l2)', borderRadius: 'var(--dsw-radius-sm)' } })), h('div', { style: { display: 'flex', flexWrap: 'wrap', gap: 8 } }, btn(busy ? t('working') : t('bind'), () => void act('bind', { root }), { disabled: busy || analysisPending || !root.trim() }), btn(t('browser'), openWorkspacePicker), choosing && btn(t('close'), () => setChoosing(false)))),
        workspacePicker(),
        frameIssue && document && h('div', { role: 'alert', style: { padding: 10, flexShrink: 0 } }, h('p', null, frameIssue), btn(t('restore'), () => frameLife.current?.recover(true))),
        noFeatureTree && status?.hasGraph && h('div', { className: 'yuanwei-notice', 'data-yuanwei-feature-empty': true, style: { padding: '8px 12px', flexShrink: 0 } }, treeNotice, ' · ', btn(t(status.featureTreeUnavailable ? 'regenerateFeatures' : 'generateFeatures'), () => void openAnalysisPreview(true, analysisButtonRef.current), { disabled: !canAnalyze, 'data-yuanwei-generate-features': 'empty' })),
        status?.hasGraph && document && h('iframe', { ref: iframeRef, className: 'yuanwei-frame', key: `${workspaceId}:${document.root}:${document.version}:${frameRevision}`, title: t('graph'), srcDoc: document.html, onLoad: event => { if (event.target === iframeRef.current) frameLife.current?.load(); }, sandbox: 'allow-scripts allow-downloads', referrerPolicy: 'no-referrer', style: { width: '100%', minHeight: 0, minWidth: 0, flex: '1 1 0', border: 0, background: 'transparent' } }));
    }
    function Panel(props) { return h(PanelErrorBoundary, { t: props.t ?? t }, h(Body, props)); }
    ctx.effect(() => ctx.locale.register(NS, { zh, en }));
    ctx.effect(() => ctx.slots.inject('main', () => ctx.slots.register({ name: 'main', key: NS, locale: NS, inject: () => ({ hooks: { workspaceList: ctx.workspaces.list } }) }, Panel)));
    // Installed public entries: plugins=0, schedules=10, dsh-context=20. No DOM surgery.
    ctx.effect(() => ctx.slots.inject('sidebar.panellist', () => ctx.slots.register({ name: 'sidebar.panellist', id: NS, order: 21, locale: NS, label: () => t('title') }, NavIcon)));
    ctx.effect(() => {
      let closed = false, request; const consumed = new Map();
      const target = () => { const sessionId = ctx.sidebarRight.mounted.getSnapshot(); const workspace = ctx.workspaces.list.getSnapshot().items.find(w => w.sessionIds.includes(sessionId)); return { sessionId, workspaceId: workspace?.workspaceId }; };
      const keyOf = value => `${value.sessionId ?? ''}:${value.workspaceId ?? ''}`;
      let targetKey = keyOf(target());
      const poller = serialPoll(async () => {
        if (closed) return;
        retireLegacyTabs(); // Also retry adoption races, without another background loop.
        const { sessionId, workspaceId } = target(); if (!sessionId || !workspaceId) return;
        const key = keyOf({ sessionId, workspaceId }); request = new AbortController();
        try {
          const intent = await api(workspaceId, `intent.json?session=${encodeURIComponent(sessionId)}`, undefined, request.signal);
          if (!closed && keyOf(target()) === key && intent.open > (consumed.get(sessionId) ?? 0)) { captureWorkspace(); ctx.layout.selectPanel(NS); consumed.set(sessionId, intent.open); }
        } catch (cause) { if (!closed && keyOf(target()) === key) throw cause; }
        finally { request = undefined; }
      });
      const changed = () => { if (closed) return; const nextKey = keyOf(target()); if (nextKey !== targetKey) { targetKey = nextKey; request?.abort(); poller.reset(); } else poller.wake(); };
      const subscriptions = [ctx.sidebarRight.mounted.subscribe(changed), ctx.workspaces.list.subscribe(changed)];
      return () => { closed = true; poller.dispose(); request?.abort(); for (const unsubscribe of subscriptions) unsubscribe(); };
    });
  } };
} });
