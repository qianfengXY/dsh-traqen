import test from 'node:test';import assert from 'node:assert/strict';import vm from 'node:vm';import fs from 'node:fs/promises';import path from 'node:path';
const root=path.resolve(import.meta.dirname,'../../..'),source=await fs.readFile(path.join(root,'viewer/analysis_progress.js'),'utf8'),box={};vm.runInNewContext(source,box);const view=box.TraqenAnalysisProgress;
const h=(type,props,...children)=>({type,props:props??{},children:children.flat(Infinity).filter(v=>v!=null&&v!==false&&v!==true)}),nodes=v=>typeof v==='object'?[v,...v.children.flatMap(nodes)]:[],text=v=>typeof v==='object'?v.children.map(text).join(''):String(v),inTab=(tree,id)=>nodes(tree).find(n=>n.props.id==='ap-'+id);
import {fixtures,snapshots} from './fixtures/progress.mjs';
test('T76 shared four tabs and synthetic workspace snapshot counts; no fabricated history',()=>{
 for(const w of snapshots.workspaces){const tree=view.render(h,{status:w.status,runs:w.runs,estimate:w.estimate});assert.equal(nodes(tree).filter(n=>n.props.role==='tab').length,4);const overview=text(inTab(tree,'overview'));assert.match(overview,new RegExp(String(w.status.analysis.progress.scale.javaFiles)));assert.match(overview,new RegExp(`${w.status.analysis.featureSummary.verified} / ${w.status.analysis.featureSummary.total}`));assert.match(text(inTab(tree,'history')),/暂无记录（从本版本开始记录）/);if(w.title==='Example Java'){assert.match(overview,/本节点 1/);assert.match(overview,/下级 2/);assert.match(overview,/未归类入口 —/);assert.match(overview,/总上界（含补救） 6/);}}
});
test('T87 actual unassigned count is separate from pending paid work and legacy is unknown',()=>{
 const status={analysis:{featureSummary:{total:74,verified:74,ownPending:0,descendantPending:0},featurePendingCount:0,newEntryCount:0,unassignedEntries:['http:GET /admin/test'],unassignedEntryCount:1}};
 let tree=view.render(h,{status}),overview=inTab(tree,'overview');assert.match(text(overview),/未归类入口 1/);assert.equal(nodes(overview).filter(n=>n.props['data-progress-pending']).length,0);
 status.analysis.unassignedEntries=[];status.analysis.unassignedEntryCount=0;status.analysis.newEntryCount=2;overview=inTab(view.render(h,{status}),'overview');assert.match(text(overview),/未归类入口 0/);assert.equal(nodes(overview).filter(n=>n.props['data-progress-pending']).length,1);
 delete status.analysis.unassignedEntryCount;overview=inTab(view.render(h,{status}),'overview');assert.match(text(overview),/未归类入口 —/);assert.doesNotMatch(text(overview),/未归类入口 2/);
});
test('T87 plugin prelude is the exact shared progress view, not a divergent copy',async()=>{
 const client=await fs.readFile(path.join(root,'plugins/dsh-yuanwei/client.js'),'utf8');assert.ok(client.startsWith('// BEGIN GENERATED T76 SHARED VIEW\n'+source+'// END GENERATED T76 SHARED VIEW\n'));
});
test('T76 history filters/details and result comparison/per-call reasons without raw output',()=>{
 let ui={tab:'history'},props={status:fixtures.cases.partial.status,runs:fixtures.runs,ui,setUI:v=>ui=v};let tree=view.render(h,props),history=inTab(tree,'history');assert.equal(nodes(history).filter(n=>n.props['data-run-detail']).length,3);const outcome=nodes(history).find(n=>n.type==='select'&&n.props['aria-label']==='全部结果');outcome.props.onChange({target:{value:'partial'}});tree=view.render(h,{...props,ui});history=inTab(tree,'history');const detail=nodes(history).filter(n=>n.props['data-run-detail']);assert.equal(detail.length,1);detail[0].props.onClick();assert.equal(ui.tab,'result');assert.equal(ui.runId,'fixture-partial');const result=text(inTab(view.render(h,{...props,ui}),'result'));for(const expected of ['代码变化（不用模型）','功能树变化（模型）','前后对比','查看每次调用','1,500','查看原因'])assert.ok(result.includes(expected),expected);assert.doesNotMatch(result,/MODEL_RAW_MARKER/);
 ui={tab:'history',kind:'full'};tree=view.render(h,{...props,ui});assert.equal(nodes(inTab(tree,'history')).filter(n=>n.props['data-run-detail']).length,1);
});
test('T76 active/idle progress and controls reuse passed callbacks; all-cache zero-model text',()=>{
 const actions=[],props={status:fixtures.live,runs:[],ui:{tab:'current'},onAction:(...a)=>actions.push(a)};let tree=view.render(h,props),current=inTab(tree,'current');const stop=nodes(current).find(n=>n.props['data-yuanwei-analysis-cancel']);assert.equal(stop.props.disabled,false);stop.props.onClick();assert.deepEqual(actions[0],['stop']);assert.equal(nodes(current).find(n=>n.type==='progress').props.value,67);assert.match(text(current),/进行中/);const next=structuredClone(fixtures.live);next.analysis.progress.percent=80;tree=view.render(h,{...props,status:next});assert.equal(nodes(inTab(tree,'current')).find(n=>n.type==='progress').props.value,80);
 next.analysis.state='ready';next.analysis.progress.model.callsEstimated=0;next.analysis.progress.groups.forEach(g=>g.status='cached');tree=view.render(h,{...props,status:next});current=inTab(tree,'current');assert.match(text(current),/当前没有分析在运行/);assert.match(text(current),/本次不调用模型（全部命中缓存）/);assert.equal(nodes(current).find(n=>n.props['data-yuanwei-analysis-cancel']).props.disabled,true);
});
test('T78 progress page has one accessible close and no duplicate analysis/settings controls',()=>{
 let closed=0;const tree=view.render(h,{status:snapshots.workspaces[0].status,close:()=>closed++});
 const header=nodes(tree).find(n=>n.type==='header');const buttons=nodes(header).filter(n=>n.type==='button');assert.equal(buttons.length,1);assert.equal(buttons[0].props['aria-label'],'关闭分析进度');buttons[0].props.onClick();assert.equal(closed,1);
 assert.equal(nodes(tree).filter(n=>n.props['data-progress-analyze']||n.props.role==='switch').length,0);
 assert.doesNotMatch(source,/fetch\(|localStorage|analysis-preview\.json|evolutionRequestEstimate/);
});
test('T78 running overview retains published scale; usage card explains its starting version',()=>{
 const status=structuredClone(fixtures.live);status.analysis.publishedScale={javaFiles:772,classes:623,methods:2904,httpEndpoints:60,tables:14,tests:630};status.analysis.progress.scale={javaFiles:null};status.analysis.codePublished=false;
 const overview=inTab(view.render(h,{status}),'overview');const cards=nodes(overview).filter(n=>n.type==='article');assert.match(text(cards[0]),/772/);assert.match(text(cards[0]),/2,904/);assert.match(text(cards[3]),/自本版本起/);
});
test('T78 success has no placeholder reason or retry; failed result alone owns retry',()=>{
 for(const kind of ['success','failed','partial']){const status=fixtures.cases[kind].status,tree=view.render(h,{status,runs:fixtures.runs,ui:{tab:'result',runId:'fixture-'+kind}});const result=inTab(tree,'result'),notice=nodes(result).find(n=>n.props.className==='ap-notice');assert.doesNotMatch(text(notice),/成功 · —/);assert.equal(nodes(result).filter(n=>n.props['data-yuanwei-retry-groups']).length,kind==='success'?0:1);assert.equal(nodes(inTab(tree,'current')).filter(n=>n.props['data-yuanwei-retry-groups']).length,0);}
});
test('T78 Escape ignores input, select, contenteditable and composition',()=>{
 assert.equal(view.canClose({key:'Escape',target:{closest:()=>null}}),true);for(const key of ['input','textarea','select','contenteditable','textbox'])assert.equal(view.canClose({key:'Escape',target:{closest:()=>({kind:key})}}),false);assert.equal(view.canClose({key:'Enter'}),false);assert.equal(view.canClose({key:'Escape',isComposing:true}),false);
});

test('T125 failed live analysis supersedes stale success in overview',()=>{
 const status={analysis:{state:'failed',startedAt:2,featureSummary:{verified:15,total:18}}};
 const overview=inTab(view.render(h,{status,runs:[{startedAt:1,outcome:'success'}]}),'overview');
 assert.match(text(overview),/15 \/ 18/);assert.ok(nodes(overview).some(n=>n.props['data-state']==='failed'));
 assert.ok(!nodes(overview).some(n=>n.props['data-state']==='success'));
});
