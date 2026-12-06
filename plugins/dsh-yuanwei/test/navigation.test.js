import test from 'node:test';
import assert from 'node:assert/strict';
import * as fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { WorkspaceEngine } from '../core.js';

const workspaces = ['a', 'b', 'unbound'].map(id => ({ id, title: `Project ${id}`, path: `/fixture/${id}` }));
test('registered validated workspaces sort by latest open or successful analysis and survive reload', async t => {
  const root = await fs.realpath(await fs.mkdtemp(path.join(os.tmpdir(), 'yuanwei-navigation-')));
  const engines = []; let now = 300;
  const create = async () => { const engine = new WorkspaceEngine({ cacheRoot: root, now: () => now }); engines.push(engine); await engine.init(); return engine; };
  t.after(async () => {
    for (const engine of engines) { engine.dispose(); await engine.openedWrite; }
    assert.equal(await fs.realpath(root), root); assert.equal(path.dirname(root), await fs.realpath(os.tmpdir())); assert.ok(path.basename(root).startsWith('yuanwei-navigation-'));
    await fs.rm(root, { recursive: true, force: true });
  });
  const engine = await create();
  const a = { workspaceId: 'a', root: '/fixture/a', finishedAt: 100, watches: [] };
  const b = { workspaceId: 'b', root: '/fixture/b', finishedAt: 200, watches: [] };
  engine.states.set('a', a); engine.states.set('b', b); engine.states.set('unbound', { workspaceId: 'unbound', state: 'unbound', watches: [] });
  assert.deepEqual(engine.boundWorkspaces(workspaces).map(w => w.workspaceId), ['b', 'a']);
  await engine.markOpened(a);
  assert.deepEqual(engine.boundWorkspaces(workspaces).map(w => w.workspaceId), ['a', 'b']);
  assert.deepEqual(engine.boundWorkspaces(workspaces.slice(1)).map(w => w.workspaceId), ['b'], 'removed registry entries cannot leak into shortcuts');
  const restored = await create(); restored.states.set('a', { ...a }); restored.states.set('b', { ...b });
  assert.deepEqual(restored.boundWorkspaces(workspaces).map(w => w.workspaceId), ['a', 'b']);
  now = 400; await Promise.all([restored.markOpened(restored.states.get('a')), restored.markOpened(restored.states.get('b'))]);
  assert.deepEqual(Object.keys(JSON.parse(await fs.readFile(path.join(root, 'opened.json'), 'utf8'))).sort(), ['a', 'b']);
  await assert.rejects(engine.markOpened(engine.states.get('unbound')), /请先绑定 Java 工程/);
  a.closed = true; assert.deepEqual(engine.boundWorkspaces(workspaces).map(w => w.workspaceId), ['b']);
});
