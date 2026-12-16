import { sameOpen } from '../open-identity.js';
import {assertPrivateFile,assertNoReparseTree,ensurePrivateDirectory,checkedWindowsRoot} from '../private-cache.js';
import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import { constants } from 'node:fs';
import os from 'node:os';
import path from 'node:path';
import { execFileSync } from 'node:child_process';
import { stagePreparedAssets } from '../prepared-assets.js';

const PROOFS = ['index.json', 'snapshot-source.json', 'fingerprints.json',
  'file-facts.json', 'fingerprints-manifest.json'];
const PREVIOUS_PROOFS = ['previous-fingerprints.json', 'previous-file-facts.json',
  'previous-fingerprints-manifest.json'];
const SAFE_ERROR = '准备资产复制失败';
async function noLinks(file, root) {
  assert.ok(file === root || file.startsWith(root + path.sep));
  for (let current = file; ; current = path.dirname(current)) {
    const stat = await fs.lstat(current).catch(error => {
      if (error.code === 'ENOENT') return null;
      throw error;
    });
    if (stat?.isSymbolicLink()) throw Error('private path: ' + current);
    if (current === root) return file;
  }
}
async function fixture(t) {
  const cacheRoot = checkedWindowsRoot(await fs.mkdtemp(path.join(os.tmpdir(), 'prepared-assets-')));
  if(process.platform==='win32')ensurePrivateDirectory(cacheRoot);
  t.after(() => fs.rm(cacheRoot, { recursive: true, force: true }));
  const source = path.join(cacheRoot, 'published'), destination = path.join(cacheRoot, 'new-build');
  await fs.mkdir(path.join(source, 'snapshot', 'src', 'nested'), { recursive: true, mode: 0o700 });
  for (const name of PROOFS) await fs.writeFile(path.join(source, name), JSON.stringify({ proof: name }), { mode: 0o600 });
  await fs.writeFile(path.join(source, 'snapshot', 'src', 'Main.java'), 'class Main {}\n');
  await fs.writeFile(path.join(source, 'snapshot', 'src', 'nested', 'Other.java'), 'class Other {}\n');
  await fs.writeFile(path.join(source, 'snapshot', 'secret.properties'), 'must not read');
  await fs.writeFile(path.join(source, 'jvm-home'), '/private/jdk');
  await fs.mkdir(path.join(source, 'fact-files'));
  await fs.writeFile(path.join(source, 'fact-files', 'extra.json'), '{}');
  await fs.writeFile(path.join(source, 'config.json'), '{"secret":"private"}');
  return { cacheRoot, source, destination, noLinks };
}
async function rejected(options) {
  await assert.rejects(stagePreparedAssets(options), error => {
    assert.equal(error.constructor, Error);
    assert.equal(error.message, SAFE_ERROR);
    assert.equal(error.cause, undefined);
    return true;
  });
}
async function tree(root) {
  const result = {};
  async function walk(file, relative) {
    const stat = await fs.lstat(file, { bigint: true });
    result[relative] = { ino: stat.ino, mode: stat.mode, size: stat.size,
      mtime: stat.mtimeNs, ctime: stat.ctimeNs, nlink: stat.nlink };
    if (stat.isDirectory()) for (const name of (await fs.readdir(file)).sort()) await walk(path.join(file, name), path.posix.join(relative, name));
    else result[relative].bytes = await fs.readFile(file);
  }
  await walk(root, '.');
  return result;
}

test('complete optional previous proof bundle copies independently without old raw assets', async t => {
  const options = await fixture(t);
  for (const name of PREVIOUS_PROOFS) await fs.writeFile(path.join(options.source, name), JSON.stringify({ oldProof: name }));
  await fs.writeFile(path.join(options.source, 'previous-index.json'), 'do not copy');
  await fs.mkdir(path.join(options.source, 'previous-snapshot'));
  const before = await tree(options.source);
  await stagePreparedAssets(options);
  assert.deepEqual(await tree(options.source), before);
  for (const name of PREVIOUS_PROOFS) {
    const target = path.join(options.destination, name);
    assert.deepEqual(await fs.readFile(target), before[name].bytes);
    const stat = await fs.stat(target, { bigint: true });
    assert.notEqual(stat.ino, before[name].ino);
    if(process.platform==='win32')assert.ok(assertPrivateFile(target));
    else assert.equal(stat.mode & 0o777n, 0o600n);
    assert.equal(stat.nlink, 1n);
  }
  for (const name of ['previous-index.json', 'previous-snapshot']) {
    await assert.rejects(fs.lstat(path.join(options.destination, name)), { code: 'ENOENT' });
  }
});

