import {samePath} from './platform.js';
import { isAnalysisDetail, publishedAnalysis, slimPointer, stageGraphPointer, stageGraphPointerSync } from './published-pointer.js';
import {readFeaturePresence} from './feature-presence.js';
import {retireCodeCheckpoint} from './code-checkpoint.js';
import {renameRetry,renameRetrySync,MachineLock,pointerBuildIds} from './resilience.js';
import {claimBuild,pruneBuilds,isBuildLeaseName} from './build-retention.js';
import {RunJournal,makeRunRecord,runCounts,captureTopology} from './run-history.js';
import {scopedAnalysis} from './pending-projection.js';
import {preferenceValue,viewerPreferences} from './view-preferences.js';
import {summarizeFailureCalls} from './failure-audit.js';
import {ensurePrivateDirectory,checkedWindowsRoot} from './private-cache.js';
import {cleanProjectWarnings} from './project-boundaries.js';
import {currentAnalyzerIdentity, validateCodeAssets, createCodeAssetsBudget, codeAssetsBudgetReason} from './code-assets.js';
import { watch, readFileSync, writeFileSync, renameSync, unlinkSync, createReadStream, constants as fsConstants } from 'node:fs';
import { fileURLToPath } from 'node:url';
import * as fs from 'node:fs/promises';
import os from 'node:os';
import {normalizePreference,publicPreference} from './preferences.js';
import {ProgressJournal,createProgress,applyProgress} from './progress.js';
import path from 'node:path';
import { randomUUID, createHash } from 'node:crypto';
import { SafeError, git, validateRoot, workspaceKey, parseGraph, verifyGraph, renderGraph, ANALYSIS_PROFILE, ANALYSIS_LIMITS, VERSION } from './core.js';

// TRAQEN_CACHE_ROOT (absolute) moves all analysis results off the home/system disk.
export const defaultCacheRoot = (env = process.env) => typeof env.TRAQEN_CACHE_ROOT === 'string' && path.isAbsolute(env.TRAQEN_CACHE_ROOT) ? path.resolve(env.TRAQEN_CACHE_ROOT) : path.join(os.homedir(), '.yuanwei', 'dsh');
const SHA = /^[a-f0-9]{40}$/;
const BUILD = /^build-[a-zA-Z0-9-]+$/;
const exists = async target => { try { await fs.access(target); return true; } catch { return false; } };
const idleAnalysis = () => ({ runId: null, state: 'idle', stage: null, stageIndex: 0, percent: null, elapsedMs: 0, startedAt: null, finishedAt: null, error: null });
const safeError = error => error instanceof SafeError ? error.message : '分析或生成失败（未记录源码/配置输出）；上次成功结果保持不变';

