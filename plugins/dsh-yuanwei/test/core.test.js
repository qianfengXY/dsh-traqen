import {tmpdir as releaseTmpdir} from 'node:os';import {realpathSync as releaseRealpath} from 'node:fs';
import test from 'node:test';
import assert from 'node:assert/strict';
import * as fs from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { WorkspaceEngine, git, run, routeParts, validateRoot } from '../core.js';
import { makeHandler, ROUTE_PATH } from '../index.js';

const sandbox = path.join(releaseRealpath(releaseTmpdir()), 'traqen-core-tests');
async function fixture() {
  await fs.mkdir(sandbox, { recursive: true }); const dir = await fs.mkdtemp(path.join(sandbox, 'case-')); const repo = path.join(dir, 'repo'); await fs.mkdir(repo);
  await git(repo, 'init', '-q'); await git(repo, 'config', 'user.name', 'Yuanwei test'); await git(repo, 'config', 'user.email', 'yuanwei-test@localhost');
  await fs.mkdir(path.join(repo, 'src/main/java'), { recursive: true }); await fs.writeFile(path.join(repo, 'pom.xml'), '<project/>'); await fs.writeFile(path.join(repo, 'src/main/java/A.java'), 'class A { void one() {} }');
  await git(repo, 'add', '.'); await git(repo, 'commit', '-qm', 'initial'); return { dir, repo, workspace: { id: 'test-id', title: 'Fixture', path: repo, sessionIds: ['s1'] } };
}
async function commit(repo, name) { await fs.writeFile(path.join(repo, 'src/main/java/A.java'), `class A { void ${name}() {} }`); await git(repo, 'add', '.'); await git(repo, 'commit', '-qm', name); return git(repo, 'rev-parse', 'HEAD'); }
async function settle(engine, state) { if (state.running) { while (state.running) await new Promise(resolve => setTimeout(resolve, 5)); } assert.equal(state.running, false); }
function response() { return { status: 0, body: '', headersSent: false, writeHead(status) { this.status = status; this.headersSent = true; }, end(body) { this.body = body ?? ''; }, destroy() {} }; }

