import test from 'node:test';
import assert from 'node:assert/strict';
import * as fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { WorkspaceEngine, git } from '../core.js';
import { AIFeatureService } from '../ai-features.js';

function featureDraft(input) {
  const graph = input.index, kind = graph.nodeFields.indexOf('kind'), id = graph.nodeFields.indexOf('id');
  const row = graph.nodes.find(row => row[kind] === 'entrypoint');
  const node = Array.isArray(row[id]) ? graph.idPrefixes[row[id][0]] + row[id][1] : row[id];
  const evidence = input.bindingEvidence.find(item => item.node === node).evidence;
  const material = [{ text: '文档介绍事项列表。', evidence: [{ type: 'material', file: 'README.md', startLine: 2, endLine: 2 }] }];
  return { schemaVersion: '0.1', source: { indexCommit: input.sourceCommit, analyzer: graph.analyzer.version, draftedBy: 'ai', materials: ['README.md'] },
    features: [
      { id: 'f_root0001', parent: null, order: 0, title: '事项', summary: '事项列表', bindings: [], statements: material },
      { id: 'f_group001', parent: 'f_root0001', order: 0, title: '事项浏览', summary: '浏览事项', bindings: [], statements: material },
      { id: 'f_leaf0001', parent: 'f_group001', order: 0, title: '列出事项', summary: '提供事项列表方法', bindings: [{ role: 'entry', node }],
        statements: [...material, { text: '接口绑定到列表方法。', evidence: [{ type: 'code', ...evidence }] }] },
    ], unassigned: { entries: [] } };
}
async function fixture(t, transform = value => value, repairTransform = input => ({ features: input.badFeatures }), options = {}) {
  const base = await fs.realpath(os.tmpdir()), directory = await fs.mkdtemp(path.join(base, 'yuanwei-t58-real-')), root = path.join(directory, 'repo'), cacheRoot = path.join(directory, 'cache');
  await fs.mkdir(path.join(root, 'src/main/java'), { recursive: true }); await fs.writeFile(path.join(root, 'pom.xml'), '<project/>');
  const java = options.java ?? 'package example;\nimport org.springframework.web.bind.annotation.*;\n@RestController\nclass C {\n@GetMapping("/items")\npublic String list() { return "items"; }\n}\n';
  await fs.writeFile(path.join(root, 'src/main/java/C.java'), java); await fs.writeFile(path.join(root, 'README.md'), '# Fixture\nLists submitted items.\n');
  for (const [name, content] of Object.entries(options.files ?? {})) { const file = path.join(root, name); await fs.mkdir(path.dirname(file), { recursive: true }); await fs.writeFile(file, content); }
  await git(root, 'init', '-q'); await git(root, 'config', 'user.name', 'Fixture'); await git(root, 'config', 'user.email', 'fixture@localhost'); await git(root, 'add', '.'); await git(root, 'commit', '-qm', 'initial');
  const engine = new WorkspaceEngine({ cacheRoot }), phases = [], llm = { calls: 0, async *stream(request) {
    this.calls++; assert.equal(request.tools, undefined); assert.equal(request.provider, 'fixture'); assert.equal(request.reasoningEffort, 'high');
    const input = JSON.parse(request.messages[0].content[0].text); assert.equal(input.sourceCommit, state.desiredCommit);
    const value = options.operation&&input.operation&&!['update-feature','review-module','review-domain','review-parents'].includes(input.operation)?await options.operation(input):input.operation==='review-module'||input.operation==='review-domain'||input.operation==='review-parents'?{changed:false}:input.badFeatures ? await repairTransform(input, request) : await transform(featureDraft(input), request);
    yield { type: 'text-delta', text: JSON.stringify(value) }; yield { type: 'usage', usage: { inputTokens: 42, outputTokens: 24 } }; yield { type: 'finish', reason: { kind: 'stop' } };
  } };
  const ai = new AIFeatureService({ llm, cacheRoot }); engine.ai = ai;
  await engine.init(); const state = await engine.ensure({ id: 'real', title: 'Real fixture', path: root });
  for (const [key, name] of [['build', 'parse'], ['verify', 'verify'], ['render', 'render']]) { const operation = engine[key]; engine[key] = async (...args) => { const mode = args[0].mode; phases.push(mode ? `${name}:${mode}` : name); if(mode==='partial-update')assert.ok(['ai',name].includes(state.analysis.stage));else assert.equal(state.analysis.stage,mode==='code'?'parse':mode==='reuse'&&state.analysis.featureMode!=='reuse'&&state.analysis.willCallModel?'ai':name); return operation(...args); }; }
  const operation = ai.draft.bind(ai); ai.draft = async (...args) => { phases.push('ai'); assert.equal(state.analysis.stage, 'ai'); return operation(...args); };
  t.after(async () => {
    ai.dispose(); engine.dispose(); await state.task;
    const writable = async target => { const stat = await fs.lstat(target); if (stat.isSymbolicLink()) return; await fs.chmod(target, stat.isDirectory() ? 0o700 : 0o600); if (stat.isDirectory()) for (const name of await fs.readdir(target)) await writable(path.join(target, name)); };
    assert.equal(await fs.realpath(directory), directory); assert.equal(path.dirname(directory), base); await writable(directory); await fs.rm(directory, { recursive: true, force: true });
  });
  const selection = { provider: 'fixture', model: 'fixture-model', reasoningEffort: 'high' }; engine.selectModel=async()=>selection;
  return { engine, ai, state, root, java, llm, phases, launch: async (generateFeatures=true, forceFull=false) => engine.analyze(state, selection, (await engine.preview(state, selection,false,generateFeatures,forceFull)).confirmation),
    settle: async () => { while (state.running) await state.task; } };
}

