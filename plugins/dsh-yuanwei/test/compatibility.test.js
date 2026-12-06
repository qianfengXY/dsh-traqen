import test from 'node:test';
import assert from 'node:assert/strict';
import * as fs from 'node:fs/promises';
import { fileURLToPath } from 'node:url';
import { execFile } from 'node:child_process';
import { promisify } from 'node:util';

const manifestPath = fileURLToPath(new URL('../package.json', import.meta.url));
const range = '>=0.2.2-rc.3 <0.2.3-0';

test('T76b: manifest admits the supported 0.2.2 family without an exact runtime pin', async () => {
  const manifest = JSON.parse(await fs.readFile(manifestPath, 'utf8'));
  assert.equal(manifest.engines.dsh, range);
  assert.equal(manifest.engines.node, '>=24.9.0');
  assert.equal(manifest.dsh.client.platform, 'web');
  assert.equal(manifest.exports['./client'], './client.js');
});

