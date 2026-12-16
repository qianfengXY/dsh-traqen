import { sameOpen } from './open-identity.js';
import fs from 'node:fs/promises';
import { constants } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { createHash } from 'node:crypto';
import { isDeepStrictEqual } from 'node:util';
import { samePath } from './platform.js';
import { assertInstallFileAsync, assertPrivateFileAsync, assertNoReparseTreeAsync } from './private-cache.js';
import { setImmediate as yieldTurn } from 'node:timers/promises';

const PACKAGE = fileURLToPath(new URL('.', import.meta.url));
const JAVA = /^(?:[^/]+\/)*src\/(?:main|test)\/java\/.+\.java$/u;
const reject = () => { throw Error('Code assets rejected'); };
const MAX_TOTAL_BYTES = 1024n * 1024n * 1024n;
const MAX_ENTRIES = 100000;
const MAX_ELAPSED_MS = 30000;
const BUDGET_CODES = { bytes: 'CODE_ASSETS_BUDGET_BYTES', entries: 'CODE_ASSETS_BUDGET_ENTRIES', elapsed: 'CODE_ASSETS_BUDGET_ELAPSED' };
export function codeAssetsBudgetReason(error) {
  return Object.entries(BUDGET_CODES).find(([, code]) => error?.code === code)?.[0] ?? null;
}
export function createCodeAssetsBudget() {
  const started = performance.now(); let bytes = 0n, entries = 0;
  const fail = kind => { throw Object.assign(Error('Code assets validation budget exceeded'), { code: BUDGET_CODES[kind] }); };
  const check = () => { if (performance.now() - started >= MAX_ELAPSED_MS) fail('elapsed'); };
  return {
    check,
    remainingMs() { const elapsed = performance.now() - started; if (elapsed >= MAX_ELAPSED_MS) fail('elapsed'); return Math.max(1, Math.floor(MAX_ELAPSED_MS - elapsed)); },
    reserveBytes(count) { check(); bytes += count; if (bytes > MAX_TOTAL_BYTES) fail('bytes'); },
    entry() { check(); if (++entries > MAX_ENTRIES) fail('entries'); }
  };
}
const stamp = (s, directory = false) => [s.dev, s.ino, s.mode, s.uid, s.gid,
  ...(directory ? [] : [s.nlink, s.size, s.mtimeNs, s.ctimeNs])];
const equal = (a, b) => isDeepStrictEqual(a, b);
async function checkpoint(limits) {
  limits.check(); await yieldTurn(); limits.check();
}
// Preserve Python's UTF-8 path ordering and canonical compact JSON bytes without
// a large synchronous Array.sort/JSON.stringify/hash on the Host event loop.
async function snapshotDigest(rows, limits) {
  let source = [], target = new Array(rows.length), operations = 0;
  for (const row of rows) {
    source.push({ row, key: Buffer.from(row[0]) });
    if (++operations % 256 === 0) await checkpoint(limits);
  }
  for (let width = 1; width < source.length; width *= 2) {
    for (let start = 0; start < source.length; start += 2 * width) {
      const middle = Math.min(start + width, source.length), end = Math.min(start + 2 * width, source.length);
      let left = start, right = middle;
      for (let out = start; out < end; out++) {
        target[out] = right >= end || left < middle && Buffer.compare(source[left].key, source[right].key) <= 0 ? source[left++] : source[right++];
        if (++operations % 256 === 0) await checkpoint(limits);
      }
    }
    [source, target] = [target, source];
  }
  const hash = createHash('sha256'); hash.update('[');
  for (let i = 0; i < source.length; i++) {
    if (i) hash.update(',');
    hash.update(JSON.stringify(source[i].row));
    if (++operations % 256 === 0) await checkpoint(limits);
  }
  hash.update(']'); await checkpoint(limits);
  return hash.digest('hex');
}
async function metadata(bytes, limits) {
  // Only bounded metadata (<=2 MiB), never index/facts/fingerprints payloads.
  await checkpoint(limits);
  const text = new TextDecoder('utf-8', { fatal: true }).decode(bytes), value = JSON.parse(text), stack = [];
  let tokens = 0;
  // JSON.parse validates grammar; this bounded token pass additionally rejects
  // duplicate object keys, matching fingerprint_bundle._json (including escapes).
  for (const [token] of text.matchAll(/"(?:\\.|[^"\\])*"|[{}\[\],:]/g)) {
    if (++tokens % 256 === 0) await checkpoint(limits);
    const top = stack.at(-1);
    if (token === '{' || token === '[') stack.push(token === '{' ? { keys: new Set(), key: true } : {});
    else if (token === '}' || token === ']') stack.pop();
    else if (token === ',' && top?.keys) top.key = true;
    else if (token === ':' && top?.keys) top.key = false;
    else if (token.startsWith('"') && top?.key) {
      const key = JSON.parse(token); if (top.keys.has(key)) reject(); top.keys.add(key);
    }
  }
  return value;
}
const child = (base, target) => {
  const relative = path.relative(base, target);
  return relative !== '..' && !relative.startsWith(`..${path.sep}`) && !path.isAbsolute(relative) ? relative : null;
};
function ordinary(s, directory, owned = true) {
  if (s.isSymbolicLink() || (Number(s.fileAttributes ?? s.st_file_attributes ?? 0) & 0x400) ||
      (directory ? !s.isDirectory() : !s.isFile() || s.nlink !== 1n) ||
      (owned && typeof process.getuid === 'function' && s.uid !== BigInt(process.getuid()))) reject();
}