test('real manual parse → mocked uniform model → verification/docs → render; automatic scoped refresh updates affected features and preserves immutable source baseline', { timeout: 120000 }, async t => {
  const h = await fixture(t); assert.equal(h.state.graphPath, null); assert.deepEqual(h.phases, []); assert.equal(h.llm.calls, 0);
  await h.launch(); await h.settle(); assert.equal(h.state.analysis.state, 'ready', JSON.stringify(h.state.analysis)); assert.deepEqual(h.phases, ['parse', 'verify:code', 'render:code', 'ai', 'verify:draft', 'render:draft']); assert.equal(h.llm.calls, 1);
  assert.deepEqual(h.state.analysis.usage, { model: 'fixture-model', inputTokens: 42, outputTokens: 24 }); assert.equal((await h.ai.status(h.state)).state, 'ready');
  const originalBuild = path.dirname(h.state.graphPath), accepted = await fs.readFile(path.join(h.state.cache, 'ai-last-good.json'), 'utf8'), lock = await fs.readFile(path.join(originalBuild, 'ai-doc-lock.json'), 'utf8'), features = await fs.readFile(path.join(originalBuild, 'ai-features.json'), 'utf8');
  assert.equal(JSON.parse(await fs.readFile(path.join(originalBuild, 'ai-feature-status.json'), 'utf8')).summary.pending, 0);
  assert.match(await fs.readFile(h.state.graphPath, 'utf8'), /事项/);
  await git(h.root, 'commit', '--allow-empty', '-qm', 'off-new-head'); await h.engine.reconcile(h.state); assert.equal(h.engine.status(h.state).stale, true); assert.equal(h.phases.length, 6); assert.equal(h.llm.calls, 1);
  await h.engine.savePreferences(h.state, { autoIncrementalUpdate: true }); assert.equal(h.phases.length, 6);
  await fs.writeFile(path.join(h.root, 'src/main/java/C.java'), h.java.replace('return "items";', 'return "changed" + System.nanoTime();')); await git(h.root, 'add', '.'); await git(h.root, 'commit', '-qm', 'opted-in-new-head');
  await h.engine.reconcile(h.state); await h.settle(); assert.equal(h.state.analysis.state, 'ready', JSON.stringify(h.state.analysis)); assert.equal(h.llm.calls, 3); assert.deepEqual(h.phases.slice(6), ['parse', 'verify:code', 'render:code', 'verify:reuse', 'render:reuse','ai','ai', 'verify:draft','render:draft']);
  assert.notEqual(await fs.readFile(path.join(h.state.cache, 'ai-last-good.json'), 'utf8'), accepted); assert.equal(await fs.readFile(path.join(originalBuild, 'ai-doc-lock.json'), 'utf8'), lock); assert.equal(await fs.readFile(path.join(originalBuild, 'ai-features.json'), 'utf8'), features);
  const refreshed = path.dirname(h.state.graphPath); assert.notEqual(refreshed, originalBuild);
  const status = JSON.parse(await fs.readFile(path.join(refreshed, 'ai-feature-status.json'), 'utf8')); assert.equal(status.summary.verified,3);assert.equal(status.summary.pending,0);
  assert.equal(h.state.analysis.featurePendingCount,0);
});

