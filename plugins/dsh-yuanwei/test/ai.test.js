import {tmpdir as releaseTmpdir} from 'node:os';import {realpathSync as releaseRealpath} from 'node:fs';
import test from 'node:test';
import assert from 'node:assert/strict';
import * as fs from 'node:fs/promises';
import fsPromises from 'node:fs/promises';
import { syncBuiltinESMExports } from 'node:module';
import os from 'node:os';
import path from 'node:path';
import { AIFeatureService, parseFeatureResponse } from '../ai-features.js';
import { git, run, buildGraph } from '../core.js';
import { stageGraphPointer, publishedAnalysis } from '../published-pointer.js';

async function fixture(t, { real = false } = {}) {
  const base = path.join(releaseRealpath(releaseTmpdir()), 'traqen-ai-tests'); await fs.mkdir(base, { recursive: true });
  const directory = await fs.realpath(await fs.mkdtemp(path.join(base, 'case-')));
  // Resolve Windows 8.3 aliases without weakening the analyzer's no-link guard.
  // All cleanup targets are exact mkdtemp children, not a user-supplied path.
  t.after(async () => {
    assert.equal(path.dirname(directory), await fs.realpath(base));
    const writable = async p => { const stat = await fs.lstat(p); if (stat.isSymbolicLink()) return; await fs.chmod(p, stat.isDirectory() ? 0o700 : 0o600); if (stat.isDirectory()) for (const name of await fs.readdir(p)) await writable(path.join(p, name)); };
    await writable(directory); await fs.rm(directory, { recursive: true, force: true });
  });
  const root = path.join(directory, 'repo'), cacheRoot = path.join(directory, 'cache'), cache = path.join(cacheRoot, 'workspace');
  await fs.mkdir(path.join(root, 'src/main/java'), { recursive: true }); await fs.mkdir(cache, { recursive: true });
  await git(root, 'init', '-q'); await git(root, 'config', 'user.name', 'AI Fixture'); await git(root, 'config', 'user.email', 'fixture@localhost');
  await fs.writeFile(path.join(root, 'pom.xml'), '<project/>');
  await fs.writeFile(path.join(root, 'src/main/java/C.java'), 'package example;\nimport org.springframework.web.bind.annotation.*;\n@RestController\nclass C {\n@GetMapping("/items")\npublic String list() { return "SYNTHETIC_JAVA_SECRET"; }\n}\n');
  await fs.writeFile(path.join(root, 'README.md'), '# Fixture\nLists submitted items.\napi_key=SYNTHETIC_DOC_SECRET\n```yaml\npassword: SYNTHETIC_FENCE_SECRET\n```\n');
  await fs.mkdir(path.join(root, 'docs')); await fs.writeFile(path.join(root, 'docs/guide.adoc'), '= Guide\nSubmitted items are listed.\n');
  await fs.writeFile(path.join(root, 'application.yml'), 'password: SYNTHETIC_CONFIG_SECRET');
  await fs.symlink('../application.yml', path.join(root, 'docs/link.md'));
  if (real) {
    await fs.mkdir(path.join(root, 'src/test/java'), { recursive: true });
    await fs.writeFile(path.join(root, 'src/test/java/CTests.java'), 'package example;\nclass CTests {\n@org.junit.jupiter.api.Test\npublic void listIsCallable() { helper(); }\npublic String helper() { return new C().list(); }\n}\n');
  }
  await git(root, 'add', '.'); await git(root, 'commit', '-qm', 'fixture'); const commit = await git(root, 'rev-parse', 'HEAD');
  const built = real ? await buildGraph({ root, commit, cache }) : { buildId: 'build-initial', graphPath: path.join(cache, 'build-initial/view.html') };
  const build = path.join(cache, built.buildId);
  if (!real) {
    await fs.mkdir(path.join(build, 'snapshot'), { recursive: true }); await fs.writeFile(path.join(build, 'snapshot/C.java'), 'class C {}');
    await fs.writeFile(path.join(build, 'index.json'), '{}'); await fs.writeFile(built.graphPath, 'OLD_GOOD_GRAPH');
    // This runner mocks prepare; transport fixtures still carry every required asset.
    for (const name of ['snapshot-source.json','fingerprints.json','file-facts.json','fingerprints-manifest.json']) await fs.writeFile(path.join(build,name), '{}');
  }
  const state = { workspaceId: 'workspace', root, cache, ...built, analyzedCommit: commit, desiredCommit: commit, state: 'current', revision: 1, running: false };
  await fs.writeFile(path.join(cache, 'last-good.json'), JSON.stringify({ root, buildId: state.buildId, analyzedCommit: commit }));
  let calls = 0;
  const runner = async (command, args) => {
    if (real) return run(command, args);
    const flag = name => args[args.indexOf('--' + name) + 1];
    if (args[1] === 'prepare') {
      const input = { sourceCommit: commit, inputDigest: 'fixture-digest', index: { analyzer: { version: '0.11.1' }, nodes: [] }, documents: {} };
      input.modelInput = { sourceCommit: commit, index: input.index, documents: {} };
      await fs.writeFile(flag('input'), JSON.stringify(input));
      return Buffer.from(JSON.stringify({ files: 1, documentFiles: [], sourceBytes: 100, sourceCommit: commit, inputDigest: input.inputDigest }));
    }
    calls++; await fs.writeFile(flag('out'), 'VERIFIED_AI_GRAPH');
    return Buffer.from(JSON.stringify({ features: { total: 1, verified: 1, pending: 0 } }));
  };
  return { directory, root, cacheRoot, cache, build, state, commit, runner, renderCalls: () => calls };
}
function decodeViewerPayload(html) {
  const match = html.match(/<script[^>]+id="traqen-data"[^>]*>([\s\S]*?)<\/script>/); assert.ok(match, 'generated viewer has an embedded payload');
  const packed = JSON.parse(match[1]); let payload = packed;
  if (['traqen-string-pool-v1', 'traqen-string-pool-v2'].includes(packed.format)) {
    const radix = packed.format === 'traqen-string-pool-v2' ? 36 : 10, pool = packed.strings;
    const decode = value => typeof value === 'string' ? pool[parseInt(value, radix)] : Array.isArray(value) ? value.map(decode)
      : value && typeof value === 'object' ? Object.fromEntries(Object.entries(value).map(([key, part]) => [pool[parseInt(key, radix)], decode(part)])) : value;
    payload = decode(packed.data);
  }
  return payload;
}
async function projectPaths(graphPath) { return decodeViewerPayload(await fs.readFile(graphPath, 'utf8')).topBar?.projectPaths; }
test('tiny compact-v2 viewer payload preserves categories and project paths after decoding', () => {
  const packed = { format: 'traqen-string-pool-v2', strings: [...Array.from({ length: 36 }, (_, i) => `unused-${i}`), 'categories', 'CODE_EVIDENCE', 'topBar', 'projectPaths', 'sourceRoot', 'cacheRoot', '/tiny/source', '/tiny/cache'],
    data: { '10': ['11'], '12': { '13': { '14': '16', '15': '17' } } } };
  const payload = decodeViewerPayload(`<script id="traqen-data" type="application/json">${JSON.stringify(packed)}</script>`);
  assert.deepEqual(payload.categories, ['CODE_EVIDENCE']);
  assert.deepEqual(payload.topBar.projectPaths, { sourceRoot: '/tiny/source', cacheRoot: '/tiny/cache' });
});
const selection = { provider: 'fixture', model: 'fixture-model' };
function draft(commit, index = { analyzer: { version: '0.11.1' }, nodes: [] }) {
  const entry = index.nodes.find(n => n.kind === 'entrypoint');
  const method = index.nodes.find(n => n.kind === 'symbol' && n.symbolKind === 'method');
  const binding = entry ? { node: entry.id, role: 'entry' } : method ? { node: method.id, role: 'method' } : null;
  const statements = index.nodes.length ? [{ text: '说明文档提及事项列表。', evidence: [{ type: 'material', file: 'README.md', startLine: 2, endLine: 2 }] }] : [];
  const code = Array.isArray(method?.evidence) ? { file: index.files[method.evidence[0]], startLine: method.evidence[1], endLine: method.evidence[2] } : method?.evidence;
  const leafStatements = code ? [...statements, { text: '实现代码提供事项列表方法。', evidence: [{ type: 'code', ...code }] }] : statements;
  return { schemaVersion: '0.1', source: { indexCommit: commit, analyzer: index.analyzer.version, draftedBy: 'ai', materials: index.nodes.length ? ['README.md'] : [] },
    features: [
      { id: 'f_root0001', parent: null, order: 0, title: '事项', summary: '事项处理草稿', bindings: [], statements },
      { id: 'f_group001', parent: 'f_root0001', order: 0, title: '事项浏览', summary: '浏览事项草稿', bindings: [], statements },
      { id: 'f_leaf0001', parent: 'f_group001', order: 0, title: '列出事项', summary: '列出已提交事项', bindings: binding ? [binding] : [], statements: leafStatements },
    ], unassigned: { entries: index.nodes.filter(n => n.kind === 'entrypoint' && n.id !== entry?.id).map(n => n.id) } };
}
function llmFor(f, transform = value => value) {
  let calls = 0, options;
  return { get calls() { return calls; }, get options() { return options; }, async *stream(request) {
    calls++; options = request;
    const input = JSON.parse(request.messages[0].content[0].text);
    const index = input.index.encoding === 'yuanwei-columnar-v1' ? { ...input.index, nodes: input.index.nodes.map(row => Object.fromEntries(input.index.nodeFields.map((field, i) => [field, field === 'id' && Array.isArray(row[i]) ? input.index.idPrefixes[row[i][0]] + row[i][1] : row[i]]))) } : input.index;
    const value = transform(draft(f.commit, index));
    yield { type: 'text-delta', index: 0, text: typeof value === 'string' ? value : JSON.stringify(value) };
    yield { type: 'usage', usage: { inputTokens: 100, outputTokens: 100, secret: 'NEVER_EXPORT_USAGE' } };
    yield { type: 'finish', reason: { kind: 'stop' } };
  } };
}

