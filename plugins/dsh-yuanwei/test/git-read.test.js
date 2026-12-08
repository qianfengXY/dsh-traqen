import {tmpdir as releaseTmpdir} from 'node:os';import {realpathSync as releaseRealpath} from 'node:fs';
import test from 'node:test';
import assert from 'node:assert/strict';
import * as fs from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import { execFileSync } from 'node:child_process';
import { run, validateRoot, WorkspaceEngine } from '../core.js';
import { nullDevice } from '../platform.js';
const packageRoot = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..');
const base = path.join(releaseRealpath(releaseTmpdir()), 'traqen-git-tests');
const env = { ...Object.fromEntries(Object.entries(process.env).filter(([key]) => !key.startsWith('GIT_'))), GIT_CONFIG_NOSYSTEM: '1', GIT_CONFIG_GLOBAL: nullDevice() };
const rawGit = (root, ...args) => execFileSync('git', ['-c', `core.hooksPath=${nullDevice()}`, '-c', 'commit.gpgsign=false', '-C', root, ...args], { env, stdio: ['ignore', 'pipe', 'ignore'] });
async function fixture(t) {
  await fs.mkdir(base, { recursive: true }); const parent = await fs.realpath(base), root = await fs.mkdtemp(path.join(parent, 'case-'));
  t.after(async () => {
    assert.equal(await fs.realpath(root), root); assert.equal(path.dirname(root), parent); assert.ok(path.basename(root).startsWith('case-'));
    async function unlock(dir) { await fs.chmod(dir, 0o700); for (const entry of await fs.readdir(dir, { withFileTypes: true })) if (entry.isDirectory() && !entry.isSymbolicLink()) await unlock(path.join(dir, entry.name)); }
    await unlock(root); await fs.rm(root, { recursive: true, force: true });
  });
  rawGit(root, 'init', '-q'); await fs.mkdir(path.join(root, 'src/main/java'), { recursive: true });
  const source = 'class Main { /* $Format:%H$ */ public void call() {} }\n';
  await fs.writeFile(path.join(root, 'src/main/java/Main.java'), source); await fs.writeFile(path.join(root, 'pom.xml'), '<project/>\n');
  await fs.writeFile(path.join(root, '.gitattributes'), '*.java filter=synthetic export-subst eol=crlf\n');
  rawGit(root, 'add', '.'); rawGit(root, '-c', 'user.name=T52 fixture', '-c', 'user.email=t52@invalid.test', 'commit', '-qm', 'synthetic fixture');
  return { root, source, commit: rawGit(root, 'rev-parse', 'HEAD').toString().trim() };
}
test('root validation never executes a configured fsmonitor; trusted archive never executes repository smudge/process filters', async t => {
  const { root, source, commit } = await fixture(t), marker = path.join(root, 'marker'), smudge = path.join(root, 'smudge.sh'), monitor = path.join(root, 'monitor.sh');
  await fs.writeFile(marker, '');
  await fs.writeFile(smudge, `#!/bin/sh\nprintf x >> ${JSON.stringify(marker)}\ncat\n`); await fs.chmod(smudge, 0o755);
  await fs.writeFile(monitor, `#!/bin/sh\nprintf x >> ${JSON.stringify(marker)}\nprintf 'synthetic-token\\000'\n`); await fs.chmod(monitor, 0o755);
  rawGit(root, 'config', 'filter.synthetic.smudge', `sh ${JSON.stringify(smudge)}`);
  rawGit(root, 'archive', '--format=tar', commit, '--', 'src/main/java/Main.java'); assert.ok((await fs.stat(marker)).size > 0, 'positive control must reach the synthetic smudge marker'); await fs.truncate(marker, 0);
  rawGit(root, 'config', 'core.fsmonitor', `sh ${JSON.stringify(monitor)}`);
  rawGit(root, 'ls-files', '-z', '*.java'); assert.ok((await fs.stat(marker)).size > 0, 'positive control must reach the synthetic fsmonitor marker'); await fs.truncate(marker, 0);
  const info = await validateRoot(root); assert.equal(info.head, commit); assert.equal((await fs.stat(marker)).size, 0);
  rawGit(root, 'config', 'filter.synthetic.process', `sh ${JSON.stringify(smudge)}`); rawGit(root, 'config', 'filter.synthetic.required', 'true');
  await fs.writeFile(path.join(root, '.git/info/attributes'), '* filter=synthetic export-subst eol=crlf\n');
  const out = path.join(root, 'snapshot'); await run('python3', [path.join(packageRoot, 'snapshot.py'), '--repo', root, '--commit', commit, '--out', out]);
  assert.equal((await fs.stat(marker)).size, 0); assert.equal(await fs.readFile(path.join(out, 'src/main/java/Main.java'), 'utf8'), source, 'trusted attributes preserve raw committed Java bytes');
  assert.equal((await fs.stat(path.join(out, 'src/main/java/Main.java'))).mode & 0o222, 0);
});
test('archive refuses alternate object stores rather than following an unapproved object path', async t => {
  const { root, commit } = await fixture(t); await fs.writeFile(path.join(root, '.git/objects/info/alternates'), '');
  await assert.rejects(run('python3', [path.join(packageRoot, 'snapshot.py'), '--repo', root, '--commit', commit, '--out', path.join(root, 'snapshot')]));
  await assert.rejects(fs.stat(path.join(root, 'snapshot')), { code: 'ENOENT' });
});
test('child Git environment disables inherited config injection, network lazy fetching and optional writes', async () => {
  const result = JSON.parse((await run(process.execPath, ['-e', "process.stdout.write(JSON.stringify({lazy:process.env.GIT_NO_LAZY_FETCH,protocol:process.env.GIT_ALLOW_PROTOCOL,global:process.env.GIT_CONFIG_GLOBAL,locks:process.env.GIT_OPTIONAL_LOCKS,replace:process.env.GIT_NO_REPLACE_OBJECTS}))"])).toString());
  assert.deepEqual(result, { lazy: '1', protocol: '', global: nullDevice(), locks: '0', replace: '1' });
});
test('status exposes an opaque graph version but never the cache file path', () => {
  const status = new WorkspaceEngine().status({ graphPath: '/synthetic/cache/build-current/view.html', buildId: 'build-current', analyzedCommit: 'a'.repeat(40) });
  assert.equal(status.graphVersion, 'build-current'); assert.equal(status.graphPath, undefined); assert.equal(status.cache, undefined);
});
