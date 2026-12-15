import {execFileSync} from 'node:child_process';
const windows=process.platform==='win32';
const grantRead=file=>execFileSync(path.join(process.env.SystemRoot,'System32','icacls.exe'),[file,'/grant','*S-1-1-0:(R)'],{stdio:'pipe'});
import test from 'node:test';
import assert from 'node:assert/strict';
import * as fs from 'node:fs/promises';
import mutableFs from 'node:fs/promises';
import { syncBuiltinESMExports } from 'node:module';
import path from 'node:path';
import os from 'node:os';
import { randomUUID } from 'node:crypto';
import { getEventListeners } from 'node:events';
import { MachineLock, machineLockDirectory, scrubEnvironment, javaMajor, runtimeJarIdentity, diskHeadroom, sha256File, RUNTIME_JAR_MAX_BYTES } from '../resilience.js';

async function fixture(t) {
  const parent=await fs.realpath(os.tmpdir()),root=await fs.mkdtemp(path.join(parent,'t89-runtime-pure-'));
  assert.equal(path.dirname(root),parent);assert(path.basename(root).startsWith('t89-runtime-pure-'));
  t.after(()=>fs.rm(root,{recursive:true,force:true}));
  const directory=path.join(root,'locks');await fs.mkdir(directory,{mode:0o700});
  const lock=(options={})=>new MachineLock('/unused-cache',{directory,pollMs:5,heartbeatMs:60000,...options});
  return {root,directory,lock,file:path.join(directory,'analysis-machine.lock')};
}
const owner=extra=>({version:1,pid:process.pid,host:os.hostname(),token:randomUUID(),startedAt:Date.now(),...extra});
const writeOwner=(f,value)=>fs.writeFile(f.file,typeof value==='string'?value:JSON.stringify(value),{mode:0o600});
const denied=code=>Object.assign(Error('synthetic private detail'),{code});

