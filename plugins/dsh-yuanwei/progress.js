import fs from 'node:fs';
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
/** Metadata only; same-run CAS and atomic replacement prevent old callbacks winning. */
export class ProgressJournal{
 constructor(cache,root){this.file=path.join(cache,'analysis-progress.json');this.root=root;}
 read(){try{const s=fs.lstatSync(this.file);if(!s.isFile()||s.isSymbolicLink()||s.nlink!==1||s.size>16*1024*1024)return null;const v=JSON.parse(fs.readFileSync(this.file,'utf8'));return v.version===1&&v.root===this.root&&typeof v.analysis?.runId==='string'?v:null;}catch{return null;}}
 save(analysis,{begin=false}={}){if(!analysis?.runId)return false;const old=this.read();if(old&&old.analysis.runId!==analysis.runId&&!begin)return false;if(old&&old.analysis.startedAt>analysis.startedAt)return false;const temp=this.file+'.'+randomUUID()+'.tmp';try{ensurePrivateDirectory(path.dirname(this.file));fs.writeFileSync(temp,JSON.stringify({version:1,root:this.root,analysis}),{mode:0o600,flag:'wx'});fs.renameSync(temp,this.file);return true;}finally{try{fs.unlinkSync(temp);}catch{}}}
 restore(){const v=this.read();if(!v)return null;const a=v.analysis;if(a.state==='running'){a.state='cancelled';a.cancelReason='插件重载或任务中断；已核对分组保留，请手动续跑';a.finishedAt=a.progress?.updatedAt??a.startedAt;a.elapsedMs=Math.max(0,a.finishedAt-a.startedAt);if(a.progress){a.progress.state='interrupted';a.progress.requiresManualResume=true;a.progress.etaMs=null;}}if(a.progress)a.progress.restored=true;return a;}
}
