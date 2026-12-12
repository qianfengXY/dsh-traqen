import test from 'node:test';
import assert from 'node:assert/strict';
import * as fs from 'node:fs/promises';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {git,runPython,parseGraph,validateRoot,committedProjectFiles,analyzerBudget,WorkspaceEngine} from '../core.js';

const PACKAGE=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'..');
const BASE=path.join(await fs.realpath((await import('node:os')).tmpdir()),'traqen-project-roots-tests');
async function fixture(files){
 await fs.mkdir(BASE,{recursive:true});const repo=await fs.mkdtemp(path.join(BASE,'case-'));
 await git(repo,'init','-q');await git(repo,'config','user.name','Fixture');await git(repo,'config','user.email','fixture@localhost');
 for(const [name,text] of Object.entries(files)){const file=path.join(repo,name);await fs.mkdir(path.dirname(file),{recursive:true});await fs.writeFile(file,text);}
 await git(repo,'add','.');await git(repo,'commit','-qm','initial');return repo;
}
const JAVA='class Example { void work(){} }';
const BACKEND={'backend/pom.xml':'<project/>','backend/src/main/java/Example.java':JAVA,'frontend/package.json':'{}','frontend/src/main/java/Unrelated.java':'class Unrelated {}'};

test('T84 a unique shallow committed backend is selected without running build files',async()=>{
 const repo=await fixture(BACKEND),info=await validateRoot(repo);
 assert.equal(info.root,path.join(repo,'backend'));assert.equal(info.gitRoot,repo);assert.equal(info.projectSubdir,'backend');
 assert.equal((await validateRoot(info.root)).head,info.head);
 const files=await committedProjectFiles(info.root,info.head);
 assert.deepEqual(files.names.filter(n=>n.endsWith('.java')),['backend/src/main/java/Example.java']);
});
test('T84 a root pom keeps the entire multi-module project and root HEAD watchers',async()=>{
 const repo=await fixture({'pom.xml':'<project/>',...BACKEND}),info=await validateRoot(repo);
 assert.equal(info.root,repo);assert.equal(info.projectSubdir,'');
 assert.equal(info.common,path.join(repo,'.git'));
});
test('T84 multiple shallow Java roots require an explicit choice and do not start tasks',async()=>{
 const repo=await fixture({...BACKEND,'second/pom.xml':'<project/>','second/src/main/java/Other.java':'class Other {}'});
 await assert.rejects(validateRoot(repo),error=>error.projectCandidates?.length===2 && error.projectCandidates.every(c=>path.isAbsolute(c.root)));
 const cache=await fs.mkdtemp(path.join(BASE,'cache-'));let builds=0;
 const engine=new WorkspaceEngine({cacheRoot:cache,build:async()=>{builds++;throw Error('must not run');}});
 try{
  const workspace={id:'multiple',title:'Synthetic',path:repo};
  const state=await engine.prepare(workspace);assert.equal(state.state,'unbound');assert.equal(state.projectCandidates.length,2);assert.equal(builds,0);
  assert.equal((await validateRoot(path.join(repo,'second'))).projectSubdir,'second');
 }finally{engine.dispose();}
});
test('T84 an uncommitted build marker and arbitrary Java source folders are not roots',async()=>{
 const repo=await fixture({'src/main/java/Example.java':JAVA});await fs.writeFile(path.join(repo,'pom.xml'),'<project/>');
 await assert.rejects(validateRoot(repo),/已提交/);
 const valid=await fixture(BACKEND);await assert.rejects(validateRoot(path.join(valid,'backend/src')),/构建文件/);
});
test('T84 scoped Java-only snapshots keep Git-relative anchors and exclude sibling projects',async()=>{
 const repo=await fixture(BACKEND),info=await validateRoot(repo),parent=await fs.mkdtemp(path.join(BASE,'snapshot-')),out=path.join(parent,'snapshot');
 await runPython([path.join(PACKAGE,'snapshot.py'),'--repo',info.root,'--commit',info.head,'--out',out]);
 assert.match(await fs.readFile(path.join(out,'backend/src/main/java/Example.java'),'utf8'),/class Example/);
 await assert.rejects(fs.access(path.join(out,'frontend')));await assert.rejects(fs.access(path.join(out,'backend/pom.xml')));
 const proof=JSON.parse(await fs.readFile(path.join(parent,'snapshot-source.json'),'utf8'));
 assert.equal(proof.root,info.root);assert.equal(proof.gitRoot,repo);assert.equal(proof.projectSubdir,'backend');
 const engine=new WorkspaceEngine({cacheRoot:path.join(parent,'cache'),build:async()=>{throw Error('forbidden');}});
 try{const state=await engine.prepare({id:'scope',title:'Synthetic',path:repo});assert.equal(engine.status(state).gitRoot,repo);assert.equal(engine.status(state).projectSubdir,'backend');assert.equal(state.analysis.state,'idle');}finally{engine.dispose();}
});
test('T84 both root layouts parse and the experimental engine remains scoped to the selected project',{timeout:120000},async()=>{
 for(const rootPom of [false,true]){
  const repo=await fixture({...BACKEND,...(rootPom?{'pom.xml':'<project/>'}:{})}),info=await validateRoot(repo);
  for(const experimentalEngine of rootPom?[false]:[false,true]){
   const cache=await fs.mkdtemp(path.join(BASE,'parse-'));
   const result=await parseGraph({root:info.root,cache,commit:info.head,experimentalEngine});
   const folder=path.join(cache,result.buildId),index=JSON.parse(await fs.readFile(path.join(folder,'index.json'),'utf8'));
   assert.ok(index.nodes.some(n=>n.id.includes('Example#work')));
   assert.equal(result.computation.gitRoot,repo);assert.equal(result.computation.projectSubdir,rootPom?'':'backend');
   assert.equal(result.computation.javaFiles,rootPom?2:1);
   const proof=JSON.parse(await fs.readFile(path.join(folder,'snapshot-source.json'),'utf8'));assert.equal(proof.root,info.root);
   if(!rootPom)await assert.rejects(fs.access(path.join(folder,'snapshot/frontend')));
  }
 }
});
test('T84 feature verification and document inputs cannot read a sibling project',async()=>{
 const repo=await fixture({...BACKEND,'backend/README.md':'Selected project.','frontend/README.md':'Other project.','README.md':'Repository overview.'}),info=await validateRoot(repo);
 const program=`import sys,json\nsys.path.insert(0,sys.argv[1])\nimport ai_bridge\nai_bridge.runtime()\nsource=ai_bridge.strict_source()(sys.argv[2],sys.argv[3])\nblocked=False\ntry:source.read('frontend/README.md')\nexcept ValueError:blocked=True\nprint(json.dumps({'names':list(source.tree),'blocked':blocked,'own':source.read('backend/README.md')}))`;
 const result=JSON.parse((await runPython(['-B','-c',program,PACKAGE,info.root,info.head])).toString());
 assert.ok(result.names.every(name=>name.startsWith('backend/')));assert.equal(result.blocked,true);assert.equal(result.own,'Selected project.');
});
test('T84 Git tree budgets ignore uncommitted Java files and have a bounded large-project timeout',async()=>{
 assert.equal(analyzerBudget(1).timeoutMs,180000);assert.ok(analyzerBudget(772).timeoutMs>180000);assert.equal(analyzerBudget(100000).timeoutMs,3600000);assert.equal(analyzerBudget(7819).timeoutMs,3600000);
 const repo=await fixture(BACKEND),info=await validateRoot(repo);await fs.writeFile(path.join(info.root,'src/main/java/Dirty.java'),'class Dirty {}');
 assert.equal((await committedProjectFiles(info.root,info.head)).names.filter(n=>n.endsWith('.java')).length,1);
});