test('strict whole JSON parsing never extracts arbitrary prose/object or accepts arrays', () => {
  assert.deepEqual(parseFeatureResponse('```json\n{"x":1}\n```'), { x: 1 });
  for (const raw of ['prefix {"x":1}', '[]', '{"broken":', 'null']) assert.throws(() => parseFeatureResponse(raw));
});
test('status/estimate never stream; default Sol and unpriced models are ready without budget fields', async t => {
  const f = await fixture(t), llm = llmFor(f), ai = new AIFeatureService({ ...f, llm });
  assert.equal((await ai.status(f.state)).state, 'idle');
  for (const chosen of [selection, { provider: 'openai-codex', model: 'gpt-6.1-sol', reasoningEffort: 'xhigh' }]) {
    const estimate = await ai.estimate(f.state, chosen);
    assert.equal(estimate.ready, true); assert.equal(estimate.provider, chosen.provider); assert.equal(estimate.sourceCommit, f.commit);
    assert.doesNotMatch(JSON.stringify(estimate), /budget|price|cost|withinBudget|Cny|OutputTokens/i);
  }
  assert.equal(llm.calls, 0);
  await assert.rejects(fs.access(path.join(f.cacheRoot, 'ai-budget.json')));
  await ai.generate(f.state, { provider: 'openai-codex', model: 'gpt-6.1-sol', reasoningEffort: 'xhigh' });
  assert.equal(llm.calls, 1); assert.equal(llm.options.maxTokens, undefined);
  assert.equal(llm.options.reasoningEffort, 'xhigh'); assert.equal(llm.options.tools, undefined);
  assert.equal((await ai.status(f.state)).usage.secret, undefined);
  const status = await ai.status(f.state); assert.ok(status.runId); assert.ok(status.startedAt); assert.equal((await ai.status(f.state)).runId, status.runId);
  const data = JSON.parse(await fs.readFile(path.join(path.dirname(f.state.graphPath), 'ai-features.json'), 'utf8'));
  assert.doesNotMatch(JSON.stringify(data.generation), /budget|price|cost|Cny/i);
});
test('T95 standalone publication carries build details to new build', async t => {
  const f = await fixture(t), file = path.join(f.cache, 'last-good.json');
  const analysis = {runId:'code', state:'ready', unassignedEntries:['GET /one'], usageCalls:[{state:'complete'}]};
  const old = await stageGraphPointer(f.cache, {...JSON.parse(await fs.readFile(file)), analysis});
  await fs.writeFile(file, JSON.stringify(old));
  const ai = new AIFeatureService({...f, llm:llmFor(f)});
  await ai.generate(f.state, selection);
  const saved = JSON.parse(await fs.readFile(file));
  assert.notEqual(saved.buildId, old.buildId);
  assert.equal(saved.analysis.unassignedEntries, undefined);
  assert.deepEqual(await publishedAnalysis(f.cache, saved), analysis);
  assert.deepEqual(saved.ai, JSON.parse(await fs.readFile(path.join(f.cache,'ai-last-good.json'))));
  assert.equal((await new AIFeatureService(f).status(f.state)).model, selection.model);
});
test('missing LLM service and non-current source reject without changing old graph', async t => {
  const f = await fixture(t), ai = new AIFeatureService({ ...f });
  await assert.rejects(ai.estimate(f.state, selection), /LLM/);
  await assert.rejects(ai.generate(f.state, selection), /LLM/);
  assert.equal(await fs.readFile(f.state.graphPath, 'utf8'), 'OLD_GOOD_GRAPH');
  f.state.state = 'running';
  await assert.rejects(ai.generate(f.state, selection), /源码分析/);
});
test('malformed/error model response preserves old graph and usage; no automatic retry', async t => {
  const f = await fixture(t), llm = llmFor(f, () => 'malformed SYNTHETIC_MODEL_SECRET');
  const ai = new AIFeatureService({ ...f, llm }), old = f.state.graphPath;
  await assert.rejects(ai.generate(f.state, selection), /完整 JSON/);
  assert.equal(llm.calls, 1); assert.equal(f.state.graphPath, old); assert.equal(await fs.readFile(old, 'utf8'), 'OLD_GOOD_GRAPH');
  assert.equal((await ai.status(f.state)).usage.inputTokens, 100); assert.doesNotMatch((await ai.status(f.state)).reason, /SYNTHETIC_MODEL_SECRET/);
});
test('concurrent explicit calls do not duplicate stream; cancel/dispose prevent graph publication', async t => {
  const f = await fixture(t); let started, release;
  const began = new Promise(resolve => { started = resolve; });
  const llm = { calls: 0, async *stream() { this.calls++; started(); await new Promise(resolve => { release = resolve; }); yield { type: 'finish', reason: { kind: 'aborted' } }; } };
  const ai = new AIFeatureService({ ...f, llm }), old = f.state.graphPath;
  const pending = ai.generate(f.state, selection); await began;
  await assert.rejects(ai.generate(f.state, selection), /正在生成/);
  ai.cancel(f.state); release(); await assert.rejects(pending); assert.equal(f.state.graphPath, old); assert.equal(llm.calls, 1);
  ai.dispose(); await assert.rejects(ai.generate(f.state, selection), /已卸载/);
});
test('corrupt historical ledger is inert, untouched and never blocks model requests', async t => {
  const f = await fixture(t), llm = llmFor(f), ai = new AIFeatureService({ ...f, llm });
  const target = path.join(f.cacheRoot, 'ai-budget.json');
  await fs.writeFile(target, '{broken');
  const before = await fs.stat(target);
  // Filesystem atime is not a reliable read oracle on macOS (indexers may touch
  // new fixture files). Intercept both actual service read paths instead.
  const readSpy = t.mock.method(fsPromises, 'readFile'), openSpy = t.mock.method(fsPromises, 'open');
  syncBuiltinESMExports();
  try {
    assert.equal((await ai.estimate(f.state, selection)).ready, true);
    await ai.status(f.state); await ai.generate(f.state, selection);
    for (const spy of [readSpy, openSpy]) assert.ok(!spy.mock.calls.some(call => String(call.arguments[0]) === target), 'service must not even open/read historical ledger');
  } finally { readSpy.mock.restore(); openSpy.mock.restore(); syncBuiltinESMExports(); }
  const after = await fs.stat(target);
  assert.equal(llm.calls, 1); assert.equal(await fs.readFile(target, 'utf8'), '{broken');
  assert.equal(after.mtimeMs, before.mtimeMs);
});
test('real committed input allowlist and generic verifier render arbitrary-project features/docbinding', { timeout: 180000 }, async t => {
  const f = await fixture(t, { real: true });
  t.diagnostic('real fixture: code ready');
  const expectedPaths = { sourceRoot: await fs.realpath(f.root), cacheRoot: await fs.realpath(f.cache) };
  assert.deepEqual(await projectPaths(f.state.graphPath), expectedPaths, 'deterministic HTML must display the real source and workspace result directories, never the snapshot');
  const completeIndex = JSON.parse(await fs.readFile(path.join(f.build, 'index.json'), 'utf8'));
  assert.ok(completeIndex.nodes.some(node => node.kind === 'symbol' && node.evidence.file.includes('src/test/java/')), 'fixture must really contain indexed test symbols');
  await fs.writeFile(path.join(f.root, 'README.md'), 'DIRTY_WORKTREE_NOT_MODEL_INPUT');
  const llm = llmFor(f), ai = new AIFeatureService({ ...f, llm });
  const estimate = await ai.estimate(f.state, selection);
  assert.equal(estimate.ready, true); assert.deepEqual(estimate.documentFiles, ['README.md', 'docs/guide.adoc']);
  assert.ok(estimate.skippedDocuments.some(item => item.file === 'docs/link.md'));
  const prepared = await ai.prepare(f.state, selection), rejected = draft(f.commit, completeIndex);
  rejected.features[2].statements = rejected.features[0].statements;
  const rejectedFile = path.join(f.build, 'ai-test-invalid.json'), rejectedOut = path.join(f.build, 'must-not-publish.html');
  await fs.writeFile(rejectedFile, JSON.stringify(rejected));
  const failure = JSON.parse((await run('python3', [path.resolve('plugins/dsh-yuanwei/ai_bridge.py'), 'render', '--index', path.join(f.build, 'index.json'), '--snapshot', path.join(f.build, 'snapshot'), '--out', rejectedOut, '--cache-root', f.cache, '--input', prepared.input, '--features', rejectedFile, '--repo', f.root, '--expected-commit', f.commit])).toString());
  for (const key of ['categories', 'code', 'errorCount', 'ok', 'pendingCount', 'issues', 'hasAI', 'sourceCommit', 'summary']) assert.ok(Object.hasOwn(failure, key), key);
  assert.ok(failure.issues.some(issue => issue.featureId === 'f_leaf0001' && issue.code.startsWith('CODE_EVIDENCE')));
  assert.doesNotMatch(JSON.stringify(failure.issues), /SYNTHETIC_|example\.C|src\/main/);
  assert.equal(failure.ok, false); assert.equal(failure.code, 'FEATURE_VERIFICATION_FAILED'); assert.ok(failure.categories.includes('CODE_EVIDENCE')); assert.equal(failure.pendingCount, 3);
  await assert.rejects(fs.access(rejectedOut)); assert.equal(llm.calls, 0);
  const old = f.state.graphPath; const result = await ai.generate(f.state, selection);
  t.diagnostic('real fixture: model stub generation ready');
  assert.equal(result.state, 'ready'); assert.notEqual(f.state.graphPath, old); assert.equal(llm.calls, 1);
  assert.deepEqual(await projectPaths(f.state.graphPath), expectedPaths, 'new verified AI HTML must keep host-owned project paths');
  const request = llm.options.messages[0].content[0].text;
  assert.doesNotMatch(request, /DIRTY_WORKTREE|SYNTHETIC_CONFIG_SECRET|SYNTHETIC_DOC_SECRET|SYNTHETIC_FENCE_SECRET|SYNTHETIC_JAVA_SECRET/);
  assert.match(request, /Lists submitted items/);
  assert.doesNotMatch(request, /projectPaths|sourceRoot|cacheRoot/);
  assert.equal(request.includes(f.root), false); assert.equal(request.includes(f.cache), false, 'display paths must never enter billable model input');
  const build = path.dirname(f.state.graphPath), verified = JSON.parse(await fs.readFile(path.join(build, 'ai-feature-status.json'), 'utf8'));
  assert.equal(verified.summary.entries.expected, 1); assert.equal(verified.summary.pending, 0);
  const docStatus = JSON.parse(await fs.readFile(path.join(build, 'ai-doc-status.json'), 'utf8'));
  assert.ok(docStatus.summary.fresh > 0); assert.equal(docStatus.summary.stale, 0);
  assert.ok(docStatus.sections.some(section => section.file === 'README.md'), 'accepted committed README must appear in reference-material document sections');
  const originalLock = await fs.readFile(path.join(build, 'ai-doc-lock.json'), 'utf8');
  const acceptedPath = path.join(f.cache, 'ai-last-good.json'), acceptedBefore = await fs.readFile(acceptedPath, 'utf8');
  const sameHead = await buildGraph({ root: f.root, commit: f.commit, cache: f.cache });
  t.diagnostic('real fixture: same commit refresh ready');
  assert.deepEqual(await projectPaths(sameHead.graphPath), expectedPaths, 'same-commit AI refresh must keep current project paths');
  assert.equal(JSON.parse(await fs.readFile(path.join(path.dirname(sameHead.graphPath), 'ai-feature-status.json'), 'utf8')).summary.pending, 0);
  assert.equal(await fs.readFile(acceptedPath, 'utf8'), acceptedBefore, 'same-commit refresh must not rewrite the accepted pointer');
  assert.equal(await fs.readFile(path.join(build, 'ai-doc-lock.json'), 'utf8'), originalLock);
  assert.equal(llm.calls, 1, 'same-commit refresh is render-only, never a model call');
  const requestAudit = JSON.parse(await fs.readFile(path.join(build, 'ai-request.json'), 'utf8'));
  const responseAudit = JSON.parse(await fs.readFile(path.join(build, 'ai-response.json'), 'utf8'));
  assert.equal(requestAudit.request.messages[0].content[0].text, request);
  assert.equal(parseFeatureResponse(responseAudit.text).features[0].id, 'f_root0001');
  const rootB = path.join(f.directory, 'repo-b'); await fs.cp(f.root, rootB, { recursive: true, verbatimSymlinks: true });
  const rebound = await buildGraph({ root: rootB, commit: f.commit, cache: f.cache });
  t.diagnostic('real fixture: rebound root ready');
  assert.deepEqual(await projectPaths(rebound.graphPath), { ...expectedPaths, sourceRoot: await fs.realpath(rootB) }, 'a rebound root must not inherit old display paths');
  await assert.rejects(fs.access(path.join(path.dirname(rebound.graphPath), 'ai-doc-status.json')), 'same commit at a different bound root must not inherit previous AI docs');
  assert.equal(llm.calls, 1);
  await fs.writeFile(path.join(f.root, 'src/main/java/C.java'), 'package example;\nimport org.springframework.web.bind.annotation.*;\n@RestController\nclass C {\n@GetMapping("/items")\npublic String list() { return "changed" + System.nanoTime(); }\n}\n');
  await git(f.root, 'add', '.'); await git(f.root, 'commit', '-qm', 'change implementation');
  const next = await buildGraph({ root: f.root, commit: await git(f.root, 'rev-parse', 'HEAD'), cache: f.cache });
  assert.deepEqual(await projectPaths(next.graphPath), expectedPaths, 'changed-commit AI refresh must keep current project paths');
  assert.equal(await fs.readFile(acceptedPath, 'utf8'), acceptedBefore, 'changed-commit refresh must not rewrite the accepted pointer');
  const nextDocs = JSON.parse(await fs.readFile(path.join(path.dirname(next.graphPath), 'ai-doc-status.json'), 'utf8'));
  assert.ok(nextDocs.sections.some(section => section.file === 'README.md'), 'automatic refresh must retain accepted committed README reference material');
  assert.ok(nextDocs.summary.stale > 0); assert.equal(await fs.readFile(path.join(build, 'ai-doc-lock.json'), 'utf8'), originalLock);
  const nextFeatures = JSON.parse(await fs.readFile(path.join(path.dirname(next.graphPath), 'ai-feature-status.json'), 'utf8'));
  assert.equal(nextFeatures.summary.verified, 0); assert.equal(nextFeatures.summary.pending, 3);
  assert.ok(nextFeatures.features.every(item => item.status === 'pending'));
  assert.equal(llm.calls, 1, 'automatic source rebuild must never call a model');
});
