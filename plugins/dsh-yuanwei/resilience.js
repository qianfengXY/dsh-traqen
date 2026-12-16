import { sameOpen } from './open-identity.js';
// T89: scale / reliability primitives shared by the Host-side engine.
// Nothing here reads source text, configuration values or model content.
import fsSync from 'node:fs';
import * as fs from 'node:fs/promises';
import path from 'node:path';
import os from 'node:os';
import { createHash, randomUUID } from 'node:crypto';
import { assertInstallTreeAsync, assertInstallFileAsync, ensurePrivateDirectory, assertNoReparseTreeAsync, assertPrivateFileAsync } from './private-cache.js';
import { MAX_POINTER_BYTES } from './build-retention.js';
import { createOwnedCodeReader } from './code-assets.js';

const BUILD = /^build-[a-zA-Z0-9-]+$/;
const SHARING = new Set(['EPERM', 'EBUSY', 'EACCES']);
const RENAME_ATTEMPTS = 6; // 10+20+40+80+160 ms, the same budget as atomic_io.py / AtomicOutput.java

/** Windows scanners/readers can briefly deny replacing a file. Bounded, never a copy or in-place write. */
export function renameRetrySync(from, to, { platform = process.platform, rename = fsSync.renameSync, sleep = sleepSync } = {}) {
  for (let attempt = 0; ; attempt++) {
    try { return rename(from, to); }
    catch (error) {
      if (platform !== 'win32' || !SHARING.has(error?.code) || attempt + 1 >= RENAME_ATTEMPTS) throw error;
      sleep(10 * 2 ** attempt);
    }
  }
}
export async function renameRetry(from, to, { platform = process.platform, rename = fs.rename } = {}) {
  for (let attempt = 0; ; attempt++) {
    try { return await rename(from, to); }
    catch (error) {
      if (platform !== 'win32' || !SHARING.has(error?.code) || attempt + 1 >= RENAME_ATTEMPTS) throw error;
      await new Promise(resolve => setTimeout(resolve, 10 * 2 ** attempt));
    }
  }
}
function sleepSync(ms) { Atomics.wait(new Int32Array(new SharedArrayBuffer(4)), 0, 0, ms); }

/** Owned children never need the Host's provider credentials. Names only; values are never inspected or logged. */
const SECRET_NAME = /KEY|TOKEN|SECRET|PASSWORD|PASSWD|CREDENTIAL|AUTH|COOKIE/;
const HARMLESS_NAMES = new Set(['AUTHOR', 'TOKENIZERSPARALLELISM']);
const INJECTION_NAMES = new Set(['JAVATOOLOPTIONS', 'JAVAOPTIONS', 'JDKJAVAOPTIONS', 'JDKJAVACOPTIONS', 'JAVAOPTS', 'CLASSPATH', 'MAVENOPTS', 'GRADLEOPTS', 'LDPRELOAD', 'LDLIBRARYPATH', 'NODEOPTIONS', 'PYTHONPATH', 'PYTHONHOME', 'PYTHONSTARTUP', 'BASHENV', 'ENV', 'HTTPPROXY', 'HTTPSPROXY', 'ALLPROXY']);
export function scrubEnvironment(env = process.env) {
  // Filter names before accessing values (including getters). Concatenated,
  // camelCase and punctuation-separated credential names are equally unsafe.
  return Object.fromEntries(Object.keys(env).filter(key => {
    const name = key.toUpperCase().replace(/[^A-Z0-9]/g, '');
    return !INJECTION_NAMES.has(name) && !name.startsWith('DYLD') && (HARMLESS_NAMES.has(name) || !SECRET_NAME.test(name));
  }).map(key => [key, env[key]]));
}

/** Timeouts that follow the size of the work instead of one fixed wall clock. */
export function scaledTimeout(baseMs, units, perUnitMs, capMs = 12 * 3_600_000) {
  const count = Number.isFinite(units) && units > 0 ? units : 0;
  return Math.min(capMs, Math.max(baseMs, Math.round(baseMs + count * perUnitMs)));
}
export async function fileMiB(file) { try { return (await fs.stat(file)).size / (1024 * 1024); } catch { return 0; } }

