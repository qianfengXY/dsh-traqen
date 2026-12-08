import {watchStages} from './stage-watch.js';
import {ensurePrivateDirectory} from './private-cache.js';
import {nullDevice,samePath,gitReadOptions,gitErrorLine,detectPython,javaNames,windowsTreeKill} from './platform.js';
import { spawn } from 'node:child_process';
import * as fs from 'node:fs/promises';
import path from 'node:path';
import { createHash, randomUUID } from 'node:crypto';
import { fileURLToPath } from 'node:url';

export const VERSION = '0.1.1';
// Includes analyzer + viewer capabilities; old same-commit graphs remain readable but stale.
export const ANALYSIS_PROFILE = 'source-v2-framework-inference-landing-v1-brand-v3-line-paths-jpa-mockmvc-v1-mp-service-v1-generic-rules-v1';
export const ANALYSIS_LIMITS = ['source-only', 'no-dependency-jars', 'no-xml-sql', 'config-values-hidden', 'inferred-framework', 'no-mvc-lifecycle', 'no-jpa-cascade-write', 'static-http-test-links-only'];
export const PREFIX = '/yuanwei/v1/';
const PACKAGE = path.dirname(fileURLToPath(import.meta.url));
const SHA = /^[a-f0-9]{40}$/;
export class SafeError extends Error {}
export async function run(command, args, options = {}) {
  if (options.signal?.aborted) throw new SafeError('分析已取消');
  return new Promise((resolve, reject) => {
    // A private process group owns Python's Git child as well as the direct process.
    const grouped = process.platform !== 'win32';
    const env = Object.fromEntries(Object.entries(process.env).filter(([key]) => !key.toUpperCase().startsWith('GIT_')));
    Object.assign(env, { GIT_CONFIG_NOSYSTEM: '1', GIT_CONFIG_SYSTEM: nullDevice(), GIT_CONFIG_GLOBAL: nullDevice(), GIT_TERMINAL_PROMPT: '0', GIT_NO_LAZY_FETCH: '1', GIT_ALLOW_PROTOCOL: '', GIT_NO_REPLACE_OBJECTS: '1', GIT_OPTIONAL_LOCKS: '0' });
    const isGit=/^git(?:\.exe)?$/i.test(path.basename(command));
    const child = spawn(command, args, { cwd: options.cwd, env, stdio: ['ignore', 'pipe', isGit?'pipe':'ignore'], detached: grouped, windowsHide:true });
    const chunks = [], stderr = []; let length = 0, stderrBytes=0, failure = null, escalation, treeRequested=false;
    child.stderr?.on('data',data=>{if(stderrBytes<2048){stderr.push(data.subarray(0,2048-stderrBytes));stderrBytes+=data.length;}});
    const kill = signal => { try { if (grouped && Number.isSafeInteger(child.pid) && child.pid > 1) process.kill(-child.pid, signal); else if(!grouped&&Number.isSafeInteger(child.pid)&&child.pid>1&&!treeRequested){treeRequested=true;const spec=windowsTreeKill(child.pid);const killer=spawn(spec.command,spec.args,{stdio:'ignore',windowsHide:true});killer.on('error',()=>{try{child.kill(signal);}catch{}});} else if(child.exitCode===null)child.kill(signal); } catch { /* already exited */ } };
    const stop = reason => { if (failure) return; failure = reason; kill('SIGTERM'); escalation = setTimeout(() => kill('SIGKILL'), 1000); };
    const abort = () => stop('分析已取消');
    const timer = setTimeout(() => stop('分析超时'), options.timeout ?? 180000);
    const cleanup = () => { clearTimeout(timer); clearTimeout(escalation); options.signal?.removeEventListener('abort', abort); };
    options.signal?.addEventListener('abort', abort, { once: true });
    if (options.signal?.aborted) abort();
    child.stdout.on('data', data => { length += data.length; if (length > (options.limit ?? 8 * 1024 * 1024)) stop('分析输出超过限制'); else if (!failure) chunks.push(data); });
    child.on('error', () => { cleanup(); kill('SIGKILL'); reject(new SafeError(`无法启动 ${path.basename(command)}`)); });
    child.on('close', code => { cleanup(); if (failure) { kill('SIGKILL'); reject(new SafeError(failure)); } else if (code !== 0) reject(new SafeError(isGit?`git 执行失败 (${code})：${gitErrorLine(Buffer.concat(stderr).toString('utf8'))}`:`${path.basename(command)} 执行失败 (${code})；未记录输出以保护配置值`)); else resolve(Buffer.concat(chunks)); });
  });
}
export async function git(root, ...args) { return (await run('git', [...gitReadOptions(root), '-C', root, ...args], { timeout: 15000, limit: 65536 })).toString().trim(); }
let pythonSpec;
export async function runPython(args,options={}){if(!pythonSpec)pythonSpec=detectPython({runner:run,signal:options.signal}).catch(error=>{pythonSpec=undefined;throw new SafeError(error.message);});const spec=await pythonSpec;return run(spec.command,[...spec.args,...args],options);}
const exists = async p => { try { await fs.access(p); return true; } catch { return false; } };
export async function validateRoot(input) {
  if (typeof input !== 'string' || !path.isAbsolute(input)) throw new SafeError('请选择绝对路径的工程文件夹');
  const root = await fs.realpath(input).catch(() => { throw new SafeError('工程文件夹不存在'); });
  if (!(await fs.stat(root)).isDirectory()) throw new SafeError('请选择文件夹');
  const top = await git(root, 'rev-parse', '--show-toplevel');
  if (!samePath(await fs.realpath(top),root)) throw new SafeError('请选择 Git 仓库根目录（支持多模块）');
  if (!(await Promise.all(['pom.xml', 'build.gradle', 'build.gradle.kts', 'settings.gradle', 'settings.gradle.kts'].map(f => exists(path.join(root, f))))).some(Boolean)) throw new SafeError('此工作区不是 Java 工程根；请选择含 Maven / Gradle 构建文件的工程文件夹');
  const files = await run('git', [...gitReadOptions(root), '-C', root, 'ls-files', '-z', '*.java'], { timeout: 15000 });
  if (!files.toString().split('\0').some(f => /(^|\/)src\/(main|test)\/java\/.+\.java$/.test(f))) throw new SafeError('未找到已提交的 src/main/java 或 src/test/java 源码');
  const head = await git(root, 'rev-parse', '--verify', 'HEAD^{commit}');
  if (!SHA.test(head)) throw new SafeError('第一版仅支持 SHA-1 Git 仓库和已有提交');
  const gitdir = await fs.realpath(await git(root, 'rev-parse', '--absolute-git-dir'));
  const commonRaw = await git(root, 'rev-parse', '--git-common-dir');
  const common = await fs.realpath(path.resolve(root, commonRaw));
  return { root, head, gitdir, common };
}
export function workspaceKey(id) { return createHash('sha256').update(id).digest('hex').slice(0, 24); }
export function routeParts(url) {
  const parsed = new URL(url, 'http://localhost'), pathname = parsed.pathname;
  if (!pathname.startsWith(PREFIX)) return null;
  const raw = pathname.slice(PREFIX.length).split('/');
  if (raw.length !== 2 || !/^[a-zA-Z0-9_-]{1,160}$/.test(raw[0])) return null;
  if (!['status.json', 'view.html', 'bind', 'reanalyze', 'intent.json', 'opened', 'settings.json', 'ai-estimate.json', 'ai-generate', 'ai-cancel', 'analysis-preview.json', 'analyze', 'analysis-cancel', 'preferences.json','view-preferences.json','runs.json'].includes(raw[1])) return null;
  for (const [key, value] of parsed.searchParams) {
    if (parsed.searchParams.getAll(key).length !== 1) return null;
    if (key === 'session' && raw[1] === 'intent.json') continue;
    if (key === 'version' && raw[1] === 'view.html' && /^build-[a-zA-Z0-9-]+$/.test(value)) continue;
    if(key==='retry'&&raw[1]==='analysis-preview.json'&&value==='1'&&parsed.searchParams.size===1)continue;
    if (key === 'generate' && raw[1] === 'analysis-preview.json' && ['0', '1'].includes(value) && !parsed.searchParams.has('regenerate') && !parsed.searchParams.has('update')) continue;
    if (['regenerate', 'update'].includes(key) && raw[1] === 'analysis-preview.json' && value === '1' && !parsed.searchParams.has('generate') && !(parsed.searchParams.has('regenerate') && parsed.searchParams.has('update'))) continue;
    return null;
  }
  return { workspaceId: raw[0], file: raw[1] };
}
export { WorkspaceEngine } from './analysis-engine.js';
export async function parseGraph({ root, commit, cache, signal, onProgress=()=>{}, previousBuildId, experimentalEngine = false }) {
  const startedAt = Date.now();
  ensurePrivateDirectory(cache);
  const buildId = `build-${randomUUID()}`, dest = path.join(cache, buildId); await fs.mkdir(dest, { mode: 0o700 });
  const javaSpec=javaNames(process.env.JAVA_HOME);
  const localJava = path.resolve(PACKAGE, '../../.toolchain/jdk/Contents/Home/bin',javaSpec.fallback);
  const java = javaSpec.home && await exists(javaSpec.home) ? javaSpec.home : await exists(localJava) ? localJava : javaSpec.fallback;
  if (!experimentalEngine) await runPython( [path.join(PACKAGE, 'snapshot.py'), '--repo', root, '--commit', commit, '--out', path.join(dest, 'snapshot')], { timeout: 120000, limit: 65536, signal });
  const jar = path.join(PACKAGE, 'runtime', 'traqen-java.jar');
  if (!await exists(jar)) throw new SafeError('缺少分析器，请运行 prepare-runtime.py 后重试（不需要重启 DSH）');
  const index = path.join(dest, 'index.json'), graphPath = path.join(dest, 'view.html');
  const sourceRules = path.join(PACKAGE, 'source-rules.json');
  const configuredRules = JSON.parse(await fs.readFile(sourceRules, 'utf8'));
  const ruleArgs = ['rules','jobRules'].some(key => Array.isArray(configuredRules[key]) && configuredRules[key].length) ? ['--rules', sourceRules] : [];
  const stop=watchStages(path.join(dest,'analyzer-progress.json'),onProgress);
  try {
  if (!experimentalEngine) await run(java, [`-Dtraqen.workspace=${cache}`, '-jar', jar, 'index', '--repo-root', path.join(dest, 'snapshot'), '--archive-commit', commit, '--all-methods', '--discover-roots', '--no-config-values', '--framework-inference', ...ruleArgs, '--progress-out',path.join(dest,'analyzer-progress.json'), '--out', index], { timeout: 180000, signal });
  const details = JSON.parse((await runPython([path.join(PACKAGE, 'product_incremental.py'), experimentalEngine ? 'experimental' : 'facts',
    '--repo', root, '--commit', commit, '--directory', dest, '--cache', path.resolve(cache), '--java', java, ...(previousBuildId?['--previous-build',previousBuildId]:[])], { timeout: 600000, signal })).toString());
  if(details.incremental)onProgress({incremental:details.incremental});
  const computation = { ...(details.computation ?? { path: 'full', engineMode: 'full', reason: 'default-full-computation' }), elapsedMs: Date.now() - startedAt };
  await fs.writeFile(path.join(dest, 'computation.json'), JSON.stringify(computation));
  const data = JSON.parse(await fs.readFile(index, 'utf8'));
  if (!data.nodes?.length) throw new SafeError('没有可显示的方法、表或测试；未用空图冒充分析成功');
  return { buildId, graphPath, computation, analysisProfile: ANALYSIS_PROFILE, nodes: data.nodes?.length ?? 0, edges: data.edges?.length ?? 0, analyzerVersion: data.analyzer?.version ?? data.analyzerVersion ?? '0.11.1' };
  } finally { await stop(); }
}

async function bridge(command, { root, cache, signal, mode, onProgress=()=>{} }, result) {
  const dest = path.join(cache, result.buildId);
  const stop=watchStages(path.join(dest,'stage-events.json'),onProgress);
  try { return JSON.parse((await runPython([path.join(PACKAGE, 'analysis_bridge.py'), command,
    '--index', path.join(dest, 'index.json'), '--snapshot', path.join(dest, 'snapshot'),
    '--out', path.join(dest, 'view.html'), '--cache-root', path.resolve(cache), '--repo', root,
    ...(mode ? ['--mode', mode] : [])],
  { timeout: 180000, limit: 65536, signal })).toString()); } finally {await stop();}
}
export async function verifyGraph(args, result) {
  // A strict draft rejection is data: the engine may perform one targeted repair.
  return bridge('verify', args, result);
}
export async function renderGraph(args, result) {
  const rendered = await bridge('render', args, result);
  if (rendered.ok !== true) throw new SafeError('页面生成失败；上次成功结果保持不变');
  return result;
}
// Explicit deterministic helper for offline callers; never started by attachment/read.
export async function buildGraph(args) {
  const result = await parseGraph(args); await verifyGraph(args, result); return renderGraph(args, result);
}
