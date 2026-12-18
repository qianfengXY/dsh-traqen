import test from 'node:test';
import assert from 'node:assert/strict';
import * as fs from 'node:fs/promises';
import fsPromises from 'node:fs/promises';
import { syncBuiltinESMExports } from 'node:module';
import os from 'node:os';
import path from 'node:path';
import { WorkspaceEngine, git, ANALYSIS_PROFILE } from '../core.js';
import { makeFetchHandler } from '../index.js';
import { AIFeatureService } from '../ai-features.js';
import { stageGraphPointer, stageGraphPointerSync, publishedAnalysis } from '../published-pointer.js';

const selection = { provider: 'fixture', model: 'fixture-model', reasoningEffort: 'high' };
// Paid-failure/CAS fixtures explicitly request regeneration after a code baseline.
const confirmation = state => ({ root: state.root, commit: state.desiredCommit, ...(state.analyzedCommit ? { featureMode: 'regenerate' } : {}), provider: selection.provider, model: selection.model, reasoning: 'high' });
const deferred = () => { let resolve; const promise = new Promise(done => { resolve = done; }); return { promise, resolve }; };
async function fixture(t, overrides = {}) {
  const base = await fs.realpath(os.tmpdir()), directory = await fs.mkdtemp(path.join(base, 'yuanwei-t58-'));
  const root = path.join(directory, 'repo'); await fs.mkdir(path.join(root, 'src/main/java'), { recursive: true });
  await fs.writeFile(path.join(root, 'pom.xml'), '<project/>'); await fs.writeFile(path.join(root, 'src/main/java/A.java'), 'class A { void one() {} }');
  await git(root, 'init', '-q'); await git(root, 'config', 'user.name', 'Fixture'); await git(root, 'config', 'user.email', 'fixture@localhost');
  await git(root, 'add', '.'); await git(root, 'commit', '-qm', 'initial');
  const events = [], releases = [], cacheRoot = path.join(directory, 'cache'); let sequence = 0, tick = 1000;
  const engine = new WorkspaceEngine({ cacheRoot, now: () => tick,
    build: async args => { events.push('parse'); const buildId = `build-${++sequence}`, graphPath = path.join(args.cache, buildId, 'view.html'); await fs.mkdir(path.dirname(graphPath), { recursive: true }); return { buildId, graphPath, nodes: 2, edges: 1, analysisProfile: ANALYSIS_PROFILE }; },
    verify: async args => { events.push(`verify:${args.mode}`); return { ok: true }; },
    render: async (args, result) => { events.push(`render:${args.mode}`); await fs.writeFile(result.graphPath, `<html><head></head><body>${args.mode}</body></html>`); }, ...overrides });
  engine.ai = { draft: async (state, result, _selection, options) => { events.push('ai'); options.onUsage({ inputTokens: 12, outputTokens: 8 }); return { version: 1, root, buildId: result.buildId, sourceCommit: state.desiredCommit, generation: { ...selection, generatedAt: new Date(tick).toISOString() } }; } };
  await engine.init(); const workspace = { id: 'fixture', title: 'Fixture', path: root, sessionIds: ['s'] }, state = await engine.ensure(workspace);
  async function settle() { while (state.running) await state.task; }
  async function commit() { await git(root, 'commit', '--allow-empty', '-qm', `new-${++sequence}`); return git(root, 'rev-parse', 'HEAD'); }
  async function seed(valid = false) {
    const buildId = 'build-previous', graphPath = path.join(state.cache, buildId, 'view.html'); await fs.mkdir(path.dirname(graphPath), { recursive: true }); await fs.writeFile(graphPath, 'PREVIOUS_GOOD_PAGE');
    const saved = { root, buildId, analyzedCommit: state.desiredCommit, analysisProfile: ANALYSIS_PROFILE, nodes: 1, edges: 0 };
    const ai = valid ? JSON.stringify({ version: 1, root, buildId, sourceCommit: state.desiredCommit }) : 'PREVIOUS_ACCEPTED_POINTER';
    if (valid) await fs.writeFile(path.join(state.cache, buildId, 'ai-features.json'), JSON.stringify({ source: { indexCommit: state.desiredCommit }, features: [{ id: 'f_aaaaaaaa' }] }));
    await fs.writeFile(path.join(state.cache, 'last-good.json'), JSON.stringify(saved)); await fs.writeFile(path.join(state.cache, 'ai-last-good.json'), ai);
    Object.assign(state, saved, { graphPath, state: 'current' }); return { graphPath, pointer: await fs.readFile(path.join(state.cache, 'last-good.json'), 'utf8'), ai };
  }
  async function unchanged(previous) {
    assert.equal(state.graphPath, previous.graphPath); assert.equal(await fs.readFile(previous.graphPath, 'utf8'), 'PREVIOUS_GOOD_PAGE');
    assert.equal(await fs.readFile(path.join(state.cache, 'last-good.json'), 'utf8'), previous.pointer); assert.equal(await fs.readFile(path.join(state.cache, 'ai-last-good.json'), 'utf8'), previous.ai);
  }
  t.after(async () => { for (const release of releases) release(); engine.dispose(); await state.task; assert.equal(await fs.realpath(directory), directory); assert.equal(path.dirname(directory), base); await fs.rm(directory, { recursive: true, force: true, maxRetries: 6, retryDelay: 150 }); });
  return { engine, state, workspace, events, root, cacheRoot, commit, seed, unchanged, settle, advance: ms => { tick += ms; }, gate: () => { const gate = deferred(); releases.push(gate.resolve); return gate; } };
}

test('T95 bounded publications at 200 and 5000 groups', async t => {
  const h = await fixture(t), { cache, desiredCommit: commit } = h.state;
  await h.seed(true);
  const graphFile = path.join(cache, 'last-good.json'), aiFile = path.join(cache, 'ai-last-good.json');
  const sizes = [];
  for (const n of [200, 5000]) {
    const groups = Array.from({length:n}, (_, i) => ({id:`group-${i}`, status:'passed', cacheKey:`key-${i}`}));
    const usageCalls = groups.map(g => ({state:'complete', group:g.id, usage:{totalTokens:10}}));
    const entries = groups.map(g => `http:GET /${g.id}`), usage = {totalTokens:n*10};
    const grouped = {total:n, completed:n, groups, usageCalls, byId:Object.fromEntries(groups.map(g => [g.id,g]))};
    const generation = {...selection, generatedAt:new Date(1000).toISOString(), runId:'run', usage, usageCalls,
      grouped, groupProgress:grouped, updatedFeatureIds:entries, pendingFeatureIds:entries};
    const ai = {version:1, root:h.root, sourceCommit:commit, buildId:h.state.buildId, generation};
    const analysis = {state:'ready', runId:'run', usage, usageCalls, progress:{groups, scale:{javaFiles:n}},
      groupProgress:grouped, issues:entries, pendingFeatures:entries, unassignedEntries:entries, unassignedEntryCount:n};
    const pointer = await stageGraphPointer(cache, {root:h.root, analyzedCommit:commit, buildId:ai.buildId, ai, analysis});
    const temp = path.join(cache, 'last-good.test.tmp');
    await fs.writeFile(temp, JSON.stringify(pointer));
    h.engine.publish(h.state, temp, ai, () => {}, await fs.readFile(graphFile), await fs.readFile(aiFile));
    const bytes = await Promise.all([graphFile, aiFile].map(file => fs.readFile(file)));
    sizes.push(bytes.map(b => b.length));
    for (const b of bytes) {
      assert.ok(b.length < 32 * 1024);
      assert.doesNotMatch(b.toString(), /usageCalls|grouped|unassignedEntries|group-199/);
    }
    const [graph, accepted] = bytes.map(b => JSON.parse(b));
    assert.deepEqual(graph.ai, accepted);
    assert.equal(graph.analysis.unassignedEntryCount, n);
    assert.equal(accepted.generation.callCount, n);
    assert.equal(accepted.generation.completedGroups, n);
    assert.deepEqual((await new AIFeatureService({cacheRoot:h.cacheRoot}).status(h.state)).usage, usage);
    assert.deepEqual((await publishedAnalysis(cache, graph)).unassignedEntries, entries);
  }
  t.diagnostic(`graph/ai bytes: ${JSON.stringify(sizes)}`);
  for (const i of [0,1]) assert.ok(Math.abs(sizes[0][i] - sizes[1][i]) <= 1024);
});

