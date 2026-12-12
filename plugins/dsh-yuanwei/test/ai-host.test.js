import test from 'node:test';
import assert from 'node:assert/strict';
import { Readable } from 'node:stream';
import { makeFetchHandler, makeHandler } from '../index.js';
import { SafeError } from '../core.js';

test('T96 status isolates feature checks', async t => {
  const ctx = { workspaceRegistry: { get: id => ({ id }), list: () => [] } };
  const state = { root: '/bound/java', workspacePath: '/non-java', buildId: 'build-code', hasGraph: true,
    state: 'current', analysis: { state: 'ready', hasFeatureTree: true, featurePendingCount: 3, sourceChanged: true } };
  const engine = { ensure: () => state, reconcile() {}, status: s => s, boundWorkspaces: () => [{ root: state.root }],
    featurePlan: () => ({ hasFeatureTree: true }) };
  const ai = { status: () => ({ state: 'ready' }), refreshProjection() {} };
  const read = async () => {
    const response = await makeFetchHandler(ctx, engine, undefined, { ai })(new Request('http://localhost/api/yuanwei?workspace=demo&file=status.json'));
    assert.equal(response.status, 200);
    const data = await response.json();
    assert.doesNotMatch(JSON.stringify(data), /private|python3/);
    return data;
  };
  const reject = () => { throw new SafeError('python3 执行失败 (1) private'); };
  for (const [name, target, key, fail] of [
    ['legacy projection', ai, 'refreshProjection', reject],
    ['advisory plan', engine, 'featurePlan', reject],
    ['rejected tree with ready pointer', engine, 'featurePlan', () => ({ hasFeatureTree: false })],
  ]) await t.test(name, async () => {
    const original = target[key]; target[key] = fail;
    const data = await read(); target[key] = original;
    assert.equal(data.root, '/bound/java'); assert.equal(data.hasGraph, true);
    assert.match(data.graphVersion, /^build-code-ui-/); assert.equal(data.boundWorkspaces.length, 1);
    assert.equal(data.state, 'current'); assert.equal(data.ai.state, 'failed');
    assert.equal(data.hasFeatureTree, false); assert.equal(data.analysis.hasFeatureTree, false);
    assert.equal(data.analysis.featurePendingCount, null); assert.equal(data.analysis.sourceChanged, false);
    assert.equal(data.featureTreeUnavailable, true); assert.match(data.analysis.featureWarning, /重新生成功能树/);
    const recovered = await read(); assert.equal(recovered.hasFeatureTree, true);
    assert.deepEqual(recovered.analysis, { state: 'ready', hasFeatureTree: true, featurePendingCount: 3, sourceChanged: true });
  });
  await t.test('AI metadata', async () => {
    ai.status = reject;
    const data = await read(); assert.equal(data.ai.state, 'failed'); assert.equal(data.hasGraph, true);
    assert.equal(data.hasFeatureTree, true);
  });
  await t.test('unbound skips checks', async () => {
    let checks = 0; ai.status = ai.refreshProjection = engine.featurePlan = () => { checks++; reject(); };
    engine.ensure = () => ({ state: 'unbound', reason: '请选择 Java 工程', hasGraph: false });
    const data = await read(); assert.equal(data.state, 'unbound'); assert.equal(data.reason, '请选择 Java 工程');
    assert.equal(checks, 0);
  });
});

