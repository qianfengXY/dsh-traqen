import {tmpdir as releaseTmpdir} from 'node:os';import {realpathSync as releaseRealpath} from 'node:fs';
import test from 'node:test';
import assert from 'node:assert/strict';
import * as fs from 'node:fs/promises';
import path from 'node:path';
import { WorkspaceEngine, ANALYSIS_PROFILE, ANALYSIS_LIMITS, git, workspaceKey } from '../core.js';

async function fixture(profile) {
  const parent=path.join(releaseRealpath(releaseTmpdir()), 'traqen-profile-tests'); await fs.mkdir(parent,{recursive:true});
  const base=await fs.mkdtemp(path.join(parent,'case-')),repo=path.join(base,'repo'),cacheRoot=path.join(base,'cache');
  await fs.mkdir(path.join(repo,'src/main/java'),{recursive:true});
  await fs.writeFile(path.join(repo,'pom.xml'),'<project/>');await fs.writeFile(path.join(repo,'src/main/java/A.java'),'class A {}');
  await git(repo,'init','-q');await git(repo,'-c','user.name=Test','-c','user.email=test@localhost','add','.');await git(repo,'-c','user.name=Test','-c','user.email=test@localhost','commit','-qm','initial');
  const head=await git(repo,'rev-parse','HEAD'),workspace={id:'profile-test',title:'Profile fixture',path:repo,sessionIds:[]};
  const cache=path.join(cacheRoot,workspaceKey(workspace.id)),buildId='build-previous';
  await fs.mkdir(path.join(cache,buildId),{recursive:true});await fs.writeFile(path.join(cache,buildId,'view.html'),'<!doctype html><title>Last good fixture</title>');
  await fs.writeFile(path.join(cache,'last-good.json'),JSON.stringify({root:await fs.realpath(repo),buildId,analyzedCommit:head,analysisProfile:profile,nodes:1,edges:0}));
  return {cacheRoot,cache,workspace,head};
}

for (const profile of [undefined, 'source-v2-framework-inference-landing-v1', 'source-v2-framework-inference-landing-v1-brand-v2', 'source-v2-framework-inference-landing-v1-brand-v3-line-paths']) test(`changed analysis/viewer contract (${profile ?? 'missing'}) stays stale without rebuilding unchanged HEAD while retaining the last good graph`,async()=>{
  const f=await fixture(profile);let release,started;
  const began=new Promise(r=>started=r),gate=new Promise(r=>release=r);
  const engine=new WorkspaceEngine({cacheRoot:f.cacheRoot,build:async({cache})=>{started();await gate;return{buildId:'build-refreshed',graphPath:path.join(cache,'build-refreshed/view.html'),nodes:2,edges:1};}});
  await engine.init();try{
    const state=await engine.ensure(f.workspace);assert.equal(state.running,false);
    engine.start(state);await began;
    assert.equal(state.analyzedCommit,f.head);assert.equal(state.buildId,'build-previous');assert.equal(engine.status(state).stale,true);assert.equal(engine.status(state).hasGraph,true);
    release();await state.task;
    assert.equal(state.analyzedCommit,f.head);assert.equal(state.buildId,'build-refreshed');assert.equal(state.analysisProfile,ANALYSIS_PROFILE);assert.equal(engine.status(state).stale,false);
    const saved=JSON.parse(await fs.readFile(path.join(f.cache,'last-good.json'),'utf8'));assert.equal(saved.analysisProfile,ANALYSIS_PROFILE);
  }finally{release();engine.dispose();}
});

test('matching analysis contract restores without unnecessary rebuild and exposes immutable limitation metadata',async()=>{
  const f=await fixture(ANALYSIS_PROFILE);let calls=0;const engine=new WorkspaceEngine({cacheRoot:f.cacheRoot,build:async()=>{calls++;throw new Error('Unexpected build');}});
  await engine.init();try{
    const state=await engine.ensure(f.workspace);assert.equal(state.state,'current');assert.equal(calls,0);assert.equal(engine.status(state).stale,false);
    const status=engine.status(state);assert.deepEqual(status.analysisLimits,ANALYSIS_LIMITS);status.analysisLimits.push('modified-client-copy');assert.deepEqual(engine.status(state).analysisLimits,ANALYSIS_LIMITS);assert.equal(status.analysisProfile,ANALYSIS_PROFILE);
    for (const limit of ['no-mvc-lifecycle', 'no-jpa-cascade-write', 'static-http-test-links-only']) assert.ok(status.analysisLimits.includes(limit));
    for (const obsolete of ['no-jpa-data-model', 'no-mockmvc-route-link']) assert.equal(status.analysisLimits.includes(obsolete), false);
    assert.equal('cache' in status,false);assert.equal('graphPath' in status,false);
  }finally{engine.dispose();}
});
