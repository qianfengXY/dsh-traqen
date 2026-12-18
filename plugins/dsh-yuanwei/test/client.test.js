import test from 'node:test';
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import vm from 'node:vm';
import { getEventListeners } from 'node:events';

// Behavioral contracts only: no browser, ReactDOM, layout or visual verification.
// Only Body is expanded by the hooks harness. Error boundaries remain element
// structures and their state transitions are exercised explicitly, not by a
// pretend implementation of React's error-catching/reconciliation behavior.
const source = readFileSync(new URL('../client.js', import.meta.url), 'utf8');
const dismissBridge = vm.runInNewContext(source.match(/const frameDismissBridge = (`.*?`);/s)[1]);
const delivered = html => html.includes('</head>') ? html.replace('</head>', dismissBridge + '</head>') : html + dismissBridge;
const workspaces = [
  { workspaceId: 'workspace-a', title: 'Project A', path: '/fixture/project-a', sessionIds: ['session-a'] },
  { workspaceId: 'workspace-b', title: 'Project B', path: '/fixture/project-b', sessionIds: ['session-b'] },
];
const unbound = id => ({ workspaceId: id, state: 'unbound', reason: '请选择工程文件夹', hasGraph: false });
const graph = (id, version = 1) => ({ workspaceId: id, state: 'current', hasGraph: true,
  root: `/fixture/${id}`, analyzedCommit: String(version).repeat(40), finishedAt: version });
function isResource(call, file) {
  const url = new URL(call.url, 'https://fixture.invalid'), [resource, query = ''] = file.split('?');
  const params = new URLSearchParams(query);
  return url.pathname === '/api/yuanwei' && url.searchParams.get('file') === resource
    && ['session', 'version'].every(key => !params.has(key) || url.searchParams.get(key) === params.get(key));
}

class Clock {
  now = 0; next = 1; jobs = new Map();
  set(fn, delay, repeat = false) {
    const id = this.next++; this.jobs.set(id, { fn, due: this.now + delay, repeat: repeat ? delay : 0 }); return id;
  }
  clear = id => this.jobs.delete(id);
  count(repeat) { return [...this.jobs.values()].filter(job => !!job.repeat === repeat).length; }
  async advance(ms, flush) {
    const end = this.now + ms;
    for (;;) {
      const ready = [...this.jobs].filter(([, job]) => job.due <= end).sort((a, b) => a[1].due - b[1].due || a[0] - b[0])[0];
      if (!ready) break;
      const [id, job] = ready; this.now = job.due;
      if (job.repeat) job.due += job.repeat; else this.jobs.delete(id);
      job.fn(); await flush();
    }
    this.now = end; await flush();
  }
}

class Hooks {
  slots = []; pending = []; dirty = false; mounted = false; lateUpdates = 0;
  useState = initial => {
    const id = this.cursor++;
    if (!this.slots[id]) this.slots[id] = { value: typeof initial === 'function' ? initial() : initial };
    return [this.slots[id].value, value => {
      if (!this.mounted) { this.lateUpdates++; return; }
      const next = typeof value === 'function' ? value(this.slots[id].value) : value;
      if (!Object.is(next, this.slots[id].value)) { this.slots[id].value = next; this.dirty = true; }
    }];
  };
  useRef = value => {
    const id = this.cursor++; this.slots[id] ??= { ref: { current: value } }; return this.slots[id].ref;
  };
  useEffect = (effect, deps) => {
    const id = this.cursor++, previous = this.slots[id];
    if (!previous || deps.some((value, i) => !Object.is(value, previous.deps[i]))) this.pending.push({ id, effect, deps });
  };
  render(component, props) {
    this.component = component; this.props = props; this.mounted = true; this.dirty = false; this.cursor = 0;
    this.tree = component(props);
    const pending = this.pending; this.pending = [];
    for (const { id, effect, deps } of pending) {
      this.slots[id]?.cleanup?.(); this.slots[id] = { deps, cleanup: effect() };
    }
    return this.tree;
  }
  unmount() {
    if (!this.mounted) return;
    this.mounted = false;
    for (const slot of this.slots) slot?.cleanup?.();
    this.pending = []; this.dirty = false; this.slots = [];
  }
}

function elements(tree) {
  if (!tree || typeof tree !== 'object') return [];
  if (Array.isArray(tree)) return tree.flatMap(elements);
  return [tree, ...tree.children.flatMap(elements)];
}
function text(tree) {
  if (tree == null || tree === false) return '';
  if (typeof tree !== 'object') return String(tree);
  if (Array.isArray(tree)) return tree.map(text).join('');
  return tree.children.map(text).join('');
}

function harness(items = workspaces, initialSession = 'session-a') {
  const clock = new Clock(), hooks = new Hooks(), calls = [], controllers = [], listeners = new Map(), cleanups = [];
  const registrations = { module: null, main: null, panellist: null, tabs: null, locale: null, injections: [] };
  const pickerCalls = [], opened = [], selectorCalls = [];
  const subscriptions = { mounted: new Set(), workspaces: new Set(), tabs: new Set() };
  const closedTabs = []; let tabInventory = [], closeError;
  let Panel, PanelList, currentSession = initialSession, autoIntent = true, autoReply, selectPanelError;
  let workspaceSnapshot = { items }, maxIntentInFlight = 0;
  const observable = (name, getSnapshot) => ({ getSnapshot, subscribe(listener) {
    assert.equal(typeof listener, 'function'); subscriptions[name].add(listener);
    return () => subscriptions[name].delete(listener);
  } });
  const notify = name => { for (const listener of [...subscriptions[name]]) listener(); };
  const workspaceList = observable('workspaces', () => workspaceSnapshot);
  const translatorFor = locale => key => registrations.locale?.[locale][key] ?? key;
  const translate = translatorFor('zh'); let panelTranslate = translate;
  // Public useSelector<S>(sel: (s: T) => S, eq?: (a: S, b: S) => boolean): S.
  // Deliberately do not default to identity: the former zero-argument mock hid
  // the production crash where the real hook tried to call an undefined sel.
  const useWorkspaceList = (selector, equality) => {
    assert.equal(typeof selector, 'function', 'useWorkspaceList requires a selector function');
    assert.ok(equality === undefined || typeof equality === 'function', 'selector equality must be a function when supplied');
    const snapshot = workspaceList.getSnapshot(), result = selector(snapshot);
    selectorCalls.push({ selector, equality, snapshot, result }); return result;
  };
  class TrackedAbortController extends AbortController { constructor() { super(); controllers.push(this); } }
  class FakeDate extends Date { static now() { return clock.now; } }
  class Component {
    constructor(props) { this.props = props; this.state = {}; this.stateUpdates = 0; }
    setState(update) {
      const next = typeof update === 'function' ? update(this.state, this.props) : update;
      this.state = { ...this.state, ...next }; this.stateUpdates++;
    }
  }
  const react = {
    Component,
    createElement(type, props, ...children) {
      if (typeof type === 'function' && type.name === 'Body') return type(props ?? {});
      return { type, props: { ...props, ...(children.length ? { children: children.length === 1 ? children[0] : children } : {}) }, children };
    },
    useState: hooks.useState, useRef: hooks.useRef, useEffect: hooks.useEffect,
  };
  const documentListeners = new Map();
  const hostDocument = {
    hidden: false, visibilityState: 'visible',
    addEventListener(name, fn) { if (!documentListeners.has(name)) documentListeners.set(name, new Set()); documentListeners.get(name).add(fn); },
    removeEventListener(name, fn) { documentListeners.get(name)?.delete(fn); },
  };
  const window = {
    document: hostDocument,
    __ModuleLoader__: { load(value) { assert.equal(registrations.module, null); registrations.module = value; } },
    addEventListener(name, fn) { if (!listeners.has(name)) listeners.set(name, new Set()); listeners.get(name).add(fn); },
    removeEventListener(name, fn) { listeners.get(name)?.delete(fn); },
  };
  const fetch = (url, options) => new Promise((resolve, reject) => {
    const call = { url, options, pending: true, at: clock.now };
    const finish = action => { if (!call.pending) return; call.pending = false; options.signal.removeEventListener('abort', abort); action(); };
    const abort = () => finish(() => reject(new DOMException('Request aborted', 'AbortError')));
    call.jsonReads = 0; call.textReads = 0;
    call.reply = (value, status = 200) => finish(() => resolve({ ok: status >= 200 && status < 300, status,
      json: async () => { call.jsonReads++; if (typeof value === 'string') throw new SyntaxError('HTML is not JSON'); return value; },
      text: async () => { call.textReads++; return call.textBody ?? (typeof value === 'string' ? value : JSON.stringify(value)); },
    }));
    call.fail = error => finish(() => reject(error));
    calls.push(call);
    maxIntentInFlight = Math.max(maxIntentInFlight, calls.filter(call => call.pending && isResource(call, 'intent.json')).length);
    options.signal.addEventListener('abort', abort, { once: true });
    if (options.signal.aborted) abort();
    else if (isResource(call, 'opened')) call.reply({ ok: true });
    else if (autoIntent && isResource(call, 'intent.json')) call.reply({ open: 0 });
    else autoReply?.(call);
  });
  const context = vm.createContext({ window, fetch, URLSearchParams, Date: FakeDate, AbortController: TrackedAbortController,
    setTimeout: (fn, ms) => clock.set(fn, ms), clearTimeout: clock.clear,
    setInterval: (fn, ms) => clock.set(fn, ms, true), clearInterval: clock.clear });
  new vm.Script(source, { filename: 'dsh-yuanwei/client.js' }).runInContext(context);
  assert.equal(registrations.module?.id, 'dsh-yuanwei');
  const plugin = registrations.module.factory(name => { assert.equal(name, 'react'); return react; });
  const ctx = {
    effect(fn) { cleanups.push(fn()); },
    locale: { bind() { return translate; }, register(namespace, value) { assert.equal(namespace, 'dsh-yuanwei'); registrations.locale = value; return () => {}; } },
    sidebarRightTabs: { register(value) { registrations.tabs = value; assert.fail('right-tab registration must be removed'); } },
    slots: {
      inject(name, fn) {
        if (typeof name === 'function') { fn = name; name = undefined; }
        assert.ok(name === undefined || name === 'main' || name === 'sidebar.panellist', `Unexpected slot injection: ${name}`);
        registrations.injections.push(name); return fn();
      },
      register(options, component) {
        assert.ok(options.name === 'main' || options.name === 'sidebar.panellist', `Unexpected slot registration: ${options.name}`);
        assert.equal(registrations[options.name === 'main' ? 'main' : 'panellist'], null, 'each public slot registers once');
        if (options.name === 'main') { registrations.main = options; Panel = component; }
        else { registrations.panellist = options; PanelList = component; }
        return () => {};
      },
    },
    uiWorkspace: {},
    layout: { selectPanel(id) { if (selectPanelError) throw selectPanelError; opened.push(id); } },
    workspaces: { list: workspaceList },
    sidebarRight: {
      // Public DSH contract: ObservableSnapshot<SessionId | undefined>.
      // Only public inventory/close remain, solely to retire our old page kind.
      mounted: observable('mounted', () => currentSession || undefined),
      openTabs: observable('tabs', () => tabInventory),
      close(tabId) {
        if (closeError) throw closeError;
        closedTabs.push({ sessionId: currentSession, tabId });
        tabInventory = tabInventory.filter(tab => tab.sessionId !== currentSession || tab.tabId !== tabId); notify('tabs');
      },
    },
  };
  for (const service of plugin.inject) assert.ok(service in ctx, `Unknown required public service: ${service}`);
  plugin.apply(ctx);
  const props = () => ({ useWorkspaceList,
    renderFactorySlot: (name, options) => { pickerCalls.push({ name, options }); return { type: 'factorySlot', props: { name, ...options }, children: [] }; }, t: panelTranslate });
  const setSession = value => { if (currentSession !== value) { currentSession = value; notify('mounted'); } };
  const flush = async () => {
    // Promise continuations from fetch(), json(), api() and act()/poll().
    for (let i = 0; i < 24; i++) { await Promise.resolve(); if (hooks.mounted && hooks.dirty) hooks.render(Panel, props()); }
  };
  const api = {
    clock, hooks, calls, controllers, listeners, subscriptions, registrations, pickerCalls, opened, selectorCalls, react, plugin,
    flush, useWorkspaceList, closedTabs,
    setTabs(value) { tabInventory = value; notify('tabs'); },
    get tabs() { return tabInventory; },
    setCloseError(value) { closeError = value; },
    get panelList() { return PanelList({}); },
    get maxIntentInFlight() { return maxIntentInFlight; },
    notifyMounted() { notify('mounted'); },
    notifyWorkspaces() { notify('workspaces'); },
    notifyWindow(name, event) { for (const listener of [...(listeners.get(name) ?? [])]) listener(event); },
    async setHidden(hidden) { hostDocument.hidden = hidden; hostDocument.visibilityState = hidden ? 'hidden' : 'visible'; for (const listener of [...(documentListeners.get('visibilitychange') ?? [])]) listener(); await flush(); },
    documentListeners,
    async setSession(value) { setSession(value); await flush(); },
    async setWorkspaces(value) { workspaceSnapshot = { items: value }; notify('workspaces'); if (hooks.mounted) hooks.dirty = true; await flush(); },
    setLocale(value) { panelTranslate = translatorFor(value); },
    get tree() { return hooks.tree; },
    get nodes() { return elements(hooks.tree); },
    find(type) { return this.nodes.find(node => node.type === type); },
    button(label) { const node = this.nodes.find(node => node.type === 'button' && (text(node) === label || node.props['aria-label'] === label)); assert.ok(node, `Missing button: ${label}`); return node; },
    alert() { return this.nodes.filter(node => node.props.role === 'alert').map(text).join('\n'); },
    async mount(sessionId = currentSession) { setSession(sessionId); hooks.render(Panel, props()); await flush(); },
    async render() { hooks.render(Panel, props()); await flush(); },
    async reply(file, body, status = 200) { const call = calls.find(call => call.pending && isResource(call, file)); assert.ok(call, `No pending ${file}`); call.reply(body, status); await flush(); return call; },
    async fail(file, error = new Error('Synthetic network fixture failure')) {
      const call = calls.find(call => call.pending && isResource(call, file)); assert.ok(call, `No pending ${file}`);
      call.fail(error); await flush(); return call;
    },
    async click(label) { const button=this.button(label);button.props.onClick({currentTarget:button}); await flush(); },
    async input(value) { assert.ok(this.find('input')); this.find('input').props.onChange({ target: { value } }); await flush(); },
    async selectWorkspace(value) {
      const select = this.nodes.find(node => node.type === 'select' && node.props['aria-label'] === panelTranslate('workspace'));
      assert.ok(select, 'Missing current DSH workspace dropdown');
      assert.ok(elements(select).some(node => node.type === 'option' && node.props.value === value), `Missing workspace option: ${value}`);
      select.props.onChange({ target: { value } }); await flush();
    },
    async advance(ms) { await clock.advance(ms, flush); },
    async unmount() { hooks.unmount(); await flush(); },
    async dispose() { hooks.unmount(); for (const cleanup of cleanups.splice(0).reverse()) cleanup?.(); await flush(); },
    set autoIntent(value) { autoIntent = value; },
    set autoReply(value) { autoReply = value; },
    set selectPanelError(value) { selectPanelError = value; },
  };
  return api;
}