for (let mask = 1; mask < 7; mask++) test(`partial previous proof bundle ${mask} rejects`, async t => {
  const options = await fixture(t);
  for (let i = 0; i < PREVIOUS_PROOFS.length; i++) {
    if (mask & (1 << i)) await fs.writeFile(path.join(options.source, PREVIOUS_PROOFS[i]), '{}');
  }
  await rejected(options);
  await assert.rejects(fs.lstat(options.destination), { code: 'ENOENT' });
});

for (const kind of ['symlink', 'hardlink']) test(`previous proof ${kind} rejects`, async t => {
  const options = await fixture(t);
  for (const name of PREVIOUS_PROOFS.slice(1)) await fs.writeFile(path.join(options.source, name), '{}');
  await fs[kind === 'symlink' ? 'symlink' : 'link'](path.join(options.source, 'index.json'),
    path.join(options.source, PREVIOUS_PROOFS[0]));
  await rejected(options);
});

test('copies all required proofs and complete Java tree, without changing published source', async t => {
  const options = await fixture(t), before = await tree(options.source);
  assert.equal(await stagePreparedAssets(options), undefined);
  assert.deepEqual(await tree(options.source), before);
  const copied = await tree(options.destination);
  assert.deepEqual(Object.keys(copied).sort(), ['.', ...PROOFS, 'snapshot', 'snapshot/src',
    'snapshot/src/Main.java', 'snapshot/src/nested', 'snapshot/src/nested/Other.java'].sort());
  for (const [name, value] of Object.entries(copied)) {
    if(process.platform==='win32') { if(name==='.')assert.ok(assertNoReparseTree(options.cacheRoot,options.destination)); }
    else assert.equal(Number(value.mode & 0o777n), value.bytes ? 0o600 : 0o700);
    assert.notEqual(value.ino, before[name].ino);
    if (value.bytes) { assert.deepEqual(value.bytes, before[name].bytes); assert.equal(value.nlink, 1n); }
  }
});

for (const name of [...PROOFS, 'snapshot']) test(`missing mandatory ${name} rejects`, async t => {
  const options = await fixture(t);
  // Resolved fixture-owned target only.
  await fs.rm(path.join(options.source, name), { recursive: true });
  await rejected(options);
});

for (const kind of ['symlink', 'hardlink']) for (const relative of ['index.json', 'snapshot/src/Main.java', 'snapshot/secret.properties']) {
  test(`${kind} at ${relative} rejects, even non-Java links`, async t => {
    const options = await fixture(t), file = path.join(options.source, relative);
    const other = path.join(options.cacheRoot, 'link-target');
    await fs.writeFile(other, 'private');
    await fs.unlink(file);
    await fs[kind === 'symlink' ? 'symlink' : 'link'](other, file);
    await rejected(options);
  });
}

test('directory symlink in snapshot rejects', async t => {
  const options = await fixture(t);
  await fs.symlink(options.cacheRoot, path.join(options.source, 'snapshot', 'linked'));
  await rejected(options);
});

test('nonordinary snapshot entry rejects without opening it', async t => {
  const options = await fixture(t);
  if(process.platform==='win32'){
    const pipe=path.join(options.source,'snapshot','pipe.txt'),original=fs.lstat;
    await fs.writeFile(pipe,'');let observed=false;
    t.mock.method(fs,'lstat',async (file,...args)=>{
      const stat=await original(file,...args);
      if(file===pipe){observed=true;stat.isFile=()=>false;}
      return stat;
    });
    await rejected(options);assert.ok(observed);return;
  }
  execFileSync('mkfifo', [path.join(options.source, 'snapshot', 'pipe.txt')]);
  await rejected(options);
});

test('foreign ownership rejects', async t => {
  const options = await fixture(t), original = fs.lstat;
  if(process.platform==='win32'){
    const proof=path.join(options.source,'index.json');
    execFileSync(path.join(process.env.SystemRoot,'System32','icacls.exe'),[proof,'/grant','*S-1-1-0:(R)'],{stdio:'pipe'});
    assert.throws(()=>assertPrivateFile(proof),/ACL/);await rejected(options);return;
  }
  const file = path.join(options.source, 'snapshot', 'secret.properties');
  fs.lstat = async (value, ...args) => {
    const stat = await original(value, ...args);
    if (value === file) stat.uid = typeof stat.uid === 'bigint' ? stat.uid + 1n : stat.uid + 1;
    return stat;
  };
  try { await rejected(options); } finally { fs.lstat = original; }
});

test('ordinary non-Java files are never opened or read', async t => {
  const options = await fixture(t), originalOpen = fs.open, originalRead = fs.readFile;
  const skipped = path.join(options.source, 'snapshot', 'secret.properties');
  fs.open = async (file, ...args) => { assert.notEqual(file, skipped); return originalOpen(file, ...args); };
  fs.readFile = async (file, ...args) => { assert.notEqual(file, skipped); return originalRead(file, ...args); };
  try { await stagePreparedAssets(options); } finally { fs.open = originalOpen; fs.readFile = originalRead; }
});

