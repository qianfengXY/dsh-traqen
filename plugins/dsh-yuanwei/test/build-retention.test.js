import test from 'node:test';
import assert from 'node:assert/strict';
import fsSync from 'node:fs';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { claimBuild, pruneBuilds, isBuildLeaseName, ACTIVE_PREFIX, RETENTION_GATE, RETENTION_GRACE_MS, RETENTION_MAX_ENTRIES, RETENTION_YIELD_EVERY } from '../build-retention.js';

async function fixture(t) {
  const root = await fs.realpath(await fs.mkdtemp(path.join(os.tmpdir(), 'retention-')));
  async function writable(file) { const s = await fs.lstat(file); if (!s.isDirectory() || s.isSymbolicLink()) return; await fs.chmod(file, 0o700); for (const name of await fs.readdir(file)) await writable(path.join(file, name)); }
  t.after(async () => { await writable(root); await fs.rm(root, { recursive: true, force: true }); });
  const cache = path.join(root, 'cache'); await fs.mkdir(cache, { mode: 0o700 });
  const now = Date.now();
  const old = async (directory, age = 3600000) => { const time = new Date(now - age); await fs.utimes(directory, time, time); };
  const build = async (name, age = 3600000) => { const directory = path.join(cache, name); await fs.mkdir(directory, { mode: 0o700 }); await fs.writeFile(path.join(directory, 'artifact.json'), '{}', { mode: 0o600 }); await old(directory, age); return directory; };
  const pointer = async (name, buildId) => fs.writeFile(path.join(cache, name), JSON.stringify({ buildId }), { mode: 0o600 });
  const recent = async () => { await build('build-recent-a', 1200000); await build('build-recent-b', 1201000); };
  return { root, cache, now, old, build, pointer, recent };
}
const disabled = process.platform === 'win32';
async function assertUnclaimed(claim) {
  assert.equal(claim.supported, false);
  assert.equal(claim.reason, 'windows-auto-prune-disabled');
  assert.equal(claim.marker, null);
  assert.equal(claim.token, null);
  assert.equal(await claim.release(), false);
}
const exists = async file => { try { await fs.lstat(file); return true; } catch (e) { if (e.code === 'ENOENT') return false; throw e; } };

test('keeps pointer targets, newest two others and at least ten minutes of grace', async t => {
  const f = await fixture(t); await f.recent();
  await f.build('build-pointer'); await f.pointer('last-good.json', 'build-pointer');
  await f.build('build-ai'); await f.pointer('ai-last-good.json', 'build-ai');
  await f.build('build-young', RETENTION_GRACE_MS - 1);
  await f.build('build-old');
  const removed = await pruneBuilds(f.cache, [], { now: f.now, minAgeMs: 0, keepRecent: 0 });
  if (disabled) {
    assert.deepEqual(removed, []);
    for (const id of ['build-old', 'build-recent-b']) assert.ok(await exists(path.join(f.cache, id)));
  } else assert.deepEqual(removed.sort(), ['build-old', 'build-recent-b']);
  for (const name of ['build-pointer', 'build-ai', 'build-young', 'build-recent-a']) assert.ok(await exists(path.join(f.cache, name)));
});

test('T94b retention protects large pointer targets and stops above 2 MiB', async t => {
  const f = await fixture(t); await f.recent(); await f.build('build-unused');
  for (const [name, buildId, size] of [['last-good.json', 'build-code', 225217], ['ai-last-good.json', 'build-ai', 87587]]) {
    await f.build(buildId);
    await fs.writeFile(path.join(f.cache, name), JSON.stringify({buildId}).padEnd(size), {mode:0o600});
  }
  assert.deepEqual(await pruneBuilds(f.cache, [], {now:f.now}), disabled ? [] : ['build-unused']);
  if (disabled) assert.ok(await exists(path.join(f.cache, 'build-unused')));
  await f.build('build-keep');
  const file = path.join(f.cache, 'ai-last-good.json');
  const pointer = JSON.stringify({buildId:'build-ai'}).padEnd(2 * 1024 * 1024);
  await fs.writeFile(file, pointer + ' ');
  assert.deepEqual(await pruneBuilds(f.cache, [], {now:f.now}), []);
  await fs.writeFile(file, pointer);
  assert.deepEqual(await pruneBuilds(f.cache, [], {now:f.now}), disabled ? [] : ['build-keep']);
  if (disabled) assert.ok(await exists(path.join(f.cache, 'build-keep')));
});

