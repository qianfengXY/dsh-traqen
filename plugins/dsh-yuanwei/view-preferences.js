import {readFile} from 'node:fs/promises';
import {createHash,randomUUID} from 'node:crypto';
import {viewArtifactStream} from './view-artifact.js';
// Only presentation controls. Never accept paths, content, model settings or credentials.
export function preferenceValue(key,value){
 if(typeof value!=='string'||value.length>2048)return null;
 if(key==='traqen.edgeFilters'){try{const v=JSON.parse(value);if(!v||Array.isArray(v)||typeof v!=='object')return null;const out={};for(const k of Object.keys(v)){if(!['up','down','weak','write','read','cover','coverInd'].includes(k)||typeof v[k]!=='boolean')return null;out[k]=v[k];}return JSON.stringify(out);}catch{return null;}}
 if(key==='traqen.detailPanel.open')return ['open','closed'].includes(value)?value:null;
 if(key==='traqen.detailPanel.width')return /^\d{3,4}$/.test(value)&&Number(value)>=320&&Number(value)<=8192?String(Math.round(Number(value))):null;
 if(key==='traqen.detailView')return ['node','source'].includes(value)?value:null;
 if(key==='traqen.explorer'){try{const v=JSON.parse(value);if(!v||!['business','api'].includes(v.tab)||!Array.isArray(v.open)||v.open.length>32||v.open.some(x=>!Array.isArray(x)||x.length!==2||typeof x[0]!=='string'||x[0].length>256||typeof x[1]!=='boolean'))return null;return JSON.stringify({tab:v.tab,open:v.open});}catch{return null;}}
 return null;
}
export function viewerPreferences(value){const out={};if(value&&typeof value==='object'&&!Array.isArray(value))for(const [k,v]of Object.entries(value)){const safe=preferenceValue(k,v);if(safe!==null)out[k]=safe;}return out;}
export function preferenceBootstrap(prefs){const data=JSON.stringify(viewerPreferences(prefs)).replace(/</g,'\\u003c');return `<script>window.__traqenPrefs=${data};window.__traqenPrefsSet=(key,value)=>{window.__traqenPrefs[key]=value;window.parent.postMessage({source:'yuanwei-viewer',type:'view-preference',documentId:window.__traqenPrefsDocument,key,value},'*');};</script>`;}

// Only bounded shell text reaches decoration. The opaque data is inserted by
// the demand-driven stream after all file/hash/UTF-8/identity checks succeeded.
export async function decorateViewArtifact(artifact,{headMarkup='',tail='',signal}={},decorate=decorateViewer){
 try{
  let marker;do{marker=`__TRAQEN_OPAQUE_${randomUUID()}__`;}while(artifact.prefix.includes(marker)||artifact.suffix.includes(marker));
  const shell=artifact.prefix+marker+artifact.suffix;
  const decorated=(await decorate(shell)).replace(/<head>/i,()=>'<head>'+headMarkup)+tail;
  const at=decorated.indexOf(marker);
  if(at<0||at!==decorated.lastIndexOf(marker))throw Error('View shell marker lost');
  return viewArtifactStream(artifact,decorated.slice(0,at),decorated.slice(at+marker.length),signal);
 }catch(error){artifact.release();throw error;}
}

// Upgrade presentation on delivery only: index, payload, cached HTML and pointers stay byte-identical.
export async function decorateViewer(raw,readAsset=p=>readFile(new URL('./runtime/viewer/'+p,import.meta.url),'utf8')){
 if(!raw.includes('id="traqen-design-kit-js"'))return raw;
 const [js,css,helper]=await Promise.all(['design_kit/detail-kit.js','design_kit/detail-kit.css','preferences.js'].map(readAsset));
 const digest=x=>createHash('sha256').update(x).digest('hex');
 if(digest(js)!=='e6113969bc608764ed28b1ae124aa098b878ca98fc518f556653bc2720d07e1b'||digest(css)!=='362867397868b93f0a53cf025ecc47838c47fe5072b01555eff0a7272e72429d')throw Error('Unexpected runtime kit');
 const upgrade=s=>s.replace("  const explorerState = {tab:'business',status:'',open:new Map()};","  const explorerState=globalThis.TraqenPrefs.explorer();\n  function t72RememberExplorer(){globalThis.TraqenPrefs.rememberExplorer(explorerState);}").replace("  function renderExplorer() {","  function renderExplorer() {if(typeof t72RememberExplorer==='function')t72RememberExplorer();").replace(/(<script id="traqen-design-kit-js">)[\s\S]*?<\/script>/,(_,a)=>a+js+'</script>').replace(/(<style id="traqen-design-kit">)[\s\S]*?<\/style>/,(_,a)=>a+css+'</style>').replaceAll('()=>localStorage','()=>globalThis.TraqenPrefs.storage').replaceAll('localStorage.getItem(kitDetailViewKey)','globalThis.TraqenPrefs.storage.getItem(kitDetailViewKey)').replaceAll('localStorage.setItem(kitDetailViewKey,','globalThis.TraqenPrefs.storage.setItem(kitDetailViewKey,').replace('  let t52Ready=false,','  window.__traqenPrefsDocument=t52DocumentId;\n  let t52Ready=false,').replace('所有 AI 生成线仅由「AI 生成」勾选控制，不受上游 / 下游勾选影响。','开关按「与」组合：所属每个开关都勾着才画；方向与 AI 生成共同控制业务链上的 AI 线，灰色 AI 线只属于 AI 生成。');
 const payload=/<script id="traqen-data"[^>]*>[\s\S]*?<\/script>/.exec(raw);
 let out=payload?upgrade(raw.slice(0,payload.index))+payload[0]+upgrade(raw.slice(payload.index+payload[0].length)):upgrade(raw);
 return out.replace('<head>','<head><script>'+helper+'</script>');
}
