import {assertNoReparseTree} from '../private-cache.js';
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import os from 'node:os';
import path from 'node:path';
import { AIFeatureService } from '../ai-features.js';

const PROOFS = ['index.json', 'snapshot-source.json', 'fingerprints.json',
  'file-facts.json', 'fingerprints-manifest.json'];
const PREVIOUS = ['previous-fingerprints.json', 'previous-file-facts.json',
  'previous-fingerprints-manifest.json'];
const COMMIT = 'a'.repeat(40), OLD_COMMIT = 'b'.repeat(40);
const SELECTION = { provider: 'fixture-provider', model: 'fixture-model' };
const PLAN = { mode: 'single', groupCount: 1, groups: [], estimatedCalls: 1 };

async function fixture(t, { previous = false } = {}) {
  // Canonicalize the system temp ancestor: production noLinks intentionally
  // rejects aliases rather than permitting macOS /var symlinks implicitly.
  const temp = await fs.realpath(os.tmpdir());
  const root = await fs.mkdtemp(path.join(temp, 'prepared-preview-'));
  t.after(async () => {
    assert.equal(path.dirname(root), temp);
    assert.ok(path.basename(root).startsWith('prepared-preview-'));
    assert.equal(await fs.realpath(root), root);
    await fs.rm(root, { recursive: true, force: true });
  });
  const cacheRoot = path.join(root, 'cache'), cache = path.join(cacheRoot, 'workspace');
  const source = path.join(cache, 'build-published'), repo = path.join(root, 'repo');
  await fs.mkdir(path.join(source, 'snapshot', 'src', 'nested'), { recursive: true, mode: 0o700 });
  await fs.mkdir(repo, { mode: 0o700 });
  const proofs = previous ? [...PROOFS, ...PREVIOUS] : PROOFS;
  for (const name of proofs) await fs.writeFile(path.join(source, name), JSON.stringify({ fixture: name }), { mode: 0o600 });
  await fs.writeFile(path.join(source, 'snapshot', 'src', 'Main.java'), 'class Main {}\n');
  await fs.writeFile(path.join(source, 'snapshot', 'src', 'nested', 'Other.java'), 'class Other {}\n');
  await fs.writeFile(path.join(source, 'snapshot', 'private.properties'), 'must not copy');
  await fs.writeFile(path.join(source, 'jvm-home'), '/private/jdk');
  await fs.mkdir(path.join(source, 'fact-files'));
  await fs.writeFile(path.join(source, 'fact-files', 'private.json'), '{}');
  await fs.writeFile(path.join(source, 'config.json'), '{"private":true}');
  const state = { workspaceId: 'fixture', root: repo, cache, buildId: 'build-published',
    graphPath: path.join(source, 'view.html'), analyzedCommit: COMMIT, desiredCommit: COMMIT,
    state: 'current', revision: 1, running: null, closed: false };
  return { root, cacheRoot, cache, source, state, proofs };
}
async function snapshot(root) {
  const entries = {};
  async function visit(file, relative) {
    const stat = await fs.lstat(file, { bigint: true });
    entries[relative] = { ino: stat.ino, mode: stat.mode, size: stat.size,
      mtime: stat.mtimeNs, ctime: stat.ctimeNs, nlink: stat.nlink };
    if (stat.isDirectory()) {
      for (const name of (await fs.readdir(file)).sort()) await visit(path.join(file, name), path.posix.join(relative, name));
    } else entries[relative].bytes = await fs.readFile(file);
  }
  await visit(root, '.');
  return entries;
}
function counterService(options, runner) {
  const calls = { runner: 0, llm: 0 };
  const service = new AIFeatureService({ cacheRoot: options.cacheRoot,
    llm: { stream() { calls.llm++; throw Error('preview must never call a model'); } },
    runner: async (...args) => { calls.runner++; return runner(...args); } });
  return { service, calls };
}