test('T61 actual analyzer marks only changed feature, targeted mocked update freezes sibling, comments refresh citations without pending', { timeout: 120000 }, async t => {
  let updateInput;
  const java = 'package example;\nimport org.springframework.web.bind.annotation.*;\n@RestController\nclass C {\n@GetMapping("/items")\npublic String list() { return "items"; }\n@GetMapping("/other")\npublic String other() { return "other"; }\n}\n';
  const transform = (draft, request) => {
    const input = JSON.parse(request.messages[0].content[0].text), graph = input.index, kind = graph.nodeFields.indexOf('kind'), id = graph.nodeFields.indexOf('id');
    const ids = graph.nodes.filter(row => row[kind] === 'entrypoint').map(row => Array.isArray(row[id]) ? graph.idPrefixes[row[id][0]] + row[id][1] : row[id]);
    const node = ids.find(value => value.endsWith(' /other')), evidence = input.bindingEvidence.find(value => value.node === node).evidence;
    draft.features.push({ id: 'f_leaf0002', parent: 'f_group001', order: 1, title: '其他事项', summary: '保留不变的其他功能说明', bindings: [{ role: 'entry', node }], statements: [{ text: '其他接口方法。', evidence: [{ type: 'code', ...evidence }] }] }); return draft;
  };
  const h = await fixture(t, transform, input => {
    updateInput = input; assert.deepEqual(input.badFeatures.map(value => value.id), ['f_leaf0001']);
    return { features: input.badFeatures.map(feature => ({ ...feature, summary: '已更新的事项说明', statements: [{ text: '当前列表实现。', evidence: [{ type: 'code', ...input.bindingEvidence.find(value => value.node === feature.bindings[0].node).evidence }] }] })) };
  }, { java });
  const commit = async source => { await fs.writeFile(path.join(h.root, 'src/main/java/C.java'), source); await git(h.root, 'add', '.'); await git(h.root, 'commit', '-qm', 'fixture change'); await h.engine.reconcile(h.state); };
  const report = async () => JSON.parse(await fs.readFile(path.join(path.dirname(h.state.graphPath), 'ai-feature-status.json'), 'utf8'));
  await h.launch(); await h.settle(); assert.equal(h.state.analysis.state, 'ready', JSON.stringify(h.state.analysis));
  const accepted = await fs.readFile(path.join(h.state.cache, 'ai-last-good.json'), 'utf8'), oldProse = JSON.parse(await fs.readFile(path.join(path.dirname(h.state.graphPath), 'ai-features.json'), 'utf8')).features.find(value => value.id === 'f_leaf0002');
  await commit(java.replace('return "items";', 'return "changed";')); await h.launch(false); await h.settle();
  assert.equal(h.llm.calls, 1); assert.equal((await report()).features.find(value => value.id === 'f_leaf0001').status, 'pending'); assert.equal((await report()).features.find(value => value.id === 'f_leaf0002').status, 'verified');
  assert.match(h.state.analysis.pendingFeatures.find(value => value.id === 'f_leaf0001').reasons.join(' '), /方法内容变化/);
  assert.equal(await fs.readFile(path.join(h.state.cache, 'ai-last-good.json'), 'utf8'), accepted);
  const selection = { provider: 'fixture', model: 'fixture-model', reasoningEffort: 'high' }, preview = await h.engine.preview(h.state, selection, 'update');
  assert.equal(preview.generationPlan?.mode,'grouped-update');assert.equal(preview.generationPlan.functionUpdateCalls,1);assert.equal(preview.generationPlan.groupCount,2);assert.equal(preview.generationPlan.pendingFeatures,1);assert.ok(preview.generationPlan.estimatedInputTokens>0);
  await h.engine.analyze(h.state, selection, preview.confirmation); await h.settle(); assert.equal(h.state.analysis.state, 'ready', JSON.stringify(h.state.analysis)); assert.equal(h.llm.calls, 3); assert.ok(updateInput);
  const newProse = JSON.parse(await fs.readFile(path.join(path.dirname(h.state.graphPath), 'ai-features.json'), 'utf8')).features.find(value => value.id === 'f_leaf0002'); assert.deepEqual(newProse, oldProse);
  await commit('// comment only\n\n' + java.replace('return "items";', 'return "changed";')); await h.launch(); await h.settle();
  assert.equal(h.state.analysis.state, 'ready', JSON.stringify(h.state.analysis)); assert.equal(h.llm.calls, 3); assert.equal((await report()).summary.pending, 0); assert.equal((await report()).summary.verified, 4);
  const projection = JSON.parse(await fs.readFile(path.join(path.dirname(h.state.graphPath), 'feature-projection.json'), 'utf8')); assert.ok(projection.features.find(value => value.id === 'f_leaf0002').statements[0].evidence[0].startLine > oldProse.statements[0].evidence[0].startLine);
});

