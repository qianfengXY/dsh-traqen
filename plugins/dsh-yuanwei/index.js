import {preferenceBootstrap,decorateViewArtifact} from './view-preferences.js';
import {samePath} from './platform.js';
import {FRONTEND_VERSION,graphDeliveryVersion,refreshNoticeScript} from './client-delivery.js';
import {readViewArtifact} from './view-artifact.js';
import path from 'node:path';
import { WorkspaceEngine, PREFIX, SafeError, routeParts } from './core.js';
import { ModelSettings } from './models.js';
import { AIFeatureService } from './ai-features.js';
export const name = 'dsh-yuanwei';
// HTTP prefix paths have no trailing slash; the exact API uses DSH's Web/Desktop Fetch transport.
export const ROUTE_PATH = PREFIX.slice(0, -1);
export const API_PATH = '/api/yuanwei';
export const inject = ['webServer', 'workspaceRegistry', 'connection', 'commands', 'llm', 'agentDefaultModel'];
const CSP = "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:; font-src data:; connect-src 'none'; base-uri 'none'; form-action 'none'";
const BASE_HEADERS = { 'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff', 'Referrer-Policy': 'no-referrer' };
const json = (code, data) => ({ code, headers: { ...BASE_HEADERS, 'Content-Type': 'application/json; charset=utf-8' }, body: JSON.stringify(data) });
const failure = error => json(error instanceof SafeError ? 400 : 500, { error: error instanceof SafeError ? error.message : '按图寻源操作失败；未记录配置或源码值', ...(error instanceof SafeError && error.projectCandidates ? {projectCandidates:error.projectCandidates} : {}) });
export async function readBody(req) {
  const chunks = []; let length = 0;
  for await (const chunk of req) { const bytes = Buffer.from(chunk); length += bytes.length; if (length > 4096) throw new SafeError('请求过大'); chunks.push(bytes); }
  let value; try { value = JSON.parse(Buffer.concat(chunks).toString('utf8') || '{}'); } catch { throw new SafeError('请求格式无效'); }
  if (!value || typeof value !== 'object' || Array.isArray(value)) throw new SafeError('请求格式无效');
  return value;
}
export function reply(res, code, data) { const result = json(code, data); res.writeHead(result.code, result.headers); res.end(result.body); }

