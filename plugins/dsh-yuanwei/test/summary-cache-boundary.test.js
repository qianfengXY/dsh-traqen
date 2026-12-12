import test from 'node:test';
import assert from 'node:assert/strict';
import * as fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import {readSummaryCache,previewGroupCache,summaryCacheKey} from '../feature-groups.js';
async function fixture(t){const root=await fs.realpath(await fs.mkdtemp(path.join(os.tmpdir(),'t88-summary-')));t.after(async()=>{assert.equal(await fs.realpath(root),root);assert.ok(path.basename(root).startsWith('t88-summary-'));await fs.rm(root,{recursive:true});});return root;}
test('summary cache accepts bounded ordinary JSON',async t=>{const root=await fixture(t),file=path.join(root,'ok.json');await fs.writeFile(file,'{"key":"a","value":{}}');assert.deepEqual(await readSummaryCache(file),{key:'a',value:{}});});
test('oversized sparse summary is rejected before parsing and forecast treats it as a miss',async t=>{const root=await fixture(t),model={provider:'fixture',model:'fixture'},key=summaryCacheKey([],model),file=path.join(root,key+'.json');await fs.writeFile(file,JSON.stringify({key,value:{}}));await fs.truncate(file,2*1024*1024+1);await assert.rejects(readSummaryCache(file),/budget/);const result=await previewGroupCache({groups:[],groupCount:0},model,root,async x=>x);assert.equal(result.summaryCached,false);assert.equal(result.estimatedCalls,1);});
test('summary cache rejects hard links and malformed UTF8',async t=>{const root=await fixture(t),file=path.join(root,'data.json');await fs.writeFile(file,'{}');const linked=path.join(root,'linked.json');await fs.link(file,linked);await assert.rejects(readSummaryCache(linked),/Invalid/);const invalid=path.join(root,'invalid.json');await fs.writeFile(invalid,Buffer.from([0x22,0xff,0x22]));await assert.rejects(readSummaryCache(invalid));});
test('summary cache rejects symbolic links before reading', {skip:process.platform==='win32'},async t=>{const root=await fixture(t),file=path.join(root,'data.json'),linked=path.join(root,'link.json');await fs.writeFile(file,'{}');await fs.symlink(file,linked);await assert.rejects(readSummaryCache(linked),/Invalid/);});
