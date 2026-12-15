import test from 'node:test';
import assert from 'node:assert/strict';
import {
  createJavaDiagnosticCollector,
  MAX_JAVA_DIAGNOSTIC_BYTES as MAX_BYTES,
  MAX_JAVA_DIAGNOSTIC_LINE_BYTES as MAX_LINE,
  MAX_JAVA_DIAGNOSTIC_FRAMES as MAX_FRAMES,
} from '../java-diagnostics.js';

const SECRET = 'DUMMY_SECRET_CONFIG_VALUE';
const OOM = 'java.lang.OutOfMemoryError';
const VERSION = 'java.lang.UnsupportedClassVersionError';
const STACK = 'java.lang.StackOverflowError';
const MAIN = 'io.traqen.javaindex.Main.main';
const PARSER = 'com.github.javaparser.JavaParser.parse';
const frame = symbol => `\tat ${symbol}(PrivateSource.java:42)`;
function collect(text) {
  const collector = createJavaDiagnosticCollector();
  collector.push(Buffer.from(text));
  return collector.finish();
}

for (const [type, symbol, location] of [
  [OOM, 'java.util.Arrays.copyOf', 'Arrays.java:3537'],
  [VERSION, 'java.lang.ClassLoader.defineClass1', 'Native Method'],
  [STACK, PARSER, 'Unknown Source'],
]) {
  test(`${type}: returns exact type and safe symbol, never message or location`, () => {
    const prefix = symbol.startsWith('java.') ? 'java.base/' : '';
    const result = collect(`Exception in thread "${SECRET}" ${type}: ${SECRET} /private/path\n\tat ${prefix}${symbol}(${location})\n${frame(MAIN)}\n`);
    assert.deepEqual(result, { type, firstFrame: symbol });
    assert.deepEqual(Object.keys(result), ['type', 'firstFrame']);
    assert.ok(Object.isFrozen(result));
    assert.doesNotMatch(JSON.stringify(result), /DUMMY|private|java:|Native Method|Unknown Source/);
  });
}

test('additional fixed exception types discard messages and preserve only the first allowlisted frame', () => {
  for (const type of [
    'java.lang.NullPointerException', 'java.lang.IllegalStateException',
    'java.lang.IllegalArgumentException', 'java.lang.RuntimeException', 'java.io.IOException',
  ]) {
    assert.deepEqual(collect(`${type}: ${SECRET}\n${frame(MAIN)}\n${frame(PARSER)}`), { type, firstFrame: MAIN });
    assert.deepEqual(collect(`${type}: ${SECRET}\n${frame('example.Private.run')}\n${frame(MAIN)}`), { type, firstFrame: MAIN });
    assert.deepEqual(collect(`Caused by: ${type}: ${SECRET}`), { type, firstFrame: null });
  }
});

test('all chunk boundaries, CRLF splits, and one-byte buffers preserve the same result', () => {
  const bytes = Buffer.from(`${OOM}: ${SECRET}\r\n${frame(MAIN)}\r\n`);
  const expected = { type: OOM, firstFrame: MAIN };
  for (let split = 0; split <= bytes.length; split++) {
    const collector = createJavaDiagnosticCollector();
    collector.push(bytes.subarray(0, split));
    collector.push(Buffer.alloc(0));
    collector.push(bytes.subarray(split));
    assert.deepEqual(collector.finish(), expected, `split ${split}`);
  }
  const collector = createJavaDiagnosticCollector();
  for (const byte of bytes) collector.push(Buffer.from([byte]));
  assert.deepEqual(collector.finish(), expected);
});

test('EOF without newline, caused-by header, absent frames and immutable lifecycle', () => {
  assert.deepEqual(collect(`Caused by: ${OOM}: ${SECRET}`), { type: OOM, firstFrame: null });
  assert.deepEqual(collect(`${STACK}\n${frame(PARSER)}`), { type: STACK, firstFrame: PARSER });
  const collector = createJavaDiagnosticCollector();
  collector.push(Buffer.from(OOM));
  const result = collector.finish();
  assert.throws(() => { result.type = SECRET; }, TypeError);
  collector.push(Buffer.from(`\n${VERSION}\n${frame(MAIN)}`));
  assert.equal(collector.finish(), result);
  assert.equal(createJavaDiagnosticCollector().finish(), null);
});