/** Read-only owned boundary. Aliases ABOVE it (macOS /var) are legitimate.
 * Detect ordinary replacement races; this is not authentication against hostile
 * same-UID writers. Windows cache DACLs are established by WorkspaceEngine.
 */
async function reader(cacheRoot, privateFiles = true, limits = createCodeAssetsBudget()) {
  limits.check();
  const raw = path.resolve(cacheRoot), initial = await fs.lstat(raw, { bigint: true });
  ordinary(initial, true, privateFiles);
  const root = await fs.realpath(raw), seen = new Map([[raw, { directory: true, identity: stamp(initial, true) }]]);
  let auditedTree = null; // This reader/validation operation only; never global.
  async function checked(value, directory = false) {
    const relative = child(raw, path.resolve(value)) ?? child(root, path.resolve(value));
    if (relative === null) reject();
    if (!privateFiles && !directory && process.platform === 'win32')
      await assertInstallFileAsync(raw, path.join(raw, relative), limits.remainingMs());
    let target = root;
    const parts = relative ? relative.split(path.sep) : [];
    for (let i = -1; i < parts.length; i++) {
      limits.check();
      if (i >= 0) target = path.join(target, parts[i]);
      const isDirectory = i < parts.length - 1 || directory;
      const stat = await fs.lstat(target, { bigint: true });
      ordinary(stat, isDirectory, privateFiles);
      if (!samePath(await fs.realpath(target), target)) reject();
      const identity = stamp(stat, isDirectory), previous = seen.get(target);
      if (previous && !equal(previous.identity, identity)) reject();
      seen.set(target, { directory: isDirectory, identity });
      if (privateFiles && !isDirectory && process.platform === 'win32' &&
          !(auditedTree && child(auditedTree, target) !== null)) await assertPrivateFileAsync(target, limits.remainingMs());
    }
    return { target, stat: await fs.lstat(target, { bigint: true }) };
  }
  async function auditSnapshot(value) {
    const { target } = await checked(value, true);
    if (process.platform === 'win32') {
      await assertNoReparseTreeAsync(root, target, limits.remainingMs()); // Native file ACL + owner + whole-tree reparse inventory.
      auditedTree = target;
    }
  }
  async function read(value, budget, allowEmpty = false, maxBytes = 64 * 1024 * 1024, consume) {
    const { target, stat } = await checked(value);
    if ((!allowEmpty && stat.size < 1n) || stat.size > BigInt(maxBytes) ||
        (budget !== undefined && stat.size > BigInt(budget))) reject();
    // Reserve the known size plus the EOF sentinel before opening: bounded
    // cumulative IO without collecting streaming payload bytes in memory.
    limits.reserveBytes(stat.size + 1n);
    const file = await fs.open(target, constants.O_RDONLY | (constants.O_NOFOLLOW ?? 0) | (constants.O_NONBLOCK ?? 0));
    try {
      const opened = await file.stat({ bigint: true });
      if (!sameOpen(stat, opened)) reject();
      const hash = createHash('sha256'), chunks = [], buffer = Buffer.alloc(64 * 1024);
      let total = 0n;
      while (total < stat.size) {
        limits.check();
        const length = Number(stat.size - total > BigInt(buffer.length) ? BigInt(buffer.length) : stat.size - total);
        const { bytesRead } = await file.read(buffer, 0, length, null);
        limits.check();
        if (!bytesRead) reject();
        const chunk = buffer.subarray(0, bytesRead); hash.update(chunk);
        if (budget !== undefined) chunks.push(Buffer.from(chunk));
        total += BigInt(bytesRead);
        if (consume) await consume(chunk);
        await checkpoint(limits); // Even cached/immediately-resolved IO must yield.
      }
      if ((await file.read(buffer, 0, 1, null)).bytesRead || !equal(stamp(opened), stamp(await file.stat({ bigint: true })))) reject();
      await checked(value);
      return { sha256: hash.digest('hex'), ...(budget !== undefined ? { bytes: Buffer.concat(chunks) } : {}) };
    } finally { await file.close(); }
  }
  async function json(value, budget = 65536) {
    const result = await read(value, budget);
    return { ...result, value: await metadata(result.bytes, limits) };
  }
  async function recheck() {
    for (const [target, { directory, identity }] of seen) {
      limits.check();
      const stat = await fs.lstat(target, { bigint: true }); ordinary(stat, directory, privateFiles);
      if (!equal(stamp(stat, directory), identity)) reject();
      if (target !== raw && !samePath(await fs.realpath(target), target)) reject();
    }
  }
  return { checked, read, json, recheck, auditSnapshot };
}

