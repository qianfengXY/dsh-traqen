import test from 'node:test';
import assert from 'node:assert/strict';
import { run } from '../core.js';

test('output overflow remains a failure even when the child exits successfully', async () => {
  await assert.rejects(run(process.execPath, ['-e', "process.stdout.write('x'.repeat(8192))"], { limit: 64 }), /输出超过限制/);
});
test('timeout escalates past an ignored SIGTERM and waits for process shutdown', { timeout: 6000 }, async () => {
  const started = Date.now();
  await assert.rejects(run(process.execPath, ['-e', "process.on('SIGTERM',()=>{});setInterval(()=>{},1000)"], { timeout: 200 }), /分析超时/);
  assert.ok(Date.now() - started < 4000);
});
test('an already-aborted operation starts no subprocess', async () => {
  const controller = new AbortController(); controller.abort();
  await assert.rejects(run('/not/a/real/executable', [], { signal: controller.signal }), /分析已取消/);
});
