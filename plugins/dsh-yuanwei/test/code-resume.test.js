import { sameOpen } from '../open-identity.js';
import test from 'node:test';
import assert from 'node:assert/strict';
import * as fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { createHash } from 'node:crypto';
import fsSync, { constants } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { isDeepStrictEqual } from 'node:util';
import { setImmediate as yieldTurn } from 'node:timers/promises';

const hash = bytes => createHash('sha256').update(bytes).digest('hex');
import { assets } from './code-assets-fixture.js';
import { WorkspaceEngine, git, ANALYSIS_PROFILE } from '../core.js';
import { generateGroups, previewGroupCache } from '../feature-groups.js';
import { atomicJson, noLinks, parseFeatureResponse } from '../ai-features.js';

const selection = { provider: 'fixture', model: 'fixture' };
const identity = { analyzerVersion: 'fixture-v1', jarSha256: 'a'.repeat(64) };
const deferred = () => { let resolve; const promise = new Promise(r => { resolve = r; }); return { promise, resolve }; };
async function fixture(t) {
  const directory = await fs.mkdtemp(path.join(await fs.realpath(os.tmpdir()), 'yuanwei-code-resume-'));
  const root = path.join(directory, 'repo');
  await fs.mkdir(path.join(root, 'src/main/java'), { recursive: true });
  await fs.writeFile(path.join(root, 'pom.xml'), '<project/>');
  await fs.writeFile(path.join(root, 'src/main/java/A.java'), 'class A {}');
  await git(root, 'init', '-q'); await git(root, 'config', 'user.name', 'Fixture'); await git(root, 'config', 'user.email', 'fixture@localhost');
  await git(root, 'add', '.'); await git(root, 'commit', '-qm', 'initial');
  const events = []; let builds = 0;
  const engine = new WorkspaceEngine({ cacheRoot: path.join(directory, 'cache'),
    build: async args => { builds++; events.push('build'); const buildId = `build-full-${builds}`, graphPath = path.join(args.cache, buildId, 'view.html'); await fs.mkdir(path.dirname(graphPath)); return { buildId, graphPath, nodes: 2, edges: 1, analysisProfile: ANALYSIS_PROFILE, analyzerVersion: identity.analyzerVersion }; },
    verify: async args => { events.push(`verify:${args.mode}`); return { ok: true }; },
    render: async (args, result) => { events.push(`render:${args.mode}`); await fs.writeFile(result.graphPath, args.mode); }
  });
  engine.analyzerIdentity = async () => identity;
  engine.ai = { draft: async (state, result) => { events.push('draft'); await fs.writeFile(path.join(state.cache, result.buildId, 'ai-features.json'), JSON.stringify({ source: { indexCommit: state.desiredCommit }, features: [{ id: 'f_one' }] })); return { version: 1, root, buildId: result.buildId, sourceCommit: state.desiredCommit }; } };
  await engine.init(); const state = await engine.ensure({ id: 'fixture', title: 'Fixture', path: root });
  const buildId = 'build-published', graphPath = path.join(state.cache, buildId, 'view.html');
  await fs.mkdir(path.dirname(graphPath)); await fs.writeFile(graphPath, 'IMMUTABLE');
  const saved = { root, buildId, analyzedCommit: state.desiredCommit, analysisProfile: ANALYSIS_PROFILE, analyzerVersion: identity.analyzerVersion, nodes: 2, edges: 1 };
  const pointer = path.join(state.cache, 'last-good.json'); await fs.writeFile(pointer, JSON.stringify(saved));
  await assets(path.join(state.cache, buildId), root, state.desiredCommit, identity);
  Object.assign(state, saved, { graphPath, state: 'current' });
  t.after(async () => { engine.dispose(); await state.task; assert.equal(await fs.realpath(directory), directory); assert.ok(path.basename(directory).startsWith('yuanwei-code-resume-')); await fs.rm(directory, { recursive: true, force: true, maxRetries: 6, retryDelay: 150 }); });
  const run = async (forceFull = false) => { const preview = await engine.preview(state, selection, false, true, forceFull); await engine.analyze(state, selection, preview.confirmation); await state.task; return preview; };
  return { engine, state, events, run, root, pointer, graphPath, saved, builds: () => builds };
}

for (const fail of [false, true]) test(`T104 reuse drains pointer reader before ${fail ? 'diagnostics' : 'final publication'}`, async t => {
  const { engine, state, pointer } = await fixture(t);
  const rename = fsSync.renameSync;
  let writes = 0, reading = false, overlap = false;
  t.mock.method(fsSync, 'renameSync', (from, to) => {
    if (to === pointer) { writes++; overlap ||= reading; }
    return rename(from, to);
  });
  // Model an outstanding prune whose file closes only when the engine joins it.
  engine.prune = () => {
    if (writes !== 1) return Promise.resolve([]);
    reading = true;
    state.pruning = { then(done) { reading = false; state.pruning = null; done([]); } };
    return state.pruning;
  };
  if (fail) engine.machineLock = { acquire: async () => async () => { throw Error('fixture after publication'); } };
  const preview = await engine.preview(state, null, false, false);
  assert.equal(preview.codeReused, true);
  await engine.analyze(state, null, preview.confirmation); await state.task;
  assert.equal(writes, 2); assert.equal(overlap, false);
  assert.equal(JSON.parse(await fs.readFile(pointer)).analysis.state, fail ? 'failed' : 'ready');
});