test('T95 build snapshot restores status, retry and history without journal', async t => {
  const h = await fixture(t), { cache, desiredCommit:commit } = h.state;
  await h.seed(true);
  const file = path.join(cache, 'last-good.json'), saved = JSON.parse(await fs.readFile(file));
  const groups = [{id:'done', status:'passed', cacheKey:'keep'}, {id:'bad', status:'failed'}];
  const analysis = {state:'failed', runId:'run', startedAt:1, finishedAt:2, featureMode:'generate', codePublished:true,
    runRecordContext:{commit,kind:'full',before:{}}, usageCalls:[{state:'failed',usage:{totalTokens:7}}],
    unassignedEntryCount:1, unassignedEntries:['GET /one'], issues:[{code:'pending'}], pendingFeatures:[{id:'a'}],
    progress:{commit,runId:'run',groups,groupMode:'grouped',scale:{javaFiles:20},percent:55}};
  const pointer = await stageGraphPointer(cache, {...saved,analysis});
  await fs.writeFile(file, JSON.stringify(pointer));
  const cancelled = stageGraphPointerSync(cache, {...pointer, analysis:{...analysis,state:'cancelled'}});
  assert.notEqual(cancelled.analysisDetail.name, pointer.analysisDetail.name);
  assert.equal((await publishedAnalysis(cache,cancelled)).state, 'cancelled');
  const state = await h.engine.prepare(h.workspace), status = h.engine.status(state);
  for (const key of ['issues','pendingFeatures','unassignedEntries','usageCalls']) assert.deepEqual(status.analysis[key], analysis[key]);
  assert.deepEqual(status.analysis.progress.groups, groups);
  assert.equal(status.analysis.state, 'failed');
  const retry = await h.engine.featurePlan(state, 'retry');
  assert.deepEqual(retry.retryGroupIds, ['bad']); assert.deepEqual(retry.retryCacheKeys, ['keep']);
  const run = h.engine.getRuns(state).runs[0];
  assert.equal(run.model.failedTokens, 7); assert.equal(run.after.unassignedEntries, 1);
  await fs.writeFile(path.join(cache, saved.buildId, pointer.analysisDetail.name), JSON.stringify({...analysis, groups:[]}));
  assert.deepEqual(await publishedAnalysis(cache, pointer), pointer.analysis);
});

test('T95 legacy 87KB and 225KB inline pointers retain tree and status', async t => {
  const h = await fixture(t), {cache} = h.state;
  await h.seed(true);
  const graphFile = path.join(cache,'last-good.json'), aiFile = path.join(cache,'ai-last-good.json');
  const generation = {...selection, generatedAt:new Date(1).toISOString(), usage:{totalTokens:9},
    grouped:{groups:Array.from({length:1000}, (_,i) => ({id:`g${i}`}))}, usageCalls:[{state:'complete'}]};
  const ai = {...JSON.parse(await fs.readFile(aiFile)),generation};
  const analysis = {state:'ready',runId:'legacy',unassignedEntries:['GET /legacy'],progress:generation.grouped};
  const graph = {...JSON.parse(await fs.readFile(graphFile)),analysis,ai};
  for (const [file, value, size] of [[aiFile,ai,87587],[graphFile,graph,225217]]) {
    const json = JSON.stringify(value);
    await fs.writeFile(file, json.padEnd(size - Buffer.byteLength(json) + json.length));
    assert.equal((await fs.stat(file)).size, size);
  }
  const state = await h.engine.prepare(h.workspace);
  assert.deepEqual(h.engine.status(state).analysis.unassignedEntries, analysis.unassignedEntries);
  assert.equal((await new AIFeatureService({cacheRoot:h.cacheRoot}).status(state)).usage.totalTokens,9);
  const plan = await h.engine.featurePlan(state);
  assert.equal(plan.hasFeatureTree,true); assert.equal(plan.featureMode,'reuse');
  assert.equal((await fs.stat(aiFile)).size,87587); assert.equal((await fs.stat(graphFile)).size,225217);
});

test('T87 code-only publication records its actual unassigned count without a feature tree',async t=>{
 const h=await fixture(t);h.engine.verify=async()=>({ok:true,unassignedEntries:['http:GET /one'],unassignedEntryCount:1});h.engine.ai.draft=async()=>{throw Error('must not call model');};h.engine.start(h.state);await h.settle();assert.equal(h.state.analysis.unassignedEntryCount,1);assert.equal(h.engine.getRuns(h.state).runs[0].after.unassignedEntries,1);assert.equal(h.engine.getRuns(h.state).runs[0].before.unassignedEntries,null);
});

test('T87 retained unassigned entry reaches status and new history without enabling paid work',async t=>{
 const h=await fixture(t);await h.seed(true);const entry='http:GET /admin/test';let selected=0,paid=0;
 h.state.analysis={...h.state.analysis,featureSummary:{total:74,verified:74,ownPending:0,descendantPending:0},featurePendingCount:0,newEntryCount:0,unassignedEntries:[entry],unassignedEntryCount:1};
 h.engine.verify=async args=>({ok:true,hasAI:args.mode!=='code',summary:{total:74,verified:74,ownPending:0,descendantPending:0},pendingCount:0,pendingFeatures:[],newEntryCount:0,sourceChanged:false,unassignedEntries:args.mode==='code'?['a','b','c']:[entry],unassignedEntryCount:args.mode==='code'?3:1});
 const noSelection=()=>{selected++;throw Error('must not select a model for retained unassigned entry');};h.engine.selectModel=noSelection;h.engine.ai.draft=async()=>{paid++;throw Error('must not call draft');};h.engine.ai.updatePending=async()=>{paid++;throw Error('must not call update');};
 const preview=await h.engine.preview(h.state,noSelection);assert.equal(preview.willCallModel,false);assert.equal(preview.incrementalPlan.newEntries,0);await h.engine.analyze(h.state,noSelection,preview.confirmation);await h.settle();
 assert.equal(h.engine.status(h.state).analysis.unassignedEntryCount,1);assert.deepEqual(h.engine.status(h.state).analysis.unassignedEntries,[entry]);assert.equal(h.engine.status(h.state).analysis.newEntryCount,0);
 let records=h.engine.getRuns(h.state).runs;assert.equal(records[0].before.unassignedEntries,1);assert.equal(records[0].after.unassignedEntries,1);
 await assert.rejects(h.engine.preview(h.state,noSelection,'update'),/没有可更新/);
 await h.engine.savePreferences(h.state,{autoIncrementalUpdate:true});await h.commit();await h.engine.reconcile(h.state);await h.settle();
 records=h.engine.getRuns(h.state).runs;assert.equal(records.length,2);assert.equal(records[1].after.unassignedEntries,1);assert.equal(h.state.analysis.unassignedEntryCount,1);assert.equal(h.state.analysis.newEntryCount,0);assert.equal(selected,0);assert.equal(paid,0);
});

test('T75 reload with historical pending work does not auto-run and read-only status reveals six failures',async t=>{
 const h=await fixture(t);await h.seed(true);await h.engine.savePreferences(h.state,{autoIncrementalUpdate:true});
 const analysis={runId:'historical-run',state:'ready',startedAt:1,finishedAt:2,featurePendingCount:8,newEntryCount:1,usage:{inputTokens:30211,outputTokens:17853},usageCalls:Array.from({length:6},()=>({state:'failed'})),progress:{percent:100,groups:Array.from({length:6},()=>({status:'failed'}))}};
 const file=path.join(h.state.cache,'last-good.json'),saved=JSON.parse(await fs.readFile(file));await fs.writeFile(file,JSON.stringify({...saved,analysis}));h.engine.dispose();const before=await fs.readFile(file,'utf8');let work=0;
 const resumed=new WorkspaceEngine({cacheRoot:h.cacheRoot,build:async()=>{work++;throw Error('must not auto-run');}});resumed.ai={draft:async()=>{work++;throw Error('must not call model');}};t.after(()=>resumed.dispose());await resumed.init();const state=await resumed.ensure(h.workspace);await resumed.reconcile(state);assert.equal(work,0);assert.equal(state.running,false);const status=resumed.status(state);assert.equal(status.analysis.state,'failed');assert.equal(status.analysis.failureSummary.total,6);assert.equal(status.analysis.failureSummary.tokens,48064);assert.equal(status.analysis.featurePendingCount,8);assert.equal(status.analysis.newEntryCount,1);assert.equal(await fs.readFile(file,'utf8'),before);
});

