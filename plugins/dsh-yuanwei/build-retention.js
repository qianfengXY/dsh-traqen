import { sameOpen } from './open-identity.js';
// Conservative owned-build retention. No expiry/reaping of claims or gates.
// All users must claim BEFORE reading/writing a build and release AFTER pointer publication.
// POSIX cooperating writers serialize through a private gate. This is not an adversarial
// same-UID namespace sandbox (Node has no portable unlinkat/openat directory-fd API).
// Crashes/unknown markers leave disk retained until explicit, verified manual recovery.
// Windows: automatic pruning is disabled together with claims, NOT analysis. Native ACL
// verification alone does not supply an equivalent deletion/claim identity protocol yet.
import fs from 'node:fs';
import fsAsync from 'node:fs/promises';
import { setImmediate as yieldTurn } from 'node:timers/promises';
import path from 'node:path';
import { randomUUID } from 'node:crypto';

export const BUILD_ID = /^build-[a-zA-Z0-9-]+$/;
export const ACTIVE_PREFIX = '.build-active-';
export const isBuildLeaseName = name => typeof name === 'string' && name.startsWith(ACTIVE_PREFIX) && name.endsWith('.json');
export const RETENTION_GATE = '.build-retention.lock';
export const RETENTION_GRACE_MS = 10 * 60_000;
export const RETENTION_KEEP_RECENT = 2;
export const MAX_POINTER_BYTES = 2 * 1024 * 1024;
export const POINTER_NAMES = Object.freeze(['last-good.json', 'ai-last-good.json']);
export const RETENTION_MAX_ENTRIES = 100000;
export const RETENTION_MAX_DEPTH = 64;
export const RETENTION_MAX_CANDIDATES = 1024;
export const RETENTION_YIELD_EVERY = 32;
const MAX_JSON = 65536, CLAIM_WAIT_MS = 2000;
let activePrune = null;
function scheduler() {
  let operations = 0;
  return async () => { if (++operations % RETENTION_YIELD_EVERY !== 0) return false; await yieldTurn(); return true; };
}
const FLAGS = fs.constants.O_RDONLY | (fs.constants.O_NOFOLLOW ?? 0) | (fs.constants.O_NONBLOCK ?? 0);
const stat = file => fs.lstatSync(file, { bigint: true });
const uid = () => { if (typeof process.getuid !== 'function') throw Error('Build ownership unavailable'); return BigInt(process.getuid()); };
const same = (a, b) => a.dev === b.dev && a.ino === b.ino && a.uid === b.uid && a.isDirectory() === b.isDirectory() && a.isFile() === b.isFile();
const unchanged = (a, b) => same(a, b) && a.size === b.size && a.mtimeNs === b.mtimeNs && a.ctimeNs === b.ctimeNs;
const protectedName = name => isBuildLeaseName(name) || /checkpoint/i.test(name) || /(?:^|[._-])active(?:$|[._-])/i.test(name);
function owned(s, root, directory = false) {
  if (s.isSymbolicLink() || s.uid !== uid() || s.dev !== root.dev || (s.mode & 0o022n)) throw Error('Unowned build entry');
  if (directory ? !s.isDirectory() : !s.isFile() || s.nlink !== 1n) throw Error('Unsafe build entry type/link count');
}
function cacheInfo(cache) {
  const root = path.resolve(cache), info = stat(root);
  if (fs.realpathSync(root) !== root || !info.isDirectory() || info.isSymbolicLink() || info.uid !== uid() || (info.mode & 0o077n)) throw Error('Private owned cache required');
  return { root, info };
}
function boundary(ctx) {
  const now = stat(ctx.root);
  if (!same(now, ctx.info) || (now.mode & 0o077n) || fs.realpathSync(ctx.root) !== ctx.root) throw Error('Cache boundary changed');
  owned(now, ctx.info, true);
}
function entry(ctx, file, directory = false) {
  boundary(ctx);
  const relative = path.relative(ctx.root, file);
  if (!relative || relative.startsWith('..') || path.isAbsolute(relative)) throw Error('Entry outside cache');
  let current = ctx.root;
  const parts = relative.split(path.sep);
  for (let i = 0; i < parts.length; i++) {
    current = path.join(current, parts[i]);
    const info = stat(current); owned(info, ctx.info, i < parts.length - 1 || directory);
    if (i === parts.length - 1) return info;
  }
}
function readSmall(ctx, file, expected, limit = MAX_JSON) {
  const before = entry(ctx, file);
  if (expected && !unchanged(before, expected) || before.size > BigInt(limit) || (before.mode & 0o077n)) throw Error('Invalid private metadata');
  const fd = fs.openSync(file, FLAGS);
  try {
    const opened = fs.fstatSync(fd, { bigint: true });
    if (!sameOpen(before, opened)) throw Error('Metadata changed');
    const buffer = Buffer.alloc(Number(before.size) + 1), length = fs.readSync(fd, buffer, 0, buffer.length, 0);
    if (BigInt(length) !== before.size || !unchanged(opened, fs.fstatSync(fd, { bigint: true })) || !unchanged(before, entry(ctx, file))) throw Error('Metadata changed');
    return buffer.subarray(0, length);
  } finally { fs.closeSync(fd); }
}
function strictJson(bytes) {
  const text = new TextDecoder('utf-8', { fatal: true, ignoreBOM: true }).decode(bytes), value = JSON.parse(text), stack = [];
  // JSON.parse alone silently accepts duplicate (including escaped) pointer keys.
  for (let i = 0; i < text.length; i++) {
    const c = text[i];
    if (c === '{' || c === '[') stack.push(c === '{' ? new Set() : null);
    else if (c === '}' || c === ']') stack.pop();
    else if (c === '"') {
      const start = i++;
      while (i < text.length && text[i] !== '"') { if (text[i] === '\\') i++; i++; }
      let next = i + 1; while (/\s/.test(text[next] ?? '') && next < text.length) next++;
      if (text[next] === ':') {
        const key = JSON.parse(text.slice(start, i + 1)), keys = stack.at(-1);
        if (!(keys instanceof Set) || keys.has(key)) throw Error('Duplicate pointer key');
        keys.add(key);
      }
    }
  }
  return value;
}
function pointers(ctx) {
  const keep = new Set();
  for (const name of POINTER_NAMES) {
    try {
      const value = strictJson(readSmall(ctx, path.join(ctx.root, name), undefined, MAX_POINTER_BYTES));
      if (!value || typeof value !== 'object' || Array.isArray(value) || typeof value.buildId !== 'string' || !BUILD_ID.test(value.buildId)) throw Error('Unknown pointer target');
      keep.add(value.buildId);
    } catch (error) { if (error.code !== 'ENOENT') throw error; }
  }
  return keep;
}
function acquireGate(ctx) {
  boundary(ctx);
  const file = path.join(ctx.root, RETENTION_GATE), bytes = Buffer.from(JSON.stringify({ version: 1, token: randomUUID() }));
  let fd;
  try { fd = fs.openSync(file, fs.constants.O_WRONLY | fs.constants.O_CREAT | fs.constants.O_EXCL | (fs.constants.O_NOFOLLOW ?? 0), 0o600); }
  catch (error) { if (error.code === 'EEXIST') return null; throw error; }
  let identity;
  try { fs.writeFileSync(fd, bytes); identity = fs.fstatSync(fd, { bigint: true }); } finally { fs.closeSync(fd); }
  const assertHeld = () => { if (!readSmall(ctx, file, identity).equals(bytes) || !same(entry(ctx, file), identity)) throw Error('Retention gate ownership changed'); };
  const release = () => {
    try { assertHeld(); fs.unlinkSync(file); return true; } catch { /* Unknown/replaced gate is never removed. */ }
    return false;
  };
  release.assertHeld = assertHeld;
  return release;
}
async function claimGate(ctx) {
  const deadline = performance.now() + CLAIM_WAIT_MS;
  do { const release = acquireGate(ctx); if (release) return release; await new Promise(resolve => setTimeout(resolve, 25)); } while (performance.now() < deadline);
  throw Error('Build retention gate busy; ownership not acquired');
}