// Shared read-only primitives for parsed-only checkpoints. They do not authorize
// code reuse: validateCodeAssets remains the complete v4 admission boundary.
export { reader as createOwnedCodeReader, snapshotDigest as digestCodeRows, stamp as codeAssetStamp };

export async function currentAnalyzerIdentity(limits = createCodeAssetsBudget()) {
  const owned = await reader(PACKAGE, false, limits);
  const { value } = await owned.json(path.join(PACKAGE, 'runtime/manifest.json'));
  const jar = await owned.read(path.join(PACKAGE, 'runtime/traqen-java.jar'), undefined, false, 256 * 1024 * 1024);
  await owned.recheck();
  if (process.platform === 'win32' && value.jarSha256?.toLowerCase() !== jar.sha256) reject();
  if (typeof value.analyzerVersion !== 'string' || !value.analyzerVersion) reject();
  limits.check();
  return { analyzerVersion: value.analyzerVersion, jarSha256: jar.sha256 };
}

/** v4 fingerprint_bundle.py byte-integrity contract, with streaming large assets.
 * Only small metadata is parsed. Manifest digests seal index/facts/fingerprints;
 * their semantic validation remains the mandatory publication verifier's job.
 * No analyzer, Git subprocess, Python recompute, or live source traversal.
 */
