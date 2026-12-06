import test from 'node:test';
import assert from 'node:assert/strict';
import * as fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { AIFeatureService, scopedRepair, mergeRepair } from '../ai-features.js';
import { git } from '../core.js';

const evidence = { type: 'code', file: 'src/main/java/A.java', startLine: 10, endLine: 12 };
const bad = { id: 'f_aaaaaaaa', parent: null, order: 0, title: 'A', bindings: [{ node: 'entry-a', role: 'entry' }], statements: [{ text: 'A', evidence: [evidence, { type: 'material', file: 'README.md', startLine: 2, endLine: 2 }] }] };
const good = { id: 'f_bbbbbbbb', parent: null, order: 1, title: 'B', bindings: [{ node: 'entry-b', role: 'entry' }], statements: [] };
function materials(commit = 'a'.repeat(40)) {
  const source = { indexCommit: commit, analyzer: 'fixture', draftedBy: 'ai', materials: ['README.md'] };
  const data = { schemaVersion: '0.1', source, features: [structuredClone(bad), structuredClone(good)], unassigned: { entries: [{ node: 'unaffected-entry', reason: 'untouched' }] } };
  const modelInput = { sourceCommit: commit, index: { analyzer: { version: 'fixture' }, nodes: [
    { id: 'entry-a', kind: 'entrypoint', declaredIn: evidence }, { id: 'method-a', kind: 'symbol', symbolKind: 'method', evidence },
    { id: 'entry-b', kind: 'entrypoint', declaredIn: { ...evidence, startLine: 20, endLine: 22 } },
    { id: 'method-b', kind: 'symbol', symbolKind: 'method', evidence: { ...evidence, startLine: 20, endLine: 22 } },
  ], edges: [{ from: 'entry-a', to: 'method-a', kind: 'handled_by' }, { from: 'entry-b', to: 'method-b', kind: 'handled_by' }] },
  bindingEvidence: [{ node: 'entry-a', evidence }, { node: 'method-a', evidence }], documents: { 'README.md': 'UNRELATED_FIRST_LINE\nRelevant second line\nUNRELATED_THIRD_LINE\n', 'docs/global.md': 'UNRELATED_DOCUMENT' } };
  return { data, modelInput };
}
const issues = [{ featureId: 'f_aaaaaaaa', code: 'CODE_EVIDENCE', message: 'DO_NOT_SEND_RAW_REASON', path: '/features/0/statements' }];

test('repair input contains only bad items, related graph, line-numbered cited windows and no global tree/doc text', () => {
  const { data, modelInput } = materials(), repair = scopedRepair(data, modelInput, issues), raw = JSON.stringify(repair.input);
  assert.deepEqual(repair.input.badFeatures.map(item => item.id), ['f_aaaaaaaa']);
  assert.deepEqual(repair.input.scopeGraph.nodes.map(item => item.id), ['entry-a', 'method-a']);
  assert.deepEqual(repair.input.documents['README.md'], [{ line: 2, text: 'Relevant second line' }]);
  assert.doesNotMatch(raw, /UNRELATED_|DO_NOT_SEND_RAW_REASON|f_bbbbbbbb|entry-b|method-b/);
  assert.equal(repair.input.index, undefined); assert.equal(repair.input.features, undefined); assert.ok(Buffer.byteLength(raw) <= 65536);
});

