// Explicit test-process preload only; never imported by product code.
// Keep real MachineLock semantics, but put its synthetic OS-user home inside
// owned test evidence instead of interfering with the running DSH user's lock.
import os from 'node:os';
import fs from 'node:fs';
import path from 'node:path';
const root=process.env.TRAQEN_TEST_MACHINE_HOME;
if(!root||!path.isAbsolute(root)||fs.realpathSync(root)!==root)throw Error('Explicit canonical test home required');
const stat=fs.lstatSync(root);
if(!stat.isDirectory()||stat.isSymbolicLink()||process.getuid&&stat.uid!==process.getuid())throw Error('Owned test home required');
const original=os.userInfo;
os.userInfo=(...args)=>({...original(...args),homedir:root});
