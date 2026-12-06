import {tmpdir as releaseTmpdir} from 'node:os';import {realpathSync as releaseRealpath} from 'node:fs';
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import nodeFs from 'node:fs';
import { fileURLToPath } from 'node:url';
import path from 'node:path';
import { syncBuiltinESMExports } from 'node:module';
import { WorkspaceEngine, SafeError, git, workspaceKey } from '../core.js';

// Deterministic scheduling: gates control actual await boundaries. No sleeps,
// polling-for-success loops, profile reads, analyzer/model calls or real watchers.
const options = { timeout: 15000, concurrency: false };
const workspace = (root, id = 'workspace-a') => ({ id, title: `Fixture ${id}`, path: root });

async function fixture(t) {
  const sandbox = path.join(releaseRealpath(releaseTmpdir()), 'traqen-lifecycle-tests');
  await fs.mkdir(sandbox, { recursive: true });
  const root = await fs.realpath(await fs.mkdtemp(path.join(sandbox, 'yuanwei-lifecycle-')));
  const engines = [], releases = [], restores = [], watchers = [], intervals = new Set();
  const env = { GIT_CONFIG_GLOBAL: '/dev/null', GIT_CONFIG_NOSYSTEM: '1' };
  const previousEnv = Object.fromEntries(Object.keys(env).map(key => [key, process.env[key]]));
  Object.assign(process.env, env);
  let resultId = 0, tick = 0;
  function deferred() {
    let resolve;
    const promise = new Promise(done => { resolve = done; });
    releases.push(resolve); return { promise, resolve };
  }
  function intercept(method, handler) {
    const original = fs[method];
    const mock = t.mock.method(fs, method, (...args) => handler(original, ...args));
    syncBuiltinESMExports();
    let restored = false;
    const restore = () => { if (!restored) { restored = true; mock.mock.restore(); syncBuiltinESMExports(); } };
    restores.push(restore); return restore;
  }
  const watchMock = t.mock.method(nodeFs, 'watch', (directory, _options, callback) => {
    const watcher = { directory, callback, closed: false, close() { this.closed = true; } };
    watchers.push(watcher); return watcher;
  });
  syncBuiltinESMExports();
  restores.push(() => { watchMock.mock.restore(); syncBuiltinESMExports(); });
  const setMock = t.mock.method(globalThis, 'setInterval', (callback, ms) => {
    const timer = { callback, ms, unref() {} }; intervals.add(timer); return timer;
  });
  const clearMock = t.mock.method(globalThis, 'clearInterval', timer => intervals.delete(timer));
  restores.push(() => { setMock.mock.restore(); clearMock.mock.restore(); });
  t.after(async () => {
    for (const engine of engines) engine.dispose();
    for (const release of releases) release();
    await Promise.allSettled(engines.flatMap(engine => [...engine.locks.values(), engine.bindingWrite, ...[...engine.states.values()].map(state => state.task)]).filter(Boolean));
    for (const restore of restores.reverse()) restore();
    for (const key of Object.keys(env)) {
      if (previousEnv[key] === undefined) delete process.env[key]; else process.env[key] = previousEnv[key];
    }
    // Verify the resolved absolute target before removing this test's own fixture.
    assert.equal(await fs.realpath(root), root);
    assert.ok(path.isAbsolute(root) && path.basename(root).startsWith('yuanwei-lifecycle-'));
    await fs.rm(root, { recursive: true, force: true });
  });
  async function commit(repo, label) {
    await fs.writeFile(path.join(repo, 'src/main/java/A.java'), `class A { void ${label}() {} }\n`);
    await git(repo, 'add', '.'); await git(repo, '-c', 'core.hooksPath=/dev/null', 'commit', '-qm', label);
    return git(repo, 'rev-parse', 'HEAD');
  }
  async function repo(name) {
    const location = path.join(root, name); await fs.mkdir(path.join(location, 'src/main/java'), { recursive: true });
    await git(location, 'init', '-q', '--initial-branch=main');
    await git(location, 'config', 'user.name', 'Yuanwei Fixture'); await git(location, 'config', 'user.email', 'fixture@example.invalid');
    await fs.writeFile(path.join(location, 'pom.xml'), '<project/>\n'); await commit(location, 'initial');
    return location;
  }
  async function result({ cache }) {
    const buildId = `build-fixture-${++resultId}`, directory = path.join(cache, buildId);
    await fs.mkdir(directory, { recursive: true }); const graphPath = path.join(directory, 'view.html');
    await fs.writeFile(graphPath, '<!doctype html><title>Synthetic graph</title>');
    return { buildId, graphPath, nodes: 2, edges: 1, analyzerVersion: 'fixture' };
  }
  function engine(build = result) {
    const value = new WorkspaceEngine({ cacheRoot: path.join(root, `cache-${engines.length}`), build, now: () => ++tick });
    engines.push(value); return value;
  }
  return { root, repo, commit, result, engine, deferred, intercept, watchers, intervals,
    get activeWatchers() { return watchers.filter(watcher => !watcher.closed); } };
}