test('T104 denied pointer replacement reports category and removes both temps', async t => {
  const { engine, state, pointer } = await fixture(t);
  const rename = fsSync.renameSync;
  let published;
  t.mock.method(fsSync, 'renameSync', (from, to) => {
    if (to === pointer && published) throw Object.assign(Error(`private ${pointer}`), { code: 'EPERM' });
    rename(from, to);
    if (to === pointer) published = fsSync.readFileSync(pointer);
  });
  const preview = await engine.preview(state, null, false, false);
  await engine.analyze(state, null, preview.confirmation); await state.task;
  assert.equal(engine.status(state).analysis.error.message, '图缓存指针被占用或访问被拒绝；本阶段未发布');
  assert.deepEqual(await fs.readFile(pointer), published);
  assert.deepEqual((await fs.readdir(state.cache)).filter(name => name.endsWith('.tmp')), []);
});

for (const forceFull of [true, false]) test(`T110 v3 without a tree previews rebuild without staging stale inputs (forceFull=${forceFull})`, async t => {
  const { engine, state, graphPath, builds } = await fixture(t);
  const { AIFeatureService } = await import('../ai-features.js');
  engine.ai = new AIFeatureService({ cacheRoot: engine.cacheRoot,
    llm: { stream: () => assert.fail('preview called model') }, runner: () => assert.fail('prepared v3') });
  const file = path.join(path.dirname(graphPath), 'fingerprints-manifest.json');
  const manifest = JSON.parse(await fs.readFile(file));
  manifest.version = 3;
  for (const key of ['sourceIdentity','sourceRulesSha256','snapshotSourceSha256','snapshotSha256','fileFactsSha256']) delete manifest[key];
  await fs.writeFile(file, JSON.stringify(manifest));
  state.publishedScale = { httpEndpoints: 3, scheduledJobs: 1 };
  const preview = await engine.preview(state, selection, false, true, forceFull);
  assert.equal(preview.codeReused, false);
  assert.equal(preview.willCallModel, true);
  assert.deepEqual(preview.generationPlan, { mode: 'scale', estimatedCalls: 5 });
  assert.equal(builds(), 0);
  assert.deepEqual(JSON.parse(await fs.readFile(file)), manifest);
});

test('same-commit default resumes missing features without build; forks and verifies every publication', async t => {
  const h = await fixture(t), preview = await h.run();
  assert.equal(preview.codeReused, true); assert.equal(preview.willCallModel, true);
  assert.equal(preview.reuseNote, '代码图已是最新，本次只生成功能树');
  assert.equal(preview.confirmation.codeReused, true); assert.equal(h.builds(), 0);
  assert.deepEqual(h.events, ['verify:code', 'render:code', 'draft', 'verify:draft', 'render:draft'], JSON.stringify(h.state.analysis.error));
  assert.equal(h.state.analysis.state, 'ready'); assert.equal(h.state.nodes, 2); assert.equal(h.state.analyzerVersion, identity.analyzerVersion);
  assert.equal(await fs.readFile(h.graphPath, 'utf8'), 'IMMUTABLE'); assert.notEqual(h.state.graphPath, h.graphPath);
  const again = await h.run(); assert.equal(again.codeReused, true); assert.equal(again.willCallModel, false);
  assert.equal(again.reuseNote, '代码图已是最新，本次仅核对已有功能树，不调用模型'); assert.equal(h.builds(), 0);
});

for (const stale of ['commit', 'profile', 'analyzer', 'jar', 'missing-identity']) test(`${stale} mismatch uses full build`, async t => {
  const h = await fixture(t);
  if (stale === 'commit') await git(h.root, 'commit', '--allow-empty', '-qm', 'changed');
  if (stale === 'profile') { h.state.analysisProfile = h.saved.analysisProfile = 'old'; await fs.writeFile(h.pointer, JSON.stringify(h.saved)); }
  if (stale === 'analyzer') h.engine.analyzerIdentity = async () => ({ ...identity, analyzerVersion: 'next' });
  if (stale === 'jar') h.engine.analyzerIdentity = async () => ({ ...identity, jarSha256: 'b'.repeat(64) });
  if (stale === 'missing-identity') await fs.writeFile(path.join(h.state.cache, h.state.buildId, 'fingerprints-manifest.json'), '{}');
  const preview = await h.run(); assert.equal(preview.codeReused, false); assert.equal(preview.confirmation.codeReused, false);
  assert.ok(!String(preview.reuseNote).includes('只生成功能树')); assert.equal(preview.computationPath, 'full');
  assert.equal(h.builds(), 1); assert.equal(h.state.analysis.state, 'ready');
});

test('explicit forceFull is confirmation-bound and builds even current code', async t => {
  const h = await fixture(t), preview = await h.run(true);
  assert.equal(preview.forceFull, true); assert.equal(preview.confirmation.forceFull, true); assert.equal(preview.codeReused, false); assert.equal(h.builds(), 1);
  await assert.rejects(h.engine.preview(h.state, selection, 'retry', true, true), /不能/);
});

for(const stale of ['profile','jar','missing-identity']) test(`failed-group retry rejects ${stale} code identity before work`,async t=>{
  const h=await fixture(t);
  h.state.analysis={runId:'old',progress:{runId:'old',commit:h.state.desiredCommit,groupMode:'grouped',groups:[{id:'failed',status:'failed'}]}};
  if(stale==='profile')h.state.analysisProfile='old';
  if(stale==='jar')h.engine.analyzerIdentity=async()=>({...identity,jarSha256:'b'.repeat(64)});
  if(stale==='missing-identity')await fs.writeFile(path.join(h.state.cache,h.state.buildId,'fingerprints-manifest.json'),'{}');
  await assert.rejects(h.engine.preview(h.state,selection,'retry'),/身份.*全量重新分析/);
  assert.deepEqual(h.events,[]);assert.equal(h.builds(),0);
});

