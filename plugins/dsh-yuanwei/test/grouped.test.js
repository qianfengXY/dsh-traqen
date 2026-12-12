import test from 'node:test';
import assert from 'node:assert/strict';
import * as fs from 'node:fs/promises';
import path from 'node:path';
import os from 'node:os';
import { execFileSync } from 'node:child_process';
import { generateGroups, refreshCached, groupCacheKey } from '../feature-groups.js';
import { atomicJson, noLinks, parseFeatureResponse } from '../ai-features.js';

async function fixture(t, options = {}) {
  const cache = await fs.realpath(await fs.mkdtemp(path.join(os.tmpdir(), 't66-groups-')));
  t.after(() => fs.rm(cache, { recursive: true, force: true }));
  const root = path.join(cache, 'repo'), build = path.join(cache, 'build-fixture'); await fs.mkdir(root); await fs.mkdir(build);
  for (const args of [['init','-q'],['-c','user.name=Test','-c','user.email=t@invalid','-c','core.hooksPath=/dev/null','commit','--allow-empty','-qm','fixture']]) execFileSync('git',args,{cwd:root});
  const commit = execFileSync('git',['rev-parse','HEAD'],{cwd:root,encoding:'utf8'}).trim();
  const groups = Array.from({length:options.groupCount??2},(_,i)=>i).map(i => ({ id: 'g_test'+i, key:'Controller'+i, entryIds:['http:GET /'+i], contentHash:'content'+i, file:'group'+i+'.json', inputBytes:200,
    scopeNodeIds:['http:GET /'+i], bindingEvidence:{}, input:{version:'fixture',group:i,entries:[{id:'http:GET /'+i}]} }));
  for(const g of groups) await fs.writeFile(path.join(build,g.file),JSON.stringify(g));
  const calls = [], events = [];
  const service = { cacheRoot:cache,groupCacheRoot:path.join(cache,'groups'),now:()=>Date.now(),disposed:false,
    llm:{async *stream(request){const input=JSON.parse(request.messages[0].content[0].text),kind=input.features?'summary':'group';calls.push({kind,id:input.group});options.onCall?.({kind,id:input.group});
      if(options.fail?.({kind,id:input.group}))throw Error('fixture model failure');
      const response=kind==='summary'?{domains:[{title:'测试业务',modules:[{title:'业务模块',features:input.features.map(f=>f.id)}]}]}:{features:input.entries.map(e=>({title:'已核对功能',summary:options.summary??'一句摘要',bindings:[{role:'entry',node:e.id}],statements:[]})),unassigned:{entries:[]}};
      yield{type:'text-delta',text:JSON.stringify(response)};yield{type:'usage',usage:{inputTokens:30,outputTokens:10,totalTokens:40}};yield{type:'finish',reason:{kind:'stop'}};}},
    async groupBridge(command,prepared,extra){if(command==='verify'){const response=JSON.parse(await fs.readFile(extra.response,'utf8')),group=JSON.parse(await fs.readFile(extra.group,'utf8'));
      const result={ok:true,features:response.features.map((f,i)=>({...f,id:'f_'+group.id.slice(2)+'_'+i})),unassigned:response.unassigned,anchors:group.bindingEvidence};
      await atomicJson(extra.result,result,cache);return{ok:true};}
      const results=JSON.parse(await fs.readFile(extra.result,'utf8')),aggregation=JSON.parse(await fs.readFile(extra.aggregation,'utf8'));
      const data={features:results.filter(r=>r.ok).flatMap(r=>r.features),unassigned:{entries:results.flatMap(r=>r.unassigned.entries)}};
      await atomicJson(path.join(build,'ai-features.json'),data,cache);return{aggregationValid:!!aggregation.domains,unassigned:data.unassigned.entries.length};}
  };
  const prepared={context:{root,cache,build,commit},chosen:{provider:'fake',model:'fake'},inputs:{groupPlan:{groups,groupCount:groups.length},index:{}}};
  const run=(signal=new AbortController().signal,extra={})=>generateGroups(service,prepared,{signal,current:()=>true,onProgress:value=>events.push(structuredClone(value)),...extra},{atomicJson,noLinks,parseFeatureResponse});
  return{cache,build,groups,calls,events,service,prepared,run};
}

