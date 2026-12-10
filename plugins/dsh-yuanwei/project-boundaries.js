// Display-only project limitations. Never forward arbitrary analyzer/source text.
const MESSAGES = Object.freeze({
  XML_SQL_NOT_PARSED: '该工程使用 XML Mapper，SQL 暂不解析，表关系缺失。',
  CONTROLLER_PARENT_UNRESOLVED: '控制器父接口/父类不在本次可分析源码中；继承路由可能来自构建生成代码或外部依赖，静态分析无法识别其路由。',
});
export function cleanProjectWarnings(value) {
  if (!Array.isArray(value)) return null;
  const counts = new Map();
  for (const row of value.slice(0, 64)) {
    if (!Object.hasOwn(MESSAGES, row?.code) || !Number.isSafeInteger(row?.count) || row.count < 1 || row.count > 200000) continue;
    counts.set(row.code, Math.max(counts.get(row.code) ?? 0, row.count));
  }
  return [...counts].sort(([a], [b]) => a.localeCompare(b, 'en')).map(([code, count]) => ({ code, count, message: MESSAGES[code] }));
}
export function projectBoundaryWarnings(index) {
  const counts = new Map();
  for (const diagnostic of index?.diagnostics ?? []) if (Object.hasOwn(MESSAGES, diagnostic?.code))
    counts.set(diagnostic.code, (counts.get(diagnostic.code) ?? 0) + 1);
  return cleanProjectWarnings([...counts].map(([code, count]) => ({ code, count })));
}
