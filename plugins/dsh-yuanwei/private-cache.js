import fs from 'node:fs';
import path from 'node:path';
import {spawnSync} from 'node:child_process';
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
function windowsAcl(action,target){
 const {env,directory}=windowsEnvironment(),runtime=windowsPython(env,directory);
 // Python isolated mode loads stdlib only: no user site/startup/profile/provider env.
 // The helper uses atomic SetNamedSecurityInfoW and re-reads every native ACE.
 const helper=fileURLToPath(new URL('./private-cache-native.py',import.meta.url));
 const result=spawnSync(runtime.command,[...runtime.args,'-I',helper],{cwd:directory,input:JSON.stringify({action,path:target}),encoding:'utf8',windowsHide:true,timeout:20000,maxBuffer:65536,env});
 if(result.status!==0||result.stdout?.trim()!=='private-cache-ok')throw Error('Private cache ACL unavailable or rejected');
}
export function ensurePrivateDirectory(directory){
 const target=path.resolve(directory),stat=fs.lstatSync(target);
 if(stat.isSymbolicLink()||!stat.isDirectory()||!samePath(fs.realpathSync(target),target))throw Error('Private cache directory required');
 if(process.platform!=='win32'){fs.chmodSync(target,0o700);return;}
 const identity=stat.dev+':'+stat.ino;
 if(secured.get(target)===identity)return;
 windowsAcl('protect-directory',target);
 const after=fs.lstatSync(target);
 if(after.isSymbolicLink()||after.dev!==stat.dev||after.ino!==stat.ino)throw Error('Private cache directory changed');
 secured.set(target,identity);
}
export function assertPrivateFile(file){
 const before=fs.lstatSync(file);
 if(before.isSymbolicLink()||!before.isFile()||before.nlink!==1)throw Error('Private cache file required');
 if(process.platform==='win32')windowsAcl('verify-file',path.resolve(file));
 else if((before.mode&0o777)!==0o600)throw Error('Private cache file mode required');
 const after=fs.lstatSync(file);
 if(after.isSymbolicLink()||after.nlink!==1||after.dev!==before.dev||after.ino!==before.ino)throw Error('Private cache file changed');
 return true;
}
