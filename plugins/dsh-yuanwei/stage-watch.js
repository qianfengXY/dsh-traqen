import fs from 'node:fs/promises';
/** Only ordered private metadata, never stdout or source. Copied older events are ignored. */
export function watchStages(file,emit=()=>{}){
 let stopped=false,pending=null,last='',error;const since=Date.now()*1000,seen=new Map();
 const tick=()=>{if(stopped)return Promise.resolve();if(pending)return pending;pending=(async()=>{try{
  const st=await fs.lstat(file);if(!st.isFile()||st.isSymbolicLink()||st.nlink!==1||st.size>1024*1024)return;
  const text=await fs.readFile(file,'utf8');if(text===last)return;const v=JSON.parse(text);if(v.version!==1||!Array.isArray(v.stages))return;last=text;
  if(v.scale)emit({scale:v.scale});if(v.incremental)emit({incremental:v.incremental});
  for(const s of v.events??v.stages){if(s.sequence!=null&&s.sequence<since)continue;const key=s.sequence??s.id,signature=JSON.stringify(s);if(seen.get(key)===signature)continue;seen.set(key,signature);emit({stage:s.id,...Object.fromEntries(['state','completed','total','startedAt','finishedAt','invocationId','sequence'].filter(k=>s[k]!==undefined).map(k=>[k,s[k]]))});}
 }catch(e){if(e.code!=='ENOENT'&&!(e instanceof SyntaxError))error=e;}finally{pending=null;}})();return pending;};
 const timer=setInterval(()=>{void tick();},200);timer.unref?.();return async()=>{clearInterval(timer);await tick();await tick();stopped=true;if(error)throw error;};
}