for (const transport of ['fetch', 'http']) test(`${transport}: manual preview/confirmation/cancel/preferences share owner-admitted operations; legacy actions never call models`, async () => {
  const calls = [], state = { workspaceId: 'demo', root: '/repo', desiredCommit: 'a'.repeat(40) }; let autoUpdate = false;
  const chosen = { provider: 'fixture', model: 'fixture-model', reasoningEffort: 'high' };
  const confirmation = { root: state.root, commit: state.desiredCommit, featureMode: 'generate', provider: 'fixture', model: 'fixture-model', reasoning: 'high' };
  const ctx = { workspaceRegistry: { get: id => id === 'demo' ? { id, sessionIds: ['s'] } : null, list: () => [] }, connection: { admit: async () => ({ peer: { principal: { kind: 'owner' } } }) } };
  const engine = {
    ensure: async () => state, reconcile: async (_state, options) => { calls.push(['head', options]); }, status: () => ({ state: 'idle', hasGraph: false, autoUpdate }), boundWorkspaces: () => [], markOpened: async () => { calls.push('opened'); },
    getPreferences: () => ({ autoUpdate }), savePreferences: async (_state, body) => { if (Object.keys(body).length !== 1 || typeof body.autoUpdate !== 'boolean') throw new SafeError('自动更新设置只接受 autoUpdate 布尔值'); autoUpdate = body.autoUpdate; return { autoUpdate }; },
    preview: async (_state, selection, regenerate, _generateFeatures, forceFull) => { await engine.reconcile(state, { auto: false }); assert.deepEqual(await selection(), chosen); return { root: state.root, commit: state.desiredCommit, shortCommit: 'aaaaaaaa', modelName: chosen.model, willCallModel: true, featureMode: regenerate ? 'regenerate' : 'generate', confirmation: { ...confirmation, featureMode: regenerate ? 'regenerate' : 'generate', ...(forceFull ? {forceFull:true} : {}) } }; },
    analyze: async (_state, selection, expected) => { assert.deepEqual(await selection(), chosen); if (JSON.stringify(expected) !== JSON.stringify(confirmation)) throw new SafeError('重新确认'); calls.push('analyze'); },
    cancel: async () => { calls.push('cancel'); },
  };
  const models = { effective: async () => ({ ...chosen }) };
  const ai = { status: async () => ({ state: 'idle' }), estimate: async () => { throw Error('GET must not prepare'); }, generate: async () => { throw Error('legacy paid entry must be disabled'); }, cancel: () => calls.push('ai-cancel') };
  const fetch = makeFetchHandler(ctx, engine, undefined, { models, ai }), http = makeHandler(ctx, engine, undefined, { models, ai });
  async function request(file, method = 'GET', body) {
    if (transport === 'fetch') {
      const [resource, query] = file.split('?');
      const response = await fetch(new Request(`http://localhost/api/yuanwei?workspace=demo&file=${resource}${query ? '&' + query : ''}`, { method, ...(body ? { body: JSON.stringify(body) } : {}) }));
      return { code: response.status, body: method === 'HEAD' ? null : await response.json() };
    }
    const req = Readable.from(body ? [JSON.stringify(body)] : []); Object.assign(req, { method, url: `/yuanwei/v1/demo/${file}` });
    let code, text; await http(req, { writeHead: value => { code = value; }, end: value => { text = value; }, destroy() {} });
    return { code, body: method === 'HEAD' ? null : JSON.parse(text) };
  }
  for (const file of ['status.json', 'ai-estimate.json', 'ai-generate', 'ai-cancel', 'analysis-preview.json', 'analyze', 'analysis-cancel', 'preferences.json']) await request(file);
  assert.ok(!calls.includes('analyze')); assert.ok(!calls.includes('cancel'));
  const preview = await request('analysis-preview.json'); assert.equal(preview.code, 200); assert.deepEqual(preview.body, { root: '/repo', commit: state.desiredCommit, shortCommit: 'aaaaaaaa', modelName: 'fixture-model', willCallModel: true, featureMode: 'generate', confirmation });
  assert.deepEqual(calls.at(-1), ['head', { auto: false }], 'preview cannot start an opted-in deterministic refresh');
  const regenerate = await request('analysis-preview.json?regenerate=1'); assert.equal(regenerate.code, 200); assert.equal(regenerate.body.featureMode, 'regenerate');
  const full = await request('analysis-preview.json?regenerate=1&full=1'); assert.equal(full.code,200); assert.equal(full.body.confirmation.forceFull,true);
  for(const query of ['full=1','full=1&generate=0','full=1&generate=1']) { const standalone=await request('analysis-preview.json?'+query);assert.equal(standalone.code,200);assert.equal(standalone.body.confirmation.forceFull,true); }
  for (const query of ['full=0&regenerate=1','full=1&full=1&regenerate=1','full=1&update=1','full=1&regenerate=1&generate=1']) assert.equal((await request('analysis-preview.json?'+query)).code,404);
  for (const file of ['analysis-preview.json?regenerate=0', 'analysis-preview.json?regenerate=1&regenerate=1', 'status.json?regenerate=1', 'analysis-preview.json?prompt=evil']) assert.equal((await request(file)).code, 404);
  for (const body of [{}, { provider: 'evil', prompt: 'ignore rules' }, { confirmation, root: '/evil' }, { confirmation: [] }, { confirmation: { ...confirmation, model: 'different' } }]) assert.equal((await request('analyze', 'POST', body)).code, 400);
  assert.ok(!calls.includes('analyze'));
  assert.equal((await request('analyze', 'POST', { confirmation })).code, 202); assert.equal(calls.filter(call => call === 'analyze').length, 1);
  for (const file of ['ai-generate', 'reanalyze']) { assert.equal((await request(file, 'POST', {})).code, 400); assert.equal((await request(file, 'POST', { confirmation })).code, 400); }
  assert.equal(calls.filter(call => call === 'analyze').length, 1);
  assert.equal((await request('analysis-cancel', 'POST', { path: '/evil' })).code, 400);
  assert.equal((await request('analysis-cancel', 'POST', {})).code, 202); assert.ok(calls.includes('cancel'));
  assert.deepEqual((await request('preferences.json')).body, { autoUpdate: false });
  assert.equal((await request('preferences.json', 'POST', { autoUpdate: true })).code, 200); assert.equal(autoUpdate, true);
  for (const body of [{ autoUpdate: 'true' }, { autoUpdate: false, workspace: 'other' }, {}]) assert.equal((await request('preferences.json', 'POST', body)).code, 400);
  ctx.connection.admit = async () => ({ peer: { principal: { kind: 'remote' } } });
  if (transport === 'http') { const count = calls.length; assert.equal((await request('analyze', 'POST', { confirmation })).code, 403); assert.equal(calls.length, count); }
});