test('groups, one summary, aggregate usage, then every request is a verified cache hit',async t=>{
 const f=await fixture(t);const first=await f.run();assert.equal(first.report.passedGroups,2);assert.equal(f.calls.length,3);assert.equal(first.report.usage.totalTokens,120);assert.equal(first.calls.length,3);for(const c of first.calls){assert.ok(Number.isFinite(c.durationMs));assert.equal(c.durationMs,c.elapsedMs);assert.equal(c.durationMs,c.finishedAt-c.startedAt);}
 const second=await f.run();assert.equal(second.report.cachedGroups,2);assert.equal(second.report.summary.status,'cached');assert.equal(f.calls.length,3);assert.deepEqual(second.report.usage,{});
 assert(f.events.some(e=>e.groups[0].status==='calling'));assert(f.events.some(e=>e.groups[0].status==='verifying'));
});

test('T88 oversized final summary uses deterministic fallback without a model call and resumes free',async t=>{
 const f=await fixture(t,{summary:'长'.repeat(10000)}),first=await f.run();
 assert.equal(f.calls.filter(c=>c.kind==='summary').length,0);assert.equal(first.report.summary.status,'skipped-budget');assert.equal(first.report.summary.fallbackUsed,true);assert.equal(first.data.features.length,2);
 assert.ok(first.report.summary.inputBytes>first.report.summary.inputBudgetBytes);assert.equal(first.report.verifiedGroups,2);
 const before=f.calls.length,second=await f.run();assert.equal(f.calls.length,before);assert.equal(second.report.cachedGroups,2);assert.equal(second.report.verifiedGroups,2);assert.deepEqual(second.data,first.data);
});

test('T88 complete group-file budget is checked before any group charge; other groups still publish',async t=>{
 const f=await fixture(t),file=path.join(f.build,'group1.json');const group=JSON.parse(await fs.readFile(file,'utf8'));
 await fs.writeFile(file,JSON.stringify({...group,scopePadding:'x'.repeat(256*1024)}));
 const result=await f.run();assert.deepEqual(f.calls.filter(c=>c.kind==='group').map(c=>c.id),[0]);
 assert.equal(result.report.failedGroups,1);assert.equal(result.report.passedGroups,1);assert.equal(result.report.partial,true);assert.match(result.report.groups[1].reason,/256 KiB/);
 assert.equal(result.data.features.length,1);assert.equal(result.data.unassigned.entries[0].node,'http:GET /1');
});

test('T88 complete group-file byte limit is inclusive and matches verifier contract',async t=>{
 const f=await fixture(t),file=path.join(f.build,'group1.json'),group=JSON.parse(await fs.readFile(file,'utf8'));
 const padded={...group,scopePadding:''};padded.scopePadding='x'.repeat(256*1024-Buffer.byteLength(JSON.stringify(padded)));
 await fs.writeFile(file,JSON.stringify(padded));assert.equal((await fs.stat(file)).size,256*1024);
 const result=await f.run();assert.equal(result.report.passedGroups,2);assert.equal(result.report.failedGroups,0);
});

test('T88 failed-only retry refuses oversized successful-group artifact before widening work',async t=>{
 const f=await fixture(t);await f.run();const before=f.calls.length,file=path.join(f.build,'group0.json'),group=JSON.parse(await fs.readFile(file,'utf8'));
 await fs.writeFile(file,JSON.stringify({...group,scopePadding:'x'.repeat(256*1024)}));
 await assert.rejects(f.run(undefined,{onlyGroupIds:['g_test1']}),/256 KiB/);assert.equal(f.calls.length,before);
});

