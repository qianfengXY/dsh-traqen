import { sameOpen } from '../open-identity.js';
import os from 'node:os';
import fsSync from 'node:fs';
import {createHash} from 'node:crypto';
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

// Dependency simulation only: no Windows machine, subprocess, or source content.
async function harness({ nativeResult, changeIdentity = false } = {}) {
  const source = await fs.readFile(new URL('../private-cache.js', import.meta.url), 'utf8');
  const body = source.replaceAll('\r\n', '\n').replace(/^import .*;\n/gm, '').replaceAll('export async function', 'async function').replaceAll('export function', 'function').replaceAll('import.meta.url', '"file:///C:/fixture/private-cache.js"');
  const calls = []; let stats = 0;
  const ordinary = { isFile: () => true, isSymbolicLink: () => false, nlink: 1, dev: 1, ino: 2, mode: 0o600 };
  const filesystem = { promises: { lstat: async () => ({ ...ordinary, ino: changeIdentity && ++stats > 1 ? 3 : 2 }) }, lstatSync: () => { throw Error('synchronous filesystem access'); } };
  const execFile = (command, args, options, done) => {
    const call = { command, args, options }; calls.push(call);
    setImmediate(() => {
      if (command.endsWith('where.exe')) done(null, 'C:\\Python\\python.exe\r\n', '');
      else if (args.includes('-c')) done(null, 'private-python-ok\n', '');
      else { const result = typeof nativeResult === 'function' ? nativeResult(JSON.parse(call.input)) : nativeResult ?? { stdout: 'private-cache-ok' }; done(result.error ?? null, result.stdout ?? '', result.stderr ?? ''); }
    });
    return { stdin: { on() {}, end(input) { call.input = input; } } };
  };
  const api = new Function('fs', 'path', 'spawnSync', 'execFile', 'fileURLToPath', 'samePath', 'process', body + '\nreturn {assertInstallTreeAsync,assertInstallFileAsync,assertNoReparseTreeAsync,assertPrivateFileAsync};')(
    filesystem, path.win32, () => { throw Error('synchronous subprocess'); }, execFile, fileURLToPath, (a, b) => a === b,
    { platform: 'win32', env: { SystemRoot: 'C:\\Windows', PATH: 'C:\\Python' } });
  return { ...api, calls };
}

test('async native tree and file checks never invoke synchronous discovery or IO', async () => {
  const h = await harness(); let ticks = 0;
  setImmediate(() => ticks++);
  await h.assertNoReparseTreeAsync('C:\\cache', 'C:\\cache\\build\\snapshot', 30000);
  assert.ok(ticks > 0); assert.equal(h.calls.length, 3); // where + isolated probe + one subtree audit
  assert.deepEqual(JSON.parse(h.calls[2].input), { action: 'verify-directory-tree', path: 'C:\\cache', directory: 'C:\\cache\\build\\snapshot' });
  assert.ok(h.calls.every(call => call.options.timeout > 0 && call.options.timeout <= 20000));
  assert.equal(h.calls[2].options.cwd, 'C:\\Windows\\System32');
  await h.assertPrivateFileAsync('C:\\cache\\index.json', 30000);
  assert.equal(h.calls.length, 4); assert.equal(JSON.parse(h.calls[3].input).action, 'verify-file');
  assert.equal(h.calls[3].args[0], '-I');
});
test('async native helpers preserve boundary, ACL, timeout and file identity rejection', async () => {
  const h = await harness();
  await assert.rejects(h.assertNoReparseTreeAsync('C:\\cache', 'D:\\outside'), /subtree/); assert.equal(h.calls.length, 0);
  const denied = await harness({ nativeResult: { error: { code: 1 }, stderr: 'native secret details' } });
  await assert.rejects(denied.assertPrivateFileAsync('C:\\cache\\index.json', 30000), { message: 'Private cache ACL unavailable or rejected' });
  const timed = await harness({ nativeResult: { error: { killed: true, code: null } } });
  await assert.rejects(timed.assertPrivateFileAsync('C:\\cache\\index.json', 30000), { code: 'CODE_ASSETS_BUDGET_ELAPSED' });
  const entries = await harness({ nativeResult: { error: { code: 1 }, stderr: 'private-cache-budget-entries' } });
  await assert.rejects(entries.assertNoReparseTreeAsync('C:\\cache', 'C:\\cache\\snapshot', 30000), { code: 'CODE_ASSETS_BUDGET_ENTRIES' });
  const replaced = await harness({ changeIdentity: true });
  await assert.rejects(replaced.assertPrivateFileAsync('C:\\cache\\index.json', 30000), /file changed/);
});