test('strict repair merge preserves untouched features and unassigned entries exactly; rejects unrelated existing bindings/evidence', () => {
  const { data, modelInput } = materials(), repair = scopedRepair(data, modelInput, issues);
  const fixed = structuredClone(bad); fixed.title = 'Fixed A';
  const result = mergeRepair(repair, { features: [fixed], unassigned: { entries: [{ node: 'entry-a', reason: 'pending' }] } });
  assert.deepEqual(result.features[1], data.features[1]); assert.deepEqual(result.unassigned.entries[0], data.unassigned.entries[0]); assert.deepEqual(data.features[0], bad);
  assert.deepEqual(mergeRepair(repair, { features: [fixed, good] }).features[1], data.features[1]);
  assert.throws(() => mergeRepair(repair, { features: [{ ...fixed, id: good.id }] }), /范围外/);
  assert.throws(() => mergeRepair(repair, { features: [{ ...fixed, bindings: [{ node: 'entry-b', role: 'entry' }] }] }), /绑定超出/);
  assert.throws(() => mergeRepair(repair, { features: [{ ...fixed, statements: [{ text: 'other', evidence: [{ ...evidence, startLine: 20, endLine: 22 }] }] }] }), /依据超出/);
  assert.throws(() => mergeRepair(repair, { features: [fixed], unassigned: { entries: [{ node: 'entry-b', reason: 'changed unrelated' }] } }), /未归属入口超出/);
  assert.throws(() => mergeRepair(repair, { features: [fixed], source: { indexCommit: 'b'.repeat(40) } }), /来源修正超出/);
});

test('global source/schema issues permit only exact verifier-authorized field corrections, no full tree resend', () => {
  const { data, modelInput } = materials(); data.source.analyzer = 'wrong'; data.schemaVersion = 'wrong';
  const repair = scopedRepair(data, modelInput, [{ featureId: null, code: 'SOURCE_ANALYZER', path: '/source/analyzer' }, { featureId: null, code: 'SCHEMA_VERSION', path: '/schemaVersion' }]);
  assert.equal(repair.input.badFeatures.length, 0); assert.equal(repair.input.scopeGraph.nodes.length, 0); assert.deepEqual(repair.input.documents, {});
  const fixed = mergeRepair(repair, { source: { analyzer: 'fixture' }, schemaVersion: '0.1' }); assert.deepEqual(fixed.features, data.features); assert.equal(fixed.source.analyzer, 'fixture');
  assert.throws(() => mergeRepair(repair, { source: { indexCommit: modelInput.sourceCommit } }), /来源修正超出/);
});

test('rollup-only ancestors are not resent or modified when a source-only correction resolves pending descendants', () => {
  const { data, modelInput } = materials();
  const repair = scopedRepair(data, modelInput, [{ featureId: null, code: 'SOURCE_ANALYZER' }, { featureId: bad.id, code: 'CHILD_PENDING' }]);
  assert.equal(repair.input.badFeatures.length, 0); assert.deepEqual(mergeRepair(repair, { source: { analyzer: 'fixture' } }).features, data.features);
});

test('unassigned corrections remove only invalid entries and preserve valid unrelated entry definitions', () => {
  const { data, modelInput } = materials(); data.unassigned.entries = [{ node: 'entry-b', reason: 'preserve' }, { node: 'invalid-node', reason: 'invalid' }];
  const repair = scopedRepair(data, modelInput, [{ featureId: null, code: 'UNASSIGNED_ENTRY' }]);
  const fixed = mergeRepair(repair, { unassigned: { entries: [] } }); assert.deepEqual(fixed.unassigned.entries, [{ node: 'entry-b', reason: 'preserve' }]);
});

test('repair rejects excessive features before depth traversal and bounds forward expansion while traversing', () => {
  const first = materials(); first.data.features = Array.from({ length: 1025 }, () => structuredClone(bad));
  assert.throws(() => scopedRepair(first.data, first.modelInput, [{ featureId: null, code: 'TREE_DEPTH' }]), /1024/);
  const second = materials();
  for (let index = 0; index < 300; index++) { second.modelInput.index.nodes.push({ id: `chain-${index}`, kind: 'symbol' }); second.modelInput.index.edges.push({ from: index ? `chain-${index - 1}` : 'method-a', to: `chain-${index}`, kind: 'calls' }); }
  assert.throws(() => scopedRepair(second.data, second.modelInput, issues), /256 节点/);
});