async function using(t, items, initialSession) { const h = harness(items, initialSession); t.after(() => h.dispose()); return h; }

test('workspace hook requires the public selector signature and Body supplies an identity selector', async t => {
  const h = await using(t);
  assert.throws(() => h.useWorkspaceList(), /requires a selector function/);
  assert.throws(() => h.useWorkspaceList(undefined), /requires a selector function/);
  assert.throws(() => h.useWorkspaceList(value => value, true), /equality must be a function/);
  const eq = (a, b) => a === b;
  assert.equal(h.useWorkspaceList(value => value.items[1].workspaceId, eq), 'workspace-b');
  assert.equal(h.selectorCalls.at(-1).equality, eq);
  h.selectorCalls.length = 0;
  await h.mount();
  assert.ok(h.selectorCalls.length > 0);
  for (const call of h.selectorCalls) {
    assert.equal(call.result, call.snapshot, 'Body must select the complete workspace snapshot');
    const probe = { items: [], sentinel: Symbol('identity probe') };
    assert.equal(call.selector(probe), probe, 'the production selector must preserve snapshot identity');
  }
});

test('ModuleLoader registers the public root main/panellist and never a right-tab', async t => {
  const h = await using(t);
  assert.deepEqual([...h.plugin.inject], ['slots', 'layout', 'sidebarRight', 'workspaces', 'locale', 'uiWorkspace']);
  assert.equal(h.registrations.tabs, null);
  const main = h.registrations.main, panel = h.registrations.panellist;
  assert.equal(main.name, 'main'); assert.equal(main.key, 'dsh-yuanwei'); assert.equal(main.locale, 'dsh-yuanwei');
  const injected = main.inject();
  assert.deepEqual(Object.keys(injected), ['hooks']);
  assert.deepEqual(Object.keys(injected.hooks), ['workspaceList']);
  assert.equal(injected.hooks.workspaceList.getSnapshot().items[1].workspaceId, 'workspace-b');
  assert.equal(panel.name, 'sidebar.panellist'); assert.equal(panel.id, 'dsh-yuanwei'); assert.equal(panel.locale, 'dsh-yuanwei');
  assert.equal(panel.order, 21);
  assert.equal(typeof panel.label === 'function' ? panel.label() : panel.label, '按图寻源');
  assert.equal(panel.onClick, undefined, 'shell owns panel selection');
  const icon = h.panelList, logo = typeof icon.type === 'function' ? icon.type(icon.props) : icon;
  assert.equal(logo.type, 'svg'); assert.equal(text(logo), '');
  assert.equal(logo.props.width, 16); assert.equal(logo.props.height, 16);
  assert.equal(logo.props.viewBox, '0 0 24 24'); assert.equal(logo.props['aria-hidden'], true);
  assert.equal(logo.props.fill, 'none'); assert.equal(logo.props.stroke, 'currentColor');
  assert.equal(logo.props.strokeWidth, 1.6); assert.equal(logo.props.strokeLinecap, 'round'); assert.equal(logo.props.strokeLinejoin, 'round');
  assert.equal(logo.props.style?.background, undefined);
  const asset = readFileSync(new URL('../assets/nav-icon.svg', import.meta.url), 'utf8');
  const paths = elements(logo).filter(node => node.type === 'path');
  const circles = elements(logo).filter(node => node.type === 'circle');
  assert.equal(paths.length, 4); assert.equal(circles.length, 1);
  assert.equal(paths[0].props.d, 'M3 6.5 9 4l6 2.5L21 4v13.5L15 20l-6-2.5L3 20Z');
  assert.equal(circles[0].props.cx, 17.2); assert.equal(circles[0].props.cy, 9.6); assert.equal(circles[0].props.r, 1.9);
  for (const node of [...paths, ...circles]) {
    for (const [key, value] of Object.entries(node.props)) assert.ok(asset.includes(`${key}="${value}"`), 'sidebar mark must match the supplied packaged navigation SVG');
    assert.equal(node.props.fill, undefined); assert.equal(node.props.stroke, undefined, 'all geometry inherits currentColor');
  }
  for (const node of elements(logo)) assert.equal(node.props.onClick, undefined, 'shell owns panel selection');
  assert.deepEqual(h.opened, []);
});

