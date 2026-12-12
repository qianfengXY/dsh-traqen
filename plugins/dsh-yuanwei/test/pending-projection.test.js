import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import {execFileSync} from 'node:child_process';
import {refreshProjection,scopedAnalysis} from '../pending-projection.js';
import {acceptedSourceCommit} from '../core.js';
import {assets} from './code-assets-fixture.js';

test('T87 scoped projection propagates the actual collection and never infers it from newEntryCount',()=>{
 const state={buildId:'build-current',analyzedCommit:'a'.repeat(40),analysis:{unassignedEntryCount:9,unassignedEntries:['stale'],newEntryCount:3},pendingProjection:{sourceBuildId:'build-current',commit:'a'.repeat(40),summary:{pending:0},pendingFeatures:[],newEntryCount:0,unassignedEntries:['http:GET /admin/test'],unassignedEntryCount:1}};
 assert.equal(scopedAnalysis(state).newEntryCount,0);assert.equal(scopedAnalysis(state).unassignedEntryCount,1);assert.deepEqual(scopedAnalysis(state).unassignedEntries,['http:GET /admin/test']);
 delete state.pendingProjection.unassignedEntries;delete state.pendingProjection.unassignedEntryCount;assert.equal(scopedAnalysis(state).unassignedEntryCount,null);assert.equal(scopedAnalysis(state).unassignedEntries,null);
 state.pendingProjection.sourceBuildId='build-stale';assert.equal(scopedAnalysis(state),state.analysis);
});