test('T70 independent legacy consent migrates safely to default-off unified switch', async t => {
  const h = await fixture(t); h.engine.preferences[h.state.workspaceId] = { autoUpdate: true };
  assert.deepEqual(h.engine.getPreferences(h.state), { autoIncrementalUpdate: false, experimentalEngine: false, autoUpdate: false });
  await h.engine.savePreferences(h.state, { autoIncremental: false, autoUpdateFeatures: true, experimentalEngine: false });
  assert.equal(h.engine.getPreferences(h.state).autoIncrementalUpdate, false);
  await h.commit(); await h.engine.reconcile(h.state); assert.deepEqual(h.events, []);
});

test('T61 never-analyzed workspace cannot auto-run even when all switches were explicitly enabled', async t => {
  const h = await fixture(t); await h.engine.savePreferences(h.state, { autoIncremental: true, autoUpdateFeatures: true, experimentalEngine: true });
  await h.commit(); await h.engine.reconcile(h.state); await h.settle(); assert.deepEqual(h.events, []); assert.equal(h.state.analyzedCommit, null);
});

for (const experimentalEngine of [false, true]) test(`T61 actual build path follows explicit experimental=${experimentalEngine}`, async t => {
  const h = await fixture(t); await h.seed(true); await h.commit(); let actual;
  const build = h.engine.build; h.engine.build = async args => { actual = args.experimentalEngine; return { ...(await build(args)), computation: { path: args.experimentalEngine ? 'experimental-shadow' : 'full', elapsedMs: 7 } }; };
  await h.engine.savePreferences(h.state, { autoIncremental: false, autoUpdateFeatures: false, experimentalEngine });
  const absent = () => { throw Error('zero model selection'); }, preview = await h.engine.preview(h.state, absent,false,false);
  assert.equal(preview.computationPath, experimentalEngine ? 'experimental-shadow' : 'full');
  await h.engine.analyze(h.state, absent, preview.confirmation); await h.settle(); assert.equal(actual, experimentalEngine);
  assert.equal(h.engine.status(h.state).analysis.computation.path, preview.computationPath);
});

for (const autoUpdateFeatures of [false, true]) test(`T61 paid pending updates require a separate opt-in=${autoUpdateFeatures}`, async t => {
  const h = await fixture(t); await h.seed(true); let selected = 0, updated = 0;
  const verify = h.engine.verify; h.engine.verify = async (...args) => { await verify(...args); return args[0].mode === 'reuse' ? { ok: true, pendingCount: 1, pendingFeatures: [{ id: 'f_aaaaaaaa', changedMethods: ['java:C#one()'] }] } : { ok: true, pendingCount: 0 }; };
  h.engine.selectModel = async () => { selected++; return selection; };
  h.engine.ai.updatePending = async (state, result, chosen, options) => { updated++; assert.equal(options.current(), true); return { version: 1, root: h.root, buildId: result.buildId, sourceCommit: state.desiredCommit }; };
  await h.engine.savePreferences(h.state, { autoIncremental: true, autoUpdateFeatures, experimentalEngine: false });
  await h.commit(); await h.engine.reconcile(h.state); await h.settle();
  assert.equal(selected, Number(autoUpdateFeatures)); assert.equal(updated, Number(autoUpdateFeatures)); assert.equal(h.state.analysis.state, autoUpdateFeatures?'ready':'idle');
});

test('T61 turning paid auto-update off during its await cannot publish accepted features', async t => {
  const h = await fixture(t), previous = await h.seed(true), entered = h.gate(), release = h.gate();
  h.engine.verify = async args => args.mode === 'reuse' ? { ok: true, pendingCount: 1 } : { ok: true };
  h.engine.selectModel = async () => selection;
  h.engine.ai.updatePending = async (_state, result, _selection, options) => { entered.resolve(); await release.promise; assert.equal(options.current(), false); return { version: 1, root: h.root, buildId: result.buildId, sourceCommit: h.state.desiredCommit }; };
  await h.engine.savePreferences(h.state, { autoIncremental: true, autoUpdateFeatures: true, experimentalEngine: false }); await h.commit(); await h.engine.reconcile(h.state); await entered.promise;
  await h.engine.savePreferences(h.state, { autoIncremental: true, autoUpdateFeatures: false, experimentalEngine: false }); release.resolve(); await h.settle();
  assert.equal(h.state.analysis.state, 'cancelled'); assert.equal(await fs.readFile(path.join(h.state.cache, 'ai-last-good.json'), 'utf8'), previous.ai); assert.match(await fs.readFile(h.state.graphPath, 'utf8'), />reuse</);
});

test('T61 manual pending update is explicitly paid and only admitted after current verified pending state', async t => {
  const h = await fixture(t); await h.seed(true);
  await assert.rejects(h.engine.preview(h.state, selection, 'update'), /没有可更新/);
  h.state.analysis.featurePendingCount = 1; let calls = 0;
  h.engine.ai.updatePending = async (state, result) => { calls++; return { version: 1, root: h.root, buildId: result.buildId, sourceCommit: state.desiredCommit }; };
  const preview = await h.engine.preview(h.state, selection, 'update'); assert.equal(preview.willCallModel, true); assert.equal(preview.featureMode, 'update');
  await h.engine.analyze(h.state, selection, preview.confirmation); await h.settle(); assert.equal(calls, 1); assert.equal(h.state.analysis.state, 'ready');
});

test('init/ensure/bind/open/preview never analyze; auto opt-in does not analyze persisted stale results', async t => {
  const h = await fixture(t); await h.engine.markOpened(h.state); await h.engine.reconcile(h.state); await h.engine.ensure(h.workspace);
  await h.engine.preview(h.state, selection); assert.deepEqual(h.events, []);
  const previous = await h.seed(); await h.engine.savePreferences(h.state, { autoIncrementalUpdate: true }); h.engine.dispose(); await h.commit();
  const engine = new WorkspaceEngine({ cacheRoot: h.cacheRoot, build: async () => { throw Error('must never auto-load'); } }); t.after(() => engine.dispose());
  await engine.init(); const restored = await engine.ensure(h.workspace); await engine.markOpened(restored); await engine.reconcile(restored);
  assert.equal(engine.status(restored).autoUpdate, true); assert.equal(engine.status(restored).stale, true); assert.equal(restored.graphPath, previous.graphPath); assert.equal(restored.running, false);
  const rebound = await engine.bind(h.workspace, h.root); assert.equal(rebound.running, false); assert.deepEqual(h.events, []);
});

test('default-off HEAD changes mark stale; auto opt-in runs only on the next new HEAD without model calls', async t => {
  const h = await fixture(t), previous = await h.seed(); await h.commit(); await h.engine.reconcile(h.state); assert.equal(h.engine.status(h.state).stale, true); await h.unchanged(previous);
  await h.engine.savePreferences(h.state, { autoIncrementalUpdate: true }); await h.engine.reconcile(h.state); assert.deepEqual(h.events, []);
  await h.commit(); await h.engine.reconcile(h.state); await h.settle(); assert.deepEqual(h.events, ['parse', 'verify:code', 'render:code']);
  assert.equal(h.state.analysis.automatic, true); assert.equal(await fs.readFile(path.join(h.state.cache, 'ai-last-good.json'), 'utf8'), previous.ai);
});

