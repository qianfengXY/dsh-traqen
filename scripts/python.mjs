// Build/test/pack only this repository; reuse the plugin's interpreter detection.
import {execFile,spawn} from 'node:child_process';
import {promisify} from 'node:util';
import {fileURLToPath} from 'node:url';
import path from 'node:path';
import {detectPython} from '../plugins/dsh-yuanwei/platform.js';
const scripts={build:'scripts/build.py',pack:'scripts/pack.py','windows-test':'plugins/dsh-yuanwei/test/windows_snapshot_test.py'};
const script=scripts[process.argv[2]];
if(!script)throw new Error('Unknown local Python script');
const root=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'..');
const exec=promisify(execFile);
const spec=await detectPython({runner:async(command,args,options)=>{const{stdout}=await exec(command,args,{encoding:'utf8',timeout:options.timeoutMs??5000,maxBuffer:1024,windowsHide:true});return Buffer.from(stdout);}});
const child=spawn(spec.command,[...spec.args,path.join(root,script)],{cwd:root,stdio:'inherit',windowsHide:true});
child.once('error',()=>{console.error('Cannot start Python 3.10+');process.exitCode=1;});
child.once('exit',code=>{process.exitCode=typeof code==='number'?code:1;});
