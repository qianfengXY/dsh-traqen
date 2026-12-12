import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { createHash } from 'node:crypto';
import { readVerificationReport, VERIFICATION_REPORT_BUDGET, VERIFICATION_REPORT_NAME } from '../verify-report.js';
import { ensurePrivateDirectory } from '../private-cache.js';

function fixture(t) {
  const root = fs.mkdtempSync(path.join(os.tmpdir(), 'verify-report-'));
  t.after(() => fs.rmSync(root, { recursive: true, force: true }));
  const cacheRoot = path.join(root, 'cache');
  const directory = path.join(cacheRoot, 'builds', 'one');
  fs.mkdirSync(directory, { recursive: true });
  if (process.platform === 'win32') {
    for (const folder of [cacheRoot, path.dirname(directory), directory]) ensurePrivateDirectory(folder);
  }
  const file = path.join(directory, VERIFICATION_REPORT_NAME);
  const report = { ok: true, hasAI: true, sourceCommit: 'abc123', issues: [], issueCount: 0,
    issuesTruncated: false, errorCount: 0, pendingCount: 0, summary: { total: 2, verified: 2, pending: 0 },
    unassignedEntries: [{ id: 'entry', title: '完整中文' }], unassignedEntryCount: 1,
    pendingFeatures: [{ id: 'pending', nested: { evidence: ['whole'] } }], pendingFeatureIds: ['pending'],
    sourceChanged: true, newEntryCount: 1, futureExtension: { preserve: true } };
  const encode = value => {
    const bytes = Buffer.isBuffer(value) ? value : Buffer.from(JSON.stringify(value));
    fs.writeFileSync(file, bytes);
    return { kind: 'yuanwei-verification-report', version: 1, bytes: bytes.length,
      sha256: createHash('sha256').update(bytes).digest('hex') };
  };
  const receipt = encode(report);
  const args = { cacheRoot, directory, receipt, sourceCommit: report.sourceCommit };
  return { root, file, report, args, encode };
}
const rejected = fn => assert.throws(fn, error => error.code === 'VERIFY_REPORT_REJECTED'
  && error.message === 'Verification report rejected');

