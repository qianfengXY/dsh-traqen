import {tmpdir as releaseTmpdir} from 'node:os';import {realpathSync as releaseRealpath} from 'node:fs';
import test from 'node:test';import assert from 'node:assert/strict';import fs from 'node:fs/promises';import path from 'node:path';
import {assertPrivateFile} from '../private-cache.js';
import {RunJournal,makeRunRecord,topologyDelta,runCounts} from '../run-history.js';import {WorkspaceEngine,git,routeParts} from '../core.js';import {makeHandler} from '../index.js';
const area=path.join(releaseRealpath(releaseTmpdir()),'traqen-history-tests');
async function directory(){await fs.mkdir(area,{recursive:true});return fs.mkdtemp(path.join(area,'case-'));}
const terminal=(id,overrides={})=>({runId:id,state:'ready',startedAt:100,finishedAt:200,usage:{inputTokens:10,outputTokens:2,totalTokens:12},usageCalls:[{kind:'repair:update-feature',state:'complete',usage:{inputTokens:10,outputTokens:2,totalTokens:12}}],progress:{groups:[{id:'update-feature:f1',status:'passed'}]},...overrides});
const record=(id,overrides={})=>makeRunRecord({workspaceId:'a',project:'Fixture',commit:'a'.repeat(40),analysis:terminal(id,overrides),before:{features:3,verified:2,ownPending:1,descendantPending:0},after:{features:3,verified:3,ownPending:0,descendantPending:0}});
test('T87 new history uses actual unassigned counts; legacy unknown is not newEntryCount or zero',async()=>{
 const legacy={analysis:{newEntryCount:0}},current={analysis:{newEntryCount:0,unassignedEntryCount:1}};
 assert.equal(runCounts(legacy).unassignedEntries,null);assert.equal(runCounts({analysis:{newEntryCount:8}}).unassignedEntries,null);assert.equal(runCounts(current).unassignedEntries,1);assert.equal(runCounts({analysis:{newEntryCount:8,unassignedEntryCount:0}}).unassignedEntries,0);
 const dir=await directory(),journal=new RunJournal(dir,'a'),old=record('legacy-zero');old.after.unassignedEntries=0;journal.append(old);
 const next=makeRunRecord({workspaceId:'a',project:'Fixture',analysis:terminal('canonical'),before:runCounts(legacy),after:runCounts(current)});journal.append(next);
 assert.deepEqual(journal.read().runs[0],JSON.parse(JSON.stringify(old)));assert.equal(journal.read().runs[1].before.unassignedEntries,null);assert.equal(journal.read().runs[1].after.unassignedEntries,1);
});
test('T76 only terminal outcomes append; complete/partial/failed/cancelled and metadata allowlist',async()=>{
 const dir=await directory(),j=new RunJournal(dir,'a');assert.equal(makeRunRecord({analysis:{runId:'running',state:'running',startedAt:1}}),null);assert.equal(j.append(null),false);await assert.rejects(fs.access(path.join(dir,'runs.json')));
 const variants=[['success',{}],['partial',{state:'failed',progress:{groups:[{id:'update-feature:f1',status:'passed'},{id:'assign-entry:e1',status:'failed'}]}}],['failed',{state:'failed',progress:{groups:[{id:'update-feature:f1',status:'failed'}]},usageCalls:[{kind:'repair',state:'failed',usage:{inputTokens:10,outputTokens:2,totalTokens:12}}]}],['cancelled',{state:'cancelled'}]];
 for(const [outcome,more]of variants){const r=record(outcome,{...more,request:{SECRET_MARKER:'not-allowed'},response:'MODEL_RAW_MARKER',error:{message:'password=NOT_A_REAL_PASSWORD MODEL_RAW_MARKER'}});assert.equal(r.outcome,outcome);assert.equal(j.append(r),true);assert.equal(j.append(r),false);}
 const raw=await fs.readFile(j.file,'utf8');assert.doesNotMatch(raw,/MODEL_RAW_MARKER|SECRET_MARKER|NOT_A_REAL_PASSWORD/);assert.equal(assertPrivateFile(j.file),true);assert.equal(new RunJournal(dir,'a').read().runs.length,4);assert.equal(j.read().runs[0].featureChanges.updated.success,1);
});
test('T76 latest 200 survive restart; workspace isolation and tamper/link guards',async()=>{
 const dir=await directory(),j=new RunJournal(dir,'a');for(let i=0;i<205;i++)j.append(record('run-'+i));const rows=new RunJournal(dir,'a').read().runs;assert.equal(rows.length,200);assert.equal(rows[0].runId,'run-5');assert.equal(rows.at(-1).runId,'run-204');assert.throws(()=>new RunJournal(dir,'b').read());
 const linked=await directory();await fs.symlink(j.file,path.join(linked,'runs.json'));assert.throws(()=>new RunJournal(linked,'a').read());const broken=await directory();await fs.writeFile(path.join(broken,'runs.json'),'{bad');assert.throws(()=>new RunJournal(broken,'a').append(record('x')));assert.equal(await fs.readFile(path.join(broken,'runs.json'),'utf8'),'{bad');
});
test('T76 topology is an actual multiset delta, not a net change',()=>{
 const before={nodes:new Map([['old',1],['same',1]]),edges:new Map([['old',2]])},after={nodes:new Map([['new',1],['same',1]]),edges:new Map([['new',2]])};assert.deepEqual(topologyDelta(before,after),{nodesAdded:1,nodesRemoved:1,edgesAdded:2,edgesRemoved:2,deltaIsNet:false});assert.equal(topologyDelta(null,after).nodesAdded,null);
});
async function engineFixture(build){
 const dir=await directory(),repo=path.join(dir,'repo');await fs.mkdir(path.join(repo,'src/main/java'),{recursive:true});await fs.writeFile(path.join(repo,'pom.xml'),'<project/>');await fs.writeFile(path.join(repo,'src/main/java/A.java'),'class A {}');await git(repo,'init','-q');await git(repo,'config','user.name','T76 fixture');await git(repo,'config','user.email','fixture@localhost');await git(repo,'add','.');await git(repo,'-c','core.hooksPath=/dev/null','commit','-qm','fixture');
 const workspace={id:'a',title:'Mock project',path:repo},engine=new WorkspaceEngine({cacheRoot:path.join(dir,'cache'),build});await engine.init();const state=await engine.ensure(workspace);return{engine,state,workspace,dir};
}
const settle=async state=>{while(state.running)await new Promise(r=>setTimeout(r,2));};
test('T76 engine persists after success/failure/cancel, not start; reload never analyzes',async()=>{
 let release,mode='success',built=0;
 const f=await engineFixture(async({cache,signal})=>{built++;if(mode==='waiting')await new Promise((r,j)=>{release=r;signal.addEventListener('abort',()=>j(Error('cancelled')),{once:true});});if(mode==='failed')throw Error('MODEL_RAW_MARKER');return{buildId:'build-fixture',graphPath:path.join(cache,'view.html'),nodes:2,edges:1};});
 try{f.engine.start(f.state);assert.equal(f.engine.getRuns(f.state).runs.length,0);await settle(f.state);assert.equal(f.engine.getRuns(f.state).runs[0].outcome,'success');mode='failed';f.engine.start(f.state);await settle(f.state);assert.equal(f.engine.getRuns(f.state).runs[1].outcome,'failed');mode='waiting';f.engine.start(f.state);while(!release)await new Promise(r=>setTimeout(r,1));f.engine.cancel(f.state);await settle(f.state);assert.equal(f.engine.getRuns(f.state).runs[2].outcome,'cancelled');const n=built;const restored=new WorkspaceEngine({cacheRoot:path.join(f.dir,'cache'),build:()=>{throw Error('must not run')}});const state=await restored.prepare(f.workspace);assert.equal(restored.getRuns(state).runs.length,3);assert.equal(built,n);restored.dispose();}finally{f.engine.dispose();}
});
test('T76 runs endpoint owner-admitted and read-only; never calls build',async()=>{
 assert.ok(routeParts('/yuanwei/v1/a/runs.json'));assert.equal(routeParts('/yuanwei/v1/a/runs.json?update=1'),null);
 let touched=0;const engine={ensure:async()=>({workspaceId:'a'}),getRuns:()=>{touched++;return{version:1,runs:[]}}},ctx={connection:{admit:()=>({peer:{principal:{kind:'owner'}}})},workspaceRegistry:{get:()=>({id:'a'})}};
 const handler=makeHandler(ctx,engine),response=()=>({status:0,writeHead(s){this.status=s},end(body){this.body=body}});
 let r=response();await handler({url:'/yuanwei/v1/a/runs.json',method:'GET'},r);assert.equal(r.status,200);assert.equal(touched,1);r=response();await handler({url:'/yuanwei/v1/a/runs.json',method:'POST'},r);assert.equal(r.status,405);assert.equal(touched,1);
 ctx.connection.admit=()=>({rejection:401});r=response();await handler({url:'/yuanwei/v1/a/runs.json',method:'GET'},r);assert.equal(r.status,401);assert.equal(touched,1);
});

