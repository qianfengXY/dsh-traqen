import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import fsp from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import {createHash} from 'node:crypto';
import {execFileSync} from 'node:child_process';
import {fileURLToPath} from 'node:url';
import {readViewArtifact,viewArtifactStream,VIEW_RECEIPT_NAME,LEGACY_HTML_BUDGET,PACKED_HTML_BUDGET,VIEW_SHELL_BUDGET} from '../view-artifact.js';
import {decorateViewArtifact,decorateViewer} from '../view-preferences.js';

const limits={legacyBudget:64,packedBudget:256};
function fixture(t,body='<html><head></head><body>中文</body></html>'){
  const cache=fs.realpathSync.native(fs.mkdtempSync(path.join(os.tmpdir(),'t88-view-'))),directory=path.join(cache,'build-one');
  fs.mkdirSync(directory,{mode:0o700});t.after(()=>{assert.equal(fs.realpathSync.native(cache),cache);assert.ok(path.basename(cache).startsWith('t88-view-'));fs.rmSync(cache,{recursive:true,force:true});});
  const html=path.join(directory,'view.html'),receipt=path.join(directory,VIEW_RECEIPT_NAME);
  fs.writeFileSync(html,body,{mode:0o600});
  const proof=()=>({version:1,format:'packed-v2',bytes:Buffer.byteLength(body),sha256:createHash('sha256').update(body).digest('hex')});
  const publish=(value=proof())=>fs.writeFileSync(receipt,typeof value==='string'?value:JSON.stringify(value),{mode:0o600});
  return {cache,directory,html,receipt,body,proof,publish,read:(head=false,budgets=limits,signal)=>readViewArtifact({cacheRoot:cache,directory,head,signal},budgets)};
}
const rejects=fn=>assert.rejects(fn,{code:'VIEW_ARTIFACT_REJECTED',message:'View artifact rejected'});
const bytes=async artifact=>Buffer.from(await new Response(viewArtifactStream(artifact,artifact.prefix,artifact.suffix)).arrayBuffer());
const open='<head></head><script id="traqen-data" type="application/json">',close='</script><p>尾</p>';

