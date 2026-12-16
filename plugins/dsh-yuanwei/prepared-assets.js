import { sameOpen } from './open-identity.js';
import fs from 'node:fs/promises';
import { constants } from 'node:fs';
import path from 'node:path';
import { assertPrivateFile, checkedWindowsRoot } from './private-cache.js';
import { samePath } from './platform.js';

const PROOFS = ['index.json', 'snapshot-source.json', 'fingerprints.json',
  'file-facts.json', 'fingerprints-manifest.json'];
const PREVIOUS_PROOFS = ['previous-fingerprints.json', 'previous-file-facts.json',
  'previous-fingerprints-manifest.json'];
const CHUNK_BYTES = 64 * 1024;
const SAFE_ERROR = '准备资产复制失败';

function identity(a, b) {
  return a.dev === b.dev && a.ino === b.ino && a.mode === b.mode && a.uid === b.uid &&
    a.gid === b.gid && a.nlink === b.nlink;
}
function unchanged(a, b) {
  return identity(a, b) && a.size === b.size && a.mtimeNs === b.mtimeNs && a.ctimeNs === b.ctimeNs;
}

/** Stage only the mandatory prepared proof bundle and the complete Java snapshot.
 * The caller owns publication/cleanup and subsequently verifies bundle hashes/identity.
 * destination must not exist; its parent must already exist inside cacheRoot.
 */