test('credential filtering only examines names, including compound/camel/punctuation forms',()=>{
 const env={PATH:'/safe',JAVA_HOME:'/jdk',LANG:'C',AUTHOR:'safe',TOKENIZERS_PARALLELISM:'safe'};
 for(const key of ['myApiKey','OPENAIKEY','ANTHROPIC_KEY','vendorACCESSKEYID','X-secretValue','provider.password','RefreshTokenValue','DSHAUTHORIZATION','sessionCookie','oauthclient','PREFIXPRIVATEKEYSUFFIX'])Object.defineProperty(env,key,{enumerable:true,get(){throw Error('secret value was accessed');}});
 assert.deepEqual(scrubEnvironment(env),{PATH:'/safe',JAVA_HOME:'/jdk',LANG:'C',AUTHOR:'safe',TOKENIZERS_PARALLELISM:'safe'});
});
test('JVM launch and loader injection names never enter owned children',()=>{
 const keys=['JAVA_TOOL_OPTIONS','_JAVA_OPTIONS','JDK_JAVA_OPTIONS','jdk_java_options','JDK_JAVAC_OPTIONS','JAVA_OPTS','JAVA_OPTIONS','CLASSPATH','MAVEN_OPTS','GRADLE_OPTS','LD_PRELOAD','LD_LIBRARY_PATH','DYLD_INSERT_LIBRARIES','NODE_OPTIONS','PYTHONPATH','PYTHONHOME','PYTHONSTARTUP','BASH_ENV','ENV','HTTPS_PROXY','HTTP_PROXY','ALL_PROXY'];
 assert.deepEqual(scrubEnvironment({...Object.fromEntries(keys.map(key=>[key,'not-inspected'])),PATH:'/bin',JAVA_HOME:'/jdk'}),{PATH:'/bin',JAVA_HOME:'/jdk'});
});
test('version probe exclusively delegates fixed args and owned cancellation/environment options',async()=>{
 const controller=new AbortController();let calls=0;
 const major=await javaMajor('/synthetic/java',{signal:controller.signal,timeout:1234,env:{JAVA_HOME:'/jdk',JAVA_TOOL_OPTIONS:'bad',myApiKey:'bad'},runner:async(command,args,options)=>{
  calls++;assert.equal(command,'/synthetic/java');assert.deepEqual(args,['-version']);assert.equal(options.signal,controller.signal);assert.equal(options.timeout,1234);assert.equal(options.maxBuffer,16384);assert.deepEqual(options.env,{JAVA_HOME:'/jdk'});
  return Buffer.from('openjdk version "21.0.5" 2024-10-15\nOpenJDK Runtime Environment\n');
 }});assert.equal(major,21);assert.equal(calls,1);
 assert.equal(await javaMajor('unused',{runner:async()=>({stderr:'java version "1.8.0_432"\n',code:0})}),8);
 assert.equal(await javaMajor('unused',{runner:async()=>({stdout:'openjdk version "26-ea"\n'})}),26);
 await assert.rejects(javaMajor('unused'),{code:'JAVA_VERSION_UNKNOWN'});
});
test('ambiguous, missing, oversized and failed version results never authorize execution',async()=>{
 for(const result of [undefined,'prefix openjdk version "21"','version "21"','openjdk version "0"','openjdk version "1"','openjdk version "21"\njava version "8"','x'.repeat(16385),{stderr:'java version "21"',code:1},{stderr:'java version "21"',error:Error('secret')},{stderr:'java version "21"',killed:true},{stderr:'java version "21"',status:null}])await assert.rejects(javaMajor('unused',{runner:async()=>result}),{code:'JAVA_VERSION_UNKNOWN'});
 await assert.rejects(javaMajor('unused',{runner:async()=>{throw Error('secret banner');}}),e=>e.code==='JAVA_VERSION_UNKNOWN'&&!e.message.includes('secret'));
});
test('version cancellation is passed through without launching or masking the owned runner',async()=>{
 const controller=new AbortController(),reason=Error('cancel fixture');let calls=0;controller.abort(reason);
 await assert.rejects(javaMajor('unused',{signal:controller.signal,runner:async()=>{calls++;}}),e=>e===reason);assert.equal(calls,0);
 const active=new AbortController();await assert.rejects(javaMajor('unused',{signal:active.signal,runner:async()=>{active.abort(reason);throw Error('runner ended');}}),e=>e===reason);
});
test('machine lock namespace does not depend on project/cacheRoot or HOME/TMP values',()=>{
 const a=new MachineLock('/cache-one'),b=new MachineLock('/completely-different/cache');
 assert.equal(a.file,b.file);assert.equal(a.file,path.join(machineLockDirectory(),'analysis-machine.lock'));
 assert.equal(machineLockDirectory(),path.join(os.userInfo().homedir,'.traqen-machine-locks'));
});
test('synchronously started acquisitions serialize across both shared and separate instances',async t=>{
 const f=await fixture(t);
 for(let i=0;i<20;i++){
  const first=f.lock(),second=i%2?first:f.lock();
  const pending=[first.acquire(),second.acquire()]; // Neither acquisition is awaited before starting the other.
  const winner=await Promise.race(pending.map((promise,index)=>promise.then(release=>({index,release}))));
  let otherResolved=false;const other=pending[1-winner.index].then(release=>{otherResolved=true;return release;});
  await new Promise(resolve=>setImmediate(resolve));assert.equal(otherResolved,false);await winner.release.assertHeld();
  await winner.release();await(await other)();
 }
});
for(const phase of [2,4])for(const replacement of [false,true])test(`in-flight owner read at stat ${phase} ${replacement?'rejects replacement':'retries confirmed release'}`,async t=>{
 const f=await fixture(t);await writeOwner(f,owner());const original=mutableFs.lstat;let calls=0,injected=false,release;
 const replacementOwner=owner();
 mutableFs.lstat=async(file,...args)=>{
  const stat=await original(file,...args);
  if(file===f.file&&++calls===phase){
   injected=true;await fs.unlink(f.file);if(replacement)await writeOwner(f,replacementOwner);
   // A lookup that raced unlink can return the original now-unlinked inode.
   return new Proxy(stat,{get(target,key){return key==='nlink'?0:Reflect.get(target,key);}});
  }
  return stat;
 };
 syncBuiltinESMExports();
 try{
  if(replacement){await assert.rejects(f.lock().acquire(),e=>/^MACHINE_LOCK_/.test(e.code));assert.deepEqual(JSON.parse(await fs.readFile(f.file,'utf8')),replacementOwner);}
  else{release=await f.lock().acquire();await release.assertHeld();}
  assert.equal(injected,true);
 }finally{mutableFs.lstat=original;syncBuiltinESMExports();await release?.();}
});
test('verified empty initialization only waits boundedly and never grants ownership',async t=>{
 const f=await fixture(t);await writeOwner(f,'');let probes=0,waits=0;
 await assert.rejects(f.lock({initializationMs:25,probePid:()=>{probes++;return true;}}).acquire(undefined,()=>{waits++;}),{code:'MACHINE_LOCK_UNKNOWN_OWNER'});
 assert.equal(probes,0);assert.equal(waits,1);assert.equal((await fs.stat(f.file)).size,0);
 const controller=new AbortController();let entered;const waiting=new Promise(resolve=>{entered=resolve;});
 const pending=f.lock().acquire(controller.signal,entered);await waiting;controller.abort();await assert.rejects(pending);assert.equal((await fs.stat(f.file)).size,0);assert.equal(getEventListeners(controller.signal,'abort').length,0);
});
test('empty initialization reinspection observes a completed owner but never steals it',async t=>{
 const f=await fixture(t);await writeOwner(f,'');const controller=new AbortController();let entered;const waiting=new Promise(resolve=>{entered=resolve;});
 const pending=f.lock().acquire(controller.signal,entered);await waiting;const body=owner();await writeOwner(f,body);
 await new Promise(resolve=>setTimeout(resolve,15));controller.abort();await assert.rejects(pending);assert.deepEqual(JSON.parse(await fs.readFile(f.file,'utf8')),body);
});
test('an alive owner is never stolen despite an arbitrarily old heartbeat',async t=>{
 const f=await fixture(t),holder=f.lock(),release=await holder.acquire();
 const before=await fs.readFile(f.file,'utf8');await fs.utimes(f.file,new Date(0),new Date(0));
 const controller=new AbortController();let entered;const waiting=new Promise(resolve=>{entered=resolve;});
 const blocked=f.lock().acquire(controller.signal,entered);await waiting;controller.abort();await assert.rejects(blocked);
 assert.equal(await fs.readFile(f.file,'utf8'),before);assert.equal(getEventListeners(controller.signal,'abort').length,0);await release();
});
test('cancelled same-instance waiter cannot unlock, bypass or leave listeners behind',async t=>{
 const f=await fixture(t),lock=f.lock(),release=await lock.acquire(),controller=new AbortController();let entered;
 const waiting=new Promise(resolve=>{entered=resolve;}),cancelled=lock.acquire(controller.signal,entered);await waiting;controller.abort();await assert.rejects(cancelled);
 assert.equal(getEventListeners(controller.signal,'abort').length,0);await release.assertHeld();
 let nextEntered;const nextWaiting=new Promise(resolve=>{nextEntered=resolve;}),next=lock.acquire(undefined,nextEntered);await nextWaiting;await release();await(await next)();
});
test('confirmed dead or unprobeable owner returns an actionable fixed failure without reclamation',async t=>{
 const f=await fixture(t);await writeOwner(f,owner());const before=await fs.readFile(f.file,'utf8');
 for(const [probe,code] of [['ESRCH','MACHINE_LOCK_DEAD_OWNER'],['EPERM','MACHINE_LOCK_UNKNOWN_OWNER'],['EIO','MACHINE_LOCK_UNKNOWN_OWNER']]){
  await assert.rejects(f.lock({probePid:()=>{throw denied(probe);}}).acquire(),e=>e.code===code&&e.message.includes('孤儿 Java')&&!e.message.includes('synthetic'));
  assert.equal(await fs.readFile(f.file,'utf8'),before);
 }
});
test('corrupt, foreign and oversized owner records fail closed without reading arbitrary files',async t=>{
 const f=await fixture(t);
 for(const value of ['{',JSON.stringify(owner({host:'foreign-host'})),JSON.stringify(owner({pid:0})),JSON.stringify(owner({token:'short'})),'x'.repeat(4097)]){
  await writeOwner(f,value);await assert.rejects(f.lock().acquire(),{code:'MACHINE_LOCK_UNKNOWN_OWNER'});assert.equal(await fs.readFile(f.file,'utf8'),value);
 }
});
test('lock symlinks, hardlinks and broad permissions cannot be used for admission',async t=>{
 const f=await fixture(t),outside=path.join(f.root,'synthetic-owner');await fs.writeFile(outside,JSON.stringify(owner()),{mode:0o600});
 await fs.symlink(outside,f.file);await assert.rejects(f.lock().acquire(),{code:windows?'MACHINE_LOCK_UNSAFE_PATH':'MACHINE_LOCK_UNKNOWN_OWNER'});await fs.unlink(f.file);
 await fs.link(outside,f.file);await assert.rejects(f.lock().acquire(),{code:'MACHINE_LOCK_UNKNOWN_OWNER'});await fs.unlink(f.file);
 await writeOwner(f,owner());if(windows)grantRead(f.file);else await fs.chmod(f.file,0o644);await assert.rejects(f.lock().acquire(),{code:windows?'MACHINE_LOCK_UNSAFE_PATH':'MACHINE_LOCK_UNKNOWN_OWNER'});
});
test('heartbeat cannot touch a substituted path and release never deletes a replacement inode',async t=>{
 const f=await fixture(t),lock=f.lock({heartbeatMs:2}),release=await lock.acquire(),body=await fs.readFile(f.file,'utf8');
 await fs.rename(f.file,path.join(f.directory,'old-owner'));await fs.writeFile(f.file,body,{mode:0o600});await fs.utimes(f.file,new Date(0),new Date(0));
 await new Promise(resolve=>setTimeout(resolve,20));assert.equal((await fs.stat(f.file)).mtimeMs,0);
 await assert.rejects(release(),{code:'MACHINE_LOCK_IDENTITY_CHANGED'});assert.equal(await fs.readFile(f.file,'utf8'),body);
});
test('directory identity replacement and world-accessible lock roots fail closed',async t=>{
 const f=await fixture(t),lock=f.lock(),release=await lock.acquire();
 if(windows){
  // Windows can deny moving an ancestor of the held handle. Exercise the
  // identity check on reacquisition even when the OS prevents substitution.
  await release.assertHeld();await release();
 }
 await fs.rename(f.directory,path.join(f.root,'old-lock-directory'));await fs.mkdir(f.directory,{mode:0o700});
 if(!windows)await assert.rejects(release(),{code:'MACHINE_LOCK_IDENTITY_CHANGED'});
 await assert.rejects(lock.acquire(),{code:'MACHINE_LOCK_UNSAFE_PATH'});
 if(windows){await writeOwner(f,owner());grantRead(f.file);}else await fs.chmod(f.directory,0o755);
 await assert.rejects(f.lock().acquire(),{code:'MACHINE_LOCK_UNSAFE_PATH'});
});
test('disk admission rejects unknown, nonfinite, negative and unsafe values',async()=>{
 for(const info of [{bavail:NaN,bsize:4096},{bavail:Infinity,bsize:4096},{bavail:-1,bsize:4096},{bavail:1,bsize:-1},{bavail:1,bsize:0},{bavail:1.5,bsize:4096},{bavail:Number.MAX_SAFE_INTEGER,bsize:4096},{bavail:null,bsize:4096},{bavail:'12345',bsize:4096},{}]){
  const result=await diskHeadroom('unused',1,{statfs:async()=>info});assert.equal(result.ok,false);assert.equal(result.unknown,true);assert.equal(result.freeBytes,null);
 }
 for(const count of [-1,NaN,Infinity,1n,Number.MAX_SAFE_INTEGER])assert.equal((await diskHeadroom('unused',count,{statfs:async()=>({bavail:1e9,bsize:4096})})).unknown,true);
 const exact=await diskHeadroom('unused',0,{statfs:async()=>({bavail:1n,bsize:BigInt(1024**3)})});assert.equal(exact.ok,true);assert.equal(exact.unknown,false);
});
test('runtime JAR ceiling is inclusive and cannot be raised; manifest UTF8 is fatal',async t=>{
 const f=await fixture(t),runtime=path.join(f.root,'runtime');await fs.mkdir(runtime,{mode:0o700});
 const jar=path.join(runtime,'traqen-java.jar'),manifest=path.join(runtime,'manifest.json');await fs.writeFile(jar,'12345678',{mode:0o600});
 const hash=await sha256File(jar);await fs.writeFile(manifest,JSON.stringify({jarSha256:hash}),{mode:0o600});
 assert.equal(RUNTIME_JAR_MAX_BYTES,256*1024*1024);
 assert.equal((await runtimeJarIdentity(runtime,{maxJarBytes:8})).ok,true);
 assert.equal((await runtimeJarIdentity(runtime,{maxJarBytes:7})).ok,false);
 assert.equal((await runtimeJarIdentity(runtime,{maxJarBytes:RUNTIME_JAR_MAX_BYTES+1})).ok,false);
 await fs.writeFile(manifest,Buffer.concat([Buffer.from('{"jarSha256":"'+hash+'","note":"'),Buffer.from([0xff]),Buffer.from('"}')]));
 assert.equal((await runtimeJarIdentity(runtime)).ok,false);
});
test('runtime manifest is mandatory, bounded and SHA256-shaped; artifacts must remain owned files',async t=>{
 const f=await fixture(t),runtime=path.join(f.root,'runtime');await fs.mkdir(runtime,{mode:0o700});
 const manifest=path.join(runtime,'manifest.json'),jar=path.join(runtime,'traqen-java.jar');await fs.writeFile(jar,'tiny synthetic bytes',{mode:0o600});
 assert.equal((await runtimeJarIdentity(runtime)).ok,false);
 for(const value of ['{','{}',JSON.stringify({jarSha256:'not-a-hash'}),' '.repeat(4097)]){await fs.writeFile(manifest,value,{mode:0o600});assert.equal((await runtimeJarIdentity(runtime)).ok,false);}
 const expected=await sha256File(jar);await fs.writeFile(manifest,JSON.stringify({jarSha256:expected.toUpperCase()}));assert.equal((await runtimeJarIdentity(runtime)).ok,true);
 await fs.appendFile(jar,'changed');assert.equal((await runtimeJarIdentity(runtime)).ok,false);
 await fs.writeFile(manifest,JSON.stringify({jarSha256:await sha256File(jar)}));
 const alias=path.join(f.root,'jar-alias');await fs.link(jar,alias);assert.equal((await runtimeJarIdentity(runtime)).ok,false);await fs.unlink(alias);
 await fs.chmod(jar,0o666);assert.equal((await runtimeJarIdentity(runtime)).ok,windows);await fs.chmod(jar,0o600);
 await fs.rename(manifest,path.join(f.root,'manifest-owned'));await fs.symlink(path.join(f.root,'manifest-owned'),manifest);assert.equal((await runtimeJarIdentity(runtime)).ok,false);
});
