import * as fs from 'node:fs/promises';
import path from 'node:path';
import {randomUUID} from 'node:crypto';
import {ensurePrivateDirectory, assertPrivateFile} from './private-cache.js';

// Only wire this collector to an owned Java process. Stderr is not authenticated:
// even a canonical stack trace can be forged. All returned strings are constants.
export const MAX_JAVA_DIAGNOSTIC_BYTES = 64 * 1024;
export const MAX_JAVA_DIAGNOSTIC_LINE_BYTES = 1024;
export const MAX_JAVA_DIAGNOSTIC_FRAMES = 16;

// Exact headers only. Never retain a free-form message, even after a known code.
const PATH_HINTS = new Map([
  ['OUTSIDE', '路径不在工作区内'], ['LINK', '路径含符号链接或目录联接'],
  ['CORPUS', '输出不能写入只读语料库'], ['SOURCE', '输出不能覆盖仓库或源文件'],
  ['INPUT', '输出不能覆盖输入文件'], ['COLLISION', '多个输出指向同一文件'],
  ['CHECKPOINT', '检查点输入无效'], ['VERIFY', '无法安全核验路径'],
].map(([code, hint]) => [`java.io.IOException: TRAQEN_PATH_${code}`, hint]));

const TYPES = new Map([
  ['java.lang.OutOfMemoryError', 'java.lang.OutOfMemoryError'],
  ['java.lang.UnsupportedClassVersionError', 'java.lang.UnsupportedClassVersionError'],
  ['java.lang.StackOverflowError', 'java.lang.StackOverflowError'],
  ['java.lang.NullPointerException', 'java.lang.NullPointerException'],
  ['java.lang.IllegalStateException', 'java.lang.IllegalStateException'],
  ['java.lang.IllegalArgumentException', 'java.lang.IllegalArgumentException'],
  ['java.lang.RuntimeException', 'java.lang.RuntimeException'],
  ['java.io.IOException', 'java.io.IOException'],
  ['com.github.javaparser.resolution.UnsolvedSymbolException', 'com.github.javaparser.resolution.UnsolvedSymbolException'],
]);

