import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';

// Execute the production function with an injected byte stream, without a repo,
// child process or new production module/package entry.
const core=fs.readFileSync(new URL('../core.js',import.meta.url),'utf8');
const source=core.slice(core.indexOf('export async function committedProjectFiles('),core.indexOf('// Heap cap is not an RSS cap:')).replace('export ','');
const header='100644 blob '+'a'.repeat(40)+'\t';
const record=name=>Buffer.from(header+name+'\0');
class SafeError extends Error {}
async function listing(chunks,{limit=2_000_000}={}){
 assert.match(source,/MAX_NAMES=2_000_000/);
 // Lower only the admission constant for its boundary test, never allocate 2M names.
 const body=source.replace('MAX_NAMES=2_000_000',`MAX_NAMES=${limit}`);
 const run=async(command,args,options)=>{
  assert.equal(command,'git');assert.ok(args.includes('ls-tree'));
  assert.equal(options.limit,4*1024**3);assert.equal(options.timeout,600000);
  for(const chunk of chunks)options.onChunk(chunk);
 };
 const fn=new Function('fs','git','path','SHA','SafeError','run','gitReadOptions','TextDecoder','Buffer',body+';return committedProjectFiles;')(
  {realpath:async value=>value},async()=>'/repo',path,/^[a-f0-9]{40}$/,SafeError,run,()=>[],TextDecoder,Buffer);
 return fn('/repo/project','a'.repeat(40));
}

test('UTF-8 codepoints split across every byte survive strict record decoding',async()=>{
 const name='project/src/main/java/中文😀.java',bytes=record(name);
 const result=await listing((function*(){for(let i=0;i<bytes.length;i++)yield bytes.subarray(i,i+1);})());
 assert.deepEqual(result.names,[name]);assert.equal(result.gitRoot,'/repo');assert.equal(result.projectSubdir,'project');
});

test('stream exceeds old 16MiB total without retaining unselected names or a giant buffer',async()=>{
 const chunk=Buffer.concat(Array.from({length:128},()=>record('other/'+('x'.repeat(100)))));let total=0;
 assert.ok(chunk.length<64*1024);
 const result=await listing((function*(){while(total<=17*1024*1024){total+=chunk.length;yield chunk;}yield record('project/src/main/java/A.java');})());
 assert.ok(total>16*1024*1024);assert.deepEqual(result.names,['project/src/main/java/A.java']);
});

test('record and unterminated pending are byte bounded at 64KiB',async()=>{
 const exact=Buffer.from(header+'project/'+'x'.repeat(65536-header.length-8));
 assert.equal(exact.length,65536);
 assert.equal((await listing([exact,Buffer.from([0])])).names.length,1);
 await assert.rejects(()=>listing([exact,Buffer.from('x\0')]),/记录超过限制/);
 await assert.rejects(()=>listing([exact,Buffer.from('x')]),/记录超过限制/);
 await assert.rejects(()=>listing([record('project/'+'x'.repeat(65536))]),/记录超过限制/);
 // A UTF-8 string may be <64Ki characters yet exceed the byte limit.
 await assert.rejects(()=>listing([record('project/'+'中'.repeat(22000))]),/记录超过限制/);
});

test('invalid UTF-8 is fatal, including ignored records; EOF requires NUL',async()=>{
 for(const bad of [[0xff],[0xc0,0xaf],[0xed,0xa0,0x80],[0xf0,0x9f]]){
  await assert.rejects(()=>listing([Buffer.from(header+'other/'),Buffer.from(bad),Buffer.from([0])]),/UTF-8/);
 }
 await assert.rejects(()=>listing([Buffer.from(header+'project/A.java')]),/结束分隔符/);
 assert.deepEqual((await listing([record('project/A.java'),Buffer.alloc(0)])).names,['project/A.java']);
 assert.deepEqual((await listing([])).names,[]);
});

test('selected name cap rejects before appending, but excluded names consume no slots',async()=>{
 const good=[record('other/a'),record('project/a'),record('project/b'),record('project/c')];
 assert.equal((await listing(good,{limit:3})).names.length,3);
 await assert.rejects(()=>listing([...good,record('project/d')],{limit:3}),/数量超过限制/);
});