test('cross-instance markers protect long-running work and release owns only its token', async t => {
  const f = await fixture(t); await f.recent(); const directory = await f.build('build-worker');
  const other = await import(new URL('../build-retention.js?independent-instance', import.meta.url).href);
  const first = await claimBuild(directory, { runId: 'model-long' }), second = await other.claimBuild(directory, { runId: 'verify-long' });
  if (disabled) { await assertUnclaimed(first); await assertUnclaimed(second); assert.deepEqual(await fs.readdir(directory), ['artifact.json']); return; }
  assert.ok(isBuildLeaseName(path.basename(first.marker))); await f.old(directory, 86400000);
  assert.deepEqual(await other.pruneBuilds(f.cache, [], { now: f.now }), []);
  assert.equal(await first.release(), true); assert.equal(await first.release(), false);
  await f.old(directory, 86400000); assert.deepEqual(await pruneBuilds(f.cache, [], { now: f.now }), []);
  assert.equal(await second.release(), true); await f.old(directory, 86400000);
  assert.deepEqual(await pruneBuilds(f.cache, [], { now: f.now }), ['build-worker']);
});

test('malformed active markers and any checkpoint are permanent conservative protection', async t => {
  const f = await fixture(t); await f.recent();
  for (const [id, marker] of [['build-marker', ACTIVE_PREFIX + 'unknown.json'], ['build-checkpoint', 'code-checkpoint.json'], ['build-future', 'future-checkpoint.blob'], ['build-other', 'model.active.marker']]) {
    const directory = await f.build(id); await fs.writeFile(path.join(directory, marker), 'not trusted JSON', { mode: 0o600 }); await f.old(directory, 86400000);
  }
  assert.deepEqual(await pruneBuilds(f.cache, [], { now: f.now }), []);
});

test('pointer and marker changes after candidate selection prevent deletion', async t => {
  const f = await fixture(t); await f.recent(); await f.build('build-pointer-race'); await f.build('build-marker-race');
  const removed = await pruneBuilds(f.cache, [], { now: f.now, async beforeDelete(directory) {
    if (directory.endsWith('build-pointer-race')) await f.pointer('last-good.json', 'build-pointer-race');
    else { await fs.writeFile(path.join(directory, ACTIVE_PREFIX + 'external.json'), '{}', { mode: 0o600 }); await f.old(directory); }
  } });
  assert.deepEqual(removed, []);
});

test('corrupt, duplicate-key, linked or oversized pointers fail closed for the whole pass', async t => {
  const f = await fixture(t); await f.recent(); await f.build('build-victim'); const file = path.join(f.cache, 'last-good.json');
  for (const text of ['{', '{}', '{"buildId":["build-victim"]}', '{"buildId":"build-a","\\u0062uildId":"build-b"}', '{"buildId":"build-other"}'.padEnd(2 * 1024 * 1024 + 1)]) {
    await fs.writeFile(file, text, { mode: 0o600 }); assert.deepEqual(await pruneBuilds(f.cache, [], { now: f.now }), []);
  }
  await fs.unlink(file); await fs.symlink(path.join(f.root, 'outside.json'), file);
  assert.deepEqual(await pruneBuilds(f.cache, [], { now: f.now }), []);
  assert.ok(await exists(path.join(f.cache, 'build-victim')));
});