for (const previous of [false, true]) test(`estimatePlan stages complete assets before actual prepare (previous=${previous})`, async t => {
  const options = await fixture(t, { previous }), before = await snapshot(options.source);
  let destination;
  const { service, calls } = counterService(options, async (command, args, limits) => {
    assert.equal(command, 'python3'); // intercepted: never execute Python/Java
    assert.equal(path.basename(args[0]), 'ai_bridge.py');
    assert.equal(args[1], 'prepare');
    const argument = flag => { assert.ok(args.includes(flag)); return args[args.indexOf(flag) + 1]; };
    assert.equal(argument('--expected-commit'), options.state.analyzedCommit);
    assert.equal(argument('--repo'), options.state.root);
    destination = path.dirname(argument('--index'));
    assert.notEqual(destination, options.source);
    assert.equal(path.dirname(destination), path.join(options.cacheRoot, 'feature-plan-work'));
    assert.equal(argument('--snapshot'), path.join(destination, 'snapshot'));
    assert.equal(argument('--out'), path.join(destination, 'view.html'));
    assert.equal(argument('--cache-root'), path.dirname(destination));
    assert.equal(limits.timeout, 120000);
    const staged = await snapshot(destination);
    assert.deepEqual(Object.keys(staged).sort(), ['.', ...options.proofs, 'snapshot', 'snapshot/src',
      'snapshot/src/Main.java', 'snapshot/src/nested', 'snapshot/src/nested/Other.java'].sort());
    for (const [name, stat] of Object.entries(staged)) {
      assert.notEqual(stat.ino, before[name].ino);
      if(process.platform==='win32') { if(name==='.')assert.ok(assertNoReparseTree(path.dirname(destination),destination)); }
      else assert.equal(stat.mode & 0o777n, stat.bytes ? 0o600n : 0o700n);
      if (stat.bytes) { assert.equal(stat.nlink, 1n); assert.deepEqual(stat.bytes, before[name].bytes); }
    }
    assert.deepEqual(await snapshot(options.source), before);
    const inputDigest = 'c'.repeat(64);
    await fs.writeFile(argument('--input'), JSON.stringify({ sourceCommit: COMMIT, inputDigest,
      modelInput: { sourceCommit: COMMIT, files: [] }, groupPlan: PLAN }), { mode: 0o600 });
    return Buffer.from(JSON.stringify({ sourceCommit: COMMIT, inputDigest, files: 2, sourceBytes: 29 }));
  });
  const originalState = structuredClone(options.state);
  const estimate = await service.estimatePlan(options.state, SELECTION, 'generate');
  assert.equal(estimate.mode, PLAN.mode);
  assert.equal(estimate.groupCount, 1);
  assert.equal(estimate.estimatedCalls, 1);
  assert.equal(estimate.cacheHits, 0);
  assert.equal(calls.runner, 1);
  assert.equal(calls.llm, 0);
  assert.ok(destination);
  assert.deepEqual(options.state, originalState);
  assert.deepEqual(await snapshot(options.source), before);
  // The valid cached plan takes the read-only fast path on the next preview.
  assert.deepEqual(await service.estimatePlan(options.state, SELECTION, 'generate'), estimate);
  assert.equal(calls.runner, 1);
  assert.equal(calls.llm, 0);
});

for (const missing of PROOFS) test(`estimatePlan rejects missing ${missing} before runner`, async t => {
  const options = await fixture(t), target = path.resolve(options.source, missing);
  assert.equal(path.dirname(target), options.source);
  assert.ok(PROOFS.includes(path.basename(target)));
  await fs.unlink(target);
  const before = await snapshot(options.source);
  const { service, calls } = counterService(options, () => { throw Error('runner must not start'); });
  await assert.rejects(service.estimatePlan(options.state, SELECTION, 'generate'), { message: '准备资产复制失败' });
  assert.equal(calls.runner, 0);
  assert.equal(calls.llm, 0);
  assert.deepEqual(await snapshot(options.source), before);
});

test('update estimate uses readOnly projection and does not prepare when existing projection is absent', async t => {
  const options = await fixture(t);
  const oldBuild = path.join(options.cache, 'build-old');
  await fs.mkdir(oldBuild, { mode: 0o700 });
  await fs.writeFile(path.join(oldBuild, 'ai-features.json'), JSON.stringify({ features: [] }), { mode: 0o600 });
  await fs.writeFile(path.join(options.cache, 'ai-last-good.json'), JSON.stringify({ version: 1,
    root: options.state.root, buildId: 'build-old', sourceCommit: OLD_COMMIT }), { mode: 0o600 });
  const before = await snapshot(options.cache);
  const { service, calls } = counterService(options, () => { throw Error('runner must not start'); });
  // Avoid unrelated artifact-version hashing, while exercising the real missing
  // pending-record readOnly branch (not merely the missing-pointer early return).
  service.projectionVersion = Promise.resolve('fixture-projection-version');
  service.planIdentity = async (root, commit) => { assert.equal(root, options.state.root); assert.equal(commit, options.state.desiredCommit); return 'fixture-plan-identity'; };
  const originalRefresh = service.refreshProjection.bind(service), controller = new AbortController();
  let refreshCalls = 0, prepareCalls = 0;
  service.refreshProjection = async (state, config) => {
    refreshCalls++;
    assert.equal(state, options.state);
    assert.deepEqual(config, { readOnly: true, signal: controller.signal });
    assert.equal(config.signal, controller.signal, 'the caller signal reaches the real read-only projection');
    return originalRefresh(state, config);
  };
  const originalPrepare = service.prepare.bind(service);
  service.prepare = async (...args) => { prepareCalls++; return originalPrepare(...args); };
  assert.equal(await service.estimatePlan(options.state, SELECTION, 'update', { signal: controller.signal }), null);
  controller.abort();
  await assert.rejects(service.estimatePlan(options.state, SELECTION, 'update', { signal: controller.signal }), { name: 'AbortError' });
  assert.equal(refreshCalls, 1);
  assert.equal(prepareCalls, 0);
  assert.equal(calls.runner, 0);
  assert.equal(calls.llm, 0);
  assert.deepEqual(await snapshot(options.cache), before);
  assert.equal(options.state.pendingProjection, undefined);
  assert.equal(service.projectionJobs.size, 0); // reached real record lookup, not an early return
});
