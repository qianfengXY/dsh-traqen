import { sameOpen } from './open-identity.js';
import {constants} from 'node:fs';
import fs from 'node:fs/promises';
import path from 'node:path';
import {createHash} from 'node:crypto';
import {TextDecoder} from 'node:util';
import {Worker} from 'node:worker_threads';
import {setImmediate as yieldTurn} from 'node:timers/promises';

export const VIEW_RECEIPT_NAME='view-artifact.json';
export const LEGACY_HTML_BUDGET=64*1024*1024;
export const PACKED_HTML_BUDGET=256*1024*1024;
export const VIEW_SHELL_BUDGET=1024*1024;
function payloadTag(text){
  // Scan only bounded shell. Skip comments and other script bodies so a JS
  // string mentioning the marker cannot become a fake data boundary.
  let cursor=0;
  while(cursor<text.length){
    const at=text.indexOf('<',cursor);if(at<0)return null;
    if(text.startsWith('<!--',at)){const end=text.indexOf('-->',at+4);if(end<0)return null;cursor=end+3;continue;}
    const name=/^<([a-z][\w:-]*)/i.exec(text.slice(at,at+128));
    if(!name){cursor=at+1;continue;}
    // A linear quote-aware scan avoids catastrophic retries on malformed tags.
    let end=at+name[0].length,quote=null;
    for(;end<text.length;end++){
      const ch=text[end];if(quote){if(ch===quote)quote=null;}
      else if(ch==='"'||ch==="'")quote=ch;else if(ch==='>')break;
    }
    if(end===text.length)return null;cursor=end+1;
    const tag=name[1].toLowerCase();if(tag==='plaintext')return null;
    if(tag==='script'){
      const attributes=text.slice(at+7,end).matchAll(/([^\s=<>"']+)(?:\s*=\s*("[^"]*"|'[^']*'|[^\s<>]+))?/g);
      let id,ids=0;
      for(const attr of attributes)if(attr[1].toLowerCase()==='id'){ids++;id=attr[2]?.replace(/^(["'])([\s\S]*)\1$/,'$2');}
      if(ids>1)reject();if(id==='traqen-data')return {index:at,end:cursor};
    }
    if(!['script','style','textarea','title','xmp','iframe','noembed','noframes'].includes(tag))continue;
    const close=new RegExp(`<\\/${tag}\\s*>`,'gi');close.lastIndex=cursor;
    if(!close.exec(text))return null;cursor=close.lastIndex;
  }
  return null;
}
const reject=()=>{throw Object.assign(new Error('View artifact rejected'),{code:'VIEW_ARTIFACT_REJECTED'});};
const stamp=(s,dir=false)=>[s.dev,s.ino,s.mode,s.uid,...(dir?[]:[s.nlink,s.size,s.mtimeNs,s.ctimeNs])];
const equal=(a,b)=>a.length===b.length&&a.every((v,i)=>v===b[i]);
function check(s,dir){
  if(s.isSymbolicLink()||(dir?!s.isDirectory():!s.isFile()||s.nlink!==1n)||
     (typeof process.getuid==='function'&&s.uid!==BigInt(process.getuid()))||
     (s.fileAttributes!==undefined&&(Number(s.fileAttributes)&0x400)))reject();
}
function absolute(value){
  if(typeof value!=='string'||!value||value.split(/[\\/]/).includes('..'))reject();
  return path.resolve(value);
}
function relative(candidate,root){
  const result=path.relative(root,candidate);
  return result&&result!=='..'&&!result.startsWith(`..${path.sep}`)&&!path.isAbsolute(result)?result:null;
}
function receiptContract(text,budget){
  const tokens=text.match(/"(?:[^"\\]|\\.)*"|-?(?:0|[1-9][0-9]*)|[{}:,]|\S/g)??[];
  const result={};let i=0;
  if(tokens[i++]!=='{')reject();
  for(let field=0;field<4;field++){
    let key,value;
    try{key=JSON.parse(tokens[i++]);if(tokens[i++]!==':')reject();value=JSON.parse(tokens[i++]);}catch{reject();}
    if(typeof key!=='string'||Object.hasOwn(result,key))reject();
    Object.defineProperty(result,key,{value,enumerable:true});
    if(tokens[i++]!==(field===3?'}':','))reject();
  }
  if(i!==tokens.length||Object.keys(result).sort().join(',')!=='bytes,format,sha256,version'||
     result.version!==1||result.format!=='packed-v2'||!Number.isSafeInteger(result.bytes)||
     result.bytes<1||result.bytes>budget||typeof result.sha256!=='string'||!/^[a-f0-9]{64}$/.test(result.sha256))reject();
  return result;
}

async function privateFile(file,s,signal){
  if(process.platform!=='win32'){if((s.mode&0o777n)!==0o600n)reject();return;}
  // The existing native DACL verifier is synchronous. Isolate it off the Host
  // event loop rather than weaken Windows ACL checks or block owner requests.
  await new Promise((resolve,rejectPromise)=>{
    const worker=new Worker(`const {parentPort,workerData}=require('node:worker_threads');
      import(workerData.module).then(m=>{m.assertPrivateFile(workerData.file);parentPort.postMessage(true);}).catch(()=>parentPort.postMessage(false));`,
      {eval:true,workerData:{file,module:new URL('./private-cache.js',import.meta.url).href}});
    let done=false;
    const finish=error=>{if(done)return;done=true;signal?.removeEventListener('abort',abort);void worker.terminate();error?rejectPromise(error):resolve();};
    const abort=()=>finish(new Error('View artifact cancelled'));
    worker.once('message',ok=>finish(ok===true?null:new Error('View ACL rejected')));
    worker.once('error',finish);worker.once('exit',()=>{if(!done)finish(new Error('View ACL verifier exited'));});
    signal?.addEventListener('abort',abort,{once:true});if(signal?.aborted)abort();
  });
}

/** One opaque payload; at most 1MiB of prefix+suffix shell is decoded/rewritten.
 * Generated payloads escape '<'. A closing script tag ends the opaque region;
 * a second traqen-data script is rejected. No large JSON parse/string is made.
 */
function splitter(head,budget){
  let prefix=Buffer.alloc(0),suffix=[],suffixBytes=0,pending=Buffer.alloc(0),state='prefix';
  const chunks=[];
  const emit=part=>{if(!head&&part.length)chunks.push(part);};
  const appendSuffix=part=>{
    suffixBytes+=part.length;if(prefix.length+suffixBytes>budget)reject();
    if(part.length)suffix.push(part);
  };
  const payload=part=>{
    const text=pending.toString('latin1')+part.toString('latin1'),match=/<\/script\s*>/i.exec(text);
    if(match){
      const at=match.index;
      if(at<pending.length){emit(pending.subarray(0,at));appendSuffix(pending.subarray(at));appendSuffix(part);}
      else{emit(pending);emit(part.subarray(0,at-pending.length));appendSuffix(part.subarray(at-pending.length));}
      pending=Buffer.alloc(0);state='suffix';return;
    }
    // Keep a small undecided tag tail; all other data is retained as original
    // Buffer slices (or discarded for HEAD), never copied into a giant string.
    if(part.length>=256){emit(pending);emit(part.subarray(0,part.length-256));pending=part.subarray(part.length-256);}
    else{const tail=Buffer.concat([pending,part]);emit(tail.subarray(0,Math.max(0,tail.length-256)));pending=tail.subarray(Math.max(0,tail.length-256));}
  };
  return {
    push(part){
      if(state==='suffix'){appendSuffix(part);return;}
      if(state==='payload'){payload(part);return;}
      prefix=Buffer.concat([prefix,part]);const match=payloadTag(prefix.toString('latin1'));
      if(!match){if(prefix.length>budget)reject();return;}
      const end=match.end,remainder=prefix.subarray(end);prefix=prefix.subarray(0,end);
      if(prefix.length>budget)reject();state='payload';payload(remainder);
    },
    finish(){
      if(state==='payload')reject(); // Missing/overlong split closing tag.
      const before=new TextDecoder('utf-8',{fatal:true}).decode(prefix);
      const after=new TextDecoder('utf-8',{fatal:true}).decode(Buffer.concat(suffix,suffixBytes));
      if(!/<head>/i.test(before)||payloadTag(after))reject();
      return {prefix:head?'':before,suffix:head?'':after,hasPayload:state==='suffix',chunks};
    },
    release(){chunks.length=0;suffix.length=0;prefix=pending=Buffer.alloc(0);},
  };
}

/** Validate completely before exposing bytes. Async 64KiB reads/hash/UTF-8 work
 * yield between chunks. GET retains only bounded shell plus opaque Buffer slices;
 * HEAD discards payload bytes. Budgets may only be lowered for tiny tests.
 * Serialized writers are required; identity checks do not defeat swap-and-restore.
 */
export async function readViewArtifact({directory,cacheRoot,head=false,signal},limits={}){
  let split;
  const cancelled=()=>{if(signal?.aborted)reject();};
  try{
    const legacyBudget=limits.legacyBudget??LEGACY_HTML_BUDGET,packedBudget=limits.packedBudget??PACKED_HTML_BUDGET;
    const shellBudget=limits.shellBudget??VIEW_SHELL_BUDGET;
    for(const [value,max]of [[legacyBudget,LEGACY_HTML_BUDGET],[packedBudget,PACKED_HTML_BUDGET],[shellBudget,VIEW_SHELL_BUDGET]])
      if(!Number.isSafeInteger(value)||value<1||value>max)reject();
    cancelled();const raw=absolute(cacheRoot),before=await fs.lstat(raw,{bigint:true});check(before,true);
    const root=await fs.realpath(raw);
    if(!equal(stamp(before,true),stamp(await fs.lstat(root,{bigint:true}),true)))reject();
    const sub=relative(absolute(directory),raw)??relative(absolute(directory),root);if(!sub)reject();
    const chain=[[raw,stamp(before,true)],[root,stamp(before,true)]];let target=root;
    for(const part of sub.split(path.sep)){
      target=path.join(target,part);const s=await fs.lstat(target,{bigint:true});check(s,true);
      if(path.relative(await fs.realpath(target),target)!=='')reject();chain.push([target,stamp(s,true)]);
    }
    const recheck=async()=>{cancelled();for(const [name,identity,dir=true]of chain){
      const s=await fs.lstat(name,{bigint:true});check(s,dir);
      if(!equal(stamp(s,dir),identity)||path.relative(await fs.realpath(name),name===raw?root:name)!=='')reject();
    }};
    async function read(name,budget,{hash=false,expectedBytes,onChunk}={}){
      const file=path.join(target,name),s=await fs.lstat(file,{bigint:true});check(s,false);
      if(s.size>BigInt(budget)||s.size<1n||(expectedBytes!==undefined&&s.size!==BigInt(expectedBytes))||
         path.relative(await fs.realpath(file),file)!=='')reject();
      await privateFile(file,s,signal);
      const identity=stamp(s);chain.push([file,identity,false]);let handle;
      try{
        handle=await fs.open(file,constants.O_RDONLY|(constants.O_NOFOLLOW??0)|(constants.O_NONBLOCK??0));
        const opened=await handle.stat({bigint:true});
        if(!sameOpen(s,opened))reject();await recheck();
        const decoder=new TextDecoder('utf-8',{fatal:true}),digest=hash?createHash('sha256'):null;let total=0;
        while(total<=budget){
          cancelled();const buffer=Buffer.alloc(Math.min(64*1024,budget+1-total));
          const {bytesRead:n}=await handle.read(buffer,0,buffer.length,null);if(!n)break;
          total+=n;if(total>budget)reject();const bytes=buffer.subarray(0,n);
          digest?.update(bytes);decoder.decode(bytes,{stream:true});onChunk?.(bytes);
          await yieldTurn(undefined,{signal});
        }
        decoder.decode();
        if(BigInt(total)!==s.size||!equal(stamp(await handle.stat({bigint:true})),stamp(opened)))reject();await recheck();
        await privateFile(file,await handle.stat({bigint:true}),signal);await recheck();
        return {bytes:total,sha256:digest?.digest('hex')};
      }finally{await handle?.close();}
    }
    let receipt=null,receiptPresent=false;
    try{await fs.lstat(path.join(target,VIEW_RECEIPT_NAME));receiptPresent=true;}catch(error){if(error.code!=='ENOENT')throw error;}
    if(receiptPresent){const parts=[];await read(VIEW_RECEIPT_NAME,4096,{onChunk:b=>parts.push(b)});receipt=receiptContract(Buffer.concat(parts).toString('utf8'),packedBudget);}
    split=splitter(head,shellBudget);
    const html=await read('view.html',receipt?packedBudget:legacyBudget,{hash:!!receipt,expectedBytes:receipt?.bytes,onChunk:b=>split.push(b)});
    if(receipt&&html.sha256!==receipt.sha256)reject();
    if(!receipt){try{await fs.lstat(path.join(target,VIEW_RECEIPT_NAME));reject();}catch(error){if(error.code!=='ENOENT')throw error;}}
    await recheck();const artifact={...split.finish(),format:receipt?'packed-v2':'legacy',bytes:html.bytes};
    artifact.release=()=>{split.release();artifact.prefix=artifact.suffix='';};return artifact;
  }catch{split?.release();reject();}
}

/** Transfer verified chunks with demand/backpressure; cancel releases retained data. */
export function viewArtifactStream(artifact,prefix,suffix,signal){
  let first=Buffer.from(prefix),last=Buffer.from(suffix),index=0,done=false,controller;
  const release=()=>{if(done)return;done=true;first=last=null;artifact.release();signal?.removeEventListener('abort',abort);};
  const abort=()=>{if(!done){release();controller.error(new Error('View delivery cancelled'));}};
  return new ReadableStream({
    start(c){controller=c;signal?.addEventListener('abort',abort,{once:true});if(signal?.aborted)abort();},
    pull(c){
      if(done)return;
      if(first){const value=first;first=null;if(value.length){c.enqueue(value);return;}}
      while(index<artifact.chunks.length){const value=artifact.chunks[index];artifact.chunks[index++]=null;if(value?.length){c.enqueue(value);return;}}
      if(last){const value=last;last=null;if(value.length){c.enqueue(value);return;}}
      release();c.close();
    },
    cancel(){release();},
  },{highWaterMark:0});
}