export async function stagePreparedAssets({ source, destination, cacheRoot, noLinks } = {}) {
  try {
    if (typeof source !== 'string' || typeof destination !== 'string' ||
        typeof cacheRoot !== 'string' || typeof noLinks !== 'function') throw new Error();
    const raw = path.resolve(cacheRoot), root = checkedWindowsRoot(raw);
    // Rebase the checked root only; never resolve descendant links away.
    function rebase(value) {
      const absolute = path.resolve(value);
      return absolute.startsWith(raw + path.sep) ? root + absolute.slice(raw.length) : absolute;
    }
    const from = rebase(source), to = rebase(destination);
    const inside = value => value.startsWith(root + path.sep);
    if (!inside(from) || !inside(to) || from === to || to.startsWith(from + path.sep) ||
        from.startsWith(to + path.sep)) throw new Error();
    const uid = typeof process.getuid === 'function' ? BigInt(process.getuid()) : null;
    const windows = process.platform === 'win32';
    // Windows directories inherit the caller-authorized private-cache ACL. Here
    // noLinks + canonical paths + inode checks are NOT a complete independent
    // directory reparse-point audit; load_bundle performs that audit afterwards.
    // Files additionally use the existing native ACL/reparse verifier.
    // Only cache-owned ancestors are inspected here. Above root, including macOS
    // /var aliases, the injected path policy is authoritative.
    const directories = new Map(), originals = new Map();
    function ordinary(stat, directory) {
      if ((uid !== null && stat.uid !== uid) || (directory ? !stat.isDirectory() : !stat.isFile()) ||
          (!directory && stat.nlink !== 1n)) throw new Error();
    }
    async function checked(file, directory) {
      await noLinks(file, root);
      const ancestors = [];
      for (let current = directory ? file : path.dirname(file); ; current = path.dirname(current)) {
        ancestors.push(current);
        if (current === root) break;
        if (!inside(current)) throw new Error();
      }
      for (const current of ancestors.reverse()) {
        const stat = await fs.lstat(current, { bigint: true });
        ordinary(stat, true);
        if (windows && !samePath(await fs.realpath(current), current)) throw new Error();
        const previous = directories.get(current);
        // Parent directory timestamps change legitimately when other builds appear.
        if (previous && (previous.dev !== stat.dev || previous.ino !== stat.ino ||
            previous.mode !== stat.mode || previous.uid !== stat.uid || previous.gid !== stat.gid)) throw new Error();
        directories.set(current, stat);
      }
      const stat = await fs.lstat(file, { bigint: true });
      ordinary(stat, directory);
      if (windows && !directory) {
        if (!samePath(await fs.realpath(file), file)) throw new Error();
        assertPrivateFile(file);
        if (!unchanged(stat, await fs.lstat(file, { bigint: true }))) throw new Error();
      }
      return stat;
    }
    async function mkdir(directory) {
      await checked(path.dirname(directory), true);
      await noLinks(directory, root);
      await fs.mkdir(directory, { mode: 0o700 }); // never merge into an existing build
      await checked(directory, true);
    }
    async function copy(file, target, before) {
      let input, output;
      try {
        const current = await checked(file, false);
        if (!unchanged(before, current)) throw new Error();
        input = await fs.open(file, constants.O_RDONLY | (constants.O_NOFOLLOW ?? 0) | (constants.O_NONBLOCK ?? 0));
        const opened = await input.stat({ bigint: true });
        ordinary(opened, false);
        if (!sameOpen(before, opened)) throw new Error();
        await checked(path.dirname(target), true);
        await noLinks(target, root);
        output = await fs.open(target, constants.O_WRONLY | constants.O_CREAT | constants.O_EXCL |
          (constants.O_NOFOLLOW ?? 0), 0o600);
        const created = await output.stat({ bigint: true });
        ordinary(created, false);
        if (identity(opened, created)) throw new Error();
        // Revalidate path/native file policy after opening, before reading or writing.
        if (!unchanged(before, await checked(file, false)) ||
            !unchanged(created, await checked(target, false))) throw new Error();
        const buffer = Buffer.allocUnsafe(CHUNK_BYTES);
        let copied = 0n;
        while (copied < before.size) {
          const length = Number(before.size - copied > BigInt(CHUNK_BYTES) ? BigInt(CHUNK_BYTES) : before.size - copied);
          const { bytesRead } = await input.read(buffer, 0, length, null);
          if (!bytesRead) throw new Error();
          let written = 0;
          while (written < bytesRead) {
            const result = await output.write(buffer, written, bytesRead - written, null);
            if (!result.bytesWritten) throw new Error();
            written += result.bytesWritten;
          }
          copied += BigInt(bytesRead);
        }
        // Detect growth as well as truncation without ever allocating by file size.
        if ((await input.read(buffer, 0, 1, null)).bytesRead ||
            !unchanged(opened, await input.stat({ bigint: true })) ||
            !unchanged(before, await checked(file, false))) throw new Error();
        const finished = await output.stat({ bigint: true });
        ordinary(finished, false);
        if (!identity(created, finished) || finished.size !== before.size ||
            !unchanged(finished, await checked(target, false))) throw new Error();
      } finally {
        await Promise.all([input?.close(), output?.close()]);
      }
    }
    // Inventory the complete snapshot first: even skipped files must be ordinary,
    // singly linked and owned. No read/open of non-Java content is performed.
    const files = [], folders = [];
    async function inventory(directory, relative = 'snapshot') {
      originals.set(directory, { stat: await checked(directory, true), directory: true });
      folders.push(relative);
      for (const name of (await fs.readdir(directory)).sort()) {
        const file = path.join(directory, name), rel = path.join(relative, name);
        await noLinks(file, root);
        const stat = await fs.lstat(file, { bigint: true });
        if (stat.isDirectory()) await inventory(file, rel);
        else {
          ordinary(stat, false);
          if (windows && !unchanged(stat, await checked(file, false))) throw new Error();
          originals.set(file, { stat, directory: false });
          if (name.endsWith('.java')) files.push({ file, relative: rel, stat });
        }
      }
    }
    originals.set(from, { stat: await checked(from, true), directory: true });
    await checked(path.dirname(to), true);
    for (const name of PROOFS) {
      const file = path.join(from, name), stat = await checked(file, false);
      originals.set(file, { stat, directory: false });
      files.push({ file, relative: name, stat });
    }
    // Old fingerprints are an optional *complete* bundle, never a partial proof.
    // The old index/snapshot stay in their original published build.
    const previous = [];
    for (const name of PREVIOUS_PROOFS) {
      const file = path.join(from, name);
      await noLinks(file, root);
      const exists = await fs.lstat(file, { bigint: true }).catch(error => {
        if (error.code === 'ENOENT') return null;
        throw error;
      });
      if (exists) {
        const stat = await checked(file, false);
        originals.set(file, { stat, directory: false });
        previous.push({ file, relative: name, stat });
      }
    }
    if (previous.length !== 0 && previous.length !== PREVIOUS_PROOFS.length) throw new Error();
    files.push(...previous);
    await inventory(path.join(from, 'snapshot'));
    await mkdir(to);
    for (const relative of folders) await mkdir(path.join(to, relative));
    for (const { file, relative, stat } of files) await copy(file, path.join(to, relative), stat);
    // Also catch changes to already-copied files and changes to the tree itself.
    // Deliberately exclude cache/build-parent mtimes (unrelated sibling builds).
    for (const [file, { stat, directory }] of originals) {
      if (!unchanged(stat, await checked(file, directory))) throw new Error();
    }
  } catch {
    // Do not expose source paths, native error messages, or configuration details.
    throw new Error(SAFE_ERROR);
  }
}