/** Only the parent's owned runner may launch Java (cancellation/env/process-group contract).
 * runner(command,args,{signal,timeout,maxBuffer,cwd,env}) returns {stdout,stderr,code?}
 * or a string/Buffer banner. Unknown/error/nonzero results NEVER authorize execution. */
export async function javaMajor(java, { runner, signal, timeout = 15000, cwd, env = process.env } = {}) {
  const unknown = () => Object.assign(new Error('无法安全确认 Java 版本；请检查受控运行器与 JDK 后重试'), { code: 'JAVA_VERSION_UNKNOWN' });
  const cancelled = () => { if (signal?.aborted) throw signal.reason instanceof Error ? signal.reason : new Error('Cancelled'); };
  cancelled();
  if (typeof runner !== 'function' || !Number.isSafeInteger(timeout) || timeout < 1) throw unknown();
  let result;
  try { result = await runner(java, ['-version'], { signal, timeout, maxBuffer: 16384, cwd, env: scrubEnvironment(env) }); }
  catch { cancelled(); throw unknown(); }
  cancelled();
  if (result?.error || result?.killed || result?.cancelled || result?.timedOut || result?.code !== undefined && result.code !== 0 || result?.status !== undefined && result.status !== 0) throw unknown();
  const parts = typeof result === 'string' || Buffer.isBuffer(result) ? [result] : [result?.stdout ?? '', result?.stderr ?? ''];
  if (parts.some(v => typeof v !== 'string' && !Buffer.isBuffer(v)) || parts.reduce((n,v) => n + Buffer.byteLength(v), 0) > 16384) throw unknown();
  const banners = parts.join('\n').split(/\r?\n/).filter(line => /^(?:openjdk|java) version "/.test(line));
  if (banners.length !== 1) throw unknown();
  const match = /^(?:openjdk|java) version "(\d{1,3})(?:\.(\d{1,3}))?(?:[.\-_+][0-9A-Za-z.\-_+]*)?"(?: |$)/.exec(banners[0]);
  if (!match) throw unknown();
  const major = Number(match[1]) === 1 ? Number(match[2]) : Number(match[1]);
  if (!Number.isSafeInteger(major) || major < 1) throw unknown();
  return major;
}

export async function sha256File(file) {
  const hash = createHash('sha256');
  for await (const chunk of fsSync.createReadStream(file)) hash.update(chunk);
  return hash.digest('hex');
}
export const RUNTIME_JAR_MAX_BYTES = 256 * 1024 * 1024;
/** A half-copied, unowned or unverifiable runtime must never be admitted.
 * Tests/callers may tighten the byte limit, never raise the 256 MiB ceiling. */
export async function runtimeJarIdentity(runtime, { maxJarBytes = RUNTIME_JAR_MAX_BYTES } = {}) {
  const unknown = reason => ({ jarSha256: null, expected: null, ok: false, code: 'RUNTIME_JAR_IDENTITY_UNKNOWN',
    message: `无法安全确认分析器文件：${reason}；请检查安装目录或重新运行 prepare-runtime.py 后重试` });
  if (!Number.isSafeInteger(maxJarBytes) || maxJarBytes < 1 || maxJarBytes > RUNTIME_JAR_MAX_BYTES) return unknown('大小限制无效');
  const windows = process.platform === 'win32';
  const unsafeMode = stat => !windows && (stat.uid !== process.getuid() || (stat.mode & 0o022) !== 0);
  const same = (a,b) => a.dev === b.dev && a.ino === b.ino && a.size === b.size && a.mtimeMs === b.mtimeMs && a.ctimeMs === b.ctimeMs;
  const linked = '存在符号链接、目录联接或重解析点', changed = '读取期间文件或目录发生变化';
  let manifestHandle, jarHandle, reason = '安装目录不可访问';
  try {
    const rootStat = await fs.lstat(runtime);
    if (rootStat.isSymbolicLink()) return unknown(linked);
    if (!rootStat.isDirectory() || unsafeMode(rootStat)) return unknown('安装目录类型或权限不符合要求');
    if (windows) {
      reason = '安装目录重解析点检查失败';
      await assertInstallTreeAsync(runtime);
    }
    const root = await fs.realpath(runtime);
    const open = async name => {
      const file = path.join(root, name);
      reason = `${name} 无法读取`;
      const before = await fs.lstat(file);
      if (before.isSymbolicLink()) return unknown(linked);
      if (!before.isFile() || before.nlink !== 1 || unsafeMode(before)) return unknown(`${name} 不是单链接普通文件或权限不符合要求`);
      if (windows) {
        reason = `${name} 重解析点检查失败`;
        await assertInstallFileAsync(runtime, path.join(runtime,name));
      }
      reason = `${name} 无法读取`;
      const handle = await fs.open(file, fsSync.constants.O_RDONLY | (fsSync.constants.O_NOFOLLOW ?? 0));
      return {handle,before,file};
    };
    const manifest = await open('manifest.json');
    if (!manifest.handle) return manifest;
    manifestHandle = manifest.handle;
    const manifestOpened = await manifestHandle.stat();
    if (!sameOpen(manifest.before, manifestOpened)) return unknown(changed);
    if (manifest.before.size > 4096) return unknown('清单大小超限');
    const buffer = Buffer.alloc(4097), {bytesRead} = await manifestHandle.read(buffer,0,buffer.length,0);
    if (bytesRead !== manifest.before.size || bytesRead > 4096 || !same(manifestOpened,await manifestHandle.stat()) || !same(manifest.before,await fs.lstat(manifest.file))) return unknown(changed);
    reason = '清单格式无效';
    const expected = JSON.parse(new TextDecoder('utf-8',{fatal:true}).decode(buffer.subarray(0,bytesRead)))?.jarSha256;
    if (typeof expected !== 'string' || !/^[a-fA-F0-9]{64}$/.test(expected)) return unknown(reason);
    const jar = await open('traqen-java.jar');
    if (!jar.handle) return jar;
    jarHandle = jar.handle;
    const jarOpened = await jarHandle.stat();
    if (!sameOpen(jar.before, jarOpened)) return unknown(changed);
    if (jar.before.size > maxJarBytes) return unknown('JAR 大小超限');
    const hash = createHash('sha256'); let size = 0;
    // end is inclusive: at most cap+1 bytes, even if a concurrent writer grows it.
    for await (const chunk of jarHandle.createReadStream({autoClose:false,end:maxJarBytes})) { hash.update(chunk); size += chunk.length; }
    if (size > maxJarBytes || size !== jar.before.size || !same(jarOpened,await jarHandle.stat()) || !same(jar.before,await fs.lstat(jar.file)) || !same(manifest.before,await fs.lstat(manifest.file)) || await fs.realpath(runtime) !== root) return unknown(changed);
    const afterRoot = await fs.lstat(runtime);
    if (afterRoot.isSymbolicLink() || afterRoot.dev !== rootStat.dev || afterRoot.ino !== rootStat.ino || unsafeMode(afterRoot)) return unknown(changed);
    const jarSha256 = hash.digest('hex'), identity = {jarSha256,expected:expected.toLowerCase()};
    if (identity.expected !== jarSha256) return {...identity,ok:false,code:'RUNTIME_JAR_HASH_MISMATCH',
      message:'分析器文件与清单不一致（可能更新中断或文件损坏）；请重新运行 prepare-runtime.py 后重试'};
    return {...identity,ok:true};
  } catch (error) {
    return unknown(error.code === 'INSTALL_REPARSE' || error.code === 'ELOOP' ? linked : reason);
  } finally { await manifestHandle?.close(); await jarHandle?.close(); }
}

/** Free-space admission. Estimate: ~256 KiB of artifacts per Java file per build, plus 1 GiB. */
export async function diskHeadroom(directory, javaFiles, { statfs = fs.statfs } = {}) {
  const needed = Number.isSafeInteger(javaFiles) && javaFiles >= 0 ? 1024 ** 3 + javaFiles * 256 * 1024 : null;
  const neededBytes = Number.isSafeInteger(needed) ? needed : null;
  const unknown = { ok: false, unknown: true, freeBytes: null, neededBytes };
  if(neededBytes===null)return unknown;
  try {
    const info=await statfs(directory);
    if(!['number','bigint'].includes(typeof info?.bavail)||!['number','bigint'].includes(typeof info?.bsize))return unknown;
    const blocks=Number(info.bavail),size=Number(info.bsize),freeBytes=blocks*size;
    if(!Number.isSafeInteger(blocks)||blocks<0||!Number.isSafeInteger(size)||size<=0||!Number.isSafeInteger(freeBytes))return unknown;
    return { ok: freeBytes >= neededBytes, unknown: false, freeBytes, neededBytes };
  } catch { return unknown; }
}

/** Exactly two owned metadata files, <=2 MiB each. Missing is allowed; any
 * malformed/unowned/changed pointer blocks retention and checkpoint discovery. */
export async function pointerBuildIds(cache) {
  try {
    const root=path.resolve(cache),reader=await createOwnedCodeReader(root,true),ids=[],missing=[];
    const {stat:rootStat}=await reader.checked(root,true);
    if(process.platform!=='win32'&&(rootStat.mode&0o077n)!==0n)throw Error('Nonprivate cache');
    for(const name of ['last-good.json','ai-last-good.json']){
      const file=path.join(root,name);let value;
      try{const {stat}=await reader.checked(file);if(process.platform!=='win32'&&(stat.mode&0o077n)!==0n)throw Error('Nonprivate pointer');({value}=await reader.json(file,MAX_POINTER_BYTES));}catch(error){if(error.code==='ENOENT'){missing.push(file);continue;}throw error;}
      if(!value||typeof value!=='object'||Array.isArray(value)||typeof value.buildId!=='string'||value.buildId.length>255||!BUILD.test(value.buildId))throw Error('Invalid pointer');
      ids.push(value.buildId);
    }
    await reader.recheck();
    for(const file of missing){try{await fs.lstat(file);}catch(error){if(error.code==='ENOENT')continue;throw error;}throw Error('Pointer appeared');}
    return ids;
  }catch{throw Object.assign(new Error('发布指针无法安全确认；已停止清理与检查点恢复'),{code:'POINTER_METADATA_UNSAFE'});}
}

/** Same OS account, every cache root/profile: desktop and web share this namespace.
 * Never derive it from the selected project, cacheRoot, HOME or TMP environment.
 * `directory` is an explicit isolated-test/administrator override, not a cache path. */
export function machineLockDirectory() { return path.join(os.userInfo().homedir, '.traqen-machine-locks'); }
const lockError = code => Object.assign(new Error(code === 'MACHINE_LOCK_DEAD_OWNER'
  ? '分析锁进程已结束；请确认没有遗留分析或孤儿 Java 进程后，人工清理机器锁再重试'
  : '无法确认分析锁归属、权限或路径身份，未启动分析；请确认没有遗留分析或孤儿 Java 进程后人工检查机器锁'), { code });
const sameInode = (a,b) => a.dev === b.dev && a.ino === b.ino;
function abortCheck(signal) { if (signal?.aborted) throw signal.reason instanceof Error ? signal.reason : new Error('Cancelled'); }
function lockWait(ms, signal) {
  return new Promise((resolve,reject) => {
    const cleanup = () => { clearTimeout(timer); signal?.removeEventListener('abort',stop); };
    const stop = () => { cleanup(); reject(signal.reason instanceof Error ? signal.reason : new Error('Cancelled')); };
    const timer = setTimeout(() => { cleanup(); resolve(); },ms);
    signal?.addEventListener('abort',stop,{once:true}); if(signal?.aborted)stop();
  });
}
/** No automatic stale reclamation: PID death does not prove its JVM children died.
 * mtime is diagnostic only. An alive PID is never stolen, and even confirmed dead
 * owners require operator reconciliation. This also removes rename-aside races.
 * Heartbeats use the held descriptor, never a possibly replaced lock pathname. */
export class MachineLock {
  constructor(_cacheRoot, { directory = machineLockDirectory(), pollMs = 2000, heartbeatMs = 30_000, initializationMs = 1000, probePid = pid => process.kill(pid,0) } = {}) {
    if(!path.isAbsolute(directory)||!Number.isSafeInteger(pollMs)||pollMs<1||!Number.isSafeInteger(heartbeatMs)||heartbeatMs<1||!Number.isSafeInteger(initializationMs)||initializationMs<1||initializationMs>1000)throw lockError('MACHINE_LOCK_UNSAFE_PATH');
    this.directory=path.resolve(directory);this.file=path.join(this.directory,'analysis-machine.lock');this.pollMs=pollMs;this.heartbeatMs=heartbeatMs;this.initializationMs=initializationMs;this.probePid=probePid;
  }
  async #checkRoot() {
    const stat=await fs.lstat(this.directory);
    if(!stat.isDirectory()||stat.isSymbolicLink()||!sameInode(stat,this.rootStat)||await fs.realpath(this.directory)!==this.directory)throw lockError('MACHINE_LOCK_IDENTITY_CHANGED');
    if(process.platform==='win32')await assertNoReparseTreeAsync(path.dirname(this.directory),this.directory);
    else if(typeof process.getuid!=='function'||stat.uid!==process.getuid()||(stat.mode&0o077)!==0)throw lockError('MACHINE_LOCK_UNSAFE_PATH');
  }
  async #prepare() {
    const parent=await fs.realpath(path.dirname(this.directory));
    this.directory=path.join(parent,path.basename(this.directory));this.file=path.join(this.directory,'analysis-machine.lock');
    let created=false;try{await fs.mkdir(this.directory,{mode:0o700});created=true;}catch(e){if(e.code!=='EEXIST')throw e;}
    const stat=await fs.lstat(this.directory);
    if(!stat.isDirectory()||stat.isSymbolicLink()||this.rootStat&&!sameInode(stat,this.rootStat))throw lockError('MACHINE_LOCK_UNSAFE_PATH');
    if(created&&process.platform==='win32')ensurePrivateDirectory(this.directory);
    this.rootStat??=stat;await this.#checkRoot();
  }
  async #readOwner() {
    await this.#checkRoot();await assertPrivateFileAsync(this.file);
    const before=await fs.lstat(this.file);
    if(before.size>4096||process.platform!=='win32'&&before.uid!==process.getuid())throw lockError('MACHINE_LOCK_UNKNOWN_OWNER');
    const handle=await fs.open(this.file,fsSync.constants.O_RDONLY|(fsSync.constants.O_NOFOLLOW??0));
    try{
      if(!sameInode(before,await handle.stat()))throw lockError('MACHINE_LOCK_IDENTITY_CHANGED');
      const bytes=Buffer.alloc(4097),{bytesRead}=await handle.read(bytes,0,bytes.length,0);
      if(bytesRead>4096)throw lockError('MACHINE_LOCK_UNKNOWN_OWNER');
      const after=await fs.lstat(this.file);
      if(!sameInode(before,after)||!after.isFile()||after.nlink!==1||process.platform!=='win32'&&(after.uid!==process.getuid()||(after.mode&0o777)!==0o600))throw lockError('MACHINE_LOCK_IDENTITY_CHANGED');
      // wx creates the private inode before its tiny body is written. Only this
      // verified empty state receives bounded reinspection, never ownership.
      if(before.size===0&&bytesRead===0)return {initializing:true,stat:after};
      if(after.size!==bytesRead)throw lockError('MACHINE_LOCK_IDENTITY_CHANGED');
      const owner=JSON.parse(bytes.subarray(0,bytesRead).toString('utf8'));
      if(owner.version!==1||owner.host!==os.hostname()||!Number.isSafeInteger(owner.pid)||owner.pid<1||owner.pid>2147483647||!Number.isSafeInteger(owner.startedAt)||owner.startedAt<1||typeof owner.token!=='string'||!/^[a-f0-9-]{36}$/.test(owner.token))throw lockError('MACHINE_LOCK_UNKNOWN_OWNER');
      return {owner,stat:after};
    }finally{await handle.close();}
  }
  async acquire(signal,onWait=()=>{}) {
    abortCheck(signal);
    try{await this.#prepare();}catch(e){throw e.code?.startsWith('MACHINE_LOCK_')?e:lockError('MACHINE_LOCK_UNSAFE_PATH');}
    const token=randomUUID(),body=JSON.stringify({version:1,pid:process.pid,host:os.hostname(),token,startedAt:Date.now()});
    let handle,heldStat,initializingStat,initializingSince;
    for(let waited=false;!handle;){
      abortCheck(signal);await this.#checkRoot();
      try{handle=await fs.open(this.file,'wx',0o600);}catch(e){if(e.code!=='EEXIST')throw lockError('MACHINE_LOCK_UNSAFE_PATH');}
      if(handle)break;
      let current;
      try{current=await this.#readOwner();}catch(e){
        // A legitimate holder may unlink while the private-file validator or
        // lstat is in flight (including a returned inode with nlink=0). Retry
        // only after proving the same root and actual pathname absence. Never
        // treat a still-present replacement, corrupt owner or changed inode as
        // initialization, and never remove any observed lock here.
        await this.#checkRoot();
        let absent=false;try{await fs.lstat(this.file);}catch(check){if(check.code==='ENOENT')absent=true;}
        if(absent)continue;
        throw e.code?.startsWith('MACHINE_LOCK_')?e:lockError('MACHINE_LOCK_UNKNOWN_OWNER');
      }
      if(current.initializing){
        initializingSince??=performance.now();initializingStat??=current.stat;
        if(!sameInode(initializingStat,current.stat)||performance.now()-initializingSince>=this.initializationMs)throw lockError('MACHINE_LOCK_UNKNOWN_OWNER');
        if(!waited){waited=true;onWait();}await lockWait(Math.min(25,this.pollMs,this.initializationMs),signal);continue;
      }
      try{if(await this.probePid(current.owner.pid)!==true)throw lockError('MACHINE_LOCK_UNKNOWN_OWNER');}catch(e){throw lockError(e.code==='ESRCH'?'MACHINE_LOCK_DEAD_OWNER':'MACHINE_LOCK_UNKNOWN_OWNER');}
      abortCheck(signal);if(!waited){waited=true;onWait();}await lockWait(this.pollMs,signal);
    }
    try{await handle.writeFile(body);await handle.sync();heldStat=await handle.stat();await this.#checkRoot();}
    catch{await handle.close();throw lockError('MACHINE_LOCK_UNKNOWN_OWNER');} // Leave failed admission locked, never guess ownership.
    let released=false,beatFault=false;
    const beat=setInterval(()=>{const time=new Date();handle.utimes(time,time).catch(()=>{beatFault=true;});},this.heartbeatMs);beat.unref?.();
    const assertHeld=async()=>{if(released||beatFault)throw lockError('MACHINE_LOCK_IDENTITY_CHANGED');const current=await this.#readOwner();if(current.initializing||current.owner.token!==token||!sameInode(heldStat,current.stat))throw lockError('MACHINE_LOCK_IDENTITY_CHANGED');};
    const release=async()=>{
      if(released)return;clearInterval(beat);
      try{await assertHeld();await fs.unlink(this.file);}catch(e){throw e.code?.startsWith('MACHINE_LOCK_')?e:lockError('MACHINE_LOCK_IDENTITY_CHANGED');}
      finally{released=true;await handle.close();}
    };
    release.assertHeld=assertHeld;
    try{await assertHeld();}catch(e){clearInterval(beat);released=true;await handle.close();throw e.code?.startsWith('MACHINE_LOCK_')?e:lockError('MACHINE_LOCK_IDENTITY_CHANGED');}
    if(signal?.aborted){await release();abortCheck(signal);}
    return release;
  }
}

// Keep compatibility names, but never retain the legacy unsafe implementations.
export { writeCodeCheckpoint, findCodeCheckpoint, adoptCodeCheckpoint } from './code-checkpoint.js';
export { pruneBuilds } from './build-retention.js';