// Deliberately exact symbols, NOT arbitrary names under a trusted-looking prefix.
// Unknown methods/classes (including generated names) yield no frame, not raw text.
const FRAMES = new Map([
  'java.util.Arrays.copyOf',
  'java.util.Arrays.copyOfRange',
  'java.util.HashMap.resize',
  'java.util.HashMap.newNode',
  'java.util.HashMap.putVal',
  'io.traqen.javaindex.Main.run',
  'io.traqen.javaindex.Main.runInternal',
  'io.traqen.javaindex.Main.validateOutput',
  'io.traqen.javaindex.Main.writeAtomically',
  'io.traqen.javaindex.Main.git',
  'io.traqen.javaindex.Main$StagedOutput.write',
  'io.traqen.javaindex.Main$StagedOutput.replace',
  'io.traqen.javaindex.CallChainAnalyzer.analyze',
  'io.traqen.javaindex.CallChainAnalyzer.run',
  'io.traqen.javaindex.CallChainAnalyzer.indexType',
  'io.traqen.javaindex.CallChainAnalyzer.drainMethods',
  'io.traqen.javaindex.CallChainAnalyzer.visit',
  'io.traqen.javaindex.CallChainAnalyzer.resolveCall',
  'io.traqen.javaindex.CallChainAnalyzer.analyzeCall',
  'io.traqen.javaindex.CallChainAnalyzer.implementations',
  'io.traqen.javaindex.CallChainAnalyzer.dataOperations',
  'io.traqen.javaindex.CallChainAnalyzer.classifyNoise',
  'io.traqen.javaindex.ConfigLinkage.enrich',
  'io.traqen.javaindex.ConfigLinkage.run',
  'io.traqen.javaindex.ConfigLinkage.declarations',
  'io.traqen.javaindex.ConfigLinkage.expand',
  'io.traqen.javaindex.ConfigLinkage.fieldRead',
  'io.traqen.javaindex.ConfigLinkage.environment',
  'io.traqen.javaindex.ConfigLinkage.getter',
  'io.traqen.javaindex.IndexDocument.object',
  'io.traqen.javaindex.IndexDocument.bytes',
  'io.traqen.javaindex.IndexDocument.write',
  'io.traqen.javaindex.IndexDocument.document',
  'io.traqen.javaindex.SourceAstCache.pin',
  'io.traqen.javaindex.SourceAstCache.solver',
  'io.traqen.javaindex.SourceAstCache.bounded',
  'io.traqen.javaindex.SourceAstCache$ParsedFilesCache.pin',
  'io.traqen.javaindex.SourceAstCache$ParsedFilesCache.sameSnapshot',
  'io.traqen.javaindex.SourceAstCache$ParsedFilesCache.put',
  'io.traqen.javaindex.SourceAstCache$ParsedFilesCache.get',
  'java.lang.AbstractStringBuilder.ensureCapacityInternal',
  'java.lang.AbstractStringBuilder.append',
  'java.lang.StringBuilder.append',
  'java.lang.ClassLoader.defineClass1',
  'java.lang.ClassLoader.defineClass',
  'java.security.SecureClassLoader.defineClass',
  'jdk.internal.loader.BuiltinClassLoader.defineClass',
  'jdk.internal.loader.BuiltinClassLoader.loadClassOrNull',
  'io.traqen.javaindex.Main.main',
  'com.github.javaparser.JavaParser.parse',
  'com.github.javaparser.StaticJavaParser.parse',
  'com.github.javaparser.GeneratedJavaParser.CompilationUnit',
  // Exact APIs used by CallChainAnalyzer, not a symbolsolver namespace wildcard.
  'com.github.javaparser.symbolsolver.resolution.typesolvers.JavaParserTypeSolver.<init>',
  'com.github.javaparser.symbolsolver.resolution.typesolvers.CombinedTypeSolver.tryToSolveType',
  'com.github.javaparser.symbolsolver.javaparsermodel.JavaParserFacade.solveMethodAsUsage',
].map(symbol => [symbol, symbol]));

// Revalidate even caller-supplied diagnostics. Never invoke getters/toJSON or
// coerce arbitrary values; an unknown type cannot lend credibility to a frame.
function receiptDiagnostic(diagnostic) {
  try {
    const type = TYPES.get(Object.getOwnPropertyDescriptor(diagnostic, 'type')?.value);
    const firstFrame = type ? FRAMES.get(Object.getOwnPropertyDescriptor(diagnostic, 'firstFrame')?.value) : null;
    return {type: type ?? 'Unclassified', firstFrame: firstFrame ?? null};
  } catch { return {type: 'Unclassified', firstFrame: null}; }
}

// Only call with the owned build directory, never a project/source directory.
// Historical ignored stderr is unrecoverable; this records only new failures.
export async function saveJavaDiagnosticReceipt(directory, diagnostic) {
  let handle;
  try {
    ensurePrivateDirectory(directory);
    const file = path.join(directory, `java-failure-${randomUUID()}.json`);
    handle = await fs.open(file, 'wx', 0o600);
    await handle.writeFile(JSON.stringify(receiptDiagnostic(diagnostic)) + '\n', 'utf8');
    await handle.sync();
    await handle.close();
    handle = undefined;
    assertPrivateFile(file);
    return Object.freeze({status: 'saved', path: file});
  } catch {
    // A partial/empty exclusive file may remain, but is never reported as saved.
    // Neither the filesystem error nor any raw Java text enters this receipt.
    return Object.freeze({status: 'not-saved'});
  } finally { if (handle) await handle.close().catch(() => {}); }
}

