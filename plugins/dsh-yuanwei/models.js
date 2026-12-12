import * as fs from 'node:fs/promises';
import {renameRetry} from './resilience.js';
import path from 'node:path';
import { randomUUID } from 'node:crypto';
import { SafeError } from './core.js';

const id = value => typeof value === 'string' && value.length > 0 && value.length <= 256 && !/[\x00-\x1f\x7f]/.test(value);
const label = (value, fallback) => typeof value === 'string' ? value.slice(0, 180) : fallback;
const selection = value => Object.fromEntries(['provider', 'model', 'reasoningEffort'].filter(key => id(value?.[key])).map(key => [key, value[key]]));

// This file is plugin state, not a copy of DSH's provider configuration. Never
// access credentials, endpoints, headers or the user's profile to build a catalog.
export class ModelSettings {
  constructor({ llm, defaultModel, cacheRoot }) {
    this.llm = llm; this.defaultModel = defaultModel; this.file = path.join(cacheRoot, 'model-settings.json');
    this.saved = {}; this.writes = Promise.resolve();
  }
  async init() {
    try {
      const value = JSON.parse(await fs.readFile(this.file, 'utf8'));
      this.saved = selection(value);
      if (Object.keys(value).some(key => !['provider', 'model', 'reasoningEffort'].includes(key))) await this.persist(this.saved);
    } catch { /* First run follows DSH's current default; corrupt state never imports config. */ }
  }
  async persist(value) {
    await fs.mkdir(path.dirname(this.file), { recursive: true, mode: 0o700 });
    const temp = `${this.file}.${randomUUID()}.tmp`;
    await fs.writeFile(temp, JSON.stringify(value, null, 2), { mode: 0o600 }); await renameRetry(temp, this.file);
  }
  async catalog() {
    const groups = [], failures = [];
    let providers;
    try { providers = this.llm.listProviders(); } catch { providers = []; }
    for (const provider of providers) {
      if (!id(provider.id)) continue;
      try {
        const models = [];
        for (const model of await this.llm.listModels(provider.id)) {
          if (!id(model.id)) continue;
          let resolved = model;
          try { resolved = await this.llm.resolveModelInfo(provider.id, model.id) ?? model; } catch { /* Basic catalog remains usable. */ }
          const efforts = (resolved.reasoning?.efforts ?? []).filter(e => id(e.id)).map(e => ({ id: e.id, name: label(e.name, e.id) }));
          models.push({ id: model.id, name: label(model.name, model.id), ...(efforts.length ? { reasoning: { efforts, ...(efforts.some(e => e.id === resolved.reasoning.defaultEffort) ? { defaultEffort: resolved.reasoning.defaultEffort } : {}) } } : {}) });
        }
        groups.push({ id: provider.id, name: label(provider.name, provider.id), models });
      } catch { failures.push({ id: provider.id, name: label(provider.name, provider.id), message: '模型目录暂不可用' }); }
    }
    let current = {};
    try { current = selection(this.defaultModel?.currentSelection()); } catch { /* A missing default is shown, never guessed. */ }
    return { default: current, groups, failures };
  }
  async get() { return { settings: { ...this.saved }, catalog: await this.catalog() }; }
  async effective() {
    const catalog = await this.catalog();
    const chosen = this.saved.provider ? selection(this.saved) : catalog.default;
    const model = catalog.groups.find(g => g.id === chosen.provider)?.models.find(m => m.id === chosen.model);
    if (!model) throw new SafeError('所选模型已不在 DSH 已配置目录中；请在模型设置中重新选择');
    if (chosen.reasoningEffort && !model.reasoning?.efforts.some(e => e.id === chosen.reasoningEffort)) throw new SafeError('所选 reasoning 档位已不可用；请重新选择');
    return { ...chosen };
  }
  save(body) {
    // Serialize validation + persistence, so simultaneous saves cannot regress state.
    const task = this.writes.catch(() => {}).then(async () => {
      if (Object.keys(body).some(key => !['provider', 'model', 'reasoningEffort'].includes(key))) throw new SafeError('模型设置只接受模型标识');
      const next = {};
      if (body.provider || body.model || body.reasoningEffort) {
        if (!id(body.provider) || !id(body.model) || body.reasoningEffort !== undefined && body.reasoningEffort !== '' && !id(body.reasoningEffort)) throw new SafeError('模型标识无效');
        Object.assign(next, selection(body));
        const catalog = await this.catalog();
        const model = catalog.groups.find(g => g.id === next.provider)?.models.find(m => m.id === next.model);
        if (!model) throw new SafeError('只能选择 DSH 已配置的模型');
        if (next.reasoningEffort && !model.reasoning?.efforts.some(e => e.id === next.reasoningEffort)) throw new SafeError('只能选择该模型公开的 reasoning 档位');
      }
      await this.persist(next);
      this.saved = next;
      return this.get();
    });
    this.writes = task; return task;
  }
}
