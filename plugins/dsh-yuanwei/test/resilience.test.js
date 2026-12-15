import test from 'node:test';
import assert from 'node:assert/strict';
import * as fs from 'node:fs/promises';
import fsSync from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { renameRetrySync, renameRetry, scrubEnvironment, scaledTimeout, diskHeadroom, pruneBuilds, pointerBuildIds,
  MachineLock, writeCodeCheckpoint, findCodeCheckpoint, adoptCodeCheckpoint, runtimeJarIdentity, sha256File } from '../resilience.js';

const temp = async () => fs.realpath(await fs.mkdtemp(path.join(os.tmpdir(), 't89-')));
import * as resilience from '../resilience.js';
import * as checkpoints from '../code-checkpoint.js';
import * as retention from '../build-retention.js';

const denied = code => Object.assign(new Error(code), { code });

test('T89 rename retries only Windows sharing conflicts, with a bounded budget', async () => {
  let calls = 0; const sleeps = [];
  renameRetrySync('a', 'b', { platform: 'win32', rename: () => { if (++calls < 4) throw denied('EPERM'); }, sleep: ms => sleeps.push(ms) });
  assert.equal(calls, 4); assert.deepEqual(sleeps, [10, 20, 40]);
  calls = 0;
  assert.throws(() => renameRetrySync('a', 'b', { platform: 'win32', rename: () => { calls++; throw denied('EBUSY'); }, sleep: () => {} }), /EBUSY/);
  assert.equal(calls, 6);
  calls = 0;
  assert.throws(() => renameRetrySync('a', 'b', { platform: 'darwin', rename: () => { calls++; throw denied('EPERM'); }, sleep: () => {} }), /EPERM/);
  assert.equal(calls, 1);
  calls = 0;
  assert.throws(() => renameRetrySync('a', 'b', { platform: 'win32', rename: () => { calls++; throw denied('ENOENT'); }, sleep: () => {} }), /ENOENT/);
  assert.equal(calls, 1);
  calls = 0;
  await renameRetry('a', 'b', { platform: 'win32', rename: async () => { if (++calls < 3) throw denied('EACCES'); } });
  assert.equal(calls, 3);
});

test('T89 child environment drops credential-named variables and keeps the toolchain', () => {
  const env = scrubEnvironment({ PATH: '/bin', JAVA_HOME: '/jdk', OPENAI_API_KEY: 'x', ANTHROPIC_AUTH_TOKEN: 'x', GITHUB_TOKEN: 'x', DB_PASSWORD: 'x', AWS_SECRET_ACCESS_KEY: 'x',
    SystemRoot: 'C:\\Windows', TEMP: '/tmp', AUTHOR: 'kept', TOKENIZERS_PARALLELISM: 'kept', HTTPS_PROXY: 'kept' });
  assert.deepEqual(Object.keys(env).sort(), ['AUTHOR', 'JAVA_HOME', 'PATH', 'SystemRoot', 'TEMP', 'TOKENIZERS_PARALLELISM']);
});

test('T89 scaled timeouts grow with the work and stay capped', () => {
  assert.equal(scaledTimeout(180000, 0, 3000), 180000);
  assert.equal(scaledTimeout(180000, 248, 3000), 924000);
  assert.equal(scaledTimeout(180000, 1e9, 3000), 12 * 3600000);
  assert.equal(scaledTimeout(180000, NaN, 3000), 180000);
});

test('T89 removes the legacy index scanner and forwards only hardened implementations', () => {
  assert.equal(Object.hasOwn(resilience, 'scanIndexSummary'), false);
  assert.equal(Object.hasOwn(resilience, 'makeWritable'), false);
  assert.equal(pruneBuilds, retention.pruneBuilds);
  assert.equal(writeCodeCheckpoint, checkpoints.writeCodeCheckpoint);
  assert.equal(findCodeCheckpoint, checkpoints.findCodeCheckpoint);
  assert.equal(adoptCodeCheckpoint, checkpoints.adoptCodeCheckpoint);
});

test('T89 disk admission scales with project size and blocks unknown capacity', async () => {
  const small = await diskHeadroom('.', 100, { statfs: async () => ({ bavail: 10, bsize: 1024 ** 3 }) });
  assert.equal(small.ok, true);
  const large = await diskHeadroom('.', 100000, { statfs: async () => ({ bavail: 10, bsize: 1024 ** 3 }) });
  assert.equal(large.ok, false); assert.ok(large.neededBytes > 25 * 1024 ** 3);
  assert.equal((await diskHeadroom('.', 100000, { statfs: async () => { throw new Error('unsupported'); } })).ok, false);
});