async function graphDocument(state, head, version, prefs={}, signal) {
  if (version !== null && version !== state.buildId && version !== graphDeliveryVersion(state)) return json(409, { error: '图谱版本已更新；请重新对账状态' });
  if (!state.graphPath) return json(409, { error: '图谱尚未生成' });
  if (!state.cache || !/^build-[a-zA-Z0-9-]+$/.test(state.buildId)) throw new SafeError('图谱缓存路径无效');
  const expected = path.join(state.cache, state.buildId, 'view.html');
  if (!samePath(state.graphPath,expected)) throw new SafeError('图谱缓存路径无效');
  let artifact;
  try { artifact=await readViewArtifact({directory:path.dirname(expected),cacheRoot:state.cache,head,signal}); }
  catch { throw new SafeError('图谱缓存无效或过大'); }
  // srcDoc does not inherit HTTP response headers. Decorate only bounded shell;
  // the verified opaque payload remains Buffer slices all the way to transport.
  const body=head?'':await decorateViewArtifact(artifact,{signal,tail:refreshNoticeScript(),
    headMarkup:`<meta http-equiv="Content-Security-Policy" content="${CSP}">${preferenceBootstrap(prefs)}`});
  if(head)artifact.release();
  return { code: 200, headers: { ...BASE_HEADERS, 'Content-Type': 'text/html; charset=utf-8', 'Content-Security-Policy': CSP + "; frame-ancestors 'self'" }, body };
}
// Business actions have exactly two admitted carriers: HTTP owner admission below,
// and Connection.fetch's documented owner-only exact-route registry. No minted Peer.
async function action(ctx, engine, intents, parts, request, read, models, ai) {
  const status = async state => {
    // Projection is advisory here only. Never let pointer presence override a
    // failed verification, or change the published analysis on a status read.
    let unavailable = false;
    if (state.root) {
      try { await ai?.refreshProjection?.(state); }
      catch { unavailable = true; }
    }
    const result = { ...engine.status(state), frontendVersion: FRONTEND_VERSION,
      ...(state.buildId ? { graphVersion: graphDeliveryVersion(state) } : {}) };
    if (!state.root) return ai ? { ...result, ai: { state: 'idle' } } : result;
    if (!unavailable && ai) {
      try { result.ai = await ai.status(state); }
      catch { result.ai = { state: 'failed', reason: '无法读取功能树生成记录，请刷新重试' }; }
    }
    if (!unavailable && typeof engine.featurePlan === 'function') {
      try {
        result.hasFeatureTree = (await engine.featurePlan(state, false, undefined, { advisory: true })).hasFeatureTree;
        unavailable = result.hasFeatureTree === false && result.ai?.state === 'ready';
      } catch { unavailable = true; }
    }
    if (unavailable) {
      const reason = TREE_FAILURE;
      result.hasFeatureTree = false;
      result.featureTreeUnavailable = true;
      if (ai) result.ai = { state: 'failed', reason };
      result.analysis = { ...result.analysis, hasFeatureTree: false, featureWarning: reason,
        featureSummary: null, featurePendingCount: null, pendingFeatures: [], newEntryCount: null,
        unassignedEntries: null, unassignedEntryCount: null, sourceChanged: false, projectionVersion: undefined };
    }
    return result;
  };
  const workspace = ctx.workspaceRegistry.get(parts.workspaceId);
  if (!workspace) return json(404, { error: '未登记的 DSH 工作区' });
  const method = request.method, isRead = ['GET', 'HEAD'].includes(method);
  if (parts.file === 'settings.json') {
    if (!models) return json(503, { error: '模型目录暂不可用' });
    if (isRead) return json(200, await models.get());
    if (method === 'POST') return json(200, await models.save(await read()));
    return json(405, { error: '不支持的操作' });
  }
  if (parts.file === 'intent.json' && isRead) {
    const sessionId = new URL(request.url, 'http://localhost').searchParams.get('session');
    if (!workspace.sessionIds.includes(sessionId)) return json(403, { error: '会话不属于该工作区' });
    return json(200, { open: intents.get(sessionId) ?? 0 });
  }
  if (parts.file === 'bind' && method === 'POST') {
    const body = await read();
    if (Object.keys(body).some(key => key !== 'root')) return json(400, { error: '仅接受工程文件夹' });
    const previous = engine.states?.get(workspace.id); if (previous) ai?.cancel(previous);
    return json(200, await status(await engine.bind(workspace, body.root)));
  }
  const state = await engine.ensure(workspace);
  if(parts.file==='runs.json')return isRead?json(200,engine.getRuns(state)):json(405,{error:'运行记录只读'});
  if(parts.file==='view-preferences.json'){if(isRead)return json(200,engine.getViewPreferences(state));if(method==='POST')return json(200,await engine.saveViewPreferences(state,await read()));return json(405,{error:'不支持的操作'});}
  if (parts.file === 'preferences.json') {
    if (isRead) return json(200, ({...engine.getPreferences(state),...(engine.getMigrationNotice?.(state)?{migrationNotice:engine.getMigrationNotice(state)}:{}),...(engine.getModelConcurrency?{modelConcurrency:engine.getModelConcurrency(state)}:{})}));
    if (method === 'POST') return json(200, await engine.savePreferences(state, await read()));
    return json(405, { error: '不支持的操作' });
  }
  if (parts.file === 'analysis-preview.json' && isRead) {
    if (!state.root) return json(409, { error: '请先选择 Java 工程文件夹' });
    return json(200, await engine.preview(state, () => {
      if (!models) throw new SafeError('模型目录暂不可用');
      return models.effective();
    }, new URL(request.url,'http://localhost').searchParams.get('retry')==='1'?'retry':new URL(request.url, 'http://localhost').searchParams.get('update') === '1' ? 'update' : new URL(request.url, 'http://localhost').searchParams.get('regenerate') === '1', new URL(request.url, 'http://localhost').searchParams.get('generate') !== '0', new URL(request.url, 'http://localhost').searchParams.get('full') === '1', new URL(request.url, 'http://localhost').searchParams.get('incremental') === '1'));
  }
  if (parts.file === 'analyze' && method === 'POST') {
    const body = await read();
    if (Object.keys(body).length !== 1 || !body.confirmation || typeof body.confirmation !== 'object' || Array.isArray(body.confirmation)) return json(400, { error: '开始分析仅接受预览确认；不接受路径、提示词或模型参数' });
    engine.ai = ai;
    await engine.analyze(state, () => {
      if (!models) throw new SafeError('模型目录暂不可用');
      return models.effective();
    }, body.confirmation);
    return json(202, await status(state));
  }
  if (['analysis-cancel', 'ai-cancel'].includes(parts.file) && method === 'POST') {
    if (Object.keys(await read()).length) return json(400, { error: '取消不接受路径或其他参数' });
    ai?.cancel(state); await engine.cancel(state); return json(202, await status(state));
  }
  if (['reanalyze', 'ai-generate'].includes(parts.file) && method === 'POST') {
    await read();
    return json(400, { error: '请使用「开始分析」并确认当前提交与分析计划；旧入口不执行分析或调用模型' });
  }
  if (parts.file === 'status.json' && isRead) {
    await engine.reconcile(state);
    return json(200, { ...await status(state), boundWorkspaces: engine.boundWorkspaces(ctx.workspaceRegistry.list()) });
  }
  if (parts.file === 'ai-estimate.json' && isRead) return json(400, { error: '请使用开始分析预览；读取页面不会准备分析或调用模型' });
  if (parts.file === 'opened' && method === 'POST') {
    if (Object.keys(await read()).length) return json(400, { error: '记录打开不接受路径或其他参数' });
    if (!state.root) return json(409, { error: '请先选择 Java 工程文件夹' });
    await engine.markOpened(state); return json(200, { ok: true });
  }
  if (parts.file === 'view.html' && isRead) return graphDocument(state, method === 'HEAD', new URL(request.url, 'http://localhost').searchParams.get('version'),engine.getViewPreferences?.(state)??{},request.signal);
  return json(405, { error: '不支持的操作' });
}
export async function sendResponseBody(res,body,head=false){
  if(!(body instanceof ReadableStream)){res.end(head?undefined:body);return;}
  if(head){await body.cancel();res.end();return;}
  const reader=body.getReader();let disconnected=false;
  const stop=()=>{disconnected=true;void reader.cancel().catch(()=>{});};
  res.once('close',stop);res.once('error',stop);
  try{
    for(;;){
      const {done,value}=await reader.read();
      if(disconnected||res.destroyed)throw Error('View delivery closed');if(done)break;
      if(!res.write(value))await new Promise((resolve,reject)=>{
        const cleanup=()=>{res.off('drain',drain);res.off('close',closed);res.off('error',failed);};
        const drain=()=>{cleanup();resolve();},closed=()=>{cleanup();reject(Error('View delivery closed'));},failed=error=>{cleanup();reject(error);};
        res.once('drain',drain);res.once('close',closed);res.once('error',failed);
        if(res.destroyed||disconnected)closed();
      });
    }
    res.end();
  }finally{res.off('close',stop);res.off('error',stop);await reader.cancel().catch(()=>{});reader.releaseLock();}
}
export function makeHandler(ctx, engine, intents = new Map(), { ready, unavailable = () => false, models, ai } = {}) {
  return async (req, res) => {
    const controller=new AbortController(),abort=()=>controller.abort();
    req.once?.('aborted',abort);res.once?.('close',abort);
    try {
      const admission = await ctx.connection.admit(req);
      if ('rejection' in admission) return reply(res, admission.rejection, { error: '需要 DSH 登录' });
      if (admission.peer.principal.kind !== 'owner') return reply(res, 403, { error: '第一版仅限 DSH 本机所有者' });
      await ready;
      if (unavailable()) return reply(res, 503, { error: '按图寻源缓存初始化失败或插件已卸载' });
      const parts = routeParts(req.url);
      const result = parts ? await action(ctx, engine, intents, parts, {method:req.method,url:req.url,signal:controller.signal}, () => readBody(req), models, ai) : json(404, { error: '未知的按图寻源资源' });
      res.writeHead(result.code, result.headers); await sendResponseBody(res,result.body,req.method === 'HEAD');
    } catch (error) { if (!res.headersSent) { const result = failure(error); res.writeHead(result.code, result.headers); res.end(result.body); } else res.destroy(); }
    finally {req.off?.('aborted',abort);res.off?.('close',abort);}
  };
}
export function makeFetchHandler(ctx, engine, intents = new Map(), { models, ai } = {}) {
  // Register ONLY through ctx.connection.fetch.register: DSH's shared /api
  // dispatcher rejects non-owner principals before invoking this callback.
  return async request => {
    let result;
    try {
      const url = new URL(request.url), allowed = new Set(['workspace', 'file', 'session', 'version', 'regenerate', 'update', 'generate','retry','full']);
      const id = url.searchParams.get('workspace'), file = url.searchParams.get('file');
      const validQuery = [...url.searchParams.keys()].every(k => allowed.has(k) && url.searchParams.getAll(k).length === 1) &&
        (!url.searchParams.has('full') || file === 'analysis-preview.json' && url.searchParams.get('full') === '1' && url.searchParams.size <= 4 && [...url.searchParams.keys()].every(k=>['workspace','file','full','generate','regenerate'].includes(k))) &&
        (!url.searchParams.has('regenerate') || file === 'analysis-preview.json' && url.searchParams.get('regenerate') === '1') &&
        (!url.searchParams.has('update') || file === 'analysis-preview.json' && url.searchParams.get('update') === '1') && !(url.searchParams.has('regenerate') && url.searchParams.has('update')) &&
        (!url.searchParams.has('generate') || file === 'analysis-preview.json' && ['0', '1'].includes(url.searchParams.get('generate')) && !url.searchParams.has('regenerate') && !url.searchParams.has('update'));
      const version = url.searchParams.get('version'), validVersion = version === null || file === 'view.html' && /^build-[a-zA-Z0-9-]+$/.test(version);
      const parts = validQuery && (!url.searchParams.has('retry')||file==='analysis-preview.json'&&url.searchParams.get('retry')==='1'&&url.searchParams.size===3) && validVersion && /^[a-zA-Z0-9_-]{1,160}$/.test(id ?? '') && ['status.json', 'view.html', 'bind', 'reanalyze', 'intent.json', 'opened', 'settings.json', 'ai-estimate.json', 'ai-generate', 'ai-cancel', 'analysis-preview.json', 'analyze', 'analysis-cancel', 'preferences.json','view-preferences.json','runs.json'].includes(file) ? { workspaceId: id, file } : null;
      result = url.pathname === API_PATH && parts ? await action(ctx, engine, intents, parts, request, () => readBody(request.body ?? []), models, ai) : json(404, { error: '未知的按图寻源资源' });
    } catch (error) { result = failure(error); }
    return new Response(request.method === 'HEAD' ? null : result.body, { status: result.code, headers: result.headers });
  };
}
export function apply(ctx) {
  const engine = new WorkspaceEngine(), intents = new Map();
  const models = new ModelSettings({ llm: ctx.llm, defaultModel: ctx.agentDefaultModel, cacheRoot: engine.cacheRoot });
  const ai = new AIFeatureService({ llm: ctx.llm, cacheRoot: engine.cacheRoot }); engine.ai = ai;
  engine.selectModel = () => models.effective();
  ctx.effect(() => {
    let disposed = false, initializationFailed = false, stopRoute, stopFetch, stopCommand;
    const ready = Promise.all([engine.init(), models.init()]).then(async () => {
      for (const workspace of ctx.workspaceRegistry.list()) { if (disposed) break; if (engine.bindings[workspace.id] || engine.opened[workspace.id]) await engine.ensure(workspace); }
    }).catch(() => { initializationFailed = true; engine.dispose(); });
    const unavailable = () => initializationFailed || disposed;
    const handler = makeHandler(ctx, engine, intents, { ready, unavailable, models, ai }), fetchHandler = makeFetchHandler(ctx, engine, intents, { models, ai });
    try {
      stopRoute = ctx.webServer.register({ kind: 'prefix', path: ROUTE_PATH, handler });
      stopFetch = ctx.connection.fetch.register({ path: API_PATH, methods: ['GET', 'HEAD', 'POST'], requestBody: 'buffered', fetch: async request => { await ready; if (unavailable()) return Response.json({ error: '按图寻源缓存初始化失败或插件已卸载' }, { status: 503 }); return fetchHandler(request); } });
      stopCommand = ctx.commands.register({ name: 'yuanwei', description: '按图寻源：打开上次结果 / 状态；全量分析请在页面确认开始', input: { hint: '[open | status]' }, recordInput: false,
        handler: async ({ agent, rawInput }) => {
          await ready;
          if (unavailable()) return { kind: 'error', text: '按图寻源缓存初始化失败或插件已卸载' };
          const sessionId = agent.session.id;
          const workspace = ctx.workspaceRegistry.list().find(w => w.sessionIds.includes(sessionId));
          if (!workspace) return { kind: 'error', text: '按图寻源：请先选择 DSH 工作区，再从左侧导航「按图寻源」选择工程文件夹。' };
          const requested = rawInput.trim() || 'open';
          if (!['open', 'reanalyze', 'status', '打开', '重新分析', '查看状态'].includes(requested)) return { kind: 'error', text: '用法：/yuanwei [open | status]；开始分析请在页面确认当前提交与分析计划。' };
          const state = await engine.ensure(workspace);
          // Legacy reanalyze only opens the explicit confirmation UI; commands never spend tokens.
          if (!['status', '查看状态'].includes(requested)) intents.set(sessionId, Date.now());
          return { kind: 'success', text: `按图寻源 · ${workspace.title}\n${state.root ?? '选择工程文件夹'}\n状态：${state.state}\n分析提交：${state.analyzedCommit ?? '尚未分析'}\n打开仅显示上次结果；全量分析请在左侧导航「按图寻源」点击「开始分析」并确认。` };
        } });
    } catch {
      disposed = true; ai.dispose(); engine.dispose(); stopCommand?.(); stopRoute?.(); void stopFetch?.();
      throw new SafeError('按图寻源路由注册失败；未记录配置值');
    }
    return async () => { disposed = true; ai.dispose(); engine.dispose(); stopCommand(); stopRoute(); await stopFetch(); };
  });
}

import { TREE_FAILURE } from './analysis-engine.js';
