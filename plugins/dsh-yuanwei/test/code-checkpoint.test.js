import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import path from 'node:path';
import os from 'node:os';
import { writeCodeCheckpoint, findCodeCheckpoint, adoptCodeCheckpoint, checkpointSourceRulesIdentity, readCheckpointSourceRules, retireCodeCheckpoint } from '../code-checkpoint.js';
import { createOwnedCodeReader, createCodeAssetsBudget, codeAssetsBudgetReason, digestCodeRows, codeAssetStamp } from '../code-assets.js';
import { constants } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { randomUUID, createHash } from 'node:crypto';
import { isDeepStrictEqual as equal } from 'node:util';

async function fixture(t, nested = false) {
  const base = await fs.realpath(await fs.mkdtemp(path.join(os.tmpdir(), 'code-checkpoint-')));
  const gitRoot = path.join(base, 'repo'), root = nested ? path.join(gitRoot, 'module') : gitRoot;
  const cache = path.join(base, 'cache'), directory = path.join(cache, 'build-first');
  const java = `${nested ? 'module/' : ''}src/main/java/A.java`;
  await fs.mkdir(root, { recursive: true }); await fs.mkdir(path.join(directory, 'snapshot', path.dirname(java)), { recursive: true, mode: 0o700 });
  const identity = { root, gitRoot, projectSubdir: nested ? 'module' : '', commit: 'a'.repeat(40), profile: 'fixture-profile', jarSha256: 'b'.repeat(64), sourceRulesSha256: await checkpointSourceRulesIdentity() };
  const proof = { version: 1, root, commit: identity.commit, ...(nested ? { gitRoot, projectSubdir: 'module' } : {}) };
  const files = { 'index.json': JSON.stringify({ source: { commit: identity.commit }, nodes: [{ id: 'a' }], edges: [] }),
    'snapshot-source.json': JSON.stringify(proof), 'project-metadata.json': '{"version":1,"xml":[]}', 'analyzer-progress.json': '{"version":1,"stages":[]}', [`snapshot/${java}`]: 'class A {}' };
  for (const [name, bytes] of Object.entries(files)) await fs.writeFile(path.join(directory, name), bytes, { mode: 0o600 });
  t.after(async () => {
    assert.equal(path.dirname(base), await fs.realpath(os.tmpdir())); assert.ok(path.basename(base).startsWith('code-checkpoint-'));
    async function writable(folder) { const info = await fs.lstat(folder); if (!info.isDirectory() || info.isSymbolicLink()) return; await fs.chmod(folder, 0o700); for (const entry of await fs.readdir(folder)) await writable(path.join(folder, entry)); }
    await writable(base); await fs.rm(base, { recursive: true, force: true });
  });
  return { base, cache, directory, identity, java, async target(id) { const target = path.join(cache, `build-${id}`); await fs.mkdir(target, { mode: 0o700 }); return target; } };
}

