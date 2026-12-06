import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { AIFeatureService } from '../ai-features.js';

test('restored historical generation exposes IDs and usage but no price or budget metadata', async t => {
  const temp = await fs.realpath(os.tmpdir());
  const cacheRoot = await fs.mkdtemp(path.join(temp, 'yuanwei-no-cap-'));
  t.after(async () => { assert.equal(path.dirname(cacheRoot), temp); await fs.rm(cacheRoot, { recursive: true, force: true }); });
  const cache = path.join(cacheRoot, 'workspace'); await fs.mkdir(cache);
  const root = path.join(cacheRoot, 'repo'), commit = 'a'.repeat(40), generatedAt = '2026-11-29T12:00:00.000Z';
  await fs.writeFile(path.join(cache, 'ai-last-good.json'), JSON.stringify({ version: 1, root, buildId: 'build-old', sourceCommit: commit,
    generation: { provider: 'openai-codex', model: 'gpt-6.1-sol', reasoningEffort: 'xhigh', generatedAt, reservedCny: 99, price: { outputCnyPerMillion: 999 }, budgetCny: 3, usage: { inputTokens: 3, outputTokens: 4 } } }));
  const ai = new AIFeatureService({ cacheRoot });
  const state = { workspaceId: 'w', cache, root, analyzedCommit: commit };
  const first = await ai.status(state), next = await ai.status(state);
  assert.equal(first.state, 'ready'); assert.equal(first.model, 'gpt-6.1-sol');
  assert.equal(first.startedAt, Date.parse(generatedAt)); assert.equal(first.runId, next.runId);
  assert.deepEqual(first.usage, { inputTokens: 3, outputTokens: 4 });
  assert.doesNotMatch(JSON.stringify(first), /budget|price|cost|withinBudget|Cny/i);
  ai.records.set('w', { ...first, budgetCny: 3, reservedCny: 5, estimate: { files: 2, sourceBytes: 100, budgetCny: 3, price: {}, withinBudget: false } });
  assert.deepEqual((await ai.status(state)).estimate, { files: 2, sourceBytes: 100, ready: true });
  assert.doesNotMatch(JSON.stringify(await ai.status(state)), /budget|price|cost|withinBudget|Cny/i);
});
