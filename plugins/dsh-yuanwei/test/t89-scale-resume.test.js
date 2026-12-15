import test from 'node:test';
import assert from 'node:assert/strict';
import * as fs from 'node:fs/promises';
import fsSync from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {git,run,parseGraph,committedProjectFiles,analyzerBudget,recordJavaIndexFailure,SafeError} from '../core.js';
import {defaultCacheRoot} from '../analysis-engine.js';
import childProcess from 'node:child_process';
import {syncBuiltinESMExports} from 'node:module';

import {gitReadOptions} from '../platform.js';
const PACKAGE=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'..');
const temp=async name=>fs.realpath(await fs.mkdtemp(path.join(os.tmpdir(),name)));
async function repository(files){
 const repo=await temp('t89-repo-');await git(repo,'init','-q');await git(repo,'config','user.name','Fixture');await git(repo,'config','user.email','fixture@localhost');
 for(const [name,text] of Object.entries(files)){const file=path.join(repo,name);await fs.mkdir(path.dirname(file),{recursive:true});await fs.writeFile(file,text);}
 const write=(...args)=>run('git',[...gitReadOptions(repo),'-C',repo,...args],{timeout:120000,limit:65536});
 await write('add','.');await write('commit','-qm','initial');return repo;
}

test('T89 budgets: legacy bound kept, no-progress and hard limits follow the project size',()=>{
 assert.equal(analyzerBudget(1).timeoutMs,180000);assert.equal(analyzerBudget(100000).timeoutMs,3600000);
 const small=analyzerBudget(772),large=analyzerBudget(100000),huge=analyzerBudget(1000000);
 assert.equal(small.idleTimeoutMs,small.timeoutMs);assert.ok(small.hardTimeoutMs>=small.timeoutMs);
 assert.equal(large.idleTimeoutMs,4*3600000);assert.equal(large.hardTimeoutMs,72*3600000);
 assert.ok(analyzerBudget(7820).hardTimeoutMs>869000*10,'the measured 869 s ruoyi parse has an order of magnitude of headroom');
 assert.equal(huge.hardTimeoutMs,72*3600000);
});

test('T89 a child that keeps reporting progress outlives the idle window; a silent one is stopped',async()=>{
 const directory=await temp('t89-beat-'),file=path.join(directory,'progress.json');await fs.writeFile(file,'0');
 const alive=`const fs=require('fs');let n=0;const t=setInterval(()=>{fs.writeFileSync(${JSON.stringify(file)},String(++n));if(n>=12){clearInterval(t);process.stdout.write('done');}},100);`;
 assert.equal((await run(process.execPath,['-e',alive],{timeout:20000,heartbeat:{file,idleMs:600,pollMs:50}})).toString(),'done');
 const started=Date.now();
 await assert.rejects(run(process.execPath,['-e','setTimeout(()=>{},60000)'],{timeout:20000,heartbeat:{file,idleMs:400,pollMs:50}}),error=>error instanceof SafeError&&error.message==='分析无进展超时');
 assert.ok(Date.now()-started<10000);
 const failure=await recordJavaIndexFailure(new SafeError('分析无进展超时'),{directory,javaFiles:5,heapLimit:'-Xmx4g',timeoutMs:999000,idleTimeoutMs:400000,elapsedMs:1234});
 assert.match(failure.message,/^Java 分析无进展超时：已用堆上限 4 GB、工程 5 个文件，已用 2 秒，连续 400 秒没有进度/);
});

test('T89 owned children do not inherit credential-named variables',async()=>{
 process.env.T89_FAKE_API_KEY='must-not-leak';process.env.T89_PLAIN='visible';
 try{const seen=JSON.parse((await run(process.execPath,['-e','process.stdout.write(JSON.stringify([process.env.T89_FAKE_API_KEY??null,process.env.T89_PLAIN??null]))'],{timeout:20000})).toString());assert.deepEqual(seen,[null,'visible']);}
 finally{delete process.env.T89_FAKE_API_KEY;delete process.env.T89_PLAIN;}
});

test('T89 committed file listing streams past the former 16 MiB buffer shape',async()=>{
 const files={'pom.xml':'<project/>'};
 for(let i=0;i<1500;i++)files[`module-${i%40}/src/main/java/demo/p${i}/Type${i}.java`]=`package demo.p${i}; class Type${i} {}`;
 files['docs/读我 space.md']='x';
 const repo=await repository(files),head=await git(repo,'rev-parse','HEAD'),listed=await committedProjectFiles(repo,head);
 assert.equal(listed.names.length,1502);assert.equal(listed.names.filter(n=>n.endsWith('.java')).length,1500);
 assert.ok(listed.names.includes('docs/读我 space.md'));assert.ok(listed.names.includes('module-19/src/main/java/demo/p1499/Type1499.java'));
});

test('T89 cache root override accepts only an absolute path',()=>{
 const absolute=path.resolve(os.tmpdir(),'traqen-cache');
 assert.equal(defaultCacheRoot({TRAQEN_CACHE_ROOT:absolute}),absolute);
 assert.equal(defaultCacheRoot({TRAQEN_CACHE_ROOT:'relative/dir'}),path.join(os.homedir(),'.yuanwei','dsh'));
 assert.equal(defaultCacheRoot({}),path.join(os.homedir(),'.yuanwei','dsh'));
});

