import test from 'node:test';
import assert from 'node:assert/strict';
import * as fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { ModelSettings } from '../models.js';
import { makeFetchHandler, makeHandler } from '../index.js';
import { routeParts } from '../core.js';

async function fixture(t) {
  const cacheRoot = await fs.mkdtemp(path.join(os.tmpdir(), 'yuanwei-models-'));
  t.after(() => fs.rm(cacheRoot, { recursive: true, force: true }));
  let current = { provider: 'configured', model: 'cheap', reasoningEffort: 'low' };
  const llm = { listProviders: () => [{ id: 'configured', name: 'Configured', key: 'not-exported' }, { id: 'broken' }],
    listModels: async provider => { if (provider === 'broken') throw Error('do-not-leak'); return [{ id: 'cheap', name: 'Cheap', baseUrl: 'not-exported' }]; },
    resolveModelInfo: async () => ({ reasoning: { efforts: [{ id: 'low', name: 'Low', secret: 'not-exported' }], defaultEffort: 'low' } }),
    stream() { throw Error('settings must never call a model'); } };
  const models = new ModelSettings({ llm, defaultModel: { currentSelection: () => current }, cacheRoot });
  await models.init(); return { models, cacheRoot, setDefault: value => { current = value; } };
}
test('advertised IDs only, follows DSH default and persists only IDs', async t => {
  const { models, cacheRoot } = await fixture(t);
  const before = await models.get();
  assert.deepEqual(before.settings, {});
  assert.deepEqual(before.catalog.default, { provider: 'configured', model: 'cheap', reasoningEffort: 'low' });
  assert.equal(before.catalog.failures.length, 1);
  assert.doesNotMatch(JSON.stringify(before), /do-not-leak|not-exported|baseUrl|secret/);
  await models.save({ provider: 'configured', model: 'cheap', reasoningEffort: 'low' });
  assert.deepEqual(JSON.parse(await fs.readFile(path.join(cacheRoot, 'model-settings.json'), 'utf8')), { provider: 'configured', model: 'cheap', reasoningEffort: 'low' });
  const restored = new ModelSettings({ llm: models.llm, defaultModel: models.defaultModel, cacheRoot }); await restored.init();
  assert.deepEqual(await restored.effective(), { provider: 'configured', model: 'cheap', reasoningEffort: 'low' });
  await models.save({});
  assert.deepEqual(models.saved, {});
});
test('unknown model/reasoning/extra config and budget properties are rejected without writes', async t => {
  const { models } = await fixture(t);
  for (const body of [{ provider: 'other', model: 'cheap' }, { provider: 'configured', model: 'cheap', reasoningEffort: 'made-up' }, { key: 'never-accept' }, { budgetCny: 0 }, { budgetCny: 3 }, { budgetCny: 6 }, { budgetCny: '3' }]) {
    await assert.rejects(models.save(body)); assert.deepEqual(models.saved, {});
  }
  await models.save({ provider: 'configured', model: 'cheap' });
  models.llm.listProviders = () => [];
  await assert.rejects(models.effective(), /已不在 DSH/);
});
test('default is resolved at generation time without changing global selection', async t => {
  const { models, setDefault } = await fixture(t);
  assert.equal((await models.effective()).model, 'cheap');
  setDefault({ provider: 'unavailable', model: 'old' });
  await assert.rejects(models.effective(), /重新选择/);
});
test('settings admitted transports share service without binding or analyzing workspace', async t => {
  const { models } = await fixture(t);
  const ctx = { workspaceRegistry: { get: id => id === 'ws' ? { id } : null }, connection: { admit: async () => ({ peer: { principal: { kind: 'owner' } } }) } };
  const engine = { ensure() { throw Error('must not analyze for settings'); } };
  const request = body => new Request('http://dsh/api/yuanwei?workspace=ws&file=settings.json', body ? { method: 'POST', body: JSON.stringify(body) } : {});
  const fetch = makeFetchHandler(ctx, engine, new Map(), { models });
  assert.equal((await fetch(request())).status, 200);
  assert.equal((await fetch(request({ provider: 'invented', model: 'cheap' }))).status, 400);
  assert.equal((await fetch(request({ provider: 'configured', model: 'cheap' }))).status, 200);
  assert.deepEqual(routeParts('/yuanwei/v1/ws/settings.json'), { workspaceId: 'ws', file: 'settings.json' });
  let result;
  const response = { writeHead(code) { this.code = code; }, end(body) { result = JSON.parse(body); } };
  await makeHandler(ctx, engine, new Map(), { models })({ method: 'GET', url: '/yuanwei/v1/ws/settings.json' }, response);
  assert.equal(response.code, 200); assert.equal(result.settings.model, 'cheap');
});

test('legacy state drops budget without guessing away an explicit manual model', async t => {
  const { models, cacheRoot } = await fixture(t);
  const file = path.join(cacheRoot, 'model-settings.json');
  await fs.writeFile(file, JSON.stringify({ provider: 'configured', model: 'cheap', reasoningEffort: 'low', budgetCny: 1, price: 'legacy' }));
  await models.init();
  assert.deepEqual(models.saved, { provider: 'configured', model: 'cheap', reasoningEffort: 'low' });
  assert.deepEqual(JSON.parse(await fs.readFile(file, 'utf8')), models.saved, 'legacy budget is discarded on disk without resetting manual IDs');
  assert.deepEqual(await models.effective(), models.saved);
  await models.save({}); assert.deepEqual(models.saved, {});
  assert.deepEqual(JSON.parse(await fs.readFile(file, 'utf8')), {});
});
