import test from 'node:test';
import assert from 'node:assert/strict';
import {
  DIAGNOSTIC_PREFIX, MAX_DIAGNOSTIC_LENGTH, DIAGNOSTIC_PHASES, DIAGNOSTIC_CODES,
  parseDiagnostic, diagnosticMessage,
} from '../safe-diagnostics.js';

const SECRET = 'DUMMY_SECRET_MUST_NEVER_APPEAR';
const PATH = 'C:\\DUMMY_PRIVATE_PATH\\private.json';
const ENV = 'DUMMY_TOKEN=DUMMY_PRIVATE_ENV_VALUE';
const value = (phase = 'CODE_RENDER', code = 'CACHE_ACCESS_DENIED') => ({ version: 1, phase, code });
const marker = (phase, code) => DIAGNOSTIC_PREFIX + JSON.stringify(value(phase, code));
const wrap = payload => DIAGNOSTIC_PREFIX + JSON.stringify(payload);
const generic = diagnosticMessage('');

function rejected(input) {
  assert.equal(parseDiagnostic(input), null);
  assert.equal(diagnosticMessage(input), generic);
  for (const forbidden of [SECRET, PATH, ENV, 'DUMMY_PRIVATE', 'Traceback']) {
    assert.ok(!diagnosticMessage(input).includes(forbidden));
  }
}

test('canonical Python marker is parsed with only a frozen exact schema', () => {
  const text = 'YUANWEI_DIAGNOSTIC_V1:{"version":1,"phase":"CODE_RENDER","code":"CACHE_ACCESS_DENIED"}';
  assert.deepEqual(parseDiagnostic(text), value());
  assert.deepEqual(parseDiagnostic(text + '\n'), value());
  assert.deepEqual(parseDiagnostic(text + '\r\n'), value());
  assert.ok(Object.isFrozen(parseDiagnostic(text)));
  assert.throws(() => { parseDiagnostic(text).code = SECRET; }, TypeError);
});

test('every fixed phase and code has a readable static Chinese message', () => {
  assert.equal(DIAGNOSTIC_PHASES.length, 8);
  assert.equal(DIAGNOSTIC_CODES.length, 12);
  assert.match(diagnosticMessage(marker('CODE_VERIFY', 'CODE_INDEX_TOO_LARGE')), /256 MiB/);
  for (const phase of DIAGNOSTIC_PHASES) {
    for (const code of DIAGNOSTIC_CODES) {
      const text = marker(phase, code);
      assert.deepEqual(parseDiagnostic(text), value(phase, code));
      const message = diagnosticMessage(text);
      assert.match(message, /失败：/);
      assert.match(message, /[\u4e00-\u9fff]/);
      assert.notEqual(message, generic);
      assert.ok(!message.includes(text));
    }
  }
});

test('access denied does not claim every WinError 5 is a transient sharing conflict', () => {
  assert.match(diagnosticMessage(marker('STAGE_WRITE', 'CACHE_ACCESS_DENIED')), /访问被拒绝/);
  assert.doesNotMatch(diagnosticMessage(marker('STAGE_WRITE', 'CACHE_ACCESS_DENIED')), /正被占用|瞬时|暂时/);
  assert.match(diagnosticMessage(marker('STAGE_WRITE', 'CACHE_SHARING_BUSY')), /正被占用/);
});

test('missing, extra, nested, array, null and wrong-typed schema fields are rejected', () => {
  for (const payload of [
    null, [], 'string', 1, true, {}, { version: 1, phase: 'CODE_RENDER' },
    { ...value(), version: '1' }, { ...value(), version: true }, { ...value(), version: 2 },
    { ...value(), phase: ['CODE_RENDER'] }, { ...value(), code: { value: 'CACHE_ACCESS_DENIED' } },
    { ...value(), raw: SECRET }, { ...value(), path: PATH }, { ...value(), environment: ENV },
    { ...value(), phase: null }, { ...value(), code: 1 },
  ]) rejected(wrap(payload));
});