test('existing destination is not merged or overwritten', async t => {
  const options = await fixture(t);
  await fs.mkdir(options.destination);
  await fs.writeFile(path.join(options.destination, 'index.json'), 'keep me');
  const before = await tree(options.destination);
  await rejected(options);
  assert.deepEqual(await tree(options.destination), before);
});

test('source mutation after an earlier copy rejects at final validation', async t => {
  const options = await fixture(t);
  const check = options.noLinks;
  let changed = false;
  options.noLinks = async (file, root) => {
    if (!changed && file === path.join(options.destination, 'snapshot', 'src', 'Main.java')) {
      changed = true;
      await fs.appendFile(path.join(options.source, 'index.json'), 'mutated');
    }
    return check(file, root);
  };
  await rejected(options);
  assert.equal(changed, true);
});

test('leaf replacement between lstat and open is rejected by fd identity', async t => {
  const options = await fixture(t), original = fs.open;
  const source = path.join(options.source, 'index.json');
  let changed = false;
  fs.open = async (file, ...args) => {
    if (file === source && !changed) {
      changed = true;
      await fs.rename(source, source + '.original');
      await fs.writeFile(source, 'replaced');
    }
    return original(file, ...args);
  };
  try { await rejected(options); } finally { fs.open = original; }
  assert.equal(changed, true);
});

test('leaf symlink race cannot be followed by source open', async t => {
  const options = await fixture(t), original = fs.open;
  const source = path.join(options.source, 'index.json');
  let changed = false;
  fs.open = async (file, flags, ...args) => {
    if (file === source && !changed) {
      changed = true;
      if(constants.O_NOFOLLOW)assert.ok(flags & constants.O_NOFOLLOW);
      await fs.rename(source, source + '.original');
      await fs.symlink(source + '.original', source);
    }
    return original(file, flags, ...args);
  };
  try { await rejected(options); } finally { fs.open = original; }
});

test('copy uses bounded reads and detects mutation during reading', async t => {
  const options = await fixture(t), original = fs.open;
  const source = path.join(options.source, 'index.json');
  await fs.writeFile(source, Buffer.alloc(150_000, 65));
  let reads = 0;
  fs.open = async (file, ...args) => {
    const handle = await original(file, ...args);
    if (file === source) {
      const read = handle.read.bind(handle);
      handle.read = async (buffer, offset, length, position) => {
        assert.ok(buffer.length <= 65536 && length <= 65536);
        const result = await read(buffer, offset, length, position);
        if (++reads === 2) await fs.appendFile(source, 'mutation');
        return result;
      };
    }
    return handle;
  };
  try { await rejected(options); } finally { fs.open = original; }
  assert.ok(reads >= 2);
});

test('unrelated sibling build directory mtime/nlink changes are allowed', async t => {
  const options = await fixture(t), check = options.noLinks;
  let changed = false;
  options.noLinks = async (file, root) => {
    if (!changed && file === path.join(options.destination, 'index.json')) {
      changed = true;
      await fs.mkdir(path.join(options.cacheRoot, 'unrelated-build'));
    }
    return check(file, root);
  };
  await stagePreparedAssets(options);
  assert.equal(changed, true);
});

test('injected ancestor policy and errors are respected and sanitized', async t => {
  const options = await fixture(t);
  options.noLinks = async () => { throw new Error('/private/config: sensitive'); };
  await rejected(options);
  await rejected({ ...options, source: path.dirname(options.cacheRoot) });
});

test('snapshot additions during copy reject as a changed tree', async t => {
  const options = await fixture(t), check = options.noLinks;
  let changed = false;
  options.noLinks = async (file, root) => {
    if (!changed && file === path.join(options.destination, 'index.json')) {
      changed = true;
      await fs.writeFile(path.join(options.source, 'snapshot', 'New.java'), 'class New {}');
    }
    return check(file, root);
  };
  await rejected(options);
});

test('destination leaf race does not overwrite the existing entry', async t => {
  const options = await fixture(t), original = fs.open;
  const target = path.join(options.destination, 'index.json');
  let changed = false;
  fs.open = async (file, ...args) => {
    if (file === target && !changed) {
      changed = true;
      await fs.writeFile(target, 'keep race winner');
    }
    return original(file, ...args);
  };
  try { await rejected(options); } finally { fs.open = original; }
  assert.equal(await fs.readFile(target, 'utf8'), 'keep race winner');
});

