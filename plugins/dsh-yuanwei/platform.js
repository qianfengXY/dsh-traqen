import path from 'node:path';
export const directorySyncSupported=(platform=process.platform)=>platform!=='win32';
export const nullDevice=(platform=process.platform)=>platform==='win32'?'NUL':'/dev/null';
export function pathKey(value,platform=process.platform){const p=platform==='win32'?path.win32:path.posix;const key=p.resolve(value);return platform==='win32'?key.toLowerCase():key;}
export const samePath=(a,b,platform=process.platform)=>typeof a==='string'&&typeof b==='string'&&pathKey(a,platform)===pathKey(b,platform);
// Trust only the explicitly selected/bound root for this read-only command. Never '*'.
export function gitReadOptions(root,platform=process.platform){const p=platform==='win32'?path.win32:path.posix;return['-c','core.fsmonitor=false','-c',`core.hooksPath=${nullDevice(platform)}`,...(root?['-c',`safe.directory=${platform==='win32'?p.resolve(root).replaceAll('\\','/'):p.resolve(root)}`]:[])];}
export function gitErrorLine(stderr){
 let line=String(stderr??'').split(/\r?\n/).find(v=>v.trim())?.trim()??'';
 line=line.replace(/[\u0000-\u001f\u007f]/g,'').slice(0,1024);
 if(!/^(fatal|error|warning):/i.test(line))return'Git 拒绝执行（非标准诊断已隐藏）';
 if(/dubious ownership/i.test(line))return'fatal: detected dubious ownership（Git 所有权检查未通过；请确认所选仓库根路径和当前用户的目录访问权限）';
 if(/config(?:uration)?[^\n]*(?:value|line|invalid|bad)|bad[^\n]*config/i.test(line))return'Git 配置无效（配置取值已隐藏）';
 return line.replace(/(?:https?|ssh|file):\/\/\S+/ig,'[地址已隐藏]').replace(/\b(?:Bearer\s+\S+|sk-[\w-]{8,}|gh[pousr]_[\w]+|github_pat_[\w]+)/ig,'[已隐藏]').replace(/((?:api[_-]?key|token|password|secret|authorization|credential)\s*[:=]\s*)\S+/ig,'$1[已隐藏]').replace(/'[^']*'|"[^"]*"/g,'[路径/取值已隐藏]').slice(0,400);
}
export function pythonCandidates(platform=process.platform){return platform==='win32'?[{command:'py',args:['-3']},{command:'python',args:[]},{command:'python3',args:[]}]:[{command:'/opt/homebrew/bin/python3',args:[]},{command:'python3',args:[]},{command:'python',args:[]}];}
export async function detectPython({runner,platform=process.platform,signal}={}){
 for(const spec of pythonCandidates(platform)){
  if(signal?.aborted)throw Error('分析已取消');
  try{const value=(await runner(spec.command,[...spec.args,'-I','-c','import sys; print("%d.%d" % sys.version_info[:2])'],{timeout:5000,limit:512,signal})).toString().trim();const m=/^(\d+)\.(\d+)$/.exec(value);if(m&&(Number(m[1])>3||Number(m[1])===3&&Number(m[2])>=10))return spec;}catch{if(signal?.aborted)throw Error('分析已取消');}
 }
 throw Error('未找到 Python 3.10 或更高版本；Windows 请安装 Python 与 py 启动器，并将 Git、Python、Java 加入 DSH 启动环境的 PATH');
}
export function javaNames(home,platform=process.platform){const p=platform==='win32'?path.win32:path.posix;const executable=platform==='win32'?'java.exe':'java';return{home:home?p.join(home.replace(/^"(.*)"$/,'$1'),'bin',executable):null,fallback:executable};}
export function windowsTreeKill(pid){if(!Number.isSafeInteger(pid)||pid<=1)throw Error('Invalid owned child PID');return{command:'taskkill',args:['/PID',String(pid),'/T','/F']};}