test('unknown, malformed and malicious stderr has no raw fallback or substring recognition', () => {
  for (const text of [
    SECRET, `Traceback: ${SECRET}`, 'java.lang.UnknownException: secret',
    'java.io.FileNotFoundException: secret', 'java.io.RuntimeException: secret',
    'java.lang.IOException: secret', 'java.lang.NullPointerExceptionSuffix: secret',
    `prefix ${OOM}`, `${OOM}Suffix`, `${OOM}.${SECRET}`, ` ${OOM}`, `${OOM} ${SECRET}`,
    `"${OOM}"`, `Exception in thread "main"${OOM}`, `java.lang.${SECRET}`,
    `\x1b[31m${OOM}`, `\0${OOM}`, `${OOM}\0`, `${OOM}\t`, `${OOM}\rX`,
    `\ufeff${OOM}`, `java.lang.OutOfMemoryÉrror: secret`,
    frame(MAIN), `Error: ${SECRET}\n${frame(MAIN)}`,
  ]) assert.equal(collect(text), null, JSON.stringify(text));
  assert.equal(collect(Buffer.from([0xff, ...Buffer.from(OOM)])), null);
});

test('only exact frame symbols escape; namespace, source and module payloads never do', () => {
  for (const symbol of [
    `example.${SECRET}.method`, `java.lang.${SECRET}.method`,
    `io.traqen.javaindex.${SECRET}.main`, `${MAIN}${SECRET}`,
    `com.github.javaparser.JavaParser.${SECRET}`, '__proto__.constructor',
  ]) {
    // firstFrame denotes the first allowlisted symbol, not physical frame zero.
    assert.deepEqual(collect(`${OOM}\n${frame(symbol)}\n${frame(MAIN)}`), { type: OOM, firstFrame: MAIN });
    assert.deepEqual(collect(`${OOM}\n${frame(symbol)}`), { type: OOM, firstFrame: null });
  }
  for (const unsafe of [
    `\tat ${MAIN}(/private/${SECRET}.java:42)`,
    `\tat ${SECRET}/${MAIN}(Main.java:42)`,
    `\tat ${MAIN}(Main.java:42) ${SECRET}`,
    `\tat ${MAIN}(Main.java:42)\x1b[0m`,
    `\tat ${MAIN}(${SECRET})`,
  ]) assert.deepEqual(collect(`${OOM}\n${unsafe}\n${frame(PARSER)}`), { type: OOM, firstFrame: null });
  assert.deepEqual(collect(`${OOM}\n\tat ${MAIN}(${SECRET}.java:123)`), { type: OOM, firstFrame: MAIN });
});

test('never attaches a frame across an unrelated line or nested/second exception', () => {
  for (const separator of [SECRET, '', `Caused by: ${STACK}`, VERSION, '\t... 12 more']) {
    assert.deepEqual(collect(`${OOM}\n${separator}\n${frame(MAIN)}`), { type: OOM, firstFrame: null });
  }
  assert.deepEqual(collect(`${SECRET}\n${OOM}\n${frame(MAIN)}\n${VERSION}`), { type: OOM, firstFrame: MAIN });
});

test('line budget accepts exact boundary and discards the whole oversized line', () => {
  const header = OOM + ': ';
  const exact = header + 'x'.repeat(MAX_LINE - header.length);
  assert.deepEqual(collect(exact + '\n' + frame(MAIN)), { type: OOM, firstFrame: MAIN });
  assert.equal(collect(exact + 'x\n' + frame(MAIN)), null);
  assert.equal(collect('x'.repeat(MAX_LINE + 1) + OOM + '\n'), null);
  assert.deepEqual(collect('x'.repeat(MAX_LINE + 1) + '\n' + OOM), { type: OOM, firstFrame: null });
  assert.deepEqual(collect(`${OOM}\n${'x'.repeat(MAX_LINE + 1)}\n${frame(MAIN)}`), { type: OOM, firstFrame: null });
});