/** Multiple independent consumers may claim a build; each release owns only its marker. */
export async function claimBuild(directory, { cacheRoot = path.dirname(directory), runId } = {}) {
  if (typeof runId !== 'string' || !runId || runId.length > 128 || /[\x00-\x1f\x7f]/.test(runId)) throw Error('Bounded runId required');
  if (process.platform === 'win32') return Object.freeze({ supported: false, reason: 'windows-auto-prune-disabled', token: null, marker: null, async release() { return false; } });
  const ctx = cacheInfo(cacheRoot), build = path.resolve(directory);
  if (path.dirname(build) !== ctx.root || !BUILD_ID.test(path.basename(build))) throw Error('Fixed build directory required');
  const unlock = await claimGate(ctx);
  let marker, identity, buildIdentity, bytes, token;
  try {
    unlock.assertHeld();
    buildIdentity = entry(ctx, build, true); token = randomUUID(); marker = path.join(build, ACTIVE_PREFIX + token + '.json');
    bytes = Buffer.from(JSON.stringify({ version: 1, token, runId }));
    const fd = fs.openSync(marker, fs.constants.O_WRONLY | fs.constants.O_CREAT | fs.constants.O_EXCL | (fs.constants.O_NOFOLLOW ?? 0), 0o600);
    try { fs.writeFileSync(fd, bytes); identity = fs.fstatSync(fd, { bigint: true }); } finally { fs.closeSync(fd); }
    if (!same(entry(ctx, build, true), buildIdentity) || !unchanged(entry(ctx, marker), identity)) throw Error('Build claim changed');
  } finally { unlock(); }
  let released = false;
  return Object.freeze({ supported: true, token, marker, async release() {
    if (released) return false;
    const releaseGate = await claimGate(ctx).catch(() => null);
    if (!releaseGate) return false;
    try {
      if (!same(entry(ctx, build, true), buildIdentity) || !readSmall(ctx, marker, identity).equals(bytes) || !same(entry(ctx, marker), identity)) return false;
      releaseGate.assertHeld(); fs.unlinkSync(marker); released = true; return true;
    } catch { return false; } finally { releaseGate(); }
  } });
}