async function partialTree(h, overrides = {}) {
  const state = h.state;
  await fs.writeFile(path.join(state.cache, state.buildId, 'ai-features.json'), JSON.stringify({source:{indexCommit:state.desiredCommit},features:[{id:'partial'}]}));
  await fs.writeFile(path.join(state.cache, 'ai-last-good.json'), JSON.stringify({version:1,root:h.root,buildId:state.buildId,sourceCommit:state.desiredCommit}));
  state.analysis = {state:'cancelled',featureMode:'generate',featurePendingCount:0,newEntryCount:0,sourceChanged:false,
    progress:{runId:'interrupted',commit:state.desiredCommit,groupMode:'grouped',groups:[{id:'done',status:'cached',cacheKey:'keep'},{id:'remaining',status:'queued'}]},...overrides};
}
for (const previous of ['generate','regenerate']) for (const terminal of ['cancelled','failed']) test(`partial ${previous}/${terminal} ordinary preview resumes full grouped generation`, async t => {
  const h = await fixture(t); await partialTree(h, {featureMode:previous,state:terminal});
  const preview = await h.engine.preview(h.state, selection);
  assert.equal(preview.codeReused,true); assert.equal(preview.featureMode,'generate'); assert.equal(preview.willCallModel,true); assert.equal(preview.autoFeatureUpdate,false);
  const optOut = await h.engine.preview(h.state, () => {throw Error('no model selection on opt-out');}, false, false);
  assert.equal(optOut.willCallModel,false); assert.equal(optOut.featureMode,'reuse');
  const retry = await h.engine.featurePlan(h.state,'retry'); assert.equal(retry.retryFailed,true); assert.deepEqual(retry.retryGroupIds,['remaining']); assert.deepEqual(retry.retryCacheKeys,['keep']);
});
for (const excluded of ['ready','running','update','grouped-update','other-commit','complete']) test(`ordinary partial-tree resume excludes ${excluded}`, async t => {
  const h = await fixture(t); await partialTree(h);
  if (excluded==='ready') h.state.analysis.state='ready';
  if (excluded==='running') h.state.running=true;
  if (excluded==='update') h.state.analysis.featureMode='update';
  if (excluded==='grouped-update') h.state.analysis.progress.groupMode='grouped-update';
  if (excluded==='other-commit') h.state.analysis.progress.commit='f'.repeat(40);
  if (excluded==='complete') h.state.analysis.progress.groups=[{id:'done',status:'passed'}];
  const plan = await h.engine.featurePlan(h.state,false,true); assert.equal(plan.featureMode,'reuse'); assert.equal(plan.willCallModel,false);
  h.state.running=false;
});
test('ordinary resume of a partial full tree still requires fresh code proof; failed-only never falls back', async t => {
  const h = await fixture(t); await partialTree(h); h.engine.analyzerIdentity=async()=>({...identity,jarSha256:'b'.repeat(64)});
  const preview=await h.engine.preview(h.state,selection); assert.equal(preview.codeReused,false); assert.equal(preview.computationPath,'full'); assert.equal(preview.featureMode,'generate');
  await assert.rejects(h.engine.preview(h.state,selection,'retry'),/身份.*全量重新分析/); assert.equal(h.builds(),0);
});

