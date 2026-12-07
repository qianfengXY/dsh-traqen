"""Page-owned UI additions. Never rewrite design-kit assets or node styling."""

PAGE_POLISH_CSS = r'''
.t80-nowrap{display:inline-block;white-space:nowrap}
.t80-project-paths{position:relative;flex-shrink:0;font-size:11px;align-self:center}
.t80-project-paths>summary{list-style:none;cursor:pointer;border:1px solid var(--line,#d8e0e3);border-radius:20px;padding:5px 10px;white-space:nowrap}
.t80-project-paths>summary::-webkit-details-marker{display:none}
.t80-project-paths>summary::after{content:' ▾'}
.t80-path-panel{position:absolute;z-index:80;right:0;top:calc(100% + 7px);width:min(650px,85vw);padding:12px;background:var(--paper,#fff);color:var(--ink,#263238);border:1px solid var(--line,#d8e0e3);border-radius:8px;box-shadow:0 6px 24px #0002}
.t80-path-panel>div{display:grid;grid-template-columns:auto minmax(0,1fr) auto;gap:8px;align-items:start;margin:6px 0}
.t80-path-panel code{white-space:pre-wrap;overflow-wrap:anywhere;font-size:11px;user-select:text}
.t80-path-panel button{font-size:11px;white-space:nowrap}
.t80-call-card{border:1px solid var(--line,#d8e0e3);border-radius:7px;padding:10px;margin:9px 0;min-width:0}
.t80-call-head{display:flex;align-items:center;gap:5px;flex-wrap:wrap;font-size:11px;min-width:0}
.t80-call-location{font-family:ui-monospace,monospace;overflow-wrap:anywhere;margin-right:auto}
.t80-call-tag{font-size:10px;white-space:nowrap;border:1px solid var(--line,#d8e0e3);border-radius:4px;padding:2px 4px;color:var(--muted,#627286)}
.t80-call-expression{font:11px/1.6 ui-monospace,monospace;white-space:pre-wrap;overflow-wrap:anywhere;padding:8px;margin:8px 0;background:var(--code-bg,#f2f4f5);color:var(--muted,#627286);border-radius:4px;max-width:100%}
.t80-call-card details{font-size:11px;color:var(--muted,#627286)}
.t80-call-card details summary{cursor:pointer}
.t80-call-card details p,.t80-call-note{font-size:11px;line-height:1.6;overflow-wrap:anywhere}
.workspace #main[data-page="diagnostics"]{padding:18px 24px}
.t17-global-explorer .graph-filters-panel:not([open])>summary{height:48px;padding:0;display:grid;place-items:center;gap:2px}
.t17-global-explorer .graph-filters-panel:not([open])>summary::after{content:'筛选';font-size:10px;line-height:1}
'''