for (const stage of ['mkdir', 'readFile']) {
  test(`dispose while init awaits ${stage} does not install a polling timer`, options, async t => {
    const h = await fixture(t), engine = h.engine(), entered = h.deferred(), release = h.deferred();
    h.intercept(stage, async (original, target, ...args) => {
      if (target === (stage === 'mkdir' ? engine.cacheRoot : path.join(engine.cacheRoot, 'bindings.json'))) {
        entered.resolve(); await release.promise;
      }
      return original(target, ...args);
    });
    const initializing = engine.init(); await entered.promise;
    engine.dispose(); release.resolve(); await initializing;
    assert.equal(h.intervals.size, 0); assert.equal(engine.timer, undefined);
    assert.equal(engine.states.size, 0); assert.equal(h.activeWatchers.length, 0);
    await assert.rejects(engine.ensure(workspace('/synthetic/not-opened')), SafeError);
  });
}

for (const stage of ['mkdir', 'readFile']) {
  test(`dispose while prepare awaits cache ${stage} cannot activate a state or watcher`, options, async t => {
    const h = await fixture(t), repo = await h.repo('project'), ws = workspace(repo);
    let builds = 0; const engine = h.engine(async args => { builds++; return h.result(args); }); await engine.init();
    const entered = h.deferred(), release = h.deferred(), cache = path.join(engine.cacheRoot, workspaceKey(ws.id));
    h.intercept(stage, async (original, target, ...args) => {
      if (target === (stage === 'mkdir' ? cache : path.join(cache, 'last-good.json'))) { entered.resolve(); await release.promise; }
      return original(target, ...args);
    });
    const ensuring = engine.ensure(ws), rejected = assert.rejects(ensuring, /按图寻源插件已卸载/);
    await entered.promise; engine.dispose(); release.resolve(); await rejected;
    assert.equal(engine.states.size, 0); assert.equal(h.intervals.size, 0);
    assert.equal(h.activeWatchers.length, 0); assert.equal(h.watchers.length, 0); assert.equal(builds, 0);
  });
}

test('concurrent ensure/bind/ensure linearizes to one final state and closes the superseded state', options, async t => {
  const h = await fixture(t), firstRoot = await h.repo('first'), nextRoot = await h.repo('next');
  const engine = h.engine(); await engine.init(); const ws = workspace(firstRoot);
  const entered = h.deferred(), release = h.deferred(), original = engine.prepare.bind(engine); let preparations = 0;
  t.mock.method(engine, 'prepare', async (...args) => {
    preparations++; if (preparations === 1) { entered.resolve(); await release.promise; }
    return original(...args);
  });
  const first = engine.ensure(ws); await entered.promise;
  const binding = engine.bind(ws, nextRoot), next = engine.ensure(ws), duplicate = engine.ensure(ws);
  release.resolve();
  const [old, bound, ensured, same] = await Promise.all([first, binding, next, duplicate]);
  await bound.task;
  assert.equal(preparations, 2); assert.equal(old.root, firstRoot); assert.equal(old.closed, true); assert.equal(old.abort.signal.aborted, true);
  assert.equal(bound.root, nextRoot); assert.equal(ensured, bound); assert.equal(same, bound);
  assert.equal(engine.states.size, 1); assert.equal(engine.states.get(ws.id), bound); assert.equal(bound.state, 'idle');
  assert.equal(h.activeWatchers.length, 1); assert.equal(h.activeWatchers[0].directory, bound.gitdir);
});

