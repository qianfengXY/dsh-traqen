import test from 'node:test';
import assert from 'node:assert/strict';
import * as fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import {createJavaDiagnosticCollector, saveJavaDiagnosticReceipt} from '../java-diagnostics.js';
import {SafeError, recordJavaIndexFailure} from '../core.js';

const SECRET = 'DUMMY_CONFIG_PASSWORD_ENV_ARGV_VALUE';
const OOM = 'java.lang.OutOfMemoryError';
const MAIN = 'io.traqen.javaindex.Main.main';
const unknown = {type: 'Unclassified', firstFrame: null};
async function fixture(t) {
  const directory = await fs.realpath(await fs.mkdtemp(path.join(os.tmpdir(), 'java-receipt-')));
  t.after(() => fs.rm(directory, {recursive: true, force: true}));
  return directory;
}
async function contents(receipt) {
  assert.equal(receipt.status, 'saved');
  const text = await fs.readFile(receipt.path, 'utf8');
  assert.ok(!text.includes(SECRET));
  const value = JSON.parse(text);
  assert.deepEqual(Object.keys(value), ['type', 'firstFrame']);
  return value;
}
const context = directory => ({directory, javaFiles: 42, timeoutMs: 180000, elapsedMs: 180001, heapLimit:'-Xmx4g'});

test('new Java failure persists only sanitized type and first symbol, preserving original error', async t => {
  const directory = await fixture(t);
  const collector = createJavaDiagnosticCollector();
  collector.push(Buffer.from(`Exception in thread "${SECRET}" ${OOM}: ${SECRET}\n\tat ${MAIN}(${SECRET}.java:42)\n`));
  const error = new SafeError('Java 执行失败 (1)'); error.javaExitCode=1;
  error.javaDiagnostic = collector.finish();
  error.rawMessage = SECRET;
  error.argv = [SECRET];
  const result = await recordJavaIndexFailure(error, context(directory));
  assert.equal(result, error);
  assert.match(result.message, /^Java 执行失败 \(1\).*已用堆上限 4 GB、工程 42 个文件$/);
  assert.deepEqual(await contents(result.javaDiagnosticReceipt), {type: OOM, firstFrame: MAIN});
  assert.equal(path.dirname(result.javaDiagnosticReceipt.path), directory);
  assert.match(path.basename(result.javaDiagnosticReceipt.path), /^java-failure-[a-f0-9-]{36}\.json$/);
  const stat = await fs.lstat(result.javaDiagnosticReceipt.path);
  assert.ok(stat.isFile());
  assert.equal(stat.nlink, 1);
  if (process.platform !== 'win32') assert.equal(stat.mode & 0o777, 0o600);
});

test('forged fields are re-allowlisted with no raw fallback or serialization hooks', async t => {
  const directory = await fixture(t);
  for (const [input, expected] of [
    [null, unknown],
    [undefined, unknown],
    [{type: SECRET, firstFrame: MAIN}, unknown],
    [{type: OOM, firstFrame: SECRET, config: SECRET, toJSON() { throw Error(SECRET); }}, {type: OOM, firstFrame: null}],
    [{type: `${OOM}: ${SECRET}`, firstFrame: MAIN}, unknown],
    [{type: OOM, firstFrame: `${MAIN}(${SECRET}.java:1)`}, {type: OOM, firstFrame: null}],
    [Object.create({type: OOM, firstFrame: MAIN}), unknown],
    [{get type() { throw Error(SECRET); }}, unknown],
    [new Proxy({}, {getOwnPropertyDescriptor() { throw Error(SECRET); }}), unknown],
  ]) assert.deepEqual(await contents(await saveJavaDiagnosticReceipt(directory, input)), expected);
  const error = new SafeError('Java failed'); error.javaExitCode=1;
  Object.defineProperty(error, 'javaDiagnostic', {get() { throw Error(SECRET); }});
  assert.deepEqual(await contents((await recordJavaIndexFailure(error, context(directory))).javaDiagnosticReceipt), unknown);
});

test('exact source-confirmed symbol solver APIs are recognized without opening their namespace', async t => {
  const directory = await fixture(t);
  const type = 'com.github.javaparser.resolution.UnsolvedSymbolException';
  const symbols = [
    'java.util.HashMap.resize',
    'com.github.javaparser.symbolsolver.resolution.typesolvers.JavaParserTypeSolver.<init>',
    'com.github.javaparser.symbolsolver.resolution.typesolvers.CombinedTypeSolver.tryToSolveType',
    'com.github.javaparser.symbolsolver.javaparsermodel.JavaParserFacade.solveMethodAsUsage',
  ];
  for (const symbol of symbols) {
    const collector = createJavaDiagnosticCollector();
    collector.push(Buffer.from(`${type}: ${SECRET}\n\tat ${symbol}(Source.java:123)\n`));
    assert.deepEqual(collector.finish(), {type, firstFrame: symbol});
    assert.deepEqual(await contents(await saveJavaDiagnosticReceipt(directory, collector.finish())), {type, firstFrame: symbol});
    const forged = createJavaDiagnosticCollector();
    forged.push(Buffer.from(`${type}: ${SECRET}\n\tat ${symbol}${SECRET}(Source.java:123)\n\tat ${MAIN}(Main.java:1)\n`));
    // A syntactically valid unknown method is skipped; malformed <init> suffixes end the trace.
    assert.deepEqual(forged.finish(), {type, firstFrame: symbol.endsWith('<init>') ? null : MAIN});
  }
  for (const fake of [`${type}${SECRET}`, `com.github.javaparser.resolution.${SECRET}`, `com.github.javaparser.symbolsolver.${SECRET}`]) {
    const collector = createJavaDiagnosticCollector();
    collector.push(Buffer.from(`${fake}: ${SECRET}\n\tat ${MAIN}(Main.java:1)\n`));
    assert.equal(collector.finish(), null);
  }
});