test('real schema rejection gets one targeted repair, then keeps deterministic graph and specific issues', { timeout: 120000 }, async t => {
  const h = await fixture(t, value => ({ ...value, features: value.features.slice(0, 1) })); await h.launch(); await h.settle();
  assert.equal(h.state.analysis.state, 'failed', JSON.stringify(h.state.analysis)); assert.equal(h.state.analysis.error.stage, 'verify'); assert.equal(h.state.analysis.codePublished, true); assert.ok(h.state.graphPath); assert.equal(h.state.analysis.repairAttempted, true); assert.equal(h.llm.calls, 2);
  assert.ok(h.state.analysis.issues.length > 0); assert.deepEqual(h.state.analysis.usage, { model: 'fixture-model', inputTokens: 84, outputTokens: 48 });
  const saved = JSON.parse(await fs.readFile(path.join(h.state.cache, 'last-good.json'), 'utf8')); assert.equal(saved.buildId, h.state.buildId); assert.equal(saved.analysis.state, 'failed');
  await assert.rejects(fs.access(path.join(h.state.cache, 'ai-last-good.json'))); await h.engine.reconcile(h.state); assert.equal(h.llm.calls, 2);
});

test('T61 experimental adapter runs only after explicit opt-in and honestly reports its cold full fallback', { timeout: 120000 }, async t => {
  const h = await fixture(t, value => value, input => ({ features: input.badFeatures }), { files: { 'src/main/resources/private.yml': 'SYNTHETIC_MUST_NOT_EXPORT: fixture-only\n' } }); await h.engine.savePreferences(h.state, { autoIncremental: false, autoUpdateFeatures: false, experimentalEngine: true });
  await h.launch(); await h.settle(); assert.equal(h.state.analysis.state, 'ready', JSON.stringify(h.state.analysis)); assert.equal(h.llm.calls, 1);
  assert.equal(h.state.analysis.computation.path, 'experimental-shadow'); assert.equal(h.state.analysis.computation.engineMode, 'full'); assert.equal(h.state.analysis.computation.reason, 'no-baseline');
  // Same-commit default correctly reuses code; explicitly force a parse to exercise the opted-in adapter.
  await h.launch(true, true); await h.settle(); assert.equal(h.state.analysis.state, 'ready', JSON.stringify(h.state.analysis)); assert.equal(h.llm.calls, 1);
  assert.equal(h.state.analysis.forceFull, true); assert.equal(h.state.analysis.codeReused, false);
  assert.equal(h.state.analysis.computation.path, 'experimental-shadow');
  assert.equal(h.state.analysis.computation.reason, 'small-project-full'); assert.equal(h.state.analysis.computation.shadow.checked, false);
  await assert.rejects(fs.access(path.join(path.dirname(h.state.graphPath), 'snapshot/src/main/resources/private.yml')));
  const proof = JSON.parse(await fs.readFile(path.join(path.dirname(h.state.graphPath), 'snapshot-source.json'), 'utf8')); assert.equal(proof.root, h.root); assert.equal(proof.commit, h.state.desiredCommit);
  const javaFile = path.join(h.root, 'src/main/java/C.java'), before = await fs.readFile(javaFile, 'utf8'); assert.ok(before.includes('return "items"'));
  await fs.writeFile(javaFile, before.replace('return "items"', 'return "changed"')); await git(h.root, 'add', '.'); await git(h.root, 'commit', '-qm', 'changed synthetic method body'); await h.engine.reconcile(h.state);
  await h.launch(false); await h.settle(); assert.equal(h.state.analysis.state, 'ready', JSON.stringify(h.state.analysis)); assert.equal(h.llm.calls, 1); assert.ok(h.state.analysis.featurePendingCount > 0);
  const changedProof = JSON.parse(await fs.readFile(path.join(path.dirname(h.state.graphPath), 'snapshot-source.json'), 'utf8')); assert.equal(changedProof.commit, h.state.desiredCommit); assert.notEqual(changedProof.commit, proof.commit);
});