/** No attachment/read starts work. Only an admitted manual job or a new opted-in HEAD does. */
export class WorkspaceEngine {
  constructor({ cacheRoot = defaultCacheRoot(), build, verify, render, now = () => Date.now() } = {}) {
    this.cacheRoot = cacheRoot; this.build = build ?? parseGraph;
    this.verify = verify ?? (build ? async () => ({}) : verifyGraph);
    this.render = render ?? (build ? async (_args, result) => result : renderGraph);
    this.now = now; this.states = new Map(); this.bindings = {}; this.preferences = {}; this.opened = {};
    this.disposed = false; this.locks = new Map(); this.bindingWrite = Promise.resolve(); this.openedWrite = Promise.resolve(); this.preferenceWrite = Promise.resolve();this.preferenceAction=Promise.resolve();
  }
  assertOpen() { if (this.disposed) throw new SafeError('按图寻源插件已卸载'); }
  live(state) { return !this.disposed && !state.closed && this.states.get(state.workspaceId) === state; }
  async init() {
    await fs.mkdir(this.cacheRoot, { recursive: true, mode: 0o700 });
    if(process.platform==='win32')this.cacheRoot=checkedWindowsRoot(this.cacheRoot);
    ensurePrivateDirectory(this.cacheRoot);
    for (const [name, field] of [['bindings', 'bindings'], ['opened', 'opened'], ['preferences', 'preferences']]) {
      if (this.disposed) return;
      try {
        const value = JSON.parse(await fs.readFile(path.join(this.cacheRoot, `${name}.json`), 'utf8'));
        this[field] = value && typeof value === 'object' && !Array.isArray(value) ? value : {};
        if (field === 'opened') this.opened = Object.fromEntries(Object.entries(this.opened).filter(([, timestamp]) => Number.isFinite(timestamp) && timestamp > 0));
      } catch { this[field] = {}; }
    }
    if (this.disposed) return;
    const migrated=Object.fromEntries(Object.entries(this.preferences).filter(([,v])=>v?.version!==3).map(([id,v])=>[id,normalizePreference(v)]));
    if(Object.keys(migrated).length)await this.persist('preferences','preferences.json',migrated);
    this.timer = setInterval(() => { for (const state of this.states.values()) void this.reconcile(state); }, 2000); this.timer.unref?.();
  }
  serial(id, operation) {
    const previous = this.locks.get(id) ?? Promise.resolve();
    const next = previous.catch(() => {}).then(() => { this.assertOpen(); return operation(); }); this.locks.set(id, next);
    void next.finally(() => { if (this.locks.get(id) === next) this.locks.delete(id); }).catch(() => {}); return next;
  }
  persist(field, filename, patch) {
    const chain = `${field === 'bindings' ? 'binding' : field === 'preferences' ? 'preference' : 'opened'}Write`;
    this[chain] = this[chain].catch(() => {}).then(async () => {
      this.assertOpen(); const next = { ...this[field], ...patch }, target = path.join(this.cacheRoot, filename), temp = `${target}.${randomUUID()}.tmp`;
      await fs.writeFile(temp, JSON.stringify(next, null, 2), { mode: 0o600 }); this.assertOpen(); await renameRetry(temp, target); this[field] = next;
    }); return this[chain];
  }
  saveBindings(patch = {}) { return this.persist('bindings', 'bindings.json', patch); }
  getPreferences(state) { return publicPreference(this.preferences[state.workspaceId]); }
  getModelConcurrency(state) { return normalizePreference(this.preferences[state.workspaceId]).modelConcurrency; }
  getMigrationNotice(state) {
    const v=normalizePreference(this.preferences[state.workspaceId]);
    return v.migrationPending ? { ...v.migrationFrom, autoIncrementalUpdate:v.autoIncrementalUpdate } : null;
  }
  getViewPreferences(state){return viewerPreferences(this.preferences[state.workspaceId]?.viewer);}
  saveViewPreferences(state,body){this.preferenceAction=this.preferenceAction.catch(()=>{}).then(async()=>{if(!body||Object.keys(body).length!==2||typeof body.key!=='string')throw new SafeError('仅接受显示偏好');const value=preferenceValue(body.key,body.value);if(value===null)throw new SafeError('显示偏好无效');const prior=normalizePreference(this.preferences[state.workspaceId]);await this.persist('preferences','preferences.json',{[state.workspaceId]:{...prior,viewer:{...viewerPreferences(prior.viewer),[body.key]:value}}});return this.getViewPreferences(state);});return this.preferenceAction;}
  savePreferences(state,body){this.preferenceAction=this.preferenceAction.catch(()=>{}).then(()=>this.savePreferencesNow(state,body));return this.preferenceAction;}
  async savePreferencesNow(state, body) {
    const prior=normalizePreference(this.preferences[state.workspaceId]),keys=Object.keys(body);
    if(keys.length===1&&body.ackMigration===true){await this.persist('preferences','preferences.json',{[state.workspaceId]:{...prior,migrationPending:false}});return this.getPreferences(state);}
    const hasConcurrency=Object.hasOwn(body,'modelConcurrency');
    if(hasConcurrency&&(!Number.isInteger(body.modelConcurrency)||body.modelConcurrency<1||body.modelConcurrency>8))throw new SafeError('模型并发只接受 1 至 8');
    let enabled;
    if(typeof body.autoIncrementalUpdate==='boolean'&&keys.every(k=>['autoIncrementalUpdate','modelConcurrency','experimentalEngine'].includes(k))){enabled=body.autoIncrementalUpdate;}
    else if(keys.length===3+(hasConcurrency?1:0)&&['autoIncremental','autoUpdateFeatures','experimentalEngine'].every(k=>typeof body[k]==='boolean')){enabled=body.autoIncremental&&body.autoUpdateFeatures;}
    else if(keys.length===1&&typeof body.autoUpdate==='boolean'){enabled=false;}
    else throw new SafeError('增量设置只接受自动增量更新布尔值');
    if(Object.hasOwn(body,'experimentalEngine')&&typeof body.experimentalEngine!=='boolean')throw new SafeError('实验引擎仅接受隐藏布尔配置');
    await this.persist('preferences','preferences.json',{[state.workspaceId]:{...prior,autoIncrementalUpdate:enabled,modelConcurrency:hasConcurrency?body.modelConcurrency:prior.modelConcurrency,experimentalEngine:body.experimentalEngine??prior.experimentalEngine}});
    if(!enabled)state.autoPending=false;
    // Neither migration, settings, attachment nor opening a stale result starts work.
    return this.getPreferences(state);
  }
  boundWorkspaces(workspaces) {
    return workspaces.flatMap(workspace => { const state = this.states.get(workspace.id); return !state?.root || state.closed ? [] : [{ workspaceId: workspace.id, title: workspace.title, root: state.root, lastOpenedAt: this.opened[workspace.id] ?? 0, finishedAt: state.finishedAt ?? 0 }]; })
      .sort((a, b) => Math.max(b.lastOpenedAt, b.finishedAt) - Math.max(a.lastOpenedAt, a.finishedAt) || a.workspaceId.localeCompare(b.workspaceId));
  }
  markOpened(state) {
    if (!this.live(state) || !state.root) return Promise.reject(new SafeError('请先绑定 Java 工程'));
    return this.persist('opened', 'opened.json', { [state.workspaceId]: this.now() });
  }
  ensure(workspace) {
    return this.serial(workspace.id, () => {
      const state = this.states.get(workspace.id); if (!state) return this.attach(workspace);
      state.workspaceTitle = workspace.title; state.workspacePath = workspace.path; return state;
    });
  }
  async attach(workspace, explicit) { return this.activate(await this.prepare(workspace, explicit)); }
  async prepare(workspace, explicit) {
    this.assertOpen(); const root = explicit ?? this.bindings[workspace.id] ?? workspace.path; let info;
    try { info = await validateRoot(root); } catch (error) {
      this.assertOpen(); return { workspaceId: workspace.id, workspaceTitle: workspace.title, workspacePath: workspace.path, state: 'unbound', reason: error instanceof SafeError ? error.message : '无法校验 Java 工程', ...(error instanceof SafeError && error.projectCandidates ? {projectCandidates:error.projectCandidates} : {}), mode: '手动全量分析', analysis: idleAnalysis(), watches: [] };
    }
    this.assertOpen(); const cache = path.join(this.cacheRoot, workspaceKey(workspace.id)); await fs.mkdir(cache, { recursive: true, mode: 0o700 }); ensurePrivateDirectory(cache); this.assertOpen();
    const state = { workspaceId: workspace.id, workspaceTitle: workspace.title, workspacePath: workspace.path, root: info.root, gitRoot:info.gitRoot, projectSubdir:info.projectSubdir, gitdir: info.gitdir, common: info.common, cache,
      state: 'idle', mode: '手动全量分析', desiredCommit: info.head, revision: 1, analyzedCommit: null, graphPath: null, watches: [], detectedAt: this.now(), running: false, history: [], analysis: idleAnalysis(), abort: new AbortController() };
    try {
      const previous = JSON.parse(await fs.readFile(path.join(cache, 'last-good.json'), 'utf8'));
      const candidate = path.join(cache, previous.buildId ?? '', 'view.html');
      if (BUILD.test(previous.buildId) && previous.root === info.root && SHA.test(previous.analyzedCommit) && await exists(candidate)) {
        for (const key of ['buildId', 'analyzedCommit', 'analyzerVersion', 'analysisProfile', 'nodes', 'edges', 'finishedAt', 'durationMs']) state[key] = previous[key];
        previous.analysis = await publishedAnalysis(cache, previous);
        state.publishedScale = previous.analysis?.progress?.scale ?? previous.analysis?.publishedScale ?? null;
        state.graphPath = candidate; state.state = previous.analyzedCommit === info.head && previous.analysisProfile === ANALYSIS_PROFILE ? 'current' : 'stale';
        const savedAnalysis = previous.analysis ?? {}, interrupted = savedAnalysis.state === 'running';
        state.analysis = { ...idleAnalysis(), ...savedAnalysis, state: interrupted ? 'cancelled' : savedAnalysis.state ?? 'ready',
          percent: interrupted ? null : savedAnalysis.percent ?? 100, elapsedMs: savedAnalysis.elapsedMs ?? previous.durationMs ?? 0, finishedAt: savedAnalysis.finishedAt ?? previous.finishedAt ?? null,
          ...(interrupted ? { featureWarning: '上次功能阶段已中断；已发布源码图与原功能树保持不变' } : {}) };
      }
    } catch { /* incomplete cache is not a successful graph */ }
    state.runJournal = new RunJournal(cache, workspace.id);
    state.progressJournal = new ProgressJournal(cache, info.root);
    const restored = state.progressJournal.restore();
    if (restored && restored.startedAt >= (state.analysis.startedAt ?? 0)) state.analysis = restored;
    if(state.analysis.runRecordContext){state.runContext=state.analysis.runRecordContext;this.recordRun(state);}
    this.assertOpen(); return state;
  }
  activate(state) {
    this.assertOpen(); this.states.set(state.workspaceId, state); if (!state.root) return state;
    for (const dir of new Set([state.gitdir, state.common])) {
      try { state.watches.push(watch(dir, { recursive: true }, (_event, name) => { if (!name || /(^|[\\/])(HEAD|refs|packed-refs)([\\/]|$)/.test(String(name))) void this.reconcile(state); })); } catch { /* polling is authoritative */ }
    }
    return state;
  }
  close(state) {
    // Unload/rebind must persist already-received billing before making the run non-live.
    // Only terminal metadata changes; graph/feature pointers and published build payloads stay immutable.
    if (!state.closed && state.running && state.analysis?.codePublished && this.states.get(state.workspaceId) === state) {
      let temp;
      try {
        const pointer = path.join(state.cache, 'last-good.json'), before = readFileSync(pointer), saved = JSON.parse(before);
        if (saved.root === state.root && saved.buildId === state.buildId && saved.analysis?.runId === state.analysis.runId) {
          const analysis = { ...state.analysis, state: 'cancelled', error: null, percent: null, elapsedMs: this.now() - state.analysis.startedAt,
            finishedAt: this.now(), featureWarning: '功能阶段已中断；已发布源码图与原功能树保持不变' };
          const updated = stageGraphPointerSync(state.cache, { ...saved, analysis });
          temp = path.join(state.cache, `last-good.${randomUUID()}.close.tmp`); writeFileSync(temp, JSON.stringify(updated), { mode: 0o600 });
          if (this.states.get(state.workspaceId) === state && readFileSync(pointer).equals(before)) { renameRetrySync(temp, pointer); temp = null; state.analysis = analysis; }
        }
      } catch { /* Teardown diagnostics are best-effort and never replace another run's pointer. */ }
      finally { if (temp) { try { unlinkSync(temp); } catch {} } }
    }
    if (state.running && state.analysis?.runId) { const ended={...state.analysis,state:'cancelled',finishedAt:this.now(),cancelReason:'插件卸载／绑定变化；已完成分组保留'}; applyProgress(ended.progress,{terminal:'cancelled'},this.now()); try { state.progressJournal?.save(ended); } catch {} this.recordRun(state,ended); }
    state.closed = true; state.revision++; state.abort?.abort(); for (const watcher of state.watches) watcher.close();
  }
  bind(workspace, root) {
    return this.serial(workspace.id, async () => {
      const valid = await validateRoot(root); this.assertOpen(); const prepared = await this.prepare(workspace, valid.root); this.assertOpen();
      if (!prepared.root) throw new SafeError(prepared.reason); await this.saveBindings({ [workspace.id]: valid.root }); this.assertOpen();
      const old = this.states.get(workspace.id); if (old) {
        this.close(old); await old.task; this.assertOpen();
        if (old.root === prepared.root && old.buildId === prepared.buildId && old.analysis?.state === 'cancelled' && old.analysis.codePublished) prepared.analysis = { ...old.analysis };
      }
      return this.activate(prepared);
    });
  }
  reconcile(state, { auto = true } = {}) {
    if (!this.live(state) || !state.root) return Promise.resolve();
    if (state.checking) { state.checkAgain = true; return state.checkPromise; }
    state.checking = true;
    state.checkPromise = (async () => {
      do {
        state.checkAgain = false;
        try {
          const head = await git(state.root, 'rev-parse', '--verify', 'HEAD^{commit}'); if (!this.live(state)) return;
          if (!SHA.test(head)) throw new SafeError('不支持的 Git 提交格式');
          if (state.running) {
            if(head!==state.desiredCommit){state.queuedCommit=head;state.autoPending=auto&&!!state.analyzedCommit&&!!state.graphPath&&this.getPreferences(state).autoIncrementalUpdate||!!state.autoPending;}
            else {state.queuedCommit=null;state.autoPending=false;}
          } else if (head !== state.desiredCommit) {
            state.desiredCommit = head; state.revision++; state.detectedAt = this.now(); state.reason = null;
            state.state = state.graphPath ? (state.analyzedCommit === head && state.analysisProfile === ANALYSIS_PROFILE ? 'current' : 'stale') : 'idle';
            state.autoPending = auto && !!state.analyzedCommit && !!state.graphPath && this.getPreferences(state).autoIncrementalUpdate && state.analyzedCommit !== head;
            if (state.autoPending) this.start(state);
          }
        } catch (error) { if (this.live(state)) { state.reason = safeError(error); if (!state.running) state.state = 'failed'; } }
      } while (state.checkAgain && this.live(state));
    })().finally(() => { state.checking = false; }); return state.checkPromise;
  }
  async featurePlan(state, regenerate = false, generateFeatures, {advisory=false,refresh=false}={}) {
    let existingTree, accepted, unavailable=false;
    try {
      // Only status opts into identity-cached presence. Preview/analyze retain a
      // fresh complete byte check; large JSON parsing/hash stays off the Host.
      accepted=await readFeaturePresence({cache:state.cache,root:state.root,
        advisory:advisory===true&&regenerate===false&&generateFeatures===undefined});
      unavailable=accepted===null;
    } catch { /* Absent/corrupt/other-root pointers never authorize reuse. */ }
    if (accepted && refresh && this.ai?.refreshProjection) {
      try {
        await this.ai.refreshProjection(state);
        // Projection may be slow. Don't bind a changed tree to the earlier check.
        const latest=await readFeaturePresence({cache:state.cache,root:state.root,advisory:false});
        unavailable=latest?.digest!==accepted.digest;
      } catch { unavailable=true; }
      if (unavailable) accepted=null;
    }
    if (accepted) existingTree=`${accepted.buildId}:${accepted.digest}`;
    // A failed update already published code. A failed recheck is not a
    // successful no-op; keep the failed run and allow another fresh preview.
    if (unavailable && !regenerate && generateFeatures !== false && state.analysis?.state === 'failed' && state.analysis.codePublished && state.analyzedCommit === state.desiredCommit)
      throw new SafeError(TREE_FAILURE);
    // Never turn an unavailable baseline into an implicit paid generation.
    if(unavailable && !regenerate) generateFeatures=false;
    const scope=unavailable?{}:scopedAnalysis(state);
    const retryFailed=regenerate==='retry',previousProgress=state.analysis?.progress;
    const unfinished=previousProgress?.groups?.filter(g=>!['passed','cached'].includes(g.status))??[];
    if(retryFailed&&(previousProgress?.commit!==state.desiredCommit||state.analyzedCommit!==state.desiredCommit||state.running||!unfinished.length))throw new SafeError('提交或失败组已变化；不会自动扩大付费重试范围');
    const update=regenerate==='update'||retryFailed&&previousProgress.groupMode==='grouped-update';
    if (update && (!existingTree || !state.graphPath || state.analyzedCommit !== state.desiredCommit || !(scope.featurePendingCount > 0 || scope.newEntryCount > 0 || scope.sourceChanged))) throw new SafeError('请先完成增量分析；当前没有可更新的待更新功能');
    if (update) existingTree += ':' + state.buildId;
    const incrementalAnalysis=!!state.analyzedCommit&&state.analyzedCommit!==state.desiredCommit;
    const canUpdateAffected=!!existingTree&&(incrementalAnalysis||(scope.featurePendingCount??0)>0||(scope.newEntryCount??0)>0||scope.sourceChanged===true);
    // A partially published full tree is not a completed generation. Ordinary
    // reanalysis resumes the normal grouped/cache path, never the update path.
    // Explicit opt-out and failed-only retry retain their separate contracts.
    const resumeFull = !regenerate && generateFeatures !== false && !state.running &&
      ['cancelled', 'failed'].includes(state.analysis?.state) && ['generate', 'regenerate'].includes(state.analysis?.featureMode) &&
      state.analyzedCommit === state.desiredCommit && previousProgress?.commit === state.desiredCommit &&
      previousProgress?.groupMode === 'grouped' && unfinished.length > 0;
    const choice = !regenerate && typeof generateFeatures === 'boolean' && (canUpdateAffected || !existingTree&&!incrementalAnalysis) ? generateFeatures : undefined;
    const featureMode = update ? 'update' : regenerate ? 'regenerate' : resumeFull ? 'generate' : choice === true && !existingTree ? 'generate' : choice === false ? 'reuse' : accepted || state.analyzedCommit ? 'reuse' : 'generate';
    const preferences = this.getPreferences(state);
    const autoFeatureUpdate=featureMode==='reuse'&&canUpdateAffected&&generateFeatures!==false;
    return { ...(unavailable?{treeUnavailable:true}:{}), featureMode,...(retryFailed?{retryFailed:true,retryOfRunId:previousProgress.runId,retryGroupIds:unfinished.map(g=>g.id),retryScale:previousProgress.scale,retryCacheKeys:(previousProgress.groups??[]).filter(g=>['passed','cached'].includes(g.status)&&g.cacheKey).map(g=>g.cacheKey)}:{}), hasFeatureTree: !!existingTree, ...(choice === undefined ? {} : { generateFeatures: choice }), willCallModel: featureMode !== 'reuse'||autoFeatureUpdate, incrementalAnalysis,
      experimentalEngine: preferences.experimentalEngine, autoFeatureUpdate,
      ...(existingTree ? { existingTree } : featureMode === 'reuse' && state.analyzedCommit && state.buildId ? { codeBaseline: `${state.buildId}:${state.analyzedCommit}` } : {}) };
  }
  async analyzerIdentity(limits) {
    // Owned, bounded metadata and streaming bytes; never start an analyzer.
    try { return await currentAnalyzerIdentity(limits); } catch (error) { if (codeAssetsBudgetReason(error)) throw error; return null; }
  }
  async codePlan(state, forceFull = false) {
    if (forceFull || state.analyzedCommit !== state.desiredCommit || state.analysisProfile !== ANALYSIS_PROFILE || !BUILD.test(state.buildId ?? '') || !state.graphPath) return { codeReused: false };
    try {
      const limits = createCodeAssetsBudget(), identity = await this.analyzerIdentity(limits);
      // A saved analyzerIdentity is not an integrity receipt: always validate
      // the complete owned v4 bundle against current trusted source/tool identity.
      const { raw, saved } = await validateCodeAssets({ state, identity, analysisProfile: ANALYSIS_PROFILE }, limits);
      return { codeReused: true, codeReuseBaseline: createHash('sha256').update(raw).digest('hex'), analyzerIdentity: identity,
        reusedCode: { buildId: saved.buildId, analyzerVersion: saved.analyzerVersion, analysisProfile: saved.analysisProfile, nodes: saved.nodes, edges: saved.edges, projectWarnings: cleanProjectWarnings(saved.analysis?.projectWarnings) },
        reuseScale: saved.analysis?.progress?.scale ?? state.publishedScale };
    } catch (error) {
      const reason = codeAssetsBudgetReason(error);
      return { codeReused: false, ...(reason ? { codeReuseMiss: `budget-${reason}` } : {}) };
    }
  }
  async preview(state, selection, regenerate = false, generateFeatures = true, forceFull = false, incrementalIntent = false) {
    if (typeof forceFull !== 'boolean' || forceFull && regenerate === 'retry') throw new SafeError('全量分析不能与失败组重试组合');
    if (!this.live(state) || !state.root) throw new SafeError('请先选择 Java 工程文件夹');
    await this.reconcile(state, { auto: false });
    const plan = { ...await this.featurePlan(state, regenerate, generateFeatures, {refresh:true}), ...await this.codePlan(state, forceFull), forceFull }, commit = state.desiredCommit;
    if (plan.treeUnavailable && !regenerate && !forceFull) throw new SafeError(TREE_FAILURE);
    if (incrementalIntent && (regenerate || forceFull || !state.analyzedCommit)) throw new SafeError('增量分析需要已有代码图');
    if (plan.retryFailed && !plan.codeReused) throw new SafeError('代码图分析器身份已变化或无法确认；请先完成全量重新分析，再重试失败组');
    const chosen = plan.willCallModel ? await (typeof selection === 'function' ? selection() : selection) : null;
    if (plan.willCallModel && !chosen) throw new SafeError('模型目录暂不可用');
    // A matching commit alone does not authorize staging the published bundle
    // (e.g. pre-v4, or forceFull skipped validation). Prepare after rebuilding.
    const scaleOnly = !plan.codeReused && (plan.treeUnavailable || state.analyzedCommit === commit);
    const generationPlan = plan.willCallModel && typeof this.ai?.estimatePlan === 'function' && (!plan.autoFeatureUpdate||!plan.incrementalAnalysis) ? await this.ai.estimatePlan(state, chosen,plan.autoFeatureUpdate?'update':plan.featureMode, {scaleOnly}) : null;
    if(generationPlan?.blocked)throw new SafeError(generationPlan.estimateNote);
    let changedJavaFiles=null;if(state.analyzedCommit){try{changedJavaFiles=(await git(state.root,'diff','--name-only','-z',state.analyzedCommit,commit,'--','*.java')).split('\0').filter(Boolean).length;}catch{}}
    const scope=plan.treeUnavailable?{}:scopedAnalysis(state),counts=scope.featureSummary??{},current=state.analyzedCommit===commit;
    const ownPending=current?(generationPlan?.ownPending??counts.ownPending??(scope.featurePendingCount===0?0:null)):null;
    const descendantPending=current?(counts.descendantPending??(scope.featurePendingCount===0?0:null)):null;
    const incrementalPlan=state.analyzedCommit?{changedJavaFiles,pendingFeatures:ownPending,ownPendingFeatures:ownPending,descendantPendingFeatures:descendantPending,newEntries:current?(generationPlan?.newEntries??scope.newEntryCount??0):null,parentReviews:generationPlan?.parentReviews??null,estimatedCalls:!plan.willCallModel?0:generationPlan?.estimatedCalls??(ownPending===0&&plan.hasFeatureTree&&!(scope.newEntryCount>0)&&!scope.sourceChanged?0:null)}:null;
    const confirmation = { root: state.root, commit, ...(incrementalIntent ? {incrementalIntent:true} : {}), ...(forceFull ? { forceFull: true } : {}), codeReused: plan.codeReused, ...(plan.codeReused ? { codeReuseBaseline: plan.codeReuseBaseline } : {}), featureMode: plan.featureMode,...(plan.retryFailed?{retryFailed:true,retryOfRunId:plan.retryOfRunId}:{}), ...(typeof plan.generateFeatures === 'boolean' ? { generateFeatures: plan.generateFeatures } : {}), ...(plan.existingTree&&state.pendingProjection?{projectionKey:state.pendingProjection.key}:{}), ...(plan.existingTree ? { existingTree: plan.existingTree } : {}), ...(plan.codeBaseline ? { codeBaseline: plan.codeBaseline } : {}),
      ...(plan.experimentalEngine ? { experimentalEngine: true } : {}), ...(plan.autoFeatureUpdate ? { autoFeatureUpdate: true } : {}),
      ...(chosen ? { provider: chosen.provider, model: chosen.model, ...(chosen.reasoningEffort ? { reasoning: chosen.reasoningEffort } : {}) } : {}) };
    return {codeReused:plan.codeReused,...(plan.codeReuseMiss?{codeReuseMiss:plan.codeReuseMiss}:{}),forceFull,reuseNote:plan.codeReused?(plan.willCallModel?'代码图已是最新，本次只生成功能树':'代码图已是最新，本次仅核对已有功能树，不调用模型'):null,incrementalPlan,knownScale:state.analysis?.progress?.scale??null,...(plan.retryFailed?{retryFailed:true}:{}), root: state.root, commit, shortCommit: commit.slice(0, 8), modelName: chosen?.model ?? null, willCallModel: plan.willCallModel && generationPlan?.diagnostic !== 'NO_ENTRYPOINTS', hasFeatureTree: plan.hasFeatureTree, ...(typeof plan.generateFeatures === 'boolean' ? { generateFeatures: plan.generateFeatures } : {}), featureMode: plan.featureMode, incrementalAnalysis: plan.incrementalAnalysis, autoFeatureUpdate: plan.autoFeatureUpdate, computationPath: plan.codeReused ? 'reused-verified-code' : plan.experimentalEngine ? 'experimental-shadow' : 'full', generationPlan, confirmation };
  }
  async analyze(state, selection, confirmation) {
    return this.serial(state.workspaceId, async () => {
      if (!this.live(state) || !state.root) throw new SafeError('请先选择 Java 工程文件夹');
      if (state.running) throw new SafeError('分析正在进行；不会重复调用模型');
      const regenerate = confirmation?.retryFailed?'retry':confirmation?.featureMode === 'update' ? 'update' : confirmation?.featureMode === 'regenerate';
      const generateFeatures = typeof confirmation?.generateFeatures === 'boolean' ? confirmation.generateFeatures : true;
      const forceFull = confirmation?.forceFull ?? false;
      const preview = await this.preview(state, selection, regenerate, generateFeatures, forceFull, confirmation?.incrementalIntent === true), expected = preview.confirmation;
      // Legacy confirmations remain accepted only for a new tree with no baseline.
      const legacy = confirmation && !Object.hasOwn(confirmation, 'featureMode') && preview.featureMode === 'generate' && !expected.existingTree;
      if (legacy) { delete expected.featureMode; delete expected.generateFeatures; }
      // Older clients omitted false; absence never authorizes a reuse plan.
      if (expected.codeReused === false && confirmation && !Object.hasOwn(confirmation, 'codeReused')) delete expected.codeReused;
      if (!confirmation || Object.keys(confirmation).length !== Object.keys(expected).length || Object.keys(expected).some(key => confirmation[key] !== expected[key])) throw new SafeError('提交、功能树或有效模型已变化；请重新确认开始分析');
      if (!this.live(state)) throw new SafeError('工程绑定已变化；请重新确认');
      if (state.running) throw new SafeError('分析正在进行；不会重复调用模型');
      const admission = { root: state.root, cache: state.cache, revision: state.revision };
      const fresh = { ...await this.featurePlan(state, regenerate, generateFeatures, {refresh:true}), ...await this.codePlan(state, forceFull), forceFull };
      if (!!fresh.codeReused !== !!expected.codeReused || fresh.codeReuseBaseline !== expected.codeReuseBaseline) throw new SafeError('代码图缓存已变化；请重新确认开始分析');
      if (fresh.featureMode !== preview.featureMode || fresh.existingTree !== expected.existingTree || fresh.codeBaseline !== expected.codeBaseline || !!fresh.experimentalEngine !== !!expected.experimentalEngine || !!fresh.autoFeatureUpdate !== !!expected.autoFeatureUpdate) throw new SafeError('功能树已变化；请重新确认开始分析');
      if (preview.generationPlan?.diagnostic === 'NO_ENTRYPOINTS') throw Object.assign(new SafeError(preview.generationPlan.estimateNote), { code: 'NO_ENTRYPOINTS' });
      if (preview.willCallModel && !this.ai?.draft) throw new SafeError('AI 服务暂不可用');
      const chosen = preview.willCallModel ? { provider: expected.provider, model: expected.model, ...(expected.reasoning ? { reasoningEffort: expected.reasoning } : {}) } : undefined;
      // This is the last async admission check: no await may separate its state/HEAD guards from start.
      const admittedHead = await git(admission.root, 'rev-parse', '--verify', 'HEAD^{commit}');
      if (!this.live(state) || state.running || state.root !== admission.root || state.cache !== admission.cache || state.revision !== admission.revision || state.desiredCommit !== expected.commit || admittedHead !== expected.commit) throw new SafeError('提交、工程绑定或分析状态已变化；请重新确认开始分析');
      const admittedPreferences = this.getPreferences(state);
      if (!!admittedPreferences.experimentalEngine !== !!expected.experimentalEngine) throw new SafeError('增量设置已变化；请重新确认开始分析');
      this.start(state, { selection: chosen, plan: {...fresh, incrementalIntent:expected.incrementalIntent}, manual: true }); return this.status(state);
    });
  }
  start(state, { selection, plan, manual = false } = {}) {
    if (state.running || !this.live(state) || !state.root) return;
    const retryProjectWarnings = plan?.retryFailed ? cleanProjectWarnings(state.analysis?.projectWarnings) : null;
    state.autoPending = false; state.queuedCommit=null;
    let updateSelection=plan?.autoFeatureUpdate?selection:undefined; if(plan?.autoFeatureUpdate)selection=undefined;
    const pointerPath = path.join(state.cache, 'last-good.json');
    let expectedPointer, expectedAI;
    try { expectedPointer = readFileSync(pointerPath); } catch (error) { if (error.code !== 'ENOENT') throw error; expectedPointer = null; }
    try { expectedAI = readFileSync(path.join(state.cache, 'ai-last-good.json')); } catch (error) { if (error.code !== 'ENOENT') throw error; expectedAI = null; }
    if (plan?.codeReused && (!expectedPointer || createHash('sha256').update(expectedPointer).digest('hex') !== plan.codeReuseBaseline)) throw new SafeError('代码图缓存已变化；请重新确认开始分析');
    const controller = new AbortController(), runId = randomUUID(), revision = state.revision, commit = state.desiredCommit, startedAt = this.now();
    state.runContext={before:runCounts(this.status(state)),topologyBefore:captureTopology(state.cache,state.buildId),fromCommit:state.analyzedCommit,commit,kind:plan?.retryFailed?'retry-failed':!state.analyzedCommit?'full':['generate','regenerate'].includes(plan?.featureMode)?'feature-generation':plan?.incrementalIntent||state.analyzedCommit!==commit||plan?.autoFeatureUpdate||plan?.featureMode==='update'?'incremental':'reanalyze'};
    const activeLeases = new Map();
    const holdBuild = async ({buildId,directory=path.join(state.cache,buildId)}) => {
      if (activeLeases.has(buildId)) return;
      const lease = await claimBuild(directory,{cacheRoot:state.cache,runId});
      activeLeases.set(buildId,lease); state.activeBuilds.add(buildId);
    };
    state.activeBuilds = new Set(); state.abort = controller; state.running = true; state.state = 'analyzing'; state.startedAt = startedAt; state.reason = null;
    state.analysis = { ...idleAnalysis(), runId, state: 'running', stage: 'parse', startedAt, automatic: !manual,
      publishedScale: state.publishedScale ?? state.analysis?.progress?.scale ?? state.analysis?.publishedScale ?? null,
      codeReused: plan?.codeReused === true, forceFull: plan?.forceFull === true,
      featureMode: plan?.featureMode ?? 'reuse', hasFeatureTree: plan?.hasFeatureTree ?? (plan ? !!plan.existingTree : null), autoFeatureUpdate: plan?.autoFeatureUpdate === true, willCallModel: !!selection||!!updateSelection, codePublished: false, repairAttempted: false, issues: [],
      computation: { path: (plan?.experimentalEngine ?? this.getPreferences(state).experimentalEngine) ? 'experimental-shadow' : 'full', planned: true } };
    state.analysis.progress = createProgress({runId,commit,startedAt,willCallModel:!!selection||plan?.autoFeatureUpdate===true,concurrency:this.getModelConcurrency(state)});
    state.progressJournal ??= new ProgressJournal(state.cache,state.root);
    state.analysis.runRecordContext=Object.fromEntries(Object.entries(state.runContext).filter(([key])=>key!=='topologyBefore'));
    const persistProgress = () => { try { const a=state.running && state.analysis.state==='ready'?{...state.analysis,state:'running',finishedAt:null}:state.analysis; state.progressJournal.save(a); } catch { state.progressWriteFailures=(state.progressWriteFailures??0)+1; } };
    state.progressJournal.save(state.analysis,{begin:true});
    const emitProgress = event => { if(this.live(state)&&state.analysis.runId===runId){applyProgress(state.analysis.progress,event,this.now());state.analysis.percent=state.analysis.progress.percent;persistProgress();} };
    const args = { root: state.root, gitRoot:state.gitRoot, projectSubdir:state.projectSubdir, cache: state.cache, commit, signal: controller.signal, runId, onProgress:emitProgress, onBuildCreated:holdBuild, previousBuildId:state.buildId, previousCommit:state.buildId ? state.analyzedCommit : undefined, forceFull:plan?.forceFull === true, experimentalEngine: plan?.experimentalEngine ?? this.getPreferences(state).experimentalEngine };
    let requiresAutoFeature = false;
    const valid = () => this.live(state) && !controller.signal.aborted && state.revision === revision && state.desiredCommit === commit && state.analysis.runId === runId && (!requiresAutoFeature || this.getPreferences(state).autoIncrementalUpdate);
    const guard = () => { if (!valid()) throw new SafeError('分析已取消或提交已变化；已发布的源码图与原功能树保持不变'); };
    let lastStage=null;
    const stage = name => { guard(); const id={parse:'parse-registration',ai:'features',verify:'evidence',render:'page'}[name];if(lastStage&&lastStage!==id)emitProgress({stage:lastStage,state:'done'});lastStage=id==='features'?id:null;if(id==='features')emitProgress({stage:id,state:'running'});state.analysis.stage=name;state.analysis.stageIndex=['parse','ai','verify','render'].indexOf(name);persistProgress(); };
    const checkHead = async () => {
      const latest = await git(state.root, 'rev-parse', '--verify', 'HEAD^{commit}'); guard();
      if (latest !== commit) { await this.reconcile(state, { auto: false }); throw new SafeError('提交已变化；本阶段结果未发布'); }
    };
    const publishResult = async (result, accepted, final = false) => {
      guard();
      const finishedAt = this.now(), durationMs = finishedAt - startedAt;
      const analysis = { ...state.analysis, codePublished: true, ...(final ? { state: 'ready', percent: 100, elapsedMs: durationMs, finishedAt, error: null } : {}) };
      const saved = { root: state.root, gitRoot:state.gitRoot, projectSubdir:state.projectSubdir, buildId: result.buildId, analyzedCommit: commit, analyzerVersion: result.analyzerVersion, analysisProfile: result.analysisProfile ?? ANALYSIS_PROFILE,
        ...(result.analyzerIdentity ? { analyzerIdentity: result.analyzerIdentity } : {}), nodes: result.nodes, edges: result.edges, detectedAt: state.detectedAt, startedAt, finishedAt, durationMs, analysis, ...(accepted ? { ai: accepted } : {}) };
      const pointer = await stageGraphPointer(state.cache, saved); guard();
      const bytes = Buffer.from(JSON.stringify(pointer)), temp = path.join(state.cache, `last-good.${runId}.tmp`);
      // Retention reads both pointers asynchronously. On Windows an open reader
      // blocks replacement, and synchronous retries cannot run its close callback.
      // Drain before the final HEAD check and synchronous compare-and-swap.
      if (state.pruning) { await state.pruning; guard(); }
      try {
        await fs.writeFile(temp, bytes, { mode: 0o600 }); guard();
        await checkHead(); guard();
        this.publish(state, temp, accepted, guard, expectedPointer, expectedAI); expectedPointer = bytes;
      } catch (error) {
        try { unlinkSync(temp); } catch {}
        throw error;
      }
      await retireCodeCheckpoint(path.join(state.cache,result.buildId)).catch(() => false);
      const checkpointSource = result.computation?.checkpointSourceBuildId;
      if (typeof checkpointSource === 'string' && /^build-[a-zA-Z0-9-]+$/.test(checkpointSource)) await retireCodeCheckpoint(path.join(state.cache,checkpointSource)).catch(() => false);
      if (accepted) expectedAI = readFileSync(path.join(state.cache, 'ai-last-good.json'));
      state.publishedScale = analysis.progress?.scale ?? state.publishedScale;
      Object.assign(state, result, { analyzedCommit: commit, analysisProfile: saved.analysisProfile, state: final ? 'current' : 'analyzing', reason: null, finishedAt, durationMs, analysis });
      state.activeBuilds?.add(result.buildId); void this.prune(state);
    };
    const fork = async result => {
      const buildId = `build-${randomUUID()}`, directory = path.join(state.cache, buildId), source = path.join(state.cache, result.buildId);
      // Published HTML and all its payload files are immutable. Every later phase owns a new build.
      await holdBuild({buildId:result.buildId,directory:source});
      await fs.mkdir(directory,{mode:0o700}); await holdBuild({buildId,directory});
      const entries = await fs.opendir(source);
      for await (const entry of entries) {
        if(isBuildLeaseName(entry.name)||entry.name==='code-checkpoint.json'||isAnalysisDetail(entry.name))continue;
        await fs.cp(path.join(source,entry.name),path.join(directory,entry.name),{recursive:true,dereference:false,errorOnExist:true,force:false,mode:fsConstants.COPYFILE_FICLONE}); guard();
      }
      state.activeBuilds?.add(buildId);
      return { ...result, buildId, graphPath: path.join(directory, 'view.html') };
    };
    const takeIssues = verified => {
      state.analysis.issues = Array.isArray(verified?.issues) ? verified.issues : [];
      if (verified?.summary) state.analysis.featureSummary = verified.summary;
      state.analysis.featureErrorCount = verified?.errorCount ?? 0; state.analysis.featurePendingCount = verified?.pendingCount ?? 0;
      state.analysis.pendingFeatures = verified?.pendingFeatures ?? [];
      state.analysis.unassignedEntries = verified?.unassignedEntries ?? null; state.analysis.unassignedEntryCount = verified?.unassignedEntryCount ?? null;
      state.analysis.newEntryCount=verified?.newEntryCount??0;state.analysis.sourceChanged=verified?.sourceChanged===true;
      emitProgress({incremental:{pendingFeatures:state.analysis.featurePendingCount,ownPendingFeatures:verified?.summary?.ownPending??null,descendantPendingFeatures:verified?.summary?.descendantPending??null,newEntries:state.analysis.newEntryCount}});
      if (state.analysis.stage === 'verify' && state.analysis.usageCalls?.length) {
        state.analysis.usageCalls = state.analysis.usageCalls.map((call, index, calls) => index === calls.length - 1 ? { ...call, verification: verified?.ok === false ? 'failed' : 'passed' } : call);
        const record = this.ai?.records?.get(state.workspaceId); if (record?.runId === runId) record.usageCalls = state.analysis.usageCalls;
      }
    };
    state.task = (async () => {
      try {
        plan ??= await this.featurePlan(state); guard(); if (plan.treeUnavailable && !plan.forceFull && plan.featureMode === 'reuse') throw new SafeError(TREE_FAILURE); state.analysis.hasFeatureTree = plan.hasFeatureTree === true; state.analysis.autoFeatureUpdate = plan.autoFeatureUpdate === true; state.analysis.progress.model.requested = !!selection || plan.autoFeatureUpdate === true;
        const identity = plan.analyzerIdentity ?? await this.analyzerIdentity(); guard();
        if (plan.retryFailed && !plan.codeReused) throw new SafeError('失败组重试需要当前分析器身份匹配的代码图');
        // One heavy deterministic analysis per machine (JVM + whole-graph verification).
        this.machineLock ??= new MachineLock(this.cacheRoot);
        let releaseMachine;
        try { releaseMachine = await this.machineLock.acquire(controller.signal, () => { state.analysis.waitingForMachine = true; persistProgress(); }); }
        catch (error) { guard(); throw new SafeError(error?.code === 'MACHINE_LOCK_DEAD_OWNER' ? '上次分析进程已退出，但本机锁仍保留；请先确认没有遗留 Java，再人工清理本机分析锁；未启动分析' : '无法取得可信的本机分析锁；未启动分析'); }
        state.analysis.waitingForMachine = false;
        let result;
        try {
        result=plan.codeReused?await fork({...plan.reusedCode,...(plan.retryFailed?{projectWarnings:retryProjectWarnings}:{}),analyzerIdentity:identity,computation:{path:'reused-verified-code',reason:plan.retryFailed?'same-commit-failed-group-retry':'same-commit-current-code',elapsedMs:0}}):{...await this.build(args),...(identity?{analyzerIdentity:identity}:{})};
        if(plan?.retryFailed||plan.codeReused){emitProgress({scale:plan.retryScale??plan.reuseScale,incremental:{changedJavaFiles:0,affectedMethods:0}});for(const id of ['parse-registration','symbol-linking','entry-data'])emitProgress({stage:id,state:'done',reused:true});} guard(); state.analysis.computation = result.computation ?? { path: args.experimentalEngine ? 'experimental-shadow' : 'full', elapsedMs: this.now() - startedAt };
        state.analysis.projectWarnings = result.projectWarnings ?? null;
        // Deterministic code verification+HTML are part of parse, before any paid request.
        const code = await this.verify({ ...args, mode: 'code' }, result); guard();
        if (code?.ok === false) throw new SafeError('源码图核对失败；未发布无效结果');
        takeIssues(code);
        await this.render({ ...args, mode: 'code' }, result); guard(); await publishResult(result);
        } finally { await releaseMachine(); }
        stage('ai');
        if (plan.existingTree&&!(plan.retryFailed&&plan.featureMode==='update')) {
          const fallback = await fork(result); if (!selection) stage('verify');
          const reused = await this.verify({ ...args, mode: 'reuse' }, fallback); guard(); takeIssues(reused);
          if (reused?.ok === false) throw new SafeError('原功能树核对失败；新源码图已发布');
          if (!selection) stage('render');
          await this.render({ ...args, mode: 'reuse' }, fallback); guard(); await publishResult(fallback, undefined, !selection); result = fallback;
        }
        let automaticFeatureUpdate = false;
        if (!selection && plan.autoFeatureUpdate && (manual||this.getPreferences(state).autoIncrementalUpdate) && (state.analysis.featurePendingCount > 0 || state.analysis.newEntryCount > 0 || state.analysis.sourceChanged) && plan.existingTree) {
          await checkHead(); selection = updateSelection ?? await this.selectModel?.(state.workspaceId); guard();
          if (!manual&&!this.getPreferences(state).autoIncrementalUpdate) selection = undefined;
          else if (!selection) throw new SafeError('自动更新待更新功能需要可用模型；源码图与待更新标记已保留');
          else { automaticFeatureUpdate = !manual; requiresAutoFeature = !manual; plan = { ...plan, featureMode: 'update' }; state.analysis.willCallModel = true; state.analysis.featureMode = 'update'; state.analysis.state = 'running'; stage('ai'); }
        }
        if (!selection) {
          state.analysis.willCallModel=false;state.analysis.progress.model.requested=false;state.analysis.progress.model.callsEstimated=0;
          if (!plan.existingTree) { stage('verify'); stage('render'); await publishResult(result, undefined, true); }
        } else {
          result = await fork(result); await checkHead();
          const onUsage = (usage, calls) => { if (this.live(state) && state.analysis.runId === runId) { state.analysis.usage = { model: selection.model, ...usage }; if (calls) state.analysis.usageCalls = calls; emitProgress({usage,usageCalls:calls}); persistProgress(); } };
          const paidCurrent = () => valid() && !state.queuedCommit && (!automaticFeatureUpdate || this.getPreferences(state).autoIncrementalUpdate);
          const operation = plan.featureMode === 'update' ? this.ai.updatePending : this.ai.draft;
          if (!operation) throw new SafeError('定向功能更新服务暂不可用');
          const onProgress = value => { if (valid()) { state.analysis.groupProgress = value;emitProgress({groups:value}); } };
          let accepted = await operation.call(this.ai, state, result, selection, { signal: controller.signal, runId, current: paidCurrent, onUsage, onProgress, concurrency:this.getModelConcurrency(state),onlyGroupIds:plan.retryFailed?plan.retryGroupIds:undefined,protectedCacheKeys:plan.retryFailed?plan.retryCacheKeys:undefined, onPartial:async partial=>{ guard();const snapshot=await fork(result);const checked=await this.verify({...args,mode:partial.update?'partial-update':'draft'},snapshot);guard();if(checked?.ok===false)throw new SafeError('逐组结果核对未通过，未发布');takeIssues(checked);await this.render({...args,mode:partial.update?'partial-update':'draft'},snapshot);guard();await publishResult(snapshot,partial.update?undefined:partial.accepted&&{...partial.accepted,buildId:snapshot.buildId});emitProgress({publication:snapshot.buildId}); } }); guard();
          stage('verify'); let verified = await this.verify({ ...args, mode:accepted?.partialUpdate?'partial-update':'draft', manual: true }, result); guard(); takeIssues(verified);
          if (verified?.ok === false && state.analysis.issues.length && this.ai.repair) {
            state.analysis.repairAttempted = true; stage('ai');
            accepted = await this.ai.repair(state, result, selection, { signal: controller.signal, runId, current: paidCurrent, onUsage, issues: state.analysis.issues }); guard();
            stage('verify'); verified = await this.verify({ ...args, mode: 'draft', manual: true }, result); guard(); takeIssues(verified);
          }
          if (verified?.ok === false) throw new SafeError(`AI 功能核对失败（错误 ${verified.errorCount ?? 0}，待更新 ${verified.pendingCount ?? 0}）；新源码图与原功能树已保留`);
          stage('render'); await this.render({ ...args, mode:accepted?.partialUpdate?'partial-update':'draft' }, result); guard(); await publishResult(result,accepted?.partialUpdate?undefined:accepted,true);
          if(accepted?.partialUpdate&&state.analysis.groupProgress?.groups?.some(g=>['failed','stopped'].includes(g.status))){state.analysis.stage='ai';throw new SafeError('功能更新未全部通过；源码图已发布，失败或已停止的功能保持待更新，请查看原因后只重试失败的组');}
        }
        state.history.push({ commit, startedAt, finishedAt: state.finishedAt, durationMs: state.durationMs, runId }); state.history = state.history.slice(-12);
      } catch (error) {
        if (this.live(state) && state.analysis.runId === runId) {
          const cancelled = controller.signal.aborted || revision !== state.revision || !!state.queuedCommit || requiresAutoFeature && !this.getPreferences(state).autoIncrementalUpdate, codePublished = state.analysis.codePublished;
          state.state = codePublished || cancelled ? (state.graphPath ? (state.analyzedCommit === state.desiredCommit ? 'current' : 'stale') : 'idle') : 'failed';
          if (!cancelled && error?.code === 'NO_ENTRYPOINTS') {
            state.analysis.willCallModel = false;
            Object.assign(state.analysis.progress.model, { requested: false, callsEstimated: 0 });
          }
          state.reason = cancelled ? null : safeError(error);
          state.analysis = { ...state.analysis, state: cancelled ? 'cancelled' : 'failed', elapsedMs: this.now() - startedAt, finishedAt: this.now(),
            ...(codePublished ? { featureWarning: cancelled ? '功能阶段已取消；新源码图与原功能树已保留' : state.reason } : {}),
            ...(cancelled ? { cancelReason: state.analysis.cancelReason || (state.queuedCommit?'新提交已排队；旧提交结果未发布':revision !== state.revision ? '提交或工程绑定已变化' : requiresAutoFeature ? '自动更新功能已关闭' : '分析任务已中断') } : {}),
            error: cancelled ? null : { stage: state.analysis.stage, message: state.reason,
              ...(['RUNTIME_JAR_HASH_MISMATCH', 'RUNTIME_JAR_IDENTITY_UNKNOWN', 'INSTALL_RULES_UNVERIFIED','NO_ENTRYPOINTS'].includes(error?.code) ? {code:error.code} : {}) } };
          state.history.push({ commit, runId, discarded: !codePublished, codePublished }); state.history = state.history.slice(-12);
          if (codePublished) {
            // Append diagnostics without replacing published payloads or the AI pointer.
            try {
              if (state.pruning) await state.pruning;
              const saved = await stageGraphPointer(state.cache, { ...JSON.parse(expectedPointer), analysis: state.analysis });
              const bytes = Buffer.from(JSON.stringify(saved));
              const temp = path.join(state.cache, `last-good.${runId}.status.tmp`);
              try {
                await fs.writeFile(temp, bytes, { mode: 0o600 });
                if (this.live(state) && state.analysis.runId === runId && readFileSync(pointerPath).equals(expectedPointer)) {
                  renameRetrySync(temp, pointerPath); expectedPointer = bytes;
                }
              } finally { try { unlinkSync(temp); } catch {} }
            } catch { /* Diagnostics never roll back a completed code publication. */ }
          }
        }
      } finally {
        await Promise.allSettled([...activeLeases.values()].map(lease => lease.release()));
        state.activeBuilds?.clear(); await this.prune(state);
        if (selection && this.ai.records?.get(state.workspaceId)?.runId === runId) this.ai.records.delete(state.workspaceId);
        state.running = false;applyProgress(state.analysis.progress,{terminal:state.analysis.state},this.now());state.analysis.percent=state.analysis.progress?.percent??state.analysis.percent;try{persistProgress();}catch{}
        this.recordRun(state);
        if(this.live(state)&&state.queuedCommit){const latest=state.queuedCommit;state.queuedCommit=null;if(latest!==state.desiredCommit){state.desiredCommit=latest;state.revision++;state.detectedAt=this.now();state.state=state.graphPath?'stale':'idle';}}
        if (this.live(state) && state.autoPending && this.getPreferences(state).autoIncrementalUpdate && state.analyzedCommit!==state.desiredCommit) this.start(state);
      }
    })();
  }
  /** Unreferenced, old build directories only; never a pointer target or a build of the live run. */
  prune(state) {
    if (state.pruning || !state.cache) return state.pruning ?? Promise.resolve([]);
    state.pruning = (async () => { try { return await pruneBuilds(state.cache, [state.buildId, ...(state.activeBuilds ?? []), ...await pointerBuildIds(state.cache)]); } catch { return []; } finally { state.pruning = null; } })();
    return state.pruning;
  }
  publish(state, temp, accepted, guard, expectedPointer, expectedAI) {
    const pointer = path.join(state.cache, 'last-good.json'), aiPointer = path.join(state.cache, 'ai-last-good.json');
    const old = target => { try { return readFileSync(target); } catch (error) { if (error.code === 'ENOENT') return null; throw error; } };
    const previous = old(pointer), previousAI = old(aiPointer);
    if ((previous === null) !== (expectedPointer === null) || previous && !previous.equals(expectedPointer)) throw new SafeError('图缓存已变化；本次分析未发布');
    if (expectedAI !== undefined && ((previousAI === null) !== (expectedAI === null) || previousAI && !previousAI.equals(expectedAI))) throw new SafeError('功能树缓存已变化；本阶段未发布');
    const aiTemp = `${aiPointer}.${randomUUID()}.tmp`;
    let changedAI = false, changedGraph = false;
    try {
      if (accepted) writeFileSync(aiTemp, JSON.stringify(slimPointer(accepted)), { mode: 0o600, flag: 'wx' }); guard();
      if (accepted) { renameRetrySync(aiTemp, aiPointer); changedAI = true; }
      try { renameRetrySync(temp, pointer); changedGraph = true; }
      catch (error) {
        if (['EPERM', 'EBUSY', 'EACCES'].includes(error?.code)) throw new SafeError('图缓存指针被占用或访问被拒绝；本阶段未发布');
        throw error;
      }
    } catch (error) {
      const restore = (target, bytes) => { if (bytes === null) { try { unlinkSync(target); } catch {} } else { const rollback = `${target}.${randomUUID()}.rollback`; writeFileSync(rollback, bytes, { mode: 0o600 }); renameRetrySync(rollback, target); } };
      if (changedGraph) restore(pointer, previous); if (changedAI) restore(aiPointer, previousAI); throw error;
    } finally { try { unlinkSync(aiTemp); } catch {} }
  }
  async cancel(state) {
    if (state.running) { state.analysis.cancelReason = '用户取消分析'; state.autoPending = false; state.revision++; state.abort.abort(); await state.task; }
    return this.status(state);
  }
  getRuns(state){try{return state.runJournal?.read()??{version:1,workspaceId:state.workspaceId,runs:[]};}catch{return{version:1,workspaceId:state.workspaceId,runs:[],error:'运行记录读取失败；原文件未覆盖'};}}
  recordRun(state,analysis=state.analysis){
    if(!state.runContext||!state.runJournal)return;
    try{const after=runCounts({...state,analysis:scopedAnalysis({...state,analysis})});state.runJournal.append(makeRunRecord({workspaceId:state.workspaceId,project:state.workspaceTitle,...state.runContext,topologyAfter:captureTopology(state.cache,state.buildId),after,analysis}));}catch{state.runHistoryError='运行记录写入失败；图谱与功能结果不回滚';}
  }
  status(state) {
    const runs=this.getRuns(state);
    const history=runs.runs.map(({runId,project,startedAt,finishedAt,durationMs,trigger,kind,commit,outcome,failureSummary,model})=>({runId,project,startedAt,finishedAt,durationMs,trigger,kind,commit,outcome,failureSummary,model}));
    const keys = ['workspaceId', 'workspaceTitle', 'workspacePath', 'root', 'gitRoot', 'projectSubdir', 'projectCandidates', 'state', 'mode', 'reason', 'analyzedCommit', 'desiredCommit', 'analyzerVersion', 'analysisProfile', 'nodes', 'edges', 'detectedAt', 'startedAt', 'finishedAt', 'durationMs', 'history','queuedCommit','publishedScale'];
    const analysis = { ...(scopedAnalysis(state) ?? idleAnalysis()) };
    // A code/reuse publication can precede awaited feature work. The live task,
    // not that intermediate saved pointer, owns the public running state.
    if (state.running && analysis.state === 'ready') { analysis.state = 'running'; analysis.finishedAt = null; }
    const failureSummary=summarizeFailureCalls(analysis);
    if(failureSummary.total>0){analysis.failureSummary=failureSummary;if(!state.running&&failureSummary.allFailed){analysis.state='failed';analysis.error={stage:'ai',message:`${failureSummary.total} 次调用全部失败 · 已花 ${failureSummary.tokens} tokens；源码图与待更新功能保留`};}}
    if (analysis.state === 'running') analysis.elapsedMs = this.now() - analysis.startedAt;
    if(analysis.progress){analysis.progress={...analysis.progress,elapsedMs:Math.max(0,(analysis.state==='running'?this.now():analysis.finishedAt??this.now())-analysis.startedAt)};analysis.percent=analysis.progress.percent;}
    return { ...Object.fromEntries(keys.filter(key => state[key] !== undefined).map(key => [key, state[key]])), ...(analysis.state === 'running' ? { state: 'analyzing' } : {}), analysis, history, runHistoryRevision:runs.runs.at(-1)?.runId??null,...(runs.error||state.runHistoryError?{runHistoryError:runs.error??state.runHistoryError}:{}), modelConcurrency:this.getModelConcurrency(state), ...this.getPreferences(state),
      stale: !!state.analyzedCommit && (state.analyzedCommit !== state.desiredCommit || state.state === 'failed' || state.analysisProfile !== ANALYSIS_PROFILE), hasGraph: !!state.graphPath,
      graphVersion: state.graphPath ? state.buildId : undefined, analysisLimits: state.root ? [...ANALYSIS_LIMITS] : undefined, pluginVersion: VERSION };
  }
  dispose() { this.disposed = true; clearInterval(this.timer); for (const state of this.states.values()) this.close(state); }
}

export const TREE_FAILURE = 'TREE_VERIFY_FAILED [analysis-engine.featurePlan] 待更新功能核对失败：无法验证旧树或投影与提交的绑定。请在设置中选择重新生成功能树，确认预计模型调用次数后再开始。';
