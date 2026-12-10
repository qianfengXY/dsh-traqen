import fs from 'node:fs/promises';
import path from 'node:path';
import {createHash} from 'node:crypto';
import {fileURLToPath} from 'node:url';
import {atomicJson,noLinks} from './ai-features.js';
import {git,SafeError} from './core.js';
const PACKAGE=path.dirname(fileURLToPath(import.meta.url));
const hash=(...parts)=>{const h=createHash('sha256');for(const part of parts)h.update(part);return h.digest('hex');};
export async function refreshProjection(service,state){
 if(!state?.root||!state.cache||state.running||state.closed||state.analyzedCommit!==state.desiredCommit||!/^build-[\w-]+$/.test(state.buildId??''))return null;
 let pointer,raw,tree;
 try{raw=await fs.readFile(await noLinks(path.join(state.cache,'ai-last-good.json'),service.cacheRoot));if(raw.length>65536)throw Error();pointer=JSON.parse(raw);if(pointer.version!==1||pointer.root!==state.root||!/^build-[\w-]+$/.test(pointer.buildId))throw Error();tree=await fs.readFile(await noLinks(path.join(state.cache,pointer.buildId,'ai-features.json'),service.cacheRoot));if(tree.length>2*1024*1024)throw Error();}catch{return null;}
 service.projectionVersion??=(async()=>hash('pending-projection-t87-entry-assignment-v1',...await Promise.all(['runtime/traqen-java.jar','feature_reuse.py','scope_signatures.py','product_incremental.py','runtime/incremental/features.py','runtime/viewer/feature_projection.py','pending_projection.py','evolution-budget.js','patch-contracts.js','feature-evolution.js'].map(p=>fs.readFile(path.join(PACKAGE,p))))))();
 const version=await service.projectionVersion,source=await noLinks(path.join(state.cache,state.buildId),service.cacheRoot),index=await fs.readFile(await noLinks(path.join(source,'index.json'),service.cacheRoot));
 const key=hash(version,state.root,state.buildId,state.analyzedCommit,raw,tree,index),buildId='build-'+key,cache=path.join(state.cache,'pending-projections'),build=path.join(cache,buildId);
 if(state.pendingProjection?.key===key)return state.pendingProjection;
 service.projectionJobs??=new Map();
 if(!service.projectionJobs.has(key))service.projectionJobs.set(key,(async()=>{
  const original={root:state.root,buildId:state.buildId,commit:state.analyzedCommit};
  await noLinks(build,service.cacheRoot);await fs.mkdir(build,{recursive:true,mode:0o700});
  let record;
  try{record=JSON.parse(await fs.readFile(await noLinks(path.join(build,'pending-record.json'),service.cacheRoot)));if(record.key!==key)record=null;}catch{}
  if(!record){
   if(await git(original.root,'rev-parse','HEAD^{commit}')!==original.commit)throw new SafeError('提交已变化；未使用旧圈定');
   await fs.copyFile(path.join(source,'index.json'),path.join(build,'index.json'));
   await fs.cp(await noLinks(path.join(source,'snapshot'),service.cacheRoot),path.join(build,'snapshot'),{recursive:true,dereference:false});
   await fs.copyFile(await noLinks(path.join(source,'snapshot-source.json'),service.cacheRoot),path.join(build,'snapshot-source.json'));
   for(const [from,to]of [['feature-projection.json','published-projection.json'],['ai-input.json','published-input.json']])try{await fs.copyFile(await noLinks(path.join(source,from),service.cacheRoot),path.join(build,to));}catch(e){if(e.code!=='ENOENT')throw e;}
   const args=[path.join(PACKAGE,'pending_projection.py'),'--index',path.join(build,'index.json'),'--snapshot',path.join(build,'snapshot'),'--out',path.join(build,'view.html'),'--cache-root',state.cache,'--repo',original.root,'--version',version];
   const result=JSON.parse((await service.runner(service.python,args,{timeout:180000,limit:65536})).toString());
   record={...result,key,sourceBuildId:original.buildId,commit:original.commit,cache,buildId,build};
   await atomicJson(path.join(build,'pending-record.json'),record,service.cacheRoot);
  }
  const latest=await fs.readFile(await noLinks(path.join(state.cache,'ai-last-good.json'),service.cacheRoot));
  if(state.root!==original.root||state.buildId!==original.buildId||state.analyzedCommit!==original.commit||state.desiredCommit!==original.commit||!latest.equals(raw)||await git(original.root,'rev-parse','HEAD^{commit}')!==original.commit)throw new SafeError('提交或功能树已变化；请重新读取圈定');
  state.pendingProjection=record;return record;
 })().finally(()=>service.projectionJobs.delete(key)));
 return service.projectionJobs.get(key);
}
export function scopedAnalysis(state){
 const p=state.pendingProjection;if(!p||p.sourceBuildId!==state.buildId||p.commit!==state.analyzedCommit)return state.analysis??{};
 return{...state.analysis,featureSummary:p.summary,featurePendingCount:p.summary.pending,pendingFeatures:p.pendingFeatures,unassignedEntries:p.unassignedEntries??null,unassignedEntryCount:p.unassignedEntryCount??null,newEntryCount:p.newEntryCount,sourceChanged:p.sourceChanged,projectionVersion:p.version};
}
