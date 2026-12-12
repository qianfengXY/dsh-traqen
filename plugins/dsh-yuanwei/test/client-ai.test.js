import {fixtures as releaseFixtures} from './fixtures/progress.mjs';
import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import vm from 'node:vm';

// Behavioral contracts, not a browser/ReactDOM or visual check. This separate
// harness covers manual analysis and settings; navigation stays in client.test.js.
const source = readFileSync(new URL('../client.js', import.meta.url), 'utf8');
const workspaces = [
  { workspaceId: 'a', title: 'Project A', path: '/fixture/a', sessionIds: ['session-a'] },
  { workspaceId: 'b', title: 'Project B', path: '/fixture/b', sessionIds: ['session-b'] },
];
const current = (extra = {}) => ({ state: 'current', root: '/fixture/a', analyzedCommit: 'a'.repeat(40), desiredCommit: 'a'.repeat(40), autoUpdate: false, durationMs: 12300, hasGraph: true, graphVersion: '1', ...extra });
const catalog = () => ({ settings: {}, catalog: {
  default: { provider: 'route-a', model: 'model-a', reasoningEffort: 'medium' },
  groups: [
    { id: 'route-a', name: 'Route A', models: [{ id: 'model-a', name: 'Model A', reasoning: { efforts: [{ id: 'low', name: 'Low' }, { id: 'medium', name: 'Medium' }], defaultEffort: 'low' } }] },
    { id: 'route-b', name: 'Route B', models: [{ id: 'model-b', name: 'Model B' }] },
  ], failures: [],
} });
const resource = call => new URL(call.url, 'https://fixture.invalid').searchParams.get('file');
function nodes(tree) {
  if (!tree || typeof tree !== 'object') return [];
  if (Array.isArray(tree)) return tree.flatMap(nodes);
  return [tree, ...tree.children.flatMap(nodes)];
}
function text(tree) {
  if (tree == null || tree === false) return '';
  if (typeof tree !== 'object') return String(tree);
  return Array.isArray(tree) ? tree.map(text).join('') : tree.children.map(text).join('');
}
function harness(t, language = 'zh', renderFactorySlot) {
  let cursor = 0, slots = [], dirty = false, mounted = false, effects = [], tree, Panel, locale, now = 0, timerId = 0, lateUpdates = 0;
  const calls = [], cleanups = [], listeners = new Map(), timers = new Map();
  const react = {
    Component: class {},
    createElement(type, props, ...children) { return typeof type === 'function' && type.name === 'Body' ? type(props) : { type, props: props ?? {}, children }; },
    useState(initial) {
      const id = cursor++; slots[id] ??= { value: typeof initial === 'function' ? initial() : initial };
      return [slots[id].value, value => { if (!mounted) { lateUpdates++; return; } const next = typeof value === 'function' ? value(slots[id].value) : value; if (!Object.is(next, slots[id].value)) { slots[id].value = next; dirty = true; } }];
    },
    useRef(initial) { const id = cursor++; slots[id] ??= { ref: { current: initial } }; return slots[id].ref; },
    useEffect(effect, deps) { const id = cursor++; if (!slots[id] || deps.some((value, index) => !Object.is(value, slots[id].deps[index]))) effects.push({ id, effect, deps }); },
  };
  const translate = key => locale?.[language][key] ?? key;
  const props = () => ({ t: translate, renderFactorySlot, useWorkspaceList: selector => selector({ items: workspaces }) });
  const render = () => {
    mounted = true; dirty = false; cursor = 0; tree = Panel(props());
    const pending = effects; effects = [];
    for (const { id, effect, deps } of pending) { slots[id]?.cleanup?.(); slots[id] = { deps, cleanup: effect() }; }
  };
  const flush = async () => { for (let i = 0; i < 24; i++) { await Promise.resolve(); if (mounted && dirty) render(); } };
  const window = {
    __ModuleLoader__: { load(value) { const plugin = value.factory(name => { assert.equal(name, 'react'); return react; }); plugin.apply(ctx); } },
    addEventListener(name, fn) { if (!listeners.has(name)) listeners.set(name, new Set()); listeners.get(name).add(fn); },
    removeEventListener(name, fn) { listeners.get(name)?.delete(fn); },
  };
  const observable = value => ({ getSnapshot: () => value, subscribe: () => () => {} });
  const ctx = {
    effect(fn) { cleanups.push(fn()); }, locale: { bind: () => translate, register(ns, value) { locale = value; } },
    slots: { inject(name, fn) { return fn(); }, register(options, component) { if (options.name === 'main') Panel = component; } },
    workspaces: { list: observable({ items: workspaces }) }, sidebarRight: { mounted: observable('session-a'), openTabs: observable([]) }, layout: {}, uiWorkspace: {},
  };
  const fetch = (url, options) => new Promise((resolve, reject) => {
    const call = { url, options, pending: true };
    const finish = action => { if (!call.pending) return; call.pending = false; options.signal.removeEventListener('abort', abort); action(); };
    const abort = () => finish(() => reject(new DOMException('Request aborted', 'AbortError')));
    call.reply = (value, status = 200) => finish(() => resolve({ ok: status >= 200 && status < 300, status, json: async () => call.jsonBody ?? value, text: async () => String(value) }));
    call.fail = error => finish(() => reject(error));
    calls.push(call); options.signal.addEventListener('abort', abort, { once: true });
    if (options.signal.aborted) abort();
    else if (resource(call) === 'opened') call.reply({ ok: true });
    else if (resource(call) === 'intent.json') call.reply({ open: 0 });
  });
  class FakeDate extends Date { static now() { return now; } }
  new vm.Script(source, { filename: 'client.js' }).runInNewContext({ window, fetch, URLSearchParams, AbortController, Date: FakeDate,
    setTimeout(fn, delay) { const id = ++timerId; timers.set(id, { fn, due: now + delay }); return id; }, clearTimeout(id) { timers.delete(id); } });
  const h = {
    calls, flush, listeners, get nodes() { return nodes(tree); }, get text() { return text(tree); }, get timers() { return timers; }, get lateUpdates() { return lateUpdates; },
    find(predicate) { return this.nodes.find(predicate); },
    button(label) { const value = this.find(node => node.type === 'button' && (text(node) === label || node.props['aria-label'] === label)); assert.ok(value, `Missing button: ${label}`); return value; },
    field(label) { const value = this.find(node => ['input', 'select'].includes(node.type) && node.props['aria-label'] === label); assert.ok(value, `Missing field: ${label}`); return value; },
    pending(file) { return calls.find(call => call.pending && resource(call) === file); },
    async mount() { render(); await flush(); },
    async reply(file, value, status) { const call = this.pending(file); assert.ok(call, `No pending ${file}`); call.reply(value, status); await flush(); return call; },
    async click(label) { const button = this.button(label); assert.ok(!button.props.disabled, `Disabled button: ${label}`); button.props.onClick(); await flush(); },
    async change(label, value) { const field = this.field(label); assert.ok(!field.props.disabled, `Disabled field: ${label}`); field.props.onChange({ target: { value } }); await flush(); },
    async check(label, checked) { const field = this.field(label); assert.equal(field.props.type, 'checkbox'); assert.ok(!field.props.disabled); field.props.onChange({ target: { checked } }); await flush(); },
    async confirm() { const button = this.find(node => node.props['data-yuanwei-analysis-confirm']); assert.ok(button, 'Missing analysis confirmation'); assert.ok(!button.props.disabled, 'Analysis confirmation must be enabled'); button.props.onClick(); await flush(); },
    async emit(name, event) { for (const fn of listeners.get(name) ?? []) fn(event); await flush(); },
    async key(key) { for (const fn of listeners.get('keydown') ?? []) fn({ key, preventDefault() {} }); await flush(); },
    async advance(ms) {
      const end = now + ms;
      for (;;) { const entry = [...timers].filter(([, timer]) => timer.due <= end).sort((a, b) => a[1].due - b[1].due)[0]; if (!entry) break; const [id, timer] = entry; timers.delete(id); now = timer.due; timer.fn(); await flush(); }
      now = end; await flush();
    },
    async dispose() { mounted = false; for (const slot of slots) slot?.cleanup?.(); slots = []; for (const fn of cleanups.splice(0).reverse()) fn?.(); await flush(); },
  };
  t.after(() => h.dispose()); return h;
}
async function ready(t, status = current()) { const h = harness(t); await h.mount(); await h.reply('status.json', status); if (status.hasGraph) await h.reply('view.html', '<title>retained graph</title>'); return h; }


const preview = (extra = {}) => ({ root: '/fixture/a', commit: 'a'.repeat(40), shortCommit: 'aaaaaaa', modelName: 'Model A', willCallModel: true, featureMode: 'generate', confirmation: { root: extra.root ?? '/fixture/a', commit: 'a'.repeat(40), featureMode: 'generate', provider: 'route-a', model: 'model-a', reasoning: 'medium' }, ...extra });
const reusePreview = () => preview({ modelName: null, willCallModel: false, featureMode: 'reuse', confirmation: { root: '/fixture/a', commit: 'a'.repeat(40), featureMode: 'reuse', existingTree: 'accepted-tree' } });
const regeneratePreview = () => preview({ featureMode: 'regenerate', confirmation: { ...preview().confirmation, featureMode: 'regenerate', existingTree: 'accepted-tree' } });
const analysis = (extra = {}) => ({ runId: 'run-1', state: 'running', stage: 'parse', stageIndex: 0, percent: null, elapsedMs: 3000, startedAt: 0, finishedAt: null, error: null, ...extra });
const count = (h, file) => h.calls.filter(call => resource(call) === file).length;
const modelCalls = h => h.calls.filter(call => ['analyze', 'ai-generate', 'reanalyze'].includes(resource(call)));
const summary = h => h.find(node => node.props.className === 'yuanwei-status-summary');
async function settings(h, payload = catalog(), preferences = { autoUpdate: false }) { await h.click('设置'); await h.reply('settings.json', payload); await h.reply('preferences.json', preferences); }
async function save(h, autoIncremental = false) { await h.reply('settings.json', catalog()); const preferences = { autoIncrementalUpdate:autoIncremental }; assert.deepEqual(JSON.parse(h.pending('preferences.json').options.body), preferences); await h.reply('preferences.json', preferences); }
async function confirm(h, value = preview()) { await h.click('重新分析'); await h.reply('analysis-preview.json', value); await h.confirm(); }

test('T81 missing workspace picker reports a reason and manual Windows path remains usable',async t=>{
 const h=await ready(t,current({state:'unbound',hasGraph:false,root:null}));await h.click('选择工程文件夹');assert.match(h.text,/选择器暂不可用/);await h.change('工程绝对路径','C:\\Demo Project\\repo');await h.click('绑定工程');assert.deepEqual(JSON.parse(h.pending('bind').options.body),{root:'C:\\Demo Project\\repo'});await h.reply('bind',{error:'git 执行失败 (128)：fatal: detected dubious ownership'},400);assert.match(h.text,/dubious ownership/);assert.equal(modelCalls(h).length,0);
});
test('T81 workspace picker is anchored to the actual triggering button and selection never starts analysis',async t=>{
 let picked;const h=harness(t,'zh',(name,props)=>{assert.equal(name,'workspace.picker');picked=props;return {type:'div',props:{'data-picker-fixture':true},children:[]};});await h.mount();await h.reply('status.json',current({state:'unbound',hasGraph:false,root:null}));const anchor={getBoundingClientRect(){return{top:0,left:0};}};h.button('选择工程文件夹').props.onClick({currentTarget:anchor});await h.flush();assert.equal(picked.anchorRef.current,anchor);picked.onPick('b');await h.flush();assert.equal(h.field('工程绝对路径').props.value,'/fixture/b');assert.equal(count(h,'bind'),0);assert.equal(modelCalls(h).length,0);
});
test('T81 empty or throwing workspace factory and invalid selection remain visible failures',async t=>{
 for(const factory of [()=>null,()=>{throw Error('fixture');}]){const h=harness(t,'zh',factory);await h.mount();await h.reply('status.json',current({state:'unbound',hasGraph:false,root:null}));h.button('选择工程文件夹').props.onClick({currentTarget:{}});await h.flush();assert.match(h.text,/选择器暂不可用/);assert.equal(modelCalls(h).length,0);await h.dispose();}
 let picked;const h=harness(t,'zh',(_,props)=>{picked=props;return{type:'div',props:{},children:[]};});await h.mount();await h.reply('status.json',current({state:'unbound',hasGraph:false,root:null}));h.button('选择工程文件夹').props.onClick({currentTarget:{}});await h.flush();picked.onPick('missing');await h.flush();assert.match(h.text,/没有本机路径/);assert.equal(modelCalls(h).length,0);
});

