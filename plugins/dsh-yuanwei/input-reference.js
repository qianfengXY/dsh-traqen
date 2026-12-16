import { sameOpen } from './open-identity.js';
import fs from 'node:fs/promises';
import {constants} from 'node:fs';
import path from 'node:path';
import {createHash} from 'node:crypto';

const fail=()=>{throw Error('Owned input rejected');};
const stamp=s=>[s.dev,s.ino,s.mode,s.nlink,s.size,s.mtimeMs,s.ctimeMs,s.uid].join(':');
// Resolve aliases only above the cache boundary. Caller owns the private cache lock.
export async function readOwnedJson(file,cacheRoot,limit){
 if(!Number.isSafeInteger(limit)||limit<0||limit>256*1024*1024)fail();
 const boundary=path.resolve(cacheRoot),b=await fs.lstat(boundary);
 if(b.isSymbolicLink()||!b.isDirectory()||(process.getuid&&b.uid!==process.getuid()))fail();
 const real=await fs.realpath(boundary),target=path.resolve(file);
 let relative=path.relative(boundary,target);
 if(relative.startsWith('..')||path.isAbsolute(relative))relative=path.relative(real,target);
 if(!relative||relative.startsWith('..')||path.isAbsolute(relative))fail();
 const chain=[[boundary,b]];let current=real;
 for(const part of relative.split(path.sep)){current=path.join(current,part);const s=await fs.lstat(current);if(s.isSymbolicLink()||(process.getuid&&s.uid!==process.getuid()))fail();chain.push([current,s]);}
 const before=chain.at(-1)[1];if(!before.isFile()||before.nlink!==1||before.size>limit)fail();
 for(const [,s]of chain.slice(0,-1))if(!s.isDirectory())fail();
 const handle=await fs.open(current,constants.O_RDONLY|(constants.O_NOFOLLOW??0)|(constants.O_NONBLOCK??0));
 try{
  const opened=await handle.stat();
  if(!sameOpen(before,opened))fail();
  const hash=createHash('sha256'),chunks=[],decoder=new TextDecoder('utf-8',{fatal:true});let total=0;
  for await(const chunk of handle.createReadStream({autoClose:false,highWaterMark:65536})){total+=chunk.length;if(total>limit)fail();hash.update(chunk);chunks.push(decoder.decode(chunk,{stream:true}));}
  chunks.push(decoder.decode());
  if(stamp(await handle.stat())!==stamp(opened))fail();
  for(const [p,s]of chain){const after=await fs.lstat(p);if(after.isSymbolicLink()||after.dev!==s.dev||after.ino!==s.ino||after.mode!==s.mode)fail();}
  if(stamp(await fs.lstat(current))!==stamp(before))fail();
  return {value:JSON.parse(chunks.join('')),sha256:hash.digest('hex')};
 }finally{await handle.close();}
}
const HIDDEN='插件版暂不展示';
const pick=(row,keys)=>Object.fromEntries(keys.split(' ').filter(k=>Object.hasOwn(row,k)).map(k=>[k,row[k]]));
const evidence=r=>pick(r,'file startLine endLine');
function locations(r,out){for(const k of ['evidence','declaredIn'])if(k in r)out[k]=evidence(r[k]);for(const k of ['declarations','definedIn','evidences'])if(k in r)out[k]=r[k].map(evidence);return out;}
function operation(r){const out=locations(r,pick(r,'verb operation table entity conditionsComplete style'));for(const k of ['conditions','set','orderBy'])if(k in r)out[k]=r[k].map(v=>({...pick(v,'column field op optional entity direction'),...('param'in v?{param:HIDDEN}:{})}));for(const k of ['sql','limit'])if(k in r)out[k]=HIDDEN;if('sqlSource'in r)out.sqlSource=locations(r.sqlSource,pick(r.sqlSource,'kind'));if('unresolved'in r)out.unresolved=r.unresolved.length?[HIDDEN]:[];return out;}
// Exact transport allowlist counterpart of viewer.plugin_privacy._transport_index.
export function privacyIndex(index){
 const source={...pick(index.source,'commit scanRoots sourceRoots testRoots configFiles'),repo:'本地仓库'};
 if('lombokConfigs'in index.source)source.lombokConfigs=index.source.lombokConfigs.map(v=>pick(v,'file sha256'));
 const remap=new Map();index.nodes.forEach((n,i)=>{if(n.kind==='entrypoint'&&n.protocol==='http'&&!n.pathResolved)remap.set(n.id,`http:${n.httpMethod??'UNRESOLVED'} ?{hidden-${i}}`);});
 const nodes=index.nodes.map(n=>{const o=locations(n,pick(n,'id kind protocol httpMethod path pathResolved declaredPath pathOrigin certainty className beanName symbolKind methodName paramTypes paramTypesResolved diagnosticOnly sourceSet name valid key dynamic hasDefault owner declared provider adapter'));o.id=remap.get(n.id)??n.id;if(n.kind==='config'&&(typeof n.key!=='string'||/[\r\n]/.test(n.key)||!/^[A-Za-z0-9_][A-Za-z0-9_.\-]*(?:\[[0-9]+\][A-Za-z0-9_.\-]*)*$/.test(n.key)))fail();if(remap.has(n.id)){o.path=HIDDEN;if('declaredPath'in o)o.declaredPath=HIDDEN;}if(n.protocol==='job')Object.assign(o,{schedule:null,scheduleExplanation:HIDDEN});if('description'in n)o.description=HIDDEN;if('basis'in n)o.basis=n.basis.map(v=>({...evidence(v),snippet:HIDDEN}));if('dataOperation'in n)o.dataOperation=operation(n.dataOperation);if('unresolvedCalls'in n)o.unresolvedCalls=n.unresolvedCalls.map(v=>({...locations(v,pick(v,'category filled edgeIds')),expression:HIDDEN,reason:HIDDEN}));return o;});
 const edges=index.edges.map(e=>{const o=locations(e,pick(e,'from to kind origin certainty mocked async trigger rule operation operations resolution candidates'));o.from=remap.get(o.from)??o.from;o.to=remap.get(o.to)??o.to;return o;});
 const diagnostics=index.diagnostics.map(d=>{const o=locations(d,pick(d,'code category sourceMethod filled edgeIds'));o.message=HIDDEN;for(const k of ['expression','reason'])if(k in d)o[k]=HIDDEN;return o;});
 return {schemaVersion:index.schemaVersion,source,analyzer:pick(index.analyzer,'name version'),nodes,edges,diagnostics};
}
// Python sorts Unicode code points, not JavaScript's UTF-16 code units.
function codePointOrder(a,b){const x=Array.from(a),y=Array.from(b);for(let i=0;i<Math.min(x.length,y.length);i++){const d=x[i].codePointAt(0)-y[i].codePointAt(0);if(d)return d;}return x.length-y.length;}
// Hash Python's sorted compact UTF-8 JSON incrementally, without a second full string.
// Model-input-only contract: safe integers. Python rejects float lexemes before
// publication; JS cannot distinguish JSON 1.0 from 1 after JSON.parse.
export function inputDigest(input){const h=createHash('sha256');function visit(v){if(typeof v==='number'&&!Number.isSafeInteger(v))fail();if(v===null||typeof v!=='object'){h.update(JSON.stringify(v));return;}const array=Array.isArray(v);h.update(array?'[':'{');let first=true;for(const k of array?v.keys():Object.keys(v).sort(codePointOrder)){if(!first)h.update(',');first=false;if(!array){h.update(JSON.stringify(k));h.update(':');}visit(v[k]);}h.update(array?']':'}');}visit(Object.fromEntries(Object.entries(input).filter(([k])=>k!=='inputDigest')));h.update('\n');return h.digest('hex');}
export async function readInputIndex(inputs,{directory,cacheRoot,sourceCommit}){
 if(!/^[a-f0-9]{40}$/.test(sourceCommit)||inputs.sourceCommit!==sourceCommit||inputDigest(inputs)!==inputs.inputDigest)fail();
 const ref=inputs.indexRef;
 if(inputs.schemaVersion!=='0.2'||Object.hasOwn(inputs,'index')||!ref||Object.keys(ref).sort().join(',')!=='file,kind,sha256,sourceCommit,version'||ref.version!==1||ref.kind!=='owned-raw-index'||ref.file!=='index.json'||ref.sourceCommit!==sourceCommit||! /^[a-f0-9]{64}$/.test(ref.sha256))fail();
 const {value,sha256}=await readOwnedJson(path.join(directory,'index.json'),cacheRoot,256*1024*1024);
 if(sha256!==ref.sha256||value.source?.commit!==sourceCommit)fail();return privacyIndex(value);
}
