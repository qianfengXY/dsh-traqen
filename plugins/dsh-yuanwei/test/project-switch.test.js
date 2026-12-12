import test from 'node:test';
import assert from 'node:assert/strict';
import * as fs from 'node:fs/promises';
import fsSync from 'node:fs';
import childProcess from 'node:child_process';
import { syncBuiltinESMExports } from 'node:module';
import os from 'node:os';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { WorkspaceEngine, git, renderGraph, runPython } from '../core.js';

const PACKAGE = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const CONTROL_NAMES = ['arm', 'need-reader', 'ready', 'native-conflict.json'];
const delay = milliseconds => new Promise(resolve => setTimeout(resolve, milliseconds));

function ownedChild(root, name) {
  assert.ok(CONTROL_NAMES.includes(name));
  const target = path.resolve(root, name);
  assert.equal(path.dirname(target), root);
  return target;
}
async function absent(target) {
  try { await fs.lstat(target); return false; }
  catch (error) { if (error.code === 'ENOENT') return true; throw error; }
}
async function clearControl(root) {
  assert.equal(await fs.realpath(root), root);
  for (const name of CONTROL_NAMES) {
    const target = ownedChild(root, name);
    if (await absent(target)) continue;
    assert.equal(await fs.realpath(target), target);
    assert.ok((await fs.lstat(target)).isFile());
    await fs.unlink(target);
  }
}
async function waitControl(root, name, accept, finished = () => false) {
  const target = ownedChild(root, name), deadline = Date.now() + 5000;
  while (Date.now() < deadline) {
    if (!await absent(target)) {
      assert.equal(await fs.realpath(target), target);
      assert.ok((await fs.stat(target)).size <= 1024);
      const text = await fs.readFile(target, 'ascii');
      if (accept(text)) return text;
    }
    assert.equal(finished(), false, 'owned bridge exited before the expected control handshake');
    await delay(5);
  }
  assert.fail('owned bridge control handshake exceeded its bounded wait');
}

function hookSource(packageDirectory, controlDirectory) {
  // The hook never reads frame locals, source/configuration contents, or error
  // text. It only coordinates an existing stage call and observes numeric OS
  // errors during that one call. It does not replace os.replace or fake errors.
  return `import json, os, runpy, sys, time
from pathlib import Path

_PACKAGE = Path(${JSON.stringify(packageDirectory)}).resolve()
_CONTROL = Path(${JSON.stringify(controlDirectory)}).resolve()

def _canonical(value):
    return os.path.normcase(os.path.realpath(value))

def _install():
    if not sys.argv or _canonical(sys.argv[0]) != _canonical(_PACKAGE / 'analysis_bridge.py'):
        return
    sys.path.insert(0, str(_PACKAGE))
    import stage_events
    if _canonical(stage_events.__file__) != _canonical(_PACKAGE / 'stage_events.py'):
        return
    atomic_module = sys.modules.get('atomic_io')
    if atomic_module is not None and _canonical(atomic_module.__file__) != _canonical(_PACKAGE / 'atomic_io.py'):
        return
    original = stage_events.stage
    trusted_errors = {_canonical(_PACKAGE / 'stage_events.py'), _canonical(_PACKAGE / 'atomic_io.py')}

    def controlled_stage(directory, name, state):
        arm = _CONTROL / 'arm'
        if name != 'page' or state != 'done' or not arm.is_file():
            return original(directory, name, state)
        if arm.is_symlink() or arm.resolve(strict=True) != arm or arm.parent != _CONTROL:
            raise RuntimeError('Owned control marker changed')
        arm.unlink()
        (_CONTROL / 'need-reader').write_text('1', encoding='ascii')
        deadline = time.monotonic() + 5.0
        while not (_CONTROL / 'ready').is_file():
            if time.monotonic() >= deadline:
                raise RuntimeError('Owned reader handshake timed out')
            time.sleep(0.005)
        recorded = False
        def observe(frame, event, argument):
            nonlocal recorded
            if (event == 'exception' and not recorded and
                    isinstance(argument[1], PermissionError) and
                    _canonical(frame.f_code.co_filename) in trusted_errors):
                error = argument[1]
                number, native = error.errno, getattr(error, 'winerror', None)
                value = {'errno': number if type(number) is int else None,
                         'winerror': native if type(native) is int else None}
                with (_CONTROL / 'native-conflict.json').open('x', encoding='ascii') as stream:
                    json.dump(value, stream, separators=(',', ':'))
                recorded = True
            return observe
        previous = sys.gettrace()
        sys.settrace(observe)
        try:
            return original(directory, name, state)
        finally:
            sys.settrace(previous)
    stage_events.stage = controlled_stage

if len(sys.argv) < 2 or _canonical(sys.argv[1]) != _canonical(_PACKAGE / 'analysis_bridge.py'):
    raise SystemExit('Owned canonical bridge required')
sys.argv = sys.argv[1:]
_install()
runpy.run_path(str(_PACKAGE / 'analysis_bridge.py'), run_name='__main__')
`;
}

