import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import {createHash} from 'node:crypto';
import {EventEmitter} from 'node:events';
import {setImmediate as nextTurn} from 'node:timers/promises';
import {ensurePrivateDirectory} from '../private-cache.js';
import {featurePresence,FEATURE_BYTES} from '../feature-presence-worker.js';
import {createFeaturePresenceReader} from '../feature-presence.js';
import {WorkspaceEngine} from '../analysis-engine.js';
import {makeFetchHandler,API_PATH} from '../index.js';

const commit='a'.repeat(40);
function fixture(t,repeat=10000){
  const cache=fs.realpathSync.native(fs.mkdtempSync(path.join(os.tmpdir(),'t89-presence-'))),root=path.join(cache,'repo'),buildId='build-test',build=path.join(cache,buildId);
  ensurePrivateDirectory(cache);
  fs.mkdirSync(root);fs.mkdirSync(build);const pointer=path.join(cache,'ai-last-good.json'),features=path.join(build,'ai-features.json');
  const raw=JSON.stringify({version:1,root,sourceCommit:commit,buildId}),data=JSON.stringify({source:{indexCommit:commit},features:[{id:'f_1',text:'汉🙂'.repeat(repeat)}]});
  assert.ok(Buffer.byteLength(raw)+Buffer.byteLength(data)<1024*1024);
  fs.writeFileSync(pointer,raw,{mode:0o600});fs.writeFileSync(features,data,{mode:0o600});
  t.after(()=>{assert.equal(fs.realpathSync(cache),cache);assert.ok(path.basename(cache).startsWith('t89-presence-'));fs.rmSync(cache,{recursive:true,force:true});});
  return {cache,root,buildId,build,pointer,features,raw,data,input:{cache,root,advisory:false}};
}
const digest=(raw,data)=>createHash('sha256').update(raw).update(data).digest('hex');

