import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import {evolveFeatures,evolutionEstimate} from '../feature-evolution.js';
const R='f_root0001',M='f_module01',A='f_leaf0001',B='f_leaf0002';
const evidence={file:'src/main/java/C.java',startLine:1,endLine:3};
const statements=[{text:'source declaration',evidence:[{type:'code',...evidence}]}];
const leaf=(id,entry)=>({id,parent:M,order:0,title:id,summary:'original '+id,bindings:[{node:entry,role:'entry'}],statements:structuredClone(statements)});
async function fixture(t,respond){
 const cache=await fs.realpath(await fs.mkdtemp(path.join(os.tmpdir(),'t73-evolution-')));assert.ok(path.basename(cache).startsWith('t73-evolution-'));t.after(()=>fs.rm(cache,{recursive:true,force:true}));const build=path.join(cache,'build-fixture');await fs.mkdir(build);
 const data={schemaVersion:'0.1',source:{indexCommit:'a'.repeat(40),analyzer:'fixture',draftedBy:'ai',materials:[]},features:[{id:R,parent:null,order:0,title:'domain',summary:'domain old',bindings:[],statements:structuredClone(statements)},{id:M,parent:R,order:0,title:'module',summary:'module old',bindings:[],statements:structuredClone(statements)},leaf(A,'e1'),leaf(B,'e2')],unassigned:{entries:['e3']}};
 const graph={nodes:['e1','e2','e3'].flatMap(id=>[{id,kind:'entrypoint'},{id:'method-'+id,kind:'symbol',symbolKind:'method',evidence}]),edges:['e1','e2','e3'].map(id=>({from:id,to:'method-'+id,kind:'handled_by'})),analyzer:{version:'fixture'}};
 const input={sourceCommit:'a'.repeat(40),index:graph,bindingEvidence:graph.nodes.map(n=>({node:n.id,evidence})),documents:{}};
 const prepared={context:{root:cache,commit:'a'.repeat(40),build},chosen:{provider:'fixture',model:'fixture'},inputs:{index:graph,modelInput:input,inputDigest:'fixture'}};
 const requests=[];let latest,checks=0;
 const service={cacheRoot:cache,records:new Map(),now:()=>Date.now(),async draft(_s,_r,_m,{repair,onUsage}){requests.push(structuredClone(repair.input));const response=await respond(repair.input);repair.apply(response);onUsage?.({},[{state:'complete',usage:{inputTokens:2,outputTokens:1,totalTokens:3}}]);},async groupBridge(command,_prepared,{response}){assert.equal(command,'verify-tree');checks++;const candidate=JSON.parse(await fs.readFile(response));assert.equal(new Set(candidate.features.map(f=>f.id)).size,candidate.features.length);return{ok:true};}};
 const run=async (impact,extra={})=>{const result=await evolveFeatures(service,{workspaceId:'fixture'},{buildId:'build-fixture'},prepared,data,impact,{current:()=>!t.signal.aborted,onProgress:p=>latest=p,...extra});return{result,data:JSON.parse(await fs.readFile(path.join(build,'ai-features.json'))),impact:JSON.parse(await fs.readFile(path.join(build,'feature-impact.json'))),latest};};
 return{data,graph,prepared,service,requests,run,get checks(){return checks;}};
}
const update=input=>({features:input.badFeatures.map(f=>({...f,summary:'updated',statements}))});
test('T73b changed leaf gets scoped model update then lightweight module review; unchanged module skips domain',async t=>{
 const h=await fixture(t,input=>input.operation==='update-feature'?update(input):{changed:false});h.data.features.find(f=>f.id===M).statements=[{text:'original parent statement',evidence:[{type:'code',file:'src/main/java/Removed.java',startLine:1,endLine:2}]}];const sibling=structuredClone(h.data.features.find(f=>f.id===B));const result=await h.run({pendingFeatureIds:[A],entryReviewIds:[],sourceChanged:true});assert.equal(result.data.features.find(f=>f.id===M).statements[0].text,'original parent statement');
 assert.deepEqual(h.requests.map(r=>r.operation),['update-feature','review-module']);assert.deepEqual(h.requests[0].badFeatures.map(f=>f.id),[A]);assert.equal(h.requests[1].children.find(f=>f.id===A).summary,'updated');assert.equal(h.requests[1].scopeGraph,undefined);assert.deepEqual(result.data.features.find(f=>f.id===B),sibling);assert.equal(result.result.partialUpdate,false);assert.equal(h.checks,3);
});
test('T73b module prose change alone triggers domain review with latest module overview',async t=>{
 const h=await fixture(t,input=>input.operation==='update-feature'?update(input):input.operation==='review-module'?{changed:true,title:'new module',summary:'new module summary'}:{changed:false});const result=await h.run({pendingFeatureIds:[A],entryReviewIds:[],sourceChanged:true});
 assert.deepEqual(h.requests.map(r=>r.operation),['update-feature','review-module','review-domain']);assert.equal(h.requests[2].children[0].summary,'new module summary');assert.equal(result.result.partialUpdate,false);
});
test('T73b new Controller entry is assigned by the model without replacing unrelated feature prose',async t=>{
 const h=await fixture(t,input=>input.operation==='assign-entry'?{assignTo:A}:{changed:false});h.data.unassigned.entries=['e3'];const old=structuredClone(h.data.features.find(f=>f.id===B));const result=await h.run({pendingFeatureIds:[],entryReviewIds:['e3'],sourceChanged:true});
 assert.deepEqual(h.requests.map(r=>r.operation),['assign-entry','review-module']);assert.ok(h.requests[0].scopeGraph.nodes.some(n=>n.id==='method-e3'));assert.deepEqual(result.data.features.find(f=>f.id===B),old);assert.deepEqual(result.data.unassigned.entries,[]);assert.ok(result.data.features.find(f=>f.id===A).bindings.some(b=>b.node==='e3'));assert.equal(evolutionEstimate(h.data,{pendingFeatureIds:[],entryReviewIds:['e3']}).newEntries,1);
});
test('T73b model may add a leaf and a module only under an existing business domain',async t=>{
 const h=await fixture(t,input=>input.operation==='assign-entry'?{newModule:{id:'f_newmod01',parent:R,order:2,title:'new module',summary:'new',bindings:[],statements},feature:{...leaf('f_newleaf1','e3'),parent:'f_newmod01'}}:{changed:false});h.data.unassigned.entries=['e3'];const result=await h.run({pendingFeatureIds:[],entryReviewIds:['e3']});assert.ok(result.data.features.some(f=>f.id==='f_newleaf1'));assert.deepEqual(h.requests.map(r=>r.operation),['assign-entry','review-module','review-domain']);
});
test('T73b deleted single entry is removed by scoped repair while surviving bindings remain',async t=>{
 const h=await fixture(t,input=>input.operation==='update-feature'?{features:input.badFeatures.map(f=>({...f,bindings:[{node:'e3',role:'entry'}],statements}))}:{changed:false});h.data.features.find(f=>f.id===A).bindings.push({node:'e3',role:'entry'});h.graph.nodes=h.graph.nodes.filter(n=>n.id!=='e1');h.graph.edges=h.graph.edges.filter(e=>e.from!=='e1');const result=await h.run({pendingFeatureIds:[A],deletedEntries:[{featureId:A,entries:['e1'],allEntriesDeleted:false}],entryReviewIds:[]});assert.deepEqual(result.data.features.find(f=>f.id===A).bindings,[{node:'e3',role:'entry'}]);assert.equal(result.result.partialUpdate,false);
});
test('T73b deleting every entry of one feature requires explicit model deletion; siblings survive',async t=>{
 const h=await fixture(t,input=>input.operation==='delete-feature'?{delete:true}:{changed:false});h.graph.nodes=h.graph.nodes.filter(n=>n.id!=='e1');h.graph.edges=h.graph.edges.filter(e=>e.from!=='e1');const sibling=structuredClone(h.data.features.find(f=>f.id===B));const result=await h.run({pendingFeatureIds:[A],entryReviewIds:[],deletedEntries:[{featureId:A,entries:['e1'],allEntriesDeleted:true}]});assert.equal(result.data.features.some(f=>f.id===A),false);assert.deepEqual(result.data.features.find(f=>f.id===B),sibling);assert.deepEqual(h.requests.map(r=>r.operation),['delete-feature','review-module']);
});
test('T73b out-of-scope feature replacement fails closed and remains pending',async t=>{
 const h=await fixture(t,()=>({features:[leaf(B,'e2')]}));const result=await h.run({pendingFeatureIds:[A],entryReviewIds:[]});assert.equal(result.result.partialUpdate,true);assert.deepEqual(result.data.features,h.data.features);assert.deepEqual(result.impact.pendingFeatureIds,[A]);assert.equal(result.latest.failed,1);
});
test('T73b unmapped semantic code change gets a bounded model review; unchanged source makes zero calls',async t=>{
 const h=await fixture(t,()=>({unchanged:true}));await h.run({pendingFeatureIds:[],entryReviewIds:[],sourceChanged:false});assert.equal(h.requests.length,0);await h.run({pendingFeatureIds:[],entryReviewIds:[],sourceChanged:true,sourceChangeFacts:{changedFiles:['src/main/java/Unused.java']}});assert.equal(h.requests.length,1);assert.equal(h.requests[0].operation,'review-unmapped-change');assert.equal(h.requests[0].index,undefined);
});

