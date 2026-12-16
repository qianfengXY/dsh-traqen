import { sameOpen } from './open-identity.js';
import fs from 'node:fs';
import path from 'node:path';
import { createHash } from 'node:crypto';
import { TextDecoder } from 'node:util';
import { assertPrivateFile } from './private-cache.js';

export const VERIFICATION_REPORT_BUDGET = 2 * 1024 * 1024;
export const VERIFICATION_REPORT_NAME = 'verification-report.json';
const reject = () => { throw Object.assign(new Error('Verification report rejected'), { code: 'VERIFY_REPORT_REJECTED' }); };
const object = value => value !== null && typeof value === 'object' && !Array.isArray(value);
const samePath = (a, b) => path.relative(a, b) === '';
const stamp = (s, directory = false) => [s.dev, s.ino, s.mode, s.uid,
  ...(directory ? [] : [s.nlink, s.size, s.mtimeNs, s.ctimeNs])];
const equal = (a, b) => a.length === b.length && a.every((v, i) => v === b[i]);
function check(s, directory) {
  if (s.isSymbolicLink() || (directory ? !s.isDirectory() : !s.isFile() || s.nlink !== 1n)
      || (typeof process.getuid === 'function' && s.uid !== BigInt(process.getuid()))) reject();
  // Some native adapters expose Windows attributes; stock Node detects junctions
  // as links. Canonical-path checks below also reject redirected components.
  if (s.fileAttributes !== undefined && (Number(s.fileAttributes) & 0x400)) reject();
}
function absolute(value) {
  if (typeof value !== 'string' || !value || value.split(/[\\/]/).includes('..')) reject();
  return path.resolve(value);
}
function childRelative(candidate, boundary) {
  const relative = path.relative(boundary, candidate);
  return relative && relative !== '..' && !relative.startsWith(`..${path.sep}`) && !path.isAbsolute(relative) ? relative : null;
}
function receiptContract(receipt) {
  if (!object(receipt)) reject();
  const fields = Object.getOwnPropertyDescriptors(receipt);
  if (Object.keys(fields).sort().join(',') !== 'bytes,kind,sha256,version'
      || Object.values(fields).some(field => !('value' in field))) reject();
  if (receipt.kind !== 'yuanwei-verification-report' || receipt.version !== 1
      || !Number.isSafeInteger(receipt.bytes) || receipt.bytes < 1 || receipt.bytes > VERIFICATION_REPORT_BUDGET
      || typeof receipt.sha256 !== 'string' || !/^[a-f0-9]{64}$/.test(receipt.sha256)) reject();
}
function reportContract(report, sourceCommit) {
  const count = value => Number.isSafeInteger(value) && value >= 0;
  if (!object(report) || typeof report.ok !== 'boolean' || typeof report.hasAI !== 'boolean'
      || report.sourceCommit !== sourceCommit || !Array.isArray(report.issues)
      || !count(report.issueCount) || report.issueCount < report.issues.length
      || report.issuesTruncated !== (report.issueCount > report.issues.length)
      || !count(report.errorCount) || !count(report.pendingCount) || !object(report.summary)
      || (!report.ok && report.code !== 'FEATURE_VERIFICATION_FAILED')) reject();
  for (const key of ['total', 'verified', 'pending', 'ownPending', 'descendantPending']) {
    if (key in report.summary && !count(report.summary[key])) reject();
  }
  return report;
}

/** Read only the fixed report in an already-authorized private build/cache.
 * Caller must authorize Windows DACLs and serialize build writers. This detects
 * ordinary replacements, not a hostile filesystem swapping paths out and back.
 * No receipt-supplied path or caller-adjustable byte budget is accepted.
 * Transport failures THROW, and must never enter model-repair handling.
 */
export function readVerificationReport(options) {
  let fd;
  try {
    const { directory, cacheRoot, receipt, sourceCommit } = options;
    receiptContract(receipt);
    if (typeof sourceCommit !== 'string' || !sourceCommit || sourceCommit.length > 128) reject();
    const raw = absolute(cacheRoot);
    const before = fs.lstatSync(raw, { bigint: true });
    check(before, true);
    // Resolve aliases only above the cache boundary (e.g. macOS /var).
    const boundary = fs.realpathSync.native(raw);
    if (!equal(stamp(before, true), stamp(fs.lstatSync(boundary, { bigint: true }), true))) reject();
    const candidate = absolute(directory);
    const relative = childRelative(candidate, raw) ?? childRelative(candidate, boundary);
    if (!relative) reject();
    const chain = [[raw, stamp(before, true)], [boundary, stamp(before, true)]];
    let target = boundary;
    for (const component of relative.split(path.sep)) {
      target = path.join(target, component);
      const info = fs.lstatSync(target, { bigint: true });
      check(info, true);
      if (!samePath(fs.realpathSync.native(target), target)) reject();
      chain.push([target, stamp(info, true)]);
    }
    target = path.join(target, VERIFICATION_REPORT_NAME);
    const original = fs.lstatSync(target, { bigint: true });
    check(original, false);
    if (!samePath(fs.realpathSync.native(target), target) || original.size !== BigInt(receipt.bytes)) reject();
    if (process.platform === 'win32') assertPrivateFile(target);
    const identity = stamp(original);
    const recheck = () => {
      for (const [name, identity] of chain) {
        const current = fs.lstatSync(name, { bigint: true });
        check(current, true);
        if (!equal(stamp(current, true), identity)) reject();
      }
      const current = fs.lstatSync(target, { bigint: true });
      check(current, false);
      if (!equal(stamp(current), identity) || !samePath(fs.realpathSync.native(target), target)) reject();
    };
    fd = fs.openSync(target, fs.constants.O_RDONLY | (fs.constants.O_NOFOLLOW ?? 0) | (fs.constants.O_NONBLOCK ?? 0));
    const opened = fs.fstatSync(fd, { bigint: true });
    check(opened, false);
    if (!sameOpen(original, opened)) reject();
    recheck();
    // At most receipt.bytes + one sentinel byte, never an unbounded readFile.
    const bytes = Buffer.alloc(receipt.bytes + 1);
    let total = 0;
    while (total < bytes.length) {
      const n = fs.readSync(fd, bytes, total, Math.min(64 * 1024, bytes.length - total), null);
      if (!n) break;
      total += n;
    }
    if (total !== receipt.bytes || !equal(stamp(fs.fstatSync(fd, { bigint: true })), stamp(opened))) reject();
    recheck();
    const content = bytes.subarray(0, total);
    if (createHash('sha256').update(content).digest('hex') !== receipt.sha256) reject();
    const report = JSON.parse(new TextDecoder('utf-8', { fatal: true }).decode(content));
    return reportContract(report, sourceCommit);
  } catch {
    reject();
  } finally {
    if (fd !== undefined) { try { fs.closeSync(fd); } catch { /* preserve fixed rejection */ } }
  }
}