// Run the real bounded reader against synthetic files, with only the platform
// and native process boundary simulated. The same files fail cache admission.
async function installation(t, reparse = false) {
  const dir = await fs.mkdtemp(path.join(os.tmpdir(), 't102-'));
  t.after(() => fs.rm(dir, {recursive:true, force:true}));
  const jar = path.join(dir, 'traqen-java.jar');
  await fs.writeFile(jar, 'ABC');
  await fs.writeFile(path.join(dir, 'manifest.json'), JSON.stringify({jarSha256:createHash('sha256').update('ABC').digest('hex')}));
  const actions = [];
  const h = await harness({nativeResult({action, file}) {
    actions.push(action);
    if (reparse && file?.endsWith('traqen-java.jar')) return {error:{code:1}, stderr:'install-reparse-point'};
    return ['verify-install-tree','verify-install-file'].includes(action) ? {stdout:'private-cache-ok'} : {error:{code:1},stderr:'Nonprivate access rule'};
  }});
  const source = await fs.readFile(new URL('../resilience.js', import.meta.url), 'utf8');
  const body = source.slice(source.indexOf('export const RUNTIME_JAR_MAX_BYTES'),source.indexOf('/** Free-space')).replaceAll('export ', '');
  const identity = new Function('sameOpen', 'process','fs','fsSync','path','createHash','assertInstallTreeAsync','assertInstallFileAsync',body+'\nreturn runtimeJarIdentity;')(sameOpen,
    {platform:'win32'}, fs, fsSync, path, createHash, h.assertInstallTreeAsync, h.assertInstallFileAsync);
  return {jar, actions, h, check:() => identity(dir)};
}
test('T102 inherited install ACL', async t => {
  const f = await installation(t);
  assert.equal((await f.check()).ok,true);
  assert.deepEqual(f.actions,['verify-install-tree','verify-install-file','verify-install-file']);
});
test('T102 one-byte mismatch', async t => {
  const f = await installation(t); await fs.writeFile(f.jar,'ABD');
  const result = await f.check();
  assert.equal(result.code,'RUNTIME_JAR_HASH_MISMATCH'); assert.match(result.message,/文件与清单不一致/);
});
test('T102 linked JAR', async t => {
  const f = await installation(t,true);
  const result = await f.check();
  assert.equal(result.code,'RUNTIME_JAR_IDENTITY_UNKNOWN'); assert.match(result.message,/重解析点/);
  await fs.rename(f.jar, f.jar+'.real'); await fs.symlink(f.jar+'.real', f.jar);
  const linked = await f.check(); assert.equal(linked.code,'RUNTIME_JAR_IDENTITY_UNKNOWN'); assert.match(linked.message,/符号链接/);
  assert.equal(f.actions.filter(a=>a==='verify-install-file').length,3);
});
test('T102 nonprivate cache denied', async t => {
  const {h, actions} = await installation(t);
  await assert.rejects(h.assertPrivateFileAsync('C:\\cache\\index.json'), /ACL/);
  await assert.rejects(h.assertNoReparseTreeAsync('C:\\cache','C:\\cache\\build'), /ACL/);
  assert.deepEqual(actions,['verify-file','verify-directory-tree']);
});