test('concurrent receipts are unique and never replace an earlier receipt', async t => {
  const directory = await fixture(t);
  const first = await saveJavaDiagnosticReceipt(directory, {type: OOM, firstFrame: MAIN});
  const before = await fs.readFile(first.path);
  const receipts = await Promise.all(Array.from({length: 12}, () => saveJavaDiagnosticReceipt(directory, null)));
  assert.equal(new Set([first, ...receipts].map(item => item.path)).size, 13);
  assert.deepEqual(await fs.readFile(first.path), before);
  for (const receipt of receipts) assert.deepEqual(await contents(receipt), unknown);
});

test('missing diagnostics remain explicitly unclassified, not inferred from error message', async t => {
  const directory = await fixture(t);
  const error = new SafeError(`${OOM}: ${SECRET}`); error.javaExitCode=1;
  const result = await recordJavaIndexFailure(error, context(directory));
  assert.equal(result, error);
  assert.deepEqual(await contents(result.javaDiagnosticReceipt), unknown);
});

test('timeout, cancellation and output limits never become OOM, even with forged diagnostics', async t => {
  const directory = await fixture(t);
  for (const [message, aborted] of [['分析超时', false], ['分析已取消', false], ['分析输出超过限制', false], ['Java failed', true]]) {
    const error = new SafeError(message); error.javaExitCode=1;
    error.javaDiagnostic = {type: OOM, firstFrame: MAIN};
    const result = await recordJavaIndexFailure(error, {...context(directory), aborted});
    assert.deepEqual(result.javaDiagnosticReceipt, {status:'not-applicable'});
    assert.deepEqual(await fs.readdir(directory), []);
    assert.ok(!result.message.includes(OOM));
    if (message === '分析超时') {
      assert.match(result.message, /Java 分析达到总时限：已用堆上限 4 GB、工程 42 个文件.*181 秒.*180 秒.*可缩小分析范围/);
      assert.equal(result.cause, error);
    } else assert.equal(result, error);
  }
});

test('write failure is explicit, never masks the original Java failure or leaks filesystem errors', async t => {
  const directory = await fixture(t);
  for (const message of ['Java 执行失败 (1)', '分析超时', '分析已取消']) {
    const error = new SafeError(message); error.javaExitCode=1;
    error.javaDiagnostic = {type: OOM, firstFrame: MAIN};
    const result = await recordJavaIndexFailure(error, context(path.join(directory, SECRET, 'missing')));
    assert.deepEqual(result.javaDiagnosticReceipt, {status: message==='Java 执行失败 (1)'?'not-saved':'not-applicable'});
    if(message==='Java 执行失败 (1)') assert.match(result.message, /Java 脱敏诊断未保存/);
    else assert.doesNotMatch(result.message, /Java 脱敏诊断未保存/);
    assert.ok(!result.message.includes(SECRET));
    if (message === '分析超时') assert.equal(result.cause, error);
    else { assert.equal(result, error); assert.ok(result.message.startsWith(message)); }
  }
  assert.deepEqual(await fs.readdir(directory), []);
});

test('startup errors and signal exits never create JVM failure receipts', async t => {
  const directory=await fixture(t);
  for(const exitCode of [undefined,null,0,-9]) {
    const error=new SafeError('Java did not complete');error.javaExitCode=exitCode;error.javaDiagnostic={type:OOM,firstFrame:MAIN};
    assert.deepEqual((await recordJavaIndexFailure(error,context(directory))).javaDiagnosticReceipt,{status:'not-applicable'});
  }
  assert.deepEqual(await fs.readdir(directory),[]);
});

test('symlink build directories are rejected without writing to their target', {skip: process.platform === 'win32'}, async t => {
  const directory = await fixture(t);
  const target = path.join(directory, 'owned');
  await fs.mkdir(target);
  const link = path.join(directory, 'linked');
  await fs.symlink(target, link);
  assert.deepEqual(await saveJavaDiagnosticReceipt(link, {type: OOM, firstFrame: MAIN}), {status: 'not-saved'});
  assert.deepEqual(await fs.readdir(target), []);
});