test('T76 all 300 groups/calls survive; unknown failed usage is not a fabricated zero',async()=>{
 const groups=Array.from({length:300},(_,i)=>({id:'update-feature:f'+i,status:i===299?'failed':'passed'}));
 const calls=Array.from({length:300},()=>({kind:'repair:update-feature',state:'failed',usage:{inputTokens:null,outputTokens:null,totalTokens:null}}));
 const r=record('many',{state:'failed',progress:{groups},usageCalls:calls});assert.equal(r.outcome,'partial');assert.equal(r.groups.length,300);assert.equal(r.calls.length,300);assert.equal(r.model.calls,300);assert.equal(r.model.failedTokens,null);
 const dir=await directory(),journal=new RunJournal(dir,'a');assert.equal(journal.append(r),true);assert.equal(journal.read().runs[0].calls.length,300);assert.throws(()=>journal.append({...r,runId:'other',workspaceId:'b'}));
 const failed=record('bad-ready',{state:'ready',usageCalls:[],progress:{groups:[{id:'x',status:'failed'}]}});assert.equal(failed.outcome,'failed');
});

test('T78 call duration persists per attempt including failure/cancel; legacy unknown remains null',()=>{
 const r=record('timing',{usageCalls:[{kind:'draft',state:'complete',startedAt:1000,finishedAt:1123},{kind:'repair',state:'failed',durationMs:77},{kind:'draft',state:'cancelled',elapsedMs:25},{kind:'legacy',state:'failed'}]});assert.deepEqual(r.calls.map(c=>c.durationMs),[123,77,25,null]);assert.doesNotMatch(JSON.stringify(r),/messages|response|systemPrompt/);
});

test('T78 new run persists the last published scale while parse counters are empty',async()=>{
 let release;const f=await engineFixture(async()=>{await new Promise(r=>release=r);throw Error('fixture end');});try{f.state.analysis.progress={scale:{javaFiles:772,classes:623,methods:2904}};f.engine.start(f.state);const publicState=f.engine.status(f.state);assert.equal(publicState.analysis.publishedScale.javaFiles,772);assert.equal(publicState.analysis.progress.scale?.javaFiles??null,null);assert.equal(f.state.progressJournal.restore().publishedScale.javaFiles,772);while(!release)await new Promise(r=>setTimeout(r,1));release();await settle(f.state);}finally{f.engine.dispose();}
});