async function prepare(h) {
  const hash = bytes => createHash('sha256').update(bytes).digest('hex'), read = name => fs.readFile(path.join(h.directory, name));
  const java = await read('snapshot/' + h.java), facts = JSON.stringify({ files: { [h.java]: {} } }), fingerprints = JSON.stringify({ A: hash(java) });
  const manifest = { version: 4, algorithm: 'SourceFingerprints-type-scope-v3',
    scopeImplementation: hash(await fs.readFile(new URL('../scope_signatures.py', import.meta.url))), jarSha256: h.identity.jarSha256,
    indexSha256: hash(await read('index.json')), sourceCommit: h.identity.commit, sourceRulesSha256: h.identity.sourceRulesSha256,
    snapshotSha256: hash(JSON.stringify([[h.java, hash(java)]])), snapshotSourceSha256: hash(await read('snapshot-source.json')),
    sourceIdentity: { root: h.identity.root, gitRoot: h.identity.gitRoot, projectSubdir: h.identity.projectSubdir, commit: h.identity.commit },
    outputSha256: hash(fingerprints), fileFactsSha256: hash(facts) };
  const summary = { version: 1, sourceCommit: h.identity.commit, analyzerVersion: 'fixture', nodeCount: 1, edgeCount: 0, projectBoundaryWarnings: [] };
  for (const [name, bytes] of Object.entries({ 'file-facts.json': facts, 'fingerprints.json': fingerprints, 'fingerprints-manifest.json': JSON.stringify(manifest), 'index-summary.json': JSON.stringify(summary) })) await fs.writeFile(path.join(h.directory, name), bytes, { mode: 0o600 });
}
test('prepared checkpoint upgrades atomically and repeatedly copies the full v4 bundle', async t => {
  const h = await fixture(t, true); await writeCodeCheckpoint(h.directory, h.identity); await prepare(h);
  const marker = await writeCodeCheckpoint(h.directory, h.identity, { prepared: true }); assert.equal(marker.stage, 'prepared');
  const second = await h.target('prepared-second'), found = await findCodeCheckpoint(h.cache, h.identity);
  assert.equal(found.value.stage, 'prepared'); assert.equal((await adoptCodeCheckpoint(found, second)).stage, 'prepared');
  for (const name of ['file-facts.json', 'fingerprints.json', 'fingerprints-manifest.json', 'index-summary.json']) assert.deepEqual(await fs.readFile(path.join(second, name)), await fs.readFile(path.join(h.directory, name)));
  const again = await findCodeCheckpoint(h.cache, h.identity, ['build-first']); assert.equal(again.value.stage, 'prepared');
  assert.equal((await adoptCodeCheckpoint(again, await h.target('prepared-third'))).stage, 'prepared');
  assert.deepEqual(JSON.parse(await fs.readFile(path.join(h.directory, 'code-checkpoint.json'))), marker);
});
for (const name of ['file-facts.json', 'fingerprints.json', 'fingerprints-manifest.json', 'index-summary.json']) {
  test(`prepared checkpoint rejects changed ${name} instead of claiming prepared`, async t => {
    const h = await fixture(t); await prepare(h); await writeCodeCheckpoint(h.directory, h.identity, { prepared: true });
    await fs.appendFile(path.join(h.directory, name), ' '); assert.equal(await findCodeCheckpoint(h.cache, h.identity), null);
    await assert.rejects(adoptCodeCheckpoint(h.directory, await h.target('corrupt-prepared'), h.identity));
  });
}
for (const key of ['jarSha256', 'sourceRulesSha256', 'scopeImplementation', 'indexSha256', 'snapshotSha256', 'snapshotSourceSha256', 'fileFactsSha256', 'outputSha256', 'sourceIdentity']) {
  test(`preparation validates v4 ${key} before upgrading the indexed receipt`, async t => {
    const h = await fixture(t); await writeCodeCheckpoint(h.directory, h.identity); const before = await fs.readFile(path.join(h.directory, 'code-checkpoint.json'));
    await prepare(h); const file = path.join(h.directory, 'fingerprints-manifest.json'), value = JSON.parse(await fs.readFile(file));
    value[key] = key === 'sourceIdentity' ? { ...value[key], commit: 'c'.repeat(40) } : '0'.repeat(64); await fs.writeFile(file, JSON.stringify(value));
    await assert.rejects(writeCodeCheckpoint(h.directory, h.identity, { prepared: true }));
    assert.deepEqual(await fs.readFile(path.join(h.directory, 'code-checkpoint.json')), before);
    assert.equal((await findCodeCheckpoint(h.cache, h.identity)).value.stage, 'indexed');
  });
}
for (const name of ['file-facts.json', 'fingerprints.json', 'fingerprints-manifest.json', 'index-summary.json']) {
  test(`prepared checkpoint refuses linked ${name}`, async t => {
    const h = await fixture(t); await prepare(h); await writeCodeCheckpoint(h.directory, h.identity, { prepared: true });
    const file = path.join(h.directory, name); await fs.rename(file, file + '.original');
    try { await fs.symlink(file + '.original', file); } catch (error) { if (process.platform === 'win32' && error.code === 'EPERM') return t.skip('symlink privilege'); throw error; }
    assert.equal(await findCodeCheckpoint(h.cache, h.identity), null);
  });
}
test('prepared fingerprints and facts stay streaming and a stage-only forgery is rejected', async t => {
  const h = await fixture(t); await writeCodeCheckpoint(h.directory, h.identity); await prepare(h);
  const forbidden = await Promise.all(['index.json', 'file-facts.json', 'fingerprints.json'].map(name => fs.readFile(path.join(h.directory, name), 'utf8'))), original = JSON.parse;
  JSON.parse = (value, ...args) => { assert.ok(!forbidden.includes(String(value))); return original(value, ...args); };
  try { await writeCodeCheckpoint(h.directory, h.identity, { prepared: true }); await adoptCodeCheckpoint(await findCodeCheckpoint(h.cache, h.identity), await h.target('prepared-streaming')); }
  finally { JSON.parse = original; }
  const marker = path.join(h.directory, 'code-checkpoint.json'), value = JSON.parse(await fs.readFile(marker)); delete value.assets.prepared;
  await fs.writeFile(marker, JSON.stringify(value)); assert.equal(await findCodeCheckpoint(h.cache, h.identity, ['build-prepared-streaming']), null);
});
test('indexed checkpoint never promises preparation merely because prepared files exist', async t => {
  const h = await fixture(t); await writeCodeCheckpoint(h.directory, h.identity); await prepare(h);
  const found = await findCodeCheckpoint(h.cache, h.identity), target = await h.target('indexed-only');
  assert.equal(found.value.stage, 'indexed'); assert.equal((await adoptCodeCheckpoint(found, target)).stage, 'indexed');
  await assert.rejects(fs.stat(path.join(target, 'file-facts.json')), { code: 'ENOENT' });
});
test('bad summary or missing prepared payload cannot replace an indexed checkpoint', async t => {
  const h = await fixture(t); await writeCodeCheckpoint(h.directory, h.identity); await prepare(h);
  const summary = path.join(h.directory, 'index-summary.json'), value = JSON.parse(await fs.readFile(summary));
  await fs.writeFile(summary, JSON.stringify({ ...value, sourceCommit: 'c'.repeat(40) })); await assert.rejects(writeCodeCheckpoint(h.directory, h.identity, { prepared: true }));
  await prepare(h); await fs.unlink(path.join(h.directory, 'file-facts.json')); await assert.rejects(writeCodeCheckpoint(h.directory, h.identity, { prepared: true }));
  assert.equal((await findCodeCheckpoint(h.cache, h.identity)).value.stage, 'indexed');
});
test('parsed-only receipt copies, retains its unique source, and resumes repeatedly', async t => {
  const h = await fixture(t, true), marker = await writeCodeCheckpoint(h.directory, h.identity);
  assert.equal(marker.stage, 'indexed'); assert.equal(marker.codeReused, undefined); assert.equal(marker.version, 2);
  const first = await findCodeCheckpoint(h.cache, h.identity); assert.equal(first.directory, h.directory);
  const second = await h.target('second'); await adoptCodeCheckpoint(first, second);
  assert.deepEqual(JSON.parse(await fs.readFile(path.join(h.directory, 'code-checkpoint.json'))), marker);
  assert.equal(await fs.readFile(path.join(second, 'snapshot', h.java), 'utf8'), 'class A {}');
  const recovered = await findCodeCheckpoint(h.cache, h.identity, ['build-first']); assert.equal(recovered.directory, second);
  const third = await h.target('third'); await adoptCodeCheckpoint(recovered.directory, third, h.identity);
  assert.equal((await findCodeCheckpoint(h.cache, h.identity, ['build-first', 'build-second'])).directory, third);
  assert.notEqual((await fs.stat(path.join(h.directory, 'index.json'))).ino, (await fs.stat(path.join(second, 'index.json'))).ino);
  assert.equal((await fs.stat(path.join(second, 'index.json'))).nlink, 1);
});
for (const name of ['index.json', 'snapshot-source.json', 'project-metadata.json', 'analyzer-progress.json', 'snapshot/src/main/java/A.java']) {
  test(`checkpoint rejects missing or changed ${name}`, async t => {
    const h = await fixture(t); await writeCodeCheckpoint(h.directory, h.identity);
    const file = path.join(h.directory, name), bytes = await fs.readFile(file);
    await fs.writeFile(file, Buffer.alloc(bytes.length, 32)); assert.equal(await findCodeCheckpoint(h.cache, h.identity), null);
    await fs.writeFile(file, bytes); assert.ok(await findCodeCheckpoint(h.cache, h.identity));
    await fs.rename(file, file + '.missing'); assert.equal(await findCodeCheckpoint(h.cache, h.identity), null);
  });
}
for (const name of ['index.json', 'snapshot-source.json', 'project-metadata.json', 'code-checkpoint.json', 'snapshot', 'snapshot/src/main/java/A.java']) {
  test(`checkpoint rejects linked ${name}`, async t => {
    const h = await fixture(t); await writeCodeCheckpoint(h.directory, h.identity);
    const file = path.join(h.directory, name); await fs.rename(file, file + '.original');
    try { await fs.symlink(file + '.original', file, name === 'snapshot' ? 'junction' : 'file'); }
    catch (error) { if (process.platform === 'win32' && error.code === 'EPERM') return t.skip('symlink privilege'); throw error; }
    assert.equal(await findCodeCheckpoint(h.cache, h.identity), null);
  });
}
test('hardlinks, unexpected snapshot leaves, and empty directory mutations reject', async t => {
  const h = await fixture(t); await writeCodeCheckpoint(h.directory, h.identity);
  const link = path.join(h.base, 'index-link'); await fs.link(path.join(h.directory, 'index.json'), link);
  assert.equal(await findCodeCheckpoint(h.cache, h.identity), null); await fs.unlink(link);
  const empty = path.join(h.directory, 'snapshot', 'empty'); await fs.mkdir(empty);
  assert.equal(await findCodeCheckpoint(h.cache, h.identity), null); await fs.rmdir(empty);
  const config = path.join(h.directory, 'snapshot', 'config.xml'); await fs.writeFile(config, 'must not be read');
  const original = fs.open; fs.open = async (file, ...args) => { assert.notEqual(file, config); return original(file, ...args); };
  try { assert.equal(await findCodeCheckpoint(h.cache, h.identity), null); } finally { fs.open = original; }
});
test('Host identity, rules, proof identity and marker schema are mandatory', async t => {
  const h = await fixture(t); await writeCodeCheckpoint(h.directory, h.identity);
  for (const field of ['root', 'gitRoot', 'projectSubdir', 'commit', 'profile', 'jarSha256', 'sourceRulesSha256']) {
    const bad = { ...h.identity }; delete bad[field]; await assert.rejects(findCodeCheckpoint(h.cache, bad));
  }
  for (const patch of [{ commit: 'c'.repeat(40) }, { jarSha256: 'd'.repeat(64) }, { profile: 'other' }]) assert.equal(await findCodeCheckpoint(h.cache, { ...h.identity, ...patch }), null);
  await assert.rejects(findCodeCheckpoint(h.cache, { ...h.identity, sourceRulesSha256: 'e'.repeat(64) }));
  const marker = path.join(h.directory, 'code-checkpoint.json'), raw = await fs.readFile(marker, 'utf8');
  await fs.writeFile(marker, raw.replace('"version":2', '"version":2,"version":2'));
  assert.equal(await findCodeCheckpoint(h.cache, h.identity), null);
  await assert.rejects(adoptCodeCheckpoint(h.directory, await h.target('no-identity')));
});
test('already published, rendered and caller-pinned builds cannot be adopted', async t => {
  const h = await fixture(t); await writeCodeCheckpoint(h.directory, h.identity);
  assert.equal(await findCodeCheckpoint(h.cache, h.identity, ['build-first']), null);
  const pointer = path.join(h.cache, 'last-good.json'); await fs.writeFile(pointer, JSON.stringify({ buildId: 'build-first' }), { mode: 0o600 });
  assert.equal(await findCodeCheckpoint(h.cache, h.identity), null);
  await assert.rejects(adoptCodeCheckpoint(h.directory, await h.target('published'), h.identity)); await fs.unlink(pointer);
  await fs.writeFile(path.join(h.directory, 'view.html'), 'published view'); assert.equal(await findCodeCheckpoint(h.cache, h.identity), null);
});
test('metadata above 64KiB remains eligible; oversize marker is rejected before reading', async t => {
  const h = await fixture(t); await fs.writeFile(path.join(h.directory, 'project-metadata.json'), JSON.stringify({ text: 'x'.repeat(70 * 1024) }));
  await writeCodeCheckpoint(h.directory, h.identity); assert.ok(await findCodeCheckpoint(h.cache, h.identity));
  const marker = path.join(h.directory, 'code-checkpoint.json'); await fs.truncate(marker, 65537);
  const original = fs.open; fs.open = async (file, ...args) => { assert.notEqual(file, marker); return original(file, ...args); };
  try { assert.equal(await findCodeCheckpoint(h.cache, h.identity), null); } finally { fs.open = original; }
});
test('copy failure never alters the source marker or files', async t => {
  const h = await fixture(t); await writeCodeCheckpoint(h.directory, h.identity);
  const sourceMarker = await fs.readFile(path.join(h.directory, 'code-checkpoint.json')), target = await h.target('failed');
  const original = fs.open; fs.open = async (file, ...args) => { if (file === path.join(target, 'index.json')) throw Error('fixture copy failure'); return original(file, ...args); };
  try { await assert.rejects(adoptCodeCheckpoint(h.directory, target, h.identity), /fixture copy failure/); } finally { fs.open = original; }
  assert.deepEqual(await fs.readFile(path.join(h.directory, 'code-checkpoint.json')), sourceMarker);
  assert.ok(await findCodeCheckpoint(h.cache, h.identity)); await assert.rejects(fs.stat(path.join(target, 'code-checkpoint.json')), { code: 'ENOENT' });
});
test('corruption after lookup is checked again at adoption; no output is created', async t => {
  const h = await fixture(t); await writeCodeCheckpoint(h.directory, h.identity); const found = await findCodeCheckpoint(h.cache, h.identity);
  await fs.appendFile(path.join(h.directory, 'index.json'), ' '); const target = await h.target('changed');
  await assert.rejects(adoptCodeCheckpoint(found, target)); assert.deepEqual(await fs.readdir(target), []);
});
test('adoption preserves an owned UUID build lease byte-for-byte', async t => {
  const h = await fixture(t); await writeCodeCheckpoint(h.directory, h.identity); const target = await h.target('leased');
  const sourceLease = '.build-active-87654321-1234-1234-1234-123456789abc.json';
  await fs.writeFile(path.join(h.directory, sourceLease), '{}', { mode: 0o600 });
  const lease = path.join(target, '.build-active-12345678-1234-1234-1234-123456789abc.json'), bytes = '{"pid":123,"token":"fixture"}';
  await fs.writeFile(lease, bytes, { mode: 0o600 }); const before = await fs.stat(lease, { bigint: true });
  await adoptCodeCheckpoint(h.directory, target, h.identity);
  const after = await fs.stat(lease, { bigint: true }); assert.equal(await fs.readFile(lease, 'utf8'), bytes);
  assert.equal(after.ino, before.ino); assert.equal(after.mtimeNs, before.mtimeNs); assert.equal(after.nlink, 1n);
  assert.equal(await fs.readFile(path.join(h.directory, sourceLease), 'utf8'), '{}');
  await assert.rejects(fs.lstat(path.join(target, sourceLease)), { code: 'ENOENT' });
});
for (const kind of ['unrelated', 'bad-uuid', 'bad-json', 'oversized', 'hardlink', 'symlink']) {
  test(`adoption refuses ${kind} destination lease entries`, async t => {
    const h = await fixture(t); await writeCodeCheckpoint(h.directory, h.identity); const target = await h.target('bad-lease');
    const name = kind === 'unrelated' ? 'other.json' : kind === 'bad-uuid' ? '.build-active-not-a-uuid.json' : '.build-active-12345678-1234-1234-1234-123456789abc.json';
    const lease = path.join(target, name);
    if (kind === 'symlink') {
      const outside = path.join(h.base, 'lease-source'); await fs.writeFile(outside, '{}');
      try { await fs.symlink(outside, lease); } catch (error) { if (process.platform === 'win32' && error.code === 'EPERM') return t.skip('symlink privilege'); throw error; }
    } else {
      await fs.writeFile(lease, kind === 'bad-json' ? '{' : kind === 'oversized' ? JSON.stringify({ text: 'x'.repeat(4096) }) : '{}', { mode: 0o600 });
      if (kind === 'hardlink') await fs.link(lease, path.join(h.base, 'linked-lease'));
    }
    await assert.rejects(adoptCodeCheckpoint(h.directory, target, h.identity));
    assert.deepEqual(await fs.readdir(target), [name]); assert.ok(await findCodeCheckpoint(h.cache, h.identity));
  });
}
test('raw index is streamed, never passed to JSON.parse', async t => {
  const h = await fixture(t), index = await fs.readFile(path.join(h.directory, 'index.json'), 'utf8'), original = JSON.parse;
  JSON.parse = (value, ...args) => { assert.notEqual(String(value), index); return original(value, ...args); };
  try { await writeCodeCheckpoint(h.directory, h.identity); const found = await findCodeCheckpoint(h.cache, h.identity); await adoptCodeCheckpoint(found, await h.target('streamed')); }
  finally { JSON.parse = original; }
});
test('copy-time source replacement is rejected without issuing a destination receipt', async t => {
  const h = await fixture(t); await writeCodeCheckpoint(h.directory, h.identity); const target = await h.target('raced');
  const index = path.join(h.directory, 'index.json'), original = fs.open; let reads = 0;
  fs.open = async (file, ...args) => { if (file === index && ++reads === 2) await fs.appendFile(index, ' '); return original(file, ...args); };
  try { await assert.rejects(adoptCodeCheckpoint(h.directory, target, h.identity)); } finally { fs.open = original; }
  assert.equal(reads, 2); await assert.rejects(fs.stat(path.join(target, 'code-checkpoint.json')), { code: 'ENOENT' });
  assert.ok(await fs.stat(path.join(h.directory, 'code-checkpoint.json')));
});
test('destination copy corruption is rejected before publishing any marker', async t => {
  const h = await fixture(t); await writeCodeCheckpoint(h.directory, h.identity); const target = await h.target('bad-copy');
  const originalOpen = fs.open, originalRename = fs.rename; let markerPublished = false;
  fs.open = async (file, ...args) => { const handle = await originalOpen(file, ...args); if (file === path.join(target, 'index.json') && (args[0] & constants.O_WRONLY)) { const write = handle.write.bind(handle); handle.write = async (buffer, offset, length) => write(Buffer.alloc(length, 32), 0, length); } return handle; };
  fs.rename = async (from, to) => { if (to === path.join(target, 'code-checkpoint.json')) markerPublished = true; return originalRename(from, to); };
  try { await assert.rejects(adoptCodeCheckpoint(h.directory, target, h.identity)); } finally { fs.open = originalOpen; fs.rename = originalRename; }
  assert.equal(markerPublished, false); assert.ok(await findCodeCheckpoint(h.cache, h.identity));
});
test('owned rules reader returns parsed value and the exact digest', async () => {
  const rules = await readCheckpointSourceRules(); assert.equal(typeof rules.value, 'object');
  assert.equal(rules.sha256, await checkpointSourceRulesIdentity());
});
test('retirement deletes only the owned receipt, supports absent markers and rejects links', async t => {
  const h = await fixture(t); assert.equal(await retireCodeCheckpoint(h.directory), false);
  await writeCodeCheckpoint(h.directory, h.identity); await fs.writeFile(path.join(h.directory, 'view.html'), 'published');
  assert.equal(await retireCodeCheckpoint(h.directory), true); assert.equal(await fs.readFile(path.join(h.directory, 'snapshot', h.java), 'utf8'), 'class A {}');
  const outside = path.join(h.base, 'receipt'); await fs.writeFile(outside, 'retain');
  try { await fs.symlink(outside, path.join(h.directory, 'code-checkpoint.json')); }
  catch (error) { if (process.platform === 'win32' && error.code === 'EPERM') return t.skip('symlink privilege'); throw error; }
  await assert.rejects(retireCodeCheckpoint(h.directory)); assert.equal(await fs.readFile(outside, 'utf8'), 'retain');
});
test('foreign owner and oversized index are rejected before opening', async t => {
  const h = await fixture(t); await writeCodeCheckpoint(h.directory, h.identity);
  const index = path.join(h.directory, 'index.json'), originalStat = fs.lstat, originalOpen = fs.open;
  try {
    fs.open = async (file, ...args) => { assert.notEqual(file, index); return originalOpen(file, ...args); };
    for (const key of ['size', ...(typeof process.getuid === 'function' ? ['uid'] : [])]) {
      fs.lstat = async (file, ...args) => { const stat = await originalStat(file, ...args); if (file !== index) return stat; return new Proxy(stat, { get(object, prop) { if (prop === key) return key === 'size' ? 256n * 1024n * 1024n + 1n : BigInt(process.getuid()) + 1n; return Reflect.get(object, prop); } }); };
      assert.equal(await findCodeCheckpoint(h.cache, h.identity), null);
    }
  } finally { fs.lstat = originalStat; fs.open = originalOpen; }
});
test('copy byte reservation rejects before modifying the destination', async t => {
  const h = await fixture(t); const marker = await writeCodeCheckpoint(h.directory, h.identity), target = await h.target('budget');
  const bytes = Object.values(marker.assets).filter(value => value && typeof value === 'object').reduce((sum, value) => sum + value.bytes + 1, 0) + Buffer.byteLength('class A {}') + 1;
  const source = await fs.readFile(new URL('../code-checkpoint.js', import.meta.url), 'utf8');
  const body = source.replaceAll('\r\n', '\n').replace(/^import[\s\S]*?;\n/gm, '').replace(/^const PACKAGE = .*;\n/m, '').replaceAll('export async function', 'async function');
  let reserved = false;
  const factory = () => { const limits = createCodeAssetsBudget(); return { ...limits, reserveBytes(count) { if (count === BigInt(bytes * 2)) { reserved = true; throw Object.assign(Error('budget'), { code: 'CODE_ASSETS_BUDGET_BYTES' }); } limits.reserveBytes(count); } }; };
  const adopt = new Function('fs', 'constants', 'path', 'randomUUID', 'equal', 'createOwnedCodeReader', 'createCodeAssetsBudget', 'codeAssetsBudgetReason', 'digestCodeRows', 'codeAssetStamp', 'PACKAGE', body + '\nreturn adoptCodeCheckpoint;')(fs, constants, path, randomUUID, equal, createOwnedCodeReader, factory, codeAssetsBudgetReason, digestCodeRows, codeAssetStamp, fileURLToPath(new URL('../', import.meta.url)));
  await assert.rejects(adopt(h.directory, target, h.identity), { code: 'CODE_ASSETS_BUDGET_BYTES' });
  assert.equal(reserved, true); assert.deepEqual(await fs.readdir(target), []); assert.ok(await findCodeCheckpoint(h.cache, h.identity));
});
test('empty Java and absent optional progress retain a valid one-Java fixture', async t => {
  const h = await fixture(t); await fs.writeFile(path.join(h.directory, 'snapshot', h.java), ''); await fs.unlink(path.join(h.directory, 'analyzer-progress.json'));
  await writeCodeCheckpoint(h.directory, h.identity); assert.ok(await findCodeCheckpoint(h.cache, h.identity));
});