test('T88 zero-call cache verification uses bounded batches and preserves all groups',async t=>{
 const f=await fixture(t,{groupCount:18});await f.run();const before=f.calls.length,batches=[];
 f.service.verifyCachedGroups=async(_prepared,items)=>{
  batches.push(items.length);assert.ok(Buffer.byteLength(JSON.stringify(items))<=4*1024*1024);const result={};
  for(const item of items){const group=JSON.parse(await fs.readFile(item.groupFile,'utf8')),cached=JSON.parse(await fs.readFile(path.join(f.service.groupCacheRoot,groupCacheKey(group,f.prepared.chosen)+'.json'),'utf8'));result[group.id]=cached.result;}
  return result;
 };
 const result=await f.run();assert.deepEqual(batches,[16,2]);assert.equal(f.calls.length,before);assert.equal(result.report.cachedGroups,18);assert.equal(result.data.features.length,18);
});
test('T88 missing batch-verification results stop without any paid fallback',async t=>{
 const f=await fixture(t);await f.run();const before=f.calls.length;f.service.verifyCachedGroups=async()=>({});
 await assert.rejects(f.run(),/批量核对结果不完整/);assert.equal(f.calls.length,before);
});
test('T88 cancellation during cached batch verification stops before publication or calls',async t=>{
 const f=await fixture(t);await f.run();const before=f.calls.length,controller=new AbortController();let publications=0;
 f.service.verifyCachedGroups=async()=>{controller.abort();return {};};
 await assert.rejects(f.run(controller.signal,{onPartial:async()=>{publications++;}}),/取消/);assert.equal(f.calls.length,before);assert.equal(publications,0);
});

test('a failed group is explicitly unassigned while verified groups remain publishable',async t=>{
 const f=await fixture(t,{fail:({id})=>id===1});const result=await f.run();assert.equal(result.report.failedGroups,1);assert.equal(result.data.features.length,1);assert.equal(result.data.unassigned.entries[0].node,'http:GET /1');assert(result.report.partial);
});

test('cancel preserves completed cache and retry only invokes the unfinished group and summary',async t=>{
 const abort=new AbortController();let cancel=true;const f=await fixture(t,{onCall:({id})=>{if(id===1&&cancel)abort.abort();}});
 await assert.rejects(f.run(abort.signal,{concurrency:1}),/取消/);cancel=false;const result=await f.run();assert.equal(result.report.cachedGroups,1);assert.equal(f.calls.filter(c=>c.id===0).length,1);assert.equal(result.data.features.length,2);
});

test('content or model changes invalidate only their exact content/model cache keys',async t=>{
 const f=await fixture(t);await f.run();f.groups[1].contentHash='changed';await fs.writeFile(path.join(f.build,f.groups[1].file),JSON.stringify(f.groups[1]));const result=await f.run();assert.equal(result.report.cachedGroups,1);assert.equal(f.calls.filter(c=>c.id===0).length,1);assert.equal(f.calls.filter(c=>c.id===1).length,2);
 assert.notEqual(groupCacheKey(f.groups[0],{model:'a'}),groupCacheKey(f.groups[0],{model:'b'}));
});

test('cache citations relocate by exact method identity and reject missing anchors',()=>{
 const anchor={file:'app/src/main/java/C.java',startLine:2,endLine:4},next={...anchor,startLine:8,endLine:10};
 const cached={features:[{statements:[{evidence:[{type:'code',...anchor}]}]}],unassigned:{entries:[]},anchors:{'java:C#m()':anchor}};
 assert.deepEqual(refreshCached(cached,{bindingEvidence:{'java:C#m()':next}}).features[0].statements[0].evidence[0],{type:'code',...next});assert.equal(refreshCached(cached,{bindingEvidence:{}}),null);
});

