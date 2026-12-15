import fs from 'node:fs/promises';
import path from 'node:path';
import {samePath} from './platform.js';
import {createHash,randomUUID} from 'node:crypto';
import {ensurePrivateDirectory,checkedWindowsRoot} from './private-cache.js';
const ID=/^[A-Za-z0-9_-]{1,100}$/;
const sha=value=>createHash('sha256').update(value).digest('hex');
async function directory(target){await fs.mkdir(target,{recursive:true,mode:0o700});const s=await fs.lstat(target);if(s.isSymbolicLink()||!s.isDirectory()||!samePath(await fs.realpath(target),target))throw Error('Private audit directory required');ensurePrivateDirectory(target);}
/** Persist provider-visible input SUMMARY and raw visible text, never provider config/headers/errors. */
export async function saveCallAudit(state,{request,text='',finish,usage,operation,attempt=1,failureCode}){
 const base=checkedWindowsRoot(state.cache),run=state.analysis?.runId??'manual';if(!ID.test(run))throw Error('Invalid audit run');
 if(!samePath(await fs.realpath(base),base))throw Error('Audit cache links forbidden');
 const root=path.join(base,'ai-failures'),dir=path.join(root,'run-'+run);await directory(root);await directory(dir);
 const id=randomUUID(),serialized=JSON.stringify({system:request.system,messages:request.messages}),raw=String(text).slice(0,2*1024*1024);
 let input={};try{input=JSON.parse(request.messages?.[0]?.content?.[0]?.text??'{}');}catch{}
 const summary={id:run+'/'+id,operation:operation??input.operation??'repair',attempt,sourceCommit:input.sourceCommit??state.desiredCommit,provider:request.provider,model:request.model,reasoningEffort:request.reasoningEffort,maxTokens:request.maxTokens??null,inputBytes:Buffer.byteLength(serialized),requestSha256:sha(serialized),outputChars:String(text).length,responseSha256:sha(String(text)),finish:typeof finish==='string'?finish:'unknown',failureCode:/^[A-Z0-9_]{1,80}$/.test(failureCode??'')?failureCode:null,featureIds:(input.badFeatures??[]).map(f=>f.id),usage:usage??null,recordedAt:Date.now()};
 const file=path.join(dir,id+'.json'),body=JSON.stringify({version:1,summary,rawText:raw,rawTruncated:raw.length!==String(text).length});await fs.writeFile(file,body,{mode:0o600,flag:'wx'});
 const prune=async(parent,items,keep)=>{const sorted=await Promise.all(items.map(async e=>({name:e.name,time:(await fs.lstat(path.join(parent,e.name))).mtimeMs})));sorted.sort((a,b)=>b.time-a.time);for(const entry of sorted.slice(keep)){const target=path.join(parent,entry.name);if(!samePath(await fs.realpath(target),target)||!target.startsWith(parent+path.sep))throw Error('Unsafe audit prune');await fs.rm(target,{recursive:true,force:true});}};
 await prune(dir,(await fs.readdir(dir,{withFileTypes:true})).filter(e=>e.isFile()&&/^[a-f0-9-]{36}\.json$/.test(e.name)),64);
 await prune(root,(await fs.readdir(root,{withFileTypes:true})).filter(e=>e.isDirectory()&&/^run-[A-Za-z0-9_-]{1,100}$/.test(e.name)),8);
 return summary;
}
export function summarizeFailureCalls(analysis){
 const calls=analysis?.usageCalls??analysis?.progress?.groups?.flatMap(g=>g.usageCalls??[])??[];
 const total=calls.filter(c=>['complete','failed'].includes(c.state)).length;
 const failed=calls.filter(c=>c.state==='failed').length;
 const rows=analysis?.progress?.groups??[];
 const allFailed=total>0&&(failed===total||rows.length>0&&rows.every(g=>['failed','stopped'].includes(g.status)));
 return{total,failed,allFailed,tokens:analysis?.usage?.totalTokens??((analysis?.usage?.inputTokens??analysis?.progress?.model?.usage?.inputTokens??0)+(analysis?.usage?.outputTokens??analysis?.progress?.model?.usage?.outputTokens??0))};
}
