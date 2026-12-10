import test from 'node:test';
import assert from 'node:assert/strict';
import vm from 'node:vm';
import fs from 'node:fs/promises';
import {projectBoundaryWarnings,cleanProjectWarnings} from '../project-boundaries.js';
import {makeRunRecord} from '../run-history.js';
const source=await fs.readFile(new URL('../../../viewer/analysis_progress.js',import.meta.url),'utf8'),box={};vm.runInNewContext(source,box);
const h=(type,props,...children)=>({type,props:props??{},children:children.flat(Infinity).filter(v=>v!=null&&v!==false&&v!==true)});
const text=v=>typeof v==='object'?v.children.map(text).join(''):String(v);
const nodes=v=>typeof v==='object'?[v,...v.children.flatMap(nodes)]:[];
test('T87 project warnings accept fixed codes only, never source SQL or raw messages',()=>{
 const index={diagnostics:[{code:'XML_SQL_NOT_PARSED',message:'SYNTHETIC_PRIVATE_SQL'},{code:'XML_SQL_NOT_PARSED'},{code:'CONTROLLER_PARENT_UNRESOLVED'},{code:'UNKNOWN',message:'SYNTHETIC_PRIVATE_SQL'}]};
 const before=JSON.stringify(index),rows=projectBoundaryWarnings(index);
 assert.equal(rows.length,2);assert.equal(rows.find(x=>x.code==='XML_SQL_NOT_PARSED').count,2);
 assert.match(JSON.stringify(rows),/SQL 暂不解析，表关系缺失/);assert.doesNotMatch(JSON.stringify(rows),/SYNTHETIC_PRIVATE_SQL|UNKNOWN/);assert.equal(JSON.stringify(index),before);
 assert.equal(cleanProjectWarnings(undefined),null);assert.deepEqual(projectBoundaryWarnings({diagnostics:[]}),[]);
 assert.deepEqual(cleanProjectWarnings([{code:'XML_SQL_NOT_PARSED',count:-1}]),[]);
});
test('T87 overview, current, new run detail and persisted history expose same limitation',()=>{
 const warnings=projectBoundaryWarnings({diagnostics:[{code:'XML_SQL_NOT_PARSED'}]});
 const analysis={state:'ready',runId:'synthetic',startedAt:1,finishedAt:2,projectWarnings:warnings,progress:{},newEntryCount:0,unassignedEntryCount:1};
 const run=makeRunRecord({workspaceId:'test',project:'fixture',analysis,commit:'a'.repeat(40)});
 assert.deepEqual(run.projectWarnings,warnings);assert.equal(makeRunRecord({workspaceId:'test',analysis:{...analysis,projectWarnings:undefined}}).projectWarnings,null);
 const tree=box.TraqenAnalysisProgress.render(h,{status:{analysis},runs:[run]});
 for(const id of ['overview','current','result']) {
  const pane=nodes(tree).find(n=>n.props.id==='ap-'+id);assert.match(text(pane),/SQL 暂不解析，表关系缺失/);
  assert.equal(nodes(pane).filter(n=>n.props['data-project-boundaries']).length,1);
 }
 assert.match(text(tree),/未归类入口 1/);assert.equal(analysis.newEntryCount,0);
});