function ownedBridgeSpawn(spawn, canonicalBridge, wrapper) {
  return (command, args, options) => {
    if (!/^(?:python(?:\d+(?:\.\d+)*)?|py)(?:\.exe)?$/i.test(path.basename(command)) || !Array.isArray(args)) return spawn(command, args, options);
    let index = 0;
    while (index < args.length) {
      if (['-3', '-B', '-E', '-s', '-S', '-I', '-u'].includes(args[index])) { index++; continue; }
      if (args[index] === '-X' && args[index + 1] === 'utf8') { index += 2; continue; }
      break;
    }
    // Only the first script argument, never a later argument, basename, -c, or -m.
    if (typeof args[index] !== 'string' || args[index].startsWith('-') || path.resolve(args[index]) !== canonicalBridge) return spawn(command, args, options);
    for (const file of [canonicalBridge, wrapper]) {
      const info = fsSync.lstatSync(file);
      assert.equal(fsSync.realpathSync(file), file); assert.ok(info.isFile() && !info.isSymbolicLink()); assert.equal(info.nlink, 1);
      if (typeof process.getuid === 'function') assert.equal(info.uid, process.getuid());
    }
    assert.ok(!Object.keys(options.env ?? {}).some(key => key.toUpperCase() === 'PYTHONPATH'), 'production environment scrub remains intact');
    return spawn(command, [...args.slice(0, index), wrapper, canonicalBridge, ...args.slice(index + 1)], options);
  };
}

async function syntheticRepo(directory, className) {
  await fs.mkdir(path.join(directory, 'src/main/java'), { recursive: true });
  await fs.writeFile(path.join(directory, 'pom.xml'), '<project/>\n');
  await fs.writeFile(path.join(directory, 'src/main/java', `${className}.java`),
    `package owned;\nimport org.springframework.web.bind.annotation.*;\n@RestController\nclass ${className} {\n@GetMapping("/${className}")\npublic String route() { return "${className}"; }\n}\n`);
  await git(directory, 'init', '-q');
  await git(directory, 'config', 'user.name', 'Owned Synthetic Fixture');
  await git(directory, 'config', 'user.email', 'owned-fixture@localhost');
  await git(directory, 'add', 'pom.xml', `src/main/java/${className}.java`);
  await git(directory, 'commit', '-qm', 'owned synthetic initial commit');
  return fs.realpath(directory);
}