test('worker summary preserves exact raw-pointer plus features hash and 64MiB capability',t=>{
  const f=fixture(t);assert.equal(FEATURE_BYTES,64*1024*1024);
  assert.deepEqual(featurePresence(f.input),{sourceCommit:commit,buildId:f.buildId,nonempty:true,digest:digest(f.raw,f.data)});
  const spaced=' '+f.raw+'\n';fs.writeFileSync(f.pointer,spaced);
  assert.equal(featurePresence(f.input).digest,digest(spaced,f.data));
});
test('only advisory identity hits avoid feature reads; every fresh request reparses all bytes',t=>{
  const f=fixture(t),open=fs.openSync;let featureReads=0;
  t.mock.method(fs,'openSync',function(file,...args){if(file===f.features)featureReads++;return open.call(this,file,...args);});
  const advisory={...f.input,advisory:true};featurePresence(advisory);assert.equal(featureReads,1);
  featurePresence(advisory);assert.equal(featureReads,1);
  featurePresence(f.input);featurePresence(f.input);assert.equal(featureReads,3);
  fs.writeFileSync(f.features,f.data.replace('f_1','f_2'));
  const changed=featurePresence(advisory);assert.equal(featureReads,4);assert.equal(changed.digest,digest(f.raw,f.data.replace('f_1','f_2')));
  fs.writeFileSync(f.features,'broken');assert.throws(()=>featurePresence(advisory));assert.throws(()=>featurePresence(f.input));
});
test('advisory metadata cache evicts beyond 32 tiny entries',t=>{
  const fixtures=Array.from({length:33},()=>fixture(t,0));
  for(const f of fixtures)featurePresence({...f.input,advisory:true});
  const first=fixtures[0],open=fs.openSync;let reads=0;
  t.mock.method(fs,'openSync',function(file,...args){if(file===first.features)reads++;return open.call(this,file,...args);});
  featurePresence({...first.input,advisory:true});assert.equal(reads,1);
});
test('owned pointer, leaf and build directory reject links and malformed files fail closed',t=>{
  const f=fixture(t),alias=path.join(f.cache,'alias');
  for(const file of [f.pointer,f.features]){fs.linkSync(file,alias);assert.throws(()=>featurePresence(f.input));fs.unlinkSync(alias);}
  if(process.platform!=='win32'){
    fs.renameSync(f.features,alias);fs.symlinkSync(alias,f.features);assert.throws(()=>featurePresence(f.input));fs.unlinkSync(f.features);fs.renameSync(alias,f.features);
    const moved=path.join(f.cache,'other-build');fs.renameSync(f.build,moved);fs.symlinkSync(moved,f.build);assert.throws(()=>featurePresence(f.input));fs.unlinkSync(f.build);fs.renameSync(moved,f.build);
  }
  for(const value of ['{}','null','bad',JSON.stringify({source:{indexCommit:'b'.repeat(40)},features:[{}]}),JSON.stringify({source:{indexCommit:commit},features:[]})]){
    fs.writeFileSync(f.features,value);assert.throws(()=>featurePresence(f.input));
  }
  fs.writeFileSync(f.features,f.data);
  for(const value of ['{}','null','bad',JSON.stringify({...JSON.parse(f.raw),root:f.root+'-other'}),f.raw.replace('build-test','../escape')]){
    fs.writeFileSync(f.pointer,value);assert.throws(()=>featurePresence(f.input));
  }
});
test('file ownership and stat byte budget reject before reading; growing files cannot return a summary',t=>{
  const f=fixture(t),lstat=fs.lstatSync;
  let mock=t.mock.method(fs,'lstatSync',function(file,...args){const s=lstat.call(this,file,...args);if(file===f.features)return new Proxy(s,{get:(o,k)=>k==='size'?BigInt(FEATURE_BYTES)+1n:Reflect.get(o,k)});return s;});
  assert.throws(()=>featurePresence(f.input));mock.mock.restore();
  if(typeof process.getuid==='function'){
    mock=t.mock.method(fs,'lstatSync',function(file,...args){const s=lstat.call(this,file,...args);if(file===f.pointer)return new Proxy(s,{get:(o,k)=>k==='uid'?s.uid+1n:Reflect.get(o,k)});return s;});
    assert.throws(()=>featurePresence(f.input));mock.mock.restore();
  }
  const open=fs.openSync,read=fs.readSync;let fd,changed=false;
  t.mock.method(fs,'openSync',function(file,...args){const result=open.call(this,file,...args);if(file===f.features)fd=result;return result;});
  t.mock.method(fs,'readSync',function(file,...args){const result=read.call(this,file,...args);if(file===fd&&!changed){changed=true;fs.appendFileSync(f.features,' ');}return result;});
  assert.throws(()=>featurePresence(f.input));
});
test('real worker keeps parse/hash off Host and returns only bounded scalars',async t=>{
  const f=fixture(t),read=createFeaturePresenceReader();t.after(()=>read.close());
  let ticked=false;setImmediate(()=>{ticked=true;});
  const parse=t.mock.method(JSON,'parse',()=>{throw Error('Host must not parse features');});
  const summary=await read(f.input);assert.ok(ticked);assert.equal(summary.digest,digest(f.raw,f.data));
  assert.ok(JSON.stringify(summary).length<512);assert.deepEqual(Object.keys(summary).sort(),['buildId','digest','nonempty','sourceCommit']);
  parse.mock.restore();fs.writeFileSync(f.features,'SENSITIVE_INVALID_JSON');
  await assert.rejects(read(f.input),error=>error.message==='Feature presence unavailable'&&!error.message.includes('SENSITIVE'));
});
test('one worker, bounded queue and advisory-only in-flight sharing',async()=>{
  const workers=[],sent=[];
  class Fake extends EventEmitter{ref(){}unref(){}postMessage(m){sent.push(m);}terminate(){return Promise.resolve();}}
  const read=createFeaturePresenceReader({maxPending:2,workerFactory:()=>{const w=new Fake();workers.push(w);return w;}});
  const input={cache:'/cache',root:'/repo',advisory:true},a=read(input),same=read(input),fresh=read({...input,advisory:false});assert.equal(a,same);
  await assert.rejects(read({...input,advisory:false}));assert.equal(workers.length,1);assert.equal(sent.length,1);
  const summary={sourceCommit:commit,nonempty:true,buildId:'build-test',digest:'b'.repeat(64)};
  workers[0].emit('message',{id:sent[0].id,ok:true,summary});assert.deepEqual(await a,summary);assert.equal(sent.length,2);assert.equal(sent[1].input.advisory,false);
  workers[0].emit('message',{id:sent[1].id,ok:true,summary});await fresh;await read.close();
});
test('timeout fails closed and replacement waits for previous worker termination',async()=>{
  const workers=[],sent=[];let finish;
  class Fake extends EventEmitter{ref(){}unref(){}postMessage(m){sent.push(m);}terminate(){return new Promise(r=>{finish=r;});}}
  const read=createFeaturePresenceReader({timeoutMs:10,workerFactory:()=>{const w=new Fake();workers.push(w);return w;}}),input={cache:'/cache',root:'/repo',advisory:false};
  await assert.rejects(read(input));assert.equal(workers.length,1);
  const pending=read(input),rejection=assert.rejects(pending);await nextTurn();assert.equal(workers.length,1,'terminating worker still owns the slot');
  const closed=read.close();finish();await closed;await rejection;
});
test('featurePlan preserves confirmation hash; only status opts into advisory lookup',async t=>{
  const f=fixture(t),state={...f.input,desiredCommit:commit,workspaceId:'registered'};
  const engine={getPreferences:()=>({experimentalEngine:false}),featurePlan:WorkspaceEngine.prototype.featurePlan};
  const plan=await engine.featurePlan(state);assert.equal(plan.hasFeatureTree,true);assert.equal(plan.existingTree,f.buildId+':'+digest(f.raw,f.data));assert.equal(plan.featureMode,'reuse');
  fs.writeFileSync(f.features,'invalid');assert.equal((await engine.featurePlan(state)).hasFeatureTree,false);
  const args=[];engine.ensure=async()=>state;engine.status=()=>({state:'current'});engine.featurePlan=async(...values)=>{args.push(values);return {hasFeatureTree:true};};
  engine.reconcile=async()=>{};engine.boundWorkspaces=()=>[];
  const workspace={id:'registered',sessionIds:[]},ctx={workspaceRegistry:{get:()=>workspace,list:()=>[workspace]}};
  const response=await makeFetchHandler(ctx,engine)(new Request('http://local'+API_PATH+'?workspace=registered&file=status.json'));
  assert.equal(response.status,200);assert.equal((await response.json()).hasFeatureTree,true);assert.deepEqual(args[0].slice(1),[false,undefined,{advisory:true}]);
});

test('T105 real TEMP alias preserves feature digest; linked ancestors never authorize a read',t=>{
  const f=fixture(t),alias=path.join(os.tmpdir(),path.basename(f.cache));
  if(process.platform==='win32'){
    assert.equal(fs.realpathSync.native(alias),f.cache);
    if(process.env.GITHUB_ACTIONS==='true')assert.match(alias,/~\d/);
    assert.deepEqual(featurePresence({cache:alias,root:path.join(alias,'repo')}),featurePresence(f.input));
  }
  const link=path.join(f.cache,'redirect');
  fs.symlinkSync(f.cache,link,process.platform==='win32'?'junction':'dir');
  try{
    assert.throws(()=>featurePresence({...f.input,cache:link}));
    assert.throws(()=>featurePresence({...f.input,root:path.join(link,'repo')}));
  }finally{fs.unlinkSync(link);}
});
