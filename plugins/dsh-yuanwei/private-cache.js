import fs from 'node:fs';
import path from 'node:path';
import {spawnSync,execFile} from 'node:child_process';
import {fileURLToPath} from 'node:url';
import {samePath} from './platform.js';

// chmod(0600) is not an NTFS access-control policy. Restrict owned cache
// directories before writing, so new atomic files inherit a private DACL.
// Only the current identity, SYSTEM and Administrators may access these files.
const secured=new Map();
let python;
function windowsEnvironment(){
 const system=process.env.SystemRoot??'C:\\Windows',directory=path.win32.join(system,'System32');
 const env={SystemRoot:system,windir:system,PATH:directory};
 for(const key of ['TEMP','TMP','USERPROFILE','LOCALAPPDATA','APPDATA','HOMEDRIVE','HOMEPATH'])if(process.env[key])env[key]=process.env[key];
 return {env,directory};
}
function windowsPython(env,directory){
 if(python)return python;
 // Search PATH explicitly from System32, never the selected repository/CWD.
 const where=path.win32.join(directory,'where.exe'),lookup={...env,PATH:process.env.PATH??process.env.Path??directory};
 for(const name of ['python.exe','python3.exe','py.exe']){
  const found=spawnSync(where,['$PATH:'+name],{cwd:directory,env:lookup,encoding:'utf8',windowsHide:true,timeout:5000,maxBuffer:16384});
  if(found.status!==0)continue;
  for(const command of found.stdout.split(/\r?\n/).map(v=>v.trim()).filter(Boolean)){
   if(!path.win32.isAbsolute(command)||/\\WindowsApps\\/i.test(command))continue;
   const args=name==='py.exe'?['-3']:[];
   const probe=spawnSync(command,[...args,'-I','-c',"import sys;print('private-python-ok' if sys.platform=='win32' and sys.version_info>=(3,10) else 'unsupported')"],{cwd:directory,env,encoding:'utf8',windowsHide:true,timeout:5000,maxBuffer:2048});
   if(probe.status===0&&probe.stdout.trim()==='private-python-ok')return python={command,args};
  }
 }
 throw Error('Private cache requires an installed Windows Python 3.10+');
}
function windowsAcl(action,target,extra={},remainingMs){
 const started=performance.now();
 const {env,directory}=windowsEnvironment(),runtime=windowsPython(env,directory);
 const timeout=remainingMs===undefined?20000:Math.min(20000,Math.floor(remainingMs-(performance.now()-started)));
 if(timeout<1)throw Object.assign(Error('Code assets validation budget exceeded'),{code:'CODE_ASSETS_BUDGET_ELAPSED'});
 // Python isolated mode loads stdlib only: no user site/startup/profile/provider env.
 // Protection uses atomic SetNamedSecurityInfoW; verification is read-only.
 const helper=fileURLToPath(new URL('./private-cache-native.py',import.meta.url));
 const result=spawnSync(runtime.command,[...runtime.args,'-I',helper],{cwd:directory,input:JSON.stringify({action,path:target,...extra}),encoding:'utf8',windowsHide:true,timeout,maxBuffer:65536,env});
 if(result.stderr?.trim()==='private-cache-budget-entries')throw Object.assign(Error('Code assets validation budget exceeded'),{code:'CODE_ASSETS_BUDGET_ENTRIES'});
 if(remainingMs!==undefined&&result.error?.code==='ETIMEDOUT')throw Object.assign(Error('Code assets validation budget exceeded'),{code:'CODE_ASSETS_BUDGET_ELAPSED'});
 if(result.status!==0||result.stdout?.trim()!=='private-cache-ok')throw Error('Private cache ACL unavailable or rejected');
}
// Expand 8.3 components only after checking the supplied chain. Never use
// realpath alone as authorization: it would erase a junction or symlink.
export function checkedWindowsRoot(directory){
 const raw=path.resolve(directory);
 if(process.platform!=='win32')return raw;
 const volume=path.parse(raw).root, parts=raw.slice(volume.length).split(path.sep).filter(Boolean);
 function directoryId(file){
  const s=fs.lstatSync(file,{bigint:true});
  if(!s.isDirectory()||s.isSymbolicLink()||(Number(s.fileAttributes)&0x400))throw Error('Ordinary directory required');
  return `${s.dev}:${s.ino}:${s.mode}:${s.uid}`;
 }
 let current=volume;
 const ids=parts.map(part=>directoryId(current=path.join(current,part)));
 const canonical=fs.realpathSync.native(raw), names=canonical.slice(volume.length).split(path.sep).filter(Boolean);
 if(!samePath(path.parse(canonical).root,volume)||names.length!==parts.length)throw Error('Directory redirected');
 let expanded=volume;current=volume;
 for(const [i,part] of parts.entries()){
  current=path.join(current,part);expanded=path.join(expanded,names[i]);
  if(directoryId(expanded)!==ids[i]||directoryId(current)!==ids[i])throw Error('Directory changed');
 }
 return canonical;
}
export function ensurePrivateDirectory(directory){
 const target=checkedWindowsRoot(directory),stat=fs.lstatSync(target);
 if(stat.isSymbolicLink()||!stat.isDirectory()||!samePath(fs.realpathSync(target),target))throw Error('Private cache directory required');
 if(process.platform!=='win32'){fs.chmodSync(target,0o700);return;}
 const identity=stat.dev+':'+stat.ino;
 if(secured.get(target)===identity)return;
 windowsAcl('protect-directory',target);
 const after=fs.lstatSync(target);
 if(after.isSymbolicLink()||after.dev!==stat.dev||after.ino!==stat.ino)throw Error('Private cache directory changed');
 secured.set(target,identity);
}
// One native read-only inventory per reuse check, not one process per directory.
// Checks the owned ancestor chain and every snapshot entry for native reparse
// attributes, plus every leaf's owner/private ACL with the verify-file policy.
// It never changes ACLs or opens source/configuration contents.
export function assertNoReparseTree(cacheRoot,directory,remainingMs){
 const root=path.resolve(cacheRoot),target=path.resolve(directory),relative=path.relative(root,target);
 if(!relative||relative==='..'||relative.startsWith('..'+path.sep)||path.isAbsolute(relative))throw Error('Private cache subtree required');
 if(process.platform==='win32')windowsAcl('verify-directory-tree',root,{directory:target},remainingMs);
 return true;
}
export function assertPrivateFile(file,remainingMs){
 const before=fs.lstatSync(file);
 if(before.isSymbolicLink()||!before.isFile()||before.nlink!==1)throw Error('Private cache file required');
 if(process.platform==='win32')windowsAcl('verify-file',path.resolve(file),{},remainingMs);
 else if((before.mode&0o777)!==0o600)throw Error('Private cache file mode required');
 const after=fs.lstatSync(file);
 if(after.isSymbolicLink()||after.nlink!==1||after.dev!==before.dev||after.ino!==before.ino)throw Error('Private cache file changed');
 return true;
}

