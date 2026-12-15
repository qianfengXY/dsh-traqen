import fs from 'node:fs';
import {renameRetrySync} from './resilience.js';
import {samePath,directorySyncSupported} from './platform.js';
import path from 'node:path';
import {randomUUID} from 'node:crypto';
import {ensurePrivateDirectory,checkedWindowsRoot} from './private-cache.js';
import {cleanProjectWarnings} from './project-boundaries.js';
const LIMIT=200,MAX_BYTES=64*1024*1024;
const number=v=>Number.isFinite(v)&&v>=0?Math.min(v,Number.MAX_SAFE_INTEGER):null;
const text=v=>typeof v==='string'?v.replace(/(?:Bearer\s+\S+|sk-[\w-]{12,}|(?:api[_-]?key|password|secret|authorization)\s*[:=]\s*\S+)/ig,'[redacted]').slice(0,200):'';
const enumValue=(v,values,fallback)=>values.includes(v)?v:fallback;
const usage=v=>{const inputTokens=number(v?.inputTokens),outputTokens=number(v?.outputTokens);return{inputTokens,outputTokens,totalTokens:number(v?.totalTokens)??(inputTokens!=null&&outputTokens!=null?inputTokens+outputTokens:null)};};
export function safeRunReason(value){
 const s=typeof value==='string'?value:'';
 if(/取消|中断|cancel|abort/i.test(s))return'任务已取消或中断；已发布结果保留';
 if(/缓存|cache/i.test(s))return'缓存缺失或核对不通过；未扩大付费范围';
 if(/超限|截断|length|OUTPUT_LIMIT/i.test(s))return'模型输出超限；补救仍受本次预算约束';
 if(/范围|依据|格式|核对|验证|scope|verif/i.test(s))return'模型输出未通过格式、范围或依据核对；失败项保持待更新';
 if(/429|退避|overload|限流/i.test(s))return'服务限流或过载；有界退避后仍未完成';
 return s?'分析未全部完成；请查看当前任务的安全诊断':null;
}
export function runCounts(state={}){
 const a=state.analysis??{},s=a.featureSummary??{};
 return{features:number(s.features??s.total??s.featureCount),verified:number(s.verified??s.verifiedCount),ownPending:number(s.ownPending??(a.featurePendingCount===0?0:null)),descendantPending:number(s.descendantPending??(a.featurePendingCount===0?0:null)),pending:number(s.pending??a.featurePendingCount),unassignedEntries:number(a.unassignedEntryCount),nodes:number(state.nodes),edges:number(state.edges)};
}
const groupKind=g=>g.kind??(g.id?.startsWith('assign-entry:')?'assign-entry':g.id?.startsWith('review-')?'review-parents':(g.id?.startsWith('update:')||g.id?.startsWith('update-feature:'))?'update-feature':'generate');
function operationTotals(groups,kind,planned){const rows=groups.filter(g=>g.kind===kind);return{success:rows.filter(g=>['passed','cached'].includes(g.status)).length,planned:Math.max(rows.length,number(planned)??0)};}
export function makeRunRecord({workspaceId,project,analysis,before={},after={},commit,fromCommit,kind,topologyBefore,topologyAfter}){
 const a=analysis??{},p=a.progress??{};
 if(!a.runId||!['ready','failed','cancelled','interrupted'].includes(a.state)||!Number.isFinite(a.startedAt)||!Number.isFinite(a.finishedAt))return null;
 const groups=(p.groups??a.groupProgress?.groups??[]).map(g=>({id:text(g.id),name:text(g.name),kind:enumValue(groupKind(g),['update-feature','assign-entry','review-parents','generate'],'generate'),status:enumValue(g.status,['queued','calling','verifying','repairing','passed','failed','cached','retrying','cancelled','stopped'],'stopped'),entries:number(g.entries??g.features),startedAt:number(g.startedAt),finishedAt:number(g.finishedAt),durationMs:number(g.elapsedMs)??(g.startedAt!=null&&g.finishedAt!=null?Math.max(0,g.finishedAt-g.startedAt):null),usage:usage(g.usage),reason:safeRunReason(g.reason)}));
 const calls=(a.usageCalls??a.groupProgress?.usageCalls??[]).map(c=>({kind:text(c.kind??c.operation??'model'),state:enumValue(c.state,['complete','failed','cancelled','running'],'failed'),durationMs:number(c.durationMs??c.elapsedMs)??(Number.isFinite(c.startedAt)&&Number.isFinite(c.finishedAt)?Math.max(0,c.finishedAt-c.startedAt):null),attempt:number(c.attempt)??1,usage:usage(c.usage??c),reason:safeRunReason(c.error??c.failureCode??c.failure?.code)}));
 const failed=calls.filter(c=>c.state==='failed').length,passed=groups.filter(g=>['passed','cached'].includes(g.status)).length,bad=groups.some(g=>['failed','stopped','cancelled'].includes(g.status));
 const problem=bad||a.state==='failed'||failed>0&&failed===calls.length;
  const outcome=['cancelled','interrupted'].includes(a.state)?'cancelled':problem&&passed>0?'partial':problem?'failed':'success';
 const counts=v=>Object.fromEntries(['features','verified','ownPending','descendantPending','pending','unassignedEntries','nodes','edges'].map(k=>[k,number(v[k])]));
 const b=counts(before),end=counts(after);
 const delta=(x,y)=>x==null||y==null?null:y-x;
 return{runId:text(a.runId),workspaceId:text(workspaceId),project:text(project),startedAt:a.startedAt,finishedAt:a.finishedAt,durationMs:Math.max(0,a.finishedAt-a.startedAt),trigger:a.automatic?'automatic':'manual',kind:enumValue(kind,['full','incremental','feature-generation','reanalyze','retry-failed'],'reanalyze'),commit:/^[a-f0-9]{40}$/.test(commit??'')?commit:null,fromCommit:/^[a-f0-9]{40}$/.test(fromCommit??'')?fromCommit:null,outcome,failureSummary:outcome==='success'?null:safeRunReason(a.error?.message??a.cancelReason??groups.find(g=>g.reason)?.reason??'任务未全部完成'),codePublished:a.codePublished===true,
 codeChanges:{changedJavaFiles:number(p.incremental?.changedJavaFiles),affectedMethods:number(p.incremental?.affectedMethods),newEntries:number(p.incremental?.newEntries),...topologyDelta(topologyBefore,topologyAfter),nodeDelta:delta(b.nodes,end.nodes),edgeDelta:delta(b.edges,end.edges)},
 projectWarnings:cleanProjectWarnings(a.projectWarnings),
 featureChanges:{updated:operationTotals(groups,'update-feature',p.incremental?.ownPendingFeatures),assigned:operationTotals(groups,'assign-entry',p.incremental?.newEntries),parents:operationTotals(groups,'review-parents',p.incremental?.parentReviews)},before:b,after:end,
 model:{calls:calls.length||number(p.model?.callsCompleted)||0,failures:failed||number(p.model?.failures)||0,retries:number(p.model?.retries)??calls.filter(c=>c.attempt>1).length,usage:usage(a.usage??p.model?.usage),failedTokens:calls.some(c=>c.state==='failed'&&c.usage.totalTokens==null)?null:calls.filter(c=>c.state==='failed').reduce((n,c)=>n+c.usage.totalTokens,0)},
 stages:(p.stages??[]).slice(0,7).flatMap(s=>[...(s.runs??[]),s]).slice(-256).map(s=>({id:text(s.id),state:enumValue(s.state,['queued','running','done','failed','cancelled'],'queued'),invocation:number(s.invocations)??1,startedAt:number(s.startedAt),finishedAt:number(s.finishedAt),durationMs:s.startedAt!=null&&s.finishedAt!=null?Math.max(0,s.finishedAt-s.startedAt):null})),groups,calls};
}
// Read graph IDs only into task-local memory. Nothing here is serialized to runs.json.
export function captureTopology(cache,buildId){
 if(!/^build-[a-z0-9-]+$/i.test(buildId??''))return null;let fd;
 try{const directory=path.join(checkedWindowsRoot(cache),buildId);if(!samePath(fs.realpathSync(directory),directory))return null;fd=fs.openSync(path.join(directory,'index.json'),fs.constants.O_RDONLY|(fs.constants.O_NOFOLLOW??0));const s=fs.fstatSync(fd);if(!s.isFile()||s.nlink!==1||s.size>64*1024*1024)return null;const index=JSON.parse(fs.readFileSync(fd,'utf8'));if(!Array.isArray(index.nodes)||!Array.isArray(index.edges))return null;const counts=rows=>{const m=new Map();for(const k of rows)m.set(k,(m.get(k)??0)+1);return m;};return{nodes:counts(index.nodes.map(n=>n.id)),edges:counts(index.edges.map(e=>JSON.stringify([e.type,e.source??e.from??e.src,e.target??e.to??e.dst,e.kind??null])))};}catch{return null;}finally{if(fd!==undefined)fs.closeSync(fd);}
}
export function topologyDelta(before,after){
 if(!before||!after)return{nodesAdded:null,nodesRemoved:null,edgesAdded:null,edgesRemoved:null,deltaIsNet:true};
 const difference=(a,b)=>[...a].reduce((sum,[id,n])=>sum+Math.max(0,n-(b.get(id)??0)),0);
 return{nodesAdded:difference(after.nodes,before.nodes),nodesRemoved:difference(before.nodes,after.nodes),edgesAdded:difference(after.edges,before.edges),edgesRemoved:difference(before.edges,after.edges),deltaIsNet:false};
}
/** Metadata allowlist only. No analysis request/response, provider settings or audit bodies. */
export class RunJournal{
 constructor(cache,workspaceId){this.cache=path.resolve(cache);this.workspaceId=workspaceId;this.file=path.join(this.cache,'runs.json');}
 checkDirectory(){if(process.platform==='win32'){this.cache=checkedWindowsRoot(this.cache);this.file=path.join(this.cache,'runs.json');}if(!samePath(fs.realpathSync(this.cache),this.cache)||!fs.lstatSync(this.cache).isDirectory())throw Error('unsafe history directory');}
 read(){this.checkDirectory();let fd;try{const before=fs.lstatSync(this.file);if(!before.isFile()||before.isSymbolicLink()||before.nlink!==1)throw Error('unsafe history link');fd=fs.openSync(this.file,fs.constants.O_RDONLY|(fs.constants.O_NOFOLLOW??0));const s=fs.fstatSync(fd),after=fs.lstatSync(this.file);if(!s.isFile()||s.nlink!==1||s.size>MAX_BYTES||after.isSymbolicLink()||after.dev!==s.dev||after.ino!==s.ino)throw Error('unsafe history file');const v=JSON.parse(fs.readFileSync(fd,'utf8'));if(v.version!==1||v.workspaceId!==this.workspaceId||!Array.isArray(v.runs)||v.runs.length>LIMIT||v.runs.some(r=>r.workspaceId!==this.workspaceId))throw Error('invalid history');return v;}catch(e){if(e.code==='ENOENT')return{version:1,workspaceId:this.workspaceId,runs:[]};throw e;}finally{if(fd!==undefined)fs.closeSync(fd);}}
 append(record){if(!record)return false;if(record.workspaceId!==this.workspaceId)throw Error('invalid history owner');ensurePrivateDirectory(this.cache);const old=this.read();if(old.runs.some(v=>v.runId===record.runId))return false;const next={version:1,workspaceId:this.workspaceId,runs:[...old.runs,record].slice(-LIMIT)},bytes=JSON.stringify(next);if(Buffer.byteLength(bytes)>MAX_BYTES)throw Error('history too large');const tmp=path.join(this.cache,'runs.'+randomUUID()+'.tmp');let fd;try{fd=fs.openSync(tmp,'wx',0o600);fs.writeFileSync(fd,bytes);fs.fsyncSync(fd);fs.closeSync(fd);fd=undefined;renameRetrySync(tmp,this.file);if(directorySyncSupported()){const dir=fs.openSync(this.cache,'r');try{fs.fsyncSync(dir);}finally{fs.closeSync(dir);}}return true;}finally{if(fd!==undefined)fs.closeSync(fd);try{fs.unlinkSync(tmp);}catch(e){if(e.code!=='ENOENT')throw e;}}}
}
