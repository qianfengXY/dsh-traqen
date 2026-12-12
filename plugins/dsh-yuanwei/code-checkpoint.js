// Indexed/prepared recovery receipts, never authorization to publish/reuse code.
// Host-provided identity is required on every lookup/adoption; marker contents are
// not a source of trusted repository/tool identity. No Java or source recomputation.
import fs from 'node:fs/promises';
import { constants } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { randomUUID } from 'node:crypto';
import { isDeepStrictEqual as equal } from 'node:util';
import { createOwnedCodeReader, createCodeAssetsBudget, codeAssetsBudgetReason,
  digestCodeRows, codeAssetStamp } from './code-assets.js';

const PACKAGE = fileURLToPath(new URL('.', import.meta.url));
const BUILD = /^build-[a-zA-Z0-9-]+$/;
const HEX = /^[a-f0-9]{64}$/;
const MARKER = 'code-checkpoint.json';
const JAVA = /^(?:[^/]+\/)*src\/(?:main|test)\/java\/.+\.java$/u;
const fail = () => { throw Error('Parsed code checkpoint rejected'); };
const inside = (root, target) => {
  const relative = path.relative(root, target);
  return relative !== '..' && !relative.startsWith('..' + path.sep) && !path.isAbsolute(relative) ? relative : null;
};
async function absent(file) {
  try { await fs.lstat(file); return false; } catch (error) { if (error.code === 'ENOENT') return true; throw error; }
}
export async function readCheckpointSourceRules(limits = createCodeAssetsBudget()) {
  const reader = await createOwnedCodeReader(PACKAGE, false, limits);
  const { value, sha256 } = await reader.json(path.join(PACKAGE, 'source-rules.json'), 65536);
  if (!value || typeof value !== 'object' || Array.isArray(value)) fail();
  await reader.recheck(); return { value, sha256 };
}
export async function checkpointSourceRulesIdentity(limits = createCodeAssetsBudget()) {
  return (await readCheckpointSourceRules(limits)).sha256;
}
async function trustedIdentity(identity, limits) {
  if (!identity || typeof identity.root !== 'string' || !path.isAbsolute(identity.root) ||
      typeof identity.gitRoot !== 'string' || !path.isAbsolute(identity.gitRoot) ||
      !/^[a-f0-9]{40}$/.test(identity.commit ?? '') || typeof identity.profile !== 'string' ||
      !identity.profile || identity.profile.length > 4096 || !HEX.test(identity.jarSha256 ?? '') ||
      !HEX.test(identity.sourceRulesSha256 ?? '')) fail();
  const root = await fs.realpath(identity.root), gitRoot = await fs.realpath(identity.gitRoot);
  const relative = inside(gitRoot, root); if (relative === null) fail();
  const projectSubdir = relative.split(path.sep).join('/');
  if (identity.projectSubdir !== projectSubdir || identity.sourceRulesSha256 !== await checkpointSourceRulesIdentity(limits)) fail();
  return { root, gitRoot, projectSubdir, commit: identity.commit, profile: identity.profile,
    jarSha256: identity.jarSha256, sourceRulesSha256: identity.sourceRulesSha256 };
}
function location(directory) {
  const target = path.resolve(directory); if (!BUILD.test(path.basename(target))) fail();
  return { directory: target, cache: path.dirname(target) };
}
async function unpublished(owned, cache, directory, publishedIds = []) {
  if (publishedIds.includes(path.basename(directory))) fail();
  // A rendered build may already have escaped into a pointer/history. Be
  // conservative even if current pointers have subsequently moved elsewhere.
  if (!await absent(path.join(directory, 'view.html'))) fail();
  for (const name of ['last-good.json', 'ai-last-good.json']) {
    const file = path.join(cache, name);
    if (await absent(file)) continue;
    const { value } = await owned.json(file, 2 * 1024 * 1024);
    if (!value || !BUILD.test(value.buildId ?? '')) fail();
    if (value.buildId === path.basename(directory)) fail();
  }
}
async function collect(directory, identity, limits, publishedIds = [], stage = 'indexed') {
  const { cache } = location(directory), owned = await createOwnedCodeReader(cache, true, limits);
  await owned.checked(directory, true);
  await owned.auditSnapshot(path.join(directory, 'snapshot'));
  await unpublished(owned, cache, directory, publishedIds);
  const files = [], directories = [], rows = [], stamps = new Map(); let totalBytes = 0n;
  async function asset(name, budget, allowEmpty = false, maxBytes = 64 * 1024 * 1024) {
    const file = path.join(directory, name), { stat } = await owned.checked(file);
    const read = budget ? await owned.json(file, budget) : await owned.read(file, undefined, allowEmpty, maxBytes);
    files.push(name); totalBytes += stat.size + 1n;
    return { bytes: Number(stat.size), sha256: read.sha256, ...(budget ? { value: read.value } : {}) };
  }
  const proof = await asset('snapshot-source.json', 65536);
  const expectedProof = { version: 1, root: identity.root, commit: identity.commit };
  if (identity.projectSubdir || Object.hasOwn(proof.value, 'gitRoot')) expectedProof.gitRoot = identity.gitRoot;
  if (identity.projectSubdir || Object.hasOwn(proof.value, 'projectSubdir')) expectedProof.projectSubdir = identity.projectSubdir;
  if (!equal(proof.value, expectedProof)) fail();
  const metadata = await asset('project-metadata.json', 2 * 1024 * 1024);
  const index = await asset('index.json', undefined, false, 256 * 1024 * 1024);
  let progress = null;
  if (!await absent(path.join(directory, 'analyzer-progress.json'))) progress = await asset('analyzer-progress.json', 2 * 1024 * 1024);
  const snapshot = path.join(directory, 'snapshot');
  let javaFiles = 0;
  async function walk(folder, prefix = '') {
    const { target, stat } = await owned.checked(folder, true); stamps.set(target, codeAssetStamp(stat));
    const entries = await fs.opendir(target);
    for await (const entry of entries) {
      limits.entry(); const relative = prefix + entry.name, filename = path.join(folder, entry.name);
      if (relative.split('/').includes('.git') || /[\\:]/.test(relative) || /[\r\n]/.test(relative)) fail();
      const info = await fs.lstat(filename, { bigint: true }); await owned.checked(filename, info.isDirectory());
      if (info.isDirectory()) {
        directories.push('snapshot/' + relative); rows.push([relative, 'directory']);
        await walk(filename, relative + '/');
      } else {
        // The exporter emits Java only. Reject unexpected config leaves without
        // reading their values rather than admitting an unsealed extra payload.
        if (!JAVA.test(relative) || (identity.projectSubdir && !relative.startsWith(identity.projectSubdir + '/'))) fail();
        const { sha256 } = await asset('snapshot/' + relative, undefined, true);
        rows.push([relative, sha256]); javaFiles++;
      }
    }
  }
  await walk(snapshot); if (!javaFiles) fail();
  const withoutValue = ({ bytes, sha256 }) => ({ bytes, sha256 });
  const assets = { index: withoutValue(index), proof: withoutValue(proof), metadata: withoutValue(metadata),
    progress: progress && withoutValue(progress), snapshotSha256: await digestCodeRows(rows, limits) };
  let packageReader = null, verificationBytes = 0n;
  if (stage === 'prepared') {
    const manifest = await asset('fingerprints-manifest.json', 65536);
    const facts = await asset('file-facts.json');
    const fingerprints = await asset('fingerprints.json');
    const summary = await asset('index-summary.json', 65536), value = summary.value;
    if (!value || Object.keys(value).sort().join(',') !== 'analyzerVersion,edgeCount,nodeCount,projectBoundaryWarnings,sourceCommit,version' ||
        value.version !== 1 || value.sourceCommit !== identity.commit || !Number.isSafeInteger(value.nodeCount) || value.nodeCount < 0 ||
        !Number.isSafeInteger(value.edgeCount) || value.edgeCount < 0 || typeof value.analyzerVersion !== 'string' ||
        value.analyzerVersion.length > 256 || !Array.isArray(value.projectBoundaryWarnings) || value.projectBoundaryWarnings.length > 2) fail();
    packageReader = await createOwnedCodeReader(PACKAGE, false, limits);
    const scope = path.join(PACKAGE, 'scope_signatures.py');
    verificationBytes = (await packageReader.checked(scope)).stat.size + 1n;
    const expected = { version: 4, algorithm: 'SourceFingerprints-type-scope-v3',
      scopeImplementation: (await packageReader.read(scope)).sha256,
      jarSha256: identity.jarSha256, indexSha256: index.sha256, sourceCommit: identity.commit,
      sourceRulesSha256: identity.sourceRulesSha256,
      snapshotSha256: await digestCodeRows(rows.filter(row => row[1] !== 'directory'), limits),
      snapshotSourceSha256: proof.sha256,
      sourceIdentity: { root: identity.root, gitRoot: identity.gitRoot, projectSubdir: identity.projectSubdir, commit: identity.commit },
      outputSha256: fingerprints.sha256, fileFactsSha256: facts.sha256 };
    if (!equal(manifest.value, expected)) fail();
    assets.prepared = { manifest: withoutValue(manifest), facts: withoutValue(facts), fingerprints: withoutValue(fingerprints), summary: withoutValue(summary) };
  }
  async function recheck() {
    await unpublished(owned, cache, directory, publishedIds); await owned.recheck();
    await packageReader?.recheck();
    for (const [folder, before] of stamps) if (!equal(before, codeAssetStamp(await fs.lstat(folder, { bigint: true })))) fail();
    limits.check();
  }
  await recheck(); return { assets, owned, files, directories, recheck, totalBytes, verificationBytes };
}
async function marker(directory, owned) {
  await owned.auditSnapshot(path.join(directory, 'snapshot'));
  const { value } = await owned.json(path.join(directory, MARKER), 65536);
  if (!value || Object.keys(value).sort().join(',') !== 'assets,createdAt,identity,stage,version' ||
      value.version !== 2 || !['indexed', 'prepared'].includes(value.stage) || !Number.isSafeInteger(value.createdAt) || value.createdAt < 0) fail();
  return value;
}
async function validate(directory, identity, limits, publishedIds) {
  const { cache } = location(directory), reader = await createOwnedCodeReader(cache, true, limits);
  const value = await marker(directory, reader);
  if (!equal(value.identity, identity)) fail();
  const proof = await collect(directory, identity, limits, publishedIds, value.stage);
  if (!equal(value.assets, proof.assets)) fail();
  await reader.recheck(); return { ...proof, value, markerReader: reader };
}
async function write(directory, identity, limits, expectedAssets, stage = 'indexed') {
  const proof = await collect(directory, identity, limits, [], stage);
  if (expectedAssets && !equal(proof.assets, expectedAssets)) fail();
  const value = { version: 2, stage, identity, assets: proof.assets, createdAt: Date.now() };
  const target = path.join(directory, MARKER), temp = path.join(directory, `${MARKER}.${randomUUID()}.tmp`);
  // Only a fully validated preparation can atomically upgrade the same raw
  // checkpoint. Leave the old indexed receipt intact if preparation fails.
  let previous = null;
  if (!await absent(target)) {
    if (stage !== 'prepared') fail();
    previous = await createOwnedCodeReader(location(directory).cache, true, limits);
    const old = await marker(directory, previous), base = { ...proof.assets }; delete base.prepared;
    if (!equal(old.identity, identity) || !equal(old.assets, old.stage === 'indexed' ? base : proof.assets)) fail();
  }
  let handle;
  try {
    handle = await fs.open(temp, constants.O_WRONLY | constants.O_CREAT | constants.O_EXCL | (constants.O_NOFOLLOW ?? 0), 0o600);
    await handle.writeFile(JSON.stringify(value)); await handle.close(); handle = null;
    await proof.recheck();
    if (previous) await previous.recheck();
    else if (!await absent(target)) fail();
    await fs.rename(temp, target);
  } finally {
    await handle?.close(); await fs.unlink(temp).catch(() => {});
  }
  return value;
}
// Call only after successful publication (or before forking a published build).
// Fixed owned marker only; never recurse, follow links, or delete parse artifacts.
export async function retireCodeCheckpoint(directory) {
  const where = location(directory), file = path.join(where.directory, MARKER);
  const owned = await createOwnedCodeReader(where.cache);
  await owned.checked(where.directory, true);
  if (await absent(file)) return false;
  await owned.auditSnapshot(path.join(where.directory, 'snapshot'));
  await owned.read(file, 65536); await owned.recheck();
  await fs.unlink(file); return true;
}
export async function writeCodeCheckpoint(directory, identity, { prepared = false } = {}) {
  if (typeof prepared !== 'boolean') fail();
  const limits = createCodeAssetsBudget(), trusted = await trustedIdentity(identity, limits);
  return write(location(directory).directory, trusted, limits, undefined, prepared ? 'prepared' : 'indexed');
}
export async function findCodeCheckpoint(cache, identity, publishedIds = []) {
  const limits = createCodeAssetsBudget(), trusted = await trustedIdentity(identity, limits);
  const owned = await createOwnedCodeReader(cache, true, limits), candidates = [];
  const { target } = await owned.checked(cache, true), entries = await fs.opendir(target);
  for await (const entry of entries) {
    limits.entry();
    if (!BUILD.test(entry.name) || !entry.isDirectory() || entry.isSymbolicLink() || publishedIds.includes(entry.name)) continue;
    const directory = path.join(target, entry.name);
    try {
      const value = await marker(directory, owned);
      if (!equal(value.identity, trusted)) continue;
      if (candidates.length >= 128) throw Object.assign(Error('Code assets validation budget exceeded'), { code: 'CODE_ASSETS_BUDGET_ENTRIES' });
      candidates.push({ directory, createdAt: value.createdAt });
    } catch (error) { if (codeAssetsBudgetReason(error)) throw error; }
  }
  await owned.recheck(); candidates.sort((a, b) => b.createdAt - a.createdAt);
  for (const { directory } of candidates) {
    try {
      const proof = await validate(directory, trusted, limits, publishedIds);
      return { directory, value: proof.value, identity: trusted };
    } catch (error) { if (codeAssetsBudgetReason(error)) throw error; }
  }
  return null;
}
export async function adoptCodeCheckpoint(from, to, identity) {
  // Passing the complete find result is supported; a bare source path requires
  // the same explicit Host identity as lookup. Never trust identity from disk.
  if (typeof from === 'object' && from) { identity ??= from.identity; from = from.directory; }
  const limits = createCodeAssetsBudget(), trusted = await trustedIdentity(identity, limits);
  const source = location(from), destination = location(to);
  if (await fs.realpath(source.cache) !== await fs.realpath(destination.cache) || source.directory === destination.directory) fail();
  const proof = await validate(source.directory, trusted, limits, []);
  // Reserve both remaining byte passes before creating anything in the target.
  // Budget rejection here leaves both directories intact for a normal full run.
  let prepaid = proof.totalBytes * 2n + proof.verificationBytes;
  limits.reserveBytes(prepaid);
  const copyLimits = { ...limits, reserveBytes(count) { limits.check(); if (count > prepaid) fail(); prepaid -= count; } };
  const copying = await createOwnedCodeReader(source.cache, true, copyLimits);
  await copying.auditSnapshot(path.join(source.directory, 'snapshot'));
  const output = await createOwnedCodeReader(destination.cache, true, limits);
  await output.checked(destination.directory, true);
  await output.auditSnapshot(destination.directory);
  const entries = await fs.opendir(destination.directory);
  for await (const entry of entries) {
    limits.entry();
    // The caller claims its new build before adoption. Preserve only its fixed
    // UUID lease leaves; they grant no artifact or code-reuse authority here.
    if (!/^\.build-active-[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}\.json$/i.test(entry.name)) fail();
    const { value } = await output.json(path.join(destination.directory, entry.name), 4096);
    if (!value || typeof value !== 'object' || Array.isArray(value)) fail();
  }
  await fs.mkdir(path.join(destination.directory, 'snapshot'), { mode: 0o700 });
  for (const name of proof.directories) { limits.check(); await fs.mkdir(path.join(destination.directory, name), { mode: 0o700 }); }
  for (const name of proof.files) {
    limits.check(); const target = path.join(destination.directory, name);
    await output.checked(path.dirname(target), true);
    const handle = await fs.open(target, constants.O_WRONLY | constants.O_CREAT | constants.O_EXCL | (constants.O_NOFOLLOW ?? 0), 0o600);
    try {
      await copying.read(path.join(source.directory, name), undefined, name.startsWith('snapshot/'), name === 'index.json' ? 256 * 1024 * 1024 : 64 * 1024 * 1024,
        async chunk => { let offset = 0; while (offset < chunk.length) { limits.check(); const result = await handle.write(chunk, offset, chunk.length - offset); if (!result.bytesWritten) fail(); offset += result.bytesWritten; } });
    } finally { await handle.close(); }
    if (name.startsWith('snapshot/') && process.platform !== 'win32') await fs.chmod(target, 0o444);
  }
  if (process.platform !== 'win32') for (const name of [...proof.directories].reverse().concat('snapshot')) await fs.chmod(path.join(destination.directory, name), 0o555);
  await copying.recheck(); await proof.recheck(); await proof.markerReader.recheck();
  // Rehash the copied assets, not just the source, and rebuild a fresh marker.
  return write(destination.directory, trusted, copyLimits, proof.value.assets, proof.value.stage);
}