test('T73b parent failure retries only that review and does not rewrite a verified child again',{timeout:3000},async t=>{
 let fail=true;const h=await fixture(t,input=>{if(input.operation==='update-feature')return update(input);if(fail)throw Error('synthetic parent unavailable');return{changed:false};});
 const first=await h.run({pendingFeatureIds:[A],entryReviewIds:[],sourceChanged:true});assert.equal(first.result.partialUpdate,true);assert.deepEqual(first.impact.pendingFeatureIds,[M]);assert.equal(first.data.features.find(f=>f.id===A).summary,'updated');
 h.data.features=first.data.features;h.data.unassigned=first.data.unassigned;fail=false;const second=await h.run(first.impact);assert.equal(second.result.partialUpdate,false);assert.deepEqual(h.requests.map(r=>r.operation),['update-feature','review-module','review-module']);assert.equal(second.data.features.find(f=>f.id===A).summary,'updated');
});
test('T73b unmapped semantic review can select a bounded existing feature and then review its parent',async t=>{
 const h=await fixture(t,input=>input.operation==='review-unmapped-change'?{unchanged:false,affectedFeatureIds:[A]}:input.operation==='update-feature'?update(input):{changed:false});const result=await h.run({pendingFeatureIds:[],entryReviewIds:[],sourceChanged:true});assert.deepEqual(h.requests.map(r=>r.operation),['review-unmapped-change','update-feature','review-module']);assert.equal(result.result.partialUpdate,false);
});
test('T73b newly detected scheduled-job entry follows the same model placement scope as HTTP',async t=>{
 const h=await fixture(t,input=>input.operation==='assign-entry'?{assignTo:A}:{changed:false});h.graph.nodes.find(n=>n.id==='e3').protocol='job';const result=await h.run({pendingFeatureIds:[],entryReviewIds:['e3'],sourceChanged:true});assert.equal(h.requests[0].scopeGraph.nodes.find(n=>n.id==='e3').protocol,'job');assert.ok(result.data.features.find(f=>f.id===A).bindings.some(b=>b.node==='e3'));
});