test('preflight refuses symlink, hardlink and foreign-owned leaves without chmod or outside deletion', async t => {
  const f = await fixture(t); await f.recent();
  const outside = path.join(f.root, 'outside'); await fs.mkdir(outside, { mode: 0o700 }); const external = path.join(outside, 'keep.txt'); await fs.writeFile(external, 'keep', { mode: 0o600 }); await fs.chmod(outside, 0o500);
  const originalMode = (await fs.stat(outside)).mode & 0o777;
  const symlink = await f.build('build-symlink'); await fs.symlink(outside, path.join(symlink, 'snapshot')); await f.old(symlink);
  const hardlink = await f.build('build-hardlink'); await fs.link(external, path.join(hardlink, 'linked.txt')); await f.old(hardlink);
  const foreign = await f.build('build-foreign'), foreignFile = path.join(foreign, 'artifact.json'), actual = fsSync.lstatSync;
  const falsify = (file, s) => String(file) === foreignFile ? new Proxy(s, { get(target, key) { return key === 'uid' ? target.uid + 1n : Reflect.get(target, key); } }) : s;
  t.mock.method(fsSync, 'lstatSync', (file, options) => falsify(file, actual(file, options)));
  const asyncStat = fs.lstat; t.mock.method(fs, 'lstat', async (file, options) => falsify(file, await asyncStat(file, options)));
  assert.deepEqual(await pruneBuilds(f.cache, [], { now: f.now }), []);
  assert.equal(await fs.readFile(external, 'utf8'), 'keep'); assert.equal((await fs.stat(outside)).mode & 0o777, disabled ? originalMode : 0o500);
});

test('safe read-only snapshot directories are removed through owned descriptor chmod', async t => {
  const f = await fixture(t); await f.recent(); const directory = await f.build('build-readonly'), snapshot = path.join(directory, 'snapshot');
  await fs.mkdir(snapshot, { mode: 0o700 }); await fs.writeFile(path.join(snapshot, 'Small.java'), 'class Small {}', { mode: 0o444 }); await fs.chmod(snapshot, 0o555); await f.old(directory);
  assert.deepEqual(await pruneBuilds(f.cache, [], { now: f.now }), disabled ? [] : ['build-readonly']);
  if (disabled) assert.ok(await exists(path.join(f.cache, 'build-readonly')));
});

test('replaced or edited marker is never released by an old token', async t => {
  const f = await fixture(t); const directory = await f.build('build-claim'); const claim = await claimBuild(directory, { runId: 'first' });
  if (disabled) { await assertUnclaimed(claim); assert.deepEqual(await fs.readdir(directory), ['artifact.json']); return; }
  const bytes = await fs.readFile(claim.marker), aside = path.join(directory, 'saved-marker'); await fs.rename(claim.marker, aside); await fs.writeFile(claim.marker, bytes, { mode: 0o600 });
  assert.equal(await claim.release(), false); assert.ok(await exists(claim.marker));
  const second = await claimBuild(directory, { runId: 'second' }); await fs.writeFile(second.marker, '{}'); assert.equal(await second.release(), false); assert.ok(await exists(second.marker));
});

test('busy or unknown gates skip prune and cannot be silently reaped', async t => {
  const f = await fixture(t); await f.recent(); await f.build('build-victim'); const gate = path.join(f.cache, RETENTION_GATE);
  await fs.writeFile(gate, 'unknown', { mode: 0o600 });
  assert.deepEqual(await pruneBuilds(f.cache, [], { now: f.now }), []); assert.equal(await fs.readFile(gate, 'utf8'), 'unknown');
});

test('late checkpoint or nested symlink aborts deletion before touching outside permissions', async t => {
  const f = await fixture(t); await f.recent(); await f.build('build-checkpoint-race'); await f.build('build-link-race');
  const outside = path.join(f.root, 'outside'); await fs.mkdir(outside, { mode: 0o700 }); await fs.writeFile(path.join(outside, 'keep'), 'keep'); await fs.chmod(outside, 0o500);
  const originalMode = (await fs.stat(outside)).mode & 0o777;
  assert.deepEqual(await pruneBuilds(f.cache, [], { now: f.now, async beforeDelete(directory) {
    if (directory.endsWith('build-link-race')) await fs.symlink(outside, path.join(directory, 'snapshot'));
    else await fs.writeFile(path.join(directory, 'unknown-checkpoint'), 'malformed');
    await f.old(directory);
  } }), []);
  assert.equal((await fs.stat(outside)).mode & 0o777, disabled ? originalMode : 0o500); assert.equal(await fs.readFile(path.join(outside, 'keep'), 'utf8'), 'keep');
});

