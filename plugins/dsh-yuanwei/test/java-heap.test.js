import test from 'node:test';
import assert from 'node:assert/strict';
import {analyzerHeapLimit, ownedJavaEnvironment, run} from '../core.js';

test('Java heap leaves native and Host headroom at memory tiers', () => {
  assert.equal(analyzerHeapLimit(8 * 1024 ** 3), '-Xmx2g');
  assert.equal(analyzerHeapLimit(16 * 1024 ** 3), '-Xmx4g');
  assert.equal(analyzerHeapLimit(24 * 1024 ** 3), '-Xmx6g');
  assert.equal(analyzerHeapLimit(32 * 1024 ** 3), '-Xmx8g');
  assert.equal(analyzerHeapLimit(64 * 1024 ** 3), '-Xmx16g');
  assert.equal(analyzerHeapLimit(25 * 1024 ** 3), '-Xmx7g');
  for(const total of [NaN,Infinity,0,-1]) assert.throws(()=>analyzerHeapLimit(total),/物理内存/);
  for(let gib=17;gib<=64;gib++) assert.ok(Number(analyzerHeapLimit(gib*1024**3).slice(4,-1))>=gib/4);
  // Review-4 explicitly caps large hosts at 16g, superseding the unbounded 25% rule.
  for(const gib of [65,128,256,4096]) assert.equal(analyzerHeapLimit(gib*1024**3),'-Xmx16g');
});

test('owned Java drops injected JVM options without mutating Host environment',()=>{
  const source=Object.freeze({PATH:'/fixture',JAVA_TOOL_OPTIONS:'-Xmx99g',_JAVA_OPTIONS:'-Xmx98g',JDK_JAVA_OPTIONS:'-Xmx97g',jdk_java_options:'-Xmx96g'});
  assert.deepEqual(ownedJavaEnvironment(source),{PATH:'/fixture'});
  assert.equal(source.JAVA_TOOL_OPTIONS,'-Xmx99g');
});

test('generic child stderr remains discarded despite Java-looking trace', async () => {
  await assert.rejects(run(process.execPath, ['-e', "process.stderr.write('java.lang.OutOfMemoryError: secret-value\\n\\tat io.traqen.javaindex.Main.main(Main.java:1)\\n');process.exitCode=1"]), error => {
    assert.equal(error.javaDiagnostic, undefined);
    assert.ok(!error.message.includes('secret-value'));
    assert.ok(!error.message.includes('OutOfMemoryError'));
    return true;
  });
});