test('fixed routes reject traversal, encoded separators and arbitrary paths', () => {
  assert.deepEqual(routeParts('/yuanwei/v1/abc/status.json'), { workspaceId: 'abc', file: 'status.json' });
  assert.equal(ROUTE_PATH.endsWith('/'), false); assert.ok('/yuanwei/v1/abc/status.json'.startsWith(`${ROUTE_PATH}/`));
  for (const url of ['/yuanwei/v1/abc/config.yml', '/yuanwei/v1/abc/../view.html', '/yuanwei/v1/a%2Fb/view.html', '/yuanwei/v1/abc/view.html/other', '/etc/passwd']) assert.equal(routeParts(url), null, url);
});
test('T61 pending-update intent is preview-only and cannot combine with regeneration', () => {
  assert.ok(routeParts('/yuanwei/v1/abc/analysis-preview.json?update=1'));
  for (const query of ['update=0', 'update=1&regenerate=1', 'update=1&update=1']) assert.equal(routeParts('/yuanwei/v1/abc/analysis-preview.json?' + query), null);
  assert.equal(routeParts('/yuanwei/v1/abc/analyze?update=1'), null);
});
test('root validation accepts local no-origin repo but refuses non-Java parent and module subfolder', async () => {
  const { dir, repo } = await fixture(); assert.equal((await validateRoot(repo)).root, await fs.realpath(repo));
  await assert.rejects(validateRoot(dir)); await assert.rejects(validateRoot(path.join(repo, 'src')));
});
test('admission precedes registered workspace lookup; remote peers and arbitrary resources denied', async () => {
  let touched = false; const ctx = { connection: { admit: () => ({ rejection: 401 }) }, workspaceRegistry: { get() { touched = true; } } };
  const handler = makeHandler(ctx, {}); let res = response(); await handler({ url: '/yuanwei/v1/id/view.html', method: 'GET' }, res); assert.equal(res.status, 401); assert.equal(touched, false);
  ctx.connection.admit = () => ({ peer: { principal: { kind: 'remote' } } }); res = response(); await handler({ url: '/yuanwei/v1/id/view.html', method: 'GET' }, res); assert.equal(res.status, 403);
  ctx.connection.admit = () => ({ peer: { principal: { kind: 'owner' } } }); res = response(); await handler({ url: '/yuanwei/v1/id/secret.yml', method: 'GET' }, res); assert.equal(res.status, 404);
});
test('unbound state remains unbound on reconcile and never inherits another workspace graph', async () => {
  const { dir, workspace } = await fixture(); const engine = new WorkspaceEngine({ cacheRoot: path.join(dir, 'cache') }); await engine.init();
  try { const state = await engine.ensure({ ...workspace, path: dir }); assert.equal(state.state, 'unbound'); await engine.reconcile(state); assert.equal(state.state, 'unbound'); assert.equal(engine.status(state).hasGraph, false); } finally { engine.dispose(); }
});
test('ensure refreshes renamed workspace metadata without rebinding or rebuilding its current graph', async () => {
  const { dir, repo, workspace } = await fixture(); let builds = 0;
  const engine = new WorkspaceEngine({ cacheRoot: path.join(dir, 'cache'), build: async ({ cache }) => {
    builds++; return { buildId: 'build-current', graphPath: path.join(cache, 'safe.html'), nodes: 2, edges: 1 };
  } }); await engine.init();
  try {
    const state = await engine.bind(workspace, repo); assert.equal(builds, 0); engine.start(state); await settle(engine, state);
    const before = engine.status(state), revision = state.revision, graphPath = state.graphPath, cache = state.cache;
    const renamed = { ...workspace, title: '按图寻源 · Example' };
    assert.equal(await engine.ensure(renamed), state, 'rename must retain the same workspace state');
    assert.equal(engine.status(state).workspaceTitle, renamed.title);
    const relocated = { ...renamed, path: path.join(dir, 'changed-display-path') };
    assert.equal(await engine.ensure(relocated), state);
    const after = engine.status(state);
    assert.equal(after.workspaceId, workspace.id); assert.equal(after.workspaceTitle, renamed.title); assert.equal(after.workspacePath, relocated.path);
    assert.equal(after.root, before.root); assert.equal(engine.bindings[workspace.id], before.root);
    assert.equal(JSON.parse(await fs.readFile(path.join(engine.cacheRoot, 'bindings.json'), 'utf8'))[workspace.id], before.root);
    assert.equal(after.state, 'current'); assert.equal(after.analyzedCommit, before.analyzedCommit); assert.equal(after.graphVersion, before.graphVersion);
    assert.equal(state.graphPath, graphPath); assert.equal(state.cache, cache); assert.equal(state.revision, revision); assert.equal(builds, 1);
  } finally { engine.dispose(); }
});
test('latest wins serial queue discards an old result before it can publish', async () => {
  const { dir, repo, workspace } = await fixture(); let release; let running = 0, max = 0; const built = [];
  const engine = new WorkspaceEngine({ cacheRoot: path.join(dir, 'cache'), build: async ({ commit: sha, cache }) => { running++; max = Math.max(max, running); built.push(sha); if (built.length === 1) await new Promise(resolve => { release = resolve; }); running--; return { buildId: `build-${built.length}`, graphPath: path.join(cache, 'safe.html'), nodes: 3, edges: 2, analyzerVersion: 'test' }; } }); await engine.init();
  try { const state = await engine.ensure(workspace); Object.assign(state, { analyzedCommit: state.desiredCommit, graphPath: path.join(state.cache, 'previous.html') }); await engine.savePreferences(state, { autoIncrementalUpdate: true }); engine.start(state); while (!release) await new Promise(r => setTimeout(r, 1)); const newest = await commit(repo, 'newest'); await engine.reconcile(state); release(); await settle(engine, state); assert.equal(state.analyzedCommit, newest); assert.equal(max, 1); assert.equal(state.history[0].discarded, true); assert.equal(state.history.filter(x => !x.discarded).length, 1); } finally { engine.dispose(); }
});
test('failure retains last good graph and marks stale; forced rebuild works at same HEAD', async () => {
  const { dir, repo, workspace } = await fixture(); let fail = false, calls = 0;
  const engine = new WorkspaceEngine({ cacheRoot: path.join(dir, 'cache'), build: async ({ cache }) => { calls++; if (fail) throw new Error('untrusted source output must not be logged'); return { buildId: `build-${calls}`, graphPath: path.join(cache, 'safe.html'), nodes: 2, edges: 1 }; } }); await engine.init();
  try { const state = await engine.ensure(workspace); await engine.savePreferences(state, { autoIncrementalUpdate: true }); engine.start(state); await settle(engine, state); const good = state.analyzedCommit, graph = state.graphPath; fail = true; await commit(repo, 'next'); await engine.reconcile(state); await settle(engine, state); assert.equal(state.state, 'failed'); assert.equal(state.analyzedCommit, good); assert.equal(state.graphPath, graph); assert.equal(engine.status(state).stale, true); assert.doesNotMatch(state.reason, /untrusted/); fail = false; engine.start(state); await settle(engine, state); assert.equal(state.analyzedCommit, await git(repo, 'rev-parse', 'HEAD')); assert.equal(state.state, 'current'); } finally { engine.dispose(); }
});
test('real gitdir and common-dir are resolved for linked worktrees', async () => {
  const { dir, repo } = await fixture(); const linked = path.join(dir, 'linked'); await git(repo, 'worktree', 'add', '-qb', 'linked', linked);
  const info = await validateRoot(linked); assert.notEqual(info.gitdir, path.join(linked, '.git')); assert.equal(info.common, await fs.realpath(path.join(repo, '.git'))); assert.match(info.gitdir, /worktrees/);
});
test('snapshot uses committed files only; config and symlinks are excluded; files are read-only', async () => {
  const { dir, repo } = await fixture(); await fs.writeFile(path.join(repo, 'application.yml'), 'harmless_fixture: true'); await fs.mkdir(path.join(repo, 'src/main/resources'), { recursive: true }); await fs.writeFile(path.join(repo, 'src/main/resources/spring.xml'), '<beans/>'); await fs.writeFile(path.join(repo, 'src/main/java/extra.xml'), '<beans/>'); await fs.symlink('/etc/passwd', path.join(repo, 'outside-link')); await git(repo, 'add', '.'); await git(repo, 'commit', '-qm', 'snapshot fixtures');
  const sha = await git(repo, 'rev-parse', 'HEAD'); await fs.writeFile(path.join(repo, 'src/main/java/A.java'), 'DIRTY'); const out = path.join(dir, 'snapshot');
  await run('python3', [path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../snapshot.py'), '--repo', repo, '--commit', sha, '--out', out]);
  assert.match(await fs.readFile(path.join(out, 'src/main/java/A.java'), 'utf8'), /class A/); await assert.rejects(fs.access(path.join(out, 'outside-link'))); await assert.rejects(fs.access(path.join(out, 'application.yml'))); await assert.rejects(fs.access(path.join(out, 'src/main/resources/spring.xml'))); await assert.rejects(fs.access(path.join(out, 'src/main/java/extra.xml'))); assert.equal((await fs.stat(path.join(out, 'src/main/java/A.java'))).mode & 0o222, 0);
});

test('T65 boolean generation choice is preview-only, singleton, and exclusive with paid update/regeneration intents',()=>{
 for(const value of ['0','1']) assert.ok(routeParts('/yuanwei/v1/abc/analysis-preview.json?generate='+value));
 for(const query of ['generate=true','generate=','generate=2','generate=0&generate=1','generate=0&regenerate=1','generate=1&update=1'])assert.equal(routeParts('/yuanwei/v1/abc/analysis-preview.json?'+query),null);
 assert.equal(routeParts('/yuanwei/v1/abc/analyze?generate=1'),null);
});
