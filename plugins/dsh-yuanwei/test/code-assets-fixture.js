import * as fs from 'node:fs/promises';
import path from 'node:path';
import { createHash } from 'node:crypto';

const hash = bytes => createHash('sha256').update(bytes).digest('hex');
// Complete synthetic v4 bundle, one Java source, no analyzer or model invocation.
export async function assets(directory, root, commit, identity) {
  const java = 'class A {}', source = { root, gitRoot: root, projectSubdir: '', commit };
  const proof = JSON.stringify({ version: 1, root, commit });
  const index = JSON.stringify({ source: { commit }, nodes: [{ id: 'A' }], edges: [] });
  const facts = JSON.stringify({ files: { 'src/main/java/A.java': {} } }), fingerprints = JSON.stringify({ A: hash(java) });
  await fs.mkdir(path.join(directory, 'snapshot/src/main/java'), { recursive: true });
  for (const [name, bytes] of Object.entries({ 'snapshot/src/main/java/A.java': java, 'snapshot-source.json': proof, 'index.json': index, 'file-facts.json': facts, 'fingerprints.json': fingerprints })) await fs.writeFile(path.join(directory, name), bytes);
  const manifest = { version: 4, algorithm: 'SourceFingerprints-type-scope-v3',
    scopeImplementation: hash(await fs.readFile(new URL('../scope_signatures.py', import.meta.url))), jarSha256: identity.jarSha256,
    indexSha256: hash(index), sourceCommit: commit,
    sourceRulesSha256: hash(await fs.readFile(new URL('../source-rules.json', import.meta.url))),
    snapshotSha256: hash(JSON.stringify([['src/main/java/A.java', hash(java)]])), snapshotSourceSha256: hash(proof),
    sourceIdentity: source, outputSha256: hash(fingerprints), fileFactsSha256: hash(facts) };
  await fs.writeFile(path.join(directory, 'fingerprints-manifest.json'), JSON.stringify(manifest));
}