test('manual four stages publish immutable code before AI and a distinct feature build afterward', async t => {
  const h = await fixture(t), previous = await h.seed();
  const original = { parse: h.engine.build, ai: h.engine.ai.draft, verify: h.engine.verify, render: h.engine.render };
  const gates = Object.fromEntries(Object.keys(original).map(name => [name, { entered: h.gate(), release: h.gate() }]));
  for (const [name, operation] of Object.entries(original)) {
    const wrapper = async (...args) => { if (!['verify', 'render'].includes(name) || args[0].mode === 'draft') { gates[name].entered.resolve(); await gates[name].release.promise; } return operation(...args); };
    if (name === 'ai') h.engine.ai.draft = wrapper; else h.engine[name === 'parse' ? 'build' : name] = wrapper;
  }
  await h.engine.analyze(h.state, selection, confirmation(h.state)); const runId = h.state.analysis.runId; let codePath, codeVersion;
  for (const [index, name] of ['parse', 'ai', 'verify', 'render'].entries()) {
    await gates[name].entered.promise; h.advance(500);
    const status = h.engine.status(h.state); assert.equal(status.analysis.runId, runId); assert.equal(status.analysis.stage, name); assert.equal(status.analysis.stageIndex, index); assert.equal(typeof status.analysis.percent, 'number');assert.ok(status.analysis.progress);
    if (name === 'parse') await h.unchanged(previous);
    else { assert.equal(status.analysis.codePublished, true); assert.notEqual(status.graphVersion, 'build-previous'); codePath ??= h.state.graphPath; codeVersion ??= status.graphVersion; assert.match(await fs.readFile(codePath, 'utf8'), />code</); }
    await assert.rejects(h.engine.analyze(h.state, selection, confirmation(h.state)), /正在进行/); gates[name].release.resolve();
  }
  await h.settle(); assert.deepEqual(h.events, ['parse', 'verify:code', 'render:code', 'ai', 'verify:draft', 'render:draft']);
  assert.equal(h.state.analysis.state, 'ready'); assert.equal(h.state.analysis.percent, 100); assert.equal(h.state.analysis.elapsedMs, 2000); assert.notEqual(h.state.buildId, codeVersion);
  assert.match(await fs.readFile(codePath, 'utf8'), />code</); assert.match(await fs.readFile(h.state.graphPath, 'utf8'), />draft</);
  assert.deepEqual(h.state.analysis.usage, { model: 'fixture-model', inputTokens: 12, outputTokens: 8 });
  const saved = JSON.parse(await fs.readFile(path.join(h.state.cache, 'last-good.json'), 'utf8')); assert.equal(saved.analysis.runId, runId); assert.equal(saved.ai.buildId, h.state.buildId);
});

for (const phase of ['parse', 'code-verify', 'code-render', 'ai', 'verify', 'render']) test(`${phase} failure cannot roll back any published code`, async t => {
  const h = await fixture(t), previous = await h.seed(), fail = () => { throw Error('UNTRUSTED_PRIVATE_DETAIL'); };
  if (phase === 'parse') h.engine.build = fail;
  else if (phase === 'ai') h.engine.ai.draft = fail;
  else { const operation = phase.endsWith('verify') ? 'verify' : 'render', original = h.engine[operation]; h.engine[operation] = async (...args) => args[0].mode === (phase.startsWith('code-') ? 'code' : 'draft') ? fail() : original(...args); }
  await h.engine.analyze(h.state, selection, confirmation(h.state)); await h.settle(); assert.equal(h.state.analysis.state, 'failed'); assert.doesNotMatch(h.state.analysis.error.message, /UNTRUSTED/);
  if (['parse', 'code-verify', 'code-render'].includes(phase)) await h.unchanged(previous);
  else { assert.equal(h.state.analysis.codePublished, true); assert.match(await fs.readFile(h.state.graphPath, 'utf8'), />code</); assert.equal(await fs.readFile(path.join(h.state.cache, 'ai-last-good.json'), 'utf8'), previous.ai); assert.equal(h.state.state, 'current'); }
  const count = h.events.length; await h.engine.reconcile(h.state); assert.equal(h.events.length, count);
});

for (const phase of ['parse', 'ai']) test(`cancel during ${phase} preserves already published code, no late publication`, async t => {
  const h = await fixture(t), previous = await h.seed(), entered = h.gate(), release = h.gate(); let signal;
  if (phase === 'parse') { const original = h.engine.build; h.engine.build = async args => { signal = args.signal; entered.resolve(); await release.promise; return original(args); }; }
  else { const original = h.engine.ai.draft; h.engine.ai.draft = async (...args) => { signal = args[3].signal; entered.resolve(); await release.promise; return original(...args); }; }
  await h.engine.analyze(h.state, selection, confirmation(h.state)); await entered.promise; const published = h.state.graphPath;
  const cancelling = h.engine.cancel(h.state); assert.equal(signal.aborted, true); release.resolve(); await cancelling; await h.settle(); assert.equal(h.state.analysis.state, 'cancelled');
  assert.equal(h.state.graphPath, published); if (phase === 'parse') await h.unchanged(previous); else { assert.equal(h.state.analysis.codePublished, true); assert.match(await fs.readFile(published, 'utf8'), />code</); }
});

test('same-commit accepted tree preview and run reuse with zero model selection calls or AI service', async t => {
  const h = await fixture(t); await h.seed(true); let calls = 0; const unavailable = () => { calls++; throw Error('catalog unavailable'); }; h.engine.ai = undefined;
  const preview = await h.engine.preview(h.state, unavailable,false,false); assert.equal(preview.featureMode, 'reuse'); assert.equal(preview.willCallModel, false); assert.equal(preview.modelName, null); assert.equal(preview.confirmation.provider, undefined);
  await h.engine.analyze(h.state, unavailable, preview.confirmation); await h.settle(); assert.equal(calls, 0); assert.equal(h.state.analysis.state, 'ready'); assert.deepEqual(h.events, ['parse', 'verify:code', 'render:code', 'verify:reuse', 'render:reuse']);
  assert.match(await fs.readFile(h.state.graphPath, 'utf8'), />reuse</);
});

test('explicit regenerate forces model call; accepted fallback is published before paid failure', async t => {
  const h = await fixture(t), previous = await h.seed(true); let calls = 0;
  h.engine.ai.draft = async () => { calls++; assert.match(await fs.readFile(h.state.graphPath, 'utf8'), />reuse</); throw Error('failed'); };
  const preview = await h.engine.preview(h.state, selection, true); assert.equal(preview.featureMode, 'regenerate'); assert.equal(preview.willCallModel, true);
  await h.engine.analyze(h.state, selection, preview.confirmation); await h.settle(); assert.equal(calls, 1); assert.equal(h.state.analysis.codePublished, true); assert.match(await fs.readFile(h.state.graphPath, 'utf8'), />reuse</); assert.equal(await fs.readFile(path.join(h.state.cache, 'ai-last-good.json'), 'utf8'), previous.ai);
});

test('changed commit reuses accepted prose with zero model selection or calls', async t => {
  const h = await fixture(t); await h.seed(true); await h.commit(); let calls = 0;
  h.engine.ai.draft = async () => { calls++; throw Error('must not call'); };
  const unavailable = () => { calls++; throw Error('must not select'); };
  const preview = await h.engine.preview(h.state, unavailable,false,false); assert.equal(preview.featureMode, 'reuse'); assert.equal(preview.incrementalAnalysis, true);
  await h.engine.analyze(h.state, unavailable, preview.confirmation); await h.settle();
  assert.equal(calls, 0); assert.equal(h.state.analyzedCommit, h.state.desiredCommit); assert.match(await fs.readFile(h.state.graphPath, 'utf8'), />reuse</); assert.equal(h.state.analysis.state, 'ready');
});

test('confirmation rejects changed HEAD, model, unknown fields, accepted tree identity and mutated tree before spending', async t => {
  const h = await fixture(t); const old = confirmation(h.state); await h.commit(); await assert.rejects(h.engine.analyze(h.state, selection, old), /重新确认/);
  for (const patch of [{ model: 'other' }, { reasoning: 'low' }, { prompt: 'injection' }]) await assert.rejects(h.engine.analyze(h.state, selection, { ...confirmation(h.state), ...patch }), /重新确认/);
  await h.seed(true); const preview = await h.engine.preview(h.state, selection); await fs.writeFile(path.join(h.state.cache, 'build-previous', 'ai-features.json'), JSON.stringify({ source: { indexCommit: h.state.desiredCommit }, features: [{ id: 'f_bbbbbbbb' }] }));
  await assert.rejects(h.engine.analyze(h.state, selection, preview.confirmation), /重新确认/); assert.deepEqual(h.events, []);
});