test('total budget never parses a truncated line or scans beyond the fixed prefix', () => {
  assert.equal(collect('\n'.repeat(MAX_BYTES) + OOM + '\n'), null);
  assert.equal(collect('\n'.repeat(MAX_BYTES - OOM.length) + OOM), null);
  assert.deepEqual(collect('\n'.repeat(MAX_BYTES - OOM.length - 1) + OOM + '\n'), { type: OOM, firstFrame: null });
  const collector = createJavaDiagnosticCollector();
  collector.push(Buffer.from(`${OOM}\n`));
  collector.push(Buffer.alloc(MAX_BYTES * 2, 120));
  collector.push(Buffer.from(`\n${frame(MAIN)}`));
  assert.deepEqual(collector.finish(), { type: OOM, firstFrame: null });
});

test('non-buffer inputs fail closed without coercion, even after a recognized type', () => {
  const hostile = { toString() { throw Error('must not coerce'); } };
  for (const input of [undefined, null, OOM, 1, [], {}, hostile, new Uint8Array([10])]) {
    const collector = createJavaDiagnosticCollector();
    collector.push(Buffer.from(`${OOM}\n`));
    collector.push(input);
    collector.push(Buffer.from(`${OOM}\n${frame(MAIN)}`));
    assert.equal(collector.finish(), null);
  }
});


test('non-ASCII message bytes never erase an ASCII type or alias a header prefix', () => {
  for (const prefix of ['', 'Caused by: ', 'Exception in thread "main" ']) {
    for (const message of ['秘密', '\u202esecret', 'café 😀']) {
      const bytes = Buffer.from(`${prefix}${OOM}: ${message}\n${frame(MAIN)}`);
      for (let cut = 0; cut <= bytes.length; cut++) {
        const collector = createJavaDiagnosticCollector();
        collector.push(bytes.subarray(0, cut)); collector.push(bytes.subarray(cut));
        assert.deepEqual(collector.finish(), {type: OOM, firstFrame: MAIN});
      }
    }
  }
  assert.deepEqual(collect(Buffer.concat([Buffer.from(`${OOM}: `), Buffer.from([255]), Buffer.from('\n' + frame(MAIN))])), {type: OOM, firstFrame: MAIN});
  assert.equal(collect(Buffer.concat([Buffer.from([0xea]), Buffer.from(OOM.slice(1))])), null);
  assert.equal(collect(`${OOM}秘密: message`), null);
});

test('first allowlisted frame scanning is bounded to 16 contiguous valid frames', () => {
  const unknown = frame('attacker.Secret.run') + '\n';
  assert.deepEqual(collect(`${OOM}\n${unknown.repeat(MAX_FRAMES - 1)}${frame(MAIN)}`), {type: OOM, firstFrame: MAIN});
  assert.deepEqual(collect(`${OOM}\n${unknown.repeat(MAX_FRAMES)}${frame(MAIN)}`), {type: OOM, firstFrame: null});
  for (const symbol of ['java.util.HashMap.newNode', 'io.traqen.javaindex.CallChainAnalyzer.analyze',
    'io.traqen.javaindex.ConfigLinkage.enrich', 'io.traqen.javaindex.IndexDocument.write',
    'io.traqen.javaindex.SourceAstCache$ParsedFilesCache.pin']) {
    assert.deepEqual(collect(`${OOM}\n${unknown}${frame(symbol)}\n${frame(MAIN)}`), {type: OOM, firstFrame: symbol});
  }
});

test('T103 only exact owned path codes produce fixed hints', () => {
  const symbol = 'io.traqen.javaindex.Main.validateOutput';
  const header = 'java.io.IOException: TRAQEN_PATH_';
  for (const [code, hint] of [['OUTSIDE', '路径不在工作区内'], ['LINK', '路径含符号链接或目录联接'], ['INPUT', '输出不能覆盖输入文件']]) {
    assert.deepEqual(collect(`${header}${code}\r\n${frame(symbol)}\r\n`),
      {type:'java.io.IOException', firstFrame:symbol, pathHint:hint});
  }
  assert.deepEqual(collect(`${header}LINK ${SECRET} /private/path\n${frame(symbol)}`),
    {type:'java.io.IOException', firstFrame:symbol});
});