test('T89 build pruning keeps referenced, recent and young builds and removes read-only snapshots', async () => {
  const cache = await temp(), now = Date.now(), make = async (name, ageMinutes) => {
    const directory = path.join(cache, name), nested = path.join(directory, 'snapshot', 'src');
    await fs.mkdir(nested, { recursive: true }); await fs.writeFile(path.join(nested, 'A.java'), 'class A {}');
    await fs.chmod(path.join(nested, 'A.java'), 0o444); await fs.chmod(nested, 0o555); await fs.chmod(path.join(directory, 'snapshot'), 0o555);
    const time = new Date(now - ageMinutes * 60000); await fs.utimes(directory, time, time);
  };
  await make('build-published', 500); await make('build-ai', 400); await make('build-old-1', 300); await make('build-old-2', 200);
  await make('build-recent-1', 100); await make('build-recent-2', 50); await make('build-young', 1);
  await fs.mkdir(path.join(cache, 'feature-groups-v1')); await fs.writeFile(path.join(cache, 'build-not-a-directory'), 'x');
  await fs.writeFile(path.join(cache, 'last-good.json'), JSON.stringify({ buildId: 'build-published' }), {mode:0o600});
  await fs.writeFile(path.join(cache, 'ai-last-good.json'), JSON.stringify({ buildId: 'build-ai' }), {mode:0o600});
  assert.deepEqual((await pointerBuildIds(cache)).sort(), ['build-ai', 'build-published']);
  const removed = await pruneBuilds(cache, await pointerBuildIds(cache), { now });
  assert.deepEqual(removed.sort(), process.platform==='win32' ? [] : ['build-old-1', 'build-old-2', 'build-recent-1']);
  assert.deepEqual((await fs.readdir(cache)).sort(), [...(process.platform==='win32'?['build-old-1','build-old-2','build-recent-1']:[]), 'ai-last-good.json', 'build-ai', 'build-not-a-directory', 'build-published', 'build-recent-2', 'build-young', 'feature-groups-v1', 'last-good.json'].sort());
  assert.deepEqual(await pruneBuilds(path.join(cache, 'missing'), []), []);
});

test('T89 machine lock serializes holders, rejects dead/unknown owners and honours cancellation', async () => {
  const directory = await temp(), lock = new MachineLock('/ignored-cache', { directory, pollMs: 10 }), order = [];
  const first = await lock.acquire(); let waited = false;
  const second = lock.acquire(undefined, () => { waited = true; }).then(release => { order.push('second'); return release; });
  await new Promise(resolve => setTimeout(resolve, 40)); order.push('first-release'); await first();
  await (await second)(); assert.deepEqual(order, ['first-release', 'second']);
  assert.equal(fsSync.existsSync(lock.file), false);
  const other = new MachineLock('/ignored-cache', { directory, pollMs: 10 }); const release = await other.acquire(undefined, () => { waited = true; });
  assert.equal(JSON.parse(await fs.readFile(lock.file, 'utf8')).pid, process.pid);
  // A live foreign holder: the waiter reports waiting and aborts cleanly without touching the lock.
  const third = new MachineLock('/ignored-cache', { directory, pollMs: 10 }), controller = new AbortController(); waited = false;
  const timer = setTimeout(() => controller.abort(), 20000);
  const pending = third.acquire(controller.signal, () => { waited = true; controller.abort(); });
  try { await assert.rejects(pending); } finally { clearTimeout(timer); }
  assert.equal(waited, true); assert.equal(JSON.parse(await fs.readFile(lock.file, 'utf8')).pid, process.pid);
  await release(); await release(); assert.equal(fsSync.existsSync(lock.file), false);
  // An old heartbeat proves neither owner death nor absence of orphan JVMs.
  await fs.writeFile(lock.file, JSON.stringify({ pid: 1, host: 'another-host', token: 'x' }), {mode:0o600}); const past = new Date(Date.now() - 3600000); await fs.utimes(lock.file, past, past);
  await assert.rejects(new MachineLock('/ignored-cache', { directory, pollMs: 10 }).acquire(),{code:'MACHINE_LOCK_UNKNOWN_OWNER'});
});

test('T89 old index-only checkpoint markers cannot authorize discovery or adoption', async () => {
  const cache = await temp(), directory = path.join(cache, 'build-legacy'), target = path.join(cache, 'build-target');
  await fs.mkdir(directory, {mode:0o700}); await fs.mkdir(target, {mode:0o700});
  const identity = {root:cache,gitRoot:cache,projectSubdir:'',commit:'a'.repeat(40),profile:'fixture',jarSha256:'b'.repeat(64),sourceRulesSha256:await checkpoints.checkpointSourceRulesIdentity()};
  const index = path.join(directory, 'index.json'); await fs.writeFile(index, '{"nodes":[],"edges":[]}', {mode:0o600});
  const legacy = {version:1,...identity,indexBytes:(await fs.stat(index)).size,indexSha256:await sha256File(index),createdAt:Date.now()};
  await fs.writeFile(path.join(directory, 'code-checkpoint.json'), JSON.stringify(legacy), {mode:0o600});
  assert.equal(await findCodeCheckpoint(cache,identity),null);
  await assert.rejects(adoptCodeCheckpoint(directory,target,identity));
  await assert.rejects(writeCodeCheckpoint(directory,identity));
  assert.deepEqual(await fs.readdir(target),[]);
  assert.equal(await fs.readFile(index,'utf8'),'{"nodes":[],"edges":[]}');
  // Complete parsed-only positive/retry/identity cases live in code-checkpoint.test.js.
});