test('T73b program rejection rolls back placement metadata and never reviews or counts a rejected child',async t=>{
 const h=await fixture(t,()=>({assignTo:A}));const bridge=h.service.groupBridge.bind(h.service);let reject=true;h.service.groupBridge=async(...args)=>{const checked=await bridge(...args);if(reject){reject=false;return{ok:false};}return checked;};const result=await h.run({pendingFeatureIds:[],entryReviewIds:['e3'],sourceChanged:true});assert.equal(result.result.updatedAny,false);assert.deepEqual(result.data.generation.updatedFeatureIds,[]);assert.equal(h.requests.length,1);assert.deepEqual(result.data.features,h.data.features);assert.deepEqual(result.impact.entryReviewIds,['e3']);
});

test('T73b same-commit verified patches are reused with zero additional model calls',async t=>{
 const h=await fixture(t,input=>input.operation==='update-feature'?update(input):{changed:false});const impact={pendingFeatureIds:[A],entryReviewIds:[],sourceChanged:true};await h.run(impact);assert.equal(h.requests.length,2);const reused=await h.run(impact);assert.equal(h.requests.length,2);assert.equal(reused.data.generation.groupProgress.callsCompleted,0);assert.ok(reused.data.generation.groupProgress.groups.every(g=>g.status==='cached'));
});
test('T73b failed-only retry preflights passed patch caches before any new paid request',async t=>{
 const h=await fixture(t,input=>input.operation==='update-feature'?update(input):{changed:false});const impact={pendingFeatureIds:[A],entryReviewIds:[],sourceChanged:true};const first=await h.run(impact),key=first.data.generation.groupProgress.groups[0].cacheKey,file=path.join(h.service.cacheRoot,'t73-patches-v1',key+'.json');const value=JSON.parse(await fs.readFile(file));value.responseHash='invalid';await fs.writeFile(file,JSON.stringify(value));await assert.rejects(h.run(impact,{protectedCacheKeys:[key],onlyGroupIds:['review-module:'+M]}),/已通过补丁缓存/);assert.equal(h.requests.length,2);
});