async function inspectTree(ctx, build, tick) {
  const entries = []; let protectedEntry = false;
  async function visit(file, depth) {
    await tick();
    if (depth > RETENTION_MAX_DEPTH || ++ctx.visited > RETENTION_MAX_ENTRIES) throw Error('Build traversal limit');
    const info = await fsAsync.lstat(file, { bigint: true }); owned(info, ctx.info, info.isDirectory());
    entries.push({ file, info });
    if (!info.isDirectory()) return;
    const directory = await fsAsync.opendir(file, { bufferSize: RETENTION_YIELD_EVERY });
    for await (const child of directory) {
      await tick();
      // Contents/type/validity/age are irrelevant: even a malformed marker protects.
      if (protectedName(child.name)) { protectedEntry = true; return; }
      await visit(path.join(file, child.name), depth + 1);
      if (protectedEntry) return;
    }
  }
  await visit(build, 0);
  return { entries, protectedEntry };
}
function writableDirectory(ctx, file, expected) {
  if (!same(entry(ctx, file, true), expected)) throw Error('Directory identity changed');
  const fd = fs.openSync(file, FLAGS | (fs.constants.O_DIRECTORY ?? 0));
  try {
    const current = fs.fstatSync(fd, { bigint: true });
    if (!same(current, expected)) throw Error('Directory changed before chmod');
    owned(current, ctx.info, true);
    if (!(current.mode & 0o200n)) fs.fchmodSync(fd, 0o700); // fd-based: never follows a swapped symlink.
  } finally { fs.closeSync(fd); }
}
async function removeOwnedTree(ctx, build, expected, assertHeld, tick, explicit) {
  const second = await inspectTree(ctx, build, tick), name = path.basename(build);
  assertHeld();
  if (second.protectedEntry || !same(second.entries[0].info, expected) || explicit.has(name) || pointers(ctx).has(name)) return false;
  const stillUnreferenced = () => { assertHeld(); if (explicit.has(name) || pointers(ctx).has(name)) throw Error('Build became referenced during removal'); };
  // Full leaf review BEFORE changing any permissions or deleting anything.
  for (const { file, info } of second.entries) {
    if (await tick()) stillUnreferenced();
    if (info.isDirectory()) writableDirectory(ctx, file, info);
  }
  for (const { file, info } of second.entries.reverse()) {
    if (await tick()) stillUnreferenced();
    if (!same(entry(ctx, file, info.isDirectory()), info)) throw Error('Build changed during removal');
    // Keep each boundary check + destructive syscall in one short synchronous step.
    if (info.isDirectory()) fs.rmdirSync(file); else fs.unlinkSync(file);
  }
  return true;
}

