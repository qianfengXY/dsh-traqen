import {isDeepStrictEqual} from 'node:util';
import {SafeError} from './core.js';
const reject=()=>{throw new SafeError('AI 定点修复修改了范围外功能或字段；原功能树已保留');};
/** Accept a full-tree envelope ONLY when every outside value is exactly unchanged. */
export function extractScopedPatch(repair,response){
 if(!response||typeof response!=='object'||Array.isArray(response))reject();
 if(Object.keys(response).length===1&&response.feature)response={features:[response.feature]};
 if(!Array.isArray(response.features))return response;
 const allowed=new Set(['features','source','schemaVersion','unassigned','generation']);
 if(Object.keys(response).some(k=>!allowed.has(k)))reject();
 const original=repair.data, outside=original.features.filter(f=>!repair.ids.has(f.id));
 const patches=response.features.filter(f=>repair.ids.has(f?.id));
 if(response.features.length>repair.ids.size){
  if(response.features.length!==original.features.length||new Set(response.features.map(f=>f?.id)).size!==original.features.length)reject();
  for(const f of outside)if(!isDeepStrictEqual(response.features.find(v=>v?.id===f.id),f))reject();
 }
 if(patches.length!==repair.ids.size||response.features.some(f=>!repair.ids.has(f?.id)&&!outside.some(v=>v.id===f?.id)))reject();
 const output={features:patches};
 for(const k of ['source','schemaVersion','generation'])if(Object.hasOwn(response,k)&&!isDeepStrictEqual(response[k],original[k])){
  if(k==='generation')reject();
  output[k]=response[k];
 }
 if(response.unassigned!==undefined&&!isDeepStrictEqual(response.unassigned,original.unassigned)){
  if(!response.unassigned||Object.keys(response.unassigned).some(k=>k!=='entries')||!Array.isArray(response.unassigned.entries))reject();
  const outsideEntries=v=>(v?.entries??[]).filter(e=>!repair.entryScope.has(e?.node??e));
  if((response.features.length>repair.ids.size||outsideEntries(response.unassigned).length>0)&&!isDeepStrictEqual(outsideEntries(response.unassigned),outsideEntries(original.unassigned)))throw new SafeError('AI 定点修复未归属入口超出范围；原功能树已保留');
  output.unassigned={entries:response.unassigned.entries.filter(e=>repair.entryScope.has(e?.node??e))};
 }
 return output;
}
export function patchProtocol(kind,request){
 const anchor=request.bindingEvidence?.[0]?.evidence;
 const statement={text:'仅描述当前指定范围内的行为',evidence:anchor?[{type:'code',...anchor}]:[]};
 const bad=request.badFeatures?.[0];
 let example,schema;
 if(kind==='update-feature'){
  example={features:bad?[{...bad,summary:'对该指定功能的有依据更新',statements:[statement]}]:[]};
  schema='{features:[完整替换 badFeatures 中每个指定 ID 的功能对象]}；功能字段仅 id,parent,order,title,summary,bindings,statements；id/parent/order 不变。bindings 中每项为 {node:scopeNodeIds 内 ID,role:"entry"或"method"}。每条 statements 为 {text,evidence:[{type:"code"或"material",file,startLine,endLine}]}，必须非空且引用给定依据。禁止返回 source/schemaVersion/generation/unassigned 或其他功能。';
 }else if(kind==='assign-entry'){
  const module=request.catalog?.find(f=>f.parent&&request.catalog.some(p=>p.id===f.parent&&p.parent==null));
  example={assignTo:request.catalog?.find(f=>f.parent&&request.catalog.some(p=>p.id===f.parent&&p.parent!=null))?.id??'f_00000001'};
  schema='二选一：A {assignTo:已存在的第3层功能ID,title?:字符串,summary?:字符串,statements?:非空陈述数组}；程序添加新入口绑定。B {feature:{id:"f_加8位小写字母数字",parent:现有第2层模块ID,order:整数,title:字符串,summary:字符串,bindings:[{node:entry,role:"entry"}],statements:[{text:字符串,evidence:[{type:"code",file,startLine,endLine}]}]},newModule?:完整第2层模块对象}。newModule 必须在现有业务域下且 bindings=[]。新叶只绑定 entry 一项，不要把前向方法重复放入 bindings；前向方法证据写在非空 statements。';
  if(module)example={feature:{id:'f_new00001',parent:module.id,order:0,title:'新入口对应功能',summary:'依据本入口的有界说明',bindings:[{node:request.entry,role:'entry'}],statements:[statement]}};
 }else if(kind==='review-parents'){schema='{changed:false} 表示全部上级无需修改；或 {reviews:[{id:parents 内 ID,changed:false} 或 {id,changed:true,title,summary,statements?:非空有依据数组}]}。逐模块再业务域；模块无变化时不修改业务域。禁止其他 ID 和完整功能树。';example={changed:false};}
  else if(kind==='delete-feature'){schema='{delete:true}，仅删除 allowedDeleteId';example={delete:true};}
 else if(kind==='review-unmapped-change'){schema='{unchanged:true} 或 {unchanged:false,affectedFeatureIds:[最多16个现有第3层功能ID]}';example={unchanged:true};}
 else{schema='{changed:false} 或 {changed:true,title:字符串,summary:字符串,statements?:非空有依据数组}';example={changed:false};}
 return{responseSchema:schema,minimalExample:example};
}
export function patchRequest(input,system){
 const enriched={...input,...patchProtocol(input.operation,input)};
 return{system:system+'\n必须遵守 responseSchema 与 minimalExample，仅输出指定补丁；示例里的说明文字须替换为真实有依据陈述。',maxTokens:patchOutputBudget(enriched),messages:[{role:'user',content:[{type:'text',text:JSON.stringify(enriched)}]}]};
}
export function patchOutputBudget(request){
 const size=Buffer.byteLength(JSON.stringify(request.badFeatures??request.feature??request.parent??{}));
 return Math.min(32768,Math.max(8192,Math.ceil(size/2)*3+4096));
}
export function failureCategory(error){
 if(error?.failureCode)return error.failureCode;
 const message=String(error?.message??'');
 return /范围外|范围|补丁|依据|核对|结构/.test(message)?'PATCH_CONTRACT':/截断|length|TOKEN_LIMIT/i.test(message)?'OUTPUT_LIMIT':/响应失败/.test(message)?'PROVIDER_FAILURE':'OTHER';
}
