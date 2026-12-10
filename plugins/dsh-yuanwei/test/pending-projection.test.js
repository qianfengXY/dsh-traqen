import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import {execFileSync} from 'node:child_process';
import {refreshProjection,scopedAnalysis} from '../pending-projection.js';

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
 const pointer=JSON.stringify({version:1,root,buildId:'build-accepted',sourceCommit:commit}),impact=JSON.stringify({pendingFeatureIds:['1','2','3','4','5']});await fs.writeFile(path.join(cache,'ai-last-good.json'),pointer);await fs.writeFile(path.join(accepted,'ai-features.json'),'{"features":[]}');await fs.writeFile(path.join(source,'index.json'),'{}');await fs.writeFile(path.join(source,'snapshot-source.json'),JSON.stringify({version:1,root,commit}));await fs.writeFile(path.join(source,'feature-impact.json'),impact);
 let runs=0;const service={cacheRoot:root,python:'unused',projectionVersion:Promise.resolve('v1'),runner:async()=>{runs++;return Buffer.from(JSON.stringify({summary:{pending:3,ownPending:1,descendantPending:2},pendingFeatures:[{id:'visit'}],unassignedEntries:['http:GET /old','http:GET /new'],unassignedEntryCount:2,newEntryCount:1,sourceChanged:true}));}};
 const state={root,cache,buildId:'build-current',analyzedCommit:commit,desiredCommit:commit,analysis:{runId:'existing-run',featureSummary:{ownPending:5,descendantPending:3}}};
 const one=await refreshProjection(service,state);assert.equal(scopedAnalysis(state).featureSummary.ownPending,1);await refreshProjection(service,state);assert.equal(runs,1);
 service.projectionVersion=Promise.resolve('v2');const two=await refreshProjection(service,state);assert.notEqual(one.key,two.key);assert.equal(runs,2);assert.equal(scopedAnalysis(state).newEntryCount,1);assert.equal(scopedAnalysis(state).unassignedEntryCount,2);assert.deepEqual(scopedAnalysis(state).unassignedEntries,['http:GET /old','http:GET /new']);assert.equal(scopedAnalysis(state).runId,'existing-run');assert.equal(await fs.readFile(path.join(cache,'ai-last-good.json'),'utf8'),pointer);assert.equal(await fs.readFile(path.join(source,'feature-impact.json'),'utf8'),impact);assert.equal(Object.hasOwn(service,'llm'),false);
});