test('the page header and navigation share the supplied currentColor line mark at their own sizes', async t => {
  const h = await using(t); await h.mount();
  const heading = h.nodes.find(node => node.type === 'span' && node.props.className === 'yuanwei-heading');
  const element = heading.children[0], logo = element.type(element.props);
  assert.equal(element.type.name, 'NavIcon'); assert.equal(h.panelList.props.viewBox, '0 0 24 24');
  assert.equal(logo.props.width, 18); assert.equal(logo.props.height, 18); assert.equal(logo.props.viewBox, '0 0 24 24');
  assert.equal(logo.props.fill, 'none'); assert.equal(logo.props.stroke, 'currentColor'); assert.equal(logo.props.strokeWidth, 1.6);
  const asset = readFileSync(new URL('../assets/nav-icon.svg', import.meta.url), 'utf8');
  const geometry = elements(logo).filter(node => node.type === 'path' || node.type === 'circle');
  assert.equal(geometry.filter(node => node.type === 'path').length, 4); assert.equal(geometry.filter(node => node.type === 'circle').length, 1);
  for (const node of geometry) {
    assert.equal(node.props.fill, undefined); assert.equal(node.props.stroke, undefined);
    for (const [key, value] of Object.entries(node.props)) assert.ok(asset.includes(`${key}="${value}"`), 'header must use the supplied monochrome navigation mark');
  }
  assert.doesNotMatch(source, /function Logo\b|#115347|#297B64|#FFF4D9/);
});

test('product branding is consistent across UI locales and package metadata without renaming technical IDs', async t => {
  const h = await using(t);
  const oldBrand = /\u539f\u59d4|Yuanwei/;
  for (const language of ['zh', 'en']) {
    const strings = h.registrations.locale[language];
    assert.equal(strings.title, '按图寻源'); assert.doesNotMatch(JSON.stringify(strings), oldBrand);
    for (const key of ['loading', 'error', 'graph', 'panelError', 'command']) assert.ok(strings[key].includes('按图寻源'), key);
    assert.ok(strings.command.includes('/yuanwei'));
    const metadata = JSON.parse(readFileSync(new URL(`../locale/${language}.json`, import.meta.url), 'utf8'));
    assert.equal(metadata.meta.title, '按图寻源'); assert.doesNotMatch(JSON.stringify(metadata), oldBrand);
  }
  const manifest = JSON.parse(readFileSync(new URL('../package.json', import.meta.url), 'utf8'));
  assert.equal(manifest.name, 'dsh-yuanwei'); assert.match(manifest.description, /按图寻源/);
  assert.equal(manifest.exports['./icon'], './icon.svg');
  assert.ok(manifest.files.includes('assets'), 'the supplied navigation SVG must ship in the package');
  const host = readFileSync(new URL('../index.js', import.meta.url), 'utf8');
  assert.match(host, /name: 'yuanwei', description: '按图寻源/);
  assert.match(host, /API_PATH = '\/api\/yuanwei'/); assert.doesNotMatch(host, oldBrand);
});

test('main initially resolves the remembered session workspace and loads HTML only as sandboxed srcDoc', async t => {
  const h = await using(t);
  await h.mount('session-b');
  assert.equal(h.calls[0].url, '/api/yuanwei?workspace=workspace-b&file=status.json');
  assert.equal(h.calls[0].options.credentials, 'same-origin');
  await h.reply('status.json', { workspaceId: 'workspace-b', state: 'current', root: '/fixture/project-b', analyzedCommit: 'b'.repeat(40), finishedAt: 42, hasGraph: true });
  assert.equal(h.find('select').props['aria-label'], '当前 DSH 工作区');
  assert.equal(h.find('select').props.value, 'workspace-b');
  assert.deepEqual(h.nodes.filter(node => node.type === 'option' && node.props.value).map(node => text(node)), ['Project A', 'Project B']);
  const html = '<!doctype html><title>Project B fixture</title>';
  const view = await h.reply('view.html', html);
  assert.equal(view.url, '/api/yuanwei?workspace=workspace-b&file=view.html');
  assert.equal(view.textReads, 1); assert.equal(view.jsonReads, 0);
  assert.equal(h.find('iframe').props.srcDoc, delivered(html));
  assert.equal(h.find('iframe').props.src, undefined);
  assert.equal(h.find('iframe').props.sandbox, 'allow-scripts allow-downloads');
  assert.equal(h.find('iframe').props.referrerPolicy, 'no-referrer');
});

test('unbound session defaults to the latest bound project, but explicit unbound selection stays and offers shortcuts', async t => {
  const h = await using(t); await h.mount();
  const boundWorkspaces = [{ workspaceId: 'removed', title: 'Removed' }, { workspaceId: 'workspace-b', title: 'Project B', root: '/fixture/project-b' }];
  await h.reply('status.json', { ...unbound('workspace-a'), boundWorkspaces });
  assert.equal(h.find('select').props.value, 'workspace-b');
  await h.reply('status.json', { ...graph('workspace-b'), boundWorkspaces });
  await h.reply('view.html', '<title>recent graph</title>');
  assert.ok(h.find('iframe'));
  assert.equal(h.calls.filter(call => isResource(call, 'opened')).length, 1);
  await h.advance(2000); await h.reply('status.json', { ...graph('workspace-b'), boundWorkspaces });
  assert.equal(h.calls.filter(call => isResource(call, 'opened')).length, 1, 'polling must not keep touching recency');
  await h.selectWorkspace('workspace-a'); await h.reply('status.json', { ...unbound('workspace-a'), boundWorkspaces });
  assert.equal(h.find('select').props.value, 'workspace-a'); assert.equal(h.find('iframe'), undefined);
  assert.equal(text(h.find('h2')), '这个工作区还没有绑定 Java 工程');
  assert.ok(h.nodes.some(node => node.type === 'button' && node.props.className === 'yuanwei-primary' && text(node) === '选择工程文件夹'));
  assert.equal(h.nodes.some(node => node.type === 'button' && text(node).includes('Removed')), false);
  await h.unmount(); await h.mount(); await h.reply('status.json', { ...unbound('workspace-a'), boundWorkspaces });
  assert.equal(h.find('select').props.value, 'workspace-a', 'explicit unbound choice survives navigation');
  await h.click('打开 Project B'); await h.reply('status.json', { ...graph('workspace-b'), boundWorkspaces });
  assert.equal(h.find('select').props.value, 'workspace-b');
});

test('a bound active session wins over another more recent project; no bindings keeps the empty state', async t => {
  const h = await using(t); await h.mount();
  await h.reply('status.json', { ...graph('workspace-a'), boundWorkspaces: [{ workspaceId: 'workspace-b', title: 'Recent B' }] });
  assert.equal(h.find('select').props.value, 'workspace-a');
  const empty = await using(t); await empty.mount(); await empty.reply('status.json', { ...unbound('workspace-a'), boundWorkspaces: [] });
  assert.equal(text(empty.find('h2')), '这个工作区还没有绑定 Java 工程'); assert.equal(empty.find('iframe'), undefined);
});

test('switching workspace clears draft root and picker and aborts the old bind request', async t => {
  const h = await using(t); await h.mount(); await h.reply('status.json', unbound('workspace-a'));
  await h.input('/fixture/old-draft'); await h.click('从 DSH 工作区选择…');
  assert.equal(h.pickerCalls.at(-1).options.selectedId, 'workspace-a');
  await h.click('绑定工程'); const old = h.calls.find(call => isResource(call, 'bind'));
  assert.equal(JSON.parse(old.options.body).root, '/fixture/old-draft');
  await h.selectWorkspace('workspace-b');
  assert.equal(old.options.signal.aborted, true);
  await h.reply('status.json', unbound('workspace-b'));
  assert.equal(h.find('input').props.value, '');
  assert.equal(h.find('input').props.placeholder, '/fixture/project-b');
  assert.equal(h.button('绑定工程').props.disabled, true);
  assert.equal(h.find('factorySlot'), undefined);
  assert.equal(h.alert(), '');
  await h.input('/fixture/project-b'); await h.click('绑定工程');
  const next = h.calls.find(call => call.pending && isResource(call, 'bind'));
  assert.equal(next.url, '/api/yuanwei?workspace=workspace-b&file=bind');
  assert.equal(h.button('正在绑定…').props.disabled, true);
});

test('locale translator identity changes preserve draft/picker and never restart status polling', async t => {
  const h = await using(t); await h.mount(); await h.reply('status.json', unbound('workspace-a'));
  await h.input('/fixture/keep-this-draft'); await h.click('从 DSH 工作区选择…');
  const statusCalls = () => h.calls.filter(call => isResource(call, 'status.json'));
  for (let i = 0; i < 20; i++) { h.setLocale(i % 2 ? 'en' : 'zh'); await h.render(); }
  assert.equal(h.find('input').props.value, '/fixture/keep-this-draft');
  assert.ok(h.find('factorySlot')); assert.equal(statusCalls().length, 1);
  await h.advance(1999); assert.equal(statusCalls().length, 1);
  await h.advance(1); assert.equal(statusCalls().length, 2);
  const pending = statusCalls().at(-1);
  for (let i = 0; i < 20; i++) { h.setLocale(i % 2 ? 'en' : 'zh'); await h.render(); }
  assert.equal(pending.options.signal.aborted, false); assert.equal(statusCalls().length, 2);
  await h.fail('status.json');
  assert.match(h.alert(), /Could not refresh 按图寻源 status/, 'an existing poll reads the latest translator via ref');
  assert.equal(h.find('input').props.value, '/fixture/keep-this-draft'); assert.ok(h.find('factorySlot'));
});

test('locale changes neither reload good HTML nor abort an existing graph transfer', async t => {
  const h = await using(t); await h.mount(); await h.reply('status.json', graph('workspace-a'));
  await h.reply('view.html', '<title>locale-stable graph</title>');
  const graphCalls = () => h.calls.filter(call => isResource(call, 'view.html'));
  h.setLocale('en'); await h.render();
  assert.equal(graphCalls().length, 1); assert.equal(h.find('iframe').props.srcDoc, delivered('<title>locale-stable graph</title>'));
  await h.advance(2000); await h.reply('status.json', graph('workspace-a', 2));
  const pending = graphCalls().at(-1); assert.equal(graphCalls().length, 2);
  for (let i = 0; i < 20; i++) { h.setLocale(i % 2 ? 'en' : 'zh'); await h.render(); }
  assert.equal(graphCalls().length, 2); assert.equal(pending.options.signal.aborted, false);
  await h.reply('view.html', 'Synthetic graph fixture failure', 503);
  assert.match(h.alert(), /Could not load 按图寻源 graph/);
  assert.equal(h.find('iframe').props.srcDoc, delivered('<title>locale-stable graph</title>'));
});

test('a successful status poll cannot erase a bind error; editing the path can dismiss it', async t => {
  const h = await using(t); await h.mount(); await h.reply('status.json', unbound('workspace-a'));
  await h.input('/fixture/not-a-java-root'); await h.click('绑定工程');
  await h.reply('bind', { error: '测试：请选择 Git 仓库根目录' }, 400);
  assert.equal(h.alert(), '测试：请选择 Git 仓库根目录');
  await h.advance(2000); await h.reply('status.json', unbound('workspace-a'));
  assert.equal(h.alert(), '测试：请选择 Git 仓库根目录');
  await h.input('/fixture/corrected-root'); assert.equal(h.alert(), '');
});

test('a stalled status request aborts after 15 seconds and the next poll can recover', async t => {
  const h = await using(t); await h.mount(); const first = h.calls[0];
  await h.advance(14999); assert.equal(first.options.signal.aborted, false); assert.equal(h.alert(), '');
  await h.advance(1); assert.equal(first.options.signal.aborted, true); assert.match(h.alert(), /按图寻源状态读取失败/);
  await h.advance(3999); assert.equal(h.calls.filter(call => isResource(call, 'status.json')).length, 1);
  await h.advance(1); await h.reply('status.json', unbound('workspace-a'));
  assert.equal(h.alert(), ''); assert.equal(h.clock.count(false), 2); // Body + plugin intent wake timers
});

test('a stalled bind times out, reenables its button and keeps the draft retryable', async t => {
  const h = await using(t); await h.mount(); await h.reply('status.json', unbound('workspace-a'));
  h.autoReply = call => { if (isResource(call, 'status.json')) call.reply(unbound('workspace-a')); };
  await h.input('/fixture/project-a'); await h.click('绑定工程');
  const bind = h.calls.find(call => isResource(call, 'bind'));
  assert.equal(h.button('正在绑定…').props.disabled, true);
  await h.advance(15000);
  assert.equal(bind.options.signal.aborted, true); assert.equal(h.button('绑定工程').props.disabled, false);
  assert.equal(h.find('input').props.value, '/fixture/project-a'); assert.match(h.alert(), /无法连接按图寻源/);
  assert.equal(h.clock.count(false), 2); // Body + plugin intent wake timers
});

test('body unmount aborts requests and releases timers and window/signal listeners', async t => {
  const h = await using(t); await h.mount(); const request = h.calls[0];
  assert.equal(h.listeners.get('focus').size, 1); assert.equal(h.listeners.get('online').size, 1);
  await h.unmount();
  assert.equal(request.options.signal.aborted, true);
  assert.equal(h.listeners.get('focus').size, 0); assert.equal(h.listeners.get('online').size, 0);
  assert.equal(h.clock.count(false), 1); assert.equal(h.clock.count(true), 0); // plugin-level serial intent wake only
  for (const controller of h.controllers) assert.equal(getEventListeners(controller.signal, 'abort').length, 0);
  assert.equal(h.hooks.lateUpdates, 0);
  await h.dispose(); assert.equal(h.clock.jobs.size, 0);
});

test('unmount during bind does not update disposed component state', async t => {
  const h = await using(t); await h.mount(); await h.reply('status.json', unbound('workspace-a'));
  await h.input('/fixture/project-a'); await h.click('绑定工程');
  await h.unmount(); assert.equal(h.hooks.lateUpdates, 0);
  assert.equal(h.clock.count(false), 1); // plugin-level serial intent wake only
});

test('command intent polls the string SessionId workspace and selects main once per marker', async t => {
  const h = await using(t); h.autoIntent = false;
  await h.mount('session-b'); await h.advance(2000);
  const intent = h.calls.find(call => isResource(call, 'intent.json'));
  assert.ok(intent);
  assert.equal(intent.url, '/api/yuanwei?workspace=workspace-b&file=intent.json&session=session-b');
  await h.reply('intent.json?session=session-b', { open: 7 });
  assert.deepEqual(h.opened, ['dsh-yuanwei']);
  await h.advance(2000); await h.reply('intent.json?session=session-b', { open: 7 });
  assert.deepEqual(h.opened, ['dsh-yuanwei']);
});

test('an old-session command intent cannot select main for the replacement session', async t => {
  const h = await using(t); h.autoIntent = false;
  await h.advance(2000);
  const old = h.calls.find(call => isResource(call, 'intent.json'));
  assert.ok(old);
  assert.equal(old.url, '/api/yuanwei?workspace=workspace-a&file=intent.json&session=session-a');
  await h.mount('session-b');
  assert.equal(old.options.signal.aborted, true); assert.equal(old.pending, false);
  old.reply({ open: 9 }); await h.flush(); // An aborted transport cannot deliver an old-session open.
  assert.deepEqual(h.opened, []);
  await h.advance(2000);
  const next = h.calls.find(call => call.pending && isResource(call, 'intent.json'));
  assert.ok(next);
  assert.equal(next.url, '/api/yuanwei?workspace=workspace-b&file=intent.json&session=session-b');
  // Ignoring A must not consume the marker and suppress a valid B intent.
  await h.reply('intent.json?session=session-b', { open: 9 });
  assert.deepEqual(h.opened, ['dsh-yuanwei']);
});

test('intent consumption is per session so A200 cannot discard B100', async t => {
  const h = await using(t); h.autoIntent = false;
  await h.advance(2000); await h.reply('intent.json?session=session-a', { open: 200 });
  assert.deepEqual(h.opened, ['dsh-yuanwei']);
  await h.mount('session-b');
  await h.advance(2000); await h.reply('intent.json?session=session-b', { open: 100 });
  assert.deepEqual(h.opened, ['dsh-yuanwei', 'dsh-yuanwei']);
  // Revisiting either session must retain its own consumed marker, not reopen.
  await h.mount('session-a');
  await h.advance(2000); await h.reply('intent.json?session=session-a', { open: 200 });
  await h.mount('session-b');
  await h.advance(2000); await h.reply('intent.json?session=session-b', { open: 100 });
  assert.deepEqual(h.opened, ['dsh-yuanwei', 'dsh-yuanwei']);
});

test('a synchronous selectPanel failure does not consume the intent and can retry', async t => {
  const h = await using(t); h.autoIntent = false;
  // Public selectPanel returns void: a synchronous throw is an unsuccessful open.
  h.selectPanelError = new Error('Synthetic selectPanel fixture failure');
  await h.advance(2000); await h.reply('intent.json?session=session-a', { open: 100 });
  assert.deepEqual(h.opened, []);
  h.selectPanelError = undefined;
  await h.advance(3999); assert.equal(h.calls.filter(call => isResource(call, 'intent.json')).length, 1);
  await h.advance(1); await h.reply('intent.json?session=session-a', { open: 100 });
  assert.deepEqual(h.opened, ['dsh-yuanwei']);
  await h.advance(2000); await h.reply('intent.json?session=session-a', { open: 100 });
  assert.deepEqual(h.opened, ['dsh-yuanwei']);
});

test('the shared Fetch endpoint encodes workspace/session separately and preserves POST JSON', async t => {
  const id = 'workspace /?#中文', session = 'session &/?中文', root = '/fixture/project with spaces/中文';
  const h = await using(t, [{ workspaceId: id, title: 'Encoded fixture', path: root, sessionIds: [session] }]);
  h.autoIntent = false; await h.mount(session);
  assert.equal(h.calls[0].url, `/api/yuanwei?workspace=${encodeURIComponent(id)}&file=status.json`);
  await h.reply('status.json', unbound(id)); await h.input(root); await h.click('绑定工程');
  const bind = h.calls.find(call => isResource(call, 'bind'));
  assert.equal(bind.options.method, 'POST'); assert.equal(bind.options.headers['Content-Type'], 'application/json');
  assert.deepEqual(JSON.parse(bind.options.body), { root });
  await h.reply('bind', unbound(id)); await h.advance(2000);
  const intent = h.calls.find(call => isResource(call, 'intent.json'));
  assert.equal(intent.url, `/api/yuanwei?workspace=${encodeURIComponent(id)}&file=intent.json&session=${encodeURIComponent(session)}`);
  await h.reply(`intent.json?session=${encodeURIComponent(session)}`, { open: 1 });
  assert.deepEqual(h.opened, ['dsh-yuanwei']);
  for (const call of h.calls) assert.equal(new URL(call.url, 'https://fixture.invalid').pathname, '/api/yuanwei');
});

test('rebinding the same workspace hides the old root HTML and cancels its pending update', async t => {
  const h = await using(t), first = graph('workspace-a'), update = graph('workspace-a', 2);
  await h.mount(); await h.reply('status.json', first); await h.reply('view.html', '<title>root A</title>');
  await h.advance(2000); await h.reply('status.json', update);
  const old = h.calls.find(call => call.pending && isResource(call, 'view.html'));
  let releaseOld; old.textBody = new Promise(resolve => { releaseOld = resolve; });
  await h.reply('view.html', '<title>deferred root A</title>');
  // Root changes alone must invalidate HTML, even if old fixtures have neither
  // graphVersion nor a distinct commit/finishedAt for the target's last-good.
  const target = { ...update, root: '/fixture/rebound-project-b' };
  await h.click('设置'); await h.click('选择工程文件夹'); await h.input(target.root); await h.click('绑定工程');
  await h.reply('bind', target);
  assert.equal(old.options.signal.aborted, true); assert.equal(h.find('iframe'), undefined);
  await toggleStatus(h); assert.ok(text(h.tree).includes(target.root));
  await h.reply('view.html', '<title>root B</title>');
  releaseOld('<title>late root A</title>'); await h.render();
  assert.equal(h.find('iframe').props.srcDoc, delivered('<title>root B</title>'));
});

test('polls begun before or during binding cannot overwrite its newer root or report stale errors', async t => {
  for (const timing of ['before', 'during']) {
    for (const failure of [false, true]) {
      const h = await using(t), first = graph('workspace-a'), target = { ...graph('workspace-a', 2), root: '/fixture/rebound-project-b' };
      await h.mount(); await h.reply('status.json', first); await h.reply('view.html', '<title>root A</title>');
      if (timing === 'before') await h.advance(2000);
      await h.click('设置'); await h.click('选择工程文件夹'); await h.input(target.root); await h.click('绑定工程');
      if (timing === 'during') await h.advance(2000);
      await h.reply('bind', target); await h.reply('view.html', '<title>root B</title>');
      if (failure) await h.reply('status.json', { error: 'Synthetic stale poll failure' }, 503);
      else await h.reply('status.json', first);
      await toggleStatus(h); assert.ok(text(h.tree).includes(target.root), `${timing}/${failure}: target root must remain`);
      assert.ok(!text(h.tree).includes(first.root), `${timing}/${failure}: previous root must not return`);
      assert.equal(h.find('iframe').props.srcDoc, delivered('<title>root B</title>')); assert.equal(h.alert(), '');
    }
  }
});

test('graph requests pin the build version and version-only changes reload; 409 retries never replace good HTML', async t => {
  const h = await using(t), one = { ...graph('workspace-a'), graphVersion: 'build /?&中文' };
  await h.mount(); await h.reply('status.json', one);
  const first = h.calls.find(call => call.pending && isResource(call, 'view.html'));
  assert.equal(first.url, `/api/yuanwei?workspace=workspace-a&file=view.html&version=${encodeURIComponent(one.graphVersion)}`);
  assert.deepEqual([...new URL(first.url, 'https://fixture.invalid').searchParams.keys()], ['workspace', 'file', 'version']);
  await h.reply(`view.html?version=${encodeURIComponent(one.graphVersion)}`, '<title>build one</title>');
  const two = { ...one, graphVersion: 'build:two&next=fixture' };
  await h.advance(2000); await h.reply('status.json', two);
  const next = h.calls.find(call => call.pending && isResource(call, 'view.html'));
  assert.equal(new URL(next.url, 'https://fixture.invalid').searchParams.get('version'), two.graphVersion);
  await h.reply(`view.html?version=${encodeURIComponent(two.graphVersion)}`, 'Synthetic superseded version', 409);
  assert.equal(h.find('iframe').props.srcDoc, delivered('<title>build one</title>')); assert.match(h.alert(), /按图寻源图谱读取失败/);
  await h.advance(2000); await h.reply('status.json', { ...two });
  await h.reply(`view.html?version=${encodeURIComponent(two.graphVersion)}`, '<title>build two</title>');
  assert.equal(h.find('iframe').props.srcDoc, delivered('<title>build two</title>')); assert.equal(h.alert(), '');
});

test('graph metadata reloads HTML text and a late aborted older body cannot replace the latest srcDoc', async t => {
  const h = await using(t), one = graph('workspace-a'), two = { ...one, analyzedCommit: '2'.repeat(40) }, three = { ...two, finishedAt: 3 };
  await h.mount(); await h.reply('status.json', one); await h.reply('view.html', '<title>first</title>');
  const firstKey = h.find('iframe').props.key;
  await h.advance(2000); await h.reply('status.json', two);
  const old = h.calls.find(call => call.pending && isResource(call, 'view.html'));
  let releaseOld; old.textBody = new Promise(resolve => { releaseOld = resolve; });
  await h.reply('view.html', '<title>deferred body</title>');
  await h.advance(2000); await h.reply('status.json', three);
  assert.equal(old.options.signal.aborted, true); assert.equal(h.find('iframe').props.srcDoc, delivered('<title>first</title>'));
  await h.reply('view.html', '<title>latest</title>');
  releaseOld('<title>older late response</title>'); await h.render();
  assert.equal(h.find('iframe').props.srcDoc, delivered('<title>latest</title>'));
  assert.notEqual(h.find('iframe').props.key, firstKey); assert.equal(h.find('iframe').props.src, undefined);
  await h.advance(2000); await h.reply('status.json', { ...three });
  assert.equal(h.calls.filter(call => isResource(call, 'view.html')).length, 3);
});

test('a first HTML failure retries at the same commit; failed updates retain the last HTML and its error', async t => {
  const h = await using(t), one = graph('workspace-a'), two = graph('workspace-a', 2);
  await h.mount(); await h.reply('status.json', one); await h.reply('view.html', 'Synthetic HTTP fixture error', 503);
  assert.equal(h.find('iframe'), undefined); assert.match(h.alert(), /按图寻源图谱读取失败/);
  await h.advance(2000); await h.reply('status.json', { ...one });
  assert.match(h.alert(), /按图寻源图谱读取失败/); // Successful status is not successful graph delivery.
  await h.reply('view.html', '<title>first good</title>'); assert.equal(h.alert(), '');
  await h.advance(2000); await h.reply('status.json', two); await h.reply('view.html', 'Synthetic update failure', 503);
  assert.equal(h.find('iframe').props.srcDoc, delivered('<title>first good</title>')); assert.match(h.alert(), /按图寻源图谱读取失败/);
  await h.advance(2000); await h.reply('status.json', { ...two });
  assert.equal(h.find('iframe').props.srcDoc, delivered('<title>first good</title>')); assert.match(h.alert(), /按图寻源图谱读取失败/);
  await h.reply('view.html', '<title>second good</title>');
  assert.equal(h.find('iframe').props.srcDoc, delivered('<title>second good</title>')); assert.equal(h.alert(), '');
  await h.advance(2000); await h.reply('status.json', graph('workspace-a', 3)); await h.reply('view.html', '  ');
  assert.equal(h.find('iframe').props.srcDoc, delivered('<title>second good</title>')); assert.match(h.alert(), /按图寻源图谱读取失败/);
});

test('workspace changes clear srcDoc and abort old graph bodies without leaking late HTML into the new workspace', async t => {
  const h = await using(t); await h.mount(); await h.reply('status.json', graph('workspace-a'));
  await h.reply('view.html', '<title>workspace A</title>');
  await h.advance(2000); await h.reply('status.json', graph('workspace-a', 2));
  const old = h.calls.find(call => call.pending && isResource(call, 'view.html'));
  let releaseOld; old.textBody = new Promise(resolve => { releaseOld = resolve; });
  await h.reply('view.html', '<title>deferred A</title>');
  await h.selectWorkspace('workspace-b'); assert.equal(h.find('iframe'), undefined); assert.equal(old.options.signal.aborted, true);
  await h.reply('status.json', graph('workspace-b'));
  const next = h.calls.find(call => call.pending && isResource(call, 'view.html'));
  assert.equal(new URL(next.url, 'https://fixture.invalid').searchParams.get('workspace'), 'workspace-b');
  await h.reply('view.html', '<title>workspace B</title>');
  releaseOld('<title>late workspace A</title>'); await h.render();
  assert.equal(h.find('iframe').props.srcDoc, delivered('<title>workspace B</title>'));
  assert.equal(h.find('iframe').props.sandbox, 'allow-scripts allow-downloads'); assert.equal(h.find('iframe').props.src, undefined);
});

test('graph transfer has a separate 60 second deadline and same-commit status polling can recover', async t => {
  const h = await using(t), current = graph('workspace-a');
  await h.mount(); await h.reply('status.json', current);
  const old = h.calls.find(call => call.pending && isResource(call, 'view.html'));
  h.autoReply = call => { if (isResource(call, 'status.json')) call.reply({ ...current }); };
  await h.advance(59999); assert.equal(old.options.signal.aborted, false); assert.equal(h.alert(), '');
  await h.advance(1); assert.equal(old.options.signal.aborted, true); assert.match(h.alert(), /按图寻源图谱读取失败/);
  await h.advance(2000); await h.reply('view.html', '<title>recovered same commit</title>');
  assert.equal(h.find('iframe').props.srcDoc, delivered('<title>recovered same commit</title>'));
  assert.equal(h.alert(), ''); assert.equal(h.clock.count(false), 2); // Body + plugin intent wake timers
});

test('unmount aborts an outstanding HTML request and clears its deadline and listeners', async t => {
  const h = await using(t); await h.mount(); await h.reply('status.json', graph('workspace-a'));
  const request = h.calls.find(call => call.pending && isResource(call, 'view.html'));
  await h.unmount(); assert.equal(request.options.signal.aborted, true); assert.equal(h.hooks.lateUpdates, 0);
  assert.equal(h.clock.count(false), 1); assert.equal(h.clock.count(true), 0);
  assert.equal(h.listeners.get('focus').size, 0); assert.equal(h.listeners.get('online').size, 0);
  for (const controller of h.controllers) assert.equal(getEventListeners(controller.signal, 'abort').length, 0);
});

test('a session without a workspace discovers recent bindings through a registered workspace only', async t => {
  const h = await using(t, workspaces, 'session-without-workspace'); await h.mount();
  assert.equal(h.calls[0].url, '/api/yuanwei?workspace=workspace-a&file=status.json');
  await h.reply('status.json', { ...unbound('workspace-a'), boundWorkspaces: [{ workspaceId: 'workspace-b' }] });
  assert.equal(h.find('select').props.value, 'workspace-b');
  assert.equal(h.calls.at(-1).url, '/api/yuanwei?workspace=workspace-b&file=status.json');
  assert.equal(h.calls.filter(call => isResource(call, 'intent.json')).length, 0);
});

test('without a current workspace even a bound discovery project yields to the newest binding', async t => {
  const h = await using(t, workspaces, null); await h.mount();
  await h.reply('status.json', { ...graph('workspace-a'), boundWorkspaces: [{ workspaceId: 'workspace-b' }, { workspaceId: 'workspace-a' }] });
  assert.equal(h.find('select').props.value, 'workspace-b'); assert.equal(h.find('iframe'), undefined);
  assert.equal(h.calls.filter(call => isResource(call, 'view.html')).length, 0, 'a discovery graph must never flash before fallback');
});

test('main without any mounted session offers all workspaces and can load a chosen graph', async t => {
  const h = await using(t, workspaces, null); await h.mount();
  assert.equal(h.find('select').props['aria-label'], '当前 DSH 工作区');
  assert.equal(h.find('select').props.value, 'workspace-a');
  assert.deepEqual(h.nodes.filter(node => node.type === 'option' && node.props.value).map(node => node.props.value), ['workspace-a', 'workspace-b']);
  await h.reply('status.json', { ...unbound('workspace-a'), boundWorkspaces: [] });
  await h.selectWorkspace('workspace-b'); await h.reply('status.json', graph('workspace-b'));
  await h.reply('view.html', '<title>session-free workspace B</title>');
  assert.equal(h.find('iframe').props.srcDoc, delivered('<title>session-free workspace B</title>'));
  await h.advance(2000);
  assert.ok(h.calls.filter(call => isResource(call, 'status.json')).slice(1).every(call => new URL(call.url, 'https://fixture.invalid').searchParams.get('workspace') === 'workspace-b'));
  assert.equal(h.calls.filter(call => isResource(call, 'intent.json')).length, 0);
});

test('a late workspace list resolves the remembered session even after conversation unmount', async t => {
  const h = await using(t, [], 'session-b'); await h.setSession(undefined); await h.mount();
  assert.equal(h.find('select').props.value, ''); assert.equal(h.calls.length, 0);
  await h.setWorkspaces(workspaces);
  assert.equal(h.find('select').props.value, 'workspace-b');
  assert.equal(h.calls.at(-1).url, '/api/yuanwei?workspace=workspace-b&file=status.json');
});

test('a newly mounted session without a workspace starts safe registered-workspace discovery', async t => {
  const h = await using(t); await h.setSession('session-without-workspace'); await h.mount();
  assert.equal(h.find('select').props.value, 'workspace-a');
  assert.equal(h.calls[0].url, '/api/yuanwei?workspace=workspace-a&file=status.json');
});

test('main remembers the last mounted conversation workspace before the shell unmounts that session', async t => {
  const h = await using(t); await h.setSession('session-b'); await h.setSession(undefined); await h.mount();
  assert.equal(h.find('select').props.value, 'workspace-b');
  assert.equal(h.calls[0].url, '/api/yuanwei?workspace=workspace-b&file=status.json');
});

test('session switches do not override the selected main workspace or restart its pending status request', async t => {
  const h = await using(t); await h.mount();
  const request = h.calls.find(call => isResource(call, 'status.json'));
  await h.setSession('session-b'); await h.render();
  assert.equal(h.find('select').props.value, 'workspace-a'); assert.equal(request.options.signal.aborted, false);
  assert.equal(h.calls.filter(call => isResource(call, 'status.json')).length, 1);
  await h.reply('status.json', unbound('workspace-a')); await h.input('/fixture/keep-selected-a');
  await h.setSession(undefined); await h.render();
  assert.equal(h.find('select').props.value, 'workspace-a'); assert.equal(h.find('input').props.value, '/fixture/keep-selected-a');
  await h.selectWorkspace('workspace-b');
  assert.equal(h.calls.at(-1).url, '/api/yuanwei?workspace=workspace-b&file=status.json');
});

test('an automatic default does not override the next bound session after main remount', async t => {
  const h = await using(t); await h.mount(); assert.equal(h.find('select').props.value, 'workspace-a');
  await h.reply('status.json', graph('workspace-a'));
  await h.unmount(); await h.setSession('session-b'); await h.mount();
  assert.equal(h.find('select').props.value, 'workspace-b');
  assert.equal(h.calls.at(-1).url, '/api/yuanwei?workspace=workspace-b&file=status.json');
  await h.reply('status.json', graph('workspace-b'));
  assert.equal(h.find('select').props.value, 'workspace-b');
});

test('an automatic fallback also rechecks the next session instead of becoming a hand choice', async t => {
  const h = await using(t); await h.mount();
  await h.reply('status.json', { ...unbound('workspace-a'), boundWorkspaces: [{ workspaceId: 'workspace-b' }] });
  await h.reply('status.json', graph('workspace-b'));
  await h.unmount(); await h.setSession('session-a'); await h.mount();
  assert.equal(h.find('select').props.value, 'workspace-a');
  await h.reply('status.json', graph('workspace-a'));
  assert.equal(h.find('select').props.value, 'workspace-a');
});

test('an explicit workspace choice survives real main unmount/remounts over changing sessions', async t => {
  const h = await using(t); await h.mount(); await h.selectWorkspace('workspace-b');
  const pending = h.calls.find(call => call.pending && isResource(call, 'status.json'));
  await h.unmount(); assert.equal(pending.options.signal.aborted, true); assert.equal(h.hooks.slots.length, 0);
  await h.setSession('session-a'); await h.mount();
  assert.equal(h.find('select').props.value, 'workspace-b');
  assert.equal(h.calls.at(-1).url, '/api/yuanwei?workspace=workspace-b&file=status.json');
  await h.reply('status.json', unbound('workspace-b')); await h.unmount();
  await h.setSession(undefined); await h.mount();
  assert.equal(h.find('select').props.value, 'workspace-b');
  assert.equal(h.calls.at(-1).url, '/api/yuanwei?workspace=workspace-b&file=status.json');
});

test('command intent remains scoped to the active session without replacing a chosen main workspace', async t => {
  const h = await using(t); h.autoIntent = false; await h.mount(); await h.selectWorkspace('workspace-b');
  const status = h.calls.find(call => call.pending && isResource(call, 'status.json'));
  await h.advance(2000);
  const intent = h.calls.find(call => isResource(call, 'intent.json'));
  assert.equal(intent.url, '/api/yuanwei?workspace=workspace-a&file=intent.json&session=session-a');
  await h.reply('intent.json?session=session-a', { open: 1 });
  assert.deepEqual(h.opened, ['dsh-yuanwei']); assert.equal(h.find('select').props.value, 'workspace-b');
  assert.equal(status.options.signal.aborted, false);
});

test('plugin disposal also aborts an outstanding command-intent request', async t => {
  const h = await using(t); h.autoIntent = false;
  assert.equal(h.subscriptions.mounted.size, 3); assert.equal(h.subscriptions.workspaces.size, 2); assert.equal(h.subscriptions.tabs.size, 1);
  await h.advance(2000); const request = h.calls.find(call => isResource(call, 'intent.json'));
  assert.ok(request); assert.equal(request.pending, true);
  await h.dispose(); assert.equal(request.options.signal.aborted, true);
  assert.equal(h.clock.jobs.size, 0);
  assert.equal(h.subscriptions.mounted.size, 0); assert.equal(h.subscriptions.workspaces.size, 0); assert.equal(h.subscriptions.tabs.size, 0);
  const before = h.calls.length;
  h.notifyMounted(); h.notifyWorkspaces(); h.notifyWindow('focus'); h.notifyWindow('online');
  await h.advance(120000);
  assert.equal(h.calls.length, before); assert.equal(h.clock.jobs.size, 0);
  for (const controller of h.controllers) assert.equal(getEventListeners(controller.signal, 'abort').length, 0);
});

test('intent failures back off 4/8/16/32/60 seconds, capped at 60 seconds despite same-target event storms', async t => {
  const h = await using(t); h.autoIntent = false;
  const intentCalls = () => h.calls.filter(call => isResource(call, 'intent.json'));
  const storm = async () => {
    for (let i = 0; i < 100; i++) { h.notifyMounted(); h.notifyWorkspaces(); }
    await h.flush();
  };
  await storm(); await h.advance(1999); assert.equal(intentCalls().length, 0);
  await h.advance(1); assert.equal(intentCalls().length, 1); assert.equal(intentCalls()[0].at, 2000);
  for (const delay of [4000, 8000, 16000, 32000, 60000, 60000]) {
    const previous = intentCalls().at(-1), count = intentCalls().length;
    await h.reply('intent.json', { error: 'Synthetic intent fixture failure' }, 503);
    await storm(); assert.equal(intentCalls().length, count);
    await h.advance(delay - 1); await storm(); assert.equal(intentCalls().length, count);
    await h.advance(1);
    assert.equal(intentCalls().length, count + 1);
    assert.equal(intentCalls().at(-1).at - previous.at, delay);
    assert.equal(intentCalls().filter(call => call.pending).length, 1);
    assert.equal(h.clock.count(true), 0, 'intent must use serial timeouts rather than setInterval');
  }
  await h.reply('intent.json', { open: 0 });
  const count = intentCalls().length;
  await storm(); await h.advance(1999); assert.equal(intentCalls().length, count);
  await h.advance(1); assert.equal(intentCalls().length, count + 1, 'success resets the delay to 2 seconds');
  assert.equal(h.maxIntentInFlight, 1);
});

test('a slow intent request remains the only in-flight request and completion starts the next two-second wait', async t => {
  const h = await using(t); h.autoIntent = false;
  const intentCalls = () => h.calls.filter(call => isResource(call, 'intent.json'));
  await h.advance(2000); const first = intentCalls()[0];
  for (let i = 0; i < 100; i++) { h.notifyMounted(); h.notifyWorkspaces(); }
  await h.advance(10000);
  assert.equal(intentCalls().length, 1); assert.equal(first.pending, true);
  assert.equal(first.options.signal.aborted, false); assert.equal(h.maxIntentInFlight, 1);
  await h.reply('intent.json', { open: 3 }); assert.deepEqual(h.opened, ['dsh-yuanwei']);
  for (let i = 0; i < 100; i++) { h.notifyMounted(); h.notifyWorkspaces(); }
  await h.advance(1999); assert.equal(intentCalls().length, 1);
  await h.advance(1); assert.equal(intentCalls().length, 2); assert.equal(intentCalls()[1].at, 14000);
  assert.equal(h.maxIntentInFlight, 1);
});

test('a session switch resets failed intent backoff, aborts old ownership and still respects the new base delay', async t => {
  const h = await using(t); h.autoIntent = false;
  const intentCalls = () => h.calls.filter(call => isResource(call, 'intent.json'));
  await h.advance(2000); await h.fail('intent.json');
  await h.advance(1000); await h.setSession('session-b');
  for (let i = 0; i < 100; i++) { h.notifyMounted(); h.notifyWorkspaces(); }
  await h.advance(1999); assert.equal(intentCalls().length, 1);
  await h.advance(1); const second = intentCalls().at(-1);
  assert.equal(second.at, 5000); assert.equal(new URL(second.url, 'https://fixture.invalid').searchParams.get('session'), 'session-b');
  await h.setSession('session-a'); assert.equal(second.options.signal.aborted, true);
  assert.equal(second.pending, false); assert.deepEqual(h.opened, []);
  await h.advance(1999); assert.equal(intentCalls().length, 2);
  await h.advance(1); assert.equal(intentCalls().length, 3);
  assert.equal(h.maxIntentInFlight, 1);
});

test('workspace-list subscription wakes a newly owned session without polling unrelated workspaces', async t => {
  const h = await using(t, []); h.autoIntent = false;
  await h.advance(6000); assert.equal(h.calls.length, 0);
  await h.setWorkspaces(workspaces);
  for (let i = 0; i < 100; i++) h.notifyWorkspaces();
  await h.advance(1999); assert.equal(h.calls.length, 0);
  await h.advance(1);
  assert.equal(h.calls.length, 1); assert.ok(isResource(h.calls[0], 'intent.json?session=session-a'));
  assert.equal(new URL(h.calls[0].url, 'https://fixture.invalid').searchParams.get('workspace'), 'workspace-a');
});

test('status errors back off under focus/online storms with one request in flight and reset after success', async t => {
  const h = await using(t); await h.mount();
  const statusCalls = () => h.calls.filter(call => isResource(call, 'status.json'));
  const storm = async () => {
    for (let i = 0; i < 100; i++) { h.notifyWindow('focus'); h.notifyWindow('online'); }
    await h.flush();
  };
  await storm(); await h.advance(5000);
  assert.equal(statusCalls().length, 1); assert.equal(statusCalls()[0].pending, true);
  await h.fail('status.json');
  for (const delay of [4000, 8000]) {
    const count = statusCalls().length;
    await storm(); await h.advance(delay - 1); await storm(); assert.equal(statusCalls().length, count);
    await h.advance(1); assert.equal(statusCalls().length, count + 1);
    assert.equal(statusCalls().filter(call => call.pending).length, 1);
    if (delay === 4000) await h.fail('status.json');
  }
  await h.reply('status.json', unbound('workspace-a'));
  const count = statusCalls().length;
  await storm(); await h.advance(1999); assert.equal(statusCalls().length, count);
  await h.advance(1); assert.equal(statusCalls().length, count + 1);
  assert.equal(h.clock.count(true), 0);
});

test('main wraps Body in a session-independent class boundary with manual retry only', async t => {
  const h = await using(t); await h.mount();
  const wrapper = h.tree, Boundary = wrapper.type, child = wrapper.props.children;
  assert.equal(Boundary.name, 'PanelErrorBoundary'); assert.equal(wrapper.props.key, undefined);
  assert.equal(Object.getPrototypeOf(Boundary.prototype), h.react.Component.prototype);
  const boundary = new Boundary(wrapper.props);
  assert.equal(boundary.render(), child);
  const reason = new Error('Synthetic selector fixture: sel is undefined');
  boundary.state = { ...boundary.state, ...Boundary.getDerivedStateFromError(reason) };
  const before = { updates: boundary.stateUpdates, timers: h.clock.jobs.size, selectors: h.selectorCalls.length };
  let failed;
  for (let i = 0; i < 20; i++) {
    failed = boundary.render(); assert.equal(failed.props.role, 'alert');
    assert.match(text(failed), /按图寻源面板出错/); assert.match(text(failed), /Error: Synthetic selector fixture: sel is undefined/);
    assert.ok(!elements(failed).includes(child), 'failed boundary must not return its child');
  }
  assert.equal(boundary.stateUpdates, before.updates, 'render must not clear errors or automatically retry');
  assert.equal(h.clock.jobs.size, before.timers); assert.equal(h.selectorCalls.length, before.selectors);
  const retry = elements(failed).find(node => node.type === 'button' && text(node) === '重试面板');
  assert.ok(retry); assert.equal(retry.props.type, 'button');
  retry.props.onClick(); assert.equal(boundary.stateUpdates, before.updates + 1); assert.equal(boundary.render(), child);
  await h.setSession('session-b'); await h.render();
  assert.equal(h.tree.type, Boundary); assert.equal(h.tree.props.key, undefined);
  assert.equal(h.find('select').props.value, 'workspace-a');
  // No assertion here claims ReactDOM caught a thrown child or really remounted
  // it: the harness verifies the wrapper, class state and retry callback only.
});

test('boundary fallback is localized, keeps a bounded cause and survives a throwing translator', async t => {
  const h = await using(t); await h.mount();
  const Boundary = h.tree.type, child = h.tree.props.children;
  const boundary = new Boundary({ children: child, t: key => h.registrations.locale.en[key] });
  boundary.state = { ...boundary.state, ...Boundary.getDerivedStateFromError(new TypeError('X'.repeat(1000))) };
  let fallback = boundary.render();
  assert.match(text(fallback), /按图寻源 panel error/);
  const cause = elements(fallback).find(node => node.type === 'pre');
  assert.ok(cause); assert.match(text(cause), /^TypeError: X+/); assert.ok(text(cause).length <= 400);
  assert.ok(elements(fallback).some(node => node.type === 'button' && text(node) === 'Retry panel'));
  boundary.props = { children: child, t() { throw new Error('Synthetic locale fixture failure'); } };
  fallback = boundary.render(); assert.match(text(fallback), /按图寻源面板出错/); assert.match(text(fallback), /重试面板/);
  const unknown = Boundary.getDerivedStateFromError({ get message() { throw new Error('Synthetic hostile error fixture'); } });
  boundary.state = { ...boundary.state, ...unknown };
  assert.match(text(boundary.render()), /Unknown panel error/);
});

async function liveFrame(h) {
  await h.mount(); await h.reply('status.json', graph('workspace-a'));
  await h.reply('view.html', '<!doctype html><title>Owned graph fixture</title>');
  return attachFrame(h);
}

async function attachFrame(h) {
  const posted = [], frame = { isConnected: true, contentWindow: { postMessage(data) { posted.push(data); } } };
  h.find('iframe').props.ref.current = frame;
  h.find('iframe').props.onLoad({ target: frame }); await h.flush();
  return { frame, posted, send: async data => { h.notifyWindow('message', { source: frame.contentWindow, origin: 'null', data: { source: 'yuanwei-viewer', ...data } }); await h.flush(); } };
}

function keepStatusHealthy(h) { h.autoReply = call => { if (isResource(call, 'status.json')) call.reply(graph('workspace-a')); }; }
const restores = live => live.posted.filter(message => message.type === 'restore');

test('main retains its desktop header, adds progress access and keeps container-aware layout without a float or menu', async t => {
  const h = await using(t); await h.mount(); await h.reply('status.json', { ...graph('workspace-a'), durationMs: 1250 });
  await h.reply('view.html', '<title>full main graph</title>');
  const header = h.find('header'), css = text(h.find('style'));
  assert.equal(header.props.className, 'yuanwei-header');
  assert.match(css, /\.yuanwei-header\s*\{[^}]*flex:\s*0 0 48px/);
  assert.match(css, /\.yuanwei-header\s*\{[^}]*white-space:\s*nowrap/);
  assert.equal(text(header.children[0]), '按图寻源'); assert.equal(header.children[1].type, 'select');
  assert.equal(header.children[2].type, 'div');
  assert.equal(h.find('details'), undefined); assert.equal(h.find('summary'), undefined);
  assert.deepEqual(elements(header).filter(node => node.type === 'button' && node.props.className !== 'yuanwei-status-summary').map(n=>n.props['aria-label']||text(n)), ['重新分析', '更多分析方式', '分析进度', '设置']);
  assert.ok(elements(header).some(node => node.props['data-yuanwei-progress-anchor']));
  assert.equal(elements(header).filter(node => node.props.role === 'status').length, 1);
  assert.ok(elements(header).some(node => node.props.role === 'status' && text(node) === '已分析 · 1111111 · 1s · 自动增量更新: 关'));
  assert.match(css, /\.yuanwei-panel\s*\{[^}]*container:\s*yuanwei \/ inline-size/);
  assert.match(css, /@container yuanwei \(max-width:780px\)\s*\{\s*\.yuanwei-header\s*\{[^}]*display:grid/);
  assert.match(css, /\.yuanwei-status\s*\{[^}]*min-width:0/);
  assert.equal(h.find('iframe').props.style.minHeight, 0); assert.equal(h.find('iframe').props.style.flex, '1 1 0');
  assert.equal(h.nodes.find(node => /yuanwei-(?:menu|narrow)/.test(node.props.className ?? '')), undefined);
  assert.equal(h.nodes.find(node => node.props['data-yuanwei-floating'] !== undefined), undefined);
  assert.equal(h.nodes.find(node => node.type === 'button' && /浮出|停靠|浮窗/.test(text(node))), undefined);
  assert.doesNotMatch(css, /yuanwei-(?:menu|narrow)|data-yuanwei-floating/);
  assert.doesNotMatch(css, /\.yuanwei-frame\s*\{[^}]*display:\s*none/);
});

test('T59b ordinary 7s loading and same-WindowProxy document refresh never force remount or warn', async t => {
  const h = await using(t), live = await liveFrame(h); keepStatusHealthy(h);
  const key = h.find('iframe').props.key;
  await h.advance(7000); assert.equal(h.find('iframe').props.key, key); assert.equal(h.alert(), '');
  await live.send({ type: 'ready', documentId: 'ordinary-0', route: '#method/owned', state: { detailOpen: true } });
  for (let n = 1; n <= 3; n++) {
    await live.send({ type: 'loading', documentId: `ordinary-${n - 1}` });
    await h.advance(7000); assert.equal(h.find('iframe').props.key, key); assert.doesNotMatch(h.alert(), /自动恢复|导航恢复/);
    h.find('iframe').props.onLoad({ target: live.frame }); await h.flush();
    await live.send({ type: 'ready', documentId: `ordinary-${n}`, route: '#functions', state: { detailOpen: false } });
    const restore = restores(live).at(-1);
    assert.equal(restore.route, '#method/owned'); assert.equal(restore.state.detailOpen, true);
    await live.send({ type: 'route', documentId: `ordinary-${n}`, route: '#method/owned', state: { detailOpen: true }, restored: true });
    assert.equal(h.find('iframe').props.key, key); assert.doesNotMatch(h.alert(), /自动恢复|导航恢复/);
  }
});

test('T59b loaded capable silence waits 20s, limits automatic recovery to two, and heartbeat clears hung warning', async t => {
  const h = await using(t); let live = await liveFrame(h); keepStatusHealthy(h);
  await live.send({ type: 'ready', documentId: 'silent-0', route: '#method/owned', state: { detailOpen: false } });
  let key = h.find('iframe').props.key;
  await live.send({ type: 'error', documentId: 'silent-0', code: 'script-failed' });
  await live.send({ type: 'error', documentId: 'silent-0', code: 'external-navigation-blocked' });
  await h.advance(19999); assert.equal(h.find('iframe').props.key, key); assert.equal(h.alert(), '');
  await h.advance(1); assert.notEqual(h.find('iframe').props.key, key);
  for (let attempt = 1; attempt <= 2; attempt++) {
    live = await attachFrame(h); key = h.find('iframe').props.key;
    await live.send({ type: 'ready', documentId: `silent-${attempt}`, route: '#functions', state: { detailOpen: true } });
    await h.advance(19999); assert.equal(h.find('iframe').props.key, key); assert.equal(h.alert(), '');
    await h.advance(2001);
    if (attempt === 1) assert.notEqual(h.find('iframe').props.key, key);
    else { assert.equal(h.find('iframe').props.key, key); assert.match(h.alert(), /自动恢复已停止/); }
  }
  const exhausted = h.find('iframe').props.key; await h.advance(60000); assert.equal(h.find('iframe').props.key, exhausted);
  await live.send({ type: 'heartbeat', documentId: 'silent-2', route: '#functions', state: { detailOpen: true } });
  assert.doesNotMatch(h.alert(), /自动恢复已停止/); assert.equal(h.find('iframe').props.key, exhausted);
  // A non-ACK heartbeat proves health, but must not replenish the restore budget.
  await h.advance(22000); assert.equal(h.find('iframe').props.key, exhausted); assert.match(h.alert(), /未能恢复原导航/);
});

test('T59b hidden, loading, resize and parent suspension do not accrue visible silence', async t => {
  const h = await using(t), live = await liveFrame(h); keepStatusHealthy(h);
  await live.send({ type: 'ready', documentId: 'visibility', route: '#graph' });
  const key = h.find('iframe').props.key;
  await h.advance(18000); await h.setHidden(true); await h.advance(64000);
  assert.equal(h.find('iframe').props.key, key); assert.equal(h.alert(), '');
  await h.setHidden(false); await h.advance(18000); assert.equal(h.find('iframe').props.key, key);
  for (let n = 0; n < 15; n++) {
    live.frame.clientWidth = 600 + n; live.frame.clientHeight = 500;
    h.notifyWindow('resize', {}); await h.advance(2000);
    assert.equal(h.find('iframe').props.key, key); assert.equal(h.alert(), '');
  }
  await live.send({ type: 'loading', documentId: 'visibility' }); await h.advance(64000);
  assert.equal(h.find('iframe').props.key, key); assert.equal(h.alert(), '');
  h.find('iframe').props.onLoad({ target: live.frame }); await h.flush();
  await live.send({ type: 'ready', documentId: 'visibility-new', route: '#graph' });
  // Simulate timer clamping: due callbacks execute only after a >5s parent gap.
  h.clock.now += 60000;
  for (const job of h.clock.jobs.values()) job.due = Math.max(job.due, h.clock.now);
  await h.advance(0); await h.advance(18000);
  assert.equal(h.find('iframe').props.key, key); assert.equal(h.alert(), '');
});

test('T59b manual restore preserves exact method and open/closed detail checkpoint against default or mismatched ACKs', async t => {
  for (const detailOpen of [true, false]) {
    const h = await using(t); let live = await liveFrame(h); keepStatusHealthy(h);
    const saved = { route: '#method/com.example.Service%23run', state: { detailOpen } };
    await live.send({ type: 'ready', documentId: 'manual-0', ...saved });
    for (let n = 0; n < 3; n++) {
      await h.advance(22000);
      if (n < 2) { live = await attachFrame(h); await live.send({ type: 'ready', documentId: `manual-${n + 1}`, route: '#functions', state: { detailOpen: !detailOpen } }); }
    }
    assert.match(h.alert(), /自动恢复已停止/);
    const exhausted = h.find('iframe').props.key; await h.click('恢复图谱'); assert.notEqual(h.find('iframe').props.key, exhausted);
    live = await attachFrame(h); await live.send({ type: 'ready', documentId: 'manual-restored', route: '#functions', state: { detailOpen: !detailOpen } });
    const restore = restores(live).at(-1); assert.equal(restore.route, saved.route); assert.equal(restore.state.detailOpen, detailOpen); assert.equal(restore.documentId, 'manual-restored');
    for (const message of [
      { type: 'route', route: '#functions', state: { detailOpen: !detailOpen } },
      { type: 'route', ...saved },
      { type: 'route', route: saved.route, restored: true },
      { type: 'route', route: '#functions', state: saved.state, restored: true },
      { type: 'route', route: saved.route, state: { detailOpen: !detailOpen }, restored: true },
    ]) await live.send({ documentId: 'manual-restored', ...message });
    await live.send({ type: 'heartbeat', documentId: 'manual-restored', route: '#functions', state: { detailOpen: !detailOpen } });
    assert.equal(restores(live).at(-1).route, saved.route); assert.equal(restores(live).at(-1).state.detailOpen, detailOpen);
    await live.send({ type: 'route', documentId: 'manual-restored', ...saved, restored: true });
    // A later refresh must restore the accepted checkpoint, not a rejected default.
    await live.send({ type: 'loading', documentId: 'manual-restored' });
    h.find('iframe').props.onLoad({ target: live.frame }); await h.flush();
    await live.send({ type: 'ready', documentId: 'manual-next', route: '#functions', state: { detailOpen: !detailOpen } });
    assert.equal(restores(live).at(-1).route, saved.route); assert.equal(restores(live).at(-1).state.detailOpen, detailOpen);
    await live.send({ type: 'route', documentId: 'manual-next', ...saved, restored: true });
  }
});

test('T59b responsive wrong-checkpoint heartbeats exhaust restore budget with truthful navigation warning', async t => {
  const h = await using(t); let live = await liveFrame(h); keepStatusHealthy(h);
  const saved = { route: '#method/owned', state: { detailOpen: true } };
  await live.send({ type: 'ready', documentId: 'nav-0', ...saved });
  await live.send({ type: 'loading', documentId: 'nav-0' }); h.find('iframe').props.onLoad({ target: live.frame }); await h.flush();
  await live.send({ type: 'ready', documentId: 'nav-1', route: '#functions', state: { detailOpen: false } });
  for (let attempt = 0; attempt < 3; attempt++) {
    const key = h.find('iframe').props.key;
    for (let tick = 0; tick < 11; tick++) {
      await live.send({ type: 'heartbeat', documentId: `nav-${attempt + 1}`, route: '#functions', state: { detailOpen: false } });
      await h.advance(2000);
    }
    if (attempt < 2) {
      assert.notEqual(h.find('iframe').props.key, key);
      live = await attachFrame(h); await live.send({ type: 'ready', documentId: `nav-${attempt + 2}`, route: '#functions', state: { detailOpen: false } });
    } else {
      assert.equal(h.find('iframe').props.key, key); assert.match(h.alert(), /导航/); assert.doesNotMatch(h.alert(), /图谱未响应/);
      await live.send({ type: 'route', documentId: 'nav-3', ...saved, restored: true }); assert.equal(h.alert(), '');
    }
  }
});

test('T59b idle legacy viewers never time out; stale sources/document IDs cannot overwrite checkpoint; cleanup is complete', async t => {
  const h = await using(t), live = await liveFrame(h); keepStatusHealthy(h);
  await live.send({ type: 'ready', route: '#method/legacy' });
  const key = h.find('iframe').props.key; await h.advance(120000); assert.equal(h.find('iframe').props.key, key); assert.equal(h.alert(), '');
  await live.send({ type: 'ready', documentId: 'guard-1', route: '#functions' });
  await live.send({ type: 'route', documentId: 'guard-1', route: '#method/legacy', restored: true });
  await live.send({ type: 'route', documentId: 'guard-1', route: '#method/owned', state: { detailOpen: true } });
  await live.send({ type: 'loading', documentId: 'guard-1' }); h.find('iframe').props.onLoad({ target: live.frame }); await h.flush();
  await live.send({ type: 'ready', documentId: 'guard-2', route: '#functions' });
  for (const data of [
    { type: 'route', documentId: 'guard-1', route: '#method/old', restored: true },
    { type: 'ready', documentId: 'guard-1', route: '#method/old' },
    { type: 'route', documentId: 'guard-2', route: 'https://fixture.invalid/', restored: true },
  ]) await live.send(data);
  h.notifyWindow('message', { source: {}, data: { source: 'yuanwei-viewer', type: 'route', documentId: 'guard-2', route: '#method/foreign', restored: true } }); await h.flush();
  await live.send({ type: 'heartbeat', documentId: 'guard-2', route: '#functions' });
  assert.equal(restores(live).at(-1).route, '#method/owned'); assert.equal(restores(live).at(-1).state.detailOpen, true);
  await h.advance(22000); const next = await attachFrame(h);
  await live.send({ type: 'ready', documentId: 'guard-stale-source', route: '#method/old' }); assert.equal(restores(next).length, 0);
  await next.send({ type: 'ready', documentId: 'guard-3', route: '#functions' }); assert.equal(restores(next).at(-1).route, '#method/owned');
  await h.dispose();
  for (const event of ['message', 'resize']) assert.equal(h.listeners.get(event)?.size ?? 0, 0);
  assert.equal(h.documentListeners.get('visibilitychange')?.size ?? 0, 0); assert.equal(h.clock.jobs.size, 0);
  assert.equal(h.calls.filter(call => call.pending).length, 0);
});

test('legacy right tabs retire only our mounted-session kind, including sessions visited later', async t => {
  const h = await using(t);
  const legacyA = { sessionId: 'session-a', tabId: 'tab3', kind: 'yuanwei', contentId: 'yuanwei' };
  const legacyB = { sessionId: 'session-b', tabId: 'tab3', kind: 'yuanwei', contentId: 'yuanwei' };
  const unrelated = { sessionId: 'session-c', tabId: 'tab3', kind: 'file', contentId: 'file-a' };
  h.setTabs([legacyA, legacyB, unrelated]); await h.advance(0);
  assert.deepEqual(h.closedTabs, [{ sessionId: 'session-a', tabId: 'tab3' }]);
  assert.deepEqual(h.tabs, [legacyB, unrelated]);
  await h.setSession(undefined); h.setTabs([legacyA, legacyB, unrelated]); await h.advance(0);
  assert.equal(h.closedTabs.length, 1, 'main view does not close any dormant session');
  await h.setSession('session-b'); await h.advance(0);
  assert.deepEqual(h.closedTabs.at(-1), { sessionId: 'session-b', tabId: 'tab3' });
  assert.deepEqual(h.tabs, [legacyA, unrelated]);
});

test('legacy migration retries adoption races on the normal poll, with no private layout access', async t => {
  const h = await using(t);
  const legacy = { sessionId: 'session-a', tabId: 'old-a', kind: 'yuanwei', contentId: 'yuanwei' };
  h.setCloseError(new Error('sidebarRight: not adopted')); h.setTabs([legacy]); await h.advance(0);
  assert.equal(h.closedTabs.length, 0); assert.equal(h.tabs.length, 1);
  h.setCloseError(undefined); await h.advance(2000);
  assert.deepEqual(h.closedTabs, [{ sessionId: 'session-a', tabId: 'old-a' }]);
  assert.equal(h.tabs.length, 0);
  assert.doesNotMatch(source, /sidebarRight\.(?:closeIn|adopt)|localStorage|sessionStorage/);
});

test('static-analysis boundary stays visible in the compact status and has explanatory details', async t => {
  const h = await using(t); await h.mount();
  await h.reply('status.json', { ...graph('workspace-a'), analysisProfile: 'source-v2-framework-inference', analysisLimits: ['no-dependency-jars', 'no-xml-sql'] });
  const badge = h.nodes.find(node => node.props['data-yuanwei-analysis-warning']);
  assert.ok(badge); assert.equal(text(badge), '⚠ 源码'); assert.equal(badge.props.title, '分析契约');
  assert.equal(h.nodes.find(node => node.props.className === 'yuanwei-details'), undefined);
  h.nodes.find(node => node.props.className === 'yuanwei-status-summary').props.onClick(); await h.flush();
  const explanation = h.nodes.find(node => node.props['data-yuanwei-analysis-limits']);
  assert.ok(explanation); assert.match(text(explanation), /静态推断/); assert.match(text(h.tree), /source-v2-framework-inference/);
  const summary = h.nodes.find(node => node.props.className === 'yuanwei-status-summary');
  assert.equal(summary.props.title, '已分析 · 1111111 · — · 自动增量更新: 关 · 查看详情');
  assert.match(text(explanation), /依赖 JAR、XML SQL/); assert.match(text(explanation), /入口 URL 前缀可能缺省/);
  for (const message of [/已支持 JPA 实体表/, /Spring Data Repository/, /继承 CRUD／派生查询／静态 @Query/, /MockMvc／WebTestClient 静态路由/, /动态路径仅诊断/, /不代表测试已执行或运行覆盖/, /MVC 隐式回调/, /级联写入/, /保存 Owner 级联写 pets \/ visits/, /0 表不代表没有表/, /未关联测试不代表没有测试/]) {
    assert.match(text(explanation), message);
  }
  assert.doesNotMatch(text(explanation), /尚未建模 JPA|MockMvc 路由测试关联尚未建模/);
  assert.match(text(h.find('style')), /\.yuanwei-header\s*\{[^}]*flex:\s*0 0 48px/);
  h.setLocale('en'); await h.render();
  const enBadge = h.nodes.find(node => node.props['data-yuanwei-analysis-warning']);
  const enSummary = h.nodes.find(node => node.props.className === 'yuanwei-status-summary');
  const enExplanation = h.nodes.find(node => node.props['data-yuanwei-analysis-limits']);
  assert.equal(text(enBadge), '⚠ Static');
  assert.equal(enBadge.props.title, 'Analysis contract'); assert.equal(enSummary.props.title, 'Analyzed · 1111111 · — · Automatic incremental update: Off · View details');
  for (const message of [/Supports JPA entity tables/, /Spring Data Repository inherited CRUD/, /MockMvc \/ WebTestClient routes/, /not executed tests or runtime coverage/, /Implicit MVC lifecycle calls/, /cascade writes/, /Zero tables does not mean no tables/, /missing test links do not mean no tests/]) {
    assert.match(text(enExplanation), message);
  }
  assert.doesNotMatch(text(enExplanation), /JPA entity tables \/ Spring Data proxy operations.*not modeled/);
});


function statusTrigger(h) { return h.nodes.find(node => node.props.className === 'yuanwei-status-summary'); }
function statusDetails(h) { return h.nodes.find(node => node.props.className === 'yuanwei-details'); }
async function toggleStatus(h) { statusTrigger(h).props.onClick(); await h.flush(); }

test('status details are unmounted by default, controlled by the arrow and close button, with stable graph HTML', async t => {
  const h = await using(t); await liveFrame(h);
  const html = h.find('iframe').props.srcDoc, key = h.find('iframe').props.key;
  assert.equal(statusDetails(h), undefined); assert.equal(statusTrigger(h).props['aria-expanded'], false);
  assert.equal(h.find('details'), undefined); assert.equal(h.find('summary'), undefined);
  await toggleStatus(h); assert.ok(statusDetails(h)); assert.equal(statusTrigger(h).props['aria-expanded'], true);
  assert.equal(statusTrigger(h).props['aria-controls'], statusDetails(h).props.id);
  await toggleStatus(h); assert.equal(statusDetails(h), undefined);
  await toggleStatus(h); let focused = 0;
  statusTrigger(h).props.ref.current = { focus() { focused++; } };
  assert.equal(h.button('×').props['aria-label'], '关闭状态详情');
  await h.click('×'); assert.equal(statusDetails(h), undefined); assert.equal(focused, 1);
  assert.equal(h.find('iframe').props.srcDoc, html); assert.equal(h.find('iframe').props.key, key);
  await toggleStatus(h); await h.unmount(); await h.mount(); assert.equal(statusDetails(h), undefined);
});

test('outside pointer, Escape and parent route changes dismiss; inside clicks and polling do not; listeners clean up', async t => {
  const h = await using(t); await h.mount(); await h.reply('status.json', graph('workspace-a'));
  const inside = {}, trigger = {}; let focused = 0;
  await toggleStatus(h);
  statusTrigger(h).props.ref.current = { contains: node => node === trigger, focus() { focused++; } };
  statusDetails(h).props.ref.current = { contains: node => node === inside };
  h.notifyWindow('pointerdown', { target: inside }); h.notifyWindow('pointerdown', { target: trigger }); await h.flush();
  assert.ok(statusDetails(h)); await h.advance(2000); await h.reply('status.json', graph('workspace-a')); assert.ok(statusDetails(h));
  h.notifyWindow('pointerdown', { target: {} }); await h.flush(); assert.equal(statusDetails(h), undefined); assert.equal(focused, 0);
  await toggleStatus(h); h.notifyWindow('keydown', { key: 'x' }); await h.flush(); assert.ok(statusDetails(h));
  h.notifyWindow('keydown', { key: 'Escape' }); await h.flush(); assert.equal(statusDetails(h), undefined); assert.equal(focused, 1);
  for (const event of ['hashchange', 'popstate']) { await toggleStatus(h); h.notifyWindow(event, {}); await h.flush(); assert.equal(statusDetails(h), undefined); }
  await toggleStatus(h); await h.unmount();
  for (const event of ['pointerdown', 'keydown', 'hashchange', 'popstate']) assert.equal(h.listeners.get(event)?.size ?? 0, 0);
});

test('workspace or bound root switches close status immediately and never remember expansion', async t => {
  const h = await using(t); await h.mount(); await h.reply('status.json', graph('workspace-a')); await toggleStatus(h);
  await h.selectWorkspace('workspace-b'); assert.equal(statusDetails(h), undefined);
  await h.reply('status.json', graph('workspace-b')); await toggleStatus(h); assert.ok(statusDetails(h));
  await h.advance(2000); await h.reply('status.json', { ...graph('workspace-b'), root: '/fixture/rebound' });
  assert.equal(statusDetails(h), undefined); await h.selectWorkspace('workspace-a'); assert.equal(statusDetails(h), undefined);
});

test('only changed accepted iframe routes dismiss; duplicate, invalid or foreign messages do not', async t => {
  const h = await using(t), live = await liveFrame(h);
  await live.send({ type: 'ready', route: '#functions' }); await toggleStatus(h);
  await live.send({ type: 'route', route: '#functions' }); assert.ok(statusDetails(h));
  await live.send({ type: 'route', route: 'https://fixture.invalid/' }); assert.ok(statusDetails(h));
  h.notifyWindow('message', { source: {}, data: { source: 'yuanwei-viewer', type: 'route', route: '#methods' } }); await h.flush(); assert.ok(statusDetails(h));
  await live.send({ type: 'route', route: '#methods' }); assert.equal(statusDetails(h), undefined);
});

test('sandbox dismissal works before ready, rejects strangers and invalid reasons, and Escape restores focus', async t => {
  const h = await using(t), live = await liveFrame(h); let focused = 0;
  await toggleStatus(h); statusTrigger(h).props.ref.current = { focus() { focused++; } };
  h.notifyWindow('message', { source: {}, data: { source: 'yuanwei-viewer', type: 'dismiss-status', reason: 'escape' } }); await h.flush(); assert.ok(statusDetails(h));
  await live.send({ type: 'dismiss-status', reason: 'unknown' }); assert.ok(statusDetails(h));
  await live.send({ type: 'dismiss-status', reason: 'outside' }); assert.equal(statusDetails(h), undefined); assert.equal(focused, 0);
  await live.send({ type: 'dismiss-status', reason: 'escape' }); assert.equal(focused, 0, 'closed details must not steal graph focus');
  await toggleStatus(h); await live.send({ type: 'dismiss-status', reason: 'escape' }); assert.equal(statusDetails(h), undefined); assert.equal(focused, 1);
  await live.send({ type: 'dismiss-status', reason: 'escape' }); assert.equal(focused, 1, 'repeated Escape after closing must stay in the graph');
  assert.equal(h.find('iframe').props.sandbox, 'allow-scripts allow-downloads');
});

test('fixed sandbox bridge observes capture pointer/Escape without swallowing input or corrupting doctype/CSP order', async () => {
  const handlers = new Map(), sent = [];
  vm.runInNewContext(dismissBridge.slice('<script>'.length, -'</script>'.length), { window: {
    parent: { postMessage(data, origin) { sent.push({ data, origin }); } },
    addEventListener(type, callback, capture) { assert.equal(capture, true); handlers.set(type, callback); },
  } });
  handlers.get('keydown')({ key: 'a' }); assert.equal(sent.length, 0);
  handlers.get('pointerdown')({}); handlers.get('keydown')({ key: 'Escape' });
  assert.deepEqual(sent.map(value => value.data.reason), ['outside', 'escape']); assert.ok(sent.every(value => value.origin === '*'));
  const html = '<!doctype html><html><head><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="script-src unsafe-inline"></head><body></body></html>';
  const output = delivered(html); assert.ok(output.startsWith('<!doctype html>'));
  assert.ok(output.indexOf('Content-Security-Policy') < output.indexOf(dismissBridge)); assert.ok(output.indexOf(dismissBridge) < output.indexOf('</head>'));
});


const t64Running = workspace => ({ ...graph(workspace), state: 'analyzing', ai: { state: 'idle' }, analysis: { runId: 'backend-t64', state: 'running', stage: 'verify', stageIndex: 2, startedAt: 0, elapsedMs: 3000, willCallModel: false, hasFeatureTree: false, computation: { path: 'full' } } });
function assertT64Busy(h) { const button = h.nodes.find(node => node.props['data-yuanwei-start-analysis']); assert.equal(text(button), '分析中'); assert.equal(button.props.disabled, true); assert.ok(h.nodes.some(node => node.props['data-yuanwei-button-spinner'])); }

test('T64 node/top-tab navigation and iframe reload never remove the backend-owned busy primary', async t => {
  const h = await using(t), live = await liveFrame(h); await h.advance(2000); await h.reply('status.json', t64Running('workspace-a')); assertT64Busy(h);
  await live.send({ type: 'ready', documentId: 't64-doc', route: '#functions' });
  for (const route of ['#method/owned', '#methods', '#tables', '#functions']) {
    await toggleStatus(h); await live.send({ type: 'route', documentId: 't64-doc', route }); assert.equal(statusDetails(h), undefined); assertT64Busy(h);
  }
  await live.send({ type: 'dismiss-status', reason: 'outside' }); assertT64Busy(h);
  await live.send({ type: 'loading', documentId: 't64-doc' }); h.find('iframe').props.onLoad({ target: live.frame }); await h.flush();
  await live.send({ type: 'ready', documentId: 't64-reloaded', route: '#functions' }); assertT64Busy(h);
  assert.equal(h.calls.filter(call => isResource(call, 'analysis-cancel') || isResource(call, 'analyze')).length, 0);
});

test('T64 workspace return, panel remount and a fresh client restore progress only from status.json', async t => {
  const h = await using(t); await h.mount(); await h.reply('status.json', t64Running('workspace-a')); await h.reply('view.html', '<title>running A</title>'); assertT64Busy(h);
  await h.selectWorkspace('workspace-b'); await h.reply('status.json', graph('workspace-b')); await h.reply('view.html', '<title>B</title>'); assert.equal(h.nodes.find(node => node.props['data-yuanwei-start-analysis']).props['aria-busy'], false);
  await h.selectWorkspace('workspace-a'); await h.reply('status.json', t64Running('workspace-a')); await h.reply('view.html', '<title>running A</title>'); assertT64Busy(h);
  await h.unmount(); await h.mount(); await h.reply('status.json', t64Running('workspace-a')); await h.reply('view.html', '<title>restored A</title>'); assertT64Busy(h);
  const reloaded = await using(t); await reloaded.mount(); await reloaded.reply('status.json', t64Running('workspace-a')); await reloaded.reply('view.html', '<title>fresh A</title>'); assertT64Busy(reloaded);
  for (const instance of [h, reloaded]) assert.equal(instance.calls.filter(call => isResource(call, 'analyze') || isResource(call, 'analysis-cancel')).length, 0);
});

test('T65 function-page generation messages require the live frame and document and only open a paid confirmation',async t=>{
 const h=await using(t);const live=await liveFrame(h);await live.send({type:'ready',documentId:'t65-live',route:'#all-functions'});
 await live.send({type:'generate-features',documentId:'wrong'});assert.equal(h.calls.filter(r=>isResource(r,'analysis-preview.json')).length,0);
 await live.send({type:'generate-features',documentId:'t65-live'});const request=h.calls.find(r=>r.pending&&isResource(r,'analysis-preview.json'));assert.ok(request);assert.equal(new URL(request.url,'https://fixture.invalid').searchParams.get('regenerate'),'1');assert.equal(h.calls.filter(r=>isResource(r,'analyze')).length,0);
});


test('T87 actual status label and legacy details show fixed project warnings without diagnostic values',async t=>{
 const h=await using(t);await h.mount();await h.reply('status.json',{...graph('workspace-a'),analysis:{state:'ready',projectWarnings:[{code:'XML_SQL_NOT_PARSED',message:'SYNTHETIC_SQL_SECRET'},{code:'CONTROLLER_PARENT_UNRESOLVED',message:'SYNTHETIC_SQL_SECRET'},{code:'UNKNOWN',message:'SYNTHETIC_SQL_SECRET'}]}});await h.reply('view.html','<title>graph</title>');
 assert.match(text(statusTrigger(h)),/该工程使用 XML Mapper，SQL 暂不解析，表关系缺失/);
 await toggleStatus(h);assert.match(text(statusDetails(h)),/工程静态边界/);assert.match(text(statusDetails(h)),/继承路由可能缺失/);assert.doesNotMatch(text(h.hooks.tree),/SYNTHETIC_SQL_SECRET/);
 assert.equal(h.calls.filter(call=>isResource(call,'analyze')||isResource(call,'analysis-preview.json')).length,0);
});

test('T72 only the live opaque document can persist whitelisted workspace display preferences',async t=>{
 const h=await using(t);const live=await liveFrame(h);await live.send({type:'ready',documentId:'t72-live',route:'#functions'});
 const count=()=>h.calls.filter(x=>isResource(x,'view-preferences.json')).length;
 await live.send({type:'view-preference',documentId:'old',key:'traqen.edgeFilters',value:'{"up":false}'});assert.equal(count(),0);
 await live.send({type:'view-preference',documentId:'t72-live',key:'arbitrary',value:'x'});assert.equal(count(),0);
 h.notifyWindow('message',{source:{},data:{source:'yuanwei-viewer',type:'view-preference',documentId:'t72-live',key:'traqen.edgeFilters',value:'{}'}});await h.flush();assert.equal(count(),0);
 await live.send({type:'view-preference',documentId:'t72-live',key:'traqen.edgeFilters',value:'{"up":false,"down":false}'});
 const call=h.calls.find(x=>x.pending&&isResource(x,'view-preferences.json'));assert.ok(call);assert.equal(new URL(call.url,'https://fixture.invalid').searchParams.get('workspace'),'workspace-a');assert.deepEqual(JSON.parse(call.options.body),{key:'traqen.edgeFilters',value:'{"up":false,"down":false}'});call.reply({});await h.flush();assert.equal(h.calls.filter(x=>isResource(x,'analyze')).length,0);
});