const HEADER = /^(?:Exception in thread "[\x20-\x21\x23-\x7e]{1,128}" |Caused by: )?(java\.(?:lang|io)\.[A-Za-z]+|com\.github\.javaparser\.resolution\.UnsolvedSymbolException)(?::[\x20-\x7e\x80-\xff]*)?$/;
const FRAME = /^(?:\t| {4})at (?:java\.base\/)?([A-Za-z_$][A-Za-z0-9_$.]*\.(?:[A-Za-z_$][A-Za-z0-9_$]*|<init>|<clinit>))\((?:Native Method|Unknown Source|[A-Za-z_$][A-Za-z0-9_$]{0,127}\.java:[1-9][0-9]{0,8})\)$/;

/**
 * Bounded streaming, ASCII-only type/frame recognition; no stderr/message/source is returned.
 * push accepts Buffer only (other inputs disable the collector without coercion).
 * finish is idempotent: null, or frozen { type, firstFrame: string | null, pathHint?: fixed text }.
 * Scan only the first 64 KiB, keeping at most a 1024-byte line. Oversized/invalid
 * lines are discarded whole; a line cut by the total budget is never parsed.
 * The first recognized exception wins. firstFrame means the first allowlisted
 * symbol among at most 16 consecutive valid frames, NOT the physical first frame.
 * Malformed lines or a new exception end the trace; messages are never returned.
 */
export function createJavaDiagnosticCollector() {
  const line = Buffer.alloc(MAX_JAVA_DIAGNOSTIC_LINE_BYTES);
  let length = 0;
  let consumed = 0;
  let discardLine = false;
  let stopped = false;
  let finished = false;
  let type = null;
  let firstFrame = null, pathHint;
  let inTrace = false;
  let frames = 0;
  let result = null;

  function acceptLine() {
    if (discardLine) {
      inTrace = false;
    } else {
      const end = length && line[length - 1] === 13 ? length - 1 : length;
      // Preserve high bits: ASCII decoding would alias hostile bytes to trusted names.
      // Only the message tail accepts non-ASCII; no matched tail is returned or saved.
      const text = line.toString('latin1', 0, end);
      if (!type) {
        const match = HEADER.exec(text);
        type = match ? TYPES.get(match[1]) ?? null : null;
        pathHint = PATH_HINTS.get(text);
        inTrace = type !== null;
      } else if (inTrace && !firstFrame) {
        const match = FRAME.exec(text);
        if (match) {
          frames++;
          firstFrame = FRAMES.get(match[1]) ?? null;
        }
        inTrace = Boolean(match) && !firstFrame && frames < MAX_JAVA_DIAGNOSTIC_FRAMES;
      }
    }
    length = 0;
    discardLine = false;
  }

  function push(chunk) {
    if (finished || stopped) return;
    if (!Buffer.isBuffer(chunk)) {
      type = null;
      firstFrame = null;
      length = 0;
      stopped = true;
      return;
    }
    const count = Math.min(chunk.length, MAX_JAVA_DIAGNOSTIC_BYTES - consumed);
    for (let i = 0; i < count; i++) {
      const byte = chunk[i];
      if (byte === 10) acceptLine();
      else if (!discardLine) {
        if (length === line.length || byte === 127 || (byte < 32 && byte !== 9 && byte !== 13)) {
          discardLine = true;
          length = 0;
        } else line[length++] = byte;
      }
    }
    consumed += count;
    if (consumed === MAX_JAVA_DIAGNOSTIC_BYTES) {
      // Do not treat a truncated prefix as a complete exception or frame.
      length = 0;
      stopped = true;
    }
  }

  function finish() {
    if (!finished) {
      if (!stopped && (length || discardLine)) acceptLine();
      result = type ? Object.freeze(pathHint ? { type, firstFrame, pathHint } : { type, firstFrame }) : null;
      line.fill(0);
      length = 0;
      finished = true;
    }
    return result;
  }

  return Object.freeze({ push, finish });
}
