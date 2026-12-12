import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import vm from 'node:vm';
import {WorkspaceEngine} from '../analysis-engine.js';
import {preferenceValue,viewerPreferences,preferenceBootstrap,decorateViewer} from '../view-preferences.js';

test('T72 workspace-only presentation preferences survive restart without analysis and reject other data',async t=>{
 const root=await fs.realpath(await fs.mkdtemp(path.join(os.tmpdir(),'yuanwei-t72-')));t.after(async()=>{assert.ok(path.basename(root).startsWith('yuanwei-t72-'));assert.equal(await fs.realpath(root),root);await fs.rm(root,{recursive:true,force:true});});
 let calls=0;const engine=new WorkspaceEngine({cacheRoot:root,build:async()=>{calls++;throw Error('NO WORK');}});await engine.init();t.after(()=>engine.dispose());
 const a={workspaceId:'a'},b={workspaceId:'b'};await Promise.all([engine.saveViewPreferences(a,{key:'traqen.edgeFilters',value:'{"up":false,"down":false}'}),engine.saveViewPreferences(a,{key:'traqen.detailPanel.open',value:'open'})]);
 assert.equal(engine.getViewPreferences(a)['traqen.detailPanel.open'],'open');assert.deepEqual(engine.getViewPreferences(b),{});
 await assert.rejects(engine.saveViewPreferences(a,{key:'arbitrary',value:'x'}));await assert.rejects(engine.saveViewPreferences(a,{key:'traqen.edgeFilters',value:'{"other":false}'}));
 const restarted=new WorkspaceEngine({cacheRoot:root,build:async()=>{calls++;throw Error('NO WORK');}});await restarted.init();t.after(()=>restarted.dispose());
 assert.deepEqual(restarted.getViewPreferences(a),engine.getViewPreferences(a));assert.equal(calls,0);
 assert.equal(preferenceValue('traqen.detailPanel.width','2400'),'2400');assert.equal(preferenceValue('traqen.detailPanel.width','NaN'),null);assert.deepEqual(viewerPreferences({arbitrary:'no'}),{});
});

test('T72 host bootstrap is script-safe and only exposes bounded presentation keys',()=>{
 const script=preferenceBootstrap({'traqen.detailView':'source',arbitrary:'</script><script>bad'});assert(!script.includes('bad'));assert(!script.includes('arbitrary'));
 const sent=[],window={parent:{postMessage:x=>sent.push(x)}};vm.runInNewContext(script.slice(8,-9),{window});window.__traqenPrefsDocument='document-a';window.__traqenPrefsSet('traqen.detailView','node');assert.equal(sent[0].documentId,'document-a');assert.equal(sent[0].type,'view-preference');
});

test('T72 decorator never changes embedded payload or cached file data',async()=>{
 const payload='<script id="traqen-data" type="application/json">{"source":"()=>localStorage"}</script>';
 const raw='<html><head></head><body><script id="traqen-design-kit-js">old</script>'+payload+'<script>  let t52Ready=false,t52PendingRestore=null;const get=()=>localStorage;</script></body></html>';
 const result=await decorateViewer(raw,p=>fs.readFile(new URL('../../../viewer/'+p,import.meta.url),'utf8'));assert(result.includes(payload));assert(result.includes("version:'1.23.2'"));assert(result.includes('()=>globalThis.TraqenPrefs.storage'));assert(result.includes('window.__traqenPrefsDocument=t52DocumentId'));assert(raw.includes('>old</script>'));
});
