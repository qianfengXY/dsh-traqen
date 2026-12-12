import fs from 'node:fs/promises';
import path from 'node:path';
import {createHash} from 'node:crypto';
import {fileURLToPath} from 'node:url';
import {atomicJson,noLinks} from './ai-features.js';
import {git,SafeError,acceptedSourceCommit} from './core.js';
import {stagePreparedAssets} from './prepared-assets.js';
import {projectionCache} from './projection-cache.js';
import { MAX_POINTER_BYTES } from './build-retention.js';
import {readOwnedJson} from './input-reference.js';
const PACKAGE=path.dirname(fileURLToPath(import.meta.url));
const hash=(...parts)=>{const h=createHash('sha256');for(const part of parts)h.update(part);return h.digest('hex');};
export async function refreshProjection(service,state,{readOnly=false,signal}={}){
 if(!state?.root||!state.cache||state.running||state.closed||state.analyzedCommit!==state.desiredCommit||!/^build-[\w-]+$/.test(state.buildId??''))return null;
 const readPointer=()=>readOwnedJson(path.join(state.cache,'ai-last-good.json'),service.cacheRoot,MAX_POINTER_BYTES);
 let pointer,raw,tree;
 try{
  const saved=await readPointer();pointer=saved.value;raw=saved.sha256;
  if(pointer.version!==1||pointer.root!==state.root||!/^build-[\w-]+$/.test(pointer.buildId))throw Error();
  tree=(await readOwnedJson(path.join(state.cache,pointer.buildId,'ai-features.json'),service.cacheRoot,2*1024*1024)).sha256;
 }catch{return null;}
 const previousCommit=await acceptedSourceCommit({root:state.root,cache:state.cache});if(!previousCommit||previousCommit!==pointer.sourceCommit)return null;
 service.projectionVersion??=(async()=>hash('pending-projection-t88-verified-bundle-v4',...await Promise.all(['runtime/traqen-java.jar','fingerprint_bundle.py','prepared-assets.js','pending-projection.js','projection-cache.js','feature_reuse.py','scope_signatures.py','product_incremental.py','runtime/incremental/features.py','runtime/viewer/feature_projection.py','pending_projection.py','evolution-budget.js','patch-contracts.js','feature-evolution.js'].map(p=>fs.readFile(path.join(PACKAGE,p))))))();
 const version=await service.projectionVersion,source=await noLinks(path.join(state.cache,state.buildId),service.cacheRoot),index=await fs.readFile(await noLinks(path.join(source,'index.json'),service.cacheRoot));
 const key=hash(version,state.root,state.buildId,state.analyzedCommit,raw,tree,index),cache=path.join(state.cache,'pending-projections');
 if(state.pendingProjection?.key===key)return state.pendingProjection;
 service.projectionJobs??=new Map();
 if(!service.projectionJobs.has(key))service.projectionJobs.set(key,(async()=>{
  const original={root:state.root,buildId:state.buildId,commit:state.analyzedCommit};
  const record=await projectionCache({cache,cacheRoot:service.cacheRoot,key,sourceBuildId:original.buildId,sourceCommit:original.commit,root:original.root,readOnly,noLinks,atomicJson,create:async({buildId,build})=>{
   signal?.throwIfAborted();
   if(await git(original.root,'rev-parse','HEAD^{commit}')!==original.commit)throw new SafeError('提交已变化；未使用旧圈定');
   await stagePreparedAssets({source,destination:build,cacheRoot:service.cacheRoot,noLinks});
   signal?.throwIfAborted();
   for(const [from,to]of [['feature-projection.json','published-projection.json'],['ai-input.json','published-input.json']])try{await fs.copyFile(await noLinks(path.join(source,from),service.cacheRoot),path.join(build,to));}catch(e){if(e.code!=='ENOENT')throw e;}
   const args=[path.join(PACKAGE,'pending_projection.py'),'--index',path.join(build,'index.json'),'--snapshot',path.join(build,'snapshot'),'--out',path.join(build,'view.html'),'--cache-root',state.cache,'--repo',original.root,'--expected-commit',original.commit,'--previous-commit',previousCommit,'--version',version];
   const result=JSON.parse((await service.runner(service.python,args,{timeout:180000,limit:65536,signal})).toString());
   signal?.throwIfAborted();
   const latest=(await readPointer()).sha256;
   if(state.root!==original.root||state.buildId!==original.buildId||state.analyzedCommit!==original.commit||state.desiredCommit!==original.commit||latest!==raw||await git(original.root,'rev-parse','HEAD^{commit}')!==original.commit)throw new SafeError('提交或功能树已变化；请重新读取圈定');
   return result;
  }});
  if(!record)return null;
  const latest=(await readPointer()).sha256;
  if(state.root!==original.root||state.buildId!==original.buildId||state.analyzedCommit!==original.commit||state.desiredCommit!==original.commit||latest!==raw||await git(original.root,'rev-parse','HEAD^{commit}')!==original.commit)throw new SafeError('提交或功能树已变化；请重新读取圈定');
  state.pendingProjection=record;return record;
 })().finally(()=>service.projectionJobs.delete(key)));
 return service.projectionJobs.get(key);
}
export function scopedAnalysis(state){
 const p=state.pendingProjection;if(!p||p.sourceBuildId!==state.buildId||p.commit!==state.analyzedCommit)return state.analysis??{};
 return{...state.analysis,featureSummary:p.summary,featurePendingCount:p.summary.pending,pendingFeatures:p.pendingFeatures,unassignedEntries:p.unassignedEntries??null,unassignedEntryCount:p.unassignedEntryCount??null,newEntryCount:p.newEntryCount,sourceChanged:p.sourceChanged,projectionVersion:p.version};
}
