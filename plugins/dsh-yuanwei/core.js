import { MAX_POINTER_BYTES } from './build-retention.js';
import {watchStages} from './stage-watch.js';
import {readVerificationReport} from './verify-report.js';
import {createJavaDiagnosticCollector,saveJavaDiagnosticReceipt} from './java-diagnostics.js';
import {ensurePrivateDirectory,assertPrivateFile,checkedWindowsRoot} from './private-cache.js';
import {readIndexSummary} from './index-summary.js';
import {scrubEnvironment,scaledTimeout,fileMiB,javaMajor,runtimeJarIdentity,diskHeadroom,pointerBuildIds} from './resilience.js';
import {writeCodeCheckpoint,findCodeCheckpoint,adoptCodeCheckpoint,readCheckpointSourceRules} from './code-checkpoint.js';
import {diagnosticMessage,parseDiagnostic} from './safe-diagnostics.js';
import {nullDevice,samePath,gitReadOptions,gitErrorLine,detectPython,javaNames,windowsTreeKill} from './platform.js';
import { spawn } from 'node:child_process';
import * as fs from 'node:fs/promises';
import path from 'node:path';
import os from 'node:os';
import { createHash, randomUUID } from 'node:crypto';
import { fileURLToPath } from 'node:url';

export const VERSION = '0.1.5';
// Includes analyzer + viewer capabilities; old same-commit graphs remain readable but stale.
export const ANALYSIS_PROFILE = 'source-v2-framework-inference-landing-v1-brand-v3-line-paths-jpa-mockmvc-v1-mp-service-v1-generic-rules-v1-project-scope-mp-mapper-java21-v1-t87-service-xml-counts-controller-boundary-v1';
export const ANALYSIS_LIMITS = ['source-only', 'no-dependency-jars', 'no-xml-sql', 'config-values-hidden', 'inferred-framework', 'no-mvc-lifecycle', 'no-jpa-cascade-write', 'static-http-test-links-only'];
export const PREFIX = '/yuanwei/v1/';
const PACKAGE = path.dirname(fileURLToPath(import.meta.url));
const SHA = /^[a-f0-9]{40}$/;
const OWNED_PYTHON_DIAGNOSTIC = Symbol('owned-python-diagnostic');
const OWNED_JAVA_DIAGNOSTIC = Symbol('owned-java-diagnostic');
const OWNED_JAVA_VERSION = Symbol('owned-java-version');
const DIAGNOSTIC_BRIDGES = new Set(['analysis_bridge.py','ai_bridge.py','product_incremental.py','group_bridge.py','pending_projection.py']);
async function admitsPythonDiagnostic(args) {
  if (typeof args[0] !== 'string') return false;
  const name = path.basename(args[0]);
  if (!DIAGNOSTIC_BRIDGES.has(name) || !samePath(path.resolve(args[0]),path.join(PACKAGE,name))) return false;
  try { return samePath(await fs.realpath(args[0]),path.join(await fs.realpath(PACKAGE),name)); }
  catch { return false; }
}
export class SafeError extends Error {}
export function ownedJavaEnvironment(source) {
  const injected = new Set(['JAVA_TOOL_OPTIONS','_JAVA_OPTIONS','JDK_JAVA_OPTIONS']);
  return Object.fromEntries(Object.entries(source).filter(([key])=>!injected.has(key.toUpperCase())));
}
export async function run(command, args, options = {}) {
  if (options.signal?.aborted) throw new SafeError('分析已取消');
  return new Promise((resolve, reject) => {
    // A private process group owns Python's Git child as well as the direct process.
    const grouped = process.platform !== 'win32';
    const inherited = options[OWNED_JAVA_DIAGNOSTIC] === true ? ownedJavaEnvironment(scrubEnvironment(process.env)) : scrubEnvironment(process.env);
    const env = Object.fromEntries(Object.entries(inherited).filter(([key]) => !key.toUpperCase().startsWith('GIT_')));
    Object.assign(env, { GIT_CONFIG_NOSYSTEM: '1', GIT_CONFIG_SYSTEM: nullDevice(), GIT_CONFIG_GLOBAL: nullDevice(), GIT_TERMINAL_PROMPT: '0', GIT_NO_LAZY_FETCH: '1', GIT_ALLOW_PROTOCOL: '', GIT_NO_REPLACE_OBJECTS: '1', GIT_OPTIONAL_LOCKS: '0' });
    const isGit=/^git(?:\.exe)?$/i.test(path.basename(command));
    const diagnostic = options[OWNED_PYTHON_DIAGNOSTIC] === true;
    const javaVersion = options[OWNED_JAVA_VERSION] === true;
    const javaDiagnostic = options[OWNED_JAVA_DIAGNOSTIC] === true && !javaVersion ? createJavaDiagnosticCollector() : null;
    const child = spawn(command, args, { cwd: options.cwd, env, stdio: ['ignore', 'pipe', isGit||diagnostic||javaDiagnostic||javaVersion?'pipe':'ignore'], detached: grouped, windowsHide:true });
    const chunks = [], stderr = []; let length = 0, stderrBytes=0, failure = null, escalation, treeRequested=false;
    child.stderr?.on('data',data=>{if(javaDiagnostic){javaDiagnostic.push(data);return;}if(stderrBytes<2048){stderr.push(data.subarray(0,2048-stderrBytes));stderrBytes+=data.length;}});
    const kill = signal => { try { if (grouped && Number.isSafeInteger(child.pid) && child.pid > 1) process.kill(-child.pid, signal); else if(!grouped&&Number.isSafeInteger(child.pid)&&child.pid>1&&!treeRequested){treeRequested=true;const spec=windowsTreeKill(child.pid);const killer=spawn(spec.command,spec.args,{stdio:'ignore',windowsHide:true});killer.on('error',()=>{try{child.kill(signal);}catch{}});} else if(child.exitCode===null)child.kill(signal); } catch { /* already exited */ } };
    const stop = reason => { if (failure) return; failure = reason; kill('SIGTERM'); escalation = setTimeout(() => kill('SIGKILL'), 1000); };
    const abort = () => stop('分析已取消');
    const timer = setTimeout(() => stop('分析超时'), options.timeout ?? 180000);
    // A long job is judged by progress, not only by one wall clock: the heartbeat file must keep changing.
    let beat = null;
    if (options.heartbeat?.file && options.heartbeat.idleMs > 0) {
      let last = Date.now(), seen = null;
      beat = setInterval(() => { fs.stat(options.heartbeat.file).then(info => { if (info.mtimeMs !== seen) { seen = info.mtimeMs; last = Date.now(); } }, () => {}).finally(() => { if (Date.now() - last > options.heartbeat.idleMs) stop('分析无进展超时'); }); }, options.heartbeat.pollMs ?? 5000);
      beat.unref?.();
    }
    const cleanup = () => { clearTimeout(timer); clearTimeout(escalation); clearInterval(beat); options.signal?.removeEventListener('abort', abort); };
    options.signal?.addEventListener('abort', abort, { once: true });
    if (options.signal?.aborted) abort();
    child.stdout.on('data', data => { length += data.length; if (length > (options.limit ?? 8 * 1024 * 1024)) stop('分析输出超过限制'); else if (!failure) { if (options.onChunk) { try { options.onChunk(data); } catch { stop('分析输出无法处理'); } } else chunks.push(data); } });
    child.on('error', () => { cleanup(); kill('SIGKILL'); reject(new SafeError(`无法启动 ${path.basename(command)}`)); });
    child.on('close', code => {
      cleanup();
      if (failure) { kill('SIGKILL'); reject(new SafeError(failure)); }
      else if (code !== 0) {
        const text = Buffer.concat(stderr).toString('utf8');
        const parsed = diagnostic ? parseDiagnostic(text) : null;
        const javaFailure = Number.isInteger(code) && code > 0 ? javaDiagnostic?.finish() : null;
        const message = isGit ? `git 执行失败 (${code})：${gitErrorLine(text)}`
          : diagnostic ? `${diagnosticMessage(text)}（诊断：${parsed?.phase??'INTERNAL'}/${parsed?.code??'INTERNAL_FAILURE'}；退出码 ${code}）`
          : javaFailure ? `Java 执行失败 (${code})；${javaFailure.type}${javaFailure.pathHint ? '；'+javaFailure.pathHint : ''}${javaFailure.firstFrame ? '；首个白名单帧 '+javaFailure.firstFrame : ''}`
          : `${path.basename(command)} 执行失败 (${code})；未记录输出以保护配置值`;
        const error = new SafeError(message);
        if(javaDiagnostic)error.javaExitCode=code;
        if(javaFailure)error.javaDiagnostic=javaFailure;
        reject(error);
      } else resolve(javaVersion ? Buffer.concat([...chunks,...stderr]) : Buffer.concat(chunks));
    });
  });
}
// Resolve only .git markers, never repository configuration or build-file contents.
// Per-command safe.directory must trust the actual repository, not just a selected module.
async function selectedDirectory(input) {
  return process.platform==='win32' ? checkedWindowsRoot(input) : fs.realpath(input);
}
export async function repositoryRoot(input) {
  const selected = await selectedDirectory(input); let current = selected;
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
  // Stream the listing: a repository with a million files must not need one 16 MiB buffer.
  const names=[],decoder=new TextDecoder('utf-8',{fatal:true,ignoreBOM:true}),MAX_RECORD=64*1024,MAX_NAMES=2_000_000;let pending=Buffer.alloc(0);
  const take=raw=>{
    let record;try{record=decoder.decode(raw);}catch{throw new SafeError('Git 文件列表不是有效 UTF-8');}
    const split=record.indexOf('\t');if(split<0 || !/^100(?:644|755) blob [a-f0-9]{40}$/.test(record.slice(0,split)))return;
    const name=record.slice(split+1);if(name && (!prefix || name.startsWith(prefix))){if(names.length>=MAX_NAMES)throw new SafeError('Git 文件列表数量超过限制');names.push(name);}
  };
  await run('git',[...gitReadOptions(gitRoot),'-C',gitRoot,'ls-tree','-r','-z','--full-tree',commit],{timeout:600000,limit:4*1024**3,onChunk:data=>{
    let start=0;
    while(start<data.length){
      const end=data.indexOf(0,start),stop=end<0?data.length:end,length=pending.length+stop-start;
      if(length>MAX_RECORD)throw new SafeError('Git 文件列表记录超过限制');
      const fragment=data.subarray(start,stop);
      if(end<0){pending=Buffer.concat([pending,fragment],length);break;}
      take(pending.length?Buffer.concat([pending,fragment],length):fragment);pending=Buffer.alloc(0);start=end+1;
    }
  }});
  if(pending.length)throw new SafeError('Git 文件列表缺少结束分隔符');
  return {gitRoot,projectSubdir,names};
}
// Heap cap is not an RSS cap: retain headroom for native JVM memory and the Host.
export function analyzerHeapLimit(totalBytes = os.totalmem()) {
  if (!Number.isFinite(totalBytes) || totalBytes <= 0) throw new SafeError('无法确定物理内存，未启动 Java');
  return totalBytes <= 8 * 1024 ** 3 ? '-Xmx2g' : totalBytes <= 16 * 1024 ** 3 ? '-Xmx4g' : `-Xmx${Math.min(16,Math.max(6,Math.ceil(totalBytes/(4*1024**3))))}g`;
}
export function analyzerBudget(javaFiles) {
  const count = Number.isSafeInteger(javaFiles) && javaFiles >= 0 ? javaFiles : 0;
  // timeoutMs is the legacy bound. It is now the minimum no-progress window; a run that keeps
  // reporting progress may use hardTimeoutMs, so a ten-million-line project is not killed at 60 minutes.
  const timeoutMs=Math.min(3_600_000,Math.max(180_000,60_000+count*1_000));
  return {javaFiles:count,timeoutMs,idleTimeoutMs:Math.min(4*3_600_000,Math.max(timeoutMs,count*150)),hardTimeoutMs:Math.min(72*3_600_000,Math.max(timeoutMs,600_000+count*10_000))};
}
export async function validateRoot(input) {
  if (typeof input !== 'string' || !path.isAbsolute(input)) throw new SafeError('请选择绝对路径的工程文件夹');
  let root = await selectedDirectory(input).catch(() => { throw new SafeError('工程文件夹不存在'); });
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
    projectSubdir=candidates[0];const expected=path.join(gitRoot,...projectSubdir.split('/'));root=await selectedDirectory(expected);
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
    if(key==='full'&&raw[1]==='analysis-preview.json'&&value==='1'&&!parsed.searchParams.has('retry')&&!parsed.searchParams.has('update')&&parsed.searchParams.size<=2)continue;
    if (key === 'generate' && raw[1] === 'analysis-preview.json' && ['0', '1'].includes(value) && !parsed.searchParams.has('regenerate') && !parsed.searchParams.has('update')) continue;
    if (['regenerate', 'update'].includes(key) && raw[1] === 'analysis-preview.json' && value === '1' && !parsed.searchParams.has('generate') && !(parsed.searchParams.has('regenerate') && parsed.searchParams.has('update'))) continue;
    return null;
  }
  return { workspaceId: raw[0], file: raw[1] };
}
export { WorkspaceEngine } from './analysis-engine.js';
// Testable failure boundary for the owned primary Java index process only.
export async function recordJavaIndexFailure(error, {directory, javaFiles, timeoutMs, idleTimeoutMs, elapsedMs, aborted = false, heapLimit = analyzerHeapLimit()}) {
  const idle = error instanceof SafeError && error.message === '分析无进展超时';
  const timedOut = idle || error instanceof SafeError && error.message === '分析超时';
  const interrupted = aborted || timedOut || ['分析已取消', '分析输出超过限制'].includes(error.message);
  const heapGiB = /^-Xmx([1-9][0-9]*)g$/.exec(heapLimit)?.[1] ?? '未知';
  const context = `已用堆上限 ${heapGiB} GB、工程 ${javaFiles} 个文件`;
  const exitCode = Object.getOwnPropertyDescriptor(error, 'javaExitCode')?.value;
  let receipt = {status:'not-applicable'};
  if (!interrupted && Number.isInteger(exitCode) && exitCode > 0) {
    let diagnostic = null;
    try { diagnostic = Object.getOwnPropertyDescriptor(error, 'javaDiagnostic')?.value; } catch { /* unclassified */ }
    receipt = await saveJavaDiagnosticReceipt(directory, diagnostic);
  }
  if (idle) error = new SafeError(`Java 分析无进展超时：${context}，已用 ${Math.ceil(elapsedMs/1000)} 秒，连续 ${Math.round((idleTimeoutMs??timeoutMs)/1000)} 秒没有进度；上次成功结果保持不变`,{cause:error});
  else if (timedOut) error = new SafeError(`Java 分析达到总时限：${context}，已用 ${Math.ceil(elapsedMs/1000)} 秒，本次硬上限 ${timeoutMs/1000} 秒；可缩小分析范围，上次成功结果保持不变`,{cause:error});
  else if (!aborted && error.message !== '分析已取消') error.message += `；${context}`;
  error.javaDiagnosticReceipt = receipt;
  if (receipt.status === 'not-saved') error.message += '；Java 脱敏诊断未保存';
  return error;
}
export async function parseGraph({ root, commit, cache, signal, onProgress=()=>{}, previousBuildId, previousCommit, forceFull = false, onBuildCreated = async () => {}, experimentalEngine = false }) {
  if (Boolean(previousBuildId) !== Boolean(previousCommit) || previousCommit && !SHA.test(previousCommit)) throw new SafeError('旧代码图缺少可信提交；未启动分析');
  const startedAt = Date.now();
  ensurePrivateDirectory(cache);
  const source = await committedProjectFiles(root,commit), budget = analyzerBudget(source.names.filter(name=>STANDARD_JAVA.test(name)).length);
  const disk = await diskHeadroom(cache, budget.javaFiles);
  if (!disk.ok) throw new SafeError(disk.freeBytes == null ? '无法确认缓存磁盘可用空间；未启动 Java' : `缓存磁盘空间不足：预计至少需要 ${Math.ceil(disk.neededBytes/1024**3)} GiB；未启动 Java`);
  const heapLimit = analyzerHeapLimit(), javaHeapGiB = Number(heapLimit.slice(4,-1));
  const freshBuild = async () => {
    const buildId = `build-${randomUUID()}`, dest = path.join(cache,buildId);
    await fs.mkdir(dest,{mode:0o700});
    await onBuildCreated({buildId,directory:dest});
    return {buildId,dest};
  };
  let {buildId,dest} = await freshBuild();
  const javaSpec=javaNames(process.env.JAVA_HOME);
  const localJava = path.resolve(PACKAGE, '../../.toolchain/jdk/Contents/Home/bin',javaSpec.fallback);
  const java = javaSpec.home && await exists(javaSpec.home) ? javaSpec.home : await exists(localJava) ? localJava : javaSpec.fallback;
  let metadataPath = path.join(dest, 'project-metadata.json');
  const jar = path.join(PACKAGE, 'runtime', 'traqen-java.jar');
  // Fail in seconds, not after hours: a damaged analyzer or an old JDK can never produce a valid graph.
  const runtimeIdentity = await runtimeJarIdentity(path.join(PACKAGE, 'runtime'));
  if (!runtimeIdentity.ok) throw Object.assign(new SafeError(runtimeIdentity.message), {code:runtimeIdentity.code});
  // T89 code-stage checkpoint: adopt a finished, unpublished Java index for this exact
  // root/commit/profile/analyzer instead of re-parsing after a later step failed.
  const sourceRules = path.join(PACKAGE, 'source-rules.json');
  const {value:configuredRules,sha256:sourceRulesSha256} = await readCheckpointSourceRules().catch(error => {
    if (process.platform !== 'win32') throw error;
    const reason = error?.code === 'INSTALL_REPARSE' ? '存在符号链接、目录联接或重解析点' : '路径、读取或格式检查失败';
    throw Object.assign(new SafeError(`无法安全确认 source-rules.json：${reason}`), {code:'INSTALL_RULES_UNVERIFIED'});
  });
  const checkpointIdentity = { root, gitRoot:source.gitRoot, projectSubdir:source.projectSubdir, commit, profile: ANALYSIS_PROFILE, jarSha256: runtimeIdentity.jarSha256, sourceRulesSha256 };
  let resumed = null, checkpointRestoreMiss = null, checkpointSourceBuildId = null;
  if (!experimentalEngine && !forceFull) {
    const found = await findCodeCheckpoint(cache, checkpointIdentity, await pointerBuildIds(cache)).catch(() => null);
    if (found) {
      try {
        await onBuildCreated({buildId:path.basename(found.directory),directory:found.directory});
        resumed = await adoptCodeCheckpoint(found, dest);
        checkpointSourceBuildId = path.basename(found.directory);
      }
      catch (error) {
        if (signal?.aborted) throw error;
        // Keep the only valid source and any incomplete owned copy intact.
        // Full parsing gets a fresh staging build, never half-copied artifacts.
        checkpointRestoreMiss = /^CODE_ASSETS_BUDGET_[A-Z]+$/.test(error?.code ?? '') ? error.code : 'CHECKPOINT_UNAVAILABLE';
        ({buildId,dest} = await freshBuild());
        metadataPath = path.join(dest,'project-metadata.json');
      }
    }
  }
  if (resumed?.stage !== 'prepared') {
    const javaVersion = await javaMajor(java, { signal, runner: (command,args,options) => run(command,[heapLimit,`-Dtraqen.workspace=${cache}`,...args],{...options,signal,limit:4096,[OWNED_JAVA_DIAGNOSTIC]:true,[OWNED_JAVA_VERSION]:true}) });
    if (javaVersion < 17) throw new SafeError(`分析器需要 Java 17 或更高版本，当前为 Java ${javaVersion}；请安装 JDK 17+ 并在 DSH 启动环境中设置 JAVA_HOME`);
  }
  if (!experimentalEngine && !resumed) {
    const exportTimeout = scaledTimeout(120000, budget.javaFiles, 30, 6 * 3_600_000);
    await runPython( [path.join(PACKAGE, 'snapshot.py'), '--repo', root, '--commit', commit, '--out', path.join(dest, 'snapshot')], { timeout: exportTimeout, limit: 65536, signal });
    // Separate committed identifiers/counts, never XML in the Java-only snapshot/model input.
    try { await runPython([path.join(PACKAGE, 'xml_mapper_metadata.py'), '--repo', root, '--commit', commit, '--out', metadataPath], { timeout: exportTimeout, limit: 65536, signal }); }
    catch (error) { if (signal?.aborted) throw error; throw new SafeError('Mapper XML 元数据计数未完成（仅支持有界 UTF-8 标准 Mapper）；未解析 SQL，上次成功结果保持不变'); }
  }
  if (!experimentalEngine) assertPrivateFile(metadataPath);
  const index = path.join(dest, 'index.json'), graphPath = path.join(dest, 'view.html');
  const ruleArgs = ['rules','jobRules'].some(key => Array.isArray(configuredRules[key]) && configuredRules[key].length) ? ['--rules', sourceRules] : [];
  const computationBase = {javaFiles:budget.javaFiles, javaTimeoutMs:budget.hardTimeoutMs, javaIdleTimeoutMs:budget.idleTimeoutMs, javaHardTimeoutMs:budget.hardTimeoutMs, resumedFromCheckpoint:!!resumed, resumedCheckpointStage:resumed?.stage??null, checkpointSourceBuildId, checkpointRestoreMiss, javaHeapLimit:heapLimit, javaHeapGiB, diskFreeBytes:disk.freeBytes, diskNeededBytes:disk.neededBytes, gitRoot:source.gitRoot, projectSubdir:source.projectSubdir};
  await fs.writeFile(path.join(dest,'computation.json'),JSON.stringify({...computationBase,state:'running'}),{mode:0o600,flag:'wx'});
  const stop=watchStages(path.join(dest,'analyzer-progress.json'),onProgress);
  try {
  if (resumed) for (const id of ['parse-registration','symbol-linking','entry-data']) onProgress({stage:id,state:'done',reused:true});
  if (!experimentalEngine && !resumed) {
    const javaStarted=Date.now();
    try { await run(java, [heapLimit, `-Dtraqen.workspace=${cache}`, '-jar', jar, 'index', '--repo-root', path.join(dest, 'snapshot'), '--archive-commit', commit, '--all-methods', '--discover-roots', '--no-config-values', '--framework-inference', '--project-metadata',metadataPath, ...ruleArgs, '--progress-out',path.join(dest,'analyzer-progress.json'), '--out', index], { timeout: budget.hardTimeoutMs, heartbeat: {file:path.join(dest,'analyzer-progress.json'),idleMs:budget.idleTimeoutMs}, signal, [OWNED_JAVA_DIAGNOSTIC]: true }); }
    catch(error){throw await recordJavaIndexFailure(error,{directory:dest,...budget,timeoutMs:budget.hardTimeoutMs,elapsedMs:Date.now()-javaStarted,aborted:signal?.aborted,heapLimit});}
    await writeCodeCheckpoint(dest, checkpointIdentity).catch(() => {});
  }
  const details = JSON.parse((await runPython([path.join(PACKAGE, 'product_incremental.py'), experimentalEngine ? 'experimental' : 'facts',
    '--repo', root, '--commit', commit, '--directory', dest, '--cache', path.resolve(cache), '--java', java, '--java-heap', heapLimit.slice(4), ...(previousBuildId?['--previous-build',previousBuildId,'--previous-commit',previousCommit]:[])], { timeout: Math.max(600000,budget.hardTimeoutMs), signal })).toString());
  if (!experimentalEngine) await writeCodeCheckpoint(dest,checkpointIdentity,{prepared:true}).catch(() => {});
  if(details.incremental)onProgress({incremental:details.incremental});
  const computation = { ...(details.computation ?? { path: 'full', engineMode: 'full', reason: 'default-full-computation' }), elapsedMs: Date.now() - startedAt, ...computationBase, state:'completed' };
  await fs.writeFile(path.join(dest, 'computation.json'), JSON.stringify(computation));
  const summary = await readIndexSummary({directory:dest,cacheRoot:path.resolve(cache),sourceCommit:commit});
  if (!summary.nodeCount) throw new SafeError('没有可显示的方法、表或测试；未用空图冒充分析成功');
  return { buildId, graphPath, computation, projectWarnings: summary.projectBoundaryWarnings, analysisProfile: ANALYSIS_PROFILE, nodes: summary.nodeCount, edges: summary.edgeCount, analyzerVersion: summary.analyzerVersion };
  } catch(error) {
    await fs.writeFile(path.join(dest,'computation.json'),JSON.stringify({...computationBase,state:signal?.aborted?'cancelled':'failed',elapsedMs:Date.now()-startedAt})).catch(()=>{});
    if (!signal?.aborted && !error.message.includes('已用堆上限')) error.message += `；已用堆上限 ${javaHeapGiB} GB、工程 ${budget.javaFiles} 个文件`;
    throw error;
  } finally { await stop(); }
}

