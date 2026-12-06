import {EVOLUTION_SYSTEM,sourceContextFor,assignmentRequest,parentRequest,evolutionRequestEstimate,requestBytes} from './evolution-budget.js';
import fs from 'node:fs/promises';
import {createHash} from 'node:crypto';
import path from 'node:path';
import {scopedRepair,mergeRepair,atomicJson,noLinks} from './ai-features.js';
import {SafeError} from './core.js';
import {withBackoff} from './group-scheduler.js';
import {failureCategory} from './patch-contracts.js';

const ID=/^f_[a-z0-9]{8}$/;
const SYSTEM=EVOLUTION_SYSTEM;
const text=v=>typeof v==='string'&&v.length>0&&v.length<=4000;
const entryId=e=>typeof e==='string'?e:e?.node;
const fail=()=>{throw new SafeError('增量补丁超出功能、结构或依据范围；原说明保持待更新');};
function fields(value,allowed){if(!value||typeof value!=='object'||Array.isArray(value)||Object.keys(value).some(k=>!allowed.includes(k)))fail();}
function anchorsFor(input,ids){return(input.bindingEvidence??[]).filter(a=>ids.has(a.node));}
function evidenceValid(statements,anchors){return Array.isArray(statements)&&statements.length>0&&statements.every(s=>text(s.text)&&Array.isArray(s.evidence)&&s.evidence.length>0&&s.evidence.every(e=>e?.type==='code'&&anchors.some(a=>e.file===a.evidence.file&&Number.isSafeInteger(e.startLine)&&Number.isSafeInteger(e.endLine)&&e.startLine>=a.evidence.startLine&&e.endLine<=a.evidence.endLine&&e.endLine>=e.startLine)));}
function scopeFor(graph,roots){const scope=new Set(roots);for(let more=true;more;){more=false;for(const e of graph.edges??[])if(scope.has(e.from)&&!scope.has(e.to)&&!e.mocked&&['calls','handled_by','implemented_by','registers'].includes(e.kind)){scope.add(e.to);more=true;if(scope.size>256)throw new SafeError('新增入口范围超过 256 节点；未扩大发送范围');}}return scope;}
function pruneEmpty(data){for(let changed=true;changed;){changed=false;data.features=data.features.filter(f=>{if(!f.bindings?.length&&!data.features.some(c=>c.parent===f.id)){changed=true;return false;}return true;});}}
export function evolutionEstimate(data,impact){
 const own=[...new Set(impact.pendingFeatureIds??[])],entries=[...new Set(impact.entryReviewIds??[])],deleted=impact.deletedEntries??[];
 const modules=new Set(own.map(id=>data.features.find(f=>f.id===id)?.parent).filter(Boolean));
 const domains=new Set([...modules].map(id=>data.features.find(f=>f.id===id)?.parent).filter(Boolean));
 // Entry placement can touch any existing module/domain; count a conservative upper bound.
 const moduleCount=entries.length?modules.size+entries.length:modules.size;
 const domainCount=entries.length?data.features.filter(f=>f.parent==null).length:domains.size;
 const unmapped=impact.sourceChanged&&!own.length&&!entries.length;const fallbackLeaves=Math.min(16,data.features.filter(f=>!data.features.some(c=>c.parent===f.id)).length);const fallbackModules=data.features.filter(f=>f.parent&&data.features.some(p=>p.id===f.parent&&p.parent==null)).length;const fallbackDomains=data.features.filter(f=>f.parent==null).length;
 return{newEntries:entries.length,deletedEntries:deleted.reduce((n,r)=>n+r.entries.length,0),parentReviews:unmapped?fallbackModules+fallbackDomains:moduleCount+domainCount,
  estimatedCalls:2*(unmapped?1+fallbackLeaves+fallbackModules+fallbackDomains:own.length+entries.length+moduleCount+domainCount),includesOneOutputRetry:true,upperBoundBeforeCache:true};
}

