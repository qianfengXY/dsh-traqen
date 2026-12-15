import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import vm from 'node:vm';
import {featurePresence} from '../feature-presence-worker.js';
import {FRONTEND_VERSION,refreshNoticeScript} from '../client-delivery.js';
const source=fs.readFileSync(new URL('../client.js',import.meta.url),'utf8');
test('large grouped publication pointer remains visible, but pointer budget stays bounded',t=>{
 const cache=fs.realpathSync.native(fs.mkdtempSync(path.join(os.tmpdir(),'t88-ui-'))),root=path.join(cache,'repo'),buildId='build-test';fs.mkdirSync(root);fs.mkdirSync(path.join(cache,buildId));
 t.after(()=>{assert.ok(path.basename(cache).startsWith('t88-ui-'));fs.rmSync(cache,{recursive:true,force:true});});
 const file=path.join(cache,'ai-last-good.json'),commit='a'.repeat(40);
 fs.writeFileSync(file,JSON.stringify({version:1,root,buildId,sourceCommit:commit,progress:'x'.repeat(90000)}),{mode:0o600});
 fs.writeFileSync(path.join(cache,buildId,'ai-features.json'),JSON.stringify({source:{indexCommit:commit},features:[{id:'f_1'}]}),{mode:0o600});
 assert.equal(featurePresence({cache,root}).nonempty,true);
 fs.truncateSync(file,2*1024*1024+1);assert.throws(()=>featurePresence({cache,root}));
});
test('parent and delivered graph use the same presentation revision',()=>{
 assert.equal(source.match(/const FRONTEND_VERSION='([^']+)'/)[1],FRONTEND_VERSION);
 assert.ok(refreshNoticeScript().includes(JSON.stringify(FRONTEND_VERSION)));
});
function harness(){let timer,ms,signal;const api=vm.runInNewContext('('+source.slice(source.indexOf('async function api('),source.indexOf('  function serialPoll')).trim()+')',{
 URLSearchParams,AbortController,setTimeout:(fn,n)=>{timer=fn;ms=n;return 1;},clearTimeout:()=>{},fetch:async(_url,options)=>{signal=options.signal;return await new Promise((_resolve,reject)=>signal.addEventListener('abort',()=>reject(signal.reason),{once:true}));}
 });return{api,timeout:()=>timer(),milliseconds:()=>ms,signal:()=>signal};}
test('preview and cancellation outlive the old 15-second timer, status stays short',async()=>{
 for(const [resource,budget] of [['analysis-preview.json',240000],['analyze',240000],['analysis-cancel',120000],['status.json',15000]]){
  const h=harness(),pending=h.api('workspace',resource);assert.equal(h.milliseconds(),budget);assert.equal(h.signal().aborted,false);h.timeout();
  await assert.rejects(pending,e=>!e.message.includes('aborted without reason')&&/超时|取消请求/.test(e.message));
 }
});
test('caller cancellation remains cancellation, not a timeout warning',async()=>{
 const h=harness(),controller=new AbortController(),pending=h.api('workspace','analysis-preview.json',undefined,controller.signal);controller.abort();
 await assert.rejects(pending,e=>e.name==='AbortError');
});
