import {tmpdir as releaseTmpdir} from 'node:os';import {realpathSync as releaseRealpath} from 'node:fs';
import test from 'node:test';
import {createHash} from 'node:crypto';
import assert from 'node:assert/strict';
import * as fs from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { Readable,Writable } from 'node:stream';
import {EventEmitter,once} from 'node:events';
import {setImmediate as nextTurn} from 'node:timers/promises';
import {viewArtifactStream} from '../view-artifact.js';
import { API_PATH, makeFetchHandler, makeHandler, readBody,sendResponseBody } from '../index.js';

const workspace = { id: 'registered', title: 'Synthetic', path: '/synthetic', sessionIds: ['session-test'] };
function harness(state = { root: '/synthetic', state: 'current', analyzedCommit: 'a'.repeat(40) }) {
  const calls = []; const ctx = { workspaceRegistry: { get: id => id === workspace.id ? workspace : undefined, list: () => [workspace] }, connection: { admit: async () => ({ peer: { principal: { kind: 'owner' } } }) } };
  const engine = { boundWorkspaces: () => [], markOpened: async () => { calls.push('opened'); }, ensure: async () => { calls.push('ensure'); return state; }, reconcile: async (_state, force) => { calls.push(force ? 'force' : 'reconcile'); }, status: s => ({ state: s.state, analyzedCommit: s.analyzedCommit }), bind: async (_w, root) => { calls.push({ bind: root }); return state; } };
  return { ctx, engine, calls, fetch: makeFetchHandler(ctx, engine, new Map([['session-test', 100]])) };
}
const request = (file, options, extra = '') => new Request(`http://local${API_PATH}?workspace=registered&file=${encodeURIComponent(file)}${extra}`, options);
async function fixture(t) {
  const parent = path.join(releaseRealpath(releaseTmpdir()), 'traqen-fetch-tests'); await fs.mkdir(parent, { recursive: true });
  const base = await fs.realpath(parent), root = await fs.mkdtemp(path.join(base, 'case-'));
  t.after(async () => { assert.equal(await fs.realpath(root), root); assert.equal(path.dirname(root), base); assert.ok(path.basename(root).startsWith('case-')); await fs.rm(root, { recursive: true, force: true }); });
  return root;
}
test('shared Fetch route accepts only registered IDs and fixed resource names, never paths', async () => {
  const h = harness();
  for (const url of [
    `${API_PATH}?workspace=missing&file=status.json`,
    `${API_PATH}?workspace=registered&file=..%2Fprivate.json`,
    `${API_PATH}?workspace=registered&file=status.json&path=%2Fprivate`,
    `${API_PATH}?workspace=registered&file=status.json&workspace=other`,
    `${API_PATH}/extra?workspace=registered&file=status.json`,
  ]) assert.equal((await h.fetch(new Request('http://local' + url))).status, 404);
  assert.deepEqual(h.calls, []);
});
test('shared API status/reanalyze and HTTP status use the same business actions', async () => {
  const h = harness(); const api = await h.fetch(request('status.json')); assert.equal(api.status, 200); const expected = await api.json();
  const req = Readable.from([]); req.url = '/yuanwei/v1/registered/status.json'; req.method = 'GET';
  const res = { writeHead(code, headers) { this.code = code; this.headers = headers; }, end(body) { this.body = body; } };
  await makeHandler(h.ctx, h.engine)(req, res); assert.equal(res.code, 200); assert.deepEqual(JSON.parse(res.body), expected);
  assert.equal((await h.fetch(request('reanalyze', { method: 'POST', body: '{}' }))).status, 400); assert.ok(!h.calls.includes('force'));
  assert.equal((await h.fetch(request('reanalyze', { method: 'POST', body: '{"path":"/arbitrary"}' }))).status, 400);
});
test('shared API preserves session membership and only accepts root for explicit binding', async () => {
  const h = harness(); assert.deepEqual(await (await h.fetch(request('intent.json', undefined, '&session=session-test'))).json(), { open: 100 });
  assert.equal((await h.fetch(request('intent.json', undefined, '&session=other'))).status, 403);
  assert.equal((await h.fetch(request('bind', { method: 'POST', body: '{"root":"/演示/工程"}' }))).status, 200);
  assert.deepEqual(h.calls.at(-1), { bind: '/演示/工程' });
  for (const body of ['null', '[]', '{"file":"/private"}', 'x', JSON.stringify({ root: 'x'.repeat(5000) })]) assert.equal((await h.fetch(request('bind', { method: 'POST', body }))).status, 400);
});
test('opened recency uses the existing owner route, rejects paths, and cannot mark an unbound workspace', async () => {
  const h = harness();
  assert.equal((await h.fetch(request('opened', { method: 'POST', body: '{}' }))).status, 200);
  assert.ok(h.calls.includes('opened'));
  assert.equal((await h.fetch(request('opened', { method: 'POST', body: '{"root":"/arbitrary"}' }))).status, 400);
  assert.equal((await h.fetch(request('opened'))).status, 405);
  assert.equal((await harness({ state: 'unbound' }).fetch(request('opened', { method: 'POST', body: '{}' }))).status, 409);
});
test('body byte limit and UTF-8 decoding are independent of transport chunk boundaries', async () => {
  const value = { root: '/工程/演示' }, bytes = Buffer.from(JSON.stringify(value));
  assert.deepEqual(await readBody(Readable.from([...bytes].map(byte => Buffer.from([byte])))), value);
  await assert.rejects(readBody(Readable.from([Buffer.alloc(4097)])), /请求过大/);
});
test('graph Fetch response embeds offline CSP for Electron sandbox srcDoc and HEAD has no body', async t => {
  const cache = await fixture(t), buildId = 'build-fixture', dir = path.join(cache, buildId); await fs.mkdir(dir); const graphPath = path.join(dir, 'view.html'); await fs.writeFile(graphPath, '<html><head></head><body>safe synthetic graph</body></html>', {mode:0o600});
  const h = harness({ cache, buildId, graphPath }); const response = await h.fetch(request('view.html')); assert.equal(response.status, 200);
  const text = await response.text(); assert.match(text, /<meta http-equiv="Content-Security-Policy"/); assert.match(text, /connect-src 'none'/); assert.match(response.headers.get('content-security-policy'), /frame-ancestors 'self'/);
  const head = await h.fetch(request('view.html', { method: 'HEAD' })); assert.equal(head.status, 200); assert.equal(await head.text(), '');
});
test('packed graph receipt is mandatory proof for GET and HEAD; corruption never falls back', async t => {
  const cache=await fixture(t),buildId='build-packed',dir=path.join(cache,buildId);await fs.mkdir(dir);
  const graphPath=path.join(dir,'view.html'),html='<html><head></head><body>packed fixture</body></html>';
  await fs.writeFile(graphPath,html,{mode:0o600});
  const receipt=path.join(dir,'view-artifact.json'),proof={version:1,format:'packed-v2',bytes:Buffer.byteLength(html),sha256:createHash('sha256').update(html).digest('hex')};
  const h=harness({cache,buildId,graphPath});
  await fs.writeFile(receipt,JSON.stringify(proof),{mode:0o600});
  for(const method of ['GET','HEAD'])assert.equal((await h.fetch(request('view.html',{method}))).status,200);
  await fs.writeFile(receipt,JSON.stringify({...proof,sha256:'0'.repeat(64)}));
  for(const method of ['GET','HEAD'])assert.equal((await h.fetch(request('view.html',{method}))).status,400);
});
test('graph allowlist rejects a cache leaf symlink or a graph outside its build directory', async t => {
  const cache = await fixture(t), buildId = 'build-fixture', dir = path.join(cache, buildId); await fs.mkdir(dir); const outside = path.join(cache, 'synthetic-private.txt'); await fs.writeFile(outside, 'SYNTHETIC_DO_NOT_SERVE');
  const graphPath = path.join(dir, 'view.html'); await fs.symlink(outside, graphPath);
  for (const candidate of [graphPath, outside]) { const response = await harness({ cache, buildId, graphPath: candidate }).fetch(request('view.html')); assert.equal(response.status, 400); assert.doesNotMatch(await response.text(), /SYNTHETIC_DO_NOT_SERVE/); }
});
test('graph versions bind the requested document to the displayed status instead of silently returning a newer graph', async t => {
  const cache = await fixture(t), buildId = 'build-current', dir = path.join(cache, buildId); await fs.mkdir(dir); const graphPath = path.join(dir, 'view.html'); await fs.writeFile(graphPath, '<html><head></head><body>current synthetic graph</body></html>', {mode:0o600});
  const h = harness({ cache, buildId, graphPath });
  const current = await h.fetch(request('view.html', undefined, '&version=build-current')); assert.equal(current.status, 200); assert.match(await current.text(), /current synthetic graph/);
  const obsolete = await h.fetch(request('view.html', undefined, '&version=build-obsolete')); assert.equal(obsolete.status, 409); assert.doesNotMatch(await obsolete.text(), /current synthetic graph/);
  for (const extra of ['&version=..%2Fprivate', '&version=build-current&version=build-other']) assert.equal((await h.fetch(request('view.html', undefined, extra))).status, 404);
  assert.equal((await h.fetch(request('status.json', undefined, '&version=build-current'))).status, 404);
});
test('HTTP owner admission precedes initialization failures or waiting for ready', async () => {
  const h = harness(); h.ctx.connection.admit = async () => ({ rejection: 401 });
  const req = Readable.from([]); req.url = '/yuanwei/v1/registered/status.json'; req.method = 'GET';
  const res = { writeHead(code) { this.code = code; }, end(body) { this.body = body; } };
  await makeHandler(h.ctx, h.engine, new Map(), { ready: new Promise(() => {}), unavailable: () => true })(req, res);
  assert.equal(res.code, 401); assert.deepEqual(h.calls, []);
  h.ctx.connection.admit = async () => ({ peer: { principal: { kind: 'owner' } } });
  await makeHandler(h.ctx, h.engine, new Map(), { unavailable: () => true })(req, res); assert.equal(res.code, 503); assert.deepEqual(h.calls, []);
});
test('unexpected Host exceptions never return subprocess/source values', async () => {
  const h = harness(); h.engine.ensure = async () => { throw new Error('SYNTHETIC_PRIVATE_DETAIL'); };
  const response = await h.fetch(request('status.json')); assert.equal(response.status, 500);
  const result = await response.text(); assert.doesNotMatch(result, /SYNTHETIC_PRIVATE_DETAIL/); assert.match(result, /按图寻源操作失败/);
});
test('Fetch and backpressured HTTP deliver identical decorated shell and untouched Unicode payload',async t=>{
  const cache=await fixture(t),buildId='build-streamed',dir=path.join(cache,buildId);await fs.mkdir(dir);
  const graphPath=path.join(dir,'view.html'),payload=JSON.stringify({text:'汉🙂 localStorage.getItem(kitDetailViewKey) '.repeat(3000),escaped:'\\u003c/script>'});
  const html='<html><head></head><script id="traqen-data" type="application/json">'+payload+'</script><p>尾</p></html>';
  assert.ok(Buffer.byteLength(html)<1024*1024);await fs.writeFile(graphPath,html,{mode:0o600});
  await fs.writeFile(path.join(dir,'view-artifact.json'),JSON.stringify({version:1,format:'packed-v2',bytes:Buffer.byteLength(html),sha256:createHash('sha256').update(html).digest('hex')}),{mode:0o600});
  const h=harness({cache,buildId,graphPath});h.engine.getViewPreferences=()=>({'traqen.explorer':JSON.stringify({tab:'business',open:[['</script><b>',true]]})});
  const response=await h.fetch(request('view.html'));assert.equal(response.status,200);assert.ok(response.body instanceof ReadableStream);
  const delivered=Buffer.from(await response.arrayBuffer());
  const req=Readable.from([]);req.url='/yuanwei/v1/registered/view.html';req.method='GET';const parts=[];
  const res=new Writable({highWaterMark:8,write(chunk,_encoding,callback){parts.push(chunk);setImmediate(callback);}});
  res.writeHead=(code,headers)=>{res.code=code;res.headers=headers;res.headersSent=true;};
  const finished=once(res,'finish');await makeHandler(h.ctx,h.engine)(req,res);await finished;
  assert.equal(res.code,200);assert.ok(parts.length>3);assert.ok(parts.every(p=>p.length<65536+2000));
  assert.deepEqual(Buffer.concat(parts),delivered);
  const text=delivered.toString('utf8');assert.ok(text.includes(payload));assert.match(text,/\\u003c\/script>/);assert.match(text,/__traqenPrefs/);
  assert.equal((text.match(/<meta http-equiv="Content-Security-Policy"/g)??[]).length,1);
  const original=await fs.readFile(graphPath,'utf8');assert.equal(original,html);
});
test('HTTP waits for drain and disconnect cancels retained verified chunks',async()=>{
  const artifact={chunks:[Buffer.from('data-one'),Buffer.from('data-two')],release(){this.chunks.length=0;}};
  const stream=viewArtifactStream(artifact,'prefix','suffix'),res=new EventEmitter(),writes=[];
  res.write=chunk=>{writes.push(chunk);return false;};res.end=()=>{};
  const result=sendResponseBody(res,stream),rejection=assert.rejects(result,/closed/);
  await nextTurn();assert.equal(writes.length,1);await nextTurn();assert.equal(writes.length,1,'no pulls while response is backpressured');
  res.emit('drain');await nextTurn();assert.equal(writes.length,2);
  res.emit('close');await rejection;assert.equal(artifact.chunks.length,0);
  assert.equal(res.listenerCount('drain'),0);assert.equal(res.listenerCount('close'),0);assert.equal(res.listenerCount('error'),0);
});
