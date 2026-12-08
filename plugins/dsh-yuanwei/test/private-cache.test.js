import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import {execFileSync} from 'node:child_process';
import {ensurePrivateDirectory,assertPrivateFile} from '../private-cache.js';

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
test('private cache checks retain symbolic-link and hard-link rejection',async t=>{
 const {root,directory}=await fixture(t);ensurePrivateDirectory(directory);
 const file=path.join(directory,'owned.json');await fs.writeFile(file,'synthetic',{flag:'wx',mode:0o600});
 const hard=path.join(directory,'hard.json');await fs.link(file,hard);assert.throws(()=>assertPrivateFile(file),/Private cache/);
 const linked=path.join(root,'directory-link');await fs.symlink(directory,linked,'junction');assert.throws(()=>ensurePrivateDirectory(linked),/Private cache/);
 assert.throws(()=>ensurePrivateDirectory(file),/Private cache/);
});
