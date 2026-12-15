import test from 'node:test';
import assert from 'node:assert/strict';
import * as fs from 'node:fs/promises';
import fsSync from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { WorkspaceEngine, git, ANALYSIS_PROFILE } from '../core.js';

async function repository(directory, name) {
  const root = path.join(directory, name);
  await fs.mkdir(path.join(root, 'src/main/java'), { recursive: true });
  await fs.writeFile(path.join(root, 'pom.xml'), '<project/>'); await fs.writeFile(path.join(root, 'src/main/java/A.java'), 'class A {}');
  await git(root, 'init', '-q'); await git(root, 'config', 'user.name', 'Fixture'); await git(root, 'config', 'user.email', 'fixture@localhost');
  await git(root, 'add', '.'); await git(root, 'commit', '-qm', 'initial'); return root;
}
async function fixture(t, { delay = 0 } = {}) {
  const directory = await fs.mkdtemp(path.join(await fs.realpath(os.tmpdir()), 'yuanwei-t89-engine-'));
  let builds = 0, active = 0, peak = 0;
  const engine = new WorkspaceEngine({ cacheRoot: path.join(directory, 'cache'),
    build: async args => { active++; peak = Math.max(peak, active); try { if (delay) await new Promise(r => setTimeout(r, delay)); const buildId = `build-full-${++builds}`, graphPath = path.join(args.cache, buildId, 'view.html'); await fs.mkdir(path.dirname(graphPath)); return { buildId, graphPath, nodes: 2, edges: 1, analysisProfile: ANALYSIS_PROFILE, analyzerVersion: 'fixture' }; } finally { active--; } },
    verify: async () => ({ ok: true }), render: async (_args, result) => { await fs.writeFile(result.graphPath, 'page'); } });
  engine.analyzerIdentity = async () => ({ analyzerVersion: 'fixture', jarSha256: 'a'.repeat(64) });
  await engine.init();
  const states = [];
  t.after(async () => { engine.dispose(); await Promise.all(states.map(s => s.task)); await fs.rm(directory, { recursive: true, force: true }); });
  const open = async id => { const state = await engine.ensure({ id, title: id, path: await repository(directory, id) }); states.push(state); return state; };
  return { engine, open, directory, peak: () => peak };
}

test('T89 two workspaces never run their heavy code stage at the same time', async t => {
  const h = await fixture(t, { delay: 150 }), a = await h.open('alpha'), b = await h.open('beta');
  h.engine.start(a, { manual: true }); h.engine.start(b, { manual: true });
  await Promise.all([a.task, b.task]);
  assert.equal(h.peak(), 1); assert.equal(a.analysis.state, 'ready'); assert.equal(b.analysis.state, 'ready');
  assert.equal(fsSync.existsSync(h.engine.machineLock.file), false, 'the machine lock is released');
});

test('T89 cancelling while queued behind another analysis releases nothing it does not own', async t => {
  const h = await fixture(t, { delay: 300 }), a = await h.open('alpha'), b = await h.open('beta');
  h.engine.start(a, { manual: true }); await new Promise(r => setTimeout(r, 50)); h.engine.start(b, { manual: true });
  await new Promise(r => setTimeout(r, 50)); await h.engine.cancel(b);
  assert.equal(b.analysis.state, 'cancelled'); await a.task; assert.equal(a.analysis.state, 'ready'); assert.equal(h.peak(), 1);
});

test('T89 a failing progress journal never fails the analysis or its publication', async t => {
  const h = await fixture(t), state = await h.open('alpha'), original = state.progressJournal.save.bind(state.progressJournal);
  let failures = 0; state.progressJournal.save = (analysis, options) => { if (options?.begin) return original(analysis, options); failures++; throw Object.assign(new Error('EPERM'), { code: 'EPERM' }); };
  h.engine.start(state, { manual: true }); await state.task;
  assert.ok(failures > 0); assert.equal(state.analysis.state, 'ready'); assert.equal(state.state, 'current'); assert.ok(state.progressWriteFailures > 0);
  assert.equal(JSON.parse(await fs.readFile(path.join(state.cache, 'last-good.json'), 'utf8')).buildId, state.buildId);
});

test('T89 publication prunes old unreferenced builds and keeps pointer targets and the live run', async t => {
  const h = await fixture(t), state = await h.open('alpha'), old = new Date(Date.now() - 3 * 3600000);
  for (const name of ['build-stale-1', 'build-stale-2', 'build-stale-3', 'build-stale-4', 'build-ai-target']) {
    await fs.mkdir(path.join(state.cache, name, 'snapshot'), { recursive: true }); await fs.writeFile(path.join(state.cache, name, 'snapshot', 'A.java'), 'x');
    await fs.chmod(path.join(state.cache, name, 'snapshot'), 0o555);
    const time = new Date(old.getTime() + Number(name.at(-1)) * 1000 || old.getTime()); await fs.utimes(path.join(state.cache, name), time, time);
  }
  await fs.writeFile(path.join(state.cache, 'ai-last-good.json'), JSON.stringify({ buildId: 'build-ai-target' }),{mode:0o600});
  h.engine.start(state, { manual: true }); await state.task; await state.pruning; await h.engine.prune(state);
  const left = (await fs.readdir(state.cache)).filter(name => name.startsWith('build-')).sort();
  assert.ok(left.includes(state.buildId)); assert.ok(left.includes('build-ai-target'));
  for (const name of left) await fs.chmod(path.join(state.cache, name, 'snapshot'), 0o700).catch(() => {}); // let the fixture clean up read-only snapshots
  assert.deepEqual(left.filter(name => name.startsWith('build-stale-')), process.platform==='win32' ? ['build-stale-1','build-stale-2','build-stale-3','build-stale-4'] : ['build-stale-3','build-stale-4'], 'only prune with supported leases');
});

test('T89 Windows-style watch names for refs are recognised', async () => {
  const source = await fs.readFile(new URL('../analysis-engine.js', import.meta.url), 'utf8');
  const match = /\/\(\^\|\[\\\\\/\]\)\(HEAD\|refs\|packed-refs\)\(\[\\\\\/\]\|\$\)\//.exec(source); assert.ok(match, 'separator-agnostic watch filter present');
  const filter = /(^|[\\/])(HEAD|refs|packed-refs)([\\/]|$)/;
  for (const name of ['HEAD', 'refs\\heads\\main', 'refs/heads/main', 'packed-refs', 'worktrees\\x\\HEAD']) assert.ok(filter.test(name), name);
  for (const name of ['objects\\ab\\cdef', 'ORIG_HEAD', 'index.lock']) assert.ok(!filter.test(name), name);
});