const runtimeReady=fsSync.existsSync(path.join(PACKAGE,'runtime','traqen-java.jar'));
test('T89 a failure after the Java index resumes from the checkpoint: no second parse, no second snapshot',{skip:process.platform==='win32'||!runtimeReady},async()=>{
 const repo=await repository({'pom.xml':'<project/>','src/main/java/demo/Example.java':'package demo; class Example { void work(){} }'}),head=await git(repo,'rev-parse','HEAD');
 const cache=await temp('t89-cache-'),home=await temp('t89-jdk-'),log=path.join(home,'calls.log');
 await fs.mkdir(path.join(home,'bin'));
 await fs.writeFile(path.join(home,'bin','java'),`#!/bin/sh
echo "$*" >> "${log}"
case " $* " in *" -version "*) echo 'openjdk version "17.0.1" 2021-10-19' >&2; exit 0;; esac
out=""; prog=""; mode=""
while [ $# -gt 0 ]; do case "$1" in index|file-facts|fingerprints) mode=$1;; --out) out=$2; shift;; --progress-out) prog=$2; shift;; esac; shift; done
if [ "$mode" = index ]; then
 printf '%s' '{"version":1,"stages":[]}' > "$prog"
 printf '%s' '{"analyzer":{"version":"0.11.1"},"source":{"commit":"${head}"},"nodes":[{"id":"n1","kind":"symbol"}],"edges":[],"diagnostics":[]}' > "$out"
 exit 0
fi
exit 3
`,{mode:0o755});
 const previous=process.env.JAVA_HOME;process.env.JAVA_HOME=home;
 const originalSpawn=childProcess.spawn;let snapshots=0;
 childProcess.spawn=function(command,args,...rest){if(args?.includes(path.join(PACKAGE,'snapshot.py')))snapshots++;return originalSpawn.call(this,command,args,...rest);};syncBuiltinESMExports();
 try{
  await assert.rejects(parseGraph({root:repo,commit:head,cache}));
  const first=(await fs.readdir(cache)).filter(n=>n.startsWith('build-'));assert.equal(first.length,1);
  const marker=JSON.parse(await fs.readFile(path.join(cache,first[0],'code-checkpoint.json'),'utf8'));
  assert.equal(marker.stage,'indexed');assert.equal(marker.identity.commit,head);assert.equal(marker.identity.root,repo);assert.match(marker.assets.index.sha256,/^[a-f0-9]{64}$/);
  const snapshotFile=path.join(cache,first[0],'snapshot','src','main','java','demo','Example.java'),inode=(await fs.stat(snapshotFile)).ino;
  const events=[];
  await assert.rejects(parseGraph({root:repo,commit:head,cache,onProgress:event=>events.push(event)}),error=>!/检查点/.test(error.message));
  const builds=(await fs.readdir(cache)).filter(n=>n.startsWith('build-')),second=builds.find(n=>n!==first[0]);assert.equal(builds.length,2);
  const calls=(await fs.readFile(log,'utf8')).split('\n').filter(Boolean);
  assert.equal(calls.filter(line=>/ index /.test(' '+line+' ')).length,1,'the Java index ran exactly once across both attempts');
  assert.equal(snapshots,1,'snapshot exporter ran only on the first attempt');
  assert.equal((await fs.stat(snapshotFile)).ino,inode,'source snapshot remains intact');
  assert.notEqual((await fs.stat(path.join(cache,second,'snapshot','src','main','java','demo','Example.java'))).ino,inode,'adoption copies rather than moves the sole valid source');
  assert.equal(fsSync.existsSync(path.join(cache,first[0],'index.json')),true);assert.equal(fsSync.existsSync(path.join(cache,second,'index.json')),true);
  assert.equal(JSON.parse(await fs.readFile(path.join(cache,second,'code-checkpoint.json'),'utf8')).stage,'indexed');
  assert.ok(events.some(e=>e.stage==='parse-registration'&&e.state==='done'&&e.reused===true));
  // A different commit never adopts this checkpoint.
  await fs.writeFile(path.join(repo,'src/main/java/demo/Other.java'),'package demo; class Other {}');await git(repo,'add','.');await git(repo,'commit','-qm','next');
  const next=await git(repo,'rev-parse','HEAD');await assert.rejects(parseGraph({root:repo,commit:next,cache}));
  assert.equal((await fs.readFile(log,'utf8')).split('\n').filter(line=>/ index /.test(' '+line+' ')).length,2);
 }finally{childProcess.spawn=originalSpawn;syncBuiltinESMExports();if(previous===undefined)delete process.env.JAVA_HOME;else process.env.JAVA_HOME=previous;}
});

test('T89 an old JDK is rejected before any snapshot or parse work',{skip:process.platform==='win32'||!runtimeReady},async()=>{
 const repo=await repository({'pom.xml':'<project/>','src/main/java/demo/Example.java':'package demo; class Example {}'}),head=await git(repo,'rev-parse','HEAD');
 const cache=await temp('t89-cache-'),home=await temp('t89-jdk8-');await fs.mkdir(path.join(home,'bin'));
 await fs.writeFile(path.join(home,'bin','java'),'#!/bin/sh\necho \'java version "1.8.0_392"\' >&2\n',{mode:0o755});
 const previous=process.env.JAVA_HOME;process.env.JAVA_HOME=home;
 try{await assert.rejects(parseGraph({root:repo,commit:head,cache}),error=>error instanceof SafeError&&/需要 Java 17 或更高版本，当前为 Java 8/.test(error.message));
  assert.equal(fsSync.existsSync(path.join(cache,(await fs.readdir(cache)).find(n=>n.startsWith('build-'))??'none','snapshot')),false);}
 finally{if(previous===undefined)delete process.env.JAVA_HOME;else process.env.JAVA_HOME=previous;}
});