test('real unchanged-commit manual reuse verifies and publishes a new immutable graph with zero model calls', { timeout: 120000 }, async t => {
  const h = await fixture(t); await h.launch(); await h.settle(); const priorBuild = h.state.buildId, priorView = h.state.graphPath, oldHTML = await fs.readFile(priorView, 'utf8');
  await h.launch(); await h.settle(); assert.equal(h.llm.calls, 1); assert.equal(h.state.analysis.state, 'ready', JSON.stringify(h.state.analysis)); assert.equal(h.state.analysis.featureMode, 'reuse');
  assert.notEqual(h.state.buildId, priorBuild); assert.equal(await fs.readFile(priorView, 'utf8'), oldHTML); assert.deepEqual(h.phases.slice(6), ['verify:code', 'render:code', 'verify:reuse', 'render:reuse']);
  assert.equal(h.phases.filter(phase => phase === 'parse').length, 1, 'unchanged commit never starts a second parser');
  assert.equal(h.state.analysis.codeReused, true); assert.equal(h.state.analysis.computation.reason, 'same-commit-current-code');
  const report = JSON.parse(await fs.readFile(path.join(path.dirname(h.state.graphPath), 'ai-feature-status.json'), 'utf8')); assert.equal(report.summary.verified, 3); assert.equal(report.summary.pending, 0);
});

for (const kind of ['feature', 'source']) test(`real verifier accepts one scoped ${kind} repair and retains both streams usage`, { timeout: 120000 }, async t => {
  const h = await fixture(t, value => kind === 'source' ? { ...value, source: { ...value.source, analyzer: 'wrong' } } : { ...value, features: value.features.map(feature => feature.bindings.length ? { ...feature, statements: feature.statements.filter(statement => statement.evidence.every(anchor => anchor.type !== 'code')) } : feature) }, input => {
    assert.equal(input.index, undefined); assert.equal(input.features, undefined);
    return kind === 'source' ? { source: { analyzer: input.allowedMetadata.expectedSource.analyzer } } : { features: input.badFeatures.map(feature => feature.bindings.length ? { ...feature, statements: [...feature.statements, { text: '接口结构', evidence: [{ type: 'code', ...input.bindingEvidence.find(item => item.node === feature.bindings[0].node).evidence }] }] } : feature) };
  });
  await h.launch(); await h.settle(); assert.equal(h.state.analysis.state, 'ready', JSON.stringify(h.state.analysis)); assert.equal(h.llm.calls, 2); assert.equal(h.state.analysis.repairAttempted, true); assert.deepEqual(h.state.analysis.issues, []);
  assert.deepEqual(h.state.analysis.usage, { model: 'fixture-model', inputTokens: 84, outputTokens: 48 }); assert.deepEqual(h.state.analysis.usageCalls.map(call => call.verification), ['failed', 'passed']);
});

test('real draft passes AbortSignal to stream; cancelling late mocked output cannot publish', { timeout: 120000 }, async t => {
  let entered, release, request;
  const began = new Promise(resolve => { entered = resolve; }), gate = new Promise(resolve => { release = resolve; });
  const h = await fixture(t, async (value, options) => { request = options; entered(); await gate; return value; });
  t.after(() => release()); await h.launch(); await began;
  const cancelling = h.engine.cancel(h.state); assert.equal(request.signal.aborted, true); release(); await cancelling; await h.settle();
  assert.equal(h.state.analysis.state, 'cancelled'); assert.ok(h.state.graphPath); assert.equal(h.state.analysis.codePublished, true); assert.equal(h.llm.calls, 1); assert.deepEqual(h.phases, ['parse', 'verify:code', 'render:code', 'ai']);
  assert.equal(JSON.parse(await fs.readFile(path.join(h.state.cache, 'last-good.json'), 'utf8')).buildId, h.state.buildId); await assert.rejects(fs.access(path.join(h.state.cache, 'ai-last-good.json')));
});