test('repair budgets fail closed instead of resending a large graph or large citation document windows', () => {
  const { data, modelInput } = materials(); modelInput.documents['README.md'] = 'x\n' + 'x'.repeat(17000); assert.throws(() => scopedRepair(data, modelInput, issues), /16 KiB/);
  modelInput.documents = {}; data.features[0].summary = 'x'.repeat(66000); assert.throws(() => scopedRepair(data, modelInput, issues), /64 KiB/);
});

for (const failure of ['malformed', 'throw']) test(`draft + failed repair (${failure}) retain both call usages and never make a third request`, async t => {
  const base = await fs.realpath(os.tmpdir()), directory = await fs.mkdtemp(path.join(base, 'yuanwei-repair-')), root = path.join(directory, 'repo'), cacheRoot = path.join(directory, 'cache'), cache = path.join(cacheRoot, 'workspace'), buildId = 'build-staged', build = path.join(cache, buildId);
  await fs.mkdir(root, { recursive: true }); await git(root, 'init', '-q'); await git(root, 'config', 'user.name', 'Fixture'); await git(root, 'config', 'user.email', 'fixture@localhost'); await git(root, 'commit', '--allow-empty', '-qm', 'fixture');
  const commit = await git(root, 'rev-parse', 'HEAD'), { data, modelInput } = materials(commit); await fs.mkdir(path.join(build, 'snapshot'), { recursive: true }); await fs.writeFile(path.join(build, 'index.json'), '{}'); await fs.writeFile(path.join(build, 'view.html'), 'UNPUBLISHED');
  const state = { workspaceId: 'workspace', root, cache, desiredCommit: commit, revision: 1 }, result = { buildId, graphPath: path.join(build, 'view.html') };
  let calls = 0; const llm = { async *stream() { calls++; yield { type: 'usage', usage: { inputTokens: calls === 1 ? 10 : 4, outputTokens: calls === 1 ? 7 : 3, privateValue: 'NEVER_EXPORT' } }; if (calls === 2 && failure === 'throw') throw Error('PRIVATE_PROVIDER_ERROR'); yield { type: 'text-delta', text: calls === 1 ? JSON.stringify(data) : 'not JSON' }; yield { type: 'finish', reason: { kind: 'stop' } }; } };
  const runner = async (_command, args) => { const input = args[args.indexOf('--input') + 1], value = { sourceCommit: commit, inputDigest: 'digest', index: modelInput.index, modelInput }; await fs.writeFile(input, JSON.stringify(value)); return Buffer.from(JSON.stringify({ inputDigest: 'digest' })); };
  const ai = new AIFeatureService({ cacheRoot, llm, runner }); const observations = [], options = { runId: 'run-fixture', onUsage: (usage, calls) => observations.push({ usage: structuredClone(usage), calls: structuredClone(calls) }) };
  t.after(async () => { ai.dispose(); assert.equal(await fs.realpath(directory), directory); assert.equal(path.dirname(directory), base); await fs.rm(directory, { recursive: true, force: true }); });
  await ai.draft(state, result, { provider: 'fixture', model: 'fixture' }, options); await assert.rejects(ai.repair(state, result, { provider: 'fixture', model: 'fixture' }, { ...options, issues }));
  assert.equal(calls, 2); assert.deepEqual(observations.at(-1).usage, { inputTokens: 14, outputTokens: 10 }); assert.deepEqual(observations.at(-1).calls.map(item => item.kind), ['draft', 'repair']); assert.equal(observations.at(-1).calls[1].state, 'failed');
  assert.doesNotMatch(JSON.stringify(await ai.status(state)), /PRIVATE_PROVIDER_ERROR|NEVER_EXPORT/);
  const request = JSON.parse(await fs.readFile(path.join(build, 'ai-repair-request.json'), 'utf8')); assert.equal(request.request.tools, undefined); assert.doesNotMatch(request.request.messages[0].content[0].text, /UNRELATED_|entry-b|f_bbbbbbbb/);
});