test('published partial full tree cancellation resumes ordinary analyze with verified group cache and no code build', async t => {
  const h=await fixture(t), entered=deferred(), release=deferred(), calls=[]; let pause=true;
  const groups=Array.from({length:5},(_,i)=>({id:'g_test'+i,key:'Controller'+i,entryIds:['entry'+i],contentHash:'content'+i,file:'group'+i+'.json',inputBytes:200,scopeNodeIds:['entry'+i],bindingEvidence:{},input:{group:i,entries:[{id:'entry'+i}]}}));
  const service={cacheRoot:h.state.cache,groupCacheRoot:path.join(h.state.cache,'groups'),now:()=>Date.now(),disposed:false,
    llm:{async *stream(request){
      const input=JSON.parse(request.messages[0].content[0].text); calls.push(input.features?'summary':input.group);
      if(pause&&input.group===3){entered.resolve();await release.promise;}
      const response=input.features?{domains:[{title:'domain',modules:[{title:'module',features:input.features.map(f=>f.id)}]}]}:{features:input.entries.map(e=>({title:'feature',summary:'summary',bindings:[{role:'entry',node:e.id}],statements:[]})),unassigned:{entries:[]}};
      yield {type:'text-delta',text:JSON.stringify(response)}; yield {type:'finish',reason:{kind:'stop'}};
    }},
    async groupBridge(command,prepared,extra){
      if(command==='verify'){
        const response=JSON.parse(await fs.readFile(extra.response)),group=JSON.parse(await fs.readFile(extra.group));
        await atomicJson(extra.result,{ok:true,features:response.features.map((f,i)=>({...f,id:'f_'+group.id+'_'+i})),unassigned:response.unassigned,anchors:group.bindingEvidence},h.state.cache); return {ok:true};
      }
      const results=JSON.parse(await fs.readFile(extra.result)),data={source:{indexCommit:prepared.context.commit},features:results.filter(r=>r.ok).flatMap(r=>r.features),unassigned:{entries:results.flatMap(r=>r.unassigned.entries)}};
      await atomicJson(path.join(prepared.context.build,'ai-features.json'),data,h.state.cache); return {aggregationValid:true,unassigned:data.unassigned.entries.length};
    }};
  h.engine.ai.estimatePlan=async(_state,chosen,mode)=>{
    assert.equal(mode,'generate'); return previewGroupCache({groups,groupCount:groups.length},chosen,service.groupCacheRoot,noLinks);
  };
  h.engine.ai.draft=async(state,result,chosen,opts)=>{
    const build=path.dirname(result.graphPath);
    for(const group of groups) await atomicJson(path.join(build,group.file),group,state.cache);
    const prepared={context:{root:h.root,cache:state.cache,build,commit:state.desiredCommit},chosen,inputs:{groupPlan:{groups,groupCount:groups.length},index:{}}};
    await generateGroups(service,prepared,{...opts,concurrency:1,partialPublicationIntervalMs:0},{atomicJson,noLinks,parseFeatureResponse});
    return {version:1,root:h.root,buildId:result.buildId,sourceCommit:state.desiredCommit};
  };
  let preview=await h.engine.preview(h.state,selection); await h.engine.analyze(h.state,selection,preview.confirmation); await entered.promise;
  const cancellation=h.engine.cancel(h.state); release.resolve(); await cancellation;
  assert.equal(h.state.analysis.state,'cancelled'); assert.equal(h.state.analysis.featureMode,'generate');
  const pointer=JSON.parse(await fs.readFile(path.join(h.state.cache,'ai-last-good.json')));
  assert.equal(JSON.parse(await fs.readFile(path.join(h.state.cache,pointer.buildId,'ai-features.json'))).features.length,3);
  assert.equal(h.state.analysis.progress.groupMode,'grouped'); assert.equal(h.state.analysis.progress.groups.filter(g=>g.status==='passed').length,3);
  const persisted=JSON.parse(await fs.readFile(h.pointer));
  assert.equal(persisted.analysis.state,'cancelled'); assert.equal(persisted.analysis.featureMode,'generate'); assert.equal(persisted.analysis.progress.commit,h.state.desiredCommit);
  // No source changes / invalid bindings are needed to trigger this full-run resume.
  Object.assign(h.state.analysis,{featurePendingCount:0,newEntryCount:0,sourceChanged:false});
  const before=calls.length; pause=false;
  const oldEngine=h.engine;
  oldEngine.dispose();
  h.engine=new WorkspaceEngine({cacheRoot:oldEngine.cacheRoot,build:oldEngine.build,verify:oldEngine.verify,render:oldEngine.render});
  h.engine.analyzerIdentity=oldEngine.analyzerIdentity; h.engine.ai=oldEngine.ai;
  t.after(()=>h.engine.dispose());
  await h.engine.init(); h.state=await h.engine.ensure({id:'fixture',title:'Fixture',path:h.root});
  assert.equal(h.state.analysis.state,'cancelled'); assert.equal(calls.length,before); assert.equal(h.builds(),0);
  preview=await h.engine.preview(h.state,selection); assert.equal(preview.codeReused,true); assert.equal(preview.willCallModel,true); assert.equal(preview.featureMode,'generate');
  assert.equal(preview.generationPlan.cacheHits,3); assert.equal(preview.incrementalPlan.estimatedCalls,3);
  await h.engine.analyze(h.state,selection,preview.confirmation); await h.state.task;
  assert.equal(h.state.analysis.state,'ready',h.state.analysis.error); assert.equal(h.builds(),0);
  assert.deepEqual(calls.slice(before),[3,4,'summary']); assert.equal(h.state.analysis.progress.groups.filter(g=>g.status==='cached').length,3);
  assert.equal((await h.engine.preview(h.state,selection)).willCallModel,false);
});