test('a replaced gate aborts pruning and is not removed by the old owner', async t => {
  const f = await fixture(t); await f.recent(); await f.build('build-victim'); const gate = path.join(f.cache, RETENTION_GATE);
  assert.deepEqual(await pruneBuilds(f.cache, [], { now: f.now, async beforeDelete() {
    await fs.rename(gate, path.join(f.cache, 'saved-gate')); await fs.writeFile(gate, 'replacement', { mode: 0o600 });
  } }), []);
  if (disabled) assert.equal(await exists(gate), false);
  else assert.equal(await fs.readFile(gate, 'utf8'), 'replacement');
  assert.ok(await exists(path.join(f.cache, 'build-victim')));
});

// Fail instead of waiting forever if pruning returns before the gate hook.
async function waitForGate(entered, pruning) {
  await Promise.race([entered, pruning.then(() => assert.fail('prune ended before beforeDelete'))]);
}

test('claim waits for pruning gate and refuses a build removed before acquisition', async t => {
  const f = await fixture(t); await f.recent(); const directory = await f.build('build-victim');
  let enter, proceed; const entered = new Promise(resolve => { enter = resolve; }), continuing = new Promise(resolve => { proceed = resolve; });
  const pruning = pruneBuilds(f.cache, [], { now: f.now, async beforeDelete() { enter(); await continuing; } });
  if (process.platform === 'win32') {
    assert.deepEqual(await pruning, []);
    assert.equal(await exists(path.join(f.cache, RETENTION_GATE)), false);
    assert.ok(await exists(directory));
    return;
  }
  await waitForGate(entered, pruning);
  const claiming = claimBuild(directory, { runId: 'too-late' });
  const rejected = assert.rejects(claiming, /ENOENT/);
  proceed(); assert.deepEqual(await pruning, ['build-victim']); await rejected;
  assert.equal(await exists(path.join(f.cache, RETENTION_GATE)), false);
});

test('Windows unsupported claims do not block analysis and automatic deletion is disabled', async t => {
  const platform = Object.getOwnPropertyDescriptor(process, 'platform');
  t.mock.method(fsSync, 'lstatSync', () => { throw Error('No filesystem operations allowed in unsupported mode'); });
  Object.defineProperty(process, 'platform', { ...platform, value: 'win32' });
  try {
    const claim = await claimBuild('/not-a-real-cache/build-test', { runId: 'windows' });
    assert.equal(claim.supported, false); assert.equal(claim.reason, 'windows-auto-prune-disabled');
    assert.equal(claim.token, null); assert.equal(claim.marker, null); assert.equal(await claim.release(), false);
    assert.deepEqual(await pruneBuilds('/not-a-real-cache'), []);
  } finally { Object.defineProperty(process, 'platform', platform); }
});

test('tiny multi-entry scan and deletion keep timer heartbeats alive without readdir', async t => {
  const f = await fixture(t); await f.recent(); const directory = await f.build('build-yield');
  for (let i = 0; i < RETENTION_YIELD_EVERY * 3; i++) await fs.writeFile(path.join(directory, `tiny-${i}`), 'x', { mode: 0o600 });
  await f.old(directory);
  let beats = 0, beatsBeforeDelete = 0;
  const timer = setInterval(() => beats++, 0);
  const syncRead = t.mock.method(fsSync, 'readdirSync', () => { throw Error('No bulk synchronous traversal'); });
  const asyncRead = t.mock.method(fs, 'readdir', async () => { throw Error('No bulk asynchronous traversal'); });
  try {
    assert.deepEqual(await pruneBuilds(f.cache, [], { now: f.now, beforeDelete() { beatsBeforeDelete = beats; } }), disabled ? [] : ['build-yield']);
    if (disabled) assert.ok(await exists(path.join(f.cache, 'build-yield')));
    if (disabled) { assert.equal(beatsBeforeDelete, 0); return; }
    assert.ok(beatsBeforeDelete > 0, 'timer ran during candidate scanning');
    assert.ok(beats > beatsBeforeDelete, 'timer ran during preflight/removal');
  } finally { clearInterval(timer); syncRead.mock.restore(); asyncRead.mock.restore(); }
});