test('T94 pointer reader returns both build IDs for large published pointers', async t => {
  const cache = await temp(); t.after(() => fs.rm(cache, {recursive:true, force:true}));
  for (const [name, buildId, size] of [['last-good.json', 'build-code', 225217], ['ai-last-good.json', 'build-ai', 87587]]) {
    const padding = 'x'.repeat(size - JSON.stringify({buildId, padding:''}).length);
    await fs.writeFile(path.join(cache, name), JSON.stringify({buildId, padding}), {mode:0o600});
  }
  assert.deepEqual(await pointerBuildIds(cache), ['build-code', 'build-ai']);
});

test('T94 pointer reader rejects valid JSON one byte over 2 MiB', async t => {
  const cache = await temp(); t.after(() => fs.rm(cache, {recursive:true, force:true}));
  const value = JSON.stringify({buildId:'build-ai'}).padEnd(2 * 1024 * 1024 + 1);
  await fs.writeFile(path.join(cache, 'ai-last-good.json'), value, {mode:0o600});
  await assert.rejects(pointerBuildIds(cache), {code:'POINTER_METADATA_UNSAFE'});
});

test('T89 pointer reader accepts only two owned fixed files at the inclusive 2 MiB limit', async t => {
  const cache=await temp();t.after(()=>fs.rm(cache,{recursive:true,force:true}));
  assert.deepEqual(await pointerBuildIds(cache),[]);
  const value=JSON.stringify({buildId:'build-code'});await fs.writeFile(path.join(cache,'last-good.json'),value.padEnd(2 * 1024 * 1024),{mode:0o600});
  await fs.writeFile(path.join(cache,'ai-last-good.json'),JSON.stringify({buildId:'build-ai'}),{mode:0o600});
  await fs.writeFile(path.join(cache,'other-pointer.json'),'{',{mode:0o600});
  assert.deepEqual(await pointerBuildIds(cache),['build-code','build-ai']);
});
test('T89 malformed, oversized, duplicate-key or invalid UTF8 pointers conservatively throw', async t => {
  const cache=await temp();t.after(()=>fs.rm(cache,{recursive:true,force:true}));const file=path.join(cache,'last-good.json');
  for(const bytes of ['{','{}','[]','{"buildId":"../build-other"}','{"buildId":"build-a","buildId":"build-b"}','{"buildId":"build-a","build\\u0049d":"build-b"}','{"buildId":"build-a"}'.padEnd(2 * 1024 * 1024 + 1),Buffer.concat([Buffer.from('{"buildId":"build-a","note":"'),Buffer.from([255]),Buffer.from('"}')])]){
    await fs.writeFile(file,bytes,{mode:0o600});await assert.rejects(pointerBuildIds(cache),{code:'POINTER_METADATA_UNSAFE'});
  }
  await fs.unlink(file);await fs.writeFile(path.join(cache,'ai-last-good.json'),'{',{mode:0o600});
  await assert.rejects(pointerBuildIds(cache),{code:'POINTER_METADATA_UNSAFE'});
  await assert.rejects(pointerBuildIds(path.join(cache,'absent-root')),{code:'POINTER_METADATA_UNSAFE'});
});
test('T89 pointer links and unowned permission boundaries never degrade into an empty keep-list', async t => {
  const cache=await temp();t.after(()=>fs.rm(cache,{recursive:true,force:true}));const source=path.join(cache,'source.json'),file=path.join(cache,'last-good.json');
  await fs.writeFile(source,'{"buildId":"build-a"}',{mode:0o600});await fs.symlink(source,file);
  await assert.rejects(pointerBuildIds(cache),{code:'POINTER_METADATA_UNSAFE'});await fs.unlink(file);
  await fs.link(source,file);await assert.rejects(pointerBuildIds(cache),{code:'POINTER_METADATA_UNSAFE'});await fs.unlink(file);
  await fs.copyFile(source,file);await fs.chmod(file,0o644);
  if(process.platform!=='win32')await assert.rejects(pointerBuildIds(cache),{code:'POINTER_METADATA_UNSAFE'});
});
test('T89 runtime identity detects a JAR that no longer matches its manifest', async () => {
  const runtime = await temp(), jar = path.join(runtime, 'traqen-java.jar'); await fs.writeFile(jar, 'jar-bytes');
  assert.deepEqual(await runtimeJarIdentity(runtime), { jarSha256: null, expected: null, ok: false, code: 'RUNTIME_JAR_IDENTITY_UNKNOWN',
    message: '无法安全确认分析器文件：manifest.json 无法读取；请检查安装目录或重新运行 prepare-runtime.py 后重试' });
  await fs.writeFile(path.join(runtime, 'manifest.json'), JSON.stringify({ jarSha256: await sha256File(jar) }));
  assert.equal((await runtimeJarIdentity(runtime)).ok, true);
  await fs.appendFile(jar, 'truncated-or-modified');
  assert.equal((await runtimeJarIdentity(runtime)).ok, false);
});