test('HEAD change during paid stage keeps published code but rejects stale feature publication without another paid call', async t => {
  const h = await fixture(t); await h.seed(); const entered = h.gate(), release = h.gate(), original = h.engine.ai.draft; let calls = 0;
  h.engine.ai.draft = async (...args) => { calls++; entered.resolve(); await release.promise; return original(...args); };
  await h.engine.analyze(h.state, selection, confirmation(h.state)); await entered.promise; const code = h.state.graphPath; await h.commit(); await h.engine.reconcile(h.state); release.resolve(); await h.settle();
  assert.equal(calls, 1); assert.equal(h.state.analysis.state, 'cancelled'); assert.equal(h.state.graphPath, code); assert.equal(h.state.state, 'stale');
});

for (const pointer of ['last-good.json', 'ai-last-good.json']) test(`CAS rejects externally changed ${pointer} at feature publication and retains published code`, async t => {
  const h = await fixture(t); await h.seed(); const render = h.engine.render; let code;
  h.engine.render = async (...args) => { await render(...args); if (args[0].mode === 'draft') { code = h.state.graphPath; await fs.writeFile(path.join(h.state.cache, pointer), 'EXTERNAL_POINTER'); } };
  await h.engine.analyze(h.state, selection, confirmation(h.state)); await h.settle(); assert.equal(h.state.analysis.state, 'failed'); assert.equal(h.state.graphPath, code); assert.equal(h.state.analysis.codePublished, true); assert.equal(await fs.readFile(path.join(h.state.cache, pointer), 'utf8'), 'EXTERNAL_POINTER');
});

for (const repairSucceeds of [false, true]) test(`one targeted repair is bounded and second verification ${repairSucceeds ? 'passes' : 'fails without further calls'}`, async t => {
  const h = await fixture(t); let verifies = 0, repairs = 0; const issues = [{ featureId: 'f_aaaaaaaa', code: 'CODE_EVIDENCE', message: 'fixed safe issue', path: '/features/0/statements' }];
  h.engine.verify = async args => args.mode === 'code' || ++verifies > 1 && repairSucceeds ? { ok: true, issues: [] } : { ok: false, issues, errorCount: 1, pendingCount: 0 };
  h.engine.ai.repair = async (state, result, chosen, options) => { repairs++; assert.deepEqual(options.issues, issues); return { version: 1, root: h.root, buildId: result.buildId, sourceCommit: state.desiredCommit }; };
  await h.engine.analyze(h.state, selection, confirmation(h.state)); await h.settle(); assert.equal(repairs, 1); assert.equal(verifies, 2); assert.equal(h.state.analysis.repairAttempted, true); assert.equal(h.state.analysis.state, repairSucceeds ? 'ready' : 'failed');
  assert.equal(h.state.analysis.issues.length, repairSucceeds ? 0 : 1); assert.equal(h.state.analysis.codePublished, true);
});

test('HEAD change during pointer temp-write is caught by final HEAD check even with watchers and polling disabled', async t => {
  const h = await fixture(t), previous = await h.seed(); clearInterval(h.engine.timer); for (const watch of h.state.watches) watch.close();
  const write = fsPromises.writeFile; let mutated = false;
  const spy = t.mock.method(fsPromises, 'writeFile', async (target, ...args) => {
    const result = await write(target, ...args);
    if (!mutated && path.dirname(String(target)) === h.state.cache && /^last-good\..*\.tmp$/.test(path.basename(String(target)))) { mutated = true; await git(h.root, 'commit', '--allow-empty', '-qm', 'during-temp-write'); }
    return result;
  }); syncBuiltinESMExports();
  try { await h.engine.analyze(h.state, selection, confirmation(h.state)); await h.settle(); }
  finally { spy.mock.restore(); syncBuiltinESMExports(); }
  assert.equal(mutated, true); assert.equal(h.state.analysis.codePublished, false); assert.ok(!h.events.includes('ai')); await h.unchanged(previous);
});

for (const change of ['head', 'disposed', 'running']) test(`admission rejects ${change} change during the final feature-plan await before any paid call`, async t => {
  const h = await fixture(t); const began = deferred(), release = deferred(), featurePlan = h.engine.featurePlan.bind(h.engine); let plans = 0;
  h.engine.featurePlan = async (...args) => { const plan = await featurePlan(...args); if (++plans === 2) { began.resolve(); await release.promise; } return plan; };
  const analysis = h.engine.analyze(h.state, selection, confirmation(h.state)); await began.promise;
  if (change === 'head') { await h.commit(); await h.engine.reconcile(h.state, { auto: false }); } else if (change === 'disposed') h.engine.dispose(); else h.engine.start(h.state);
  release.resolve(); await assert.rejects(analysis, /已变化|重新确认/); await h.settle(); assert.equal(h.events.filter(event => event === 'ai').length, 0);
});

test('confirmation is bound to the canonical root even when two fixture repositories share identical HEAD', async t => {
  const h = await fixture(t), preview = await h.engine.preview(h.state, selection), clone = path.join(path.dirname(h.root), 'clone');
  await fs.cp(h.root, clone, { recursive: true }); assert.equal(await git(clone, 'rev-parse', 'HEAD'), preview.commit);
  const rebound = await h.engine.bind(h.workspace, clone); assert.equal(rebound.desiredCommit, preview.commit);
  await assert.rejects(h.engine.analyze(rebound, selection, preview.confirmation), /重新确认/); assert.deepEqual(h.events, []);
  const missingRoot = { ...(await h.engine.preview(rebound, selection)).confirmation }; delete missingRoot.root;
  await assert.rejects(h.engine.analyze(rebound, selection, missingRoot), /重新确认/); assert.deepEqual(h.events, []);
});

for (const external of [false, true]) test(`dispose preserves received usage on reload without overwriting ${external ? 'an externally replaced' : 'the matching'} pointer`, async t => {
  const h = await fixture(t), entered = deferred(), release = deferred();
  h.engine.ai.draft = async (_state, _result, _selection, options) => { options.onUsage({ inputTokens: 77, outputTokens: 3 }, [{ kind: 'draft', state: 'streaming', usage: { inputTokens: 77, outputTokens: 3 } }]); entered.resolve(); await release.promise; throw Error('late ignored stream'); };
  await h.engine.analyze(h.state, selection, confirmation(h.state)); await entered.promise;
  const graphPath = h.state.graphPath, html = await fs.readFile(graphPath, 'utf8'), target = path.join(h.state.cache, 'last-good.json'); let expected;
  if (external) { const saved = JSON.parse(await fs.readFile(target, 'utf8')); saved.analysis.runId = 'external-run'; expected = JSON.stringify(saved); await fs.writeFile(target, expected); }
  h.engine.dispose(); release.resolve(); await h.settle();
  if (external) assert.equal(await fs.readFile(target, 'utf8'), expected);
  else {
    const restored = new WorkspaceEngine({ cacheRoot: h.cacheRoot, build: async () => { throw Error('must not auto-build'); } }); t.after(() => restored.dispose()); await restored.init(); const state = await restored.ensure(h.workspace);
    assert.equal(state.analysis.state, 'cancelled'); assert.deepEqual(state.analysis.usage, { model: 'fixture-model', inputTokens: 77, outputTokens: 3 }); assert.equal(state.graphPath, graphPath); assert.equal(state.running, false);
  }
  assert.equal(await fs.readFile(graphPath, 'utf8'), html);
});

test('global metadata verifier issues also receive exactly one bounded repair', async t => {
  const h = await fixture(t); let verified = 0, repairs = 0;
  h.engine.verify = async args => args.mode === 'code' || ++verified > 1 ? { ok: true, issues: [] } : { ok: false, issues: [{ featureId: null, code: 'SOURCE_ANALYZER', path: '/source/analyzer', message: 'Analyzer must match' }], errorCount: 1, pendingCount: 0 };
  h.engine.ai.repair = async (state, result, _chosen, options) => { repairs++; assert.equal(options.issues[0].featureId, null); return { version: 1, root: h.root, buildId: result.buildId, sourceCommit: state.desiredCommit }; };
  await h.engine.analyze(h.state, selection, confirmation(h.state)); await h.settle(); assert.equal(verified, 2); assert.equal(repairs, 1); assert.equal(h.state.analysis.state, 'ready');
});


