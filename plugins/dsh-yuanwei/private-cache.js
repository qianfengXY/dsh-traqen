import fs from 'node:fs';
import path from 'node:path';
import {spawnSync} from 'node:child_process';
import {samePath} from './platform.js';

// chmod(0600) is not an NTFS access-control policy. Restrict owned cache
// directories before writing, so new atomic files inherit a private DACL.
// Only the current identity, SYSTEM and Administrators may access these files.
const windowsAclScript=String.raw`
$ErrorActionPreference='Stop'
[Console]::InputEncoding=[Text.UTF8Encoding]::new($false)
[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false)
try {
 $request=[Console]::In.ReadLine()|ConvertFrom-Json
 $item=Get-Item -LiteralPath ([string]$request.path) -Force
 if(($item.Attributes -band [IO.FileAttributes]::ReparsePoint) -ne 0){throw 'Linked cache'}
 $identity=[Security.Principal.WindowsIdentity]::GetCurrent().User.Value
 $allowed=@($identity,'S-1-5-18','S-1-5-32-544')|Select-Object -Unique
 $acl=Get-Acl -LiteralPath $item.FullName
 $owner=$acl.GetOwner([Security.Principal.SecurityIdentifier]).Value
 if($allowed -notcontains $owner){throw 'Foreign cache owner'}
 if($request.action -eq 'protect-directory') {
  if(-not $item.PSIsContainer){throw 'Expected cache directory'}
  $acl.SetAccessRuleProtection($true,$false)
  foreach($rule in @($acl.GetAccessRules($true,$false,[Security.Principal.SecurityIdentifier]))){$acl.RemoveAccessRuleSpecific($rule)}
  foreach($sid in $allowed) {
   $rule=[Security.AccessControl.FileSystemAccessRule]::new(
    [Security.Principal.SecurityIdentifier]::new($sid),
    [Security.AccessControl.FileSystemRights]::FullControl,
    [Security.AccessControl.InheritanceFlags]'ContainerInherit,ObjectInherit',
    [Security.AccessControl.PropagationFlags]::None,
    [Security.AccessControl.AccessControlType]::Allow)
   $acl.AddAccessRule($rule)
  }
  Set-Acl -LiteralPath $item.FullName -AclObject $acl
  $acl=Get-Acl -LiteralPath $item.FullName
 } elseif($request.action -ne 'verify-file' -or $item.PSIsContainer) {throw 'Invalid cache operation'}
 if($item.PSIsContainer -and -not $acl.AreAccessRulesProtected){throw 'Inherited directory policy'}
 $currentFullControl=$false
 foreach($rule in @($acl.GetAccessRules($true,$true,[Security.Principal.SecurityIdentifier]))) {
  if($rule.AccessControlType -ne [Security.AccessControl.AccessControlType]::Allow -or $allowed -notcontains $rule.IdentityReference.Value){throw 'Nonprivate cache ACL'}
  if($rule.IdentityReference.Value -eq $identity -and ($rule.FileSystemRights -band [Security.AccessControl.FileSystemRights]::FullControl) -eq [Security.AccessControl.FileSystemRights]::FullControl){$currentFullControl=$true}
 }
 if(-not $currentFullControl){throw 'Missing owner access'}
 [Console]::Out.WriteLine('private-cache-ok')
} catch {
 [Console]::Error.WriteLine('Private cache ACL rejected')
 exit 1
}
`;
const secured=new Map();
function windowsAcl(action,target){
 const system=process.env.SystemRoot??'C:\\Windows';
 const shell=path.win32.join(system,'System32','WindowsPowerShell','v1.0','powershell.exe');
 // Do not load user profiles/modules or forward unrelated provider environments.
 const env={SystemRoot:system,windir:system,PATH:path.win32.join(system,'System32'),PSModulePath:path.win32.join(system,'System32','WindowsPowerShell','v1.0','Modules')};
 for(const key of ['TEMP','TMP','USERPROFILE','LOCALAPPDATA','APPDATA','HOMEDRIVE','HOMEPATH'])if(process.env[key])env[key]=process.env[key];
 const result=spawnSync(shell,['-NoLogo','-NoProfile','-NonInteractive','-EncodedCommand',Buffer.from(windowsAclScript,'utf16le').toString('base64')],{input:JSON.stringify({action,path:target})+'\n',encoding:'utf8',windowsHide:true,timeout:20000,maxBuffer:65536,env});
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