/** One in-flight sweep per module, no queue. Same-cache callers share it; other caches retry later.
 * keepIds from overlapping callers are unioned, but consumers MUST acquire a claim before use:
 * an already-started deletion cannot be rolled back by a late keepIds-only call.
 */
export function pruneBuilds(cache, keepIds = [], options = {}) {
  if (process.platform === 'win32') return Promise.resolve([]); // Never delete without claims.
  let root, keep;
  try {
    root = path.resolve(cache); keep = new Set(keepIds);
    if (keep.size > RETENTION_MAX_ENTRIES || [...keep].some(id => id && (typeof id !== 'string' || !BUILD_ID.test(id)))) return Promise.resolve([]);
  } catch { return Promise.resolve([]); }
  if (activePrune) {
    if (activePrune.root !== root) return Promise.resolve([]);
    for (const id of keep) {
      if (activePrune.keep.size >= RETENTION_MAX_ENTRIES && !activePrune.keep.has(id)) { activePrune.cancelled = true; break; }
      activePrune.keep.add(id);
    }
    return activePrune.promise;
  }
  const state = { root, keep, cancelled: false, promise: null }; activePrune = state;
  state.promise = sweepBuilds(root, state, options).finally(() => { if (activePrune === state) activePrune = null; });
  return state.promise;
}

/** Unknown pointers/ownership fail closed. Grace and newest-two floors cannot be lowered. */
async function sweepBuilds(cache, state, { keepRecent = RETENTION_KEEP_RECENT, minAgeMs = RETENTION_GRACE_MS, now = Date.now(), beforeDelete } = {}) {
  let ctx, unlock; const removed = [], tick = scheduler(), explicit = state.keep;
  try {
    if (!Number.isFinite(now) || !Number.isFinite(minAgeMs) || !Number.isInteger(keepRecent)) return removed;
    ctx = cacheInfo(cache); ctx.visited = 0; unlock = acquireGate(ctx); if (!unlock) return removed;
    const referenced = pointers(ctx), candidates = [];
    const directory = await fsAsync.opendir(ctx.root, { bufferSize: RETENTION_YIELD_EVERY });
    let rootEntries = 0;
    for await (const child of directory) {
      await tick();
      if (++rootEntries > RETENTION_MAX_ENTRIES || state.cancelled) throw Error('Cache traversal limit');
      const name = child.name;
      if (!BUILD_ID.test(name) || explicit.has(name) || referenced.has(name)) continue;
      try {
        const target = path.join(ctx.root, name), info = entry(ctx, target, true), tree = await inspectTree(ctx, target, tick);
        if (!tree.protectedEntry) candidates.push({ name, directory: target, info, time: Number(info.mtimeMs) });
      } catch { /* Unknown leaf, links or ownership: preserve the entire build. */ }
      if (ctx.visited > RETENTION_MAX_ENTRIES || candidates.length > RETENTION_MAX_CANDIDATES) throw Error('Sweep traversal limit');
    }
    candidates.sort((a, b) => b.time - a.time || a.name.localeCompare(b.name));
    for (const candidate of candidates.slice(Math.max(RETENTION_KEEP_RECENT, keepRecent))) {
      await tick();
      if (state.cancelled || ctx.visited >= RETENTION_MAX_ENTRIES) break;
      if (explicit.has(candidate.name) || now - candidate.time < Math.max(RETENTION_GRACE_MS, minAgeMs)) continue;
      if (beforeDelete) await beforeDelete(candidate.directory); // Test/race hook; gate remains held.
      boundary(ctx); unlock.assertHeld();
      if (explicit.has(candidate.name) || pointers(ctx).has(candidate.name)) continue;
      try {
        const current = entry(ctx, candidate.directory, true);
        if (!same(current, candidate.info) || now - Number(current.mtimeMs) < Math.max(RETENTION_GRACE_MS, minAgeMs)) continue;
        if (await removeOwnedTree(ctx, candidate.directory, candidate.info, unlock.assertHeld, tick, explicit)) removed.push(candidate.name);
      } catch { /* Raced or unknown: no recursive force deletion, never follow links. */ }
    }
  } catch { /* Pointer/cache validation failed: retain everything not already safely removed. */ }
  finally { unlock?.(); }
  return removed;
}