export async function evolveFeatures(service,state,result,prepared,original,impact,options={}){
 const {context,inputs,chosen}=prepared,input=inputs.modelInput,graph=inputs.index??input.index;
 if(!Array.isArray(graph?.nodes))throw new SafeError('增量功能范围需要已解码的固定索引');
 let data=structuredClone(original);data.unassigned??={entries:[]};
 const remaining=new Set(impact.pendingFeatureIds??[]),failedEntries=new Set(),updated=new Set(),changedModules=new Set(),affectedModules=new Set(),pendingDomains=new Set(),unmappedAffected=new Set(),rows=[],usageCalls=[];
 const estimate=impact.batchParentReviews?evolutionRequestEstimate(data,impact,inputs):evolutionEstimate(data,impact),now=()=>service.now(),guard=()=>{if(options.signal?.aborted||options.current&&!options.current())throw new SafeError('增量功能补丁已取消；已发布源码图保留');};
 const hash=value=>createHash('sha256').update(JSON.stringify(value)).digest('hex'),cacheRoot=path.join(service.cacheRoot,'t73-patches-v1');
 await noLinks(cacheRoot,service.cacheRoot);await fs.mkdir(cacheRoot,{recursive:true,mode:0o700});await noLinks(cacheRoot,service.cacheRoot);
 async function cached(key){if(!/^[a-f0-9]{64}$/.test(key))throw new SafeError('无效的补丁缓存标识');try{const file=await noLinks(path.join(cacheRoot,key+'.json'),service.cacheRoot),stat=await fs.lstat(file);if(!stat.isFile()||stat.nlink!==1||stat.size>2*1024*1024)return null;const value=JSON.parse(await fs.readFile(file,'utf8'));return value.key===key&&value.root===context.root&&value.commit===context.commit&&value.responseHash===hash(value.response)?value.response:null;}catch(error){if(error instanceof SafeError)throw error;return null;}}
 for(const key of options.protectedCacheKeys??[])if(!await cached(key))throw new SafeError('已通过补丁缓存缺失或改变；未扩大付费重试范围');
 let consecutiveFailure=null,failureStreak=0,circuitReason=null;
 const progress=()=>{const usage={};for(const c of usageCalls)for(const [k,v]of Object.entries(c.usage??{}))if(Number.isSafeInteger(v)&&v>=0)usage[k]=(usage[k]??0)+v;const p={mode:'grouped-update',total:Math.max(estimate.estimatedCalls,rows.length),completed:rows.filter(r=>['passed','cached','failed','stopped'].includes(r.status)).length,failed:rows.filter(r=>r.status==='failed').length,passed:rows.filter(r=>['passed','cached'].includes(r.status)).length,groups:structuredClone(rows),callsCompleted:usageCalls.filter(c=>c.state!=='streaming').length,callsEstimated:estimate.estimatedCalls,plannedCalls:estimate.estimatedCalls,stopped:rows.filter(r=>r.status==='stopped').length,circuitReason,usage,usageCalls,newEntries:estimate.newEntries,parentReviews:estimate.parentReviews,concurrency:1,effectiveConcurrency:1};options.onUsage?.(usage,usageCalls);options.onProgress?.(p);return p;};
 async function invoke(kind,key,request,apply){
  guard();const row={id:`${kind}:${key}`,name:kind+' · '+key,status:'calling',startedAt:now()};rows.push(row);progress();const before=data,snapshots=[remaining,updated,changedModules,affectedModules,pendingDomains,unmappedAffected].map(set=>[set,new Set(set)]);
  try{if(estimate.blocked)throw new SafeError(estimate.estimateNote);const budgetRow=estimate.budgetBreakdown?.find(r=>r.kind===kind&&r.id===key);if(budgetRow&&requestBytes(kind,request,context.commit)>(budgetRow.maxRequestBytes??budgetRow.requestBytes))throw new SafeError('定点请求超出已确认输入上界；保持待更新，需重新确认');if(Buffer.byteLength(JSON.stringify(request))>64*1024)throw new SafeError('增量补丁输入超过 64 KiB；未发送全树');
   let candidate,validatedResponse;const cacheKey=hash({version:'t75-patch-contract-v1',root:context.root,commit:context.commit,chosen,system:SYSTEM,kind,key,request});row.cacheKey=cacheKey;
   const existing=await cached(cacheKey);if(existing){candidate=apply(existing,structuredClone(data));const candidateFile=path.join(context.build,'evolution-cache-candidate.json');await atomicJson(candidateFile,candidate,service.cacheRoot);const checked=await service.groupBridge('verify-tree',prepared,{response:candidateFile,result:path.join(context.build,'evolution-cache-verified.json')},options.signal);guard();if(!checked.ok)throw new SafeError('已缓存补丁未通过当前核对；请重新确认范围');data=candidate;row.status='cached';return true;}
   if(circuitReason){row.status='stopped';row.reason=circuitReason;return false;}
   if(options.onlyGroupIds&&!options.onlyGroupIds.includes(row.id))throw new SafeError('已通过补丁未命中缓存；未扩大付费重试范围');
   const repair={update:true,allowOutputRetry:()=>usageCalls.filter(c=>c.groupId===row.id).length<2&&!(failureStreak>=1&&consecutiveFailure==='OUTPUT_LIMIT'),system:SYSTEM,input:{operation:kind,sourceCommit:context.commit,...request},apply:response=>{validatedResponse=response;candidate=apply(response,structuredClone(data));return candidate;}};
   await withBackoff(async attempt=>{const start=usageCalls.length,priorCount=service.records?.get(state.workspaceId)?.usageCalls?.length??0;try{await service.draft(state,result,chosen,{...options,onPartial:undefined,onProgress:undefined,repair,onUsage:(_u,calls=[])=>{usageCalls.splice(start,usageCalls.length-start,...calls.slice(priorCount).map(c=>({...c,groupId:row.id,attempt})));progress();}});}catch(error){const category=failureCategory(error);failureStreak=consecutiveFailure===category?failureStreak+(error.failureOccurrences??1):(error.failureOccurrences??1);consecutiveFailure=category;error.t75Counted=true;if(failureStreak>=2)circuitReason='已停止以避免浪费用量：连续两次同类失败（'+category+'）；其余保持待更新';throw error;}},{signal:options.signal,maxRetries:1,wait:service.retryWait,onRetry:info=>{row.status='backoff';row.retryCount=info.attempt;progress();}});
   guard();if(!candidate)throw new SafeError('增量模型没有返回可应用补丁');const candidateFile=path.join(context.build,'evolution-new-candidate.json');await atomicJson(candidateFile,candidate,service.cacheRoot);const checked=await service.groupBridge('verify-tree',prepared,{response:candidateFile,result:path.join(context.build,'evolution-new-verified.json')},options.signal);guard();if(!checked.ok)throw new SafeError('该增量补丁未通过完整程序核对；原说明保持待更新');data=candidate;await atomicJson(path.join(cacheRoot,cacheKey+'.json'),{key:cacheKey,root:context.root,commit:context.commit,response:validatedResponse,responseHash:hash(validatedResponse)},service.cacheRoot);row.status='passed';failureStreak=0;consecutiveFailure=null;return true;
  }catch(error){guard();data=before;for(const [set,values]of snapshots){set.clear();for(const value of values)set.add(value);}row.status='failed';row.reason=error instanceof SafeError?error.message:'该增量组失败；原说明保持待更新';row.failureCategory=failureCategory(error);const rejectedCall=usageCalls.findLast(c=>c.groupId===row.id);if(rejectedCall){rejectedCall.state='failed';rejectedCall.failureCode=row.failureCategory;}row.auditSummary=error.auditSummary??service.records?.get(state.workspaceId)?.usageCalls?.at(-1)?.auditSummary;row.auditId=row.auditSummary?.id;if(!error.t75Counted){failureStreak=consecutiveFailure===row.failureCategory?failureStreak+1:1;consecutiveFailure=row.failureCategory;}if(failureStreak>=2)circuitReason='已停止以避免浪费用量：连续两次同类失败（'+row.failureCategory+'）；其余保持待更新，请查看原因后手动重试';return false;}
  finally{row.finishedAt=now();row.elapsedMs=row.finishedAt-row.startedAt;row.usageCalls=usageCalls.filter(c=>c.groupId===row.id);row.usage={};for(const c of row.usageCalls)for(const [k,v]of Object.entries(c.usage??{}))if(Number.isSafeInteger(v)&&v>=0)row.usage[k]=(row.usage[k]??0)+v;progress();}
 }
 const sourceContext=ids=>sourceContextFor(inputs,graph,ids);
 const definitions=()=>new Map(data.features.map(f=>[f.id,f]));
 const currentEntries=new Set(graph.nodes.filter(n=>n.kind==='entrypoint').map(n=>n.id));
 // Each own leaf remains a strict scoped repair. Removed entries are explicit model decisions.
 for(const fid of [...remaining]){
  guard();const f=data.features.find(f=>f.id===fid);if(!f){remaining.delete(fid);continue;}
  if(data.features.some(c=>c.parent===fid)){if(f.parent==null)pendingDomains.add(fid);else affectedModules.add(fid);continue;}
  const deleted=(impact.deletedEntries??[]).find(r=>r.featureId===fid);
  if(deleted?.allEntriesDeleted){const parent=f.parent;const ok=await invoke('delete-feature',fid,{feature:f,removedEntries:deleted.entries,allowedDeleteId:fid},(response,candidate)=>{fields(response,['delete']);if(response.delete!==true)fail();candidate.features=candidate.features.filter(x=>x.id!==fid);pruneEmpty(candidate);return candidate;});if(ok){remaining.delete(fid);updated.add(fid);if(parent)affectedModules.add(parent);}continue;}
  let repair;try{repair=scopedRepair(data,input,[{code:'SOURCE_CONTENT_CHANGED',featureId:fid}]);}catch{continue;}
  const ok=await invoke('update-feature',fid,{...repair.input,...sourceContext(new Set(repair.input.scopeNodeIds)),changeReasons:(impact.features??[]).find(r=>r.id===fid)?.reasons??[]},response=>mergeRepair(repair,response));
  if(ok){remaining.delete(fid);updated.add(fid);if(f.parent)affectedModules.add(f.parent);}
 }
 for(const eid of [...new Set(impact.entryReviewIds??[])]){
  guard();if(!currentEntries.has(eid))continue;
  const scope=scopeFor(graph,[eid]),anchors=anchorsFor(input,scope),catalog=data.features.map(({id,parent,title,summary})=>({id,parent,title,summary}));
  const ok=await invoke('assign-entry',eid,assignmentRequest(data,inputs,eid),(response,candidate)=>{
   fields(response,['assignTo','title','summary','statements','feature','newModule']);let target;
   if(response.assignTo){if(response.feature||response.newModule)fail();target=candidate.features.find(f=>f.id===response.assignTo);if(!target||candidate.features.some(c=>c.parent===target.id)||!target.parent)fail();
    for(const k of ['title','summary'])if(response[k]!==undefined){if(!text(response[k]))fail();target[k]=response[k];}
    if(response.statements!==undefined){const oldScope=scopeFor(graph,(target.bindings??[]).map(b=>b.node));const allowed=anchorsFor(input,new Set([...scope,...oldScope]));if(!evidenceValid(response.statements,allowed))fail();target.statements=response.statements;}
    target.bindings=[...(target.bindings??[]),{node:eid,role:'entry'}];
   }else{
    if(response.title!==undefined||response.summary!==undefined||response.statements!==undefined)fail();
    const module=response.newModule;if(module){fields(module,['id','parent','order','title','summary','bindings','statements']);if(!ID.test(module.id)||candidate.features.some(f=>f.id===module.id)||!candidate.features.some(f=>f.id===module.parent&&f.parent==null)||module.bindings?.length||!text(module.title)||!text(module.summary)||!evidenceValid(module.statements,anchors))fail();candidate.features.push(module);changedModules.add(module.id);}
    target=response.feature;fields(target,['id','parent','order','title','summary','bindings','statements']);const parent=candidate.features.find(f=>f.id===target.parent);if(!ID.test(target.id)||candidate.features.some(f=>f.id===target.id)||!parent?.parent||!candidate.features.some(f=>f.id===parent.parent&&f.parent==null)||!text(target.title)||!text(target.summary)||!evidenceValid(target.statements,anchors)||!Array.isArray(target.bindings)||target.bindings.length!==1||target.bindings[0].node!==eid||target.bindings[0].role!=='entry')fail();candidate.features.push(target);
   }
   candidate.unassigned.entries=candidate.unassigned.entries.filter(e=>entryId(e)!==eid);affectedModules.add(target.parent);updated.add(target.id);return candidate;
  });if(!ok)failedEntries.add(eid);
 }
 // Even an unmapped semantic change gets an explicit bounded model review; never infer no change merely from ownPending=0.
 if(impact.sourceChanged&&!(impact.pendingFeatureIds??[]).length&&!(impact.entryReviewIds??[]).length){
  await invoke('review-unmapped-change','source',{sourceCommit:context.commit,...sourceContext(new Set(graph.nodes.filter(n=>(impact.sourceChangeFacts?.changedFiles??[]).includes(n.evidence?.file)).map(n=>n.id))),changedSourceFacts:impact.sourceChangeFacts??{},catalog:data.features.map(({id,parent,title,summary})=>({id,parent,title,summary})),responseSchema:'{unchanged:true} OR {unchanged:false,affectedFeatureIds:[existing leaf IDs, max 16]}; choose only semantically affected leaves'},(response,candidate)=>{fields(response,['unchanged','affectedFeatureIds']);if(response.unchanged===true){if(response.affectedFeatureIds?.length)fail();}else if(response.unchanged===false&&Array.isArray(response.affectedFeatureIds)&&response.affectedFeatureIds.length>0&&response.affectedFeatureIds.length<=16){for(const fid of response.affectedFeatureIds){if(!data.features.some(f=>f.id===fid)||data.features.some(f=>f.parent===fid))fail();unmappedAffected.add(fid);remaining.add(fid);}}else fail();return candidate;});
 }
 for(const fid of [...unmappedAffected]){const f=data.features.find(f=>f.id===fid);const repair=scopedRepair(data,input,[{code:'MODEL_REVIEW_AFFECTED',featureId:fid}]);const ok=await invoke('update-feature',fid,{...repair.input,...sourceContext(new Set(repair.input.scopeNodeIds))},response=>mergeRepair(repair,response));if(ok){remaining.delete(fid);updated.add(fid);if(f.parent)affectedModules.add(f.parent);}}
 async function reviewParent(fid,isDomain=false){
  const parent=data.features.find(f=>f.id===fid),children=data.features.filter(f=>f.parent===fid);if(!parent||!children.length)return;
  const allowed=children.flatMap(f=>f.statements??[]).flatMap(s=>s.evidence??[]).filter(e=>e.type==='code').map(e=>({evidence:e}));let changed=false;
  const ok=await invoke(isDomain?'review-domain':'review-module',fid,{parent:{id:parent.id,title:parent.title,summary:parent.summary},children:children.map(({id,title,summary})=>({id,title,summary})),bindingEvidence:allowed,responseSchema:'{changed:false} OR {changed:true,title,summary,statements?}'},(response,candidate)=>{
   fields(response,['changed','title','summary','statements']);if(typeof response.changed!=='boolean')fail();const f=candidate.features.find(f=>f.id===fid);
   if(response.changed){if(!text(response.title)||!text(response.summary))fail();changed=f.title!==response.title||f.summary!==response.summary;f.title=response.title;f.summary=response.summary;}
   else if(response.title!==undefined||response.summary!==undefined||response.statements!==undefined)fail();
   if(response.statements!==undefined){if(!evidenceValid(response.statements,allowed))fail();changed=changed||JSON.stringify((f.statements??[]).map(s=>s.text))!==JSON.stringify(response.statements.map(s=>s.text));f.statements=response.statements;}
   else {const all=allowed.map(a=>a.evidence);if(!f.statements?.every(s=>s.evidence?.every(e=>e.type==='material'||all.some(a=>a.file===e.file&&e.startLine>=a.startLine&&e.endLine<=a.endLine)))){if(!f.statements?.length||!all.length)fail();f.statements=f.statements.map(s=>({...s,evidence:all.slice(0,1)}));}}
   return candidate;
  });if(!ok)remaining.add(fid);else{remaining.delete(fid);if(changed&&!isDomain)changedModules.add(fid);}
 }
 if(impact.batchParentReviews){
  const modules=[...affectedModules].filter(id=>data.features.some(f=>f.id===id));
  const domains=[...new Set([...pendingDomains,...[...affectedModules].map(id=>original.features.find(f=>f.id===id)?.parent).filter(Boolean),...modules.map(id=>data.features.find(f=>f.id===id)?.parent).filter(Boolean),...[...changedModules].map(id=>data.features.find(f=>f.id===id)?.parent).filter(Boolean)])];
  const ids=[...modules,...domains],request=parentRequest(data,ids);
  if(ids.length){
   if(requestBytes('review-parents',request,context.commit)>estimate.maxParentInputBytes)throw new SafeError('上级摘要超出已确认的输入上界；保持待更新，需重新确认');
   const ok=await invoke('review-parents','affected',request,(response,candidate)=>{
    fields(response,['changed','reviews']);let reviews;
    if(response.changed===false&&!response.reviews)reviews=ids.map(id=>({id,changed:false}));
    else{if(response.changed!==undefined||!Array.isArray(response.reviews)||response.reviews.length!==ids.length||new Set(response.reviews.map(r=>r.id)).size!==ids.length)fail();reviews=response.reviews;}
    const moduleChanges=new Set(changedModules);
    for(const id of ids){const r=reviews.find(r=>r.id===id),item=request.parents.find(p=>p.parent.id===id),f=candidate.features.find(f=>f.id===id);if(!r||!item||!f)fail();fields(r,['id','changed','title','summary','statements']);if(typeof r.changed!=='boolean')fail();const domain=f.parent==null;
     if(r.changed){if(domain&&!candidate.features.some(c=>c.parent===id&&moduleChanges.has(c.id))&&!pendingDomains.has(id))fail();if(!text(r.title)||!text(r.summary))fail();if(r.title!==f.title||r.summary!==f.summary)moduleChanges.add(id);f.title=r.title;f.summary=r.summary;}
     else if(r.title!==undefined||r.summary!==undefined||r.statements!==undefined)fail();
     if(r.statements!==undefined){if(!evidenceValid(r.statements,item.bindingEvidence))fail();if(JSON.stringify(f.statements)!==JSON.stringify(r.statements))moduleChanges.add(id);f.statements=r.statements;}
     else{const all=item.bindingEvidence.map(a=>a.evidence);if(!f.statements?.every(s=>s.evidence?.every(e=>e.type==='material'||all.some(a=>a.file===e.file&&e.startLine>=a.startLine&&e.endLine<=a.endLine)))){if(!f.statements?.length||!all.length)fail();f.statements=f.statements.map(s=>({...s,evidence:all.slice(0,1)}));}}
    }return candidate;
   });for(const id of ids)if(ok)remaining.delete(id);else remaining.add(id);
  }
 }else{
 for(const fid of [...affectedModules])await reviewParent(fid);
 const domains=new Set([...pendingDomains,...[...changedModules].map(fid=>data.features.find(f=>f.id===fid)?.parent).filter(Boolean)]);
 // Removing a whole module also invalidates its former domain summary.
 for(const fid of [...affectedModules])if(!data.features.some(f=>f.id===fid)){const domain=original.features.find(f=>f.id===fid)?.parent;if(domain)domains.add(domain);}
 for(const fid of [...domains])await reviewParent(fid,true);
 }
 guard();const report=progress();report.total=rows.length;report.skippedPlannedCalls=Math.max(0,estimate.estimatedCalls-usageCalls.length);options.onProgress?.(report);data.generation={...data.generation,...chosen,sourceCommit:context.commit,inputDigest:inputs.inputDigest,runId:options.runId,partialUpdate:remaining.size>0||failedEntries.size>0||rows.some(r=>['failed','stopped'].includes(r.status)),pendingFeatureIds:[...remaining],updatedFeatureIds:[...updated],groupProgress:report,usage:report.usage,usageCalls,semanticReview:'model-reviewed incrementally; program verifies structure/provenance/scope only'};
 const candidate=path.join(context.build,'evolution-candidate.json'),verified=path.join(context.build,'evolution-verified.json');await atomicJson(candidate,data,service.cacheRoot);
 const check=await service.groupBridge('verify-tree',prepared,{response:candidate,result:verified},options.signal);guard();
 if(!check.ok)throw new SafeError('增量组合补丁未通过完整程序核对；源码图与待更新原说明已保留');
 await atomicJson(path.join(context.build,'ai-features.json'),data,service.cacheRoot);await atomicJson(path.join(context.build,'feature-projection.json'),data,service.cacheRoot);
 await atomicJson(path.join(context.build,'feature-impact.json'),{...impact,pendingFeatureIds:[...remaining],entryReviewIds:[...failedEntries],newEntryCount:failedEntries.size,sourceChanged:rows.some(r=>['failed','stopped'].includes(r.status)),unassignedEntries:data.unassigned.entries.map(e=>({node:entryId(e),status:'未归属'}))},service.cacheRoot);
 if(data.generation.partialUpdate&&options.onPartial){await options.onPartial({update:true});guard();}
 return{version:1,root:context.root,buildId:result.buildId,sourceCommit:context.commit,generation:data.generation,partialUpdate:data.generation.partialUpdate,updatedAny:updated.size>0};
}