test('bind aborts and awaits old work without starting analysis for the new binding', options, async t => {
  const h = await fixture(t), oldRoot = await h.repo('old'), newRoot = await h.repo('new');
  const entered = h.deferred(), aborted = h.deferred(), allowShutdown = h.deferred(), events = [];
  let active = 0, peak = 0;
  const engine = h.engine(async args => {
    active++; peak = Math.max(peak, active); events.push(`start:${args.root}`);
    try {
      if (args.root === oldRoot) {
        const abort = () => aborted.resolve(); args.signal.addEventListener('abort', abort, { once: true }); entered.resolve();
        try { await aborted.promise; await allowShutdown.promise; throw new DOMException('fixture cancellation', 'AbortError'); }
        finally { args.signal.removeEventListener('abort', abort); }
      }
      return await h.result(args);
    } finally { events.push(`end:${args.root}`); active--; }
  });
  await engine.init(); const ws = workspace(oldRoot), old = await engine.ensure(ws); engine.start(old); await entered.promise;
  let resolved = false; const binding = engine.bind(ws, newRoot).then(state => { resolved = true; return state; });
  await aborted.promise;
  assert.equal(old.abort.signal.aborted, true); assert.equal(old.closed, true); assert.equal(resolved, false);
  assert.equal(engine.states.get(ws.id), old); assert.equal(active, 1); assert.equal(events.length, 1); assert.equal(h.activeWatchers.length, 0);
  const ensuring = engine.ensure(ws); allowShutdown.resolve();
  const bound = await binding; assert.equal(await ensuring, bound); await bound.task;
  assert.equal(peak, 1); assert.equal(active, 0); assert.equal(bound.state, 'idle');
  assert.deepEqual(events, [`start:${oldRoot}`, `end:${oldRoot}`], 'binding alone never analyzes the new root');
});

test('failed binding persistence leaves the previous graph live and a later bind can retry', options, async t => {
  const h = await fixture(t), oldRoot = await h.repo('old'), newRoot = await h.repo('new'), engine = h.engine();
  await engine.init(); const ws = workspace(oldRoot), old = await engine.ensure(ws); engine.start(old); await old.task;
  const graph = old.graphPath, restore = h.intercept('rename', async (original, from, to) => {
    if (to === path.join(engine.cacheRoot, 'bindings.json')) throw Object.assign(new Error('fixture EIO'), { code: 'EIO' });
    return original(from, to);
  });
  await assert.rejects(engine.bind(ws, newRoot), /fixture EIO/);
  assert.equal(engine.states.get(ws.id), old); assert.equal(old.state, 'current'); assert.equal(old.graphPath, graph);
  assert.equal(old.closed, undefined); assert.equal(old.abort.signal.aborted, false); assert.equal(h.activeWatchers.length, 1);
  assert.equal(Object.hasOwn(engine.bindings, ws.id), false);
  restore(); const bound = await engine.bind(ws, newRoot); await bound.task;
  assert.equal(bound.root, newRoot); assert.equal(bound.state, 'idle'); assert.equal(old.closed, true);
  assert.equal(JSON.parse(await fs.readFile(path.join(engine.cacheRoot, 'bindings.json'), 'utf8'))[ws.id], newRoot);
});

test('bindings for different workspaces use one persistence chain and retain both updates', options, async t => {
  const h = await fixture(t), rootA = await h.repo('a'), rootB = await h.repo('b'), engine = h.engine(); await engine.init();
  const entered = h.deferred(), release = h.deferred(), secondQueued = h.deferred(); let calls = 0, active = 0, peak = 0, queued = 0;
  const save = engine.saveBindings.bind(engine);
  t.mock.method(engine, 'saveBindings', (...args) => { const value = save(...args); if (++queued === 2) secondQueued.resolve(); return value; });
  h.intercept('writeFile', async (original, target, ...args) => {
    if (!String(target).startsWith(path.join(engine.cacheRoot, 'bindings.json.'))) return original(target, ...args);
    active++; peak = Math.max(peak, active); calls++;
    try { if (calls === 1) { entered.resolve(); await release.promise; } return await original(target, ...args); }
    finally { active--; }
  });
  const first = engine.bind(workspace(rootA, 'a'), rootA); await entered.promise;
  const second = engine.bind(workspace(rootB, 'b'), rootB); await secondQueued.promise;
  assert.equal(calls, 1); assert.equal(active, 1); release.resolve();
  const states = await Promise.all([first, second]); await Promise.all(states.map(state => state.task));
  assert.equal(peak, 1); assert.equal(calls, 2); assert.equal(active, 0);
  assert.deepEqual(JSON.parse(await fs.readFile(path.join(engine.cacheRoot, 'bindings.json'), 'utf8')), { a: rootA, b: rootB });
  assert.ok(states.every(state => state.state === 'idle' && !state.running));
});