test('T65 explicit unchecked choice keeps a no-tree code baseline code-only', async t => {
  const h = await fixture(t); let selections = 0; const choose = () => { selections++; return selection; };
  const first = await h.engine.preview(h.state, choose); assert.equal(first.hasFeatureTree, false); assert.equal(first.willCallModel, true); assert.equal(first.featureMode, 'generate'); assert.equal(selections, 1);
  await h.seed(false); selections = 0; const again = await h.engine.preview(h.state, choose, false, false);
  assert.equal(again.hasFeatureTree, false); assert.equal(again.willCallModel, false); assert.equal(again.featureMode, 'reuse'); assert.ok(again.confirmation.codeBaseline); assert.equal(selections, 0);
  await h.engine.analyze(h.state, choose, again.confirmation); await h.settle();
  const status = h.engine.status(h.state); assert.equal(status.analysis.hasFeatureTree, false); assert.equal(status.analysis.willCallModel, false); assert.equal(status.analysis.state, 'ready'); assert.equal(selections, 0); assert.equal(h.events.includes('ai'), false);
});

test('T64 an intermediate ready code publication stays running until awaited feature work really finishes', async t => {
  const h = await fixture(t), entered = h.gate(), release = h.gate(); await h.seed(true);
  h.engine.verify = async args => args.mode === 'reuse' ? { ok: true, pendingCount: 1 } : { ok: true };
  h.engine.selectModel = async () => { entered.resolve(); await release.promise; return selection; };
  h.engine.ai.updatePending = async (_state, result) => ({ version: 1, root: h.root, buildId: result.buildId, sourceCommit: h.state.desiredCommit });
  await h.engine.savePreferences(h.state, { autoIncremental: true, autoUpdateFeatures: true, experimentalEngine: false }); await h.commit(); await h.engine.reconcile(h.state); await entered.promise;
  assert.equal(h.state.running, true); assert.equal(h.state.analysis.state, 'ready'); h.advance(2500);
  const running = h.engine.status(h.state); assert.equal(running.state, 'analyzing'); assert.equal(running.analysis.state, 'running'); assert.equal(running.analysis.finishedAt, null); assert.equal(running.analysis.elapsedMs, 2500);
  release.resolve(); await h.settle(); assert.equal(h.engine.status(h.state).analysis.state, 'ready');
});

for (const analyzed of [false,true]) for (const generateFeatures of [false,true]) test(`T65 no-tree analyzed=${analyzed} generate=${generateFeatures} follows explicit confirmed model choice`, async t => {
  const h=await fixture(t);if(analyzed)await h.seed(false);
  let selected=0;const choose=()=>{selected++;return selection;};
  const p=generateFeatures?await h.engine.preview(h.state,choose):await h.engine.preview(h.state,choose,false,false);
  assert.equal(p.hasFeatureTree,false);assert.equal(p.generateFeatures,generateFeatures);assert.equal(p.willCallModel,generateFeatures);assert.equal(selected,Number(generateFeatures));assert.equal(h.events.includes('ai'),false);
  await h.engine.analyze(h.state,choose,p.confirmation);await h.settle();
  assert.equal(h.events.filter(x=>x==='ai').length,Number(generateFeatures));assert.equal(h.engine.status(h.state).analysis.willCallModel,generateFeatures);assert.equal(h.state.analysis.state,'ready');
  if(generateFeatures){assert.ok(h.events.indexOf('render:code')<h.events.indexOf('ai'));assert.ok(h.events.includes('verify:draft'));}
  else assert.equal(selected,0);
});
for (const changed of [false,true]) test(`T65 accepted feature tree changed=${changed} retains zero-model reuse and no generation choice`, async t=>{
 const h=await fixture(t);await h.seed(true);if(changed){await h.commit();await h.engine.reconcile(h.state,{auto:false});}
 const absent=()=>{throw Error('must not select model');};const p=await h.engine.preview(h.state,absent,false,false);assert.equal(p.hasFeatureTree,true);assert.equal(p.willCallModel,false);assert.equal(p.generateFeatures,changed?false:undefined);
 await h.engine.analyze(h.state,absent,p.confirmation);await h.settle();assert.equal(h.events.includes('ai'),false);assert.equal(h.state.analysis.state,'ready');
});

test('T67 verified partial HTML survives cancellation and restores from persistent status without work',async t=>{
 const h=await fixture(t),published=h.gate(),release=h.gate();let pointer;
 h.engine.ai.draft=async(state,result,chosen,options)=>{
  await fs.writeFile(path.join(state.cache,result.buildId,'ai-features.json'),JSON.stringify({source:{indexCommit:state.desiredCommit},features:[{id:'f_aaaaaaaa'}]}));
  options.onProgress({mode:'grouped',total:2,completed:1,groups:[{id:'g_one',name:'One',status:'passed'},{id:'g_two',name:'Two',status:'calling'}],callsCompleted:1,callsEstimated:3,usage:{inputTokens:30}});
  const accepted={version:1,root:h.root,buildId:result.buildId,sourceCommit:state.desiredCommit};await options.onPartial({accepted});pointer=await fs.readFile(path.join(state.cache,'ai-last-good.json'),'utf8');published.resolve();await release.promise;return accepted;
 };
 const preview=await h.engine.preview(h.state,()=>selection);await h.engine.analyze(h.state,()=>selection,preview.confirmation);await published.promise;
 assert.equal(h.engine.status(h.state).analysis.state,'running');assert.equal(h.state.analysis.progress.partialPublications,1);assert.match(await fs.readFile(h.state.graphPath,'utf8'),/draft/);
 h.engine.cancel(h.state);release.resolve();await h.settle();assert.equal(h.state.analysis.state,'cancelled');assert.equal(await fs.readFile(path.join(h.state.cache,'ai-last-good.json'),'utf8'),pointer);
 let work=0;const reopened=new WorkspaceEngine({cacheRoot:h.cacheRoot,build:async()=>{work++;throw Error('must not run');}});await reopened.init();t.after(()=>reopened.dispose());const restored=await reopened.ensure(h.workspace);assert.equal(restored.analysis.progress.restored,true);assert.equal(restored.analysis.progress.groups[0].status,'passed');assert.equal(work,0);
});
test('T67 failed-only confirmation binds the prior run and reuses code while passing only failed group IDs',async t=>{
 const h=await fixture(t);await h.seed(true);h.state.analysis={runId:'previous',state:'ready',projectWarnings:[{code:'XML_SQL_NOT_PARSED',count:1,message:'SYNTHETIC_NOT_ALLOWED'}],progress:{runId:'previous',commit:h.state.desiredCommit,groupMode:'grouped',scale:{javaFiles:1},groups:[{id:'good',status:'passed'},{id:'failed',status:'failed'}]}};
 const identity={analyzerVersion:'fixture-retry',jarSha256:'a'.repeat(64)};h.engine.analyzerIdentity=async()=>identity;h.state.analyzerVersion=identity.analyzerVersion;
 const {assets}=await import('./code-assets-fixture.js');await assets(path.join(h.state.cache,h.state.buildId),h.root,h.state.desiredCommit,identity);
 const pointer=path.join(h.state.cache,'last-good.json'),saved=JSON.parse(await fs.readFile(pointer,'utf8'));await fs.writeFile(pointer,JSON.stringify({...saved,analyzerVersion:identity.analyzerVersion,analyzerIdentity:identity}));
 let actual;h.engine.ai.draft=async(state,result,_selection,options)=>{actual=options.onlyGroupIds;return{version:1,root:h.root,buildId:result.buildId,sourceCommit:state.desiredCommit};};
 const preview=await h.engine.preview(h.state,()=>selection,'retry');assert.equal(preview.retryFailed,true);assert.equal(preview.confirmation.retryOfRunId,'previous');await h.engine.analyze(h.state,()=>selection,preview.confirmation);await h.settle();assert.deepEqual(actual,['failed']);assert.equal(h.events.filter(v=>v==='parse').length,0);assert.equal(h.state.analysis.computation.path,'reused-verified-code');
 assert.equal(h.state.analysis.projectWarnings[0].code,'XML_SQL_NOT_PARSED');assert.doesNotMatch(JSON.stringify(h.state.analysis.projectWarnings),/SYNTHETIC_NOT_ALLOWED/);
 assert.deepEqual(h.engine.getRuns(h.state).runs[0].projectWarnings,h.state.analysis.projectWarnings);
});