test('T84 multiple build roots are explicit choices, never automatic bindings or analysis',async t=>{
 const choices=[{label:'backend',root:'/fixture/repo/backend'},{label:'second',root:'/fixture/repo/second'}];
 const h=await ready(t,current({state:'unbound',hasGraph:false,root:null,projectCandidates:choices}));
 assert.ok(h.button('选择 backend'));assert.ok(h.button('选择 second'));assert.equal(count(h,'bind'),0);
 await h.click('选择 backend');assert.equal(h.field('工程绝对路径').props.value,choices[0].root);assert.equal(count(h,'bind'),0);assert.equal(modelCalls(h).length,0);
 await h.click('绑定工程');assert.deepEqual(JSON.parse(h.pending('bind').options.body),{root:choices[0].root});assert.equal(modelCalls(h).length,0);
});
test('T84 bind errors preserve root candidates instead of silently selecting the first',async t=>{
 const h=await ready(t,current({state:'unbound',hasGraph:false,root:null}));await h.change('工程绝对路径','/fixture/repo');await h.click('绑定工程');
 await h.reply('bind',{error:'有多个已提交 Java 构建根，请明确选择',projectCandidates:[{label:'backend',root:'/fixture/repo/backend'},{label:'service',root:'/fixture/repo/service'}]},400);
 assert.match(h.text,/明确选择/);assert.equal(h.field('工程绝对路径').props.value,'/fixture/repo');await h.click('选择 service');assert.equal(h.field('工程绝对路径').props.value,'/fixture/repo/service');assert.equal(count(h,'bind'),1);assert.equal(modelCalls(h).length,0);
});
test('T76 toolbar retains start/settings and adds one progress page entry, one status and no old AI block', async t => {
  const h = await ready(t, current({ ai: { state: 'ready', sourceCommit: 'a'.repeat(40), usage: { inputTokens: 4, outputTokens: 2 } } }));
  const header = h.find(node => node.type === 'header');
  assert.deepEqual(nodes(header).filter(node => node.type === 'button'&&node.props.className!=='yuanwei-status-summary').map(n=>n.props['aria-label']||text(n)), ['重新分析', '更多分析方式', '分析进度', '设置']);
  assert.equal(nodes(header).filter(node => node.props.role === 'status').length, 1);
  assert.equal(h.find(node => node.props['data-yuanwei-analysis-usage']), undefined);
  assert.equal(h.find(node => node.props['data-yuanwei-ai-status']), undefined);
  assert.doesNotMatch(h.text, /用 AI 生成功能树|功能树已生成|来源提交|预算|费用|预计输入/);
  assert.equal(modelCalls(h).length, 0); assert.equal(count(h, 'analysis-preview.json'), 0);
});

