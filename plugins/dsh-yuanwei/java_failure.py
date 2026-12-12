"""Bounded diagnostics for an OWNED Java process; never authenticate stderr.

Only constants leave the parser. Caller owns executable/argv/env validation and
private receipt directory/path validation (including symlinks, permissions and
Windows ACLs). This module neither creates directories nor validates ownership.
product_incremental.java_run owns integration and receipt path validation.
Historical discarded stderr is unrecoverable.
"""
import json
import math
import os
from pathlib import Path
import re
import subprocess
import threading
import time
import uuid

MAX_BYTES = 64 * 1024
MAX_LINE_BYTES = 1024
MAX_FRAMES = 16
TYPES = frozenset((
    'java.lang.OutOfMemoryError', 'java.lang.UnsupportedClassVersionError',
    'java.lang.StackOverflowError', 'java.lang.NullPointerException',
    'java.lang.IllegalStateException', 'java.lang.IllegalArgumentException',
    'java.lang.RuntimeException', 'java.io.IOException',
    'com.github.javaparser.resolution.UnsolvedSymbolException',
))
FRAMES = frozenset((
    'java.util.Arrays.copyOf', 'java.util.Arrays.copyOfRange',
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
    'java.lang.AbstractStringBuilder.append', 'java.lang.StringBuilder.append',
    'java.lang.ClassLoader.defineClass1', 'java.lang.ClassLoader.defineClass',
    'java.security.SecureClassLoader.defineClass',
    'jdk.internal.loader.BuiltinClassLoader.defineClass',
    'jdk.internal.loader.BuiltinClassLoader.loadClassOrNull',
    'io.traqen.javaindex.Main.main', 'com.github.javaparser.JavaParser.parse',
    'com.github.javaparser.StaticJavaParser.parse',
    'com.github.javaparser.GeneratedJavaParser.CompilationUnit',
    'com.github.javaparser.symbolsolver.resolution.typesolvers.JavaParserTypeSolver.<init>',
    'com.github.javaparser.symbolsolver.resolution.typesolvers.CombinedTypeSolver.tryToSolveType',
    'com.github.javaparser.symbolsolver.javaparsermodel.JavaParserFacade.solveMethodAsUsage',
))
_HEADER = re.compile(r'^(?:Exception in thread "[\x20-\x21\x23-\x7e]{1,128}" |Caused by: )?(java\.(?:lang|io)\.[A-Za-z]+|com\.github\.javaparser\.resolution\.UnsolvedSymbolException)(?::[\x20-\x7e\x80-\xff]*)?$')
_FRAME = re.compile(r'^(?:\t| {4})at (?:java\.base/)?([A-Za-z_$][A-Za-z0-9_$.]*\.(?:[A-Za-z_$][A-Za-z0-9_$]*|<init>|<clinit>))\((?:Native Method|Unknown Source|[A-Za-z_$][A-Za-z0-9_$]{0,127}\.java:[1-9][0-9]{0,8})\)$')


class JavaDiagnosticCollector:
    """Feed bytes; finish returns None or a fresh {type, firstFrame} dict.

    First recognized exception wins. firstFrame is the first allowlisted symbol
    among at most 16 consecutive valid frames, NOT the physical first frame.
    Malformed lines or a new exception end the trace; messages never leave it.
    At most 64 KiB scanned and 1024 bytes buffered; budget-cut lines discarded.
    Not thread-safe: finish only after the feeding thread has stopped.
    """
    def __init__(self):
        self._line = bytearray()
        self._consumed = 0
        self._discard = self._stopped = self._finished = False
        self._type = self._frame = None
        self._in_trace = False
        self._frames = 0

    def _accept(self):
        if self._discard:
            self._in_trace = False
        else:
            # Preserve high bits rather than deleting/replacing bytes in class names.
            # Only the message tail accepts non-ASCII; it is never returned or saved.
            text = self._line.removesuffix(b'\r').decode('latin1')
            if self._type is None:
                match = _HEADER.fullmatch(text)
                candidate = match[1] if match else None
                self._type = next((x for x in TYPES if x == candidate), None)
                self._in_trace = self._type is not None
            elif self._in_trace:
                match = _FRAME.fullmatch(text)
                candidate = match[1] if match else None
                self._frame = next((x for x in FRAMES if x == candidate), None)
                if match:
                    self._frames += 1
                self._in_trace = bool(match) and self._frame is None and self._frames < MAX_FRAMES
        self._line.clear()
        self._discard = False

    def push(self, chunk):
        if self._stopped or self._finished:
            return
        if type(chunk) is not bytes:
            self._type = self._frame = None
            self._line.clear()
            self._stopped = True
            return
        count = min(len(chunk), MAX_BYTES - self._consumed)
        for byte in memoryview(chunk)[:count]:
            if byte == 10:
                self._accept()
            elif not self._discard:
                if len(self._line) == MAX_LINE_BYTES or byte == 127 or (byte < 32 and byte not in (9, 13)):
                    self._discard = True
                    self._line.clear()
                else:
                    self._line.append(byte)
        self._consumed += count
        if self._consumed == MAX_BYTES:
            self._line.clear()
            self._stopped = True

    def finish(self):
        if not self._finished:
            if not self._stopped and (self._line or self._discard):
                self._accept()
            self._line.clear()
            self._finished = True
        return {'type': self._type, 'firstFrame': self._frame} if self._type else None


