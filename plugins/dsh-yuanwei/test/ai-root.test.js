import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { AIFeatureService } from '../ai-features.js';

test('AI status never carries a previous bound root into the same workspace', async t => {
  const tempRoot = await fs.realpath(os.tmpdir());
  const cacheRoot = await fs.mkdtemp(path.join(tempRoot, 'yuanwei-ai-root-'));
  t.after(async () => { assert.ok(cacheRoot.startsWith(path.join(tempRoot, 'yuanwei-ai-root-'))); await fs.rm(cacheRoot, { recursive: true, force: true }); });
  const ai = new AIFeatureService({ cacheRoot });
  const root = path.join(cacheRoot, 'repo-a');
  ai.records.set('w', { state: 'ready', root, sourceCommit: 'a'.repeat(40), usage: { inputTokens: 123 }, reason: 'old root detail' });
  const same = await ai.status({ workspaceId: 'w', root, analyzedCommit: 'a'.repeat(40) });
  assert.equal(same.state, 'ready');
  const changed = await ai.status({ workspaceId: 'w', root: path.join(cacheRoot, 'repo-b'), analyzedCommit: 'b'.repeat(40) });
  assert.equal(changed.state, 'idle'); assert.equal(changed.usage, undefined); assert.equal(changed.reason, undefined);
  const stale = await ai.status({ workspaceId: 'w', root, analyzedCommit: 'b'.repeat(40) });
  assert.equal(stale.stale, true); assert.match(stale.reason, /待更新/);
  assert.equal((await ai.status({ workspaceId: 'w' })).state, 'idle');
});
