import {readFile} from 'node:fs/promises';
import {createHash} from 'node:crypto';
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

// Upgrade presentation on delivery only: index, payload, cached HTML and pointers stay byte-identical.
export async function decorateViewer(raw){
 if(!raw.includes('id="traqen-design-kit-js"'))return raw;
 const [js,css,helper]=await Promise.all(['design_kit/detail-kit.js','design_kit/detail-kit.css','preferences.js'].map(p=>readFile(new URL('./runtime/viewer/'+p,import.meta.url),'utf8')));
 const digest=x=>createHash('sha256').update(x).digest('hex');
 if(digest(js)!=='3cc0ffe9e5abe40a6ad4f64ca3735c7e3dd78ee7f13d06b991bb2d21e7037464'||digest(css)!=='f59d6f3464af6a5b3253b721be907652dce4dd3a5de75168f55ceab3af27ae8f')throw Error('Unexpected runtime kit');
 const upgrade=s=>s.replace("  const explorerState = {tab:'business',status:'',open:new Map()};","  const explorerState=globalThis.TraqenPrefs.explorer();\n  function t72RememberExplorer(){globalThis.TraqenPrefs.rememberExplorer(explorerState);}").replace("  function renderExplorer() {","  function renderExplorer() {if(typeof t72RememberExplorer==='function')t72RememberExplorer();").replace(/(<script id="traqen-design-kit-js">)[\s\S]*?<\/script>/,(_,a)=>a+js+'</script>').replace(/(<style id="traqen-design-kit">)[\s\S]*?<\/style>/,(_,a)=>a+css+'</style>').replaceAll('()=>localStorage','()=>globalThis.TraqenPrefs.storage').replaceAll('localStorage.getItem(kitDetailViewKey)','globalThis.TraqenPrefs.storage.getItem(kitDetailViewKey)').replaceAll('localStorage.setItem(kitDetailViewKey,','globalThis.TraqenPrefs.storage.setItem(kitDetailViewKey,').replace('  let t52Ready=false,','  window.__traqenPrefsDocument=t52DocumentId;\n  let t52Ready=false,').replace('所有 AI 生成线仅由「AI 生成」勾选控制，不受上游 / 下游勾选影响。','开关按「与」组合：所属每个开关都勾着才画；方向与 AI 生成共同控制业务链上的 AI 线，灰色 AI 线只属于 AI 生成。');
 const payload=/<script id="traqen-data"[^>]*>[\s\S]*?<\/script>/.exec(raw);
 let out=payload?upgrade(raw.slice(0,payload.index))+payload[0]+upgrade(raw.slice(payload.index+payload[0].length)):upgrade(raw);
 return out.replace('<head>','<head><script>'+helper+'</script>');
}