test('T58b primary contrast resolves emitted CSS to WCAG AA in light/dark normal, hover, disabled and running states', async t => {
  // A small, explicit CSS cascade oracle, not a browser/layout claim. It resolves
  // real rendered rules, inline declarations, !important, specificity and opacity.
  const rgb = value => { assert.match(value, /^#[\da-f]{6}$/i, `Unresolved color: ${value}`); return value.slice(1).match(/../g).map(part => parseInt(part, 16) / 255); };
  const luminance = color => color.map(v => v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4).reduce((sum, v, i) => sum + v * [0.2126, 0.7152, 0.0722][i], 0);
  const contrast = (a, b) => { const values = [luminance(a), luminance(b)].sort((a, b) => b - a); return (values[0] + 0.05) / (values[1] + 0.05); };
  const blend = (a, b, opacity) => a.map((v, i) => opacity * v + (1 - opacity) * b[i]);
  const themes = {
    light: { '--dsw-alias-label-primary': '#111827', '--dsw-alias-interactive-bg-normal': '#ffffff', '--dsw-alias-interactive-bg-hover': '#f3f4f6', surface: '#ffffff' },
    // This reproduces the reported white-on-white host-token combination.
    dark: { '--dsw-alias-label-primary': '#f9fafb', '--dsw-alias-interactive-bg-normal': '#ffffff', '--dsw-alias-interactive-bg-hover': '#374151', surface: '#111827' },
  };
  assert.ok(contrast(rgb(themes.dark['--dsw-alias-label-primary']), rgb(themes.dark['--dsw-alias-interactive-bg-normal'])) < 4.5, 'old token pairing must fail the regression oracle');
  for (const state of ['normal', 'hover', 'disabled', 'disabled-hover', 'running']) {
    const h = await ready(t, current(state === 'running' ? { analysis: analysis() } : state.startsWith('disabled') ? { state: 'unbound', hasGraph: false, root: undefined } : {}));
    const button = h.find(node => node.props['data-yuanwei-start-analysis']), css = text(h.find(node => node.type === 'style'));
    assert.equal(button.props.className, 'yuanwei-primary');
    assert.equal(button.props.disabled, ['disabled', 'disabled-hover', 'running'].includes(state));
    for (const [name, theme] of Object.entries(themes)) {
      const resolved = { color: { value: theme['--dsw-alias-label-primary'], rank: -1 }, background: { value: 'transparent', rank: -1 }, opacity: { value: '1', rank: -1 } };
      const declare = (property, raw, specificity) => {
        if (!(property in resolved)) return;
        const important = /!important\s*$/.test(raw), value = raw.replace(/!important\s*$/, '').trim(), rank = specificity + (important ? 1000000 : 0);
        if (rank >= resolved[property].rank) resolved[property] = { value, rank };
      };
      for (const [property, value] of Object.entries(button.props.style)) declare(property, String(value), 1000);
      for (const match of css.replace(/\/\*[\s\S]*?\*\//g, '').matchAll(/([^{}]+)\{([^{}]*)\}/g)) {
        for (const selector of match[1].trim().split(/,\s*/)) {
          if (!/^(?:\.yuanwei-panel button(?:\.yuanwei-primary)?|\.yuanwei-primary)(?::(?:hover|disabled))*$/.test(selector)) continue;
          if (selector.includes(':hover') && !['hover', 'disabled-hover'].includes(state)) continue;
          if (selector.includes(':disabled') && !button.props.disabled) continue;
          const specificity = (selector.match(/[.:]/g) ?? []).length * 10 + 1;
          for (const declaration of match[2].split(';')) { const colon = declaration.indexOf(':'); if (colon > 0) declare(declaration.slice(0, colon).trim(), declaration.slice(colon + 1), specificity); }
        }
      }
      const resolve = value => value.replace(/var\((--[\w-]+)(?:,([^)]*))?\)/g, (_, token, fallback) => theme[token] ?? fallback?.trim() ?? token);
      assert.notEqual(resolved.background.value, 'transparent', `${name}/${state} must have its own primary surface`);
      const surface = rgb(theme.surface), background = rgb(resolve(resolved.background.value));
      const foreground = resolved.color.value === 'inherit' ? rgb(theme['--dsw-alias-label-primary']) : rgb(resolve(resolved.color.value));
      const opacity = Number(resolved.opacity.value), ratio = contrast(blend(foreground, surface, opacity), blend(background, surface, opacity));
      assert.ok(ratio >= 4.5, `${name}/${state} contrast ${ratio.toFixed(2)} must be >= 4.5`);
    }
  }
});

test('T58 compact status keeps the static analysis boundary in explicit details only', async t => {
  const h = await ready(t, current({ analysisLimits: ['source-only'] }));
  assert.equal(summary(h).props.title, '已分析 · aaaaaaa · 12s · 自动增量更新: 关 · 查看详情');
  assert.equal(h.find(node => node.props['data-yuanwei-analysis-warning']).props.title, '分析契约');
  assert.ok(!h.text.includes('未加载项目依赖 JAR')); summary(h).props.onClick(); await h.flush();
  assert.ok(h.text.includes('未加载项目依赖 JAR、XML SQL 或配置值'));
});

test('T58 opening, init, workspace switches and unanalysed projects never analyze', async t => {
  const h = await ready(t, current({ state: 'idle', hasGraph: false, analyzedCommit: null, analysis: analysis({ state: 'idle' }) }));
  assert.match(h.text, /尚未分析 · 点击开始分析/); assert.equal(h.button('开始分析').props.disabled, false);
  await h.advance(2000); await h.reply('status.json', current({ state: 'idle', hasGraph: false, analyzedCommit: null }));
  await h.change('当前 DSH 工作区', 'b'); await h.reply('status.json', current({ root: '/fixture/b' })); await h.reply('view.html', '<title>B</title>');
  assert.equal(modelCalls(h).length, 0); assert.equal(count(h, 'analysis-preview.json'), 0); assert.equal(count(h, 'settings.json'), 0);
});

test('T58 settings fetches default-off preferences on demand and saves model before preference without analysis', async t => {
  const h = await ready(t); assert.equal(count(h, 'preferences.json'), 0); await settings(h);
  assert.equal(h.field('自动增量更新').props.checked, false); assert.equal(h.field('自动增量更新').props.role, 'switch');
  assert.match(text(h.find(node => node.type === 'p' && text(node).startsWith('默认关闭。'))), /默认关闭。.*已分析过的工作区/);
  assert.doesNotMatch(h.text, /待复核/);
  assert.equal(h.field('提供商').props.value, 'route-a'); assert.equal(h.field('模型').props.value, 'model-a'); assert.equal(h.field('推理档位').props.value, 'medium');
  await h.check('跟随 DSH 默认模型', false); await h.change('推理档位', 'low'); await h.check('自动增量更新', true); await h.click('保存设置');
  assert.deepEqual(JSON.parse(h.pending('settings.json').options.body), { provider: 'route-a', model: 'model-a', reasoningEffort: 'low' });
  assert.equal(h.pending('preferences.json'), undefined, 'preference mutation waits for model validation'); await save(h, true);
  assert.equal(h.find(node => node.props['data-yuanwei-settings']), undefined); assert.ok(h.text.includes('模型设置已保存')); assert.equal(modelCalls(h).length, 0);
});

test('T58 missing preferences are off; following defaults POSTs empty model selection and no budget fields', async t => {
  const h = await ready(t); await settings(h, catalog(), {});
  assert.equal(h.field('自动增量更新').props.checked, false); assert.equal(h.field('跟随 DSH 默认模型').props.checked, true);
  for (const label of ['提供商', '模型', '推理档位']) assert.equal(h.field(label).props.disabled, true);
  assert.equal(h.nodes.some(node => node.type === 'input' && node.props.type === 'number'), false); assert.doesNotMatch(h.text, /预算|¥/); assert.match(h.text, /此开关会产生模型费用/);
  await h.click('保存设置'); assert.deepEqual(JSON.parse(h.pending('settings.json').options.body), {}); await save(h); assert.equal(modelCalls(h).length, 0);
});

test('T58 model default/custom semantics survive and auto-update draft is retained', async t => {
  const h = await ready(t), payload = catalog(); payload.settings = { provider: 'route-b', model: 'model-b' }; await settings(h, payload, { autoIncrementalUpdate: true });
  assert.equal(h.field('跟随 DSH 默认模型').props.checked, false); assert.equal(h.field('模型').props.value, 'model-b');
  await h.check('跟随 DSH 默认模型', true); assert.equal(h.field('模型').props.value, 'model-a'); assert.equal(h.field('自动增量更新').props.checked, true);
  await h.click('保存设置'); assert.deepEqual(JSON.parse(h.pending('settings.json').options.body), {}); await save(h, true);
  const updated = catalog(); updated.catalog.default.reasoningEffort = 'low'; await settings(h, updated, { autoIncrementalUpdate: true }); await h.check('跟随 DSH 默认模型', false);
  for (const label of ['提供商', '模型', '推理档位']) assert.equal(h.field(label).props.disabled, false);
  assert.equal(h.field('推理档位').props.value, 'low'); await h.click('保存设置');
  assert.deepEqual(JSON.parse(h.pending('settings.json').options.body), { provider: 'route-a', model: 'model-a', reasoningEffort: 'low' });
});

test('T58 changing provider drops incompatible reasoning and shows partial catalog failures', async t => {
  const h = await ready(t), payload = catalog(); payload.catalog.failures = [{ id: 'offline', name: 'Offline route', message: 'Catalog unavailable' }]; await settings(h, payload);
  assert.match(h.text, /Offline route: Catalog unavailable/); await h.check('跟随 DSH 默认模型', false); await h.change('提供商', 'route-b');
  assert.equal(h.field('模型').props.value, 'model-b'); assert.equal(h.find(node => node.props['aria-label'] === '推理档位'), undefined);
  await h.click('保存设置'); assert.deepEqual(JSON.parse(h.pending('settings.json').options.body), { provider: 'route-b', model: 'model-b' });
});

test('T58 invalid model save never writes preferences; errors preserve graph and unknown IDs cannot save', async t => {
  const h = await ready(t), frame = h.find(node => node.type === 'iframe'); await settings(h); await h.check('自动增量更新', true); await h.click('保存设置');
  await h.reply('settings.json', { error: 'Settings fixture failure' }, 500); assert.equal(h.pending('preferences.json'), undefined);
  assert.ok(h.text.includes('Settings fixture failure')); assert.equal(h.find(node => node.type === 'iframe').props.srcDoc, frame.props.srcDoc);
  await h.click('取消'); const payload = catalog(); payload.settings = { provider: 'missing', model: 'missing' }; await settings(h, payload);
  assert.equal(h.button('保存设置').props.disabled, true); assert.ok(h.text.includes('当前模型不在可用目录中'));
});

test('T58 preferences are workspace scoped and settings navigation aborts both reads and saves', async t => {
  const h = await ready(t); await h.click('设置'); const read = h.pending('settings.json'), pref = h.pending('preferences.json'); await h.key('Escape');
  assert.equal(read.options.signal.aborted, true); assert.equal(pref.options.signal.aborted, true);
  await settings(h, catalog(), { autoIncrementalUpdate: true }); await h.click('保存设置'); const post = h.pending('settings.json'); await h.click('取消'); assert.equal(post.options.signal.aborted, true);
  await h.click('设置'); const old = h.pending('preferences.json'); await h.change('当前 DSH 工作区', 'b'); assert.equal(old.options.signal.aborted, true);
  await h.reply('status.json', current({ root: '/fixture/b' })); await h.reply('view.html', '<title>B</title>'); await settings(h);
  assert.equal(h.field('自动增量更新').props.checked, false); assert.equal(new URL(h.calls.filter(call => resource(call) === 'preferences.json').at(-1).url, 'https://fixture.invalid').searchParams.get('workspace'), 'b');
  assert.equal(modelCalls(h).length, 0);
});

test('T58 settings read/preference failures are retryable and empty catalogs cannot save custom IDs', async t => {
  const h = await ready(t); await h.click('设置'); const sibling = h.pending('settings.json'); await h.reply('preferences.json', { error: 'Preference fixture failure' }, 503);
  assert.equal(sibling.options.signal.aborted, true); assert.equal(sibling.pending, false);
  assert.ok(h.text.includes('Preference fixture failure')); await h.click('重试面板');
  await h.reply('settings.json', { settings: {}, catalog: { groups: [], failures: [] } }); await h.reply('preferences.json', { autoUpdate: false });
  assert.ok(h.text.includes('没有可用模型')); await h.check('跟随 DSH 默认模型', false); assert.equal(h.button('保存设置').props.disabled, true);
});

test('T58 start reads safe preview and exact single confirmation; duplicate confirm posts analyze once', async t => {
  const h = await ready(t), frame = h.find(node => node.type === 'iframe'); await h.click('重新分析');
  assert.equal(count(h, 'analysis-preview.json'), 1); assert.equal(modelCalls(h).length, 0); assert.equal(h.find(node => node.props['data-yuanwei-analysis-confirm']).props.disabled, true);
  await h.reply('analysis-preview.json', preview()); assert.equal(text(h.find(node => node.props['data-yuanwei-analysis-confirmation'])), '将对 /fixture/a 当前提交 aaaaaaa 做全量分析，会调用 所选模型 生成功能树');
  assert.doesNotMatch(h.text, /费用上限|预算金额|sourceBytes|¥/);
  const twice = h.find(node => node.props['data-yuanwei-analysis-confirm']).props.onClick; twice(); twice(); await h.flush();
  assert.equal(count(h, 'analyze'), 1); assert.equal(h.pending('analyze').options.method, 'POST'); assert.deepEqual(JSON.parse(h.pending('analyze').options.body), { confirmation: preview().confirmation });
  await h.reply('analyze', current({ analysis: analysis() }), 202); assert.ok(h.find(node => node.props['data-yuanwei-analysis-progress']));
  assert.equal(h.find(node => node.props['data-yuanwei-analysis-preview']), undefined); assert.equal(h.button('分析中').props.disabled, true);
  assert.equal(h.find(node => node.type === 'iframe').props.srcDoc, frame.props.srcDoc); assert.equal(count(h, 'ai-estimate.json'), 0); assert.equal(count(h, 'ai-generate'), 0);
});

test('T58 preview error/retry/cancel/Escape never starts or cancels analysis', async t => {
  const h = await ready(t); await h.click('重新分析'); await h.reply('analysis-preview.json', { error: 'Preview fixture failure' }, 503);
  assert.ok(h.text.includes('Preview fixture failure')); await h.click('重试面板'); const retry = h.pending('analysis-preview.json'); await h.key('Escape'); assert.equal(retry.options.signal.aborted, true);
  await h.click('重新分析'); const next = h.pending('analysis-preview.json'); await h.click('取消'); assert.equal(next.options.signal.aborted, true);
  await h.click('重新分析'); await h.reply('analysis-preview.json', preview()); const detached = h.find(node => node.props['data-yuanwei-analysis-confirm']).props.onClick; await h.key('Escape'); detached(); await h.flush();
  assert.equal(modelCalls(h).length, 0); assert.equal(count(h, 'analysis-cancel'), 0);
});

test('T58 incomplete, cross-root and stale-HEAD previews fail closed', async t => {
  for (const value of [preview({ root: '/wrong' }), preview({ commit: 'b'.repeat(40) }), preview({ modelName: '' }), preview({ confirmation: {} })]) {
    const h = await ready(t); await h.click('重新分析'); await h.reply('analysis-preview.json', value);
    assert.equal(h.find(node => node.props['data-yuanwei-analysis-confirm']).props.disabled, true); assert.ok(h.text.includes('未调用模型')); assert.equal(modelCalls(h).length, 0);
  }
});

test('T58 new desiredCommit invalidates detached confirmation even when old result is unchanged', async t => {
  const h = await ready(t); await h.click('重新分析'); await h.reply('analysis-preview.json', preview()); const detached = h.find(node => node.props['data-yuanwei-analysis-confirm']).props.onClick;
  await h.advance(2000); await h.reply('status.json', current({ desiredCommit: 'b'.repeat(40) }));
  assert.equal(h.find(node => node.props['data-yuanwei-analysis-preview']), undefined); detached(); await h.flush(); assert.equal(modelCalls(h).length, 0);
  assert.match(h.text, /有新提交 · 待增量分析 · bbbbbbb/); assert.equal(h.find(node => node.type === 'iframe').props.srcDoc.includes('retained graph'), true);
});

test('T58 four phases show determinate percentage or spinner and locally advancing elapsed time', async t => {
  const h = await ready(t, current({ analysis: analysis({ stage: 'ai', stageIndex: 1, percent: null }) }));
  const progress = () => h.find(node => node.type === 'progress'); assert.equal(Object.hasOwn(progress().props, 'value'), false); assert.ok(h.find(node => node.props.className === 'yuanwei-spinner'));
  for (const label of ['代码解析', 'AI 生成功能树', '程序核对 + 文档关联', '生成页面']) assert.ok(h.text.includes(label));
  assert.match(h.text, /已用时间 3s/);
  assert.equal(h.find(node => node.props.className === 'yuanwei-status-label').props['aria-live'], 'off');
  const heading = h.find(node => node.props.className === 'yuanwei-progress-heading');
  assert.doesNotMatch(text(nodes(heading).find(node => node.props.role === 'status')), /已用时间/);
  assert.equal(nodes(heading).find(node => node.props['aria-live'] === 'off').children[0], ' · 已用时间 3s');
  await h.advance(4000); assert.match(h.text, /已用时间 4s/);
  await h.reply('status.json', current({ analysis: analysis({ stage: 'verify', stageIndex: 2, percent: 60, elapsedMs: 7000 }) }));
  assert.equal(progress().props['aria-valuetext'], '程序核对 + 文档关联 60%'); assert.equal(progress().props.value, 60);
  assert.equal(h.find(node => node.type === 'li' && node.props['aria-current'] === 'step').props.key, 'verify'); assert.equal(modelCalls(h).length, 0);
});

test('T58 dedicated progress cancel posts once, Escape does not cancel and prior graph remains', async t => {
  const h = await ready(t, current({ analysis: analysis({ stage: 'ai', stageIndex: 1 }) })), frame = h.find(node => node.type === 'iframe');
  await h.key('Escape'); assert.equal(count(h, 'analysis-cancel'), 0); const twice = h.button('取消分析').props.onClick; twice(); twice(); await h.flush();
  assert.equal(count(h, 'analysis-cancel'), 1); assert.deepEqual(JSON.parse(h.pending('analysis-cancel').options.body), {}); assert.ok(h.text.includes('正在取消'));
  await h.reply('analysis-cancel', current({ analysis: analysis({ state: 'cancelled' }) }), 202);
  assert.ok(h.text.includes('分析已取消')); assert.equal(h.button('重新分析').props.disabled, false); assert.equal(h.find(node => node.type === 'iframe').props.srcDoc, frame.props.srcDoc);
});

test('T58 request and failed-stage errors keep the previous graph and never create an outer usage block', async t => {
  const h = await ready(t), frame = h.find(node => node.type === 'iframe'); await confirm(h); await h.reply('analyze', { error: 'Request fixture failure' }, 500);
  assert.ok(h.text.includes('Request fixture failure')); assert.ok(h.text.includes('保留上次成功结果')); assert.equal(h.find(node => node.type === 'iframe').props.srcDoc, frame.props.srcDoc);
  await h.advance(2000); await h.reply('status.json', current({ analysis: analysis({ state: 'failed', stage: 'verify', error: { stage: 'verify', message: 'Verifier fixture failure' }, usage: { model: 'model-a', inputTokens: 500, outputTokens: 100 } }) }));
  assert.match(h.text, /程序核对 \+ 文档关联失败/); assert.ok(h.text.includes('Verifier fixture failure')); assert.equal(h.find(node => node.type === 'iframe').props.srcDoc, frame.props.srcDoc);
  const alert = h.nodes.filter(node => node.props.role === 'alert').map(text).join('\n');
  assert.match(alert, /Verifier fixture failure/); assert.doesNotMatch(alert, /Request fixture failure/);
  assert.equal(h.find(node => node.props['data-yuanwei-analysis-usage']), undefined);
});

test('T58 successful completion displays analyzed commit/duration and refreshes the graph once', async t => {
  const h = await ready(t, current({ analysis: analysis({ stage: 'render', stageIndex: 3, percent: 90 }) })); await h.advance(2000);
  await h.reply('status.json', current({ graphVersion: '2', durationMs: 8450, analysis: analysis({ state: 'ready', elapsedMs: 8450, finishedAt: 8450 }) }));
  assert.match(h.text, /已分析 · aaaaaaa · 8s/); assert.equal(h.find(node => node.props['data-yuanwei-analysis-progress']), undefined); await h.reply('view.html', '<title>completed</title>');
  const views = count(h, 'view.html'); await h.advance(2000); await h.reply('status.json', current({ graphVersion: '2', durationMs: 8450, analysis: analysis({ state: 'ready', elapsedMs: 8450, finishedAt: 8450 }) }));
  assert.equal(count(h, 'view.html'), views); assert.equal(modelCalls(h).length, 0);
});

test('T58 new HEAD defaults to an explicit start prompt while old graph remains; autoUpdate true is not a model call', async t => {
  const h = await ready(t); const frame = h.find(node => node.type === 'iframe'); await h.advance(2000); await h.reply('status.json', current({ desiredCommit: 'b'.repeat(40) }));
  assert.match(h.text, /有新提交 · 待增量分析 · bbbbbbb/); assert.equal(h.find(node => node.type === 'iframe').props.srcDoc, frame.props.srcDoc); assert.equal(modelCalls(h).length, 0);
  await h.advance(2000); await h.reply('status.json', current({ desiredCommit: 'b'.repeat(40), autoUpdate: true })); assert.equal(modelCalls(h).length, 0); assert.equal(count(h, 'analysis-preview.json'), 0);
});

test('T64 terminal canceled or failed outcomes remain visible across new HEAD without starting analysis', async t => {
  for (const state of ['cancelled', 'failed']) {
    const h = await ready(t, current({ desiredCommit: 'b'.repeat(40), analysis: analysis({ state, stage: 'verify', error: state === 'failed' ? { stage: 'verify', message: 'Earlier failure' } : null }) }));
    assert.match(text(h.find(node => node.props.className === 'yuanwei-status-label')), state === 'failed' ? /Earlier failure/ : /分析已取消.*用户取消或任务已中断/);
    assert.equal(modelCalls(h).length, 0); assert.equal(count(h, 'analysis-preview.json'), 0);
  }
});

test('T58 raw usage exists only as one line inside status details and partial usage is omitted', async t => {
  const usage = { model: 'gpt-6-luna', inputTokens: 20247, outputTokens: 2758 }, h = await ready(t, current({ analysis: analysis({ state: 'ready', usage }) }));
  assert.equal(h.find(node => node.props['data-yuanwei-analysis-usage']), undefined); summary(h).props.onClick(); await h.flush();
  assert.equal(h.nodes.filter(node => node.props['data-yuanwei-analysis-usage']).length, 1); assert.match(text(h.find(node => node.props['data-yuanwei-analysis-usage'])), /本次用 GPT-6 Luna · 输入2.0万 \/ 输出2.8千 tokens/);
  assert.equal(h.nodes.some(node => node.type === 'pre'), false); await h.advance(2000); await h.reply('status.json', current({ analysis: analysis({ state: 'ready', usage: { inputTokens: 8 } }) }));
  assert.equal(h.find(node => node.props['data-yuanwei-analysis-usage']), undefined);
  const en = harness(t, 'en'); await en.mount(); await en.reply('status.json', current({ analysis: analysis({ state: 'ready', usage }) })); await en.reply('view.html', '<title>English</title>'); summary(en).props.onClick(); await en.flush();
  assert.match(text(en.find(node => node.props['data-yuanwei-analysis-usage'])), /This run used GPT-6 Luna · input 20.2K \/ output 2.8K tokens/);
});

test('T58 a current run without complete usage never falls back to historical AI usage', async t => {
  for (const usage of [undefined, { inputTokens: 8 }]) {
    const h = await ready(t, current({ analysis: analysis({ state: 'ready', usage }), ai: { runId: 'old-run', model: 'gpt-6-luna', usage: { inputTokens: 20247, outputTokens: 2758 } } }));
    summary(h).props.onClick(); await h.flush();
    assert.equal(h.find(node => node.props['data-yuanwei-analysis-usage']), undefined);
    assert.doesNotMatch(h.text, /本次用|2\.0万|2\.8千/);
    assert.equal(modelCalls(h).length, 0);
  }
});

test('T58 workspace navigation aborts previews/acknowledgments but never silently cancels a host run', async t => {
  const h = await ready(t); await h.click('重新分析'); const read = h.pending('analysis-preview.json'); await h.change('当前 DSH 工作区', 'b'); assert.equal(read.options.signal.aborted, true);
  await h.reply('status.json', current({ root: '/fixture/b' })); await h.reply('view.html', '<title>B</title>'); await confirm(h, preview({ root: '/fixture/b' })); const post = h.pending('analyze');
  await h.change('当前 DSH 工作区', 'a'); assert.equal(post.options.signal.aborted, true); await h.reply('status.json', current()); await h.reply('view.html', '<title>A</title>');
  assert.equal(h.find(node => node.props['data-yuanwei-analysis-progress']), undefined); assert.equal(h.button('重新分析').props.disabled, false); assert.equal(count(h, 'analysis-cancel'), 0);
});

test('T58 delayed bodies from canceled reads and previous owners never reopen dialogs or leak status', async t => {
  const h = await ready(t); await h.click('设置'); const old = h.pending('settings.json'); let release; old.jsonBody = new Promise(resolve => { release = resolve; }); await h.reply('settings.json', catalog()); await h.key('Escape');
  release(catalog()); await h.flush(); assert.equal(h.find(node => node.props['data-yuanwei-settings']), undefined);
  await h.click('重新分析'); const read = h.pending('analysis-preview.json'); let releasePreview; read.jsonBody = new Promise(resolve => { releasePreview = resolve; }); await h.reply('analysis-preview.json', preview());
  await h.change('当前 DSH 工作区', 'b'); await h.reply('status.json', current({ root: '/fixture/b' })); await h.reply('view.html', '<title>B</title>'); releasePreview(preview()); await h.flush(); assert.equal(h.find(node => node.props['data-yuanwei-analysis-preview']), undefined);
  await confirm(h, preview({ root: '/fixture/b' })); const post = h.pending('analyze'); let releasePost; post.jsonBody = new Promise(resolve => { releasePost = resolve; }); await h.reply('analyze', current(), 202);
  await h.change('当前 DSH 工作区', 'a'); await h.reply('status.json', current()); await h.reply('view.html', '<title>A</title>'); releasePost(current({ root: '/fixture/b', analysis: analysis() })); await h.flush();
  assert.equal(h.find(node => node.props['data-yuanwei-analysis-progress']), undefined); assert.ok(h.find(node => node.type === 'iframe').props.srcDoc.includes('<title>A</title>'));
});

test('T58 polls begun before or during actions cannot erase accepted running state or errors', async t => {
  const h = await ready(t); await h.advance(2000); const old = h.pending('status.json'); await confirm(h); await h.reply('analyze', current({ analysis: analysis({ stage: 'ai' }) }), 202);
  old.reply(current()); await h.flush(); assert.ok(h.find(node => node.props['data-yuanwei-analysis-progress']));
  await h.click('取消分析'); await h.advance(2000); const during = h.pending('status.json'); await h.reply('analysis-cancel', { error: 'Cancel fixture failure' }, 500); during.reply(current()); await h.flush();
  assert.ok(h.text.includes('Cancel fixture failure')); assert.ok(h.find(node => node.props['data-yuanwei-analysis-progress']));
});

test('T58 details and dialogs never stack and only the owned iframe can dismiss/focus them', async t => {
  const h = await ready(t), source = {}; h.find(node => node.type === 'iframe').props.ref.current = { contentWindow: source };
  let settingsFocus = 0, analysisFocus = 0; h.button('设置').props.ref.current = { focus() { settingsFocus++; } }; h.button('重新分析').props.ref.current = { focus() { analysisFocus++; } };
  await h.click('设置'); const settingsRead = h.pending('settings.json'), data = { source: 'yuanwei-viewer', type: 'dismiss-status', reason: 'escape' };
  await h.emit('message', { source: {}, data }); assert.ok(h.find(node => node.props['data-yuanwei-settings'])); await h.emit('message', { source, data }); assert.equal(settingsRead.options.signal.aborted, true); assert.equal(settingsFocus, 1);
  await h.click('重新分析'); const read = h.pending('analysis-preview.json'); await h.emit('message', { source, data }); assert.equal(read.options.signal.aborted, true); assert.equal(analysisFocus, 1);
  await h.click('设置'); summary(h).props.onClick(); await h.flush(); assert.equal(h.find(node => node.props['data-yuanwei-settings']), undefined); assert.ok(h.find(node => node.props.id === 'yuanwei-status-details'));
});

test('T58c same-commit reuse confirms without a model identity or model catalog request', async t => {
  const h = await ready(t); await h.click('重新分析'); await h.reply('analysis-preview.json', reusePreview());
  assert.match(text(h.find(node => node.props['data-yuanwei-analysis-confirmation'])), /代码与上次分析相同.*不调用模型/);
  assert.doesNotMatch(text(h.find(node => node.props['data-yuanwei-analysis-confirmation'])), /会调用|Model A|null/);
  assert.equal(count(h, 'settings.json'), 0); assert.equal(count(h, 'analyze'), 0);
  await h.confirm(); assert.deepEqual(JSON.parse(h.pending('analyze').options.body), { confirmation: reusePreview().confirmation });
  assert.equal(count(h, 'ai-generate'), 0);
});

test('T58c regenerate is a secondary settings entry, forwards only its fixed intent and requires confirmation', async t => {
  const h = await ready(t); assert.equal(h.find(node => node.props['data-yuanwei-regenerate-features']), undefined);
  await settings(h); await h.click('重新生成功能树');
  assert.equal(new URL(h.pending('analysis-preview.json').url, 'https://fixture.invalid').searchParams.get('regenerate'), '1');
  assert.equal(count(h, 'analyze'), 0); assert.equal(h.find(node => node.props['data-yuanwei-settings']), undefined);
  await h.reply('analysis-preview.json', regeneratePreview()); assert.match(text(h.find(node => node.props['data-yuanwei-analysis-confirmation'])), /调用 所选模型 重新生成功能树/);
  await h.confirm(); assert.deepEqual(JSON.parse(h.pending('analyze').options.body), { confirmation: regeneratePreview().confirmation });
});

test('T58c regenerate retry preserves intent and rejects a silent downgrade to reuse', async t => {
  const h = await ready(t); await settings(h); await h.click('重新生成功能树');
  await h.reply('analysis-preview.json', { error: 'Regenerate preview failure' }, 503); await h.click('重试面板');
  assert.equal(new URL(h.pending('analysis-preview.json').url, 'https://fixture.invalid').searchParams.get('regenerate'), '1');
  await h.reply('analysis-preview.json', reusePreview()); assert.equal(h.find(node => node.props['data-yuanwei-analysis-confirm']).props.disabled, true); assert.equal(count(h, 'analyze'), 0);
});

test('T58c confirmation binds the canonical root even when another checkout has the same commit', async t => {
  const missingRoot = { ...preview().confirmation }; delete missingRoot.root;
  for (const confirmation of [missingRoot, { ...preview().confirmation, root: '/fixture/same-commit-clone' }]) {
    const h = await ready(t); await h.click('重新分析'); await h.reply('analysis-preview.json', preview({ confirmation }));
    assert.equal(h.find(node => node.props['data-yuanwei-analysis-confirm']).props.disabled, true);
    assert.equal(count(h, 'analyze'), 0); await h.dispose();
  }
});

test('T58c contradictory or unidentified no-call plans fail closed', async t => {
  const missingTree = reusePreview(); delete missingTree.confirmation.existingTree;
  for (const value of [missingTree, preview({ willCallModel: false }), reusePreviewWithPaidFlag(), preview({ featureMode: 'arbitrary' })]) {
    const h = await ready(t); await h.click('重新分析'); await h.reply('analysis-preview.json', value);
    assert.equal(h.find(node => node.props['data-yuanwei-analysis-confirm']).props.disabled, true); assert.equal(count(h, 'analyze'), 0);
  }
  function reusePreviewWithPaidFlag() { return { ...reusePreview(), willCallModel: true }; }
});

test('T58c reuse phase truthfully says no model and only affected features pending update', async t => {
  const h = await ready(t, current({ analysis: analysis({ stage: 'ai', stageIndex: 1, willCallModel: false, hasFeatureTree: true, featureMode: 'reuse', codePublished: true }) }));
  assert.match(text(h.find(node => node.type === 'ol')), /2\. 沿用已有功能树（不调用模型）/);
  assert.equal(h.find(node => node.type === 'progress').props['aria-label'], '沿用已有功能树（不调用模型）');
  assert.ok(h.find(node => node.props['data-yuanwei-code-published']));
  summary(h).props.onClick(); await h.flush(); assert.ok(h.find(node => node.props['data-yuanwei-no-model-call'])); assert.equal(h.find(node => node.props['data-yuanwei-analysis-usage']), undefined);
  await h.advance(2000); await h.reply('status.json', current({ analysis: analysis({ state: 'ready', willCallModel: false, featureMode: 'reuse', codePublished: true, issues: [{ featureId: 'feature-b', code: 'BINDING_MISSING', message: 'binding method removed' }] }) }));
  assert.match(text(summary(h)), /部分功能待更新/); assert.match(text(h.find(node => node.props['data-yuanwei-verification-issues'])), /feature-b.*binding method removed/);
});

test('T58c a published graph refreshes during AI and is not replaced by an AI verification failure', async t => {
  const h = await ready(t, current({ analysis: analysis({ stage: 'parse' }) })); await h.advance(2000);
  await h.reply('status.json', current({ graphVersion: 'new-code', analysis: analysis({ stage: 'ai', stageIndex: 1, codePublished: true, willCallModel: true }) }));
  await h.reply('view.html', '<title>new code graph</title><p>six fixture tables</p>'); const document = h.find(node => node.type === 'iframe').props.srcDoc;
  assert.match(document, /six fixture tables/); await h.advance(2000);
  await h.reply('status.json', current({ graphVersion: 'new-code', analysis: analysis({ state: 'failed', stage: 'verify', codePublished: true, repairAttempted: true, issues: [{ featureId: 'feature-a', title: 'Owner registration', code: 'CODE_EVIDENCE', message: 'line is outside the bound method' }], usage: { model: 'model-a', inputTokens: 140, outputTokens: 40 }, error: { stage: 'verify', message: 'Feature verification rejected' } }) }));
  assert.equal(h.find(node => node.type === 'iframe').props.srcDoc, document);
  assert.match(text(summary(h)), /功能树生成未通过核对，可重试.*代码图已更新/);
  assert.match(h.nodes.filter(node => node.props.role === 'alert').map(text).join(''), /已发布的代码图不受影响/);
  summary(h).props.onClick(); await h.flush();
  assert.match(text(h.find(node => node.props['data-yuanwei-verification-issues'])), /feature-a.*Owner registration.*line is outside the bound method.*CODE_EVIDENCE/);
  assert.match(text(h.find(node => node.props['data-yuanwei-analysis-usage'])), /输入140 \/ 输出40 tokens/); assert.ok(h.find(node => node.props['data-yuanwei-repair-attempted']));
});

test('T58c cancellation after code publication reports the updated code is retained', async t => {
  const h = await ready(t, current({ analysis: analysis({ state: 'cancelled', codePublished: true }) }));
  assert.match(text(summary(h)), /分析已取消 · 保留已更新代码图/); assert.doesNotMatch(text(summary(h)), /保留上次成功结果/);
});

test('T58d verification details group concrete Chinese issues by feature and preserve exact numbered positions', async t => {
  const issues = [
    { featureId: 'f_00000001', featureIndex: 0, code: 'BINDING_NODE_MISSING', bindingIndex: 0, message: '第 1 项绑定未找到对应方法。', expected: '当前生产代码中的方法', actual: '索引中没有该绑定方法', path: '/features/0/bindings/0' },
    { featureId: 'f_00000002', featureIndex: 1, code: 'CODE_EVIDENCE_REQUIRED', statementIndex: 0, message: '缺少生产代码依据。', expected: '至少一条合法代码依据', actual: '有效代码依据为 0 条' },
    { featureId: 'f_00000001', featureIndex: 0, code: 'EVIDENCE_SCOPE', statementIndex: 1, evidenceIndex: 2, message: '依据不在绑定方法范围内。', expected: '引用完整位于绑定方法范围内', actual: '引用超出实现范围', actualRange: { startLine: 21, endLine: 24 } },
    { featureId: null, code: 'SOURCE_COMMIT', message: '功能树来源提交不一致。', expected: '当前提交', actual: '来源提交不同' },
    { featureId: null, featureIndex: 4, code: 'FEATURE_ID_INVALID', message: '该功能 ID 格式不正确。', expected: '固定格式功能 ID', actual: 'ID 格式无效' },
  ];
  const h = await ready(t, current({ analysis: analysis({ state: 'ready', issues }) })); summary(h).props.onClick(); await h.flush();
  const groups = h.nodes.filter(node => node.props['data-yuanwei-issue-group']); assert.equal(groups.length, 4);
  const first = groups.find(node => node.props['data-yuanwei-issue-group'] === 'f_00000001');
  assert.match(text(first), /第 1 项功能.*f_00000001/); assert.equal(nodes(first).filter(node => node.type === 'li').length, 2);
  assert.match(text(first), /绑定 1.*期望：.*当前生产代码中的方法.*实际：.*索引中没有该绑定方法/);
  assert.match(text(first), /陈述 2 · 依据 3.*引用超出实现范围.*行 21–24/);
  assert.ok(groups.some(node => /整棵功能树/.test(text(node)))); assert.ok(groups.some(node => /第 5 项功能/.test(text(node))));
  assert.equal(count(h, 'analyze'), 0);
});

test('T58d historical English scope records are identified in Chinese without inventing fresh verification', async t => {
  const h = await ready(t, current({ analysis: analysis({ state: 'ready', issues: [
    { featureId: 'f_00000005', code: 'IMPLEMENTATION_SCOPE', message: 'The indexed implementation range could not be resolved safely.', path: '/features/4/bindings' },
    { featureId: 'f_00000001', code: 'CHILD_PENDING', message: 'A descendant feature needs repair; preserve unaffected siblings.', path: '/features/0' },
  ] }) })); summary(h).props.onClick(); await h.flush();
  const details = text(h.find(node => node.props['data-yuanwei-verification-issues']));
  assert.match(details, /历史核对记录.*再次开始分析后将按当前规则重新核对/); assert.match(details, /父级汇总/);
  assert.doesNotMatch(details, /The indexed|A descendant/); assert.equal(count(h, 'analyze'), 0);
});

test('T58d regenerate is discoverable in status details and remains explicit paid confirmation', async t => {
  const h = await ready(t); summary(h).props.onClick(); await h.flush();
  const entry = h.find(node => node.props['data-yuanwei-regenerate-origin'] === 'details'); assert.ok(entry);
  assert.match(h.text, /设置 → 功能树 → 重新生成功能树/); assert.equal(count(h, 'analyze'), 0);
  await h.click('重新生成功能树'); assert.equal(h.find(node => node.props.id === 'yuanwei-status-details'), undefined);
  assert.equal(new URL(h.pending('analysis-preview.json').url, 'https://fixture.invalid').searchParams.get('regenerate'), '1');
  await h.reply('analysis-preview.json', regeneratePreview()); assert.match(text(h.find(node => node.props['data-yuanwei-analysis-confirmation'])), /调用 所选模型 重新生成功能树/);
  assert.equal(count(h, 'analyze'), 0); await h.confirm(); assert.equal(count(h, 'analyze'), 1);
});

test('T58d malformed optional issue facts do not crash or masquerade as valid line ranges', async t => {
  const h = await ready(t, current({ analysis: analysis({ state: 'ready', issues: [null, 2, { featureId: 'f_00000001', featureIndex: -1, bindingIndex: -1, code: 'EVIDENCE_SCOPE', message: '依据范围无效。', expected: { not: 'text' }, actualRange: { startLine: 20, endLine: 1 }, path: '/features/2/statements/0' }] }) }));
  summary(h).props.onClick(); await h.flush(); assert.equal(h.find(node => node.props['data-yuanwei-error']), undefined);
  const details = text(h.find(node => node.props['data-yuanwei-verification-issues'])); assert.match(details, /第 3 项功能.*陈述 1/); assert.doesNotMatch(details, /行 20–1|\[object Object\]|绑定 0/);
});

test('T70 settings exposes exactly one default-off switch and hides experimental controls', async t => {
 const h=await ready(t);await settings(h);assert.equal(h.field('自动增量更新').props.checked,false);assert.equal(h.nodes.filter(n=>n.props.role==='switch').length,1);assert.equal(h.find(n=>n.props['aria-label']==='自动更新功能（调用模型）'),undefined);assert.equal(h.find(n=>String(n.props['aria-label']??'').startsWith('增量引擎')),undefined);
 await h.check('自动增量更新',true);await h.click('保存设置');await h.reply('settings.json',catalog());assert.deepEqual(JSON.parse(h.pending('preferences.json').options.body),{autoIncrementalUpdate:true});assert.equal(count(h,'analyze'),0);
});

test('T61 pending details expose method reason and scoped paid update confirmation', async t => {
  const h = await ready(t, current({ analysis: analysis({ state: 'ready', featurePendingCount: 1, featureSummary: { ownPending: 1, descendantPending: 2 }, pendingFeatures: [{ id: 'f_leaf0001', changedMethods: ['java:C#one()'], reasons: ['方法内容变化：java:C#one()'] }], computation: { path: 'full', elapsedMs: 1200 } }) }));
  summary(h).props.onClick(); await h.flush(); assert.match(h.text, /方法内容变化：java:C#one\(\)/); assert.match(h.text, /实际计算路径：全量计算代码图/); assert.match(h.text, /待更新 自身 1 · 下级连带 2/);
  await h.click('更新待更新功能（调用模型）'); assert.equal(new URL(h.pending('analysis-preview.json').url, 'https://fixture.invalid').searchParams.get('update'), '1'); assert.equal(count(h, 'analyze'), 0);
  const value = preview({ featureMode: 'update' }); value.confirmation.featureMode = 'update';
  await h.reply('analysis-preview.json', value); assert.match(text(h.find(node => node.props['data-yuanwei-analysis-confirmation'])), /仅更新待更新功能.*其余说明保持不变/);
  await h.confirm(); assert.equal(JSON.parse(h.pending('analyze').options.body).confirmation.featureMode, 'update');
});

test('T61 published code baseline permits zero-model incremental confirmation after failed feature generation', async t => {
  const h = await ready(t); await h.click('重新分析'); const value = reusePreview(); delete value.confirmation.existingTree; value.confirmation.codeBaseline = 'build-previous:' + 'a'.repeat(40);
  await h.reply('analysis-preview.json', value); assert.equal(h.find(node => node.props['data-yuanwei-analysis-confirm']).props.disabled, false); await h.confirm(); assert.equal(count(h, 'analyze'), 1); assert.equal(count(h, 'settings.json'), 0);
});

test('T58 unmount releases settings/preview/start/cancel requests, progress timers and listeners without late updates', async t => {
  for (const mode of ['settings', 'preview', 'start', 'cancel']) {
    const h = await ready(t, current({ analysis: analysis({ state: mode === 'cancel' ? 'running' : 'idle' }) }));
    if (mode === 'settings') await h.click('设置'); else if (mode === 'cancel') await h.click('取消分析'); else { await h.click('重新分析'); if (mode === 'start') { await h.reply('analysis-preview.json', preview()); await h.confirm(); } }
    const requests = h.calls.filter(call => call.pending); assert.ok(requests.length); await h.dispose();
    for (const request of requests) assert.equal(request.options.signal.aborted, true);
    assert.equal(h.timers.size, 0); assert.equal([...h.listeners.values()].reduce((sum, values) => sum + values.size, 0), 0); assert.equal(h.lateUpdates, 0);
  }
});


test('T64 busy primary and hover/focus progress are authoritative, actionable and survive closing details', async t => {
  const h = await ready(t, current({ ai: { state: 'idle' }, analysis: analysis({ stage: 'verify', stageIndex: 2, willCallModel: false, hasFeatureTree: false, computation: { path: 'full' } }) }));
  const primary = () => h.find(node => node.props['data-yuanwei-start-analysis']);
  const anchor = () => h.find(node => node.props['data-yuanwei-progress-anchor']);
  const popover = () => h.find(node => node.props['data-yuanwei-progress-popover']);
  assert.equal(text(primary()), '分析中'); assert.equal(primary().props.disabled, true); assert.equal(primary().props['aria-busy'], true);
  assert.ok(h.find(node => node.props['data-yuanwei-button-spinner']));
  primary().props.onClick(); await h.flush(); assert.equal(count(h, 'analysis-preview.json'), 0);
  anchor().props.onMouseEnter(); await h.flush(); let pop = popover(); assert.ok(pop); assert.equal(pop.props.role, 'region');
  assert.equal(nodes(pop).filter(node => node.type === 'li').length, 4); assert.equal(nodes(pop).find(node => node.props['aria-current'] === 'step').props.key, 'verify');
  assert.match(text(pop), /已用时间 3s/); assert.match(text(pop), /本次未调用模型/); assert.match(text(pop), /全量计算代码图/); assert.match(text(pop), /不生成功能树/); assert.doesNotMatch(text(pop), /沿用已有功能树/);
  assert.match(text(h.find(node => node.type === 'style')), /yuanwei-progress-anchor>\.yuanwei-primary:disabled\s*\{\s*pointer-events:none/);
  anchor().props.onMouseLeave(); await h.advance(100); popover().props.onMouseEnter(); await h.advance(200); assert.ok(popover());
  await h.key('Escape'); assert.equal(popover(), undefined); assert.equal(count(h, 'analysis-cancel'), 0); assert.equal(text(primary()), '分析中');
  anchor().props.onFocusCapture(); await h.flush(); assert.ok(popover());
  await h.advance(2000); await h.reply('status.json', current({ analysis: analysis({ willCallModel: false, hasFeatureTree: false, computation: { path: 'full', planned: true } }) }));
  assert.match(text(h.find(node => node.props['data-yuanwei-progress-computation'])), /代码图计算路径（计划）.*全量计算代码图/); assert.doesNotMatch(text(h.find(node => node.props['data-yuanwei-progress-computation'])), /实际/);
  await h.advance(2000); await h.reply('status.json', current({ analysis: analysis({ willCallModel: false, hasFeatureTree: false, computation: { path: 'experimental-shadow', engineMode: 'full', reason: 'small-project-full', shadow: { checked: false } } }) }));
  assert.match(text(h.find(node => node.props['data-yuanwei-progress-computation'])), /small-project-full.*本次走全量回退/);
  const cancel = nodes(popover()).find(node => node.props['data-yuanwei-cancel-origin'] === 'popover'); cancel.props.onClick(); await h.flush();
  assert.equal(count(h, 'analysis-cancel'), 1); await h.reply('analysis-cancel', current({ analysis: analysis({ state: 'cancelled', cancelReason: '用户取消分析' }) }), 202);
  assert.equal(popover(), undefined); assert.equal(text(primary()), '重新分析'); assert.equal(primary().props.disabled, false); assert.match(text(summary(h)), /分析已取消.*用户取消分析/);
});

test('T64 backend completion restores the button and failure/cancel reasons remain across repeated polls', async t => {
  const h = await ready(t, current({ analysis: analysis() }));
  await h.advance(2000); await h.reply('status.json', current({ desiredCommit: 'b'.repeat(40), analyzedCommit: 'b'.repeat(40), durationMs: 65000, analysis: analysis({ state: 'ready', elapsedMs: 65000, finishedAt: 65000 }) }));
  assert.equal(h.button('重新分析').props.disabled, false); assert.match(text(summary(h)), /已分析 · bbbbbbb/);
  for (const state of ['failed', 'cancelled']) {
    const result = current({ desiredCommit: 'c'.repeat(40), analysis: analysis({ state, cancelReason: '用户取消分析', error: state === 'failed' ? { stage: 'verify', message: 'Verifier fixture failure' } : null }) });
    for (let n = 0; n < 2; n++) { await h.advance(2000); await h.reply('status.json', result); assert.match(text(summary(h)), state === 'failed' ? /Verifier fixture failure/ : /用户取消分析/); }
    assert.equal(h.button('增量分析').props.disabled, false);
  }
  assert.equal(modelCalls(h).length, 0);
});

test('T64 a code-only baseline explicitly promises no new feature tree while a first generation remains paid', async t => {
  const h = await ready(t, current({ ai: { state: 'idle' } })); await h.click('重新分析');
  await h.reply('analysis-preview.json', preview({ willCallModel: false, modelName: null, featureMode: 'reuse', hasFeatureTree: false,
    confirmation: { root: '/fixture/a', commit: 'a'.repeat(40), featureMode: 'reuse', codeBaseline: 'build:a' } }));
  const message = text(h.find(node => node.props['data-yuanwei-analysis-confirmation']));
  assert.match(message, /只重算代码图.*不调用模型/); assert.match(message, /不调用模型/); assert.doesNotMatch(message, /沿用已有功能树/);
  await h.click('取消'); assert.equal(modelCalls(h).length, 0);
  const fresh = await ready(t, current({ ai: { state: 'idle' }, hasGraph: false, analyzedCommit: null })); await fresh.click('开始分析'); await fresh.reply('analysis-preview.json', preview({ hasFeatureTree: false }));
  assert.match(text(fresh.find(node => node.props['data-yuanwei-analysis-confirmation'])), /调用 所选模型 生成功能树/); assert.equal(modelCalls(fresh).length, 0);
});

test('T96 unavailable tree notice', async t => {
  const h = await ready(t, current({ hasFeatureTree: false, featureTreeUnavailable: true, ai: { state: 'failed' },
    analysis: analysis({ state: 'ready', featureWarning: '已有功能树未通过核对，请重新生成功能树' }) }));
  assert.match(text(summary(h)), /未通过核对/);
  assert.match(text(h.find(n => n.props['data-yuanwei-feature-empty'])), /重新生成功能树/);
  assert.doesNotMatch(h.text, /尚未生成功能树|无法连接按图寻源/);
  await h.click('重新分析');
  await h.reply('analysis-preview.json',preview({willCallModel:false,featureMode:'reuse',hasFeatureTree:false,
    confirmation:{root:'/fixture/a',commit:'a'.repeat(40),featureMode:'reuse',generateFeatures:false}}));
  assert.match(text(h.find(n=>n.props['data-yuanwei-analysis-confirmation'])),/只做代码解析/);
  assert.equal(h.find(n=>n.props['data-yuanwei-analysis-confirm']).props.disabled,false);
  await h.click('取消'); await h.click('重新生成功能树');
  await h.reply('analysis-preview.json',preview({featureMode:'regenerate',hasFeatureTree:false,
    confirmation:{...preview().confirmation,featureMode:'regenerate'},generationPlan:{mode:'scale',estimatedCalls:19},incrementalPlan:{estimatedCalls:19}}));
  assert.match(h.text,/预计模型调用次数: 19/); assert.match(h.text,/按上次代码规模粗估/);
  assert.equal(h.find(n=>n.props['data-yuanwei-analysis-confirm']).props.disabled,false);
  assert.equal(modelCalls(h).length, 0);
});

test('T65 no-tree confirmation defaults checked, names model and allows an explicit zero-model unchecked plan',async t=>{
 const h=await ready(t,current({hasFeatureTree:false,ai:{state:'idle'},analyzedCommit:null}));assert.match(text(summary(h)),/尚未生成功能树/);assert.equal(h.find(n=>n.props['data-yuanwei-generate-features']==='status'),undefined);assert.ok(h.find(n=>n.props['data-yuanwei-feature-empty']));
 await h.click('开始分析');const paid=preview({hasFeatureTree:false,generateFeatures:true,confirmation:{...preview().confirmation,generateFeatures:true}});await h.reply('analysis-preview.json',paid);
 let choice=h.find(n=>n.props['data-yuanwei-generate-choice']);assert.ok(choice);assert.equal(choice.props.checked,true);assert.match(choice.props['aria-label'],/会调用模型/);assert.match(h.text,/代码解析 \+ 调用 所选模型 生成功能树 \+ 程序核对/);assert.match(h.text,/取消勾选则只做代码解析/);assert.equal(modelCalls(h).length,0);
 choice.props.onChange({target:{checked:false}});await h.flush();assert.equal(new URL(h.pending('analysis-preview.json').url,'https://fixture.invalid').searchParams.get('generate'),'0');
 await h.reply('analysis-preview.json',preview({hasFeatureTree:false,generateFeatures:false,willCallModel:false,modelName:null,featureMode:'reuse',confirmation:{root:'/fixture/a',commit:'a'.repeat(40),featureMode:'reuse',generateFeatures:false}}));
 choice=h.find(n=>n.props['data-yuanwei-generate-choice']);assert.equal(choice.props.checked,false);assert.match(choice.props['aria-label'],/会调用模型/);assert.match(h.text,/未勾选：只做代码解析，不调用模型/);
 await h.confirm();assert.equal(JSON.parse(h.pending('analyze').options.body).confirmation.generateFeatures,false);await h.reply('analyze',current({hasFeatureTree:false,ai:{state:'idle'},analysis:analysis({willCallModel:false,hasFeatureTree:false})}),202);assert.match(h.text,/本次未调用模型|不调用模型/);
});
test('T65 existing tree never offers the generation checkbox; empty-state generation still requires paid confirmation',async t=>{
 const h=await ready(t,current({hasFeatureTree:true,ai:{state:'ready'}}));await h.click('重新分析');await h.reply('analysis-preview.json',reusePreview());assert.equal(h.find(n=>n.props['data-yuanwei-generate-choice']),undefined);await h.click('取消');assert.equal(modelCalls(h).length,0);
 const empty=await ready(t,current({hasFeatureTree:false,ai:{state:'idle'}}));const button=empty.find(n=>n.props['data-yuanwei-generate-features']==='empty');button.props.onClick();await empty.flush();assert.equal(new URL(empty.pending('analysis-preview.json').url,'https://fixture.invalid').searchParams.get('regenerate'),'1');await empty.reply('analysis-preview.json',{...regeneratePreview(),hasFeatureTree:false});assert.match(empty.text,/调用 所选模型 生成功能树/);assert.doesNotMatch(empty.text,/重新生成功能树/);assert.equal(modelCalls(empty).length,0);
});

test('T66 grouped preview and running results show bounded plan, failures and actual usage',async t=>{
 const h=await ready(t);await h.click('重新分析');await h.reply('analysis-preview.json',preview({generationPlan:{mode:'grouped',groupCount:12,estimatedCalls:13,estimatedInputTokens:123000,cacheHits:0}}));
 assert.match(h.text,/工程较大，将分 12 组生成/);assert.match(h.text,/约 13 次/);assert.match(h.text,/12.3 万 tokens/);assert.equal(modelCalls(h).length,0);
 const groupProgress={mode:'grouped',total:12,completed:3,callsCompleted:4,callsEstimated:13,usage:{inputTokens:1234,outputTokens:567},partial:true,groups:[{id:'g_a',name:'PayOrderController',status:'passed',entries:4,elapsedMs:1200,usage:{inputTokens:1234,outputTokens:567}},{id:'g_b',name:'PayNotifyJob',status:'failed',entries:1,elapsedMs:500,reason:'该组核对未通过'}]};
 const running=await ready(t,current({analysis:analysis({state:'running',stage:'ai',willCallModel:true,groupProgress})}));assert.match(running.text,/生成功能树 3 \/ 12 组/);
 summary(running).props.onClick();await running.flush();assert.match(running.text,/PayOrderController/);assert.match(running.text,/该组核对未通过/);assert.match(running.text,/1234 \/ 567 tokens/);assert.match(running.text,/通过的组已保留/);
});

test('T65 unavailable model does not trap users into paid generation; unchecked preview remains code-only',async t=>{
 const h=await ready(t,current({hasFeatureTree:false,ai:{state:'idle'},analyzedCommit:null}));await h.click('开始分析');await h.reply('analysis-preview.json',{error:'模型暂不可用'},503);
 const choice=h.find(n=>n.props['data-yuanwei-generate-choice']);assert.ok(choice);assert.equal(choice.props.checked,true);assert.equal(choice.props.disabled,false);choice.props.onChange({target:{checked:false}});await h.flush();assert.equal(new URL(h.pending('analysis-preview.json').url,'https://fixture.invalid').searchParams.get('generate'),'0');
 await h.reply('analysis-preview.json',preview({hasFeatureTree:false,generateFeatures:false,willCallModel:false,modelName:null,featureMode:'reuse',confirmation:{root:'/fixture/a',commit:'a'.repeat(40),featureMode:'reuse',generateFeatures:false}}));assert.equal(h.find(n=>n.props['data-yuanwei-analysis-confirm']).props.disabled,false);assert.equal(modelCalls(h).length,0);
});

const t67Progress = state => ({version:1,runId:'progress-run',commit:'a'.repeat(40),state,percent:64,etaMs:12000,etaEstimated:true,scale:{javaFiles:772,parsedFiles:772,classes:200,methods:800,javaInterfaces:40,httpEndpoints:60,scheduledJobs:5,tables:14,tests:31},incremental:{changedJavaFiles:1,affectedMethods:2,pendingFeatures:3},stages:[{id:'parse-registration',name:'parse',state:'done',completed:772,total:772,startedAt:1000,finishedAt:1200}],model:{callsCompleted:4,callsEstimated:8,retries:1,failures:1,usage:{inputTokens:300,outputTokens:100}},groups:[{id:'g_one',name:'OwnerController /owners',entries:4,status:state==='running'?'calling':'failed',elapsedMs:1200,usage:{inputTokens:200,outputTokens:30},reason:state==='running'?null:'限流重试后未完成'}],partialPublications:1});
test('T67 busy button opens persisted detailed panel and a fresh client recovers scale, groups and incremental metrics',async t=>{
 const state=current({analysis:analysis({state:'running',progress:t67Progress('running')})});const h=await ready(t,state);
 const anchor=h.find(n=>n.props['data-yuanwei-progress-anchor']);anchor.props.onClick();await h.flush();assert.ok(h.find(n=>n.props['data-yuanwei-progress-panel']));assert.match(h.text,/772/);assert.match(h.text,/OwnerController/);assert.match(h.text,/变化 Java 文件/);assert.match(h.text,/重试/);assert.equal(h.button('分析中').props.disabled,true);assert.equal(count(h,'analyze'),0);
 await h.key('Escape');assert.equal(h.find(n=>n.props['data-yuanwei-progress-panel']),undefined);const fresh=await ready(t,state);fresh.find(n=>n.props['data-yuanwei-progress-anchor']).props.onClick();await fresh.flush();assert.ok(fresh.find(n=>n.props['data-yuanwei-progress-panel']));assert.match(fresh.text,/64%/);assert.equal(count(fresh,'analyze'),0);
});
test('T67 completed progress remains inspectable and failed-only retry still requires exact paid confirmation',async t=>{
 const p=t67Progress('ready'),h=await ready(t,current({analysis:analysis({state:'ready',progress:p})}));const summary=h.find(n=>n.props.className==='yuanwei-status-summary');summary.props.onClick();await h.flush();assert.ok(h.find(n=>n.props['data-yuanwei-progress-panel']));await h.reply('runs.json',{version:1,workspaceId:'a',runs:[{runId:'run-1',project:'Fixture',outcome:'failed',commit:'a'.repeat(40),groups:p.groups}]});await h.click('单次结果统计');await h.click('只重试失败的组');const request=h.pending('analysis-preview.json');assert.equal(new URL(request.url,'https://fixture.invalid').searchParams.get('retry'),'1');assert.equal(count(h,'analyze'),0);
 await h.reply('analysis-preview.json',preview({featureMode:'regenerate',retryFailed:true,confirmation:{...preview().confirmation,featureMode:'regenerate',retryFailed:true,retryOfRunId:'progress-run'}}));assert.match(h.text,/仅重试失败或未完成/);assert.equal(count(h,'analyze'),0);
});

test('T67b cached progress has opaque surfaces, status headers, real durations and no-model text',async t=>{
 const p=t67Progress('running');p.model.callsCompleted=0;p.model.callsEstimated=0;p.groups=[{id:'a',name:'Controller',status:'cached',startedAt:1000,finishedAt:1017,elapsedMs:17},{id:'b',name:'Controller',status:'cached',startedAt:1000,finishedAt:1000,elapsedMs:0}];
 const h=await ready(t,current({analysis:analysis({state:'running',willCallModel:true,progress:p})}));const anchor=h.find(n=>n.props['data-yuanwei-progress-anchor']);anchor.props.onClick();await h.flush();
 assert.match(h.text,/本次不调用模型（全部命中缓存）/);assert.doesNotMatch(h.text,/本次将调用模型/);assert.match(h.text,/起止时间/);assert.match(h.text,/状态/);assert.match(h.text,/17 ms/);assert.match(h.text,/Controller · 1\/2/);assert.match(h.text,/Controller · 2\/2/);assert.match(text(h.find(n=>n.type==='style')),/rgb\(from var\(--dsw-specific-menu,#fff\) r g b \/ 1\)/);
});


test('T67c original route survives partial fallback, terminal races and is released only by final ACK',async t=>{
 const h=await ready(t),origin='#function/original',state={detailOpen:false},featurePath=['支付域','订单','过期处理'];
 const live=async(documentId,route)=>{const sent=[],source={postMessage:value=>sent.push(JSON.parse(JSON.stringify(value)))};h.find(n=>n.type==='iframe').props.ref.current={contentWindow:source};const send=data=>h.emit('message',{source,data:{source:'yuanwei-viewer',documentId,...data}});await send({type:'ready',route,state,featurePath});return{sent,send};};
 const first=await live('origin-doc',origin);await confirm(h,reusePreview());assert.deepEqual(Object.keys(JSON.parse(h.pending('analyze').options.body)),['confirmation']);
 await h.reply('analyze',current({analysis:analysis({willCallModel:false})}));
 await h.advance(2000);await h.reply('status.json',current({graphVersion:'2',analysis:analysis({willCallModel:false})}));await h.reply('view.html','<title>partial code</title>');
 const partial=await live('partial-doc','#methods');let restore=partial.sent.findLast(m=>m.type==='restore');assert.equal(restore.route,origin);assert.equal(restore.analysisOrigin,true);
 await partial.send({type:'route',route:'#entry/fallback',requestedRoute:origin,restored:true,state});
 await partial.send({type:'route',route:'#methods',state});
 await h.advance(2000);await h.reply('status.json',current({graphVersion:'3',analysis:analysis({state:'ready',willCallModel:false})}));
 // A terminal status can precede new HTML. This old-document fallback must not erase the original.
 await partial.send({type:'route',route:'#entry/fallback',requestedRoute:origin,restored:true,state});
 await h.reply('view.html','<title>final feature tree</title>');const final=await live('final-doc','#methods');restore=final.sent.findLast(m=>m.type==='restore');assert.equal(restore.route,origin);assert.equal(restore.analysisOrigin,true);assert.deepEqual(restore.featurePath,featurePath);
 await final.send({type:'route',route:origin,restored:true,state,featurePath});await final.send({type:'route',route:'#table/account',state});
 await h.advance(2000);await h.reply('status.json',current({graphVersion:'4',analysis:analysis({state:'ready',willCallModel:false})}));await h.reply('view.html','<title>ordinary later delivery</title>');const ordinary=await live('ordinary-doc','#methods');restore=ordinary.sent.findLast(m=>m.type==='restore');assert.equal(restore.route,'#table/account');assert.equal(restore.analysisOrigin,undefined);assert.equal(modelCalls(h).length,1);
});


test('T67c backend-started run keeps its original checkpoint across workspace return without starting analysis',async t=>{
 const h=await ready(t),origin='#method/original',state={detailOpen:false};
 const frame=async(id,route)=>{const sent=[],source={postMessage:m=>sent.push(JSON.parse(JSON.stringify(m)))};h.find(n=>n.type==='iframe').props.ref.current={contentWindow:source};await h.emit('message',{source,data:{source:'yuanwei-viewer',type:'ready',documentId:id,route,state}});return sent;};
 await frame('before',origin);await h.advance(2000);await h.reply('status.json',current({graphVersion:'2',analysis:analysis({willCallModel:false})}));await h.reply('view.html','<title>running A</title>');const running=await frame('running','#methods');assert.equal(running.findLast(m=>m.type==='restore').route,origin);
 await h.change('当前 DSH 工作区','b');await h.reply('status.json',current({root:'/fixture/b'}));await h.reply('view.html','<title>B</title>');const other=await frame('other','#entry/b');assert.equal(other.some(m=>m.type==='restore'&&m.route===origin),false);
 await h.change('当前 DSH 工作区','a');await h.reply('status.json',current({graphVersion:'2',analysis:analysis({willCallModel:false})}));await h.reply('view.html','<title>return A</title>');const returned=await frame('returned','#methods');assert.equal(returned.findLast(m=>m.type==='restore').route,origin);assert.equal(modelCalls(h).length,0);
});


test('T67c a fast completed response binds its origin without ever observing running',async t=>{
 const h=await ready(t),origin='#method/fast-origin',state={detailOpen:false};
 const frame=async(id,route)=>{const sent=[],source={postMessage:m=>sent.push(JSON.parse(JSON.stringify(m)))};h.find(n=>n.type==='iframe').props.ref.current={contentWindow:source};const send=data=>h.emit('message',{source,data:{source:'yuanwei-viewer',documentId:id,...data}});await send({type:'ready',route,state});return{sent,send};};
 await frame('before-fast',origin);await confirm(h,reusePreview());await h.reply('analyze',current({graphVersion:'2',analysis:analysis({state:'ready',runId:'fast-run',willCallModel:false})}));await h.reply('view.html','<title>fast complete</title>');const done=await frame('fast-done','#methods');assert.equal(done.sent.findLast(m=>m.type==='restore').route,origin);await done.send({type:'route',route:origin,restored:true,state});await done.send({type:'route',route:'#entry/current',state});
 await h.advance(2000);await h.reply('status.json',current({graphVersion:'3',analysis:analysis({state:'ready',runId:'fast-run',willCallModel:false})}));await h.reply('view.html','<title>later</title>');const later=await frame('fast-later','#methods');assert.equal(later.sent.findLast(m=>m.type==='restore').route,'#entry/current');assert.equal(later.sent.findLast(m=>m.type==='restore').analysisOrigin,undefined);
});


test('T70 manual incremental default choice, honest estimates, and unchecked zero-model confirmation',async t=>{
 const h=await ready(t,current({desiredCommit:'b'.repeat(40),hasFeatureTree:true}));await h.click('增量分析');const p=preview({commit:'b'.repeat(40),incrementalAnalysis:true,hasFeatureTree:true,autoFeatureUpdate:true,featureMode:'reuse',incrementalPlan:{changedJavaFiles:3,pendingFeatures:null,estimatedCalls:null}});p.confirmation={...p.confirmation,commit:p.commit,featureMode:'reuse',autoFeatureUpdate:true,generateFeatures:true,existingTree:'tree'};await h.reply('analysis-preview.json',p);
 assert.equal(h.field('同时更新受影响的功能（会调用模型）').props.checked,true);const estimate=text(h.find(n=>n.props['data-yuanwei-incremental-estimate']));assert.match(estimate,/变化 Java 文件: 3/);assert.match(estimate,/待更新 自身 解析后确定 · 下级连带 解析后确定.*预计模型调用次数: 解析后确定/);assert.match(text(h.find(n=>n.props['data-yuanwei-preview-model'])),/Model A/);
 await h.check('同时更新受影响的功能（会调用模型）',false);assert.equal(new URL(h.pending('analysis-preview.json').url,'https://fixture.invalid').searchParams.get('generate'),'0');const code={...p,autoFeatureUpdate:false,willCallModel:false,modelName:null,incrementalPlan:{...p.incrementalPlan,estimatedCalls:0},confirmation:{...p.confirmation,autoFeatureUpdate:false,generateFeatures:false}};delete code.confirmation.provider;delete code.confirmation.model;delete code.confirmation.reasoning;await h.reply('analysis-preview.json',code);assert.equal(h.field('同时更新受影响的功能（会调用模型）').props.checked,false);assert.match(text(h.find(n=>n.props['data-yuanwei-analysis-confirmation'])),/只更新代码图.*待更新.*不调用模型/);await h.confirm();assert.equal(JSON.parse(h.pending('analyze').options.body).confirmation.generateFeatures,false);
});

test('T70 migration notice renders once and acknowledges without starting any work',async t=>{
 const h=await ready(t);await settings(h,catalog(),{autoIncrementalUpdate:true,migrationNotice:{autoIncremental:true,autoUpdateFeatures:true,autoIncrementalUpdate:true}});assert.match(text(h.find(n=>n.props['data-yuanwei-migration-notice'])),/设置已迁移.*当前：开启/);assert.deepEqual(JSON.parse(h.pending('preferences.json').options.body),{ackMigration:true});await h.reply('preferences.json',{autoIncrementalUpdate:true});await h.click('取消');await settings(h,catalog(),{autoIncrementalUpdate:true});assert.equal(h.find(n=>n.props['data-yuanwei-migration-notice']),undefined);assert.equal(modelCalls(h).length,0);
});

test('T70 automatic progress exposes source, k/N, tokens and failed-only retry',async t=>{
 const progress={commit:'a'.repeat(40),percent:75,concurrency:2,model:{callsCompleted:1,callsEstimated:2,usage:{totalTokens:88}},groups:[{id:'u_0',name:'待更新功能 1',status:'failed',reason:'fixture overload bounded'}],stages:[]};const h=await ready(t,current({analysis:analysis({automatic:true,state:'ready',codePublished:true,featurePendingCount:1,progress})}));assert.match(text(summary(h)),/来源：自动.*1 \/ 预计 2.*88/);await h.click(text(summary(h)));await h.reply('runs.json',{version:1,workspaceId:'a',runs:[{runId:'run-1',project:'Fixture',outcome:'failed',commit:'a'.repeat(40),groups:progress.groups}]});await h.click('单次结果统计');const panel=text(h.find(n=>n.props['data-yuanwei-progress-panel']));assert.match(panel,/来源：自动.*fixture overload bounded.*只重试失败的组/);assert.equal(h.find(n=>n.props['data-yuanwei-retry-groups']).props.disabled,false);assert.equal(modelCalls(h).length,0);
});


test('T70b accepted-tree same-commit pending work uses incremental title and own versus roll-up counts',async t=>{
 const h=await ready(t,current({hasFeatureTree:true,analysis:analysis({state:'ready',featurePendingCount:3,featureSummary:{ownPending:1,descendantPending:2}})}));assert.match(text(summary(h)),/待更新 自身 1 · 下级连带 2/);
 await h.click('重新分析');const value=preview({featureMode:'reuse',hasFeatureTree:true,autoFeatureUpdate:true,incrementalAnalysis:false,incrementalPlan:{changedJavaFiles:0,ownPendingFeatures:1,descendantPendingFeatures:2,estimatedCalls:1}});value.confirmation={...value.confirmation,featureMode:'reuse',autoFeatureUpdate:true,existingTree:'tree',generateFeatures:true};await h.reply('analysis-preview.json',value);
 const dialog=h.find(n=>n.props['data-yuanwei-analysis-preview']);assert.equal(dialog.props['aria-label'],'确认重新分析');const estimate=text(h.find(n=>n.props['data-yuanwei-incremental-estimate']));assert.match(estimate,/待更新 自身 1 · 下级连带 2/);assert.match(estimate,/预计模型调用次数: 1/);assert.equal(count(h,'analyze'),0);
});

test('T70b zero-call preview never claims a model is unavailable',async t=>{
 const h=await ready(t,current({hasFeatureTree:true}));await h.click('重新分析');const value={...reusePreview(),hasFeatureTree:true,incrementalPlan:{changedJavaFiles:0,ownPendingFeatures:0,descendantPendingFeatures:0,estimatedCalls:0}};await h.reply('analysis-preview.json',value);
 assert.equal(h.find(n=>n.props['data-yuanwei-analysis-preview']).props['aria-label'],'确认重新分析');assert.equal(text(h.find(n=>n.props['data-yuanwei-preview-model'])),'本次不调用模型');assert.doesNotMatch(text(h.find(n=>n.props['data-yuanwei-incremental-estimate'])),/模型暂不可用/);assert.equal(count(h,'settings.json'),0);assert.equal(count(h,'analyze'),0);
});

test('T70b real model selection failure retains its reason and points to Settings without analysis',async t=>{
 const h=await ready(t,current({hasFeatureTree:true,desiredCommit:'b'.repeat(40)}));await h.click('增量分析');await h.reply('analysis-preview.json',{error:'模型目录不可用：选定模型已移除'},503);assert.match(h.text,/选定模型已移除/);assert.match(text(h.find(n=>n.props['data-yuanwei-model-settings-hint'])),/右上角.*设置/);const open=h.find(n=>n.props['data-yuanwei-preview-settings']);open.props.onClick();await h.flush();assert.ok(h.pending('settings.json'));assert.equal(count(h,'analyze'),0);
});


test('T75 all six failed calls show spent tokens and expandable reasons without any analysis',async t=>{
 const progress={commit:'a'.repeat(40),percent:100,model:{callsCompleted:6,callsEstimated:10,usage:{inputTokens:30211,outputTokens:17853}},groups:Array.from({length:6},(_,i)=>({id:'f'+i,name:'feature '+i,status:'failed',reason:'recorded contract failure'})),stages:[]};const h=await ready(t,current({analysis:analysis({state:'ready',featurePendingCount:8,newEntryCount:1,usage:{inputTokens:30211,outputTokens:17853},usageCalls:Array.from({length:6},()=>({state:'failed'})),progress})}));assert.match(text(summary(h)),/6 次调用全部失败.*48064 tokens/);await h.click(text(summary(h)));assert.ok(h.find(n=>n.props['data-yuanwei-failure-reason']));assert.match(h.text,/查看原因.*旧记录未逐次保存原始响应/);assert.equal(modelCalls(h).length,0);
});

test('T73a primary names and confirmation distinguish full, incremental and unchanged reanalysis',async t=>{
 for(const [label,title,extra,value] of [
  ['开始分析','确认全量分析',{analyzedCommit:null,hasGraph:false},preview({hasFeatureTree:false})],
  ['增量分析','确认增量分析',{desiredCommit:'b'.repeat(40)},preview({commit:'b'.repeat(40),incrementalAnalysis:true})],
  ['重新分析','确认重新分析',{hasFeatureTree:true},reusePreview()]
 ]){const h=await ready(t,current(extra));const primary=h.find(n=>n.props['data-yuanwei-start-analysis']);assert.equal(text(primary),label);await h.click(label);await h.reply('analysis-preview.json',value);assert.equal(h.find(n=>n.props['data-yuanwei-analysis-preview']).props['aria-label'],title);assert.equal(text(h.find(n=>n.props['data-yuanwei-analysis-confirm'])),title);if(label==='重新分析'){assert.match(h.text,/代码与上次分析相同（提交 a{7,8}）/);assert.match(h.text,/不会有功能变化.*不调用模型.*升级了分析器或页面/);}assert.equal(count(h,'analyze'),0);await h.dispose();}
});

test('T75b confirmation keeps all counts in the body, one model row, bounded breakdown and matching button',async t=>{
 const h=await ready(t,current({hasFeatureTree:true,analysis:analysis({state:'ready',finishedAt:1000,featurePendingCount:3,featureSummary:{ownPending:1,descendantPending:2},newEntryCount:1,sourceChanged:true})}));await h.click('重新分析');
 const value=preview({hasFeatureTree:true,autoFeatureUpdate:true,incrementalPlan:{changedJavaFiles:0,ownPendingFeatures:1,descendantPendingFeatures:2,newEntries:1,parentReviews:1,estimatedCalls:6},generationPlan:{mode:'grouped-update',groupCount:3,functionUpdateCalls:1,entryAssignmentCalls:1,parentReviews:1,estimatedCalls:6,estimatedInputTokens:62602,budgetBreakdown:[{}]}});await h.reply('analysis-preview.json',value);
 const dialog=h.find(n=>n.props['data-yuanwei-analysis-preview']),all=nodes(dialog),heading=all.find(n=>n.type==='h2'),entries=all.find(n=>n.props['data-yuanwei-new-entry-estimate']);assert.ok(all.indexOf(heading)<all.indexOf(entries));assert.equal(all.filter(n=>n.props['data-yuanwei-preview-model']).length,1);assert.doesNotMatch(text(h.find(n=>n.props['data-yuanwei-incremental-estimate'])),/Model A/);assert.match(text(h.find(n=>n.props['data-yuanwei-budget-breakdown'])),/功能更新 1 次.*新入口归类 1 次.*上级合并评估最多 1 次.*每项最多补救 1 次.*上界 6 次/);assert.equal(text(h.find(n=>n.props['data-yuanwei-analysis-confirm'])),text(heading));assert.equal(modelCalls(h).length,0);
});


const t76Runs=releaseFixtures.runs.map(r=>({...r,workspaceId:'a',project:'T76 fixture A',commit:'a'.repeat(40)}));
const runsReply=(workspaceId='a',runs=t76Runs)=>({version:1,workspaceId,runs});
test('T76 page history, filters, detail and the original estimate are owner-bound and never start work',async t=>{
 const h=await ready(t,current({hasFeatureTree:true,analysis:analysis({state:'ready',featurePendingCount:1,newEntryCount:1,featureSummary:{total:16,verified:13,ownPending:1,descendantPending:2}})}));
 await h.click('分析进度');assert.ok(h.find(n=>n.props['data-analysis-progress-page']));assert.equal(h.nodes.filter(n=>n.props.role==='tab').length,4);
 const request=h.pending('analysis-preview.json');assert.equal(new URL(request.url,'https://fixture.invalid').searchParams.get('update'),'1');
 await h.reply('runs.json',runsReply());
 await h.reply('analysis-preview.json',{generationPlan:{initialCalls:3,estimatedCalls:6,initialInputTokens:27204,estimatedInputTokens:62602}});
 assert.match(h.text,/首轮最多 3.*总上界（含补救） 6.*27,204–62,602/);
 await h.click('分析记录');assert.equal(h.nodes.filter(n=>n.props['data-run-detail']).length,3);
 await h.change('全部结果','failed');assert.equal(h.nodes.filter(n=>n.props['data-run-detail']).length,1);
 await h.click('详情');assert.equal(h.find(n=>n.props.id==='ap-result').props.hidden,false);assert.match(text(h.find(n=>n.props.id==='ap-result')),/失败|部分成功/);
 await h.click('分析记录');await h.change('全部结果','');await h.change('全部类型','full');assert.equal(h.nodes.filter(n=>n.props['data-run-detail']).length,1);
 assert.equal(modelCalls(h).length,0);assert.equal(count(h,'preferences.json'),0);
});
test('T76 a delayed previous-workspace history body cannot overwrite the next workspace',async t=>{
 const h=await ready(t);await h.click('分析进度');let release;const late=new Promise(r=>release=r),old=h.pending('runs.json');old.jsonBody=late;old.reply({});await h.flush();
 h.find(n=>n.props.className==='yuanwei-workspace').props.onChange({target:{value:'b'}});await h.flush();assert.equal(old.options.signal.aborted,true);await h.reply('status.json',current({root:'/fixture/b'}));await h.reply('view.html','<title>B</title>');await h.click('分析进度');
 const b=t76Runs.map(r=>({...r,workspaceId:'b',project:'B-only-run'}));await h.reply('runs.json',runsReply('b',b));
 release(runsReply('a',t76Runs.map(r=>({...r,project:'stale-A-only-run'}))));await h.flush();
 assert.doesNotMatch(h.text,/stale-A-only-run/);assert.match(h.text,/B-only-run/);assert.equal(modelCalls(h).length,0);
});
test('T76 mismatched run owner fails visibly without fabricating empty successful history',async t=>{
 const h=await ready(t);await h.click('分析进度');await h.reply('runs.json',runsReply('b',t76Runs));assert.match(h.text,/运行记录读取失败/);assert.doesNotMatch(h.text,/T76 fixture A/);assert.equal(modelCalls(h).length,0);
});
test('T76 incremental and full page actions use the existing confirmation before any analyze POST',async t=>{
 const h=await ready(t);await h.click('分析进度');await h.reply('runs.json',runsReply('a',[]));await h.click('更多分析方式');await h.click('增量分析');assert.equal(modelCalls(h).length,0);assert.equal(new URL(h.pending('analysis-preview.json').url,'https://fixture.invalid').searchParams.has('regenerate'),false);
 await h.reply('analysis-preview.json',reusePreview());await h.key('Escape');await h.click('分析进度');await h.reply('runs.json',runsReply('a',[]));await h.click('更多分析方式');await h.click('全量重新分析');assert.equal(modelCalls(h).length,0);assert.equal(new URL(h.pending('analysis-preview.json').url,'https://fixture.invalid').searchParams.get('regenerate'),'1');
 assert.equal(new URL(h.pending('analysis-preview.json').url,'https://fixture.invalid').searchParams.get('full'),'1');
  const fullPreview=regeneratePreview();fullPreview.confirmation.forceFull=true;await h.reply('analysis-preview.json',fullPreview);await h.confirm();assert.equal(JSON.parse(modelCalls(h)[0].options.body).confirmation.forceFull,true);assert.equal(modelCalls(h).length,1);assert.equal(resource(modelCalls(h)[0]),'analyze');assert.equal(JSON.parse(modelCalls(h)[0].options.body).confirmation.featureMode,'regenerate');
});
test('T78 automatic update is settings-only; fresh progress mount reloads records',async t=>{
 const h=await ready(t);await h.click('分析进度');await h.reply('runs.json',runsReply());assert.equal(h.find(n=>n.props.role==='switch'),undefined);assert.equal(count(h,'preferences.json'),0);await h.click('设置');assert.equal(h.find(n=>n.props['data-analysis-progress-page']),undefined);await h.reply('settings.json',catalog());await h.reply('preferences.json',{autoIncrementalUpdate:false});await h.check('自动增量更新',true);assert.equal(modelCalls(h).length,0);await h.dispose();assert.equal(h.lateUpdates,0);
 const fresh=await ready(t);await fresh.click('分析进度');await fresh.reply('runs.json',runsReply());await fresh.click('单次结果统计');assert.match(text(fresh.find(n=>n.props.id==='ap-result')),/T76 fixture A/);assert.equal(modelCalls(fresh).length,0);
});


test('T78 split menu deduplicates incremental, closes on outside/Esc and preserves paid confirmation',async t=>{
 const h=await ready(t,current({autoIncrementalUpdate:true}));assert.match(text(summary(h)),/自动增量更新: 开/);assert.equal(text(h.find(n=>n.props.className==='yuanwei-status-auto')),' · 自动增量更新: 开');assert.match(text(h.find(n=>n.type==='style')),/\.yuanwei-status-auto\{flex-shrink:0/);
 const header=h.find(n=>n.type==='header');for(const label of ['分析进度','设置']){const b=h.button(label);assert.equal(text(b),'');assert.equal(b.props.title,label);assert.equal(b.props['aria-label'],label);assert.ok(nodes(b).some(n=>n.type==='svg'));}
 await h.click('更多分析方式');assert.equal(h.nodes.filter(n=>n.props.role==='menuitem').length,3);await h.key('Escape');assert.equal(h.find(n=>n.props.role==='menu'),undefined);
 await h.click('更多分析方式');await h.emit('pointerdown',{target:{}});assert.equal(h.find(n=>n.props.role==='menu'),undefined);
 await h.click('更多分析方式');await h.click('增量分析');assert.equal(h.find(n=>n.props.role==='menu'),undefined);assert.equal(modelCalls(h).length,0);await h.reply('analysis-preview.json',reusePreview());assert.equal(h.find(n=>n.props['data-yuanwei-analysis-preview']).props['aria-label'],'确认增量分析');await h.click('取消');
 await h.click('更多分析方式');await h.click('全量重新分析');assert.equal(new URL(h.pending('analysis-preview.json').url,'https://fixture.invalid').searchParams.get('regenerate'),'1');const fullPreview=regeneratePreview();fullPreview.confirmation.forceFull=true;await h.reply('analysis-preview.json',fullPreview);assert.equal(h.find(n=>n.props['data-yuanwei-analysis-preview']).props['aria-label'],'确认全量重新分析');assert.equal(modelCalls(h).length,0);
 const inc=await ready(t,current({desiredCommit:'b'.repeat(40)}));await inc.click('更多分析方式');assert.equal(inc.find(n=>n.props['data-yuanwei-menu-incremental']),undefined);assert.equal(inc.nodes.filter(n=>n.props.role==='menuitem').length,2);assert.ok(inc.find(n=>n.props['data-yuanwei-menu-full']));
});
test('T78 progress X and Escape never start/cancel work and editable Escape is preserved',async t=>{
 const h=await ready(t,current({analysis:analysis({state:'running',progress:t67Progress('running')})}));await h.click('分析进度');await h.reply('runs.json',runsReply('a',[]));assert.equal(h.button('分析进度').props['aria-pressed'],true);assert.equal(h.button('分析中').props.disabled,true);assert.equal(h.button('更多分析方式').props.disabled,true);
 const root=h.find(n=>n.props['data-analysis-progress-page']),head=nodes(root).find(n=>n.type==='header');assert.equal(nodes(head).filter(n=>n.type==='button').length,1);assert.equal(nodes(head).find(n=>n.type==='button').props['aria-label'],'关闭分析进度');assert.equal(h.find(n=>n.props.role==='switch'),undefined);
 await h.emit('keydown',{key:'Escape',target:{closest:()=>({})},preventDefault(){throw Error('must not consume input Esc')}});assert.ok(h.find(n=>n.props['data-analysis-progress-page']));await h.emit('keydown',{key:'Escape',isComposing:true});assert.ok(h.find(n=>n.props['data-analysis-progress-page']));await h.key('Escape');assert.equal(h.find(n=>n.props['data-analysis-progress-page']),undefined);assert.equal(h.button('分析进度').props['aria-pressed'],false);assert.equal(modelCalls(h).length,0);assert.equal(count(h,'cancel-analysis'),0);
 await h.click('分析进度');await h.click('关闭分析进度');assert.equal(h.find(n=>n.props['data-analysis-progress-page']),undefined);assert.equal(modelCalls(h).length,0);
});
test('T88 progress distinguishes verified completed groups from failures and cache reuse',async t=>{
 const p=t67Progress('ready');p.groups=[{id:'a',status:'cached'},{id:'b',status:'passed'},{id:'c',status:'failed'}];
 const h=await ready(t,current({analysis:analysis({state:'ready',progress:p})}));await h.click('分析进度');
 assert.equal(text(h.find(n=>n.props['data-yuanwei-group-summary'])),'已完成 2 / 3 组（复用 1 组）');assert.equal(modelCalls(h).length,0);
});
test('T88 resumed-code confirmation does not claim a fresh parse',async t=>{
 const h=await ready(t,current({hasFeatureTree:false}));await h.click('重新分析');
 const p=preview({codeReused:true,hasFeatureTree:false});p.confirmation.codeReused=true;p.confirmation.codeReuseBaseline='fixture-fingerprint';
 await h.reply('analysis-preview.json',p);assert.match(text(h.find(n=>n.props['data-yuanwei-analysis-confirmation'])),/代码图已是最新，本次只生成功能树/);assert.equal(modelCalls(h).length,0);
 await h.confirm();assert.equal(JSON.parse(modelCalls(h)[0].options.body).confirmation.codeReused,true);
});
test('T88 full menu rejects a preview that silently drops forceFull',async t=>{
 const h=await ready(t);await h.click('更多分析方式');await h.click('全量重新分析');
 await h.reply('analysis-preview.json',regeneratePreview());assert.equal(h.find(n=>n.props['data-yuanwei-analysis-confirm']).props.disabled,true);assert.equal(modelCalls(h).length,0);
});
test('T88 forced code preserves the tree and submits the existing no-model confirmation',async t=>{
  const h=await ready(t,current({hasFeatureTree:true}));await h.click('更多分析方式');await h.click('强制重算代码（保留功能树）');
  const query=new URL(h.pending('analysis-preview.json').url,'https://fixture.invalid').searchParams;
  assert.equal(query.get('full'),'1');assert.equal(query.get('generate'),'0');assert.equal(query.has('regenerate'),false);
  const p=reusePreview();p.confirmation.forceFull=true;delete p.confirmation.generateFeatures;
  await h.reply('analysis-preview.json',p);assert.equal(h.find(n=>n.props['data-yuanwei-analysis-preview']).props['aria-label'],'确认强制重算代码');
  assert.match(text(h.find(n=>n.props['data-yuanwei-analysis-confirmation'])),/强制重新解析全部代码.*保留功能说明.*不调用模型/);
  assert.equal(h.find(n=>n.props['data-yuanwei-update-choice']),undefined);assert.equal(modelCalls(h).length,0);
  await h.confirm();assert.deepEqual(JSON.parse(modelCalls(h)[0].options.body),{confirmation:p.confirmation});
});
test('T88 forced code refuses model calls, missing forceFull and code-reuse substitutions',async t=>{
  for(const change of [p=>{delete p.confirmation.forceFull;},p=>{p.willCallModel=true;p.autoFeatureUpdate=true;},p=>{p.codeReused=true;p.confirmation.codeReused=true;},p=>{p.confirmation.generateFeatures=true;}]){
    const h=await ready(t,current({hasFeatureTree:true}));await h.click('更多分析方式');await h.click('强制重算代码（保留功能树）');
    const p=reusePreview();p.confirmation.forceFull=true;change(p);await h.reply('analysis-preview.json',p);
    assert.equal(h.find(n=>n.props['data-yuanwei-analysis-confirm']).props.disabled,true);assert.equal(modelCalls(h).length,0);await h.dispose();
  }
});
test('T78 confirmation names the model exactly once and workspace changes dismiss split menu',async t=>{
 const h=await ready(t,current({hasFeatureTree:false,analyzedCommit:null}));await h.click('开始分析');await h.reply('analysis-preview.json',preview({hasFeatureTree:false,generateFeatures:true}));const dialog=h.find(n=>n.props['data-yuanwei-analysis-preview']);assert.equal((text(dialog).match(/Model A/g)||[]).length,1);assert.match(text(h.find(n=>n.props['data-yuanwei-preview-model'])),/Model A/);await h.click('取消');await h.click('更多分析方式');h.find(n=>n.props.className==='yuanwei-workspace').props.onChange({target:{value:'b'}});await h.flush();assert.equal(h.find(n=>n.props.role==='menu'),undefined);assert.equal(modelCalls(h).length,0);
});
