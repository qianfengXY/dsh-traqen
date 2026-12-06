import test from 'node:test';
import assert from 'node:assert/strict';
import { Readable } from 'node:stream';
import { makeFetchHandler, makeHandler } from '../index.js';
import { SafeError } from '../core.js';

for (const transport of ['fetch', 'http']) test(`${transport}: manual preview/confirmation/cancel/preferences share owner-admitted operations; legacy actions never call models`, async () => {
  const calls = [], state = { workspaceId: 'demo', root: '/repo', desiredCommit: 'a'.repeat(40) }; let autoUpdate = false;
  const chosen = { provider: 'fixture', model: 'fixture-model', reasoningEffort: 'high' };
  const confirmation = { root: state.root, commit: state.desiredCommit, featureMode: 'generate', provider: 'fixture', model: 'fixture-model', reasoning: 'high' };
  const ctx = { workspaceRegistry: { get: id => id === 'demo' ? { id, sessionIds: ['s'] } : null, list: () => [] }, connection: { admit: async () => ({ peer: { principal: { kind: 'owner' } } }) } };
  const engine = {
    ensure: async () => state, reconcile: async (_state, options) => { calls.push(['head', options]); }, status: () => ({ state: 'idle', hasGraph: false, autoUpdate }), boundWorkspaces: () => [], markOpened: async () => { calls.push('opened'); },
    getPreferences: () => ({ autoUpdate }), savePreferences: async (_state, body) => { if (Object.keys(body).length !== 1 || typeof body.autoUpdate !== 'boolean') throw new SafeError('自动更新设置只接受 autoUpdate 布尔值'); autoUpdate = body.autoUpdate; return { autoUpdate }; },
    preview: async (_state, selection, regenerate) => { await engine.reconcile(state, { auto: false }); assert.deepEqual(await selection(), chosen); return { root: state.root, commit: state.desiredCommit, shortCommit: 'aaaaaaaa', modelName: chosen.model, willCallModel: true, featureMode: regenerate ? 'regenerate' : 'generate', confirmation: { ...confirmation, featureMode: regenerate ? 'regenerate' : 'generate' } }; },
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