const requiredAssets = ['view.html', 'index.json', 'snapshot', 'snapshot-source.json', 'file-facts.json', 'fingerprints.json', 'fingerprints-manifest.json'];
for (const name of requiredAssets) test(`missing ${name} rejects reuse even with saved analyzerIdentity`, async t => {
  const h = await fixture(t), target = path.join(h.state.cache, h.state.buildId, name);
  await fs.writeFile(h.pointer, JSON.stringify({ ...h.saved, analyzerIdentity: identity }));
  assert.ok(target.startsWith(h.state.cache + path.sep)); await fs.rm(target, { recursive: true });
  const preview = await h.engine.preview(h.state, selection);
  assert.equal(preview.codeReused, false); assert.equal(preview.confirmation.codeReused, false);
  assert.ok(!String(preview.reuseNote).includes('只生成功能树')); assert.deepEqual(h.events, []);
});
for (const name of ['index.json', 'file-facts.json', 'fingerprints.json', 'fingerprints-manifest.json', 'snapshot-source.json', 'snapshot/src/main/java/A.java']) test(`corrupt ${name} rejects reuse without launching work`, async t => {
  const h = await fixture(t);
  await fs.writeFile(h.pointer, JSON.stringify({ ...h.saved, analyzerIdentity: identity }));
  await fs.appendFile(path.join(h.state.cache, h.state.buildId, name), '!');
  assert.equal((await h.engine.codePlan(h.state)).codeReused, false); assert.deepEqual(h.events, []);
});
for (const name of ['view.html', 'index.json', 'snapshot-source.json', 'file-facts.json', 'fingerprints.json', 'fingerprints-manifest.json', 'snapshot/src/main/java/A.java', 'snapshot']) test(`linked ${name} rejects reuse`, async t => {
  const h = await fixture(t), target = path.join(h.state.cache, h.state.buildId, name), backup = target + '.original';
  assert.ok(target.startsWith(h.state.cache + path.sep)); assert.ok(backup.startsWith(h.state.cache + path.sep));
  await fs.rename(target, backup);
  try { await fs.symlink(backup, target, name === 'snapshot' ? 'junction' : 'file'); }
  catch (error) { if (process.platform === 'win32' && error.code === 'EPERM') { t.skip('symlink privilege unavailable'); return; } throw error; }
  assert.equal((await h.engine.codePlan(h.state)).codeReused, false); assert.deepEqual(h.events, []);
});
test('hardlinked leaf and non-Java snapshot links reject reuse', async t => {
  const h = await fixture(t), directory = path.dirname(h.graphPath);
  await fs.link(path.join(directory, 'index.json'), path.join(directory, 'index-hardlink.json'));
  assert.equal((await h.engine.codePlan(h.state)).codeReused, false);
  const target = path.join(directory, 'index-hardlink.json'); assert.ok(target.startsWith(h.state.cache + path.sep)); await fs.unlink(target);
  try { await fs.symlink(path.join(h.root, 'pom.xml'), path.join(directory, 'snapshot/config.xml')); }
  catch (error) { if (process.platform === 'win32' && error.code === 'EPERM') { t.skip('symlink privilege unavailable'); return; } throw error; }
  assert.equal((await h.engine.codePlan(h.state)).codeReused, false); assert.deepEqual(h.events, []);
});
for (const name of ['fingerprints-manifest.json', 'snapshot-source.json']) test(`oversized ${name} metadata rejects reuse`, async t => {
  const h = await fixture(t), target = path.join(h.state.cache, h.state.buildId, name);
  await fs.truncate(target, 65537);
  assert.equal((await h.engine.codePlan(h.state)).codeReused, false); assert.deepEqual(h.events, []);
});
test('streams sealed index and facts without JSON parsing their payloads', async t => {
  const h = await fixture(t), directory = path.dirname(h.graphPath), manifestPath = path.join(directory, 'fingerprints-manifest.json');
  const manifest = JSON.parse(await fs.readFile(manifestPath, 'utf8'));
  const index = JSON.stringify({ source: { commit: h.state.desiredCommit }, marker: 'NEVER_PARSE_PAYLOAD', padding: 'x'.repeat(256 * 1024) });
  const facts = JSON.stringify({ files: { 'src/main/java/A.java': { marker: 'NEVER_PARSE_PAYLOAD' } } });
  await fs.writeFile(path.join(directory, 'index.json'), index); await fs.writeFile(path.join(directory, 'file-facts.json'), facts);
  await fs.writeFile(manifestPath, JSON.stringify({ ...manifest, indexSha256: hash(index), fileFactsSha256: hash(facts) }));
  const parse = JSON.parse;
  t.mock.method(JSON, 'parse', (text, ...args) => { assert.ok(!String(text).includes('NEVER_PARSE_PAYLOAD')); return parse(text, ...args); });
  assert.equal((await h.engine.codePlan(h.state)).codeReused, true); assert.deepEqual(h.events, []);
});
for (const field of ['version', 'algorithm', 'sourceIdentity', 'scopeImplementation', 'sourceRulesSha256', 'snapshotSha256']) test(`v4 ${field} mismatch rejects reuse`, async t => {
  const h = await fixture(t), target = path.join(h.state.cache, h.state.buildId, 'fingerprints-manifest.json');
  const manifest = JSON.parse(await fs.readFile(target, 'utf8')); manifest[field] = 'wrong';
  await fs.writeFile(target, JSON.stringify(manifest));
  assert.equal((await h.engine.codePlan(h.state)).codeReused, false);
});
test('duplicate metadata keys are rejected rather than silently overwritten', async t => {
  const h = await fixture(t), target = path.join(h.state.cache, h.state.buildId, 'fingerprints-manifest.json');
  const text = await fs.readFile(target, 'utf8'); await fs.writeFile(target, text.replace('{', '{"version":3,'));
  assert.equal((await h.engine.codePlan(h.state)).codeReused, false);
});
test('aliases above the owned cache boundary remain valid', async t => {
  const h = await fixture(t), original = h.state.cache, alias = path.join(path.dirname(path.dirname(original)), 'cache-alias');
  try { await fs.symlink(path.dirname(original), alias, 'junction'); }
  catch (error) { if (process.platform === 'win32' && error.code === 'EPERM') { t.skip('symlink privilege unavailable'); return; } throw error; }
  h.state.cache = path.join(alias, path.basename(original));
  h.state.graphPath = path.join(h.state.cache, h.state.buildId, 'view.html');
  assert.equal((await h.engine.codePlan(h.state)).codeReused, true);
});
async function simulatedValidator({ installCheck = () => {}, nativeCheck = () => {}, nativeTreeCheck = () => {}, filesystem = fs, platform = 'win32', entryPoint = 'validateCodeAssets', packageRoot = fileURLToPath(new URL('../', import.meta.url)), maxTotalBytes, maxEntries, clock = performance, yieldControl = yieldTurn } = {}) {
  const source = await fs.readFile(new URL('../code-assets.js', import.meta.url), 'utf8');
  let body = source.replaceAll('\r\n', '\n').replace(/^import .*;\n/gm, '').replace(/^export \{.*\};\n/gm, '').replace(/^const PACKAGE = .*;\n/m, '').replaceAll('export async function', 'async function').replaceAll('export function', 'function');
  // Test-only lowering by source injection; production exposes no cap override.
  if (maxTotalBytes !== undefined) { assert.ok(maxTotalBytes < 1024 ** 3); body = body.replace('const MAX_TOTAL_BYTES = 1024n * 1024n * 1024n;', `const MAX_TOTAL_BYTES = ${maxTotalBytes}n;`); }
  if (maxEntries !== undefined) { assert.ok(maxEntries < 100000); body = body.replace('const MAX_ENTRIES = 100000;', `const MAX_ENTRIES = ${maxEntries};`); }
  return new Function('sameOpen', 'fs', 'constants', 'path', 'createHash', 'isDeepStrictEqual', 'samePath', 'assertPrivateFileAsync', 'assertNoReparseTreeAsync', 'process', 'PACKAGE', 'performance', 'yieldTurn', 'assertInstallFileAsync', body + `\nreturn ${entryPoint};`)(sameOpen,
    filesystem, { ...constants, O_NOFOLLOW: undefined, O_NONBLOCK: undefined }, path, createHash, isDeepStrictEqual,
    (a, b) => path.resolve(a) === path.resolve(b), nativeCheck, nativeTreeCheck, { platform }, packageRoot, clock, yieldControl, installCheck);
}
test('snapshot canonical digest yields while sorting and serializing Unicode rows', async () => {
  const rows = Array.from({ length: 1024 }, (_, i) => [`src/main/java/${['😀', '中', '\\uE000', 'A'][i % 4]}${1024 - i}.java`, hash(String(i))]);
  let yields = 0, ticks = 0, active = true;
  const heartbeat = () => { if (active) { ticks++; setImmediate(heartbeat); } }; setImmediate(heartbeat);
  try {
    const { snapshotDigest, createCodeAssetsBudget } = await simulatedValidator({ entryPoint: '({snapshotDigest,createCodeAssetsBudget})', yieldControl: async () => { yields++; await yieldTurn(); } });
    const actual = await snapshotDigest(rows, createCodeAssetsBudget());
    const sorted = [...rows].sort((a, b) => Buffer.compare(Buffer.from(a[0]), Buffer.from(b[0])));
    assert.equal(actual, hash(JSON.stringify(sorted))); assert.ok(yields > 20); assert.ok(ticks > 20);
  } finally { active = false; }
});
test('immediately-resolved streaming reads still yield every 64KiB', async t => {
  const h = await fixture(t), target = path.join(h.state.cache, h.state.buildId, 'index.json'), bytes = Buffer.alloc(256 * 1024, 97);
  await fs.writeFile(target, bytes); const stat = await fs.lstat(target, { bigint: true });
  let cursor = 0, yields = 0, reads = 0, closed = false;
  const makeReader = await simulatedValidator({ entryPoint: 'reader', yieldControl: async () => { yields++; await yieldTurn(); }, filesystem: { ...fs,
    open: async file => { assert.equal(file, target); return {
      stat: async () => stat, close: async () => { closed = true; },
      read: async (buffer, offset, length) => { const count = Math.min(length, bytes.length - cursor); bytes.copy(buffer, offset, cursor, cursor + count); cursor += count; reads++; return { bytesRead: count }; }
    }; }
  } });
  const owned = await makeReader(h.state.cache), result = await owned.read(target);
  assert.equal(result.sha256, hash(bytes)); assert.equal(result.bytes, undefined); assert.equal(yields, 4); assert.equal(reads, 5); assert.equal(closed, true);
});
test('asynchronous native rejection is awaited before any asset opens', async t => {
  const h = await fixture(t); let opened = 0, resumed = false;
  const validate = await simulatedValidator({ nativeTreeCheck: async () => { await yieldTurn(); resumed = true; throw Error('native rejection'); }, filesystem: { ...fs, open: async (...args) => { opened++; return fs.open(...args); } } });
  await assert.rejects(validate({ state: h.state, identity, analysisProfile: ANALYSIS_PROFILE })); assert.equal(resumed, true); assert.equal(opened, 0);
});
test('deadline is rechecked after yielding during canonical proof', async () => {
  let now = 0;
  const { snapshotDigest, createCodeAssetsBudget } = await simulatedValidator({ entryPoint: '({snapshotDigest,createCodeAssetsBudget})', clock: { now: () => now }, yieldControl: async () => { now = 30000; await yieldTurn(); } });
  await assert.rejects(snapshotDigest([['src/main/java/A.java', hash('A')]], createCodeAssetsBudget()), { code: 'CODE_ASSETS_BUDGET_ELAPSED' });
});
test('simulated Windows without getuid/NOFOLLOW checks native file ACLs', async t => {
  const h = await fixture(t), checked = new Set(), trees = [], validate = await simulatedValidator({ nativeCheck: file => checked.add(file), nativeTreeCheck: (...args) => trees.push(args) });
  await validate({ state: h.state, identity, analysisProfile: ANALYSIS_PROFILE });
  assert.deepEqual(trees.map(args => args.slice(0, 2)), [[h.state.cache, path.join(h.state.cache, h.state.buildId, 'snapshot')]]);
  assert.ok(trees[0][2] > 0 && trees[0][2] <= 30000);
  for (const name of requiredAssets.filter(v => v !== 'snapshot')) assert.ok(checked.has(path.join(h.state.cache, h.state.buildId, name)), name);
  assert.ok(checked.has(h.pointer));
  assert.equal(checked.has(path.join(h.state.cache, h.state.buildId, 'snapshot/src/main/java/A.java')), false);
  for (let i = 0; i < 100; i++) await fs.writeFile(path.join(h.state.cache, h.state.buildId, `snapshot/config-${i}.txt`), 'not read');
  const before = checked.size; await validate({ state: h.state, identity, analysisProfile: ANALYSIS_PROFILE });
  assert.equal(trees.length, 2, 'a fresh native audit each operation');
  assert.equal(checked.size, before, 'snapshot leaves never cause per-file native subprocesses');
});
test('simulated Windows native rejection blocks reads; reparse attributes reject directories', async t => {
  const h = await fixture(t); let opens = 0;
  const validate = await simulatedValidator({ nativeCheck: () => { throw Error('ACL rejected'); }, filesystem: { ...fs, open: async (...args) => { opens++; return fs.open(...args); } } });
  await assert.rejects(validate({ state: h.state, identity, analysisProfile: ANALYSIS_PROFILE })); assert.equal(opens, 0);
  const nativeReparse = await simulatedValidator({ nativeTreeCheck: () => { throw Error('Native directory reparse'); }, filesystem: { ...fs, open: async (...args) => { opens++; return fs.open(...args); } } });
  await assert.rejects(nativeReparse({ state: h.state, identity, analysisProfile: ANALYSIS_PROFILE })); assert.equal(opens, 0);
  const reparse = await simulatedValidator({ filesystem: { ...fs, lstat: async (file, ...args) => {
    const stat = await fs.lstat(file, ...args); if (path.basename(file) === 'snapshot') stat.fileAttributes = 0x400; return stat;
  } } });
  await assert.rejects(reparse({ state: h.state, identity, analysisProfile: ANALYSIS_PROFILE }));
});
for (const [name, cap] of [['index.json', 256], ['view.html', 256], ['file-facts.json', 64], ['fingerprints.json', 64], ['snapshot/src/main/java/A.java', 64]]) test(`streaming ${name} rejects over-cap size before opening`, async t => {
  const h = await fixture(t), target = path.join(h.state.cache, h.state.buildId, name); let opened = false;
  const validate = await simulatedValidator({ filesystem: { ...fs,
    lstat: async (file, ...args) => { const stat = await fs.lstat(file, ...args); if (file === target) stat.size = BigInt(cap * 1024 * 1024 + 1); return stat; },
    open: async (file, ...args) => { if (file === target) opened = true; return fs.open(file, ...args); }
  } });
  await assert.rejects(validate({ state: h.state, identity, analysisProfile: ANALYSIS_PROFILE })); assert.equal(opened, false);
});
test('streaming analyzer JAR rejects over-cap stat without opening any JAR', async t => {
  const h = await fixture(t), packageRoot = path.join(h.state.cache, 'fake-package'), runtime = path.join(packageRoot, 'runtime');
  await fs.mkdir(runtime, { recursive: true }); const manifest = path.join(runtime, 'manifest.json');
  await fs.writeFile(manifest, JSON.stringify({ analyzerVersion: 'fixture' }));
  const target = path.join(runtime, 'traqen-java.jar'); let opened = false;
  const current = await simulatedValidator({ entryPoint: 'currentAnalyzerIdentity', packageRoot, filesystem: { ...fs,
    lstat: async (file, ...args) => { const stat = await fs.lstat(file === target ? manifest : file, ...args); if (file === target) stat.size = 256n * 1024n * 1024n + 1n; return stat; },
    realpath: async file => file === target ? target : fs.realpath(file),
    open: async (file, ...args) => { if (file === target) opened = true; return fs.open(file, ...args); }
  } });
  await assert.rejects(current()); assert.equal(opened, false);
});
test('aggregate byte budget rejects before opening the next small asset', async t => {
  const h = await fixture(t), manifest = path.join(h.state.cache, h.state.buildId, 'fingerprints-manifest.json');
  const sizes = await Promise.all([h.pointer, h.graphPath, manifest].map(async file => (await fs.stat(file)).size));
  const cap = sizes.reduce((a, b) => a + b, 0) - 1; assert.ok(sizes.every(size => size < cap));
  let opened = false;
  const validate = await simulatedValidator({ maxTotalBytes: cap, filesystem: { ...fs, open: async (file, ...args) => { if (file === manifest) opened = true; return fs.open(file, ...args); } } });
  await assert.rejects(validate({ state: h.state, identity, analysisProfile: ANALYSIS_PROFILE }), { code: 'CODE_ASSETS_BUDGET_BYTES' }); assert.equal(opened, false);
});
test('snapshot inventory has an aggregate entry budget', async t => {
  const h = await fixture(t), validate = await simulatedValidator({ maxEntries: 3 });
  await assert.rejects(validate({ state: h.state, identity, analysisProfile: ANALYSIS_PROFILE }), { code: 'CODE_ASSETS_BUDGET_ENTRIES' });
});
test('monotonic elapsed budget rejects before hashing a late-opened asset', async t => {
  const h = await fixture(t); let now = 0, reads = 0;
  const validate = await simulatedValidator({ clock: { now: () => now }, filesystem: { ...fs, open: async (file, ...args) => {
    const handle = await fs.open(file, ...args);
    if (path.basename(file) === 'index.json') { now = 30000; const read = handle.read.bind(handle); handle.read = (...args) => { reads++; return read(...args); }; }
    return handle;
  } } });
  await assert.rejects(validate({ state: h.state, identity, analysisProfile: ANALYSIS_PROFILE }), { code: 'CODE_ASSETS_BUDGET_ELAPSED' }); assert.equal(reads, 0);
});
test('analyzer identity and bundle share one budget and expose only a fixed miss reason', async t => {
  const h = await fixture(t);
  h.engine.analyzerIdentity = async limits => { limits.reserveBytes(1024n ** 3n); return identity; };
  const preview = await h.engine.preview(h.state, selection);
  assert.equal(preview.codeReused, false); assert.equal(preview.confirmation.codeReused, false); assert.equal(preview.codeReuseMiss, 'budget-bytes'); assert.equal(preview.reuseNote, null); assert.deepEqual(h.events, []);
});
for (const kind of ['ENTRIES', 'ELAPSED']) test(`codePlan sanitizes ${kind} budget failure`, async t => {
  const h = await fixture(t); h.engine.analyzerIdentity = async () => { throw Object.assign(Error('private details MUST_NOT_LEAK'), { code: `CODE_ASSETS_BUDGET_${kind}` }); };
  const preview = await h.engine.preview(h.state, selection);
  assert.equal(preview.codeReused, false); assert.equal(preview.codeReuseMiss, `budget-${kind.toLowerCase()}`); assert.doesNotMatch(JSON.stringify(preview), /MUST_NOT_LEAK/);
});
test('batched native audit still rechecks snapshot file stamps after hashing', async t => {
  const h = await fixture(t), target = path.join(h.state.cache, h.state.buildId, 'snapshot/src/main/java/A.java'); let changed = false;
  const validate = await simulatedValidator({ filesystem: { ...fs, open: async (file, ...args) => {
    if (!changed && path.basename(file) === 'index.json') { changed = true; await fs.appendFile(target, '// changed after snapshot hash'); }
    return fs.open(file, ...args);
  } } });
  await assert.rejects(validate({ state: h.state, identity, analysisProfile: ANALYSIS_PROFILE })); assert.ok(changed);
});
test('replacement between lstat and open is rejected without NOFOLLOW', async t => {
  const h = await fixture(t); let changed = false;
  const validate = await simulatedValidator({ platform: 'darwin', filesystem: { ...fs, open: async (file, ...args) => {
    if (!changed && path.basename(file) === 'index.json') {
      changed = true; assert.ok(file.startsWith(h.state.cache + path.sep));
      const replacement = file + '.old'; assert.ok(replacement.startsWith(h.state.cache + path.sep));
      await fs.rename(file, replacement); await fs.writeFile(file, '{}');
    }
    return fs.open(file, ...args);
  } } });
  await assert.rejects(validate({ state: h.state, identity, analysisProfile: ANALYSIS_PROFILE })); assert.ok(changed);
});
test('asset corruption invalidates a previously confirmed reuse before work', async t => {
  const h = await fixture(t), preview = await h.engine.preview(h.state, selection);
  await fs.appendFile(path.join(h.state.cache, h.state.buildId, 'index.json'), '!');
  await assert.rejects(h.engine.analyze(h.state, selection, preview.confirmation), /重新确认/);
  assert.deepEqual(h.events, []);
});

