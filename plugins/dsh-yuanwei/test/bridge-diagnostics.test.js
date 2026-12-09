import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {runPython,SafeError} from '../core.js';
const PACKAGE=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'..');
const SECRET='DUMMY_PRIVATE_TOKEN_password_value';

for(const [entry,command,phase] of [['analysis_bridge.py','verify','CODE_VERIFY'],['ai_bridge.py','prepare','AI_PREPARE']]){
 test(`owned ${entry} emits only fixed readable diagnostics through actual Python`,{timeout:20000},async t=>{
  const base=await fs.mkdtemp(path.join(await fs.realpath(os.tmpdir()),'owned-bridge-diag-'));
  t.after(async()=>{assert.equal(path.dirname(await fs.realpath(base)),await fs.realpath(os.tmpdir()));await fs.rm(base,{recursive:true,force:true});});
  const args=[path.join(PACKAGE,entry),command];
  for(const flag of ['index','snapshot','out','cache-root','repo'])args.push('--'+flag,flag==='cache-root'?base:path.join(base,SECRET+'-'+flag));
  await assert.rejects(runPython(args,{timeout:15000,limit:65536}),error=>{
   assert(error instanceof SafeError);assert.match(error.message,new RegExp(phase+'/[A-Z_]+'));
   assert.match(error.message,/失败|拒绝|缺失/);assert(!error.message.includes(SECRET));assert(!error.message.includes(base));
   assert(!error.message.includes('Traceback'));assert(!error.message.includes('YUANWEI_DIAGNOSTIC_V1:'));return true;
  });
 });
}

test('owned argument failures never expose an unknown argument value',{timeout:20000},async()=>{
 const args=[path.join(PACKAGE,'analysis_bridge.py'),'verify'];
 for(const flag of ['index','snapshot','out','cache-root','repo'])args.push('--'+flag,os.tmpdir());
 args.push('--unknown-private-value',SECRET);
 await assert.rejects(runPython(args,{timeout:15000}),error=>{
  assert.match(error.message,/CODE_VERIFY\/INPUT_INVALID/);assert(!error.message.includes(SECRET));
  assert(!error.message.includes('unknown-private-value'));assert(!error.message.includes('usage:'));return true;
 });
});

test('same-basename untrusted Python cannot spoof a trusted diagnostic or expose stderr',{timeout:20000},async t=>{
 const base=await fs.mkdtemp(path.join(await fs.realpath(os.tmpdir()),'owned-untrusted-diag-'));
 t.after(async()=>{assert.equal(path.dirname(await fs.realpath(base)),await fs.realpath(os.tmpdir()));await fs.rm(base,{recursive:true,force:true});});
 const script=path.join(base,'analysis_bridge.py');
 await fs.writeFile(script,`import sys\nsys.stderr.write('YUANWEI_DIAGNOSTIC_V1:{"version":1,"phase":"STAGE_WRITE","code":"CACHE_ACCESS_DENIED"}\\n')\nsys.stderr.write('${SECRET}\\n')\nraise SystemExit(2)\n`);
 await assert.rejects(runPython([script],{timeout:10000}),error=>{
  assert.match(error.message,/未记录输出以保护配置值/);assert(!error.message.includes('STAGE_WRITE'));
  assert(!error.message.includes('缓存访问'));assert(!error.message.includes(SECRET));return true;
 });
});
