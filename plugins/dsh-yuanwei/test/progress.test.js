import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import {createProgress,applyProgress,ProgressJournal} from '../progress.js';
import {runPool,withBackoff} from '../group-scheduler.js';
import {assertPrivateFile} from '../private-cache.js';
const gate=()=>{let resolve;const promise=new Promise(r=>{resolve=r;});return{promise,resolve};};
test('progress weights, real counters, retry usage and terminal state are deterministic',()=>{
 const p=createProgress({runId:'r',commit:'a'.repeat(40),startedAt:1000,willCallModel:true});
 applyProgress(p,{stage:'parse-registration',state:'running',completed:3,total:10,startedAt:1100},1500);applyProgress(p,{scale:{javaFiles:10,classes:8,methods:15},incremental:{changedJavaFiles:1,affectedMethods:1,pendingFeatures:3}},1800);
 applyProgress(p,{groups:{mode:'grouped',total:2,completed:1,groups:[{id:'one',status:'passed'},{id:'two',status:'retrying'}],callsCompleted:2,callsEstimated:4,retries:1,usage:{inputTokens:20,outputTokens:5}}},2200);
 assert.equal(p.scale.javaFiles,10);assert.equal(p.incremental.affectedMethods,1);assert.equal(p.model.retries,1);assert.equal(p.model.usage.inputTokens,20);assert.equal(p.stages[0].startedAt,1100);assert.ok(p.percent>0&&p.percent<100);assert.ok(p.etaMs>0);assert.equal(p.etaEstimated,true);
 applyProgress(p,{publication:'build-one'},2300);applyProgress(p,{terminal:'cancelled'},2500);assert.equal(p.partialPublications,1);assert.equal(p.groups[0].status,'passed');assert.equal(p.groups[1].status,'cancelled');assert.equal(p.etaMs,null);
});
test('atomic persistent journal restores interruption without starting work and rejects stale run callbacks',async t=>{
 const cache=await fs.realpath(await fs.mkdtemp(path.join(os.tmpdir(),'t67-progress-')));t.after(()=>fs.rm(cache,{recursive:true,force:true}));const j=new ProgressJournal(cache,'/fixture');const analysis={runId:'r1',state:'running',startedAt:1000,progress:createProgress({runId:'r1',commit:'a'.repeat(40),startedAt:1000})};
 j.save(analysis,{begin:true});const restored=new ProgressJournal(cache,'/fixture').restore();assert.equal(restored.state,'cancelled');assert.equal(restored.progress.requiresManualResume,true);assert.equal(restored.progress.restored,true);assert.equal(new ProgressJournal(cache,'/other').restore(),null);
 j.save({...analysis,runId:'r2',startedAt:2000},{begin:true});assert.equal(j.save(analysis),false);assert.equal(j.read().analysis.runId,'r2');assert.equal(assertPrivateFile(j.file),true);
});
test('model pool defaults to two and never exceeds the configured bound',async()=>{
 const first=gate(),release=gate();let active=0,maximum=0,started=0;const task=runPool([1,2,3,4],async n=>{active++;started++;maximum=Math.max(maximum,active);if(started===2)first.resolve();await release.promise;active--;return n*2;});await first.promise;assert.equal(started,2);release.resolve();assert.deepEqual(await task,[2,4,6,8]);assert.equal(maximum,2);
});
test('rate limiting retries with observable bounded exponential delays; cancellation stops retries',async()=>{
 let calls=0;const waits=[],events=[];const result=await withBackoff(async()=>{calls++;if(calls<3)throw Object.assign(new Error('rate limited'),{status:429});return 'ok';},{wait:async ms=>waits.push(ms),onRetry:e=>events.push(e)});assert.equal(result,'ok');assert.deepEqual(waits,[1000,2000]);assert.equal(events[1].nextAttempt,3);
 const abort=new AbortController();await assert.rejects(()=>withBackoff(async()=>{throw Object.assign(new Error('overload'),{status:503});},{signal:abort.signal,wait:async()=>abort.abort()}));let fatal=0;await assert.rejects(()=>withBackoff(async()=>{fatal++;throw Object.assign(new Error('not authorized'),{status:401});},{wait:async()=>{throw Error('must not retry');}}));assert.equal(fatal,1);
});

test('T67b ordered repeated stages cannot be reopened by a stale running snapshot',()=>{
 const p=createProgress({runId:'r',commit:'a'.repeat(40),startedAt:1000,willCallModel:true});
 applyProgress(p,{stage:'coverage',state:'running',invocationId:'one',sequence:1100001,startedAt:1100},1100);
 applyProgress(p,{stage:'coverage',state:'done',invocationId:'one',sequence:1200001,startedAt:1100,finishedAt:1200},1200);
 applyProgress(p,{stage:'coverage',state:'running',invocationId:'one',sequence:1100001,startedAt:1100},1300);assert.equal(p.stages[3].state,'done');
 applyProgress(p,{stage:'coverage',state:'running',invocationId:'two',sequence:1400001,startedAt:1400},1400);
 applyProgress(p,{stage:'coverage',state:'done',invocationId:'two',sequence:1500001,startedAt:1400,finishedAt:1500},1500);
 assert.equal(p.stages[3].runs.length,1);assert.equal(p.stages[3].invocations,2);assert.equal(p.stages[3].runs[0].finishedAt,1200);
 applyProgress(p,{groups:{total:2,completed:2,groups:[{status:'cached'},{status:'cached'}],callsEstimated:0,callsCompleted:0}},1600);assert.equal(p.model.requested,false);
});
