import {Worker} from 'node:worker_threads';

const failure=()=>new Error('Feature presence unavailable');
const valid=summary=>summary&&summary.nonempty===true&&
  ['sourceCommit','buildId','digest'].every(key=>typeof summary[key]==='string')&&
  /^[a-f0-9]{40}$/.test(summary.sourceCommit)&&/^build-[a-zA-Z0-9-]{1,249}$/.test(summary.buildId)&&
  /^[a-f0-9]{64}$/.test(summary.digest)&&Object.keys(summary).length===4;

/** One worker per Host module, bounded waiting jobs; status-only requests share
 * in-flight work. Fresh authorization requests are never deduplicated/cached.
 * Worker inputs/outputs contain only bounded paths and a four-scalar summary.
 */
export function createFeaturePresenceReader({workerFactory=()=>new Worker(new URL('./feature-presence-worker.js',import.meta.url)),maxPending=32,timeoutMs=30000}={}){
  if(!Number.isSafeInteger(maxPending)||maxPending<1||maxPending>32||!Number.isSafeInteger(timeoutMs)||timeoutMs<1||timeoutMs>30000)throw failure();
  let worker=null,current=null,serial=0,closed=false,terminating=null,idle=null;
  const pending=[],advisoryJobs=new Map();
  function stop(){
    clearTimeout(idle);idle=null;
    const old=worker;worker=null;
    if(old){terminating=Promise.resolve(old.terminate()).catch(()=>{}).finally(()=>{terminating=null;advance();});}
    if(current){clearTimeout(current.timer);current.reject(failure());current=null;}
    for(const job of pending.splice(0))job.reject(failure());
  }
  function advance(){
    if(current||closed||terminating)return;
    if(!pending.length){
      if(worker&&!idle){idle=setTimeout(stop,60000);idle.unref();}
      return;
    }
    clearTimeout(idle);idle=null;
    try{
      if(!worker){
        const active=worker=workerFactory();
        active.on('message',message=>{
          if(worker!==active||!current)return;
          if(message?.id!==current.id){stop();return;}
          const job=current;current=null;clearTimeout(job.timer);
          if(message.ok===true&&(message.summary===null||valid(message.summary)))job.resolve(message.summary);else job.reject(failure());
          active.unref();advance();
        });
        active.on('error',()=>{if(worker===active)stop();});
        active.on('exit',()=>{if(worker===active)stop();});
        active.unref();
      }
      current=pending.shift();worker.ref();
      current.timer=setTimeout(stop,timeoutMs);
      worker.postMessage({id:current.id,input:current.input});
    }catch{stop();}
  }
  const read=input=>{
    if(closed||!input||typeof input.advisory!=='boolean'||[input.cache,input.root].some(p=>typeof p!=='string'||p.length>4096||p.includes('\0')))return Promise.reject(failure());
    const key=JSON.stringify([input.cache,input.root]);
    if(input.advisory&&advisoryJobs.has(key))return advisoryJobs.get(key);
    if(pending.length+(current?1:0)>=maxPending)return Promise.reject(failure());
    const promise=new Promise((resolve,reject)=>{pending.push({id:++serial,input:{cache:input.cache,root:input.root,advisory:input.advisory},resolve,reject});advance();});
    if(input.advisory){advisoryJobs.set(key,promise);const clear=()=>{if(advisoryJobs.get(key)===promise)advisoryJobs.delete(key);};promise.then(clear,clear);}
    return promise;
  };
  read.close=()=>{closed=true;stop();advisoryJobs.clear();return terminating??Promise.resolve();};
  return read;
}
export const readFeaturePresence=createFeaturePresenceReader();
