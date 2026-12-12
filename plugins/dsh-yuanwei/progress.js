import fs from 'node:fs';
import {renameRetrySync} from './resilience.js';
import path from 'node:path';
import {randomUUID} from 'node:crypto';
import {ensurePrivateDirectory} from './private-cache.js';
const STAGES=[['parse-registration','解析登记'],['symbol-linking','符号关联'],['entry-data','接口与数据操作识别'],['coverage','覆盖计算'],['evidence','证据核对'],['page','页面生成'],['features','功能树生成／更新']];
export function createProgress({runId,commit,startedAt,willCallModel=false,concurrency=2}){return{version:1,runId,commit,state:'running',startedAt,updatedAt:startedAt,percent:0,etaMs:null,etaEstimated:true,concurrency,scale:null,incremental:null,stages:STAGES.map(([id,name])=>({id,name,state:'queued',startedAt:null,finishedAt:null,completed:null,total:null})),model:{requested:willCallModel,callsCompleted:0,callsEstimated:willCallModel?1:0,retries:0,failures:0,usage:{}},groups:[],partialPublications:0,lastPublishedBuild:null};}
export function applyProgress(p,event,now=Date.now()){
 if(!p)return;p.updatedAt=now;
 if(event.stage){const s=p.stages.find(v=>v.id===event.stage);if(s){
  const sequence=event.sequence??((event.startedAt??now)*1000);
  if(sequence>=(s.sequence??0)){
   const newRun=event.state==='running'&&(event.invocationId?s.invocationId!==event.invocationId:s.state!=='running');
   if(newRun){if(s.startedAt!=null){const {runs,...previous}=s;s.runs=[...(runs??[]),previous].slice(-128);}s.invocations=(s.invocations??0)+1;s.startedAt=event.startedAt??now;s.finishedAt=null;s.invocationId=event.invocationId??null;}
   if(['done','failed','cancelled'].includes(event.state)){s.startedAt??=event.startedAt??now;s.finishedAt=event.finishedAt??now;}
   Object.assign(s,Object.fromEntries(['state','completed','total','startedAt','finishedAt','reused','invocationId'].filter(k=>event[k]!==undefined).map(k=>[k,event[k]])));s.sequence=sequence;
  }
 }}
 if(event.scale)p.scale={...(p.scale??{}),...event.scale};if(event.incremental)p.incremental={...(p.incremental??{}),...event.incremental};
 if(event.usage||event.usageCalls){p.model.usage=event.usage??p.model.usage;const calls=event.usageCalls??[];p.model.callsCompleted=calls.filter(c=>['complete','failed','cancelled'].includes(c.state)).length;p.model.callsEstimated=Math.max(p.model.callsEstimated??0,calls.length);p.model.failures=calls.filter(c=>c.state==='failed').length;}
  if(event.groups){const g=event.groups;p.incremental={...p.incremental,...(g.newEntries!=null?{newEntries:g.newEntries}:{}),...(g.parentReviews!=null?{parentReviews:g.parentReviews}:{}),parentReviewsCompleted:(g.groups??[]).filter(r=>r.id?.startsWith('review-module:')||r.id?.startsWith('review-domain:')).filter(r=>r.status==='passed').length};p.groups=g.groups??[];p.groupMode=g.mode;p.effectiveConcurrency=g.effectiveConcurrency??g.concurrency??p.concurrency;p.featuresCompleted=g.featuresCompleted??g.featuresDone;p.featuresTotal=g.featuresTotal;p.model={...p.model,requested:g.callsEstimated!==0||(g.callsCompleted??0)>0,callsCompleted:g.callsCompleted??g.usageCalls?.filter(c=>['complete','failed'].includes(c.state)).length??0,callsEstimated:g.callsEstimated??g.total,usage:g.usage??{},retries:g.retries??g.usageCalls?.filter(c=>c.attempt>1).length??0,failures:g.groups?.filter(r=>r.status==='failed').length??0};p.stages.find(s=>s.id==='features').completed=g.completed;p.stages.find(s=>s.id==='features').total=g.total;}
 const fraction=s=>s.state==='done'?1:Number.isFinite(s.completed)&&s.total>0?Math.min(1,s.completed/s.total):0;
 const code=p.stages.slice(0,6).reduce((n,s)=>n+fraction(s),0)/6,model=fraction(p.stages[6]);
 p.percent=Math.max(p.percent??0,Math.floor(code*(p.model.requested?35:90)+model*(p.model.requested?55:0)));
 const elapsed=Math.max(0,now-p.startedAt);p.etaMs=p.percent>=5&&p.percent<100?Math.round(elapsed*(100-p.percent)/p.percent):null;
 if(event.publication){p.partialPublications++;p.lastPublishedBuild=event.publication;}
 if(event.terminal){p.outcome=event.terminal==='ready'?(p.groups.some(g=>g.status==='failed')?'partial':'complete'):event.terminal;if(event.terminal!=='ready')p.groups=p.groups.map(g=>['passed','cached','failed','stopped'].includes(g.status)?g:{...g,status:'cancelled'});p.state=event.terminal;p.finishedAt=now;p.etaMs=null;if(event.terminal==='ready')p.percent=100;for(const s of p.stages)if(s.state==='running'){s.state=event.terminal==='ready'?'done':event.terminal==='cancelled'?'cancelled':'failed';s.finishedAt=now;}}
 return p;
}
// Identity of an atomic journal generation, not merely its run ID. A peer may
// replace the file while this instance is still receiving old-run callbacks.
const statStamp=s=>[s.dev,s.ino,s.size,s.mtimeNs,s.ctimeNs,s.mode,s.nlink,s.uid].join(':');
function journalStamp(file){
 try{
  const s=fs.lstatSync(file,{bigint:true});
  if(!s.isFile()||s.isSymbolicLink()||s.nlink!==1n||s.size>64n*1024n*1024n)throw Error('Invalid progress journal');
  return statStamp(s);
 }catch(error){if(error.code==='ENOENT')return null;throw error;}
}
/** Best-effort metadata only; fenced writes never interrupt actual analysis. */
export class ProgressJournal{
 constructor(cache,root){this.file=path.join(cache,'analysis-progress.json');this.root=root;}
 read(){try{const s=fs.lstatSync(this.file);if(!s.isFile()||s.isSymbolicLink()||s.nlink!==1||s.size>64*1024*1024)return null;const v=JSON.parse(fs.readFileSync(this.file,'utf8'));return v.version===1&&v.root===this.root&&typeof v.analysis?.runId==='string'?v:null;}catch{return null;}}
 save(analysis,{begin=false}={}){
  if(typeof analysis?.runId!=='string'||!analysis.runId||!Number.isFinite(analysis.startedAt))return false;
  if(!begin&&analysis.state==='running'&&this.lastRunId===analysis.runId&&this.lastStartedAt===analysis.startedAt&&this.lastBytes>262144&&Date.now()-this.lastSavedAt<Math.min(5000,this.lastBytes/1048576*1000))return false;
  const lock=this.file+'.lock',token=randomUUID(),temp=this.file+'.'+randomUUID()+'.tmp';let fd,lockIdentity,lockContents='';
  const ownsLock=()=>{
   try{return lockIdentity!==undefined&&journalStamp(lock)===lockIdentity&&fs.readFileSync(lock,'utf8')===lockContents&&journalStamp(lock)===lockIdentity;}catch{return false;}
  };
  try{
   ensurePrivateDirectory(path.dirname(this.file));
   // Separate from the analysis/run lock. Contention or an orphan here only
   // drops temporary progress snapshots; it must never block actual analysis.
   // Do not steal an orphan: an old process may still be between CAS and rename.
   fd=fs.openSync(lock,'wx',0o600);lockIdentity=statStamp(fs.fstatSync(fd,{bigint:true}));
   fs.writeFileSync(fd,token);lockContents=token;
   lockIdentity=statStamp(fs.fstatSync(fd,{bigint:true}));
   if(!ownsLock())return false;
   const before=journalStamp(this.file);
   let old=null;
   if(before!==null){
    if(before===this.lastStamp)old=this.lastRecord;
    else{
     const record=this.read();
     if(!record||journalStamp(this.file)!==before)return false;
     old=record.analysis;
    }
    if(!old||!Number.isFinite(old.startedAt))return false;
    if(old.runId!==analysis.runId){if(!begin||old.startedAt>=analysis.startedAt)return false;}
    else if(old.startedAt!==analysis.startedAt||(old.state!=='running'&&analysis.state==='running'))return false;
   }
   const bytes=Buffer.from(JSON.stringify({version:1,root:this.root,analysis}));
   if(bytes.length>64*1024*1024)return false;
   fs.writeFileSync(temp,bytes,{mode:0o600,flag:'wx'});
   if(!ownsLock()||journalStamp(this.file)!==before)return false;
   renameRetrySync(temp,this.file);
   this.lastStamp=journalStamp(this.file);
   // Never cache the caller's mutable analysis object as the expected identity.
   this.lastRecord={runId:analysis.runId,startedAt:analysis.startedAt,state:analysis.state};
   this.lastRunId=analysis.runId;this.lastStartedAt=analysis.startedAt;this.lastBytes=bytes.length;this.lastSavedAt=Date.now();
   return true;
  }catch{return false;} // begin, serialization, lock and rename are all nonfatal.
  finally{
   try{fs.unlinkSync(temp);}catch{}
   // A replaced inode/token is someone else's lock, even on a failure path.
   if(ownsLock())try{fs.unlinkSync(lock);}catch{}
   if(fd!==undefined)try{fs.closeSync(fd);}catch{}
  }
 }
 restore(){const v=this.read();if(!v)return null;const a=v.analysis;if(a.state==='running'){a.state='cancelled';a.cancelReason='插件重载或任务中断；已核对分组保留，请手动续跑';a.finishedAt=a.progress?.updatedAt??a.startedAt;a.elapsedMs=Math.max(0,a.finishedAt-a.startedAt);if(a.progress){a.progress.state='interrupted';a.progress.requiresManualResume=true;a.progress.etaMs=null;}}if(a.progress)a.progress.restored=true;return a;}
}
