import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

// Dependency simulation only: no Windows machine, subprocess, or source content.
async function harness({ nativeResult, changeIdentity = false } = {}) {
  const source = await fs.readFile(new URL('../private-cache.js', import.meta.url), 'utf8');
  const body = source.replace(/^import .*;\n/gm, '').replaceAll('export async function', 'async function').replaceAll('export function', 'function').replaceAll('import.meta.url', '"file:///fixture/private-cache.js"');
  const calls = []; let stats = 0;
  const ordinary = { isFile: () => true, isSymbolicLink: () => false, nlink: 1, dev: 1, ino: 2, mode: 0o600 };
  const filesystem = { promises: { lstat: async () => ({ ...ordinary, ino: changeIdentity && ++stats > 1 ? 3 : 2 }) }, lstatSync: () => { throw Error('synchronous filesystem access'); } };
  const execFile = (command, args, options, done) => {
    const call = { command, args, options }; calls.push(call);
    setImmediate(() => {
      if (command.endsWith('where.exe')) done(null, 'C:\\Python\\python.exe\r\n', '');
      else if (args.includes('-c')) done(null, 'private-python-ok\n', '');
      else { const result = nativeResult ?? { stdout: 'private-cache-ok' }; done(result.error ?? null, result.stdout ?? '', result.stderr ?? ''); }
    });
    return { stdin: { on() {}, end(input) { call.input = input; } } };
  };
  const api = new Function('fs', 'path', 'spawnSync', 'execFile', 'fileURLToPath', 'samePath', 'process', body + '\nreturn {assertNoReparseTreeAsync,assertPrivateFileAsync};')(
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