test('legacy stays at 64MiB and only a verified receipt admits the separate 256MiB bound',async t=>{
  assert.equal(LEGACY_HTML_BUDGET,64*1024*1024);assert.equal(PACKED_HTML_BUDGET,256*1024*1024);
  assert.equal(VIEW_SHELL_BUDGET,1024*1024);
  const small=fixture(t);assert.equal((await small.read()).prefix,small.body);assert.equal((await small.read(true)).prefix,'');
  const large=fixture(t,'<head></head>'+'.'.repeat(100));await rejects(()=>large.read());await rejects(()=>large.read(true));
  large.publish();assert.equal((await large.read()).prefix,large.body);assert.equal((await large.read(true)).format,'packed-v2');
  const excess=fixture(t,'<head></head>'+'.'.repeat(260));excess.publish();await rejects(()=>excess.read());
});
test('present malformed receipts never fall back even for tiny legacy-sized HTML',async t=>{
  const f=fixture(t);
  for(const value of ['bad','{}', {...f.proof(),version:2},{...f.proof(),format:'unknown'},
    {...f.proof(),bytes:1},{...f.proof(),bytes:'40'},{...f.proof(),sha256:'0'.repeat(64)},
    {...f.proof(),path:'view.html'}, {...f.proof(),sha256:'A'.repeat(64)},
    JSON.stringify(f.proof()).replace('"version":1','"version":2,"version":1'),
    JSON.stringify(f.proof()).replace('"version":1','"ver\\u0073ion":2,"version":1'), ' '.repeat(4097)]){
    f.publish(value);await rejects(()=>f.read());await rejects(()=>f.read(true));
  }
});
test('HEAD hashes and validates UTF-8/HTML without readFile or full JSON HTML parsing',async t=>{
  const f=fixture(t);f.publish();
  const original=JSON.parse;t.mock.method(fs,'readFileSync',()=>{throw Error('unbounded');});
  t.mock.method(fsp,'readFile',()=>{throw Error('unbounded');});
  t.mock.method(JSON,'parse',value=>{assert.ok(String(value).length<100);return original(value);});
  const a=await f.read(true);assert.equal(a.prefix,'');assert.equal(a.suffix,'');assert.deepEqual(a.chunks,[]);a.release();
  fs.writeFileSync(f.html,'<head></head>changed');await rejects(()=>f.read(true));
  const invalid=fixture(t,'not a document');invalid.publish();await rejects(()=>invalid.read(true));
});
test('owned files reject hardlinks, symlinks, redirected directories and private mode violations',async t=>{
  const f=fixture(t);f.publish();
  const alias=path.join(f.cache,'alias');fs.linkSync(f.html,alias);await rejects(()=>f.read());fs.unlinkSync(alias);
  fs.linkSync(f.receipt,alias);await rejects(()=>f.read());fs.unlinkSync(alias);
  if(process.platform!=='win32'){
    fs.chmodSync(f.html,0o644);await rejects(()=>f.read());fs.chmodSync(f.html,0o600);
    fs.renameSync(f.receipt,alias);fs.symlinkSync(alias,f.receipt);await rejects(()=>f.read());fs.unlinkSync(f.receipt);fs.renameSync(alias,f.receipt);
    const redirected=path.join(f.cache,'linked-build');fs.symlinkSync(f.directory,redirected);
    await rejects(()=>readViewArtifact({cacheRoot:f.cache,directory:redirected}));
  }
  await rejects(()=>readViewArtifact({cacheRoot:f.cache,directory:path.dirname(f.cache)}));
});
test('receipt disappearance after observation and file growth during bounded read fail closed',async t=>{
  const f=fixture(t);f.publish();const original=fsp.lstat;let count=0;
  const mock=t.mock.method(fsp,'lstat',async function(name,...args){
    if(name===f.receipt&&++count===2)fs.unlinkSync(f.receipt);
    return original.call(this,name,...args);
  });await rejects(()=>f.read());mock.mock.restore();f.publish();
  const open=fsp.open;let mutated=false;
  t.mock.method(fsp,'open',async function(file,...args){const handle=await open.call(this,file,...args),read=handle.read.bind(handle);
    handle.read=async(...args)=>{const result=await read(...args);if(file===f.html&&!mutated){mutated=true;fs.appendFileSync(f.html,'growth');}return result;};return handle;});
  await rejects(()=>f.read());
});
test('invalid UTF-8 and exact-byte mismatches reject without exposing input contents',async t=>{
  const f=fixture(t);fs.writeFileSync(f.html,Buffer.from([0xff,0xfe]));await rejects(()=>f.read());
  await rejects(()=>readViewArtifact({cacheRoot:f.cache,directory:f.directory},{packedBudget:PACKED_HTML_BUDGET+1}));
});
test('async validation yields while opaque buffers stay byte-identical, with bounded string conversions',async t=>{
  const payload='"'+'a'.repeat(65535-Buffer.byteLength(open)-1)+'🙂'+('汉\\u003c/script>'.repeat(7000))+'"';
  const f=fixture(t,open+payload+close);f.publish();assert.ok(Buffer.byteLength(f.body)<1024*1024);
  const buffers=[],realOpen=fsp.open;
  t.mock.method(fsp,'open',async function(file,...args){const handle=await realOpen.call(this,file,...args),read=handle.read.bind(handle);
    handle.read=async(buffer,...rest)=>{const result=await read(buffer,...rest);if(file===f.html&&result.bytesRead)buffers.push(buffer);return result;};return handle;});
  const original=Buffer.prototype.toString;
  const convert=t.mock.method(Buffer.prototype,'toString',function(...args){assert.ok(this.length<=65536+256,'no complete HTML/payload string');return original.apply(this,args);});
  let ticks=0,finished=false;const tick=()=>{ticks++;if(!finished)setImmediate(tick);};setImmediate(tick);
  const pending=f.read(false,{});assert.ok(pending instanceof Promise);let a;try{a=await pending;}finally{finished=true;}
  assert.ok(ticks>2);assert.equal(a.prefix,open);assert.equal(a.suffix,close);assert.ok(a.chunks.length>3);
  assert.ok(a.chunks.every(b=>b instanceof Buffer));
  assert.ok(a.chunks.slice(2).every(b=>buffers.some(original=>b.buffer===original.buffer)),'retained payload uses original read storage');
  convert.mock.restore();assert.deepEqual(await bytes(a),Buffer.from(f.body));assert.deepEqual(a.chunks,[]);
  const head=await f.read(true,{});assert.deepEqual(head.chunks,[]);assert.equal(head.prefix,'');head.release();
});
test('opening and closing markers split across chunks preserve bytes and UTF-8',async t=>{
  for(const start of [65530,65535]){
    const body='<head></head>'+' '.repeat(start-13)+'<script id="traqen-data">"汉🙂"</script>';
    const f=fixture(t,body);f.publish();assert.deepEqual(await bytes(await f.read(false,{})),Buffer.from(body));
  }
  const body=open+'"'+'x'.repeat(65533-open.length-2)+'"'+close;
  const f=fixture(t,body);f.publish();assert.deepEqual(await bytes(await f.read(false,{})),Buffer.from(body));
});
test('bounded shell rejects missing/duplicate payloads; script strings/comments are not boundaries',async t=>{
  for(const body of [open+'"missing"',open+'"x"'+close+'<script id="traqen-data">1</script>',open+'"x"'+close+'x'.repeat(600),'<head></head>'+'x'.repeat(600)]){
    const f=fixture(t,body);f.publish();await rejects(()=>f.read(false,{shellBudget:512}));await rejects(()=>f.read(true,{shellBudget:512}));
  }
  const body='<head></head><!-- <script id="traqen-data"> -->'+
    `<div title='<script id="traqen-data">'></div><textarea><script id="traqen-data"></textarea>`+
    '<script>const x=\'<script id="traqen-data">\';</script><script data-id="traqen-data">0</script>'+
    '<script type="application/json" id=\'traqen-data\'>"'+'x'.repeat(100000)+'"</script>';
  const f=fixture(t,body);f.publish();assert.deepEqual(await bytes(await f.read(false,{shellBudget:512})),Buffer.from(body));
});
test('decoration touches shell only; stream cancellation and request abort release opaque chunks',async t=>{
  const payload='"localStorage.getItem(kitDetailViewKey) \\u003c/script>'+'.'.repeat(150000)+'"',f=fixture(t,open+payload+close);f.publish();
  const a=await f.read(false,{}),stream=await decorateViewArtifact(a,{headMarkup:'<meta name="test">',tail:'<!-- refresh -->'});
  const expected=(open+payload+close).replace('<head>','<head><meta name="test">')+'<!-- refresh -->';
  assert.deepEqual(Buffer.from(await new Response(stream).arrayBuffer()),Buffer.from(expected));assert.equal(a.chunks.length,0);
  const b=await f.read(false,{}),cancelled=await decorateViewArtifact(b);assert.ok(b.chunks.length>0);await cancelled.cancel();assert.equal(b.chunks.length,0);assert.equal(b.prefix,'');
  const controller=new AbortController(),c=await f.read(false,{}),aborted=await decorateViewArtifact(c,{signal:controller.signal});
  controller.abort();assert.equal(c.chunks.length,0);await assert.rejects(()=>aborted.getReader().read(),/cancelled/);
  await rejects(()=>f.read(false,{},controller.signal));
});
test('repository renderer and real design-kit decoration remain byte-equivalent without a Java runtime',async t=>{
  const script=`from viewer.generate import render_packed
from viewer.packing import pack
p={'index':{'schemaVersion':'0.11.0','source':{'repo':'fixture','commit':'a'*40}},'workbench':{},'derived':{},'privacy':{'mode':'plugin'},'sources':{'A.java':'</script>汉🙂'}}
print(render_packed(pack(p,compact=True),linked=True),end='')`;
  const body=execFileSync('python3',['-B','-c',script],{cwd:fileURLToPath(new URL('../../../',import.meta.url)),encoding:'utf8',maxBuffer:1024*1024});
  assert.ok(Buffer.byteLength(body)<1024*1024);
  const f=fixture(t,body);f.publish();const artifact=await f.read(false,{});
  assert.ok(artifact.hasPayload);assert.ok(artifact.chunks.length>0);assert.ok(artifact.prefix.length+artifact.suffix.length<VIEW_SHELL_BUDGET);
  const readAsset=p=>fsp.readFile(new URL('../../../viewer/'+p,import.meta.url),'utf8');
  const expected=(await decorateViewer(body,readAsset)).replace('<head>','<head><meta name="test">')+'<!-- refresh -->';
  const delivered=await decorateViewArtifact(artifact,{headMarkup:'<meta name="test">',tail:'<!-- refresh -->'},shell=>{
    assert.match(/<script id="traqen-data"[^>]*>([\s\S]*?)<\/script>/.exec(shell)[1],/^__TRAQEN_OPAQUE_[a-f0-9-]+__$/,'decorator receives a marker, never packed data');return decorateViewer(shell,readAsset);
  });
  assert.deepEqual(Buffer.from(await new Response(delivered).arrayBuffer()),Buffer.from(expected));
});
