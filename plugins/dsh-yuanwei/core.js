import {watchStages} from './stage-watch.js';
import {ensurePrivateDirectory,assertPrivateFile} from './private-cache.js';
import {projectBoundaryWarnings} from './project-boundaries.js';
import {diagnosticMessage,parseDiagnostic} from './safe-diagnostics.js';
import {nullDevice,samePath,gitReadOptions,gitErrorLine,detectPython,javaNames,windowsTreeKill} from './platform.js';
import { spawn } from 'node:child_process';
import * as fs from 'node:fs/promises';
import path from 'node:path';
import { createHash, randomUUID } from 'node:crypto';
import { fileURLToPath } from 'node:url';

export const VERSION = '0.1.1';
// Includes analyzer + viewer capabilities; old same-commit graphs remain readable but stale.
export const ANALYSIS_PROFILE = 'source-v2-framework-inference-landing-v1-brand-v3-line-paths-jpa-mockmvc-v1-mp-service-v1-generic-rules-v1-project-scope-mp-mapper-java21-v1-t87-service-xml-counts-controller-boundary-v1';
export const ANALYSIS_LIMITS = ['source-only', 'no-dependency-jars', 'no-xml-sql', 'config-values-hidden', 'inferred-framework', 'no-mvc-lifecycle', 'no-jpa-cascade-write', 'static-http-test-links-only'];
export const PREFIX = '/yuanwei/v1/';
const PACKAGE = path.dirname(fileURLToPath(import.meta.url));
const SHA = /^[a-f0-9]{40}$/;
const OWNED_PYTHON_DIAGNOSTIC = Symbol('owned-python-diagnostic');
const DIAGNOSTIC_BRIDGES = new Set(['analysis_bridge.py','ai_bridge.py']);
async function admitsPythonDiagnostic(args) {
  if (typeof args[0] !== 'string') return false;
  const name = path.basename(args[0]);
  if (!DIAGNOSTIC_BRIDGES.has(name) || !samePath(path.resolve(args[0]),path.join(PACKAGE,name))) return false;
  try { return samePath(await fs.realpath(args[0]),path.join(await fs.realpath(PACKAGE),name)); }
  catch { return false; }
}
export class SafeError extends Error {}
export async function run(command, args, options = {}) {
  if (options.signal?.aborted) throw new SafeError('分析已取消');
  return new Promise((resolve, reject) => {
    // A private process group owns Python's Git child as well as the direct process.
    const grouped = process.platform !== 'win32';
    const env = Object.fromEntries(Object.entries(process.env).filter(([key]) => !key.toUpperCase().startsWith('GIT_')));
    Object.assign(env, { GIT_CONFIG_NOSYSTEM: '1', GIT_CONFIG_SYSTEM: nullDevice(), GIT_CONFIG_GLOBAL: nullDevice(), GIT_TERMINAL_PROMPT: '0', GIT_NO_LAZY_FETCH: '1', GIT_ALLOW_PROTOCOL: '', GIT_NO_REPLACE_OBJECTS: '1', GIT_OPTIONAL_LOCKS: '0' });
    const isGit=/^git(?:\.exe)?$/i.test(path.basename(command));
    const diagnostic = options[OWNED_PYTHON_DIAGNOSTIC] === true;
    const child = spawn(command, args, { cwd: options.cwd, env, stdio: ['ignore', 'pipe', isGit||diagnostic?'pipe':'ignore'], detached: grouped, windowsHide:true });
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
    child.on('close', code => {
      cleanup();
      if (failure) { kill('SIGKILL'); reject(new SafeError(failure)); }
      else if (code !== 0) {
        const text = Buffer.concat(stderr).toString('utf8');
        const parsed = diagnostic ? parseDiagnostic(text) : null;
        const message = isGit ? `git 执行失败 (${code})：${gitErrorLine(text)}`
          : diagnostic ? `${diagnosticMessage(text)}（诊断：${parsed?.phase??'INTERNAL'}/${parsed?.code??'INTERNAL_FAILURE'}；退出码 ${code}）`
          : `${path.basename(command)} 执行失败 (${code})；未记录输出以保护配置值`;
        reject(new SafeError(message));
      } else resolve(Buffer.concat(chunks));
    });
  });
}
// Resolve only .git markers, never repository configuration or build-file contents.
// Per-command safe.directory must trust the actual repository, not just a selected module.
export async function repositoryRoot(input) {
  const selected = await fs.realpath(input); let current = selected;
  for (let depth = 0; depth < 128; depth++) {
    try { const marker = await fs.lstat(path.join(current, '.git')); if (marker.isSymbolicLink()) throw new SafeError('Git 元数据不能是符号链接'); return current; }
    catch (error) { if (error instanceof SafeError) throw error; if (error.code !== 'ENOENT' && error.code !== 'ENOTDIR') throw error; }
    const parent = path.dirname(current); if (parent === current) break; current = parent;
  }
  return selected; // Preserve Git's sanitized first-line error for a non-repository.
}
export async function git(root, ...args) { const repository = await repositoryRoot(root); return (await run('git', [...gitReadOptions(repository), '-C', root, ...args], { timeout: 15000, limit: 65536 })).toString().trim(); }
let pythonSpec;
// The JSON byte protocol must not depend on Windows' ANSI pipe encoding.
// Enable UTF-8 for this owned child only; never change the user's OS locale.
export async function runPython(args,options={}){if(!pythonSpec)pythonSpec=detectPython({runner:run,signal:options.signal}).catch(error=>{pythonSpec=undefined;throw new SafeError(error.message);});const spec=await pythonSpec;const diagnostic=await admitsPythonDiagnostic(args);return run(spec.command,[...spec.args,'-X','utf8',...args],{...options,[OWNED_PYTHON_DIAGNOSTIC]:diagnostic});}
const exists = async p => { try { await fs.access(p); return true; } catch { return false; } };
const BUILD_FILES = new Set(['pom.xml','build.gradle','build.gradle.kts','settings.gradle','settings.gradle.kts']);
const STANDARD_JAVA = /(^|\/)src\/(main|test)\/java\/.+\.java$/;
export async function committedProjectFiles(root, commit) {
  if (!SHA.test(commit)) throw new SafeError('仅支持完整的 Git SHA-1 提交');
  const gitRoot = await fs.realpath(await git(root,'rev-parse','--show-toplevel'));
  const relative = path.relative(gitRoot,root);
  if (relative === '..' || relative.startsWith('..'+path.sep) || path.isAbsolute(relative)) throw new SafeError('工程必须位于所选 Git 仓库内');
  const projectSubdir = relative.split(path.sep).join('/'), prefix = projectSubdir ? projectSubdir+'/' : '';
  const bytes = await run('git',[...gitReadOptions(gitRoot),'-C',gitRoot,'ls-tree','-r','-z','--full-tree',commit],{timeout:30000,limit:16*1024*1024});
  const names=bytes.toString('utf8').split('\0').flatMap(record=>{const split=record.indexOf('\t');if(split<0 || !/^100(?:644|755) blob [a-f0-9]{40}$/.test(record.slice(0,split)))return [];const name=record.slice(split+1);return name && (!prefix || name.startsWith(prefix))?[name]:[];});
  return {gitRoot,projectSubdir,names};
}
export function analyzerBudget(javaFiles) {
  const count = Number.isSafeInteger(javaFiles) && javaFiles >= 0 ? javaFiles : 0;
  return {javaFiles:count,timeoutMs:Math.min(1_800_000,Math.max(180_000,60_000+count*1_000))};
}
export async function validateRoot(input) {
  if (typeof input !== 'string' || !path.isAbsolute(input)) throw new SafeError('请选择绝对路径的工程文件夹');
  let root = await fs.realpath(input).catch(() => { throw new SafeError('工程文件夹不存在'); });
  if (!(await fs.stat(root)).isDirectory()) throw new SafeError('请选择文件夹');
  const gitRoot = await fs.realpath(await git(root,'rev-parse','--show-toplevel'));
  const head = await git(root,'rev-parse','--verify','HEAD^{commit}');
  if (!SHA.test(head)) throw new SafeError('第一版仅支持 SHA-1 Git 仓库和已有提交');
  const all = await committedProjectFiles(gitRoot,head);
  const hasBuild = prefix => all.names.some(name => name.startsWith(prefix) && BUILD_FILES.has(name.slice(prefix.length)));
  let projectSubdir = path.relative(gitRoot,root).split(path.sep).join('/');
  if (projectSubdir === '..' || projectSubdir.startsWith('../') || path.isAbsolute(projectSubdir)) throw new SafeError('工程必须位于 Git 仓库内');
  if (!hasBuild(projectSubdir ? projectSubdir+'/' : '')) {
    if (projectSubdir) throw new SafeError('请选择含已提交 Maven / Gradle 构建文件的工程文件夹');
    let candidates = [...new Set(all.names.filter(name=>BUILD_FILES.has(path.posix.basename(name))).map(name=>path.posix.dirname(name)).filter(name=>name!=='.' && !name.split('/').some(p=>['target','build','node_modules','.git'].includes(p))))];
    candidates = candidates.filter(name=>all.names.some(file=>file.startsWith(name+'/') && STANDARD_JAVA.test(file)));
    if (!candidates.length) throw new SafeError('此仓库未找到已提交的 Java 工程根（Maven / Gradle）');
    const depth = Math.min(...candidates.map(name=>name.split('/').length)); candidates=candidates.filter(name=>name.split('/').length===depth).sort();
    if (candidates.length !== 1) { const error=new SafeError('仓库包含多个 Java 工程根，请明确选择：'+candidates.join('、')); error.projectCandidates=candidates.slice(0,64).map(name=>({label:name,root:path.join(gitRoot,...name.split('/'))})); throw error; }
    projectSubdir=candidates[0];const expected=path.join(gitRoot,...projectSubdir.split('/'));root=await fs.realpath(expected);
    if (!samePath(root,expected)) throw new SafeError('自动发现的 Java 工程目录不能经过符号链接');
  }
  const prefix=projectSubdir?projectSubdir+'/':'';
  if (!all.names.some(name=>(!prefix || name.startsWith(prefix)) && STANDARD_JAVA.test(name))) throw new SafeError('未找到已提交的 src/main/java 或 src/test/java 源码');
  const gitdir=await fs.realpath(await git(gitRoot,'rev-parse','--absolute-git-dir'));
  const commonRaw=await git(gitRoot,'rev-parse','--git-common-dir'),common=await fs.realpath(path.resolve(gitRoot,commonRaw));
  return {root,gitRoot,projectSubdir,head,gitdir,common};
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
  const source = await committedProjectFiles(root,commit), budget = analyzerBudget(source.names.filter(name=>STANDARD_JAVA.test(name)).length);
  const buildId = `build-${randomUUID()}`, dest = path.join(cache, buildId); await fs.mkdir(dest, { mode: 0o700 });
  const javaSpec=javaNames(process.env.JAVA_HOME);
  const localJava = path.resolve(PACKAGE, '../../.toolchain/jdk/Contents/Home/bin',javaSpec.fallback);
  const java = javaSpec.home && await exists(javaSpec.home) ? javaSpec.home : await exists(localJava) ? localJava : javaSpec.fallback;
  const metadataPath = path.join(dest, 'project-metadata.json');
  if (!experimentalEngine) {
    await runPython( [path.join(PACKAGE, 'snapshot.py'), '--repo', root, '--commit', commit, '--out', path.join(dest, 'snapshot')], { timeout: 120000, limit: 65536, signal });
    // Separate committed identifiers/counts, never XML in the Java-only snapshot/model input.
    try { await runPython([path.join(PACKAGE, 'xml_mapper_metadata.py'), '--repo', root, '--commit', commit, '--out', metadataPath], { timeout: 120000, limit: 65536, signal }); }
    catch (error) { if (signal?.aborted) throw error; throw new SafeError('Mapper XML 元数据计数未完成（仅支持有界 UTF-8 标准 Mapper）；未解析 SQL，上次成功结果保持不变'); }
    assertPrivateFile(metadataPath);
  }
  const jar = path.join(PACKAGE, 'runtime', 'traqen-java.jar');
  if (!await exists(jar)) throw new SafeError('缺少分析器，请运行 prepare-runtime.py 后重试（不需要重启 DSH）');
  const index = path.join(dest, 'index.json'), graphPath = path.join(dest, 'view.html');
  const sourceRules = path.join(PACKAGE, 'source-rules.json');
  const configuredRules = JSON.parse(await fs.readFile(sourceRules, 'utf8'));
  const ruleArgs = ['rules','jobRules'].some(key => Array.isArray(configuredRules[key]) && configuredRules[key].length) ? ['--rules', sourceRules] : [];
  const stop=watchStages(path.join(dest,'analyzer-progress.json'),onProgress);
  try {
  if (!experimentalEngine) {
    const javaStarted=Date.now();
    try { await run(java, [`-Dtraqen.workspace=${cache}`, '-jar', jar, 'index', '--repo-root', path.join(dest, 'snapshot'), '--archive-commit', commit, '--all-methods', '--discover-roots', '--no-config-values', '--framework-inference', '--project-metadata',metadataPath, ...ruleArgs, '--progress-out',path.join(dest,'analyzer-progress.json'), '--out', index], { timeout: budget.timeoutMs, signal }); }
    catch(error){if(error instanceof SafeError && error.message==='分析超时')throw new SafeError(`Java 分析超时：${budget.javaFiles} 个已提交 Java 源文件，已用 ${Math.ceil((Date.now()-javaStarted)/1000)} 秒，本次上限 ${budget.timeoutMs/1000} 秒；上次成功结果保持不变`);throw error;}
  }
  const details = JSON.parse((await runPython([path.join(PACKAGE, 'product_incremental.py'), experimentalEngine ? 'experimental' : 'facts',
    '--repo', root, '--commit', commit, '--directory', dest, '--cache', path.resolve(cache), '--java', java, ...(previousBuildId?['--previous-build',previousBuildId]:[])], { timeout: Math.min(3_600_000,Math.max(600000,budget.timeoutMs*3)), signal })).toString());
  if(details.incremental)onProgress({incremental:details.incremental});
  const computation = { ...(details.computation ?? { path: 'full', engineMode: 'full', reason: 'default-full-computation' }), elapsedMs: Date.now() - startedAt, javaFiles:budget.javaFiles, javaTimeoutMs:budget.timeoutMs, gitRoot:source.gitRoot, projectSubdir:source.projectSubdir };
  await fs.writeFile(path.join(dest, 'computation.json'), JSON.stringify(computation));
  const data = JSON.parse(await fs.readFile(index, 'utf8'));
  if (!data.nodes?.length) throw new SafeError('没有可显示的方法、表或测试；未用空图冒充分析成功');
  return { buildId, graphPath, computation, projectWarnings: projectBoundaryWarnings(data), analysisProfile: ANALYSIS_PROFILE, nodes: data.nodes?.length ?? 0, edges: data.edges?.length ?? 0, analyzerVersion: data.analyzer?.version ?? data.analyzerVersion ?? '0.11.1' };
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