export async function validateCodeAssets({ state, identity, analysisProfile }, limits = createCodeAssetsBudget()) {
  if (!identity || !/^[a-f0-9]{64}$/.test(identity.jarSha256 ?? '')) reject();
  const owned = await reader(state.cache, true, limits), directory = path.join(state.cache, state.buildId);
  await owned.checked(directory, true);
  await owned.auditSnapshot(path.join(directory, 'snapshot'));
  const { value: saved, bytes: raw } = await owned.json(path.join(state.cache, 'last-good.json'), 2 * 1024 * 1024);
  if (saved.root !== state.root || saved.buildId !== state.buildId || saved.analyzedCommit !== state.desiredCommit ||
      saved.analysisProfile !== analysisProfile || saved.analyzerVersion !== identity.analyzerVersion) reject();
  if (saved.analyzerIdentity && !equal(saved.analyzerIdentity, identity)) reject();
  if (!samePath(state.graphPath, path.join(directory, 'view.html'))) reject();
  await owned.read(path.join(directory, 'view.html'), undefined, false, 256 * 1024 * 1024);
  const { value: manifest } = await owned.json(path.join(directory, 'fingerprints-manifest.json'));
  const { value: proof, sha256: snapshotSourceSha256 } = await owned.json(path.join(directory, 'snapshot-source.json'));
  const root = await fs.realpath(state.root), gitRoot = await fs.realpath(state.gitRoot ?? state.root);
  const relative = child(gitRoot, root); if (relative === null) reject();
  const projectSubdir = relative.split(path.sep).join('/');
  const sourceIdentity = { root, gitRoot, projectSubdir, commit: state.desiredCommit };
  const expectedProof = { version: 1, root, commit: state.desiredCommit };
  if (projectSubdir || Object.hasOwn(proof, 'gitRoot')) expectedProof.gitRoot = gitRoot;
  if (projectSubdir || Object.hasOwn(proof, 'projectSubdir')) expectedProof.projectSubdir = projectSubdir;
  if (!equal(proof, expectedProof)) reject();
  const snapshot = path.join(directory, 'snapshot'), rows = [], snapshotDirectories = new Map();
  async function walk(folder, prefix = '') {
    const { target, stat: before } = await owned.checked(folder, true);
    snapshotDirectories.set(target, stamp(before));
    // Stream directory entries so an oversized directory is not materialized.
    const entries = await fs.opendir(target);
    for await (const entry of entries) {
      limits.entry();
      const name = entry.name;
      const filename = path.join(folder, name), relative = prefix + name;
      const info = await fs.lstat(filename, { bigint: true });
      await owned.checked(filename, info.isDirectory());
      if (info.isDirectory()) await walk(filename, relative + '/');
      else if (JAVA.test(relative)) {
        if (relative.split('/').includes('.git') || /[\\:]/.test(relative) || (projectSubdir && !relative.startsWith(projectSubdir + '/'))) reject();
        rows.push([relative, (await owned.read(filename, undefined, true)).sha256]);
      }
    }
    if (!equal(stamp(before), stamp(await fs.lstat(target, { bigint: true })))) reject();
  }
  await walk(snapshot); if (!rows.length) reject();
  const snapshotSha256 = await snapshotDigest(rows, limits);
  const packageReader = await reader(PACKAGE, false, limits);
  const expected = { version: 4, algorithm: 'SourceFingerprints-type-scope-v3',
    scopeImplementation: (await packageReader.read(path.join(PACKAGE, 'scope_signatures.py'))).sha256,
    jarSha256: identity.jarSha256,
    indexSha256: (await owned.read(path.join(directory, 'index.json'), undefined, false, 256 * 1024 * 1024)).sha256,
    sourceCommit: state.desiredCommit,
    sourceRulesSha256: (await packageReader.read(path.join(PACKAGE, 'source-rules.json'))).sha256,
    snapshotSha256, snapshotSourceSha256, sourceIdentity,
    outputSha256: (await owned.read(path.join(directory, 'fingerprints.json'))).sha256,
    fileFactsSha256: (await owned.read(path.join(directory, 'file-facts.json'))).sha256 };
  if (!equal(manifest, expected)) reject();
  await owned.recheck(); await packageReader.recheck();
  for (const [folder, before] of snapshotDirectories) if (!equal(before, stamp(await fs.lstat(folder, { bigint: true })))) reject();
  limits.check();
  return { saved, raw };
}
