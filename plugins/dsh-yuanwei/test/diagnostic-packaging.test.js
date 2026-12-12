import assert from 'node:assert/strict';
import fs from 'node:fs/promises';
import test from 'node:test';

const root = new URL('../', import.meta.url);
test('package includes both owned-Java diagnostic runtime dependencies', async () => {
  const manifest = JSON.parse(await fs.readFile(new URL('package.json', root), 'utf8'));
  for (const name of ['java-diagnostics.js', 'java_failure.py']) {
    assert.ok(manifest.files.includes(name), `${name} must survive package assembly`);
    assert.ok((await fs.stat(new URL(name, root))).isFile());
  }
  const core = await fs.readFile(new URL('core.js', root), 'utf8');
  const adapter = await fs.readFile(new URL('product_incremental.py', root), 'utf8');
  assert.match(core, /from ['"]\.\/java-diagnostics\.js['"]/);
  assert.match(adapter, /from java_failure import run_owned_java, save_receipt/);
});
