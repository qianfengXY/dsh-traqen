import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import {projectionCache} from '../projection-cache.js';
import {atomicJson,noLinks} from '../ai-features.js';
const key='a'.repeat(64),commit='b'.repeat(40);
async function fixture(t){const root=await fs.realpath(await fs.mkdtemp(path.join(os.tmpdir(),'projection-cache-')));t.after(()=>fs.rm(root,{recursive:true,force:true}));return {cache:path.join(root,'pending-projections'),cacheRoot:root,key,sourceBuildId:'build-source',sourceCommit:commit,root,noLinks,atomicJson};}
async function complete({build}){await fs.mkdir(build,{mode:0o700});return {summary:{pending:0}};}
test('failed staging and runner attempts leave evidence and retry into unique builds',async t=>{
 const f=await fixture(t),attempts=[];
 for(const phase of ['stage','runner'])await assert.rejects(projectionCache({...f,create:async({build})=>{attempts.push(build);await fs.mkdir(build,{mode:0o700});await fs.writeFile(path.join(build,phase+'.json'),'{}');if(phase==='stage'){const controller=new AbortController();controller.abort();controller.signal.throwIfAborted();}throw Error('simulated '+phase);}}));
 assert.equal(new Set(attempts).size,2);for(const build of attempts)assert.equal((await fs.stat(build)).isDirectory(),true);
 await assert.rejects(fs.stat(path.join(f.cache,key+'-complete.json')),{code:'ENOENT'});
 const record=await projectionCache({...f,create:complete});assert.ok(!attempts.includes(record.build));assert.equal(record.buildId.length,42);assert.equal(record.key,key);
 const cached=await projectionCache({...f,readOnly:true,create:()=>assert.fail('must not build')});assert.equal(cached.buildId,record.buildId);
 assert.equal((await fs.readdir(f.cache)).filter(n=>n.startsWith('build-')).length,3);
});
test('readOnly on missing/incomplete cache never creates directories or files',async t=>{
 const f=await fixture(t);assert.equal(await projectionCache({...f,readOnly:true,create:()=>assert.fail()}),null);await assert.rejects(fs.stat(f.cache),{code:'ENOENT'});
 const legacy=path.join(f.cache,'build-'+key);await fs.mkdir(legacy,{recursive:true});const before=await fs.readdir(f.cache);
 assert.equal(await projectionCache({...f,readOnly:true,create:()=>assert.fail()}),null);assert.deepEqual(await fs.readdir(f.cache),before);
});
test('strict owned completion pointer and record identity checks reject tampering',async t=>{
 const f=await fixture(t),record=await projectionCache({...f,create:complete}),pointer=path.join(f.cache,key+'-complete.json');
 const saved=JSON.parse(await fs.readFile(pointer,'utf8'));
 for(const [field,value] of [['cache','/other'],['root','/other'],['sourceCommit','c'.repeat(40)],['sourceBuildId','build-other'],['buildId','../escape']]){
  await atomicJson(pointer,{...saved,[field]:value},f.cacheRoot);
  assert.equal(await projectionCache({...f,readOnly:true,create:()=>assert.fail()}),null,field);
 }
 await atomicJson(pointer,saved,f.cacheRoot);
 for(const [field,value] of [['cache','/other'],['build','/other'],['sourceCommit','c'.repeat(40)],['commit','c'.repeat(40)],['sourceBuildId','build-other'],['buildId','build-other']]){
  await atomicJson(path.join(record.build,'pending-record.json'),{...record,[field]:value},f.cacheRoot);
  assert.equal(await projectionCache({...f,readOnly:true,create:()=>assert.fail()}),null,field);
 }
 await atomicJson(path.join(record.build,'pending-record.json'),record,f.cacheRoot);
 await fs.link(pointer,path.join(f.cache,'hardlink'));assert.equal(await projectionCache({...f,readOnly:true,create:()=>assert.fail()}),null);
});
test('legacy complete deterministic record is accepted, legacy incomplete remains untouched',async t=>{
 const f=await fixture(t),buildId='build-'+key,build=path.join(f.cache,buildId);await fs.mkdir(build,{recursive:true});
 const record={key,sourceBuildId:f.sourceBuildId,commit,cache:f.cache,buildId,build,summary:{pending:1}};
 await atomicJson(path.join(build,'pending-record.json'),record,f.cacheRoot);
 assert.deepEqual(await projectionCache({...f,readOnly:true,create:()=>assert.fail()}),record);
 assert.deepEqual(await fs.readdir(f.cache),[buildId]);
});
test('oversized completion record is rejected before JSON parsing',async t=>{
 const f=await fixture(t),record=await projectionCache({...f,create:complete});
 await fs.writeFile(path.join(record.build,'pending-record.json'),' '.repeat(2*1024*1024+1),{mode:0o600});
 assert.equal(await projectionCache({...f,readOnly:true,create:()=>assert.fail()}),null);
});
test('oversized pointer cannot authorize record even with valid JSON prefix',async t=>{
 const f=await fixture(t);await projectionCache({...f,create:complete});
 await fs.writeFile(path.join(f.cache,key+'-complete.json'),' '.repeat(65537),{mode:0o600});
 assert.equal(await projectionCache({...f,readOnly:true,create:()=>assert.fail()}),null);
});
