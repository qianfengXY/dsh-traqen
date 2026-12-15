import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import {ProgressJournal} from '../progress.js';

function fixture(t){
 const cache=fs.realpathSync(fs.mkdtempSync(path.join(os.tmpdir(),'t89b-progress-')));
 t.after(()=>fs.rmSync(cache,{recursive:true,force:true}));
 return {cache,a:new ProgressJournal(cache,'/fixture'),b:new ProgressJournal(cache,'/fixture')};
}
const run=(runId='one',startedAt=1000)=>({runId,startedAt,state:'running'});

test('old instance cannot overwrite a newer run, even with begin or terminal callbacks',t=>{
 const {a,b}=fixture(t),one=run(),two=run('two',2000);
 assert.equal(a.save(one,{begin:true}),true);
 assert.equal(b.save(two,{begin:true}),true);
 for(const options of [{},{begin:true}]){
  assert.equal(a.save(one,options),false);
  assert.equal(a.save({...one,state:'ready'},options),false);
 }
 assert.deepEqual(b.read().analysis,two);
 assert.equal(a.save({...two,startedAt:3000}),false,'same run ID cannot change start identity');
 assert.equal(a.save(run('equal-time',2000),{begin:true}),false,'ambiguous begin cannot displace current run');
});

test('same-run writes reuse only a matching inode generation, not mutable caller identity',t=>{
 const {a,b}=fixture(t),one=run();assert.equal(a.save(one,{begin:true}),true);
 let reads=0;const read=a.read.bind(a);a.read=()=>{reads++;return read();};
 for(let n=0;n<6;n++)assert.equal(a.save({...one,count:n}),true);
 assert.equal(reads,0,'unchanged generations require no JSON read/parse');
 assert.equal(b.save({...one,count:7}),true);
 assert.equal(a.save({...one,count:8}),true);assert.equal(reads,1,'peer replacement must be re-read');
 one.runId='mutated';one.startedAt=9000;
 assert.equal(a.save(one),false);assert.equal(read().analysis.runId,'one');
 assert.equal(b.save({...run(),state:'ready'}),true);
 assert.equal(a.save(run()),false,'late running snapshot cannot reopen a terminal run');
});

test('large snapshots coalesce without reads, but begin and terminal still write',t=>{
 const {a,b}=fixture(t),one={...run(),padding:'x'.repeat(300000)};
 t.mock.method(Date,'now',()=>10000);
 assert.equal(a.save(one,{begin:true}),true);
 let reads=0;const read=a.read.bind(a);a.read=()=>{reads++;return read();};
 for(let i=0;i<100;i++)assert.equal(a.save({...one,count:i}),false);
 assert.equal(reads,0);
 assert.equal(a.save({...one,count:101},{begin:true}),true);
 assert.equal(a.save({...one,state:'ready'}),true);
 assert.equal(read().analysis.state,'ready');
 assert.equal(b.save(run('two',2000),{begin:true}),true);
 assert.equal(a.save({...one,state:'cancelled'}),false);
 assert.equal(reads,1);
});

test('exclusive lock covers simultaneous validation through atomic replacement',t=>{
 const {a,b}=fixture(t);assert.equal(a.save(run(),{begin:true}),true);
 const write=fs.writeFileSync;let attempted=false;
 t.mock.method(fs,'writeFileSync',function(file,...args){
  if(typeof file==='string'&&file.endsWith('.tmp')&&!attempted){
   attempted=true;
   assert.equal(b.save(run('two',2000),{begin:true}),false,'peer cannot enter check/rename window');
   assert.equal(fs.existsSync(a.file+'.lock'),true,'peer cannot remove the active lock');
  }
  return write.call(this,file,...args);
 });
 assert.equal(a.save({...run(),count:1}),true);assert.equal(attempted,true);
 assert.equal(b.save(run('two',2000),{begin:true}),true);
 assert.equal(a.save({...run(),state:'ready'}),false);
 assert.equal(a.read().analysis.runId,'two');
});