def _safe_diagnostic(diagnostic):
    # Exact builtins only: do not invoke custom getters, hash, str or JSON hooks.
    kind = frame = None
    if type(diagnostic) is dict:
        # Iteration avoids equality/hash callbacks on hostile dict keys.
        for key, value in diagnostic.items():
            if type(key) is str and type(value) is str:
                if key == 'type' and value in TYPES:
                    kind = next(x for x in TYPES if x == value)
                elif key == 'firstFrame' and value in FRAMES:
                    frame = next(x for x in FRAMES if x == value)
    return {'type': kind or 'Unclassified', 'firstFrame': frame if kind else None}


def save_receipt(directory, diagnostic):
    """Write UUID JSON with exclusive 0600 creation + fsync; no raw errors.

    Caller must validate the owned private directory and path before calling.
    A partial exclusive file can remain on failure, never reported as saved.
    Mode 0600 is a POSIX protection; caller must enforce Windows directory ACLs.
    """
    fd = None
    try:
        payload = (json.dumps(_safe_diagnostic(diagnostic), separators=(',', ':')) + '\n').encode('ascii')
        file = Path(directory) / ('java-failure-' + str(uuid.uuid4()) + '.json')
        fd = os.open(file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        remaining = memoryview(payload)
        while remaining:
            written = os.write(fd, remaining)
            if written <= 0:
                raise OSError('write failed')
            remaining = remaining[written:]
        os.fsync(fd)
        os.close(fd)
        fd = None
        return {'status': 'saved', 'path': str(file)}
    except Exception:
        return {'status': 'not-saved'}
    finally:
        if fd is not None:
            try:
                os.close(fd)
            except OSError:
                pass


def run_owned_java(argv, *, env, timeout, cancel=None, cwd=None):
    """Synchronous owned-process wrapper used by product_incremental.java_run.

    Caller supplies validated Java argv, minimal env and owned cwd; no shell.
    stdout is DEVNULL, stderr drained in fixed 4096-byte reads even after scan
    budget. timeout is finite seconds; cancel is an optional threading.Event.
    Termination affects ONLY this child (not process groups / unrelated Java).
    Returns fixed status, integer returncode and sanitized diagnostic, no argv or
    exception text. Diagnostics are emitted only for a normally observed nonzero
    exit, never for success, timeout, cancellation or cleanup/IO errors.
    No receipt is written automatically. Child descendants that
    inherit stderr are unsupported: bounded reader join returns io-error rather
    than blocking indefinitely; a daemon reader may remain until pipe EOF.
    """
    if type(timeout) not in (int, float) or not math.isfinite(timeout) or timeout <= 0:
        raise ValueError('timeout must be finite and positive')
    collector = JavaDiagnosticCollector()
    process = reader = None
    read_failed = threading.Event()
    status = 'failed'
    code = None
    completed = False

    def drain():
        try:
            while True:
                chunk = process.stderr.read(4096)
                if not chunk:
                    break
                collector.push(chunk)
        except Exception:
            read_failed.set()
        finally:
            try:
                process.stderr.close()
            except Exception:
                read_failed.set()

    try:
        deadline = time.monotonic() + timeout
        process = subprocess.Popen(argv, env=env, cwd=cwd, shell=False,
                                   stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                                   bufsize=0)
        candidate_reader = threading.Thread(target=drain, daemon=True)
        candidate_reader.start()
        reader = candidate_reader
        while True:
            if cancel is not None and cancel.is_set():
                status = 'cancelled'
                break
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                status = 'timeout'
                break
            try:
                code = process.wait(timeout=min(remaining, 0.05))
                completed = True
                status = 'ok' if code == 0 else 'failed'
                break
            except subprocess.TimeoutExpired:
                continue
    except KeyboardInterrupt:
        status = 'cancelled'
    except Exception:
        status = 'failed'
    finally:
        if process is not None:
            try:
                if process.poll() is None:
                    process.kill()
                code = process.wait(timeout=1.0)
            except Exception:
                status = 'cleanup-error'
            if reader is None:
                try:
                    process.stderr.close()
                except Exception:
                    pass
        if reader is not None:
            reader.join(timeout=1.0)
    if reader is not None and reader.is_alive():
        return {'status': 'io-error', 'returncode': code, 'diagnostic': None}
    collected = collector.finish()
    if read_failed.is_set():
        status = 'io-error'
    # An earlier stderr header is not evidence for a timeout/cancellation cause.
    # Classify only an observed nonzero exit with successful stream collection.
    diagnostic = collected if completed and status == 'failed' and type(code) is int and code != 0 else None
    return {'status': status, 'returncode': code, 'diagnostic': diagnostic}