test('T67 publishes verified partial groups before final aggregation without replacing their leaf content',async t=>{
 const f=await fixture(t),seen=[];await f.run(undefined,{onPartial:async accepted=>{assert.ok(accepted.accepted);const data=JSON.parse(await fs.readFile(path.join(f.build,'ai-features.json'),'utf8'));assert.ok(data.features.length>=1);seen.push(data.features.map(v=>v.id));}});assert.equal(seen.length,1);assert.ok(seen.at(-1).length>=1);
});
test('T67 failed-only retries never invoke a previously verified group again',async t=>{
 let fail=true;const f=await fixture(t,{fail:({id})=>fail&&id===1});await f.run();assert.equal(f.calls.filter(c=>c.id===0).length,1);fail=false;const result=await f.run(undefined,{onlyGroupIds:['g_test1']});assert.equal(result.report.failedGroups,0);assert.equal(f.calls.filter(c=>c.id===0).length,1);assert.equal(result.data.features.length,2);
});
test('T67 grouped transport reports bounded rate-limit retries and then verifies the result',async t=>{
 let first=true;const waits=[],f=await fixture(t,{onCall:({id})=>{if(id===0&&first){first=false;throw Object.assign(new Error('rate limit'),{status:429});}}});f.service.retryWait=async ms=>waits.push(ms);const result=await f.run();assert.equal(result.report.failedGroups,0);assert.deepEqual(waits,[1000]);assert.ok(f.events.some(p=>p.groups.some(g=>g.status==='retrying')));assert.equal(f.calls.filter(c=>c.id===0).length,2);
});

test('T67 a missing passed-group cache never widens paid retries or republishes a truncated tree',async t=>{
 let fail=true;const f=await fixture(t,{fail:({id})=>fail&&id===1});await f.run();const before=f.calls.length;fail=false;await fs.writeFile(path.join(f.cache,'groups',groupCacheKey(f.groups[0],f.prepared.chosen)+'.json'),'{}');let publications=0;await assert.rejects(f.run(undefined,{onlyGroupIds:['g_test1'],onPartial:async()=>{publications++;}}),/缓存/);assert.equal(f.calls.length,before);assert.equal(publications,0);
});

test('T67b all-cache coalescing preserves final bytes and never invokes partial publication',async t=>{
 const f=await fixture(t);await f.run();const before=f.calls.length;let coalesced=0,legacy=0;f.service.now=()=>123456;
 const optimized=await f.run(undefined,{onPartial:async()=>{coalesced++;}});const bytes=await fs.readFile(path.join(f.build,'ai-features.json'));
 const reference=await f.run(undefined,{publishCachedGroups:true,partialPublicationIntervalMs:0,onPartial:async()=>{legacy++;}});
 assert.equal(coalesced,0);assert.equal(legacy,2);assert.equal(f.calls.length,before);assert.deepEqual(await fs.readFile(path.join(f.build,'ai-features.json')),bytes);assert.deepEqual(optimized.data,reference.data);
});
test('T67b real group updates are throttled rather than serialized full-page work per group',async t=>{
 const f=await fixture(t);let pubs=0;f.service.now=()=>123456;await f.run(undefined,{onPartial:async()=>{pubs++;}});assert.equal(pubs,1);
});

test('T67b zero-call forecast cannot bill if summary cache disappears after forecasting',async t=>{
 const f=await fixture(t);await f.run();const before=f.calls.length;let changed=false;
 const original=f.service.groupBridge;f.service.groupBridge=async(...args)=>{const result=await original(...args);if(!changed&&args[0]==='verify'){changed=true;for(const name of await fs.readdir(f.service.groupCacheRoot)){const file=path.join(f.service.groupCacheRoot,name),v=JSON.parse(await fs.readFile(file,'utf8'));if(Object.hasOwn(v,'value'))await fs.writeFile(file,JSON.stringify({...v,key:'invalidated'}));}}return result;};
 await assert.rejects(f.run(),/缓存.*变化/);assert.equal(f.calls.length,before);
});