test('out-of-band replacement in the write window fails the final identity CAS',t=>{
 const {a}=fixture(t);assert.equal(a.save(run(),{begin:true}),true);
 const write=fs.writeFileSync;let replaced=false;
 t.mock.method(fs,'writeFileSync',function(file,...args){
  const result=write.call(this,file,...args);
  if(typeof file==='string'&&file.endsWith('.tmp')&&!replaced){
   replaced=true;const other=a.file+'.peer';
   write(other,JSON.stringify({version:1,root:'/fixture',analysis:run('two',2000)}),{mode:0o600});
   fs.renameSync(other,a.file);
  }
  return result;
 });
 assert.equal(a.save({...run(),state:'ready'}),false);
 assert.equal(a.read().analysis.runId,'two');assert.equal(fs.existsSync(a.file+'.lock'),false);
});

test('begin failures are nonfatal; failed rename preserves old bytes and releases own lock',t=>{
 const {a,cache}=fixture(t);
 const missing=new ProgressJournal(path.join(cache,'missing'),'/fixture');
 assert.equal(missing.save(run(),{begin:true}),false);
 const circular=run();circular.self=circular;
 assert.equal(a.save(circular,{begin:true}),false);assert.deepEqual(fs.readdirSync(cache),[]);
 assert.equal(a.save(run(),{begin:true}),true);const before=fs.readFileSync(a.file);
 const rename=t.mock.method(fs,'renameSync',()=>{throw Object.assign(Error('synthetic rename failure'),{code:'EIO'});});
 assert.equal(a.save(run('two',2000),{begin:true}),false);
 assert.deepEqual(fs.readFileSync(a.file),before);
 assert.deepEqual(fs.readdirSync(cache),['analysis-progress.json']);
 rename.mock.restore();assert.equal(a.save(run('two',2000),{begin:true}),true);
});

for(const replacement of ['inode','token'])test(`failure cleanup does not delete a replaced lock ${replacement}`,t=>{
 const {a,cache}=fixture(t),lock=a.file+'.lock';assert.equal(a.save(run(),{begin:true}),true);
 const write=fs.writeFileSync;let replaced=false;
 t.mock.method(fs,'writeFileSync',function(file,...args){
  const result=write.call(this,file,...args);
  if(typeof file==='string'&&file.endsWith('.tmp')&&!replaced){
   replaced=true;
   if(replacement==='inode'){write(lock+'.other','different-owner',{mode:0o600});if(process.platform==='win32')fs.renameSync(lock,lock+'.held');fs.renameSync(lock+'.other',lock);}
   else write(lock,'different-owner');
  }
  return result;
 });
 assert.equal(a.save({...run(),state:'ready'}),false);
 if(process.platform==='win32'&&replacement==='inode')fs.unlinkSync(lock+'.held');
 assert.equal(fs.readFileSync(lock,'utf8'),'different-owner');
 assert.equal(a.read().analysis.state,'running');
 assert.deepEqual(fs.readdirSync(cache).sort(),['analysis-progress.json','analysis-progress.json.lock']);
 assert.equal(a.save(run('two',2000),{begin:true}),false,'orphan progress lock only drops metadata');
});

for(const failure of ['token','snapshot'])test(`begin ${failure} write failure releases owned resources without throwing`,t=>{
 const {a,cache}=fixture(t),write=fs.writeFileSync;
 t.mock.method(fs,'writeFileSync',function(file,...args){
  if(failure==='token'?typeof file==='number':typeof file==='string'&&file.endsWith('.tmp'))throw Object.assign(Error('synthetic write failure'),{code:'ENOSPC'});
  return write.call(this,file,...args);
 });
 assert.equal(a.save(run(),{begin:true}),false);assert.deepEqual(fs.readdirSync(cache),[]);
});

test('foreign-root, malformed and linked journals are never overwritten',t=>{
 const {a,cache}=fixture(t),foreign=new ProgressJournal(cache,'/other');
 assert.equal(foreign.save(run(),{begin:true}),true);
 assert.equal(a.save(run('two',2000),{begin:true}),false);
 fs.writeFileSync(a.file,'not JSON');assert.equal(a.save(run(),{begin:true}),false);
 fs.unlinkSync(a.file);const target=path.join(cache,'target');fs.writeFileSync(target,'keep');
 fs.symlinkSync(target,a.file);assert.equal(a.save(run(),{begin:true}),false);assert.equal(fs.readFileSync(target,'utf8'),'keep');
 fs.unlinkSync(a.file);fs.linkSync(target,a.file);assert.equal(a.save(run(),{begin:true}),false);
});