export async function acceptedSourceCommit({ root, cache }) {
  // Trust only the Host-owned pointer, never snapshot proof or model content.
  const file = path.join(cache, 'ai-last-good.json');
  try {
    assertPrivateFile(file);
    if ((await fs.stat(file)).size > MAX_POINTER_BYTES) return null;
    const pointer = JSON.parse(await fs.readFile(file, 'utf8'));
    return pointer.version === 1 && pointer.root === root && /^build-[a-zA-Z0-9-]+$/.test(pointer.buildId ?? '') && SHA.test(pointer.sourceCommit ?? '') ? pointer.sourceCommit : null;
  } catch { return null; }
}

async function bridge(command, { root, cache, commit, previousFeatureCommit, signal, mode, onProgress=()=>{} }, result) {
  const dest = path.join(cache, result.buildId);
  const stop=watchStages(path.join(dest,'stage-events.json'),onProgress);
  const bridgeTimeout = scaledTimeout(180000, await fileMiB(path.join(dest, 'index.json')), 6000);
  try { return JSON.parse((await runPython([path.join(PACKAGE, 'analysis_bridge.py'), command,
    '--index', path.join(dest, 'index.json'), '--snapshot', path.join(dest, 'snapshot'),
    '--out', path.join(dest, 'view.html'), '--cache-root', path.resolve(cache), '--repo', root,
    ...(mode ? ['--mode', mode] : []), ...(commit ? ['--expected-commit', commit] : []),
    ...(previousFeatureCommit ? ['--previous-commit', previousFeatureCommit] : [])],
  { timeout: bridgeTimeout, limit: 65536, signal })).toString()); } finally {await stop();}
}
export async function verifyGraph(args, result) {
  const commit = args.commit ?? await git(args.root, 'rev-parse', 'HEAD^{commit}');
  if (!SHA.test(commit)) throw new SafeError('核对缺少可信提交；原结果保持不变');
  const previousFeatureCommit = args.mode === 'code' ? null : await acceptedSourceCommit(args);
  const receipt = await bridge('verify', { ...args, commit, previousFeatureCommit }, result);
  try {
    // Only a successfully transported complete report may authorize repair.
    return readVerificationReport({directory:path.join(args.cache,result.buildId), cacheRoot:args.cache, receipt, sourceCommit:commit});
  } catch {
    throw new SafeError('完整核对报告传输失败或超过2 MiB；原结果保持不变，未触发模型修复');
  }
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