// Read-only proof callers must not block the Host while Windows discovers Python
// or verifies ACLs. Keep the existing synchronous publication APIs unchanged.
function executeAsync(command,args,options,input){
 return new Promise(resolve=>{
  const child=execFile(command,args,options,(error,stdout,stderr)=>resolve({status:error?error.code:0,error,stdout,stderr}));
  child.stdin?.on('error',()=>{});child.stdin?.end(input);
 });
}
async function windowsPythonAsync(env,directory,timeout){
 if(python)return python;
 const where=path.win32.join(directory,'where.exe'),lookup={...env,PATH:process.env.PATH??process.env.Path??directory};
 for(const name of ['python.exe','python3.exe','py.exe']){
  const found=await executeAsync(where,['$PATH:'+name],{cwd:directory,env:lookup,encoding:'utf8',windowsHide:true,timeout:timeout(5000),maxBuffer:16384});
  if(found.status!==0)continue;
  for(const command of found.stdout.split(/\r?\n/).map(v=>v.trim()).filter(Boolean)){
   if(!path.win32.isAbsolute(command)||/\\WindowsApps\\/i.test(command))continue;
   const args=name==='py.exe'?['-3']:[];
   const probe=await executeAsync(command,[...args,'-I','-c',"import sys;print('private-python-ok' if sys.platform=='win32' and sys.version_info>=(3,10) else 'unsupported')"],{cwd:directory,env,encoding:'utf8',windowsHide:true,timeout:timeout(5000),maxBuffer:2048});
   if(probe.status===0&&probe.stdout.trim()==='private-python-ok')return python={command,args};
  }
 }
 throw Error('Private cache requires an installed Windows Python 3.10+');
}
async function windowsAclAsync(action,target,extra={},remainingMs){
 const started=performance.now(),timeout=cap=>{
  const value=remainingMs===undefined?cap:Math.min(cap,Math.floor(remainingMs-(performance.now()-started)));
  if(value<1)throw Object.assign(Error('Code assets validation budget exceeded'),{code:'CODE_ASSETS_BUDGET_ELAPSED'});
  return value;
 };
 const {env,directory}=windowsEnvironment(),runtime=await windowsPythonAsync(env,directory,timeout);
 const helper=fileURLToPath(new URL('./private-cache-native.py',import.meta.url));
 const result=await executeAsync(runtime.command,[...runtime.args,'-I',helper],{cwd:directory,encoding:'utf8',windowsHide:true,timeout:timeout(20000),maxBuffer:65536,env},JSON.stringify({action,path:target,...extra}));
 if(result.stderr?.trim()==='private-cache-budget-entries')throw Object.assign(Error('Code assets validation budget exceeded'),{code:'CODE_ASSETS_BUDGET_ENTRIES'});
 if(remainingMs!==undefined&&(result.error?.code==='ETIMEDOUT'||result.error?.killed&&result.error?.code===null))throw Object.assign(Error('Code assets validation budget exceeded'),{code:'CODE_ASSETS_BUDGET_ELAPSED'});
 if(action==='verify-install-tree'||action==='verify-install-file'){
  if(result.stderr?.trim()==='install-reparse-point')throw Object.assign(Error('Installation reparse point'),{code:'INSTALL_REPARSE'});
  if(result.status!==0||result.stdout?.trim()!=='private-cache-ok')throw Error('Installation attribute check failed');
 }
 if(result.status!==0||result.stdout?.trim()!=='private-cache-ok')throw Error('Private cache ACL unavailable or rejected');
 timeout(20000);
}
export async function assertNoReparseTreeAsync(cacheRoot,directory,remainingMs){
 const root=path.resolve(cacheRoot),target=path.resolve(directory),relative=path.relative(root,target);
 if(!relative||relative==='..'||relative.startsWith('..'+path.sep)||path.isAbsolute(relative))throw Error('Private cache subtree required');
 if(process.platform==='win32')await windowsAclAsync('verify-directory-tree',root,{directory:target},remainingMs);
 return true;
}
export async function assertPrivateFileAsync(file,remainingMs){
 const started=performance.now(),before=await fs.promises.lstat(file);
 if(before.isSymbolicLink()||!before.isFile()||before.nlink!==1)throw Error('Private cache file required');
 if(process.platform==='win32')await windowsAclAsync('verify-file',path.resolve(file),{},remainingMs===undefined?undefined:remainingMs-(performance.now()-started));
 else if((before.mode&0o777)!==0o600)throw Error('Private cache file mode required');
 const after=await fs.promises.lstat(file);
 if(after.isSymbolicLink()||after.nlink!==1||after.dev!==before.dev||after.ino!==before.ino)throw Error('Private cache file changed');
 return true;
}

// Separate entry points: cache callers cannot opt out of owner/DACL checks.
export async function assertInstallTreeAsync(directory){
 const target=path.resolve(directory);
 if(process.platform==='win32')await windowsAclAsync('verify-install-tree',path.dirname(target),{directory:target});
}
export async function assertInstallFileAsync(root,file,remainingMs){
 if(process.platform==='win32')await windowsAclAsync('verify-install-file',path.resolve(root),{file:path.resolve(file)},remainingMs);
}