// Execute the same implementation with explicit platform dependencies. This is
// not a native Windows test: the ACL helper is a spy and no subprocess is run.
async function windowsSimulation(t, { nativeCheck = () => {}, filesystem = fs } = {}) {
  const options = await fixture(t);
  options.cacheRoot = await fs.realpath(options.cacheRoot);
  options.source = path.join(options.cacheRoot, 'published');
  options.destination = path.join(options.cacheRoot, 'new-build');
  const source = await fs.readFile(new URL('../prepared-assets.js', import.meta.url), 'utf8');
  assert.match(source, /import \{ assertPrivateFile, checkedWindowsRoot \} from '\.\/private-cache\.js'/);
  assert.match(source, /constants\.O_NOFOLLOW \?\? 0/);
  assert.match(source, /constants\.O_NONBLOCK \?\? 0/);
  const body = source.replaceAll('\r\n', '\n').replace(/^import .*;\n/gm, '').replace('export async function', 'async function');
  const stage = new Function('sameOpen', 'fs', 'constants', 'path', 'process', 'assertPrivateFile', 'checkedWindowsRoot', 'samePath',
    body + '\nreturn stagePreparedAssets;')(sameOpen, filesystem,
    { ...constants, O_NOFOLLOW: undefined, O_NONBLOCK: undefined }, path,
    { platform: 'win32' }, nativeCheck, path.resolve, (a, b) => path.resolve(a) === path.resolve(b));
  return { options, stage };
}

test('simulated Windows without getuid/NOFOLLOW uses native file checks and stages assets', async t => {
  const checked = new Set();
  const { options, stage } = await windowsSimulation(t, { nativeCheck: file => checked.add(file) });
  await stage(options);
  for (const relative of [...PROOFS, 'snapshot/src/Main.java', 'snapshot/src/nested/Other.java']) {
    assert.ok(checked.has(path.join(options.source, relative)));
    assert.ok(checked.has(path.join(options.destination, relative)));
  }
  assert.ok(checked.has(path.join(options.source, 'snapshot', 'secret.properties')));
  assert.deepEqual(await fs.readFile(path.join(options.destination, 'index.json')),
    await fs.readFile(path.join(options.source, 'index.json')));
});

test('simulated Windows native file rejection is sanitized before source opens', async t => {
  let opens = 0;
  const { options, stage } = await windowsSimulation(t, {
    nativeCheck: () => { throw Error('private native ACL details'); },
    filesystem: { ...fs, open: async (...args) => { opens++; return fs.open(...args); } },
  });
  await assert.rejects(stage(options), { message: SAFE_ERROR });
  assert.equal(opens, 0);
});

test('simulated Windows checks fd identity before reading without NOFOLLOW', async t => {
  let reads = 0, replaced = false;
  const filesystem = { ...fs, open: async (file, ...args) => {
    if (path.basename(file) === 'index.json' && path.basename(path.dirname(file)) === 'published' && !replaced) {
      replaced = true;
      await fs.rename(file, file + '.old');
      await fs.writeFile(file, 'replacement');
    }
    const handle = await fs.open(file, ...args), read = handle.read.bind(handle);
    handle.read = (...values) => { reads++; return read(...values); };
    return handle;
  } };
  const { options, stage } = await windowsSimulation(t, { filesystem });
  await assert.rejects(stage(options), { message: SAFE_ERROR });
  assert.equal(replaced, true);
  assert.equal(reads, 0);
});

test('simulated Windows canonical-directory mismatch fails closed', async t => {
  const filesystem = { ...fs, realpath: async file => {
    const canonical = await fs.realpath(file);
    return path.basename(file) === 'snapshot' ? canonical + '-redirect' : canonical;
  } };
  const { options, stage } = await windowsSimulation(t, { filesystem });
  await assert.rejects(stage(options), { message: SAFE_ERROR });
});

test('multiple bounded chunks and empty Java files copy exactly', async t => {
  const options = await fixture(t), original = fs.open;
  const source = path.join(options.source, 'snapshot', 'Large.java');
  const bytes = Buffer.alloc(150_000, 65);
  await fs.writeFile(source, bytes);
  await fs.writeFile(path.join(options.source, 'snapshot', 'Empty.java'), '');
  let reads = 0;
  fs.open = async (file, ...args) => {
    const handle = await original(file, ...args);
    if (file === source) {
      const read = handle.read.bind(handle);
      handle.read = (...values) => {
        assert.ok(values[0].length <= 65536 && values[2] <= 65536);
        reads++;
        return read(...values);
      };
    }
    return handle;
  };
  try { await stagePreparedAssets(options); } finally { fs.open = original; }
  assert.ok(reads >= 4);
  assert.deepEqual(await fs.readFile(path.join(options.destination, 'snapshot', 'Large.java')), bytes);
  assert.equal((await fs.stat(path.join(options.destination, 'snapshot', 'Empty.java'))).size, 0);
});
