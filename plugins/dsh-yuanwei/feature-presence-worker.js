import { sameOpen } from './open-identity.js';
// Read-only worker: neither source text nor parsed features cross the Host boundary.
import fs from 'node:fs';
import path from 'node:path';
import {createHash} from 'node:crypto';
import {TextDecoder} from 'node:util';
import {parentPort} from 'node:worker_threads';
import {samePath} from './platform.js';
import {assertPrivateFile,checkedWindowsRoot} from './private-cache.js';

export const FEATURE_BYTES=64*1024*1024;
const SHA=/^[a-f0-9]{40}$/,BUILD=/^build-[a-zA-Z0-9-]{1,249}$/;
const metadata=new Map(),MAX_METADATA=32;
const fail=()=>{throw Error('Feature presence rejected');};
const stamp=(s,directory=false)=>[s.dev,s.ino,s.mode,s.uid,...(directory?[]:[s.nlink,s.size,s.mtimeNs,s.ctimeNs])].map(String).join(':');
function owned(file,directory=false){
  const s=fs.lstatSync(file,{bigint:true});
  if(s.isSymbolicLink()||(directory?!s.isDirectory():!s.isFile()||s.nlink!==1n)||
    (typeof process.getuid==='function'&&s.uid!==BigInt(process.getuid()))||
    (s.fileAttributes!==undefined&&(Number(s.fileAttributes)&0x400))||!samePath(fs.realpathSync.native(file),file))fail();
  if(!directory&&process.platform==='win32')assertPrivateFile(file);
  return s;
}
function read(file,limit,chain){
  const s=owned(file);if(s.size<1n||s.size>BigInt(limit))fail();
  const identity=stamp(s);chain.push([file,identity,false]);
  const fd=fs.openSync(file,fs.constants.O_RDONLY|(fs.constants.O_NOFOLLOW??0)|(fs.constants.O_NONBLOCK??0));
  try{
    const opened=fs.fstatSync(fd,{bigint:true});
    if(!sameOpen(s,opened))fail();
    const bytes=Buffer.alloc(Number(s.size));let total=0;
    while(total<bytes.length){const n=fs.readSync(fd,bytes,total,Math.min(65536,bytes.length-total),null);if(!n)fail();total+=n;}
    if(fs.readSync(fd,Buffer.alloc(1),0,1,null)!==0||stamp(fs.fstatSync(fd,{bigint:true}))!==stamp(opened))fail();
    recheck(chain);return bytes;
  }finally{fs.closeSync(fd);}
}
function recheck(chain){for(const [file,identity,directory]of chain)if(stamp(owned(file,directory),directory)!==identity)fail();}
function json(bytes){return JSON.parse(new TextDecoder('utf-8',{fatal:true}).decode(bytes));}

export function featurePresence({cache,root,advisory=false}){
  for(const value of [cache,root])if(typeof value!=='string'||!path.isAbsolute(value)||value.length>4096||value.includes('\0'))fail();
  if(typeof advisory!=='boolean')fail();
  const directory=checkedWindowsRoot(cache);
  if(process.platform==='win32')root=checkedWindowsRoot(root);
  const chain=[[directory,stamp(owned(directory,true),true),true]];
  const raw=read(path.join(directory,'ai-last-good.json'),2*1024*1024,chain),pointer=json(raw);
  if(!pointer||pointer.version!==1||pointer.root!==root||typeof pointer.sourceCommit!=='string'||typeof pointer.buildId!=='string'||!SHA.test(pointer.sourceCommit)||!BUILD.test(pointer.buildId))fail();
  const build=path.join(directory,pointer.buildId);chain.push([build,stamp(owned(build,true),true),true]);
  // A pointer and tree digest alone cannot authorize a rejected legacy input.
  // Check before projection, including when HEAD moved (projection would skip).
  if(!advisory){
    const receipt=path.join(build,'ai-input.json');
    let stat;
    try{stat=owned(receipt);}catch(error){if(error.code!=='ENOENT')return null;}
    if(stat?.size>1048576n){
      try{
        const inputs=json(read(receipt,FEATURE_BYTES,chain));
        if(inputs.schemaVersion!=='0.2' && (inputs.schemaVersion!=='0.1'||Buffer.byteLength(JSON.stringify(inputs))>1024*1024))return null;
      }catch{return null;}
    }
  }
  const file=path.join(build,'ai-features.json'),stat=owned(file);
  if(stat.size<1n||stat.size>BigInt(FEATURE_BYTES))fail();
  const identity=stamp(stat),key=directory+'\0'+root+'\0'+pointer.buildId;
  const signature=JSON.stringify([chain,identity,createHash('sha256').update(raw).digest('hex')]);
  const cached=advisory?metadata.get(key):null;
  if(cached?.signature===signature){
    recheck([...chain,[file,identity,false]]);
    metadata.delete(key);metadata.set(key,cached);return cached.summary;
  }
  // Authorization never takes the metadata cache path. Hash the exact bytes in
  // the original order, preserving existingTree's confirmation contract.
  const bytes=read(file,FEATURE_BYTES,chain);if(chain.at(-1)[1]!==identity)fail();
  const data=json(bytes);
  if(data?.source?.indexCommit!==pointer.sourceCommit||!Array.isArray(data.features)||!data.features.length)fail();
  const summary={sourceCommit:pointer.sourceCommit,nonempty:true,buildId:pointer.buildId,
    digest:createHash('sha256').update(raw).update(bytes).digest('hex')};
  recheck(chain);
  metadata.delete(key);metadata.set(key,{signature,summary});
  while(metadata.size>MAX_METADATA)metadata.delete(metadata.keys().next().value);
  return summary;
}

parentPort?.on('message',message=>{
  const {id,input}=message??{};
  try{parentPort.postMessage({id,ok:true,summary:featurePresence(input)});}
  catch{parentPort.postMessage({id,ok:false});}
});
