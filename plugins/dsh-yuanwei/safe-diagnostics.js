/**
 * Fixed-enum bridge diagnostics. No function returns any untrusted stderr text.
 * parseDiagnostic(stderr): frozen {version, phase, code}, or null.
 * diagnosticMessage(stderr): static Chinese message; invalid input uses a fixed
 * generic message. Wire JSON is canonical compact version/phase/code order,
 * optionally followed by one LF or CRLF, as emitted by diagnostics.py.
 */
export const DIAGNOSTIC_PREFIX = 'YUANWEI_DIAGNOSTIC_V1:';
export const MAX_DIAGNOSTIC_LENGTH = 512;
export const DIAGNOSTIC_PHASES = Object.freeze([
  'CODE_VERIFY', 'CODE_RENDER', 'AI_PREPARE', 'AI_RENDER',
  'SNAPSHOT', 'FILE_FACTS', 'STAGE_WRITE', 'INTERNAL',
]);
export const DIAGNOSTIC_CODES = Object.freeze([
  'CACHE_ACCESS_DENIED', 'CACHE_SHARING_BUSY', 'ARTIFACT_MISSING', 'STORAGE_FULL',
  'INPUT_INVALID', 'ENCODING_FAILED', 'SUBPROCESS_TIMEOUT', 'SUBPROCESS_FAILED',
  'IO_FAILED', 'INTERNAL_FAILURE', 'CODE_INDEX_TOO_LARGE', 'CODE_INDEX_IDENTITY', 'NO_ENTRYPOINTS',
]);
const modules = new Set('product_incremental group_bridge pending_projection code_index owned_inputs fingerprint_bundle ai_bridge analysis_bridge feature_groups feature_reuse snapshot'.split(' '));
const kinds = new Set('CodeIndexIdentityError CodeIndexLimitError CodeIndexError ValueError TypeError KeyError RuntimeError PermissionError FileNotFoundError OSError TimeoutExpired CalledProcessError JSONDecodeError UnicodeDecodeError OverflowError RecursionError BundleValidationError Exception'.split(' '));
const phases = new Set(DIAGNOSTIC_PHASES), codes = new Set(DIAGNOSTIC_CODES);
const phaseLabels = Object.freeze({
  CODE_VERIFY: '代码校验', CODE_RENDER: '代码图谱渲染', AI_PREPARE: 'AI分析准备',
  AI_RENDER: 'AI图谱渲染', SNAPSHOT: '源码快照', FILE_FACTS: '文件分析',
  STAGE_WRITE: '进度记录', INTERNAL: '分析',
});
export const NO_ENTRYPOINTS_MESSAGE = '未识别到任何入口（HTTP 接口、定时任务等），无法生成功能树。若工程使用自定义 Web 框架，请在 source-rules.json 登记入口规则（见 README）。代码图已正常生成。';
const codeMessages = Object.freeze({
  NO_ENTRYPOINTS: NO_ENTRYPOINTS_MESSAGE,
  CODE_INDEX_IDENTITY: '代码索引被拒绝（文件身份不一致）。',
  CODE_INDEX_TOO_LARGE: '本地代码图超过256 MiB处理上限；请选择更小的工程范围，原结果保持不变。',
  CACHE_ACCESS_DENIED: '缓存访问被拒绝；请重试，若持续发生请检查访问权限。',
  CACHE_SHARING_BUSY: '缓存文件正被占用；请稍后重试。',
  ARTIFACT_MISSING: '所需文件缺失；请重新分析。',
  STORAGE_FULL: '存储空间不足；请释放空间后重试。',
  INPUT_INVALID: '输入数据无效；请重新绑定或重新分析。',
  ENCODING_FAILED: '文本编码处理失败；请检查源码编码。',
  SUBPROCESS_TIMEOUT: '分析子进程超时；请稍后重试。',
  SUBPROCESS_FAILED: '分析子进程未成功完成；请重试。',
  IO_FAILED: '文件读写失败；请重试，若持续发生请联系支持。',
  INTERNAL_FAILURE: '内部处理失败；请重试，若持续发生请联系支持。',
});
const GENERIC_MESSAGE = '分析失败，详细信息已隐藏；请重试，若持续发生请联系支持。';

export function parseDiagnostic(stderr) {
  if (typeof stderr !== 'string' || stderr.length > MAX_DIAGNOSTIC_LENGTH
      || /[^\x00-\x7f]/.test(stderr)) return null;
  const line = stderr.endsWith('\r\n') ? stderr.slice(0, -2)
    : stderr.endsWith('\n') ? stderr.slice(0, -1) : stderr;
  if (!line.startsWith(DIAGNOSTIC_PREFIX)) return null;
  const payload = line.slice(DIAGNOSTIC_PREFIX.length);
  let value;
  try { value = JSON.parse(payload); } catch { return null; }
  if (value === null || typeof value !== 'object' || Array.isArray(value)
      || !Object.hasOwn(value, 'version') || !Object.hasOwn(value, 'phase')
      || !Object.hasOwn(value, 'code') || value.version !== 1
      || !phases.has(value.phase) || !codes.has(value.code)) return null;
  // Canonical equality also rejects duplicate keys, added whitespace, escaped
  // spellings, arbitrary fields and multiple markers; JSON.parse alone does not.
  const safe = { version: 1, phase: value.phase, code: value.code };
  if (Object.hasOwn(value, 'kind')) {
    if (!kinds.has(value.kind) || !modules.has(value.module) ||
        !Number.isInteger(value.line) || value.line < 1 || value.line > 99999) return null;
    Object.assign(safe, {kind: value.kind, module: value.module, line: value.line});
  }
  if (JSON.stringify(safe) !== payload) return null;
  return Object.freeze(safe);
}

export function diagnosticMessage(stderr) {
  const value = parseDiagnostic(stderr);
  if (!value) return GENERIC_MESSAGE;
  const frame = value.kind ? `（${value.kind} · ${value.module}:${value.line}）` : '';
  return `${phaseLabels[value.phase]}失败：${codeMessages[value.code]}${frame}`;
}