test('a failed workspace bind cannot be persisted by another workspace queued ahead of it', options, async t => {
  const h = await fixture(t), rootA = await h.repo('a'), oldRootB = await h.repo('b-old'), newRootB = await h.repo('b-new'), engine = h.engine();
  await engine.init(); const wsB = workspace(oldRootB, 'b'), oldB = await engine.bind(wsB, oldRootB); await oldB.task;
  const release = h.deferred(), firstQueued = h.deferred(), bothQueued = h.deferred(); engine.bindingWrite = release.promise;
  const save = engine.saveBindings.bind(engine); let queued = 0, renames = 0;
  t.mock.method(engine, 'saveBindings', (...args) => { const value = save(...args); if (++queued === 1) firstQueued.resolve(); if (queued === 2) bothQueued.resolve(); return value; });
  h.intercept('rename', async (original, from, to) => {
    if (to === path.join(engine.cacheRoot, 'bindings.json') && ++renames === 2) throw new Error('fixture second transaction failure');
    return original(from, to);
  });
  const bindingA = engine.bind(workspace(rootA, 'a'), rootA); await firstQueued.promise;
  const bindingB = engine.bind(wsB, newRootB), rejected = assert.rejects(bindingB, /fixture second transaction failure/);
  await bothQueued.promise; release.resolve();
  const stateA = await bindingA; await rejected; await stateA.task;
  assert.equal(engine.states.get('b'), oldB); assert.equal(oldB.closed, undefined); assert.equal(engine.bindings.b, oldRootB);
  const saved = JSON.parse(await fs.readFile(path.join(engine.cacheRoot, 'bindings.json'), 'utf8'));
  assert.deepEqual(saved, { a: rootA, b: oldRootB });
});

for (const stage of ['writeFile']) {
  test(`HEAD/revision changes while last-good ${stage} awaits still drain to the latest current graph`, options, async t => {
    const h = await fixture(t), repo = await h.repo('project'), commits = [], engine = h.engine(async args => { commits.push(args.commit); return h.result(args); });
    await engine.init(); const entered = h.deferred(), release = h.deferred(); let blocked = false;
    h.intercept(stage, async (original, ...args) => {
      const result = await original(...args);
      const relevant = stage === 'writeFile' ? /^last-good\..+\.tmp$/.test(path.basename(String(args[0]))) : path.basename(String(args[1])) === 'last-good.json';
      if (relevant && !blocked) { blocked = true; entered.resolve(); await release.promise; }
      return result;
    });
    const state = await engine.ensure(workspace(repo));
    Object.assign(state, { analyzedCommit: state.desiredCommit, graphPath: path.join(state.cache, 'previous.html') });
    engine.start(state); await entered.promise;
    await engine.savePreferences(state, { autoIncrementalUpdate: true });
    const firstCommit = state.desiredCommit, latest = await h.commit(repo, 'newer'); await engine.reconcile(state);
    assert.notEqual(latest, firstCommit); assert.equal(state.state, 'analyzing'); assert.equal(state.desiredCommit, firstCommit);assert.equal(state.queuedCommit,latest); assert.equal(state.running, true);
    assert.equal(state.analyzedCommit, firstCommit);
    release.resolve(); while (state.running) await state.task;
    assert.equal(state.state, 'current'); assert.equal(state.analyzedCommit, latest); assert.equal(state.desiredCommit, latest); assert.equal(state.running, false);
    assert.deepEqual(commits, [firstCommit, latest]);
    const saved = JSON.parse(await fs.readFile(path.join(state.cache, 'last-good.json'), 'utf8'));
    assert.equal(saved.analyzedCommit, latest); assert.equal(saved.buildId, state.buildId); assert.equal(engine.status(state).stale, false);
  });
}

test('dispose during a pending publication cannot publish a graph or leave watchers/timers alive', options, async t => {
  const h = await fixture(t), repo = await h.repo('project'), engine = h.engine(); await engine.init();
  const entered = h.deferred(), release = h.deferred(); let blocked = false;
  h.intercept('writeFile', async (original, target, ...args) => {
    const result = await original(target, ...args);
    if (/^last-good\..+\.tmp$/.test(path.basename(String(target))) && !blocked) { blocked = true; entered.resolve(); await release.promise; }
    return result;
  });
  const state = await engine.ensure(workspace(repo)); engine.start(state); await entered.promise;
  engine.dispose(); release.resolve(); while (state.running) await state.task;
  assert.equal(state.closed, true); assert.equal(state.running, false); assert.equal(state.abort.signal.aborted, true);
  assert.equal(state.analyzedCommit, null); assert.equal(state.graphPath, null);
  assert.equal(h.activeWatchers.length, 0); assert.equal(h.intervals.size, 0);
  await assert.rejects(fs.access(path.join(state.cache, 'last-good.json')));
});
