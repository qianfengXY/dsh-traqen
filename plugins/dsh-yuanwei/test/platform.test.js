import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import {directorySyncSupported,nullDevice,samePath,gitReadOptions,gitErrorLine,detectPython,javaNames,windowsTreeKill} from '../platform.js';
import {git,runPython} from '../core.js';

test('T81 Windows skips unsupported directory fsync, retaining file fsync and POSIX durability',async()=>{
 assert.equal(directorySyncSupported('win32'),false);assert.equal(directorySyncSupported('darwin'),true);
 for(const name of ['ai-features.js','run-history.js']){const source=await fs.readFile(new URL('../'+name,import.meta.url),'utf8');assert.ok(source.includes('directorySyncSupported()'));assert.match(source,/handle\.sync\(|fs\.fsyncSync\(fd\)/);}
});
test('T81 Windows null device and per-command trust are exact, never global or wildcard',()=>{
 assert.equal(nullDevice('win32'),'NUL');assert.equal(nullDevice('darwin'),'/dev/null');
 const options=gitReadOptions('C:\\Demo Project\\repo','win32');assert.ok(options.includes('core.hooksPath=NUL'));assert.ok(options.includes('safe.directory=C:/Demo Project/repo'));assert.ok(!options.includes('*'));assert.ok(!options.includes('--global'));assert.ok(!options.join(' ').includes('/dev/null'));
});
test('T81 Windows separators, drive case, CRLF and case-sensitive POSIX remain distinct',()=>{
 assert.ok(samePath('C:/Demo/repo\r\n'.trim(),'c:\\demo\\repo','win32'));
 assert.ok(samePath('C:\\repo\\src\\..','c:/repo/','win32'));
 assert.ok(!samePath('C:/repo','D:/repo','win32'));assert.ok(!samePath('C:/repo','C:/repo-other','win32'));assert.ok(!samePath('/Demo/repo','/demo/repo','darwin'));
});
test('T81 git stderr exposes only one redacted diagnostic line, including ownership and config errors',()=>{
 const ownership=gitErrorLine('fatal: detected dubious ownership in repository at "C:/example"\r\nSECOND_LINE');assert.match(ownership,/dubious ownership.*所有权/);assert.ok(!ownership.includes('SECOND_LINE'));
 const redacted=gitErrorLine('fatal: token=DUMMY_TEST_VALUE https://example.invalid/private?password=DUMMY_URL_VALUE\r\nSECOND_LINE');assert.ok(!redacted.includes('DUMMY_'));assert.ok(!redacted.includes('SECOND_LINE'));
 assert.doesNotMatch(gitErrorLine("fatal: bad config value 'DUMMY_CONFIG_VALUE' for key x"),/DUMMY_CONFIG_VALUE/);assert.match(gitErrorLine('unrecognized private message'),/已隐藏/);
});
test('T81 Windows Python candidate order and minimum version are tested without launching interpreters',async()=>{
 const calls=[];const spec=await detectPython({platform:'win32',runner:async(command,args)=>{calls.push([command,args]);if(command==='py')throw Error('absent');return Buffer.from(command==='python'?'3.9\r\n':'3.12\r\n');}});
 assert.deepEqual(calls.map(c=>c[0]),['py','python','python3']);assert.equal(calls[0][1][0],'-3');assert.deepEqual(spec,{command:'python3',args:[]});
 const first=await detectPython({platform:'win32',runner:async(command,args)=>{assert.equal(command,'py');assert.equal(args[0],'-3');return Buffer.from('3.11');}});assert.deepEqual(first,{command:'py',args:['-3']});
 await assert.rejects(detectPython({platform:'win32',runner:async()=>Buffer.from('3.8')}),/Python 3.10/);
});
test('T81 Python probe rejects a Store placeholder and respects cancellation',async()=>{
 let calls=0;await assert.rejects(detectPython({platform:'win32',runner:async()=>{calls++;return Buffer.from('Python was not found');}}),/Python 3.10/);assert.equal(calls,3);
 const controller=new AbortController();controller.abort();await assert.rejects(detectPython({platform:'win32',signal:controller.signal,runner:async()=>{throw Error('must not run');}}),/取消/);
});
test('T81 JAVA_HOME uses java.exe, including quoted Windows paths',()=>{
 assert.deepEqual(javaNames('"C:\\Program Files\\Java\\jdk-17"','win32'),{home:'C:\\Program Files\\Java\\jdk-17\\bin\\java.exe',fallback:'java.exe'});assert.equal(javaNames('/example/jdk','darwin').home,'/example/jdk/bin/java');
});
test('T81 Windows tree cancellation names only an owned PID, with no shell or image-wide kill',()=>{
 assert.deepEqual(windowsTreeKill(12345),{command:'taskkill',args:['/PID','12345','/T','/F']});for(const pid of [0,1,-1,NaN,'123'])assert.throws(()=>windowsTreeKill(pid));
});
test('T81 actual host git failure carries a safe diagnostic rather than an opaque exit code',async t=>{
 const dir=await fs.realpath(await fs.mkdtemp(path.join(os.tmpdir(),'t81-git-')));t.after(async()=>{assert.ok(path.basename(dir).startsWith('t81-git-'));assert.equal(await fs.realpath(dir),dir);await fs.rm(dir,{recursive:true,force:true});});
 await assert.rejects(git(dir,'rev-parse','--show-toplevel'),error=>/git 执行失败.*not a git repository/.test(error.message));
});
test('T83 Python JSON pipe is UTF-8 even when the inherited default mode is disabled',async()=>{
 const old=process.env.PYTHONUTF8;
 try{
  process.env.PYTHONUTF8='0';
  const program="import sys,json\nprint(json.dumps({'text':chr(0x4e2d)+chr(0x6587),'utf8Mode':sys.flags.utf8_mode},ensure_ascii=False))";
  const value=JSON.parse((await runPython(['-c',program])).toString('utf8'));
  assert.equal(value.text,'中文');assert.equal(value.utf8Mode,1);
 }finally{if(old===undefined)delete process.env.PYTHONUTF8;else process.env.PYTHONUTF8=old;}
});
test('T81 actual Python bridge keeps platform null device, scoped trust and Git config isolation',async()=>{
 const program=`import sys,json,os\nsys.path.insert(0,sys.argv[1])\nimport snapshot\nenv=snapshot.git_environment()\nprint(json.dumps({'null':os.devnull,'global':env['GIT_CONFIG_GLOBAL'],'system':env['GIT_CONFIG_SYSTEM'],'options':snapshot.repository_options(os.getcwd())}))`;
 const value=JSON.parse((await runPython(['-I','-c',program,path.resolve('plugins/dsh-yuanwei')])).toString());assert.equal(value.global,value.null);assert.equal(value.system,value.null);assert.ok(value.options.includes('core.hooksPath='+value.null));assert.ok(value.options.some(v=>v.startsWith('safe.directory=')&&v!=='safe.directory=*'));
});