async function removeOwnedFixture(directory, base) {
  // Validate the exact absolute cleanup root before any chmod/removal. Never
  // follow links while making our own immutable snapshot files removable.
  assert.equal(await fs.realpath(directory), directory);
  assert.equal(path.dirname(directory), base);
  assert.ok(path.basename(directory).startsWith('yuanwei-owned-project-switch-'));
  const writable = async target => {
    const relative = path.relative(directory, target);
    assert.ok(relative === '' || (!path.isAbsolute(relative) && relative !== '..' && !relative.startsWith('..' + path.sep)));
    const stat = await fs.lstat(target);
    if (stat.isSymbolicLink()) return;
    await fs.chmod(target, stat.isDirectory() ? 0o700 : 0o600);
    if (stat.isDirectory()) for (const name of await fs.readdir(target)) await writable(path.join(target, name));
  };
  await writable(directory);
  assert.equal(await fs.realpath(directory), directory);
  await fs.rm(directory, { recursive: true, force: true });
}

test('owned bridge spawn interception targets only the canonical first Python script argument', async t => {
  const base = await fs.realpath(os.tmpdir()), directory = await fs.mkdtemp(path.join(base, 'yuanwei-owned-project-switch-'));
  t.after(() => removeOwnedFixture(directory, base));
  const canonical = await fs.realpath(path.join(PACKAGE, 'analysis_bridge.py')), wrapper = path.join(directory, 'wrapper.py');
  await fs.writeFile(wrapper, '# inert fixture; never executed\n', { mode: 0o600 });
  const calls = [], spawn = ownedBridgeSpawn((...args) => { calls.push(args); return 'not-a-child'; }, canonical, wrapper), options = { env: {} };
  const args = ['-3', '-X', 'utf8', '-B', canonical, 'render', '--mode', 'code'];
  assert.equal(spawn('python3', args, options), 'not-a-child');
  assert.deepEqual(calls.at(-1), ['python3', ['-3', '-X', 'utf8', '-B', wrapper, canonical, 'render', '--mode', 'code'], options]);
  const foreign = path.join(directory, 'analysis_bridge.py');
  for (const candidate of [[foreign, canonical], ['-c', canonical], ['-m', 'analysis_bridge'], ['-X', 'other', canonical]]) {
    spawn('python3', candidate, options); assert.equal(calls.at(-1)[1], candidate, 'unowned invocation is not rewritten');
  }
  spawn('node', [canonical], options); assert.deepEqual(calls.at(-1), ['node', [canonical], options]);
  assert.throws(() => spawn('python3', [canonical], { env: { PYTHONPATH: '/must-not-reenable' } }), /scrub remains intact/);
});

