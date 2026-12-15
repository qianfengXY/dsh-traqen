import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import {execFileSync} from 'node:child_process';
import {ensurePrivateDirectory,assertPrivateFile,assertNoReparseTree} from '../private-cache.js';

async function fixture(t){
 const parent=await fs.realpath(os.tmpdir());
 const root=await fs.realpath(await fs.mkdtemp(path.join(parent,'t83-private-cache-')));
 t.after(async()=>{assert.equal(path.dirname(root),parent);assert.ok(path.basename(root).startsWith('t83-private-cache-'));assert.equal(await fs.realpath(root),root);await fs.rm(root,{recursive:true,force:true});});
 const directory=path.join(root,'带 空格 的 缓存');await fs.mkdir(directory);return{root,directory};
}
test('private cache files inherit owner-only POSIX or actual restricted NTFS access',async t=>{
 const {directory}=await fixture(t);ensurePrivateDirectory(directory);
 const file=path.join(directory,'owned.json');await fs.writeFile(file,'{"synthetic":true}',{flag:'wx',mode:0o600});
 assert.equal(assertPrivateFile(file),true);
 assert.equal(await fs.readFile(file,'utf8'),'{"synthetic":true}');
 // Both calls must remain valid without broadening the inherited file policy.
 ensurePrivateDirectory(directory);assert.equal(assertPrivateFile(file),true);
});
test('private-file verification rejects broader permissions rather than skipping Windows',async t=>{
 const {directory}=await fixture(t);ensurePrivateDirectory(directory);
 const file=path.join(directory,'tamper.json');await fs.writeFile(file,'synthetic',{flag:'wx',mode:0o600});
 assert.equal(assertPrivateFile(file),true);
 if(process.platform==='win32'){
  // Only this owned synthetic file is changed; Everyone is a SID, not localized text.
  execFileSync(path.win32.join(process.env.SystemRoot,'System32','icacls.exe'),[file,'/grant','*S-1-1-0:(R)'],{windowsHide:true,stdio:'pipe'});
 }else await fs.chmod(file,0o644);
 assert.throws(()=>assertPrivateFile(file),/Private cache/);
});
test('native tree request is bounded to a strict owned subtree',async t=>{
 const {root,directory}=await fixture(t);
 assert.throws(()=>assertNoReparseTree(root,root),/Private cache subtree/);
 assert.throws(()=>assertNoReparseTree(directory,root),/Private cache subtree/);
});
test('simulated Windows tree audit dispatches one read-only native request',async()=>{
 const source=await fs.readFile(new URL('../private-cache.js',import.meta.url),'utf8');
 const body=source.slice(source.indexOf('export function assertNoReparseTree'),source.indexOf('export function assertPrivateFile')).replace('export function','function');
 const calls=[];
 const check=new Function('path','process','windowsAcl',body+';return assertNoReparseTree;')(path.win32,{platform:'win32'},(...args)=>calls.push(args));
 assert.equal(check('C:\\cache','C:\\cache\\build\\snapshot'),true);
 assert.deepEqual(calls,[['verify-directory-tree','C:\\cache',{directory:'C:\\cache\\build\\snapshot'},undefined]]);
 assert.throws(()=>check('C:\\cache','D:\\outside'),/Private cache subtree/);assert.equal(calls.length,1);
});
test('simulated Windows native timeout only tightens and emits fixed budget codes',async()=>{
 const source=await fs.readFile(new URL('../private-cache.js',import.meta.url),'utf8');
 const body=source.slice(source.indexOf('function windowsAcl('),source.indexOf('export function checkedWindowsRoot')).replace(/const helper=fileURLToPath\([^;]+;/,'const helper="fixture-helper";');
 const calls=[];let result={status:0,stdout:'private-cache-ok'};
 const run=new Function('windowsEnvironment','windowsPython','spawnSync',body+';return windowsAcl;')(()=>({env:{},directory:'system32'}),()=>({command:'fixture-python',args:[]}),(_command,_args,options)=>{calls.push(options);return result;});
 run('verify-file','fixture',{},99999);assert.equal(calls.at(-1).timeout,20000);
 run('verify-file','fixture',{},7);assert.ok(calls.at(-1).timeout>0&&calls.at(-1).timeout<=7);
 result={status:null,error:{code:'ETIMEDOUT'}};assert.throws(()=>run('verify-file','fixture',{},7),{code:'CODE_ASSETS_BUDGET_ELAPSED'});
 result={status:1,stderr:'private-cache-budget-entries'};assert.throws(()=>run('verify-directory-tree','fixture',{},7),{code:'CODE_ASSETS_BUDGET_ENTRIES'});
});
test('private cache checks retain symbolic-link and hard-link rejection',async t=>{
 const {root,directory}=await fixture(t);ensurePrivateDirectory(directory);
 const file=path.join(directory,'owned.json');await fs.writeFile(file,'synthetic',{flag:'wx',mode:0o600});
 const hard=path.join(directory,'hard.json');await fs.link(file,hard);assert.throws(()=>assertPrivateFile(file),/Private cache/);
 const linked=path.join(root,'directory-link');await fs.symlink(directory,linked,'junction');assert.throws(()=>ensurePrivateDirectory(linked),process.platform==='win32'?/Ordinary directory required/:/Private cache directory required/);
 assert.throws(()=>ensurePrivateDirectory(file),process.platform==='win32'?/Ordinary directory required/:/Private cache directory required/);
});