for(const a of [false,true])for(const b of [false,true])test(`T70 migration ${a}/${b} is AND, persisted once, never analyzes`,async t=>{
 const h=await fixture(t);await h.seed(true);await h.engine.persist('preferences','preferences.json',{fixture:{version:2,autoIncremental:a,autoUpdateFeatures:b,experimentalEngine:false}});h.engine.dispose();await h.commit();
 let work=0;const next=new WorkspaceEngine({cacheRoot:h.cacheRoot,build:async()=>{work++;throw Error('migration must not analyze');}});t.after(()=>next.dispose());await next.init();const state=await next.ensure(h.workspace);await next.reconcile(state);await next.markOpened(state);
 assert.equal(next.getPreferences(state).autoIncrementalUpdate,a&&b);assert.equal(next.preferences.fixture.version,3);assert.equal(next.getMigrationNotice(state).autoIncrementalUpdate,a&&b);assert.equal(work,0);assert.equal(state.running,false);
 await next.savePreferences(state,{ackMigration:true});assert.equal(next.getMigrationNotice(state),null);assert.equal(next.preferences.fixture.migrationPending,false);
});

async function t70Pending(h,pending=1){
 let calls=0;h.engine.verify=async args=>args.mode==='reuse'?{ok:true,pendingCount:pending,pendingFeatures:pending?[{id:'f_aaaaaaaa',changedMethods:['java:A#one()']}]:[]}:{ok:true,pendingCount:0};
 h.engine.selectModel=async()=>selection;
 h.engine.ai.updatePending=async(state,result,chosen,options)=>{calls++;assert.equal(options.current(),true);assert.equal(state.analysis.codePublished,true);assert.equal(state.analysis.featurePendingCount,pending);h.events.push('update-pending');options.onUsage({inputTokens:5,outputTokens:3,totalTokens:8},[{state:'complete',usage:{inputTokens:5,outputTokens:3,totalTokens:8}}]);return{version:1,root:state.root,buildId:result.buildId,sourceCommit:state.desiredCommit};};
 h.engine.ai.draft=async()=>{throw Error('incremental must never regenerate the whole tree');};return()=>calls;
}
for(const automatic of [false,true])test(`T70 unified complete incremental pipeline automatic=${automatic}`,async t=>{
 const h=await fixture(t);await h.seed(true);const calls=await t70Pending(h);await h.engine.savePreferences(h.state,{autoIncrementalUpdate:automatic});await h.commit();await h.engine.reconcile(h.state);
 if(!automatic){assert.equal(h.state.running,false);assert.deepEqual(h.events,[]);const p=await h.engine.preview(h.state,selection);assert.equal(p.autoFeatureUpdate,true);assert.equal(p.willCallModel,true);assert.equal(p.featureMode,'reuse');assert.equal(p.incrementalPlan.changedJavaFiles,0);assert.equal(p.incrementalPlan.estimatedCalls,null);await h.engine.analyze(h.state,selection,p.confirmation);}
 await h.settle();assert.equal(calls(),1);assert.equal(h.state.analysis.state,'ready');assert.equal(h.state.analysis.automatic,automatic);assert.equal(h.state.analysis.featurePendingCount,0);assert.equal(h.state.analysis.usage.totalTokens,8);assert.equal(h.state.analysis.computation.path,'full');
});

test('T70 unchecked incremental confirms zero calls and keeps affected features pending',async t=>{
 const h=await fixture(t),old=await h.seed(true),calls=await t70Pending(h);await h.commit();const noModel=()=>{throw Error('unchecked must not resolve a model');};const p=await h.engine.preview(h.state,noModel,false,false);assert.equal(p.autoFeatureUpdate,false);assert.equal(p.incrementalPlan.estimatedCalls,0);await h.engine.analyze(h.state,noModel,p.confirmation);await h.settle();assert.equal(calls(),0);assert.equal(h.state.analysis.featurePendingCount,1);assert.equal(h.state.analysis.willCallModel,false);assert.equal(await fs.readFile(path.join(h.state.cache,'ai-last-good.json'),'utf8'),old.ai);
});

test('T70 no pending means zero model calls, even with automatic updates enabled',async t=>{
 const h=await fixture(t);await h.seed(true);const calls=await t70Pending(h,0);h.engine.selectModel=()=>{throw Error('no pending must not resolve model');};await h.engine.savePreferences(h.state,{autoIncrementalUpdate:true});await h.commit();await h.engine.reconcile(h.state);await h.settle();assert.equal(calls(),0);assert.equal(h.state.analysis.state,'ready');assert.equal(h.state.analysis.willCallModel,false);
});

test('T70 failed model preserves published code and pending markers without infinite retry',async t=>{
 const h=await fixture(t),old=await h.seed(true);await t70Pending(h);let calls=0;h.engine.ai.updatePending=async()=>{calls++;throw new Error('fixture provider failed');};await h.engine.savePreferences(h.state,{autoIncrementalUpdate:true});await h.commit();await h.engine.reconcile(h.state);await h.settle();assert.equal(calls,1);assert.equal(h.state.analysis.state,'failed');assert.equal(h.state.analysis.codePublished,true);assert.equal(h.state.analysis.featurePendingCount,1);assert.notEqual(h.state.graphPath,old.graphPath);assert.equal(await fs.readFile(path.join(h.state.cache,'ai-last-good.json'),'utf8'),old.ai);await h.engine.reconcile(h.state);await h.settle();assert.equal(calls,1);
});

test('T70 while running several new commits coalesce to the latest single queued task',async t=>{
 const h=await fixture(t);await h.seed(true);await t70Pending(h,0);await h.engine.savePreferences(h.state,{autoIncrementalUpdate:true});const entered=h.gate(),release=h.gate(),build=h.engine.build,commits=[];let active=0,max=0;
 h.engine.build=async args=>{commits.push(args.commit);max=Math.max(max,++active);try{if(commits.length===1){entered.resolve();await release.promise;}return await build(args);}finally{active--;}};
 const first=await h.commit();await h.engine.reconcile(h.state);await entered.promise;await h.commit();await h.engine.reconcile(h.state);const newest=await h.commit();await h.engine.reconcile(h.state);assert.equal(h.state.abort.signal.aborted,false);assert.equal(h.state.queuedCommit,newest);release.resolve();await h.settle();assert.deepEqual(commits,[first,newest]);assert.equal(max,1);assert.equal(h.state.analyzedCommit,newest);
});

test('T70 new workspace never auto-runs; no-tree incremental never generates a full tree',async t=>{
 const h=await fixture(t);await h.engine.savePreferences(h.state,{autoIncrementalUpdate:true});await h.commit();await h.engine.reconcile(h.state);assert.deepEqual(h.events,[]);await h.seed(false);await h.commit();await h.engine.reconcile(h.state);await h.settle();assert.equal(h.events.includes('ai'),false);assert.equal(h.state.analysis.willCallModel,false);
});


test('T70 automatic and checked manual executions publish the same graph and ordered operations',async t=>{
 const outcomes=[];for(const automatic of [false,true]){const h=await fixture(t);await h.seed(true);const calls=await t70Pending(h);await h.engine.savePreferences(h.state,{autoIncrementalUpdate:automatic});await h.commit();await h.engine.reconcile(h.state);if(!automatic){const p=await h.engine.preview(h.state,selection);await h.engine.analyze(h.state,selection,p.confirmation);}await h.settle();outcomes.push({html:await fs.readFile(h.state.graphPath,'utf8'),events:h.events,pending:h.state.analysis.featurePendingCount,calls:calls(),usage:h.state.analysis.usage});}assert.deepEqual(outcomes[0],outcomes[1]);
});

test('T70 migration acknowledgement and simultaneous preference save serialize without restoring notice',async t=>{
 const h=await fixture(t);await h.engine.persist('preferences','preferences.json',{fixture:{version:2,autoIncremental:true,autoUpdateFeatures:true}});const ack=h.engine.savePreferences(h.state,{ackMigration:true}),save=h.engine.savePreferences(h.state,{autoIncrementalUpdate:false});await Promise.all([ack,save]);assert.equal(h.engine.getMigrationNotice(h.state),null);assert.equal(h.engine.getPreferences(h.state).autoIncrementalUpdate,false);assert.deepEqual(h.events,[]);
});