test('returns the complete report unchanged, including future and nested fields', t => {
  const f = fixture(t);
  assert.deepEqual(readVerificationReport(f.args), f.report);
});
test('valid feature rejection is data, but invalid contract is transport failure', t => {
  const f = fixture(t);
  f.report.ok = false;
  f.report.code = 'FEATURE_VERIFICATION_FAILED';
  f.args.receipt = f.encode(f.report);
  assert.equal(readVerificationReport(f.args).ok, false);
  for (const change of [{ ok: 'false' }, { sourceCommit: 'other' }, { hasAI: null },
    { issuesTruncated: true }, { pendingCount: -1 }, { summary: [] }, { code: 'TRANSPORT' }]) {
    f.args.receipt = f.encode({ ...f.report, ...change });
    rejected(() => readVerificationReport(f.args));
  }
});
test('rejects receipt version, hash, path, size and encoding without leaking values', t => {
  const f = fixture(t);
  for (const change of [{ version: 2 }, { sha256: '0'.repeat(64) }, { bytes: 0 },
    { bytes: VERIFICATION_REPORT_BUDGET + 1 }, { path: '/secret/location' }, { kind: 'other' }]) {
    rejected(() => readVerificationReport({ ...f.args, receipt: { ...f.args.receipt, ...change } }));
  }
  rejected(() => readVerificationReport({ ...f.args, sourceCommit: 'wrong' }));
  f.args.receipt = f.encode(Buffer.from([0xff]));
  rejected(() => readVerificationReport(f.args));
});
test('oversize files are rejected before opening or allocating their contents', t => {
  const f = fixture(t);
  fs.truncateSync(f.file, VERIFICATION_REPORT_BUDGET + 1);
  const original = fs.openSync;
  let opens = 0;
  fs.openSync = (...args) => { opens++; return original(...args); };
  try { rejected(() => readVerificationReport(f.args)); assert.equal(opens, 0); }
  finally { fs.openSync = original; }
});
test('rejects hardlinks, file symlinks and linked build directories', { skip: process.platform === 'win32' }, t => {
  const f = fixture(t);
  const extra = path.join(f.root, 'extra');
  fs.linkSync(f.file, extra);
  rejected(() => readVerificationReport(f.args));
  fs.unlinkSync(f.file);
  fs.symlinkSync(extra, f.file);
  rejected(() => readVerificationReport(f.args));
  fs.unlinkSync(f.file);
  fs.copyFileSync(extra, f.file);
  const moved = path.join(f.root, 'moved');
  fs.renameSync(f.args.directory, moved);
  fs.symlinkSync(moved, f.args.directory);
  rejected(() => readVerificationReport(f.args));
});
test('allows aliases above cache, rejects aliases at cache and escapes', { skip: process.platform === 'win32' }, t => {
  const f = fixture(t);
  const alias = path.join(f.root, 'alias');
  fs.symlinkSync(f.root, alias);
  assert.deepEqual(readVerificationReport({ ...f.args, cacheRoot: path.join(alias, 'cache'),
    directory: path.join(alias, 'cache', 'builds', 'one') }), f.report);
  assert.deepEqual(readVerificationReport({ ...f.args, cacheRoot: path.join(alias, 'cache'),
    directory: fs.realpathSync.native(f.args.directory) }), f.report);
  const cacheAlias = path.join(f.root, 'cache-alias');
  fs.symlinkSync(f.args.cacheRoot, cacheAlias);
  rejected(() => readVerificationReport({ ...f.args, cacheRoot: cacheAlias }));
  rejected(() => readVerificationReport({ ...f.args, directory: f.root }));
  rejected(() => readVerificationReport({ ...f.args, directory: path.join(f.args.directory, '..', 'one') + '/../one' }));
});
test('detects file replacement between lstat and open; closes fd on rejection', t => {
  const f = fixture(t);
  const replacement = path.join(f.args.directory, 'replacement');
  fs.copyFileSync(f.file, replacement);
  const open = fs.openSync, close = fs.closeSync;
  let closes = 0;
  fs.openSync = (...args) => { fs.renameSync(replacement, f.file); return open(...args); };
  fs.closeSync = (...args) => { closes++; return close(...args); };
  try { rejected(() => readVerificationReport(f.args)); assert.equal(closes, 1); }
  finally { fs.openSync = open; fs.closeSync = close; }
});
test('detects path replacement during reading even with identical bytes', t => {
  const f = fixture(t);
  const replacement = path.join(f.args.directory, 'replacement');
  fs.copyFileSync(f.file, replacement);
  const read = fs.readSync;
  let swapped = false;
  fs.readSync = (...args) => {
    const n = read(...args);
    if (!swapped) { swapped = true; fs.renameSync(replacement, f.file); }
    return n;
  };
  try { rejected(() => readVerificationReport(f.args)); }
  finally { fs.readSync = read; }
});
test('rejects non-regular files, foreign ownership and reparse attributes', t => {
  const f = fixture(t);
  const lstat = fs.lstatSync;
  for (const mutate of [s => { s.isFile = () => false; },
    s => { s.fileAttributes = 0x400; },
    ...(typeof process.getuid === 'function' ? [s => { s.uid += 1n; }] : [])]) {
    fs.lstatSync = (...args) => {
      const s = lstat(...args);
      if (path.basename(String(args[0])) === VERIFICATION_REPORT_NAME) mutate(s);
      return s;
    };
    try { rejected(() => readVerificationReport(f.args)); }
    finally { fs.lstatSync = lstat; }
  }
});
test('growth during reading consumes at most the bounded sentinel', t => {
  const f = fixture(t);
  const read = fs.readSync;
  let consumed = 0, grew = false;
  fs.readSync = (...args) => {
    if (!grew) { grew = true; fs.appendFileSync(f.file, Buffer.alloc(1024)); }
    const n = read(...args);
    consumed += n;
    return n;
  };
  try {
    rejected(() => readVerificationReport(f.args));
    assert.equal(consumed, f.args.receipt.bytes + 1);
  } finally { fs.readSync = read; }
});
test('read exceptions are sanitized and descriptor cleanup still occurs', t => {
  const f = fixture(t);
  const read = fs.readSync, close = fs.closeSync;
  let closes = 0;
  fs.readSync = () => { throw Error('secret/raw/path'); };
  fs.closeSync = (...args) => { closes++; return close(...args); };
  try { rejected(() => readVerificationReport(f.args)); assert.equal(closes, 1); }
  finally { fs.readSync = read; fs.closeSync = close; }
});
