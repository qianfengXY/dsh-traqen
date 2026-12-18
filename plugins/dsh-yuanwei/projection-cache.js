import fs from 'node:fs/promises';
import path from 'node:path';
import {randomUUID} from 'node:crypto';
import {readOwnedJson} from './input-reference.js';
const KEY=/^[a-f0-9]{64}$/;
const UUID='[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}';
/** Failed attempts remain immutable evidence, never deleted or merged. A bounded
 * fixed-key pointer becomes visible only after a complete owned record exists. */
export async function projectionCache({cache,cacheRoot,key,sourceBuildId,sourceCommit,root,readOnly=false,noLinks,atomicJson,create}){
 if(!KEY.test(key)||!/^build-[\w-]+$/.test(sourceBuildId)||!/^[a-f0-9]{40}$/.test(sourceCommit))throw Error('Projection cache identity rejected');
 const validBuild=id=>id==='build-'+key||typeof id==='string'&&new RegExp('^build-(?:'+key+'-)?'+UUID+'$').test(id);
 const valid=value=>value&&value.key===key&&validBuild(value.buildId)&&value.cache===cache&&value.build===path.join(cache,value.buildId)&&value.sourceBuildId===sourceBuildId&&value.commit===sourceCommit&&(value.buildId==='build-'+key?(!Object.hasOwn(value,'sourceCommit')||value.sourceCommit===sourceCommit)&&(!Object.hasOwn(value,'root')||value.root===root):value.sourceCommit===sourceCommit&&value.root===root);
 const recordAt=async buildId=>{
  if(!validBuild(buildId))return null;
  const {value}=await readOwnedJson(path.join(cache,buildId,'pending-record.json'),cacheRoot,2*1024*1024);
  return valid(value)&&value.buildId===buildId?value:null;
 };
 const pointerFile=path.join(cache,key+'-complete.json');
 try{
  const {value}=await readOwnedJson(pointerFile,cacheRoot,65536);
  if(value?.version===1&&value.key===key&&value.cache===cache&&value.sourceBuildId===sourceBuildId&&value.sourceCommit===sourceCommit&&value.root===root){const record=await recordAt(value.buildId);if(record)return record;}
 }catch{/* Invalid/incomplete pointers never authorize a hit. */}
 // Complete legacy deterministic directories remain readable; incomplete ones stay untouched.
 try{const record=await recordAt('build-'+key);if(record)return record;}catch{}
 if(readOnly)return null;
 await noLinks(cache,cacheRoot);await fs.mkdir(cache,{recursive:true,mode:0o700});
 // Keep the full digest in both validated records, not in every Windows snapshot path.
 const buildId='build-'+randomUUID(),build=path.join(cache,buildId);
 await noLinks(build,cacheRoot);
 const result=await create({buildId,build});
 const record={...result,key,sourceBuildId,sourceCommit,commit:sourceCommit,root,cache,buildId,build};
 await atomicJson(path.join(build,'pending-record.json'),record,cacheRoot);
 // Re-read with the same bounded owned reader before publishing a cache hit.
 if(!await recordAt(buildId))throw Error('Projection completion record rejected');
 await atomicJson(pointerFile,{version:1,key,sourceBuildId,sourceCommit,root,cache,buildId},cacheRoot);
 return record;
}