test('T70 migration notice exposes only the two legacy booleans and current switch',async t=>{
 const h=await fixture(t);h.engine.preferences.fixture={version:3,autoIncrementalUpdate:true,migrationPending:true,migrationFrom:{autoIncremental:true,autoUpdateFeatures:true,unrelatedMetadata:'fixture-not-exported'}};assert.deepEqual(h.engine.getMigrationNotice(h.state),{autoIncremental:true,autoUpdateFeatures:true,autoIncrementalUpdate:true});
});


test('T70b preview separates own scope from descendants and never fabricates new-commit estimates',async t=>{
 const h=await fixture(t);await h.seed(true);h.state.analysis={state:'ready',featurePendingCount:3,featureSummary:{ownPending:1,descendantPending:2}};
 h.engine.ai.estimatePlan=async()=>({mode:'grouped-update',pendingFeatures:1,ownPending:1,estimatedCalls:1});const p=await h.engine.preview(h.state,selection);assert.equal(p.incrementalPlan.ownPendingFeatures,1);assert.equal(p.incrementalPlan.descendantPendingFeatures,2);assert.equal(p.incrementalPlan.estimatedCalls,1);assert.equal(p.incrementalPlan.pendingFeatures,1);assert.deepEqual(h.events,[]);
 const code=await h.engine.preview(h.state,()=>{throw Error('zero calls must not resolve model');},false,false);assert.equal(code.incrementalPlan.ownPendingFeatures,1);assert.equal(code.incrementalPlan.descendantPendingFeatures,2);assert.equal(code.incrementalPlan.estimatedCalls,0);
 await h.commit();const unknown=await h.engine.preview(h.state,selection);assert.equal(unknown.incrementalPlan.ownPendingFeatures,null);assert.equal(unknown.incrementalPlan.descendantPendingFeatures,null);assert.equal(unknown.incrementalPlan.estimatedCalls,null);assert.deepEqual(h.events,[]);
});

for (const legacy of [true,false]) test(`T96b preview without reuse: ${legacy?'0.1 >1 MiB':'projection rejected'}`, async t => {
  const h = await fixture(t), before = await h.seed(true), { state, engine } = h;
  state.publishedScale = {httpEndpoints:18,scheduledJobs:0};
  state.pendingProjection = {key:'stale'};
  if (legacy) await fs.writeFile(path.join(state.cache,state.buildId,'ai-input.json'), JSON.stringify({
    schemaVersion:'0.1',sourceCommit:state.analyzedCommit,index:{padding:'x'.repeat(1024*1024)} }));
  const ai = engine.ai = new AIFeatureService({cacheRoot:h.cacheRoot});
  let projections=0;
  ai.refreshProjection = async () => { projections++; throw Error('Legacy input rejected'); };
  const fetch = makeFetchHandler({workspaceRegistry:{get:()=>h.workspace}},engine,undefined,{ai,models:{effective:()=>selection}});
  await assert.rejects(engine.preview(state,selection),/TREE_VERIFY_FAILED/);
  for (const regenerate of [true]) {
    const response = await fetch(new Request('http://localhost/api/yuanwei?workspace=fixture&file=analysis-preview.json'+(regenerate?'&regenerate=1':'')));
    const plan = await response.json();
    assert.equal(response.status,200,JSON.stringify(plan));
    assert.equal(plan.hasFeatureTree,false); assert.equal(plan.willCallModel,regenerate);
    assert.equal(plan.featureMode,regenerate?'regenerate':'reuse');
    assert.equal(plan.incrementalPlan.estimatedCalls,regenerate?19:0);
    assert.equal(plan.confirmation.existingTree,undefined); assert.equal(plan.confirmation.projectionKey,undefined);
    const fresh = await engine.featurePlan(state,regenerate,plan.confirmation.generateFeatures,{refresh:true});
    assert.equal(fresh.featureMode,plan.featureMode); assert.equal(fresh.existingTree,undefined);
  }
  assert.equal(projections,legacy?0:3);
  await assert.rejects(engine.preview(state,selection,'update'),/请先完成增量分析/);
  assert.deepEqual(h.events,[]); await h.unchanged(before);
});

for (const featureMode of ['generate', 'regenerate', 'update']) test(`zero entries: ${featureMode}`, async t => {
  const h = await fixture(t), {engine, state, cacheRoot} = h;
  const previous = featureMode === 'generate' ? null : await h.seed(true);
  let calls = 0;
  const ai = engine.ai = new AIFeatureService({cacheRoot, llm: {stream() { calls++; throw Error('unexpected stream'); }}});
  ai.prepare = async () => ({inputs: {groupPlan: {mode:'grouped', entryCount:0, groupCount:0, groups:[]}}});
  engine.start(state, {manual:true, selection, plan:{featureMode, existingTree: previous ? {buildId:state.buildId} : undefined}});
  await h.settle();
  assert.equal(state.analysis.state,'failed');
  assert.equal(state.analysis.error.code,'NO_ENTRYPOINTS',state.analysis.error.message);
  assert.match(state.analysis.error.message,/source-rules\.json/);
  assert.equal(state.analysis.codePublished,true);
  assert.equal(state.analysis.repairAttempted,false);
  assert.equal(state.analysis.progress.model.callsEstimated,0);
  assert.equal(calls,0);
  assert.equal(JSON.parse(await fs.readFile(path.join(state.cache,'last-good.json'))).buildId,state.buildId);
  const pointer = path.join(state.cache,'ai-last-good.json');
  if (previous) assert.equal(await fs.readFile(pointer,'utf8'),previous.ai);
  else await assert.rejects(fs.stat(pointer),{code:'ENOENT'});
  state.publishedScale = {httpEndpoints:0,scheduledJobs:0};
  ai.planIdentity = async () => 'fixture';
  const estimate = await ai.estimatePlan(state,selection,'generate',{scaleOnly:true});
  assert.equal(estimate.estimatedCalls,0);
  assert.equal(estimate.diagnostic,'NO_ENTRYPOINTS');
});

for (const restored of [false,true]) test(`T125/T129 failed feature preparation retries pending work as incremental (restored=${restored})`,async t=>{
 const h=await fixture(t);await h.seed(true);const calls=await t70Pending(h);await h.commit();
 const update=h.engine.ai.updatePending;
 h.engine.ai.updatePending=async()=>{throw Error('prepare failed');};
 const start=await h.engine.preview(h.state,selection);
 await h.engine.analyze(h.state,selection,start.confirmation);await h.settle();
 assert.equal(h.state.analysis.state,'failed');assert.equal(h.state.analysis.codePublished,true);
 assert.equal(h.engine.getRuns(h.state).runs[0].outcome,'failed');
 if(restored)h.state.analysis={state:'ready',codePublished:true};
 h.engine.ai.refreshProjection=async()=>{throw Error('projection failed');};
 await assert.rejects(h.engine.preview(h.state,selection),/待更新功能核对失败/);
 h.engine.ai.refreshProjection=async state=>{state.pendingProjection={sourceBuildId:state.buildId,commit:state.analyzedCommit,summary:{total:18,verified:15,pending:3,ownPending:1,descendantPending:2}};};
 h.engine.ai.estimatePlan=async()=>({estimatedCalls:1});h.engine.ai.updatePending=update;
 const p=await h.engine.preview(h.state,selection);
 assert.equal(p.hasFeatureTree,true);assert.equal(p.willCallModel,true);assert.equal(p.incrementalPlan.estimatedCalls,1);
 assert.equal(h.engine.status(h.state).analysis.featureSummary.verified,15);
 await h.engine.analyze(h.state,selection,p.confirmation);await h.settle();
 assert.equal(calls(),1);assert.equal(h.state.analysis.state,'ready');
 assert.equal(h.engine.getRuns(h.state).runs.find(r=>r.runId===h.state.analysis.runId).kind,'incremental');
});

test('T129 explicit same-commit incremental intent survives confirmation', async t=>{
 const h=await fixture(t); await h.seed(true);
 const p=await h.engine.preview(h.state,selection,false,true,false,true);
 assert.equal(p.confirmation.incrementalIntent,true);
 await h.engine.analyze(h.state,selection,p.confirmation);await h.settle();
 assert.equal(h.engine.getRuns(h.state).runs.find(r=>r.runId===h.state.analysis.runId).kind,'incremental');
});