test('pointer replacement invalidates a previously confirmed reuse', async t => {
  const h = await fixture(t), preview = await h.engine.preview(h.state, selection);
  await fs.writeFile(h.pointer, JSON.stringify({ ...h.saved, finishedAt: 7 }));
  await assert.rejects(h.engine.analyze(h.state, selection, preview.confirmation), /重新确认/);
  assert.deepEqual(h.events, []);
});

test('code verification is mandatory on resumed artifacts', async t => {
  const h = await fixture(t); h.engine.verify = async () => ({ ok: false });
  await h.run(); assert.equal(h.state.analysis.state, 'failed'); assert.equal(h.builds(), 0);
  assert.equal(h.state.graphPath, h.graphPath); assert.equal(await fs.readFile(h.graphPath, 'utf8'), 'IMMUTABLE'); assert.ok(!h.events.includes('draft'));
});

test('cancelled feature phase resumes code and retry limits paid work to unfinished groups', async t => {
  const h = await fixture(t), entered = deferred(), release = deferred(); let options;
  h.engine.ai.draft = async (_state, _result, _selection, opts) => {
    options = opts;
    opts.onProgress({ mode: 'grouped', groups: [{ id: 'passed', status: 'passed', cacheKey: 'keep' }, { id: 'failed', status: 'failed' }] });
    entered.resolve(); await release.promise; return null;
  };
  const preview = await h.engine.preview(h.state, selection); await h.engine.analyze(h.state, selection, preview.confirmation); await entered.promise;
  const published = h.state.graphPath, cancel = h.engine.cancel(h.state); assert.equal(options.signal.aborted, true); release.resolve(); await cancel;
  assert.equal(h.state.analysis.state, 'cancelled'); assert.equal(h.state.graphPath, published); assert.equal(h.builds(), 0);
  const retry = await h.engine.preview(h.state, selection, 'retry'); assert.equal(retry.codeReused, true);
  h.engine.ai.draft = async (_state, result, _selection, opts) => { assert.deepEqual(opts.onlyGroupIds, ['failed']); assert.deepEqual(opts.protectedCacheKeys, ['keep']); return { version: 1, root: h.root, buildId: result.buildId, sourceCommit: h.state.desiredCommit }; };
  await h.engine.analyze(h.state, selection, retry.confirmation); await h.state.task;
  assert.equal(h.state.analysis.state, 'ready'); assert.equal(h.builds(), 0); assert.equal(await fs.readFile(h.graphPath, 'utf8'), 'IMMUTABLE');
});