test('T75b a scope-version upgrade reprojects a legacy own=5 without modifying published files or invoking a model',async t=>{
 const root=await fs.realpath(await fs.mkdtemp(path.join(os.tmpdir(),'t75b-projection-')));assert.ok(path.basename(root).startsWith('t75b-projection-'));t.after(()=>fs.rm(root,{recursive:true,force:true}));
 const git=(...args)=>execFileSync('git',['-c','core.hooksPath=/dev/null','-c','core.fsmonitor=false','-C',root,...args],{encoding:'utf8',stdio:['ignore','pipe','ignore']}).trim();
 git('init');await fs.writeFile(path.join(root,'source.java'),'class C {}');git('add','.');git('-c','user.name=Fixture','-c','user.email=fixture@example.invalid','-c','commit.gpgsign=false','commit','-m','fixture');const commit=git('rev-parse','HEAD');
 const cache=path.join(root,'cache'),source=path.join(cache,'build-current'),accepted=path.join(cache,'build-accepted');await fs.mkdir(path.join(source,'snapshot'),{recursive:true});await fs.mkdir(accepted);
 const pointer=JSON.stringify({version:1,root,buildId:'build-accepted',sourceCommit:commit}).padEnd(87587),impact=JSON.stringify({pendingFeatureIds:['1','2','3','4','5']});await fs.writeFile(path.join(cache,'ai-last-good.json'),pointer);await fs.writeFile(path.join(accepted,'ai-features.json'),'{"features":[]}');await fs.writeFile(path.join(source,'index.json'),'{}');await fs.writeFile(path.join(source,'snapshot-source.json'),JSON.stringify({version:1,root,commit}));await fs.writeFile(path.join(source,'feature-impact.json'),impact);
 // Host pointers are private, and T88 stages a complete v4 proof bundle.
 // The legacy fixture's 0644 pointer was rejected before projection ran; its
 // empty index/snapshot also predated the mandatory prepared-assets contract.
 await fs.chmod(path.join(cache,'ai-last-good.json'),0o600);
 await t.test('T94b acceptedSourceCommit honors the 2 MiB pointer limit',async()=>{
  const file=path.join(cache,'ai-last-good.json');
  for(const size of [87587,225217,2*1024*1024,2*1024*1024+1]){
   await fs.writeFile(file,pointer.padEnd(size));
   assert.equal(await acceptedSourceCommit({root,cache}),size>2*1024*1024?null:commit);
  }
  await fs.writeFile(file,pointer);
 });
 await assets(source,root,commit,{jarSha256:'a'.repeat(64)});
 const proofNames=['index.json','snapshot-source.json','fingerprints.json','file-facts.json','fingerprints-manifest.json','snapshot/src/main/java/A.java'];
 const before=await Promise.all(proofNames.map(name=>fs.readFile(path.join(source,name))));
 let runs=0;const service={cacheRoot:root,python:'unused',projectionVersion:Promise.resolve('v1'),runner:async(_python,args)=>{runs++;
  assert.equal(args[args.indexOf('--expected-commit')+1],commit);assert.equal(args[args.indexOf('--previous-commit')+1],commit);
  const staged=path.dirname(args[args.indexOf('--index')+1]);assert.notEqual(staged,source);
  assert.deepEqual(await Promise.all(proofNames.map(name=>fs.readFile(path.join(staged,name)))),before);
  return Buffer.from(JSON.stringify({summary:{pending:3,ownPending:1,descendantPending:2},pendingFeatures:[{id:'visit'}],unassignedEntries:['http:GET /old','http:GET /new'],unassignedEntryCount:2,newEntryCount:1,sourceChanged:true}));}};
 const state={root,cache,buildId:'build-current',analyzedCommit:commit,desiredCommit:commit,analysis:{runId:'existing-run',featureSummary:{ownPending:5,descendantPending:3}}};
 await t.test('T94b refreshProjection rejects oversized pointers before staging',async()=>{
  const file=path.join(cache,'ai-last-good.json');
  await fs.writeFile(file,pointer.padEnd(2*1024*1024+1));
  assert.equal(await refreshProjection(service,state),null);
  assert.equal(runs,0);
  await fs.writeFile(file,pointer);
 });
 const originalRunner=service.runner;let failedBuild;
  service.runner=async(_python,args)=>{failedBuild=path.dirname(args[args.indexOf('--index')+1]);throw Error('simulated runner failure after staging');};
  await assert.rejects(refreshProjection(service,state),/simulated runner failure/);
  assert.equal((await fs.stat(failedBuild)).isDirectory(),true);
  assert.equal(await refreshProjection(service,state,{readOnly:true}),null);
  service.runner=originalRunner;
  const one=await refreshProjection(service,state);assert.notEqual(one.build,failedBuild);assert.equal((await fs.stat(failedBuild)).isDirectory(),true);assert.equal(scopedAnalysis(state).featureSummary.ownPending,1);await refreshProjection(service,state);assert.equal(runs,1);
 service.projectionVersion=Promise.resolve('v2');const two=await refreshProjection(service,state);assert.notEqual(one.key,two.key);assert.equal(runs,2);assert.equal(scopedAnalysis(state).newEntryCount,1);assert.equal(scopedAnalysis(state).unassignedEntryCount,2);assert.deepEqual(scopedAnalysis(state).unassignedEntries,['http:GET /old','http:GET /new']);assert.equal(scopedAnalysis(state).runId,'existing-run');assert.equal(await fs.readFile(path.join(cache,'ai-last-good.json'),'utf8'),pointer);assert.equal(await fs.readFile(path.join(source,'feature-impact.json'),'utf8'),impact);assert.equal(Object.hasOwn(service,'llm'),false);
 assert.deepEqual(await Promise.all(proofNames.map(name=>fs.readFile(path.join(source,name)))),before);
 await t.test('T94b projection rechecks pointer size after staging',async()=>{
  service.projectionVersion=Promise.resolve('v3');
  service.runner=async(...args)=>{
   const result=await originalRunner(...args);
   await fs.writeFile(path.join(cache,'ai-last-good.json'),pointer.padEnd(2*1024*1024+1));
   return result;
  };
  await assert.rejects(refreshProjection(service,state),/Owned input rejected/);
  assert.equal(state.pendingProjection,two);
 });
});