test('T75 two consecutive contract failures stop subsequent paid operations and keep a stable estimate',async t=>{
 const h=await fixture(t,()=>{throw Error('AI 定点修复返回了全树或范围外字段');});const C='f_leaf0003';h.data.features.push(leaf(C,'e4'));h.graph.nodes.push({id:'e4',kind:'entrypoint'},{id:'method-e4',kind:'symbol',symbolKind:'method',evidence});h.graph.edges.push({from:'e4',to:'method-e4',kind:'handled_by'});const impact={pendingFeatureIds:[A,B,C],entryReviewIds:['e3'],sourceChanged:true},estimate=evolutionEstimate(h.data,impact).estimatedCalls;const result=await h.run(impact);assert.equal(h.requests.length,2);assert.equal(result.latest.failed,2);assert.equal(result.latest.stopped,2);assert.equal(result.latest.callsEstimated,estimate);assert.equal(result.latest.plannedCalls,estimate);assert.match(result.latest.circuitReason,/已停止以避免浪费用量/);assert.deepEqual(result.impact.pendingFeatureIds,[A,B,C]);assert.deepEqual(result.impact.entryReviewIds,['e3']);assert.deepEqual(result.data.features,h.data.features);
});

test('T75 repeated transient provider errors stop after two actual attempts, before the next group',async t=>{
 const h=await fixture(t,()=>{const error=Error('429 fixture rate limit');error.status=429;throw error;});h.service.retryWait=async()=>{};const result=await h.run({pendingFeatureIds:[A,B],entryReviewIds:[],sourceChanged:true});assert.equal(h.requests.length,2);assert.equal(result.latest.failed,1);assert.equal(result.latest.stopped,1);assert.match(result.latest.circuitReason,/已停止以避免浪费用量/);assert.deepEqual(result.impact.pendingFeatureIds,[A,B]);
});

test('T73b cumulative service usage is counted once per actual call, not again for every parent review',async t=>{
 const h=await fixture(t,input=>input.operation==='update-feature'?update(input):{changed:false});
 const draft=h.service.draft.bind(h.service);
 h.service.draft=async(state,result,chosen,options)=>{const prior=h.service.records.get(state.workspaceId)?.usageCalls??[];return draft(state,result,chosen,{...options,onUsage:(usage,calls)=>{const all=[...prior,...calls];h.service.records.set(state.workspaceId,{usageCalls:all});options.onUsage(usage,all);}});};
 const result=await h.run({pendingFeatureIds:[A],entryReviewIds:[],sourceChanged:true});
 assert.equal(h.requests.length,2);assert.equal(result.latest.callsCompleted,2);assert.equal(result.latest.usage.totalTokens,6);assert.equal(result.data.generation.usageCalls.length,2);
});


test('T75b one changed leaf plus one new entry uses at most six attempts with one parent batch',async t=>{
 const h=await fixture(t,input=>input.operation==='update-feature'?update(input):input.operation==='assign-entry'?{assignTo:A}:{changed:false});
 const result=await h.run({pendingFeatureIds:[A],entryReviewIds:['e3'],sourceChanged:true,batchParentReviews:true});
 assert.deepEqual(h.requests.map(r=>r.operation),['update-feature','assign-entry','review-parents']);assert.equal(result.latest.callsEstimated,6);assert.equal(result.latest.callsCompleted,3);assert.equal(result.result.partialUpdate,false);assert.deepEqual(result.impact.pendingFeatureIds,[]);
});
test('T75b parent batch rejects unrelated IDs and keeps its parents pending',async t=>{
 const h=await fixture(t,input=>input.operation==='update-feature'?update(input):{reviews:[{id:B,changed:true,title:'outside',summary:'outside'}]});
 const result=await h.run({pendingFeatureIds:[A],entryReviewIds:[],sourceChanged:true,batchParentReviews:true});assert.equal(result.result.partialUpdate,true);assert.ok(result.impact.pendingFeatureIds.includes(M));assert.equal(result.data.features.find(f=>f.id===B).summary,'original '+B);
});
