import { createHash, randomUUID } from 'node:crypto';
import { lstatSync, writeFileSync } from 'node:fs';
import { writeFile } from 'node:fs/promises';
import path from 'node:path';
import { readOwnedJson } from './input-reference.js';
import { cleanProjectWarnings } from './project-boundaries.js';

// Explicit scalar schemas: a future per-entry map must not silently become pointer data.
function fields(value, names) {
  return Object.fromEntries(names.split(' ').filter(key => value && Object.hasOwn(value, key) &&
    (value[key] === null || ['string', 'number', 'boolean'].includes(typeof value[key]))).map(key => [key, value[key]]));
}
const usage = value => value == null ? value : fields(value, 'model inputTokens outputTokens totalTokens cacheReadTokens cacheWriteTokens reasoningTokens');
const scale = value => value == null ? value : fields(value, 'javaFiles parsedFiles classes methods javaInterfaces httpEndpoints scheduledJobs tables tests');

function totals(value, report) {
  const count = n => Number.isSafeInteger(n) && n >= 0 ? n : undefined;
  return { usage: usage(value.usage),
    callCount: count(value.usageCalls?.length ?? report?.callsCompleted ?? value.callCount),
    groupCount: count(report?.total ?? report?.groups?.length ?? value.groupCount),
    completedGroups: count(report?.completed ?? value.completedGroups) };
}

export function slimPointer(saved) {
  if (!Object.hasOwn(saved, 'analyzedCommit')) {
    const ai = fields(saved, 'version root buildId sourceCommit');
    const g = saved.generation;
    if (g) ai.generation = { ...fields(g, 'provider model reasoningEffort startedAt generatedAt runId'),
      ...totals(g, g.groupProgress ?? g.grouped) };
    return ai;
  }
  const graph = fields(saved, 'root gitRoot projectSubdir buildId analyzedCommit analyzerVersion analysisProfile nodes edges detectedAt startedAt finishedAt durationMs');
  if (saved.analyzerIdentity) graph.analyzerIdentity = fields(saved.analyzerIdentity, 'analyzerVersion jarSha256');
  if (saved.ai) graph.ai = slimPointer(saved.ai);
  const a = saved.analysis;
  if (a) {
    graph.analysis = { ...fields(a, 'runId state stage stageIndex percent elapsedMs startedAt finishedAt automatic codePublished hasFeatureTree featureMode willCallModel featureErrorCount featurePendingCount unassignedEntryCount newEntryCount sourceChanged'),
      ...totals(a, a.groupProgress ?? a.progress), publishedScale: scale(a.publishedScale),
      // Code reuse needs only these fixed counters and two known warning codes.
      projectWarnings: cleanProjectWarnings(a.projectWarnings),
      ...(a.progress ? { progress: { ...fields(a.progress, 'commit groupMode percent'), scale: scale(a.progress.scale) } } : {}) };
  }
  return graph;
}

export const isAnalysisDetail = name => /^analysis-[a-f0-9-]{36}\.json$/.test(name);
function detailPath(cache, buildId, name) {
  if (!/^build-[a-zA-Z0-9-]+$/.test(buildId) || !isAnalysisDetail(name)) throw Error('Invalid publication identity');
  const build = path.join(cache, buildId);
  for (const dir of [cache, build]) {
    const stat = lstatSync(dir);
    if (!stat.isDirectory() || (process.getuid && stat.uid !== process.getuid())) throw Error('Invalid publication directory');
  }
  return path.join(build, name);
}

// A terminal update can target an already published build. Append a fresh immutable
// snapshot before CAS: a rejected publication cannot change the old pointer's data.
function stage(cache, saved) {
  const pointer = slimPointer(saved);
  if (!saved.analysis) return { pointer };
  const name = `analysis-${randomUUID()}.json`;
  let file;
  try { file = detailPath(cache, saved.buildId, name); }
  catch (error) {
    // An in-memory builder may publish status without a restorable build directory.
    if (error.code === 'ENOENT') return { pointer };
    throw error;
  }
  const bytes = Buffer.from(JSON.stringify(saved.analysis));
  pointer.analysisDetail = { name, sha256: createHash('sha256').update(bytes).digest('hex') };
  return { pointer, file, bytes };
}
const exclusive = { flag: 'wx', mode: 0o600 };
export async function stageGraphPointer(cache, saved) {
  const { pointer, file, bytes } = stage(cache, saved);
  if (file) await writeFile(file, bytes, exclusive);
  return pointer;
}
export function stageGraphPointerSync(cache, saved) {
  const { pointer, file, bytes } = stage(cache, saved);
  if (file) writeFileSync(file, bytes, exclusive);
  return pointer;
}

export async function publishedAnalysis(cache, saved) {
  const ref = saved.analysisDetail;
  if (!ref) return saved.analysis; // Legacy inline snapshot.
  try {
    const file = detailPath(cache, saved.buildId, ref.name);
    const { value, sha256 } = await readOwnedJson(file, cache, 256 * 1024 * 1024);
    if (sha256 === ref.sha256 && value?.runId === saved.analysis?.runId) return value;
  } catch { /* Missing diagnostics must not hide a valid graph. */ }
  return saved.analysis;
}