test('production single-flight merges same-cache keeps and drops other-cache requests without queuing', async t => {
  const f = await fixture(t), other = await fixture(t); await f.recent(); await f.build('build-keep-late');
  let enter, proceed; const entered = new Promise(resolve => { enter = resolve; }), continuing = new Promise(resolve => { proceed = resolve; });
  let extraHooks = 0;
  const first = pruneBuilds(f.cache, [], { now: f.now, async beforeDelete() { enter(); await continuing; } });
  if (process.platform === 'win32') {
    assert.deepEqual(await first, []);
    assert.equal(await exists(path.join(f.cache, RETENTION_GATE)), false);
    assert.ok(await exists(path.join(f.cache, 'build-keep-late')));
    return;
  }
  await waitForGate(entered, first);
  const second = pruneBuilds(f.cache, ['build-keep-late'], { beforeDelete() { extraHooks++; } });
  assert.equal(first, second);
  assert.deepEqual(await pruneBuilds(other.cache, [], { beforeDelete() { extraHooks++; } }), []);
  proceed(); assert.deepEqual(await first, []); assert.equal(extraHooks, 0);
  assert.ok(await exists(path.join(f.cache, 'build-keep-late')));
  assert.equal(await exists(path.join(other.cache, RETENTION_GATE)), false);
  assert.deepEqual(await pruneBuilds(f.cache, [], { now: f.now }), ['build-keep-late']);
});

test('cache root enumeration has a fixed cap and closes its iterator on rejection', async t => {
  const f = await fixture(t); let yielded = 0, closed = false;
  const original = fs.opendir;
  t.mock.method(fs, 'opendir', async (directory, options) => {
    if (directory !== f.cache) return original(directory, options);
    assert.equal(options.bufferSize, RETENTION_YIELD_EVERY);
    return { async *[Symbol.asyncIterator]() { try { for (let i = 0; i < RETENTION_MAX_ENTRIES + 3; i++) { yielded++; yield { name: 'unrelated-metadata' }; } } finally { closed = true; } } };
  });
  let beats = 0; const timer = setInterval(() => beats++, 0);
  try { assert.deepEqual(await pruneBuilds(f.cache, [], { now: f.now }), []); if (!disabled) assert.ok(beats > 0, 'fixed yields run timers even when async filesystem mocks resolve immediately'); }
  finally { clearInterval(timer); }
  if (disabled) { assert.equal(yielded, 0); assert.equal(closed, false); return; }
  assert.equal(yielded, RETENTION_MAX_ENTRIES + 1); assert.equal(closed, true);
  assert.equal(await exists(path.join(f.cache, RETENTION_GATE)), false);
});

test('cache/build links and changed leaf identity fail closed', async t => {
  const f = await fixture(t); await f.recent(); const directory = await f.build('build-victim'); const alias = path.join(f.root, 'cache-alias'); await fs.symlink(f.cache, alias);
  assert.deepEqual(await pruneBuilds(alias, [], { now: f.now }), []);
  if (disabled) await assertUnclaimed(await claimBuild(path.join(alias, 'build-victim'), { runId: 'linked' }));
  else await assert.rejects(claimBuild(path.join(alias, 'build-victim'), { runId: 'linked' }));
  const outside = path.join(f.root, 'outside'); await fs.mkdir(outside); await fs.writeFile(path.join(outside, 'keep'), 'keep');
  assert.deepEqual(await pruneBuilds(f.cache, [], { now: f.now, async beforeDelete() { await fs.rename(directory, path.join(f.root, 'saved')); await fs.symlink(outside, directory); } }), []);
  assert.equal(await fs.readFile(path.join(outside, 'keep'), 'utf8'), 'keep');
});