test('T102 package reader boundary', async t => {
  const packageRoot = await fs.mkdtemp(path.join(os.tmpdir(), 't102-package-'));
  t.after(() => fs.rm(packageRoot, {recursive:true,force:true}));
  const runtime = path.join(packageRoot,'runtime'); await fs.mkdir(runtime);
  const jar = path.join(runtime,'traqen-java.jar'); await fs.writeFile(jar,'ABC');
  await fs.writeFile(path.join(runtime,'manifest.json'),JSON.stringify({analyzerVersion:'fixture',jarSha256:hash('ABC')}));
  const seen = [];
  const {reader,currentAnalyzerIdentity} = await simulatedValidator({packageRoot, entryPoint:'({reader,currentAnalyzerIdentity})',
    nativeCheck:() => assert.fail('private ACL on installation'), installCheck:(root,file) => {
      assert.equal(root,packageRoot); seen.push(path.basename(file));
      if (file.endsWith('scope_signatures.py')) throw Error('reparse');
    }});
  assert.equal((await currentAnalyzerIdentity()).jarSha256,hash('ABC'));
  await fs.writeFile(jar,'ABD'); await assert.rejects(currentAnalyzerIdentity(),/Code assets rejected/);
  const owned = await reader(packageRoot,false), rules = path.join(packageRoot,'source-rules.json');
  await fs.writeFile(rules,'{}'); await owned.json(rules);
  await assert.rejects(owned.read(path.join(packageRoot,'scope_signatures.py')),/reparse/);
  assert.deepEqual(new Set(seen),new Set(['manifest.json','traqen-java.jar','source-rules.json','scope_signatures.py']));
});