test('T65 real parser/code-only baseline then checked generation and accepted reuse make 0, 1, 0 mocked model calls', {timeout:120000},async t=>{
 const h=await fixture(t), absent=()=>{throw Error('unchecked must not resolve a model');};
 const only=await h.engine.preview(h.state,absent,false,false);await h.engine.analyze(h.state,absent,only.confirmation);await h.settle();assert.equal(h.state.analysis.state,'ready',JSON.stringify(h.state.analysis));assert.equal(h.llm.calls,0);assert.equal((await h.engine.featurePlan(h.state)).hasFeatureTree,false);
 await h.launch();await h.settle();assert.equal(h.state.analysis.state,'ready',JSON.stringify(h.state.analysis));assert.equal(h.llm.calls,1);assert.equal((await h.engine.featurePlan(h.state)).hasFeatureTree,true);
 const reuse=await h.engine.preview(h.state,absent);assert.equal(reuse.willCallModel,false);assert.equal(Object.hasOwn(reuse,'generateFeatures'),false);await h.engine.analyze(h.state,absent,reuse.confirmation);await h.settle();assert.equal(h.state.analysis.state,'ready',JSON.stringify(h.state.analysis));assert.equal(h.llm.calls,1);
});


test('T73b actual parser assigns new Controller entry then explicitly deletes its entry-empty feature; unrelated prose frozen', {timeout:180000},async t=>{
 const java='package example;\nimport org.springframework.web.bind.annotation.*;\n@RestController class C {\n@GetMapping("/items") public String list(){return "items";}\n@GetMapping("/other") public String other(){return "other";}\n}\n';
 const initial=(draft,request)=>{const input=JSON.parse(request.messages[0].content[0].text),graph=input.index,k=graph.nodeFields.indexOf('kind'),i=graph.nodeFields.indexOf('id'),ids=graph.nodes.filter(r=>r[k]==='entrypoint').map(r=>Array.isArray(r[i])?graph.idPrefixes[r[i][0]]+r[i][1]:r[i]);const entry=ids.find(id=>id.endsWith(' /other')),ev=input.bindingEvidence.find(a=>a.node===entry).evidence;draft.features[2].bindings=[{node:ids.find(id=>id.endsWith(' /items')),role:'entry'}];draft.features[2].statements=[{text:'items endpoint',evidence:[{type:'code',...input.bindingEvidence.find(a=>a.node===draft.features[2].bindings[0].node).evidence}]}];draft.features.push({id:'f_leaf0002',parent:'f_group001',order:1,title:'unrelated',summary:'frozen unrelated prose',bindings:[{node:entry,role:'entry'}],statements:[{text:'other endpoint',evidence:[{type:'code',...ev}]}]});return draft;};
 const operations=[];const h=await fixture(t,initial,input=>({features:input.badFeatures.map(f=>({...f,bindings:f.bindings.filter(b=>input.scopeGraph.nodes.some(n=>n.id===b.node)),statements:[{text:'surviving entry',evidence:[{type:'code',...input.bindingEvidence.find(a=>f.bindings.some(b=>b.node===a.node)).evidence}]}]}))}),{java,operation:input=>{operations.push(input.operation);if(input.operation==='assign-entry')return{assignTo:'f_leaf0001'};if(input.operation==='delete-feature')return{delete:true};throw Error('Unexpected scope '+input.operation);}});
 const commit=async source=>{await fs.writeFile(path.join(h.root,'src/main/java/C.java'),source);await git(h.root,'add','.');await git(h.root,'commit','-qm','new scoped fixture revision');await h.engine.reconcile(h.state);await h.launch();await h.settle();assert.equal(h.state.analysis.state,'ready',JSON.stringify(h.state.analysis));assert.equal(h.state.analysis.featurePendingCount,0,JSON.stringify(h.state.analysis));return JSON.parse(await fs.readFile(path.join(path.dirname(h.state.graphPath),'ai-features.json')));};
 await h.launch();await h.settle();assert.equal(h.state.analysis.state,'ready',JSON.stringify(h.state.analysis));
 const next=java.replace('\n}\n','\n@GetMapping("/new") public String added(){return "added";}\n}\n');const assigned=await commit(next);assert.ok(assigned.features.find(f=>f.id==='f_leaf0001').bindings.some(b=>b.node.endsWith(' /new')));assert.ok(operations.includes('assign-entry'));assert.equal(assigned.features.find(f=>f.id==='f_leaf0002').summary,'frozen unrelated prose');
 const removed=await commit(next.replace('@GetMapping("/items") public String list(){return "items";}',''));assert.equal(removed.features.find(f=>f.id==='f_leaf0001').bindings.length,1);
 const deleted=await commit(java.replace('@GetMapping("/items") public String list(){return "items";}',''));assert.equal(deleted.features.some(f=>f.id==='f_leaf0001'),false);assert.ok(operations.includes('delete-feature'));assert.equal(deleted.features.find(f=>f.id==='f_leaf0002').summary,'frozen unrelated prose');
});
