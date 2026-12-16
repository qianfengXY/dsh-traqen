// Compare a pre-open path stat with the newly opened handle only. Never use
// this for a path recheck or a second fstat: both must still compare ctime.
export function sameOpen(before, opened) {
  return before.dev === opened.dev && before.ino === opened.ino &&
    before.mode === opened.mode && before.uid === opened.uid && before.gid === opened.gid &&
    before.nlink === opened.nlink && before.size === opened.size &&
    before.fileAttributes === opened.fileAttributes &&
    before.mtimeNs === opened.mtimeNs && before.mtimeMs === opened.mtimeMs &&
    (process.platform === 'win32' ||
      (before.ctimeNs === opened.ctimeNs && before.ctimeMs === opened.ctimeMs));
}