test('owned A→B→A→B→A code-only engine switch survives an actual held stage reader without retrying the analysis', { timeout: 120000 }, async t => {
  const base = await fs.realpath(os.tmpdir());
  const directory = await fs.mkdtemp(path.join(base, 'yuanwei-owned-project-switch-'));
  const control = path.join(directory, 'control'), hooks = path.join(directory, 'hooks');
  const cacheRoot = path.join(directory, 'cache'), states = [], nativeConflicts = [];
  let spawnHook;
  let engine, modelSelections = 0, modelOperations = 0, builds = 0, renders = 0, heldReaders = 0;
  const abort = () => engine?.dispose();
  t.signal.addEventListener('abort', abort, { once: true });
  try {
    await fs.mkdir(control); await fs.mkdir(hooks);
    assert.equal(await fs.realpath(control), control);
    const packageDirectory = await fs.realpath(PACKAGE);
    const wrapper = path.join(hooks, 'owned-stage-wrapper.py');
    await fs.writeFile(wrapper, hookSource(packageDirectory, control), { mode: 0o600 });
    spawnHook = t.mock.method(childProcess, 'spawn', ownedBridgeSpawn(childProcess.spawn, path.join(packageDirectory, 'analysis_bridge.py'), wrapper));
    syncBuiltinESMExports();

    // A same-basename script outside the canonical package must not activate
    // the hook, even when it calls the real stage function and an arm exists.
    const untrusted = path.join(directory, 'untrusted'), guardOutput = path.join(directory, 'guard-output');
    await fs.mkdir(untrusted); await fs.mkdir(guardOutput);
    const fakeBridge = path.join(untrusted, 'analysis_bridge.py');
    await fs.writeFile(fakeBridge,
      `import sys\nsys.path.insert(0, ${JSON.stringify(packageDirectory)})\nfrom stage_events import stage\nstage(sys.argv[1], 'page', 'done')\n`);
    await fs.writeFile(ownedChild(control, 'arm'), '1');
    await runPython(['-B', fakeBridge, guardOutput], { timeout: 10000 });
    assert.equal(await absent(ownedChild(control, 'need-reader')), true);
    assert.equal(await fs.readFile(ownedChild(control, 'arm'), 'ascii'), '1');
    assert.equal(JSON.parse(await fs.readFile(path.join(guardOutput, 'stage-events.json'), 'utf8')).stages[0].state, 'done');
    await clearControl(control);

    const rootA = await syntheticRepo(path.join(directory, '工程-A'), 'OwnedSwitchA');
    const rootB = await syntheticRepo(path.join(directory, 'repo-B'), 'OwnedSwitchB');
    const workspace = { id: 'owned-switch-workspace', title: 'Owned Synthetic Switch', path: rootA };
    const forbiddenModel = () => { modelSelections++; throw Error('code-only fixture must not select a model'); };
    let currentRun = 0;
    const controlledRender = async (args, result) => {
      renders++;
      assert.equal(args.mode, 'code');
      if (!(args.root === rootA && (currentRun === 2 || currentRun === 4))) return renderGraph(args, result);
      heldReaders++;
      await clearControl(control);
      await fs.writeFile(ownedChild(control, 'arm'), '1');
      let finished = false, reader, coordinationError, renderingError, rendered;
      const rendering = renderGraph(args, result);
      void rendering.then(() => { finished = true; }, () => { finished = true; });
      try {
        await waitControl(control, 'need-reader', text => text === '1', () => finished);
        const build = path.resolve(args.cache, result.buildId), target = path.join(build, 'stage-events.json');
        assert.equal(path.dirname(build), args.cache);
        assert.match(result.buildId, /^build-[a-zA-Z0-9-]+$/);
        assert.equal(await fs.realpath(target), target);
        reader = await fs.open(target, 'r'); // Actual Node reader: no simulated OS failure.
        const metadata = JSON.parse(await fs.readFile(target, 'utf8'));
        assert.equal(metadata.stages.find(row => row.id === 'page').state, 'running');
        await fs.writeFile(ownedChild(control, 'ready'), '1');
        if (process.platform === 'win32') {
          // Wait for evidence of the first real denial before starting the
          // 60ms release delay, so OS scheduling cannot evade the conflict.
          const text = await waitControl(control, 'native-conflict.json', value => {
            try { const parsed = JSON.parse(value); return Object.keys(parsed).length === 2 && Number.isInteger(parsed.errno) && Number.isInteger(parsed.winerror); }
            catch { return false; }
          }, () => finished);
          const conflict = JSON.parse(text);
          assert.ok([5, 32, 33].includes(conflict.winerror));
          nativeConflicts.push(conflict);
        }
        await delay(60);
      } catch (error) { coordinationError = error; }
      finally { await reader?.close(); }
      try { rendered = await rendering; } catch (error) { renderingError = error; }
      if (coordinationError) throw coordinationError;
      if (renderingError) throw renderingError;
      if (process.platform !== 'win32') assert.equal(await absent(ownedChild(control, 'native-conflict.json')), true);
      assert.equal(await absent(ownedChild(control, 'arm')), true);
      assert.equal(JSON.parse(await fs.readFile(path.join(args.cache, result.buildId, 'stage-events.json'), 'utf8')).stages.find(row => row.id === 'page').state, 'done');
      return rendered;
    };
    engine = new WorkspaceEngine({ cacheRoot, render: controlledRender });
    engine.selectModel = forbiddenModel;
    engine.ai = {
      draft() { modelOperations++; throw Error('owned code-only fixture forbids model work'); },
      updatePending() { modelOperations++; throw Error('owned code-only fixture forbids model work'); },
    };
    const build = engine.build;
    engine.build = async (...args) => { builds++; return build(...args); };
    await engine.init();
    let commonCache;
    const previousHTML = new Map(), publishedBuilds = new Set();
    for (const [index, root] of [rootA, rootB, rootA, rootB, rootA].entries()) {
      currentRun = index;
      const state = index === 0 ? await engine.ensure(workspace) : await engine.bind(workspace, root);
      states.push(state);
      assert.equal(state.root, root);
      if (commonCache === undefined) commonCache = state.cache;
      assert.equal(state.cache, commonCache, 'one workspace must retain one cache across binds');
      assert.equal(state.graphPath, null, 'a different-root pointer must not restore another project graph');
      const preview = await engine.preview(state, forbiddenModel, false, false);
      assert.equal(preview.willCallModel, false);
      assert.equal(preview.generateFeatures, false);
      await engine.analyze(state, forbiddenModel, preview.confirmation);
      while (state.running) await state.task;
      assert.equal(state.analysis.state, 'ready', state.analysis.error?.message ?? 'owned analysis did not finish ready');
      assert.equal(state.analysis.willCallModel, false);
      assert.equal(state.analysis.codePublished, true);
      assert.equal(modelSelections, 0); assert.equal(modelOperations, 0);
      const pointer = JSON.parse(await fs.readFile(path.join(state.cache, 'last-good.json'), 'utf8'));
      assert.equal(pointer.root, root); assert.equal(pointer.gitRoot, root);
      assert.equal(pointer.buildId, state.buildId); assert.equal(pointer.analyzedCommit, state.desiredCommit);
      assert.equal(pointer.analysis.state, 'ready');
      assert.equal(path.dirname(state.graphPath), path.join(state.cache, pointer.buildId));
      assert.equal(publishedBuilds.has(pointer.buildId), false);
      publishedBuilds.add(pointer.buildId);
      const proof = JSON.parse(await fs.readFile(path.join(state.cache, pointer.buildId, 'snapshot-source.json'), 'utf8'));
      assert.deepEqual(proof, { version: 1, root, commit: state.desiredCommit });
      const graph = JSON.parse(await fs.readFile(path.join(state.cache, pointer.buildId, 'index.json'), 'utf8'));
      const expected = root === rootA ? 'OwnedSwitchA' : 'OwnedSwitchB', forbidden = root === rootA ? 'OwnedSwitchB' : 'OwnedSwitchA';
      assert.ok(graph.nodes.some(node => node.id.includes(expected)));
      assert.ok(graph.nodes.every(node => !node.id.includes(forbidden)));
      const html = await fs.readFile(state.graphPath, 'utf8'); assert.ok(html.length > 0);
      for (const [file, contents] of previousHTML) assert.equal(await fs.readFile(file, 'utf8'), contents);
      previousHTML.set(state.graphPath, html);
      assert.equal(await absent(path.join(state.cache, 'ai-last-good.json')), true);
      const stages = JSON.parse(await fs.readFile(path.join(state.cache, state.buildId, 'stage-events.json'), 'utf8'));
      assert.equal(stages.stages.find(row => row.id === 'page').state, 'done');
      assert.equal((await fs.readdir(path.join(state.cache, state.buildId))).some(name => /^stage-events\.json\..+\.tmp$/.test(name)), false);
    }
    assert.equal(builds, 5); assert.equal(renders, 5); assert.equal(heldReaders, 2);
    assert.equal(modelSelections, 0); assert.equal(modelOperations, 0);
    assert.equal(nativeConflicts.length, process.platform === 'win32' ? 2 : 0);
  } finally {
    engine?.dispose();
    await Promise.allSettled(states.map(state => state.task));
    spawnHook?.mock.restore(); syncBuiltinESMExports();
    t.signal.removeEventListener('abort', abort);
    await removeOwnedFixture(directory, base);
  }
});