test('unknown phase/code values and prototype-like enum values are rejected', () => {
  for (const phase of [SECRET, '__proto__', 'constructor', 'code_render', ' CODE_RENDER']) {
    rejected(marker(phase, 'CACHE_ACCESS_DENIED'));
  }
  for (const code of [SECRET, '__proto__', 'constructor', 'CACHE_ACCESS_DENIED\n', 'UNKNOWN']) {
    rejected(marker('CODE_RENDER', code));
  }
  rejected(DIAGNOSTIC_PREFIX + '{"version":1,"phase":"CODE_RENDER","code":"CACHE_ACCESS_DENIED","__proto__":{"polluted":true}}');
  assert.equal({}.polluted, undefined);
});

test('duplicate keys and noncanonical encodings cannot bypass exact schema checks', () => {
  for (const payload of [
    '{"version":0,"version":1,"phase":"CODE_RENDER","code":"CACHE_ACCESS_DENIED"}',
    '{"version":1,"phase":"INTERNAL","phase":"CODE_RENDER","code":"CACHE_ACCESS_DENIED"}',
    '{"version":1,"phase":"CODE_RENDER","code":"INTERNAL_FAILURE","code":"CACHE_ACCESS_DENIED"}',
    '{"version":1.0,"phase":"CODE_RENDER","code":"CACHE_ACCESS_DENIED"}',
    '{ "version":1,"phase":"CODE_RENDER","code":"CACHE_ACCESS_DENIED"}',
    '{"phase":"CODE_RENDER","version":1,"code":"CACHE_ACCESS_DENIED"}',
    '{"version":1,"phase":"CODE_\\u0052ENDER","code":"CACHE_ACCESS_DENIED"}',
  ]) rejected(DIAGNOSTIC_PREFIX + payload);
});

test('arbitrary stderr, multiple markers and any surrounding raw text have no raw fallback', () => {
  const good = marker();
  for (const input of [
    SECRET, `Traceback: ${SECRET} ${PATH} ${ENV}`, `${SECRET}\n${good}`, `${good}\n${SECRET}`,
    `${good}\n${good}`, `${good}\n\n`, ` ${good}`, `${good} `, good + '\r',
    good + '\0', 'YUANWEI_DIAGNOSTIC_V2:' + JSON.stringify(value()),
  ]) rejected(input);
});

test('bounded ASCII input is checked without coercing non-string objects', () => {
  const hostile = { toString() { throw Error('must not coerce input'); } };
  for (const input of [undefined, null, 1, true, [], {}, hostile, Buffer.from(marker()),
    'x'.repeat(MAX_DIAGNOSTIC_LENGTH + 1), marker() + ' '.repeat(MAX_DIAGNOSTIC_LENGTH),
    '\ufeff' + marker(), marker() + '\u2028', marker() + '秘密', DIAGNOSTIC_PREFIX + '{']) {
    rejected(input);
  }
});

test('invalid diagnostic marker never leaks dummy exception/path/environment values', () => {
  const invalid = DIAGNOSTIC_PREFIX + JSON.stringify({
    ...value(), exception: SECRET, stderr: `${PATH}\n${ENV}`, args: [SECRET],
  });
  rejected(invalid);
  assert.match(diagnosticMessage(invalid), /详细信息已隐藏/);
});

test('identity frame allowlist', () => {
  const frame = {...value('FILE_FACTS','CODE_INDEX_IDENTITY'),kind:'CodeIndexIdentityError',module:'code_index',line:146};
  assert.match(diagnosticMessage(wrap(frame)), /文件分析失败：代码索引被拒绝（文件身份不一致）。.*code_index:146/);
  for (const bad of [{kind:SECRET},{module:PATH},{line:0},{line:SECRET},{extra:ENV}]) rejected(wrap({...frame,...bad}));
});
