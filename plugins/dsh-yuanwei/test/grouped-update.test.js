import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import {updateBatches,updateGroups} from '../feature-updates.js';
import {mergeRepair} from '../ai-features.js';
function fixture(count=130){
 const features=[],nodes=[],edges=[],bindingEvidence=[];
 for(let i=0;i<count;i++){const id='f_'+i.toString(36).padStart(8,'0'),entry='entry-'+i,method='method-'+i,evidence={file:'src/main/java/A.java',startLine:i*4+1,endLine:i*4+3};features.push({id,parent:null,title:'Feature '+i,summary:'x'.repeat(600),bindings:[{node:entry,role:'entry'}],statements:[{text:'declared behavior',evidence:[{type:'code',...evidence}]}]});nodes.push({id:entry,kind:'entrypoint',declaredIn:evidence},{id:method,kind:'symbol',evidence});edges.push({from:entry,to:method,kind:'handled_by'});bindingEvidence.push({node:entry,evidence},{node:method,evidence});}
 const data={schemaVersion:'0.1',source:{indexCommit:'a'.repeat(40),analyzer:'fixture',draftedBy:'ai',materials:[]},features,unassigned:{entries:[]}};
 return{data,input:{sourceCommit:'a'.repeat(40),index:{analyzer:{version:'fixture'},nodes,edges},bindingEvidence,documents:{}}};
}
test('affected feature updates split deterministically within existing strict per-request budgets',()=>{const{data,input}=fixture();const ids=data.features.map(f=>f.id);const a=updateBatches(data,input,ids),b=updateBatches(data,input,[...ids].reverse());assert.ok(a.length>1);assert.deepEqual(a,b);assert.deepEqual(a.flat(),ids);});
test('canceling grouped updates retains only verified batch caches and resumes without re-calling them',async t=>{
 const cache=await fs.realpath(await fs.mkdtemp(path.join(os.tmpdir(),'t66-updates-')));assert.ok(path.isAbsolute(cache)&&path.basename(cache).startsWith('t66-updates-'));t.after(()=>fs.rm(cache,{recursive:true,force:true}));const build=path.join(cache,'build-fixture');await fs.mkdir(build);
 const{data,input}=fixture(),ids=data.features.slice(0,-1).map(f=>f.id),batches=updateBatches(data,input,ids),state={workspaceId:'fixture'},result={buildId:'build-fixture'},prepared={context:{build,commit:'a'.repeat(40),root:cache},inputs:{modelInput:input,inputDigest:'fixed'},chosen:{provider:'fake',model:'fake'}};
 await fs.writeFile(path.join(build,'feature-impact.json'),JSON.stringify({pendingFeatureIds:ids}));
 let calls=0,checks=0;const service={cacheRoot:cache,groupCacheRoot:path.join(cache,'groups'),records:new Map(),now:()=>Date.now(),disposed:false,
  async draft(_s,_r,_m,{repair,onUsage}){calls++;onUsage?.({inputTokens:2,outputTokens:3,totalTokens:5},[{state:"complete",usage:{inputTokens:2,outputTokens:3,totalTokens:5}}]);const fixed=mergeRepair(repair,{features:repair.data.features.filter(f=>repair.ids.has(f.id)).map(f=>({...f,title:f.title+' updated'}))});await fs.writeFile(path.join(build,'ai-features.json'),JSON.stringify(fixed));return{buildId:result.buildId};},
  async groupBridge(command){assert.equal(command,'verify-tree');checks++;return{ok:true};}};
 const controller=new AbortController();await assert.rejects(()=>updateGroups(service,state,result,prepared,data,ids,{signal:controller.signal,current:()=>true,onProgress:p=>{if(p.completed===1)controller.abort();}}),/取消/);assert.equal(calls,1);assert.equal(checks,1);
 let lastProgress;await updateGroups(service,state,result,prepared,data,ids,{current:()=>true,onProgress:p=>lastProgress=p});assert.equal(calls,batches.length);assert.equal(lastProgress.usage.totalTokens,5*(batches.length-1));assert.equal(lastProgress.callsCompleted,batches.length-1);
 const before=calls;await updateGroups(service,state,result,prepared,data,ids,{current:()=>true});assert.equal(calls,before);
 const final=JSON.parse(await fs.readFile(path.join(build,'ai-features.json'),'utf8'));assert.deepEqual(final.features.at(-1),data.features.at(-1));assert.equal(final.features[0].title,data.features[0].title+' updated');
});


test('T70 failed partial publication keeps that group pending and cached retry never repays',async t=>{
 const cache=await fs.realpath(await fs.mkdtemp(path.join(os.tmpdir(),'t70-updates-')));assert.ok(path.isAbsolute(cache)&&path.basename(cache).startsWith('t70-updates-'));t.after(()=>fs.rm(cache,{recursive:true,force:true}));const build=path.join(cache,'build-fixture');await fs.mkdir(build);const {data,input}=fixture(2),ids=[data.features[0].id],state={workspaceId:'fixture'},result={buildId:'build-fixture'},prepared={context:{build,commit:'a'.repeat(40),root:cache},inputs:{modelInput:input,inputDigest:'fixed'},chosen:{provider:'fake',model:'fake'}};await fs.writeFile(path.join(build,'feature-impact.json'),JSON.stringify({pendingFeatureIds:ids}));let calls=0,latest;
 const service={cacheRoot:cache,groupCacheRoot:path.join(cache,'groups'),records:new Map(),now:()=>Date.now(),async draft(_s,_r,_m,{repair}){calls++;const fixed=mergeRepair(repair,{features:repair.data.features.filter(f=>repair.ids.has(f.id)).map(f=>({...f,title:f.title+' updated'}))});await fs.writeFile(path.join(build,'ai-features.json'),JSON.stringify(fixed));},async groupBridge(){return{ok:true};}};
 const first=await updateGroups(service,state,result,prepared,data,ids,{current:()=>true,onProgress:p=>latest=p,onPartial:async()=>{throw Error('fixture partial renderer failed');}});assert.equal(first.partialUpdate,true);assert.equal(first.updatedAny,false);assert.equal(latest.groups[0].status,'failed');assert.deepEqual(JSON.parse(await fs.readFile(path.join(build,'feature-impact.json'),'utf8')).pendingFeatureIds,ids);assert.deepEqual(JSON.parse(await fs.readFile(path.join(build,'ai-features.json'),'utf8')).features,data.features);
 const second=await updateGroups(service,state,result,prepared,data,ids,{current:()=>true,onProgress:p=>latest=p});assert.equal(calls,1);assert.equal(second.partialUpdate,false);assert.equal(latest.groups[0].status,'cached');assert.equal(latest.callsEstimated,0);assert.deepEqual(JSON.parse(await fs.readFile(path.join(build,'feature-impact.json'),'utf8')).pendingFeatureIds,[]);
});
