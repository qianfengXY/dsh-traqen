"""T13 dependency-free SVG graph UI, inserted inside the viewer's existing IIFE.

Only supplied graph records are traversed: this module never derives business
relationships. GRAPH_JS deliberately contains no namespace or network URLs.
"""

GRAPH_CSS = r'''
.graph-split{display:grid;grid-template-columns:minmax(0,1fr) 270px;gap:16px;align-items:start}
.graph-workspace{min-width:0}
.graph-toolbar{display:flex;align-items:center;flex-wrap:wrap;gap:8px;margin-bottom:10px}
.graph-toolbar h2{margin:0 auto 0 0}
.graph-toolbar button{padding:5px 9px}
.graph-stage{border:1px solid var(--line);border-radius:9px;background:var(--paper);width:100%;min-width:0;height:620px;overflow:auto;overscroll-behavior:contain}
.graph-stage svg{display:block;max-width:none;touch-action:none;user-select:none;cursor:grab;flex-shrink:0}
.graph-stage svg.is-panning{cursor:grabbing}
.graph-node{cursor:pointer;outline:none}
.graph-node .graph-node-shape{stroke-width:2}
.graph-node text{fill:var(--ink);font:12px ui-sans-serif,-apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC",sans-serif;pointer-events:none}
.graph-node .graph-light-label{fill:#fff}
.graph-node:focus .graph-focus-ring,.graph-node.is-selected .graph-focus-ring{display:block}
.graph-focus-ring{display:none;fill:none;stroke:var(--tq-doc);stroke-width:3;stroke-dasharray:4 3}
.graph-node.is-dim,.graph-edge.is-dim{opacity:.12}
.graph-edge{fill:none;stroke-linecap:round}
.graph-edge-label{font:12px ui-sans-serif,sans-serif;fill:#536477;paint-order:stroke;stroke:#fff;stroke-width:3;stroke-linejoin:round}
.graph-edge.is-readonly{opacity:.36}
.graph-edge.is-highlight{opacity:1}
.graph-group-label{font:600 12px ui-sans-serif,sans-serif;fill:#627286}
.graph-group-rule{stroke:#dfe6ee;stroke-width:1}
.graph-count{font-size:12px;color:var(--muted);margin:8px 0}
.graph-limit{border:1px solid #dfbf62;background:#fff5d9;color:#6b4c00;border-radius:6px;padding:9px 12px;margin:8px 0}
.graph-inspector{min-width:0;max-height:900px;overflow:auto;position:sticky;top:12px}
.graph-inspector h3{font-size:15px;overflow-wrap:anywhere}
.graph-signature{overflow-wrap:anywhere;font-size:12px}
.graph-signature code{font-size:12px;white-space:pre-wrap}
.graph-inspector .panel-body{padding:16px}
.graph-actions{display:flex;flex-wrap:wrap;gap:7px;margin:12px 0}
.graph-actions a{border:1px solid var(--line);border-radius:5px;padding:5px 8px;font-size:12px}
.graph-relation{border-top:1px solid var(--line);padding:10px 0;font-size:12px;overflow-wrap:anywhere}
.graph-relation button{font-size:11px;padding:2px 5px;margin:3px 3px 0 0}
.graph-relation p{margin:4px 0}
.graph-relation ul{padding-left:17px}
.graph-relation .graph-hidden-label{color:#835b00}
.graph-filters-panel{min-width:0;max-width:100%}
.graph-filters-panel>summary{font-size:13px;font-weight:700;cursor:pointer;padding:10px 4px;white-space:nowrap}
.graph-filters{padding:8px 4px 18px;min-width:0}
.graph-filters h2{font-size:13px;margin:19px 0 7px}
.graph-filters label{display:flex;align-items:center;gap:7px;min-height:30px;min-width:0;font-size:12px;flex-wrap:nowrap}
.graph-filters input[type=checkbox],.graph-filters input[type=radio]{width:auto;flex-shrink:0;margin:0}
.graph-filter-label{min-width:0;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
.graph-filters label.graph-field{display:grid;gap:5px;margin:10px 0}
.graph-filters input[type=search],.graph-filters select{width:100%;min-width:0;padding:7px 8px;border:1px solid var(--line);border-radius:5px;background:#fff;color:var(--ink)}
.graph-filters input[type=range]{width:100%}
.graph-mode-tabs{display:flex;gap:4px;padding:4px;background:#eef2f6;border-radius:7px}
.graph-mode-tabs>*{flex:1;text-align:center;padding:6px;border-radius:5px;font-size:12px}
.graph-mode-tabs .active{background:#fff;font-weight:700;color:var(--ink)}
.graph-filter-count{margin-left:auto;text-align:right;flex-shrink:0;font:11px ui-monospace,monospace;font-variant-numeric:tabular-nums;color:var(--muted)}
.graph-center-results{font-size:11px;max-height:200px;overflow:auto}
.graph-center-results a{display:block;padding:5px 0;overflow-wrap:anywhere}
.graph-center-results p{margin:4px 0}
.graph-legend{display:flex;flex-wrap:wrap;gap:8px 16px;font-size:11px;color:var(--muted);padding:12px 0}
.graph-legend span{display:inline-flex;align-items:center;gap:6px}
.graph-key{display:inline-block;flex-shrink:0;width:17px;height:12px;background:var(--tq-doc);border:2px solid var(--tq-doc);border-radius:3px}
.graph-key-entry{background:#fff;border-color:var(--tq-entry);border-radius:12px}
.graph-key-task{background:#fff;border-color:var(--tq-entry);border-radius:12px;border-style:dashed}
.graph-key-method{width:12px;height:12px;border-radius:50%;background:var(--tq-code);border-color:var(--tq-code)}
.graph-key-table{width:12px;height:12px;border-radius:0;background:var(--tq-data);border-color:var(--tq-data)}
.graph-key-test{width:10px;height:10px;border-radius:0;transform:rotate(45deg);background:var(--tq-test);border-color:var(--tq-test)}
.graph-line-key{width:25px;border-top:2px solid var(--tq-callgrey)}
.graph-line-write{border-color:var(--tq-write);border-top-width:3px}
.graph-line-read{border-color:var(--tq-read);border-top-style:dashed;opacity:.5}
.graph-line-ambiguous{border-color:var(--tq-weak);border-top-style:dashed}
.graph-line-document{border-color:var(--tq-weak);border-top-style:dotted}
.graph-line-test{border-color:var(--tq-cover);border-top-style:dotted}
.graph-line-register{border-color:var(--tq-entry);border-top-style:dashed}
.graph-line-implementation{border-top-style:dashed}
.graph-line-handled{border-color:var(--tq-entry);border-top-width:3px}
.graph-line-shared{border-color:var(--tq-weak);border-top-style:dashed;border-top-width:2px}
.graph-notices{font-size:11px;color:var(--muted)}
.graph-notices p{margin:5px 0}
.graph-stale-dot{fill:#b08a2e;stroke:#fff;stroke-width:1}

.graph-key-config{width:14px;height:14px;border:0;border-radius:0;background:var(--tq-config);clip-path:polygon(30% 0,70% 0,100% 30%,100% 70%,70% 100%,30% 100%,0 70%,0 30%)}
.graph-line-config{border-color:var(--tq-read);border-top-style:dashed}

@media(max-width:1350px){.graph-split{grid-template-columns:minmax(0,1fr)}
.graph-inspector{position:static;max-height:none}
.graph-stage{height:560px}
}
@media(max-width:800px){.graph-stage{height:460px}
.graph-filters{padding:8px 0 14px}
.graph-filters h2{margin-top:13px}
.graph-split{gap:10px}
.graph-inspector .panel-body{padding:14px}
}
'''

GRAPH_JS = r'''
  // T13_GRAPH_PURE_START
  // These functions only select/layout supplied graph records, never infer edges.
  // Bounds include the focus ring; adjacent rows retain 32px clear space.
  const graphGeometry = {nodeWidth:208,nodeHeight:56,rowGap:32,columnStep:408,padding:32,minZoom:0.92,maxZoom:4};
  function graphZoomScale(value) {
    return Math.max(graphGeometry.minZoom,Math.min(graphGeometry.maxZoom,Number.isFinite(value) ? value : 1));
  }
  function graphSurface(layout, zoom) {
    const scale = graphZoomScale(zoom);
    return {zoom:scale,width:layout.width*scale,height:layout.height*scale,viewBox:[0,0,layout.width,layout.height].join(' ')};
  }
  function graphFitZoom(layout, viewport) {
    return graphZoomScale(Math.min(1,viewport.width/layout.width,viewport.height/layout.height));
  }
  function graphSignature(node) { return node.type === 'method' || node.type === 'test' ? node.signature || node.id : node.label || node.id; }
  function graphShortLabel(value, maxWidth = 164) {
    let short = '', used = 0;
    const characters = Array.from(value || '');
    for (let i = 0; i < characters.length; i += 1) {
      const character = characters[i], next = character.codePointAt(0) > 255 ? 12 : 7;
      if (used + next + (i < characters.length-1 ? 12 : 0) > maxWidth) return short + '…';
      short += character; used += next;
    }
    return short;
  }
  function graphCompare(a, b) { return a < b ? -1 : a > b ? 1 : 0; }
  function graphNode(graph, id) {
    return Object.prototype.hasOwnProperty.call(graph.nodes || {}, id) ? graph.nodes[id] : null;
  }
  function graphNodeAllowed(node, filters, forced) {
    return !!node && (forced || ((!filters.types || filters.types.includes(node.type))
      && !(filters.hideUnscanned && node.type === 'method' && node.scanned === false)));
  }
  function graphReadOnly(edge) {
    const operations = edge.operations || (edge.operation ? [edge.operation] : []);
    return !(edge.write === true || operations.includes('write')) && (edge.kind === 'reads_config' || edge.read === true || operations.includes('read'));
  }
  function graphDisplayCertainty(edge) {
    const levels = ['certain','ambiguous','unresolved'], operations = edge.operations || (edge.operation ? [edge.operation] : []);
    const primary = edge.write === true || operations.includes('write') ? 'write' : edge.read === true || operations.includes('read') ? 'read' : null;
    const base = Math.max(0,levels.indexOf(edge.certainty)), operation = primary && edge.operationReach ? edge.operationReach[primary] : null;
    return levels[Math.max(base,operation ? Math.max(0,levels.indexOf(operation)) : 0)];
  }
  function graphEdgeAllowed(edge, filters) {
    if (!edge || (filters.relations && !filters.relations.includes(edge.kind))) return false;
    if (edge.mocked === true && !filters.showMocked) return false;
    const operations = edge.operations || (edge.operation ? [edge.operation] : []);
    const write = edge.write === true || operations.includes('write'), readOnly = graphReadOnly(edge);
    if ((write && filters.showWrite === false) || (readOnly && filters.showRead === false)) return false;
    if (filters.certainOnly) {
      if (edge.certainty !== 'certain') return false;
      // A certain read must not upgrade an ambiguous write on an aggregate edge.
      if (edge.operationReach && (write || readOnly)) {
        const operation = write ? 'write' : 'read';
        if (Object.prototype.hasOwnProperty.call(edge.operationReach, operation) && edge.operationReach[operation] !== 'certain') return false;
      }
    }
    return true;
  }
  function graphIncident(graph, id) {
    const adjacency = graph.adjacency || {}, refs = Object.prototype.hasOwnProperty.call(adjacency,id) ? adjacency[id] : [];
    return Array.from(new Set(Array.isArray(refs) ? refs : [])).filter(i => Number.isInteger(i)
      && graph.edges[i] && (graph.edges[i].from === id || graph.edges[i].to === id)).sort((a,b) => a-b);
  }
  function graphCollect(graph, requests, filters, centerID) {
    const levels = new Map(), ids = new Set();
    requests.forEach(request => {
      if (!graphNodeAllowed(graphNode(graph,request.id),filters,request.id === centerID)) return;
      const seen = new Map([[request.id, 0]]), queue = [request.id];
      for (let cursor = 0; cursor < queue.length; cursor += 1) {
        const id = queue[cursor], distance = seen.get(id), level = (request.level || 0) + distance;
        ids.add(id); levels.set(id, Math.min(levels.has(id) ? levels.get(id) : Infinity, level));
        if (distance >= request.depth) continue;
        graphIncident(graph,id).forEach(i => {
          const edge = graph.edges[i];
          if (!graphEdgeAllowed(edge,filters)) return;
          const next = edge.from === id ? edge.to : edge.from;
          if (seen.has(next) || !graphNodeAllowed(graphNode(graph,next),filters,next === centerID)) return;
          seen.set(next,distance + 1); queue.push(next);
        });
      }
    });
    return {ids:Array.from(ids).sort((a,b) => levels.get(a)-levels.get(b) || graphCompare(a,b)),levels};
  }
  // T16 implementation paths: direction and membership come from the generator.
  const graphSummaryKinds = ['function_method','function_table','function_test','entry_table','shared_data','shared_methods'];
  function graphImplementationSelect(graph, options) {
    const fid = options.centerID, records = graph.implementations || {};
    if (!Object.prototype.hasOwnProperty.call(records,fid)) return null;
    const record = records[fid], nodes = graph.nodes || {}, edges = graph.edges || [], filters = options.filters || {};
    const depth = Math.max(0,Math.min(12,Math.trunc(options.depth == null ? 2 : options.depth)));
    const limit = Math.max(0,Math.trunc(options.limit == null ? 150 : options.limit)), writesOnly = !!options.writesOnly;
    const nodeAllowed = id => {
      const node = graphNode(graph,id);
      return !!node && (id === fid || ((!filters.types || filters.types.includes(node.type))
        && !(node.type === 'method' && node.scanned === false)));
    };
    const isWrite = edge => edge.write === true || (edge.operations || [edge.operation]).includes('write');
    const refs = (record.edgeIndexes || []).filter(i => Number.isInteger(i) && edges[i]
      && graphEdgeAllowed(edges[i],filters) && nodeAllowed(edges[i].from) && nodeAllowed(edges[i].to));
    const outgoing = new Map(), reverse = new Map();
    refs.forEach(i => {
      const edge = edges[i];
      if (!outgoing.has(edge.from)) outgoing.set(edge.from,[]);
      if (!reverse.has(edge.to)) reverse.set(edge.to,[]);
      outgoing.get(edge.from).push(i); reverse.get(edge.to).push(i);
    });
    const reachable = new Set([fid]), fullDepths = new Map(), queue = [fid];
    for (let cursor = 0; cursor < queue.length; cursor += 1) {
      const source = queue[cursor];
      (outgoing.get(source) || []).forEach(i => {
        const edge = edges[i], target = edge.to;
        if (nodes[target].type === 'method') {
          const nextDepth = edge.kind === 'implemented_by' ? (fullDepths.get(source) || 0) : ['calls','registers'].includes(edge.kind) ? (fullDepths.has(source) ? fullDepths.get(source) : -1)+1 : 0;
          if (!fullDepths.has(target) || nextDepth < fullDepths.get(target)) { fullDepths.set(target,nextDepth); queue.push(target); }
        } else if (!reachable.has(target)) queue.push(target);
        reachable.add(target);
      });
    }
    let keep = new Set(reachable);
    if (writesOnly) {
      keep = new Set(); const backward = [];
      refs.forEach(i => {
        const edge = edges[i];
        if (edge.kind === 'accesses' && isWrite(edge) && reachable.has(edge.from)) {
          keep.add(edge.from); keep.add(edge.to); backward.push(edge.from);
        }
      });
      for (let cursor = 0; cursor < backward.length; cursor += 1) {
        (reverse.get(backward[cursor]) || []).forEach(i => {
          const source = edges[i].from;
          if (reachable.has(source) && !keep.has(source)) { keep.add(source); backward.push(source); }
        });
      }
    }
    keep.add(fid);
    const visible = new Set([fid]);
    fullDepths.forEach((level,mid) => { if (level <= depth && keep.has(mid)) visible.add(mid); });
    (record.entries || []).forEach(eid => { if (reachable.has(eid) && keep.has(eid)) visible.add(eid); });
    const dataDepths = new Map();
    refs.forEach(i => {
      const edge = edges[i];
      if (!visible.has(edge.from) || !['accesses','reads_config'].includes(edge.kind)) return;
      if (writesOnly && (edge.kind !== 'accesses' || !isWrite(edge))) return;
      visible.add(edge.to); dataDepths.set(edge.to,Math.min(dataDepths.has(edge.to) ? dataDepths.get(edge.to) : 99,fullDepths.get(edge.from) || 0));
    });
    const related = new Set(), sharedRefs = [];
    if (options.showRelated) graphIncident(graph,fid).forEach(i => {
      const edge = edges[i], other = edge.from === fid ? edge.to : edge.from;
      if (edge.kind === 'shared_data' && graphNode(graph,other) && nodes[other].type === 'function' && nodeAllowed(other) && graphEdgeAllowed(edge,filters)) {
        related.add(other); sharedRefs.push(i);
      }
    });
    const offset = related.size ? 1 : 0, dataLevel = 3+Math.max(depth,...Array.from(visible).filter(id => fullDepths.has(id)).map(id => fullDepths.get(id)))+offset;
    const instances = Array.from(new Set([...visible,...related])).map(id => {
      const kind = nodes[id].type; let level, priority, layer;
      if (id === fid) { level = offset; priority = -3; layer = 'function'; }
      else if (related.has(id)) { level = 0; priority = 10000; layer = 'related'; }
      else if (kind === 'entry' || kind === 'task') { level = 1+offset; priority = -2; layer = 'entry'; }
      else if (kind === 'method') { const d = fullDepths.get(id); level = 2+d+offset; priority = d*2; layer = 'method:'+d; }
      else { const d = dataDepths.get(id); level = dataLevel; priority = d*2+1; layer = 'data:'+d; }
      const item = {key:'point:'+id,id,side:'point',level,priority,layer};
      if (fullDepths.has(id)) item.callDepth = fullDepths.get(id);
      return item;
    }).sort((a,b) => a.priority-b.priority || graphCompare(a.id,b.id));
    const shown = instances.slice(0,limit), shownIDs = new Set(shown.map(item => item.id)), omittedLayers = {};
    instances.slice(limit).forEach(item => { omittedLayers[item.layer] = (omittedLayers[item.layer] || 0)+1; });
    const edgeIndexes = Array.from(new Set(refs.concat(sharedRefs).filter(i => shownIDs.has(edges[i].from) && shownIDs.has(edges[i].to)
      && (!writesOnly || edges[i].kind !== 'reads_config') && (!writesOnly || edges[i].kind !== 'accesses' || isWrite(edges[i]))))).sort((a,b) => a-b);
    return {instances:shown,edgeIndexes,candidateCount:instances.length,omitted:instances.length-shown.length,
      levels:Object.fromEntries(instances.map(item => [item.id,item.level])),implementation:true,depth,dataLevel,
      rootEdgeIndexes:record.rootEdgeIndexes || [],omittedLayers:Object.fromEntries(Object.keys(omittedLayers).sort(graphCompare).map(key => [key,omittedLayers[key]]))};
  }
  function graphDefaultMode(graph) {
    if(Object.values(graph.nodes||{}).some(node=>node.type==='function'))return 'functionTables';
    return graph.global?.entryTables?.edges?.length?'entryTables':'entryCode';
  }
  function graphSelect(graph, options) {
    const requests = options.requests || [], centerID = options.centerID || (!options.mode && requests.length ? requests[0].id : null);
    if (!options.mode && graphNode(graph,centerID) && graphNode(graph,centerID).type === 'function') {
      const implementation = graphImplementationSelect(graph,{...options,centerID,depth:options.depth == null ? (requests[0] ? requests[0].depth : 2) : options.depth});
      if (implementation) return implementation;
    }
    const filters = {...(options.filters || {})}, limit = options.limit == null ? 150 : Math.max(0,options.limit);
    if (!options.mode) filters.relations = (filters.relations || Array.from(new Set((graph.edges || []).map(edge => edge.kind)))).filter(kind => !graphSummaryKinds.includes(kind));
    const collected = graphCollect(graph,requests,filters,centerID), instances = [], keys = new Set();
    const add = (id, side, level) => {
      const key = side + ':' + id;
      if (!keys.has(key)) { keys.add(key); instances.push({key,id,side,level}); }
    };
    const mode = options.mode && (graph.global || {})[options.mode], globalEdges = [];
    if (mode) {
      const left = new Set(mode.left || []), right = new Set(mode.right || []), related = {left:new Set(),right:new Set()};
      (mode.edges || []).forEach(i => {
        const edge = graph.edges[i];
        if (!graphEdgeAllowed(edge,filters) || !left.has(edge.from) || !right.has(edge.to)
          || !graphNodeAllowed(graphNode(graph,edge.from),filters,false) || !graphNodeAllowed(graphNode(graph,edge.to),filters,false)) return;
        globalEdges.push(i); related.left.add(edge.from); related.right.add(edge.to);
      });
      ['left','right'].forEach(side => (mode[side] || []).filter(id => related[side].has(id)
        && graphNodeAllowed(graphNode(graph,id),filters,false)).sort((a,b) => {
          const na = graphNode(graph,a), nb = graphNode(graph,b);
          return graphCompare(side === 'left' ? (na.documentFile || na.document || '') : '',side === 'left' ? (nb.documentFile || nb.document || '') : '')
            || graphCompare(a,b);
        }).forEach(id => add(id,side,side === 'left' ? 0 : 1)));
    }
    const existing = new Set(instances.map(item => item.id));
    collected.ids.forEach(id => { if (!existing.has(id)) add(id,'point',collected.levels.get(id)); });
    // A stable interleaving prevents a large left column consuming the whole cap.
    const ranks = new Map(), counts = {left:0,right:0,point:0};
    instances.forEach(item => { ranks.set(item.key,counts[item.side]); counts[item.side] += 1; });
    const ordered = mode ? instances.filter(item => item.side !== 'point').sort((a,b) =>
      ranks.get(a.key)-ranks.get(b.key) || graphCompare(a.side,b.side)
    ).concat(instances.filter(item => item.side === 'point')) : instances;
    const prioritized = centerID ? ordered.filter(item => item.id === centerID).concat(ordered.filter(item => item.id !== centerID)) : ordered;
    const shown = prioritized.slice(0,limit), visible = new Set(shown.map(item => item.id)), shownKeys = new Set(shown.map(item => item.key));
    const edgeIndexes = [];
    if (mode) globalEdges.forEach(i => {
      const edge = graph.edges[i];
      if (shownKeys.has('left:' + edge.from) && shownKeys.has('right:' + edge.to)) edgeIndexes.push(i);
    });
    if (requests.length) {
      const seenEdges = new Set(edgeIndexes), requested = new Set(collected.ids);
      collected.ids.forEach(id => graphIncident(graph,id).forEach(i => {
        const edge = graph.edges[i];
        if (!seenEdges.has(i) && visible.has(edge.from) && visible.has(edge.to)
          && requested.has(edge.from) && requested.has(edge.to) && graphEdgeAllowed(edge,filters)) {
          seenEdges.add(i); edgeIndexes.push(i);
        }
      }));
    }
    return {instances:shown,edgeIndexes:edgeIndexes.sort((a,b) => a-b),candidateCount:ordered.length,
      omitted:ordered.length-shown.length,levels:Object.fromEntries(collected.levels)};
  }
  function graphAppendRequest(requests, id, level) {
    const result = requests.map(item => ({...item})), found = result.find(item => item.id === id);
    if (found) found.depth += 1;
    else result.push({id,depth:1,level:level || 0});
    return result;
  }
  function graphLayout(graph, selection, mode, viewportWidth = 0) {
    const positions = [], groups = [], geometry = graphGeometry, stepY = geometry.nodeHeight + geometry.rowGap;
    const padding = geometry.padding, halfWidth = geometry.nodeWidth/2, halfHeight = geometry.nodeHeight/2;
    const lastColumn = mode ? (selection.instances.some(item => item.side === 'point') ? 2 : 1)
      : Math.max(0,...selection.instances.map(item => item.level));
    // Expand the physical canvas, never squeeze rows or columns into a viewport.
    const width = Math.max(440,2*padding + geometry.nodeWidth + lastColumn*geometry.columnStep,mode ? viewportWidth : 0);
    let height = 420;
    if (mode) {
      ['left','right','point'].forEach((side,column) => {
        let y = padding + halfHeight, previous = null;
        selection.instances.filter(item => item.side === side).sort((a,b) => {
          const na = graphNode(graph,a.id), nb = graphNode(graph,b.id);
          return graphCompare(side === 'left' ? na.documentFile || na.document || '' : '',side === 'left' ? nb.documentFile || nb.document || '' : '') || graphCompare(a.key,b.key);
        }).forEach(item => {
          const node = graphNode(graph,item.id), key = node.documentFile || node.document || '未归属文档';
          if (side === 'left' && key !== previous) {
            const titles = graph.groupTitles || {}, label = Object.prototype.hasOwnProperty.call(titles,key) ? titles[key] : node.document || node.documentFile || '未归属文档';
            groups.push({key,label,x:padding,y:y-halfHeight+12,width:geometry.nodeWidth}); y += 32; previous = key;
          }
          positions.push({...item,x:padding+halfWidth+column*(width-2*padding-geometry.nodeWidth)/lastColumn,y}); y += stepY;
        });
        height = Math.max(height,y-stepY+halfHeight+padding);
      });
    } else {
      const levels = new Map(), positioned = new Map();
      selection.instances.forEach(item => { if (!levels.has(item.level)) levels.set(item.level,[]); levels.get(item.level).push(item); });
      Array.from(levels.keys()).sort((a,b) => a-b).forEach(level => {
        const anchor = item => {
          const ys = selection.edgeIndexes.map(i => graph.edges[i]).filter(edge => edge.to === item.id && positioned.has(edge.from))
            .map(edge => positioned.get(edge.from).y).sort((a,b) => a-b);
          return ys.length ? ys[Math.floor((ys.length-1)/2)] : padding+halfHeight+32;
        };
        const items = levels.get(level).slice().sort((a,b) => selection.implementation ? anchor(a)-anchor(b) || graphCompare(a.key,b.key) : graphCompare(a.key,b.key));
        let previousY = -Infinity;
        items.forEach((item,row) => {
          const y = selection.implementation ? Math.max(padding+halfHeight+32,anchor(item),previousY+stepY) : padding+halfHeight+row*stepY;
          const position = {...item,x:padding+halfWidth+level*geometry.columnStep,y};
          positions.push(position); positioned.set(item.id,position); previousY = y;
        });
        if (selection.implementation) {
          const sample = items[0], label = sample.layer === 'related' ? '相关功能 · 共用数据' : sample.layer === 'function' ? '业务功能' : sample.layer === 'entry' ? '接口 / 定时任务' : sample.layer.startsWith('method:') ? (sample.callDepth === 0 ? '处理 / 直接绑定方法' : '调用深度 '+sample.callDepth) : '实际访问的数据表 / 配置';
          groups.push({key:'column:'+level,label,x:padding+level*geometry.columnStep,y:padding+12,width:geometry.nodeWidth});
        }
        height = Math.max(height,previousY+halfHeight+padding);
      });
    }
    return {positions,groups,width,height,implementation:!!selection.implementation};
  }
  function graphEdgeRoute(edge, layout) {
    const from = layout.positions.find(item => item.key === 'left:'+edge.from) || layout.positions.find(item => item.id === edge.from);
    const to = layout.positions.find(item => item.key === 'right:'+edge.to) || layout.positions.find(item => item.id === edge.to);
    if (!from || !to) return null;
    const sign = to.x >= from.x ? 1 : -1, halfWidth = graphGeometry.nodeWidth/2, halfHeight = graphGeometry.nodeHeight/2;
    const inset = from.x !== to.x ? halfWidth : 0, startX = from.x+inset*sign, endX = to.x-inset*sign;
    const bend = Math.max(45,Math.abs(endX-startX)*.48);
    let points = [], path = from.key === to.key ? 'M'+from.x+' '+from.y+' c-70 -80 70 -80 0 0' : 'M'+startX+' '+from.y+' C'+(startX+bend*sign)+' '+from.y+' '+(endX-bend*sign)+' '+to.y+' '+endX+' '+to.y;
    let labelX = (from.x+to.x)/2, labelY = (from.y+to.y)/2-5;
    if (layout.implementation && from.x === to.x) {
      // Same-depth/cyclic calls turn in the column gutter, never through labels.
      const x = from.x+halfWidth, outer = x+44;
      path = from.key === to.key ? 'M'+x+' '+(from.y-12)+' C'+(outer+28)+' '+(from.y-60)+' '+(outer+28)+' '+(from.y+60)+' '+x+' '+(from.y+12)
        : 'M'+x+' '+from.y+' C'+outer+' '+from.y+' '+outer+' '+to.y+' '+x+' '+to.y;
      labelX = outer; labelY = (from.y+to.y)/2-5;
    } else if (layout.implementation && Math.abs(to.x-from.x) > graphGeometry.columnStep+1) {
      // Long actual-data/direct-binding edges use free row corridors rather than
      // crossing intervening method labels. All normal rows share an 88px grid;
      // the obstacle check also handles irregular synthetic/custom positions.
      const desired = from.y+halfHeight+graphGeometry.rowGap/2+((from.level || 0)%3-1)*6;
      const obstacles = layout.positions.filter(item => item.x > Math.min(from.x,to.x) && item.x < Math.max(from.x,to.x));
      const minimum = Math.min(...layout.positions.map(item => item.y))+halfHeight+6;
      const candidates = [desired,...obstacles.flatMap(item => [item.y+halfHeight+8,item.y-halfHeight-8])]
        .filter(y => y >= minimum).sort((a,b) => Math.abs(a-desired)-Math.abs(b-desired) || a-b);
      const lane = candidates.find(y => obstacles.every(item => Math.abs(y-item.y) >= halfHeight+6))
        ?? Math.max(...layout.positions.map(item => item.y))+halfHeight+10;
      const firstGutter = startX+sign*(26+((from.level || 0)%4)*8), lastGutter = endX-sign*(26+((from.level || 0)%4)*8);
      points = [[startX,from.y],[firstGutter,from.y],[firstGutter,lane],[lastGutter,lane],[lastGutter,to.y],[endX,to.y]];
      path = points.map(([x,y],i) => (i ? 'L' : 'M')+x+' '+y).join(' ');
      labelX = (firstGutter+lastGutter)/2; labelY = lane-5;
    }
    return {path,labelX,labelY,points};
  }
  function graphHighlight(graph, selectedID, selection) {
    const ids = new Set([selectedID]), edgeIndexes = new Set();
    selection.edgeIndexes.forEach(i => {
      const edge = graph.edges[i];
      if (edge.from === selectedID || edge.to === selectedID) { edgeIndexes.add(i); ids.add(edge.from); ids.add(edge.to); }
    });
    return {ids:Array.from(ids).sort(graphCompare),edgeIndexes:Array.from(edgeIndexes).sort((a,b) => a-b)};
  }
  // T13_GRAPH_PURE_END

  const graphTypeLabels = {function:'业务功能',entry:'接口',task:'定时任务',method:'方法',table:'数据表',test:'测试',config:'配置'};
  const graphRelationLabels = {function_entry:'文档描述 · 接口',function_method:'功能可达方法',function_table:'功能读写表',function_test:'功能静态测试关联',handled_by:'处理',calls:'调用',implemented_by:'实现',registers:'注册回调',accesses:'读写表',reads_config:'读取配置',exercises:'测试静态调用',shared_data:'共用数据（功能对）',shared_methods:'共用方法（功能对）',entry_table:'接口读写表'};
  const graphModes = {functionTables:'功能 ↔ 数据表',sharedData:'功能 ↔ 功能（共用数据）',sharedMethods:'功能 ↔ 共用方法',entryTables:'接口 ↔ 数据表',entryCode:'接口 ↔ 代码'};
  let graphState = {center:null,mode:graphDefaultMode(graphData()),depth:2,requests:[],selected:null,showRelated:false,writesOnly:false,filters:{types:['function','entry','task','method','table','config'],relations:Object.keys(graphRelationLabels),hideUnscanned:true,showMocked:false,certainOnly:false,showWrite:true,showRead:true}};
  let graphCurrent = null;
  function graphData() { return (payload.workbench || {}).graph || {nodes:{},edges:[],adjacency:{},global:{}}; }
  function graphLabel(id) { const node = graphNode(graphData(),id); return node ? node.label || id : id; }
  function graphDetailRoute(node) {
    return typeof node.route === 'string' && node.route.startsWith('#') ? node.route : route(({function:'function',entry:'entry',task:'entry',method:'method',table:'table',test:'test',config:'config'})[node.type] || 'method',node.id);
  }
  function graphFilterRow(input, label, shape = '', count = null) {
    return '<label>' + input + shape + '<span class="graph-filter-label" title="' + escape(label) + '">' + escape(label) + '</span>' + (count == null ? '' : '<span class="graph-filter-count">' + count + '</span>') + '</label>';
  }
  function graphFiltersHTML() {
    const graph = graphData(), state = graphState, filters = state.filters, allNodes = Object.values(graph.nodes || {});
    const collapsed = typeof matchMedia === 'function' && matchMedia('(max-width:1000px)').matches;
    const implementation = !!(state.center && Object.prototype.hasOwnProperty.call(graph.implementations || {},state.center));
    const relationKinds = implementation ? ['function_entry','function_method','handled_by','calls','implemented_by','registers','accesses','reads_config'] : Object.keys(graphRelationLabels).filter(kind => !state.center || !graphSummaryKinds.includes(kind));
    return '<details class="graph-filters-panel"' + (collapsed ? '' : ' open') + '><summary title="图谱筛选与图例 · 点击展开或收起" aria-label="图谱筛选与图例 · 展开或收起">图谱筛选与图例 · 展开/收起</summary><div class="graph-filters"><div class="graph-mode-tabs"><a href="#graph"' + (!state.center ? ' class="active" aria-current="page"' : '') + '>全局</a><span' + (state.center ? ' class="active"' : '') + '>单点展开</span></div>'
      + '<label class="graph-field">从任意节点出发<input id="graph-center-search" type="search" autocomplete="off" placeholder="功能、接口、任务、方法、表、测试、配置键"></label><div id="graph-center-results" class="graph-center-results" aria-live="polite"></div>'
      + (state.center ? '<h2>图谱中心</h2><p class="small">' + escape(graphLabel(state.center)) + '</p><label class="graph-field">' + (implementation ? '调用深度' : '展开层数') + ' <strong id="graph-depth-label">' + state.depth + '</strong><input id="graph-depth" type="range" min="' + (implementation ? '0' : '1') + '" max="6" value="' + state.depth + '"></label>' : '<h2>全局图显示哪两层</h2>' + Object.entries(graphModes).map(([key,label]) => graphFilterRow('<input type="radio" name="graph-mode" value="' + key + '"' + (state.mode === key ? ' checked' : '') + '>',label)).join(''))
      + (implementation ? '<h2>功能实现视图</h2>' + graphFilterRow('<input id="graph-related" type="checkbox"' + (state.showRelated ? ' checked' : '') + '>','显示相关功能（仅共用数据）') + graphFilterRow('<input id="graph-writes-only" type="checkbox"' + (state.writesOnly ? ' checked' : '') + '>','只看写表路径') + '<p class="small muted">调用深度从处理方法起算；表/配置固定最右。写表路径按完整预计算实现图反向保留，之后才应用深度与150节点上限。</p>' : '')
      + '<h2>节点类型 · 形状图例</h2>' + Object.entries(graphTypeLabels).map(([key,label]) => graphFilterRow('<input type="checkbox" data-graph-type="' + key + '"' + (filters.types.includes(key) ? ' checked' : '') + '>',label,'<i class="graph-key graph-key-' + key + '" aria-hidden="true"></i>',allNodes.filter(node => node.type === key).length)).join('')
      + '<h2>关系类型</h2>' + Object.entries(graphRelationLabels).filter(([key]) => relationKinds.includes(key) && graph.edges.some(edge => edge.kind === key)).map(([key,label]) => graphFilterRow('<input type="checkbox" data-graph-relation="' + key + '"' + (filters.relations.includes(key) ? ' checked' : '') + '>',implementation && key === 'function_method' ? '文档直接绑定方法' : label,'',graph.edges.filter(edge => edge.kind === key).length)).join('')
      + '<h2>范围与可信度</h2>' + [['graph-write',filters.showWrite,'写入（默认突出）'],['graph-read',filters.showRead,'只读（默认弱化）'],['graph-certain',filters.certainOnly,'只看确定的关系'],['graph-unscanned',filters.hideUnscanned,'隐藏未扫描方法'],['graph-mocked',filters.showMocked,'显示 mock（模拟调用，未真实执行）']].map(([id,checked,label]) => graphFilterRow('<input id="' + id + '" type="checkbox"' + (checked ? ' checked' : '') + '>',label)).join('')
      + '<p class="small muted">' + (implementation ? '实现视图不含测试、未扫描方法、其他功能或汇总边；相关功能仅由上方选项加入。' : '邻域默认隐藏汇总关系、测试、未扫描方法；可显式勾选测试或关闭未扫描筛选。') + '中心节点始终保留。类型/关系筛选只选择已有图；不会推导新业务关系。</p></div></details>';
  }
  function graphLegendHTML() {
    return '<div class="graph-legend" aria-label="图谱文字图例">' + Object.entries(graphTypeLabels).map(([key,label]) => '<span><i class="graph-key graph-key-' + key + '" aria-hidden="true"></i>' + label + '</span>').join('')
      + '<span><i class="graph-line-key graph-line-document"></i>文档描述 · 点线</span><span><i class="graph-line-key graph-line-handled"></i>处理 · 粗实线</span><span><i class="graph-line-key"></i>调用 · 实线</span><span><i class="graph-line-key graph-line-implementation"></i>实现 · 长虚线</span><span><i class="graph-line-key graph-line-write"></i>写入 · 粗实线</span><span><i class="graph-line-key graph-line-read"></i>只读 · 弱化虚线</span><span><i class="graph-line-key graph-line-ambiguous"></i>ambiguous · 虚线「歧义」</span><span><i class="graph-line-key graph-line-test"></i>测试关联 · 紫色点线</span><span><i class="graph-line-key graph-line-register"></i>注册回调 · 蓝色虚线</span><span><i class="graph-line-key graph-line-config"></i>读取配置 · 青绿色细虚线</span><span><i class="graph-line-key graph-line-shared"></i>共用数据/方法 · 点划线</span><span>● 金色圆点：文档可能过期</span><span>mock：模拟调用，未真实执行（默认隐藏）</span></div>';
  }
  function graphNodeSVG(position) {
    const node = graphNode(graphData(),position.id), type = node.type, short = graphShortLabel(node.label || node.id), signature = graphSignature(node);
    let shape = '', text = '', color = 'var(--tq-code)';
    if (type === 'function') { shape = '<rect class="graph-node-shape" x="-100" y="-21" width="200" height="42" rx="7" fill="var(--tq-doc)" stroke="var(--tq-doc)"/>'; text = '<text class="graph-light-label" text-anchor="middle" y="4">' + escape(short) + '</text>'; }
    else if (type === 'entry' || type === 'task') { shape = '<rect class="graph-node-shape" x="-100" y="-18" width="200" height="36" rx="18" fill="#fff" stroke="var(--tq-entry)"' + (type === 'task' ? ' stroke-dasharray="5 3"' : '') + '/>'; text = '<text text-anchor="middle" y="4">' + escape(short) + '</text>'; }
    else if (type === 'config') { shape = '<polygon class="graph-node-shape" points="-94,-13 -82,-13 -75,-6 -75,6 -82,13 -94,13 -101,6 -101,-6" fill="var(--tq-config)" stroke="var(--tq-config)"/>'; text = '<text x="-68" y="4">' + escape(short) + '</text>'; }
    else { color = type === 'table' ? 'var(--tq-data)' : type === 'test' ? 'var(--tq-test)' : color; shape = type === 'table' ? '<rect class="graph-node-shape" x="-99" y="-11" width="22" height="22" fill="' + color + '" stroke="' + color + '"/>' : type === 'test' ? '<path class="graph-node-shape" d="M-88 -12 L-76 0 L-88 12 L-100 0 Z" fill="' + color + '" stroke="' + color + '"/>' : '<circle class="graph-node-shape" cx="-88" r="10" fill="' + color + '" stroke="' + color + '"/>'; text = '<text x="-68" y="4">' + escape(short) + '</text>'; }
    return '<g class="graph-node" data-graph-node="' + escape(node.id) + '" data-graph-instance="' + escape(position.key) + '" tabindex="0" role="button" aria-label="' + escape(graphTypeLabels[type] + '：' + signature + '；回车选中') + '" transform="translate(' + position.x + ' ' + position.y + ')"><title>' + escape(signature + ' · ' + (graphTypeLabels[type] || type) + (node.scanned === false ? ' · 未扫描' : '')) + '</title><rect class="graph-focus-ring" x="-104" y="-28" width="208" height="56" rx="8"/>' + shape + text + (node.status === 'stale' ? '<circle class="graph-stale-dot" cx="89" cy="-19" r="5"/>' : '') + '</g>';
  }
  function graphEdgeStyle(edge) {
    const documentEdge = edge.kind === 'function_entry' || edge.kind === 'function_method', readOnly = graphReadOnly(edge), operations = edge.operations || (edge.operation ? [edge.operation] : []), write = edge.write === true || operations.includes('write');
    let color = write ? 'var(--tq-write)' : readOnly ? 'var(--tq-read)' : edge.kind === 'exercises' || edge.kind === 'function_test' ? 'var(--tq-cover)' : edge.kind === 'handled_by' || edge.kind === 'registers' ? 'var(--tq-entry)' : edge.kind === 'reads_config' ? 'var(--tq-read)' : documentEdge || edge.kind.startsWith('shared_') ? 'var(--tq-weak)' : 'var(--tq-callgrey)';
    let dash = readOnly ? '5 5' : edge.kind === 'implemented_by' ? '8 4' : edge.kind === 'registers' ? '6 4' : documentEdge || edge.kind === 'exercises' || edge.kind === 'function_test' ? '2 5' : edge.kind.startsWith('shared_') ? '9 2 2 2' : '';
    const certainty = graphDisplayCertainty(edge);
    if (certainty === 'ambiguous' || certainty === 'unresolved' || edge.mocked) dash = '5 4';
    if (certainty === 'ambiguous') color = 'var(--tq-weak)';
    return {color,dash,width:write || edge.kind === 'handled_by' ? 2.8 : 1.7,readOnly,certainty};
  }
  function graphEdgeText(edge) {
    const ops = edge.operations || (edge.operation ? [edge.operation] : []), certainty = graphDisplayCertainty(edge);
    const binding = graphCurrent && graphCurrent.selection.implementation && edge.kind === 'function_method' && graphCurrent.selection.rootEdgeIndexes.includes(graphData().edges.indexOf(edge));
    return (binding ? '文档直接绑定方法' : graphRelationLabels[edge.kind] || edge.kind) + (ops.length ? ' · ' + ops.map(op => (({read:'读',write:'写',unknown:'操作未知'})[op] || op) + (edge.operationReach && edge.operationReach[op] ? '(' + ({certain:'确定',ambiguous:'歧义',unresolved:'未解析'})[edge.operationReach[op]] + ')' : '')).join('/') : '') + (certainty === 'ambiguous' ? ' · 歧义' : certainty === 'unresolved' ? ' · 未解析' : '') + (edge.mocked ? ' · mock 模拟调用，未真实执行' : '') + (edge.async ? ' · async 异步边界' : '');
  }
  function graphEdgeSVG(index, layout) {
    const edge = graphData().edges[index], routed = graphEdgeRoute(edge,layout);
    if (!routed) return '';
    const style = graphEdgeStyle(edge);
    const special = [style.certainty === 'ambiguous' ? '歧义' : style.certainty === 'unresolved' ? '未解析' : '',edge.mocked ? 'mock' : '',edge.async ? 'async' : '',edge.kind === 'registers' ? '注册' : '',edge.kind === 'shared_data' && layout.implementation ? '共用数据' : '',edge.kind === 'function_method' && layout.implementation ? '文档绑定' : ''].filter(Boolean).join(' · ');
    return '<g class="graph-edge' + (style.readOnly ? ' is-readonly' : '') + '" data-graph-edge="' + index + '"><title>' + escape(graphEdgeText(edge)) + '</title><path d="' + routed.path + '" stroke="' + style.color + '" stroke-width="' + style.width + '"' + (style.dash ? ' stroke-dasharray="' + style.dash + '"' : '') + '/>' + (special ? '<text class="graph-edge-label" x="' + routed.labelX + '" y="' + routed.labelY + '" text-anchor="middle">' + escape(special) + '</text>' : '') + '</g>';
  }
  function graphRelationDetails(edge) {
    let html = '';
    const workbench = payload.workbench || {}, methodRecord = Number.isInteger(edge.sharedMethodsIndex) ? (workbench.sharedMethods || [])[edge.sharedMethodsIndex] || {} : {}, tableRecord = Number.isInteger(edge.sharedDataIndex) ? (workbench.sharedData || [])[edge.sharedDataIndex] || {} : {};
    const ids = methodRecord.methods || edge.methods || edge.sharedMethods || [];
    if (ids.length) html += '<details><summary>共用方法清单 · ' + ids.length + '</summary><ul>' + ids.map(item => '<li>' + escape(graphLabel(typeof item === 'string' ? item : item.id)) + (methodRecord.methodReach ? ' · ' + escape(methodRecord.methodReach[typeof item === 'string' ? item : item.id] || '') : '') + '</li>').join('') + '</ul></details>';
    const tables = tableRecord.tables || edge.tables || edge.sharedTables || [];
    if (tables.length) html += '<details><summary>共用数据清单 · ' + tables.length + '</summary><ul>' + tables.map(item => {
      const operations = side => (side.operations || []).map(op => ({read:'读',write:'写',unknown:'操作未知'})[op] || op).join('/') + ' · ' + (side.reach || '');
      return '<li>' + escape(graphLabel(typeof item === 'string' ? item : item.id)) + (typeof item === 'object' ? '<p>左功能：' + escape(operations(item.left || {})) + '；右功能：' + escape(operations(item.right || {})) + '</p><details><summary>逐操作确定性</summary><pre>' + escape(JSON.stringify(item,null,2)) + '</pre></details>' : '') + '</li>';
    }).join('') + '</ul></details>';
    if (Number.isInteger(edge.associationIndex)) {
      const association = ((workbench.functions || {})[edge.from] || {}).tests || [], record = association[edge.associationIndex];
      if (record) html += '<details><summary>静态关联目标清单</summary><pre>' + escape(JSON.stringify(record,null,2)) + '</pre></details>';
    }
    if (edge.trigger != null) html += '<p>触发条件（显式规则）：<code>' + escape(edge.trigger) + '</code></p>';
    return html;
  }
  function graphInspector(id) {
    const target = $('#graph-detail'); if (!target) return;
    const graph = graphData(), node = graphNode(graph,id);
    if (!node) { target.innerHTML = panel('选中节点','<p class="muted">单击或键盘聚焦后按 Enter，查看全部关联；双击节点追加下一层。</p>'); return; }
    const allIncident = graphIncident(graph,id), implementation = graphCurrent.selection.implementation;
    const roots = new Set(((graph.implementations || {})[graphState.center] || {}).rootEdgeIndexes || []);
    const incident = graphState.mode === 'global' ? allIncident : allIncident.filter(i =>
      !graphSummaryKinds.includes(graph.edges[i].kind) ||
      (implementation && roots.has(i)) ||
      (implementation && graphState.filters.showRelated && graph.edges[i].kind === 'shared_data' && graphCurrent.selection.edgeIndexes.includes(i)));
    const edgesToShow = incident.filter(i => !graph.edges[i].mocked || graphState.filters.showMocked), mockedHidden = incident.length-edgesToShow.length;
    const original = byID.get(id), evidence = node.type === 'config' ? null : node.evidence || (original && nodeEvidence(original));
    target.innerHTML = panel('选中节点 · ' + (graphTypeLabels[node.type] || node.type),'<h3>' + escape(node.label || node.id) + '</h3>' + (node.type === 'method' || node.type === 'test' ? '<p class="graph-signature"><strong>完整签名</strong><br><code>' + escape(graphSignature(node)) + '</code></p>' : '') + '<p class="small muted">' + escape(node.document || '') + '</p>' + (node.status && typeof docBadge === 'function' ? docBadge(node.status) : '') + '<div class="graph-actions"><a href="' + escape(graphDetailRoute(node)) + '">打开详情</a><a data-graph-center="' + escape(id) + '" href="' + route('graph',id) + '">以它为中心展开</a>' + evidenceButton(evidence,'源码') + '</div><p class="small muted">当前模式索引关联 ' + edgesToShow.length + ' 条；不受 150 节点显示上限限制。筛选外关系标注为隐藏。</p>' + (graphState.mode !== 'global' ? '<p class="small muted">功能汇总关系仅在全局模式显示。</p>' : '') + (mockedHidden ? '<p class="small muted">另有 ' + mockedHidden + ' 条 mock 关系默认隐藏；勾选「显示 mock」后查看。</p>' : '') + edgesToShow.map(i => {
      const edge = graph.edges[i], other = edge.from === id ? edge.to : edge.from, otherNode = graphNode(graph,other);
      const shown = graphCurrent.selection.edgeIndexes.includes(i), direction = edge.symmetric ? '↔' : edge.from === id ? '→' : '←';
      return '<div class="graph-relation" data-graph-relation-index="' + i + '"><strong>' + escape(direction + ' ' + graphLabel(other)) + '</strong><p>' + escape(graphEdgeText(edge)) + '</p>' + badge(graphDisplayCertainty(edge)) + (!shown ? '<p class="graph-hidden-label">当前筛选/层数/显示上限外；仍保留此索引关联</p>' : '') + (otherNode ? '<div><a href="' + escape(graphDetailRoute(otherNode)) + '">打开详情</a> · <a href="' + route('graph',other) + '">设为中心</a><button type="button" data-graph-select="' + escape(other) + '">高亮</button></div>' : '') + graphRelationDetails(edge) + (edge.evidences || (edge.evidence ? [edge.evidence] : [])).map(ev => evidenceButton(ev,'关系证据')).join(' ') + '</div>';
    }).join(''));
    $$('[data-graph-select]',target).forEach(button => button.addEventListener('click',() => graphChoose(button.dataset.graphSelect)));
    $$('[data-graph-center]',target).forEach(link => link.addEventListener('click',() => {
      if (graphState.center === link.dataset.graphCenter) { graphState.requests = [{id:graphState.center,depth:graphState.depth,level:0}]; graphPaint(); }
    }));
  }
  function graphChoose(id) {
    graphState.selected = id;
    const selected = graphCurrent.selection.implementation && id === graphState.center
      ? {ids:graphCurrent.selection.instances.map(item=>item.id),edgeIndexes:graphCurrent.selection.edgeIndexes}
      : graphHighlight(graphData(),id,graphCurrent.selection);
    const activeNodes = new Set(selected.ids), activeEdges = new Set(selected.edgeIndexes);
    $$('.graph-node',main).forEach(element => { element.classList.toggle('is-dim',!activeNodes.has(element.dataset.graphNode)); element.classList.toggle('is-selected',element.dataset.graphNode === id); });
    $$('.graph-edge',main).forEach(element => { element.classList.toggle('is-dim',!activeEdges.has(Number(element.dataset.graphEdge))); element.classList.toggle('is-highlight',activeEdges.has(Number(element.dataset.graphEdge))); });
    graphInspector(id);
  }
  function graphSetZoom(zoom, ratioX = .5, ratioY = .5) {
    const svg = $('#graph-svg'), stage = $('#graph-canvas'), previous = graphCurrent.zoom;
    const surface = graphSurface(graphCurrent.layout,zoom), ratio = surface.zoom/previous;
    graphCurrent.zoom = surface.zoom;
    if (svg) {
      svg.setAttribute('viewBox',surface.viewBox);
      svg.setAttribute('width',surface.width); svg.setAttribute('height',surface.height);
    }
    if (stage) {
      stage.scrollLeft = (stage.scrollLeft+stage.clientWidth*ratioX)*ratio-stage.clientWidth*ratioX;
      stage.scrollTop = (stage.scrollTop+stage.clientHeight*ratioY)*ratio-stage.clientHeight*ratioY;
    }
  }
  function graphZoom(factor, ratioX = .5, ratioY = .5) { graphSetZoom(graphCurrent.zoom*factor,ratioX,ratioY); }
  function graphBindViewport() {
    const svg = $('#graph-svg'), stage = $('#graph-canvas'); let pan = null, dragged = false;
    // Toolbar survives graphPaint: replace handlers rather than accumulating them.
    $('#graph-fit').onclick = () => {
      graphSetZoom(graphFitZoom(graphCurrent.layout,{width:stage.clientWidth,height:stage.clientHeight}));
      stage.scrollLeft = 0; stage.scrollTop = 0;
    };
    $('#graph-in').onclick = () => graphZoom(1.25); $('#graph-out').onclick = () => graphZoom(.8);
    svg.addEventListener('wheel',event => {
      // Ordinary wheel/trackpad scroll stays native; modifier-wheel zooms.
      if (!event.ctrlKey && !event.metaKey) return;
      event.preventDefault(); const rect = stage.getBoundingClientRect();
      graphZoom(event.deltaY < 0 ? 1/.85 : .85,(event.clientX-rect.left)/stage.clientWidth,(event.clientY-rect.top)/stage.clientHeight);
    },{passive:false});
    svg.addEventListener('pointerdown',event => {
      if (event.button !== 0 || event.target.closest('[data-graph-node]')) return;
      pan = {id:event.pointerId,x:event.clientX,y:event.clientY,left:stage.scrollLeft,top:stage.scrollTop}; dragged = false;
      svg.setPointerCapture(event.pointerId); svg.classList.add('is-panning');
    });
    svg.addEventListener('pointermove',event => {
      if (!pan || pan.id !== event.pointerId) return;
      const dx = event.clientX-pan.x, dy = event.clientY-pan.y; dragged = dragged || Math.abs(dx)+Math.abs(dy)>3;
      stage.scrollLeft = pan.left-dx; stage.scrollTop = pan.top-dy;
    });
    const end = event => { if (!pan || pan.id !== event.pointerId) return; pan = null; svg.classList.remove('is-panning'); if (svg.hasPointerCapture(event.pointerId)) svg.releasePointerCapture(event.pointerId); };
    svg.addEventListener('pointerup',end); svg.addEventListener('pointercancel',end); svg.addEventListener('lostpointercapture',() => { pan = null; svg.classList.remove('is-panning'); });
    svg.addEventListener('click',event => { const node = event.target.closest('[data-graph-node]'); if (node && !dragged) graphChoose(node.dataset.graphNode); dragged = false; });
    svg.addEventListener('keydown',event => { const node = event.target.closest('[data-graph-node]'); if (node && (event.key === 'Enter' || event.key === ' ')) { event.preventDefault(); graphChoose(node.dataset.graphNode); } });
    svg.addEventListener('dblclick',event => {
      const element = event.target.closest('[data-graph-node]'); if (!element) return;
      event.preventDefault(); const position = graphCurrent.layout.positions.find(item => item.key === element.dataset.graphInstance);
      if (graphCurrent.selection.implementation) {
        graphState.depth = Math.min(6,Math.max(graphState.depth+1,(position && position.callDepth || 0)+1));
        const control = $('#graph-depth'), label = $('#graph-depth-label');
        if (control) control.value = graphState.depth;
        if (label) label.textContent = graphState.depth;
      } else graphState.requests = graphAppendRequest(graphState.requests,element.dataset.graphNode,position ? position.level : 0);
      graphState.selected = element.dataset.graphNode; graphPaint(true);
      const focus = $$('.graph-node',main).find(item => item.dataset.graphNode === element.dataset.graphNode); if (focus) focus.focus({preventScroll:true});
    });
  }
  function graphPaint(preserveView = false) {
    const graph = graphData(), previous = graphCurrent, host = $('#graph-canvas');
    const scroll = preserveView ? {left:host.scrollLeft,top:host.scrollTop} : {left:0,top:0};
    const selection = graphSelect(graph,{mode:graphState.center ? null : graphState.mode,centerID:graphState.center,requests:graphState.requests,depth:graphState.depth,showRelated:graphState.showRelated,writesOnly:graphState.writesOnly,filters:graphState.filters,limit:150});
    const layout = graphLayout(graph,selection,!graphState.center,Math.max(0,host.clientWidth-2));
    const surface = graphSurface(layout,preserveView && previous ? previous.zoom : 1);
    graphCurrent = {selection,layout,zoom:surface.zoom};
    $('#graph-count').textContent = '显示 ' + selection.instances.length + ' 个节点' + (!graphState.center ? '（左右副本分别计数）' : '') + ' · 筛选后已请求 ' + selection.candidateCount + ' 个';
    $('#graph-limit').hidden = !selection.omitted;
    const layerLabel = layer => layer === 'entry' ? '接口/任务' : layer === 'related' ? '相关功能' : layer === 'function' ? '中心功能' : layer.startsWith('method:') ? '调用深度'+layer.split(':')[1]+'的方法' : '调用深度'+layer.split(':')[1]+'的表/配置';
    $('#graph-limit').textContent = selection.omitted ? '已达显示上限，还有 ' + selection.omitted + ' 个未显示（全部已请求层、筛选后候选集减去显示集）' + (selection.implementation ? '；按浅到深保留；省略：' + Object.entries(selection.omittedLayers).map(([layer,count]) => layerLabel(layer)+' '+count+'个').join('、') : '') : '';
    host.innerHTML = '<svg id="graph-svg" role="group" aria-label="' + escape(graphState.center ? '以 ' + graphLabel(graphState.center) + ' 为中心的关系图谱' : '全局关系图谱：' + graphModes[graphState.mode]) + '" width="' + surface.width + '" height="' + surface.height + '" viewBox="' + surface.viewBox + '"><g>' + layout.groups.map(group => '<text class="graph-group-label" x="' + group.x + '" y="' + group.y + '"><title>' + escape(group.label) + '</title>' + escape(graphShortLabel(group.label,group.width)) + '</text><path class="graph-group-rule" d="M' + group.x + ' ' + (group.y+7) + ' h' + group.width + '"/>').join('') + '</g><g>' + selection.edgeIndexes.map(i => graphEdgeSVG(i,layout)).join('') + '</g><g>' + layout.positions.map(graphNodeSVG).join('') + '</g></svg>' + (!selection.instances.length ? empty('当前筛选下没有可显示节点；请调整类型、关系或可信度筛选。') : '');
    host.scrollLeft = scroll.left; host.scrollTop = scroll.top;
    graphBindViewport();
    if (graphState.selected) graphChoose(graphState.selected); else graphInspector(null);
  }
  function renderGraph(centerID) {
    const graph = graphData(), center = centerID || null;
    const implementation = !!(center && Object.prototype.hasOwnProperty.call(graph.implementations || {},center));
    if (graphState.center !== center) { graphState.center = center; graphState.selected = center; graphState.requests = center ? [{id:center,depth:graphState.depth,level:0}] : []; graphState.filters.relations = Object.keys(graphRelationLabels); }
    if (center && !graphNode(graph,center)) {
      main.innerHTML = heading('RELATION GRAPH / 关系图谱','节点不在当前图谱中','图谱只展示生成器预计算的节点（含配置键），不从诊断或未知 ID 推断关系。') + '<p><a href="#graph">返回全局图谱</a></p>' + empty(center);
      const explorer = $('#explorer'); if (explorer) explorer.innerHTML = graphFiltersHTML();
      return;
    }
    main.innerHTML = heading('RELATION GRAPH / 关系图谱',center ? '单点展开 · ' + escape(graphLabel(center)) : '全局关系图谱','单击/Enter 高亮全部邻接，双击追加下一层；背景拖动或滚动浏览，Ctrl/⌘+滚轮或按钮缩放；适应窗口至少保留 11px 字号。')
      + '<div class="graph-split"><section class="graph-workspace" aria-label="图谱画布"><div class="graph-toolbar"><h2>' + escape(center ? (implementation ? '功能实现（默认 2 层调用）' : '层级展开（默认 2 层）') : graphModes[graphState.mode]) + '</h2><button type="button" id="graph-fit">适应窗口</button><button type="button" id="graph-in" aria-label="放大图谱">＋</button><button type="button" id="graph-out" aria-label="缩小图谱">−</button></div><p id="graph-count" class="graph-count" aria-live="polite"></p><p id="graph-limit" class="graph-limit" role="status" hidden></p><div id="graph-canvas" class="graph-stage" role="region" aria-label="可滚动关系图谱画布" tabindex="0"></div>' + graphLegendHTML()
      + '<div class="graph-notices" role="note"><p>共用数据规则：两个功能的预计算表集合有交集，保留各自读写；共用方法规则：两个功能可达的扫描内方法有交集。第三种全局模式直接展示这些共用方法，不在浏览器推算。</p><p>注册回调不代表同步、立即或保证执行；trigger 只来自显式规则。async 表示异步边界，可能切换线程，不保证事务和异常同步传播。</p><p>测试是静态调用关联，不代表运行时覆盖或覆盖率；mock 是模拟调用，未真实执行（默认隐藏）。未追到不等于没有，静态可达不等于运行时执行。</p></div></section><aside id="graph-detail" class="graph-inspector" aria-label="图谱选中节点详情" aria-live="polite"></aside></div>';
    const explorer = $('#explorer');
    if (explorer) explorer.innerHTML = graphFiltersHTML();
    else main.insertAdjacentHTML('afterbegin','<aside id="graph-local-filters">' + graphFiltersHTML() + '</aside>');
    const filterRoot = explorer || $('#graph-local-filters');
    $('#graph-center-search',filterRoot).addEventListener('input',event => {
      const query = event.target.value.trim().toLowerCase(), result = $('#graph-center-results',filterRoot);
      if (!query) { result.innerHTML = ''; return; }
      const found = Object.values(graph.nodes).filter(node => (node.label + ' ' + node.id).toLowerCase().includes(query)).sort((a,b) => graphCompare(a.id,b.id));
      result.innerHTML = '<p>匹配 ' + found.length + ' 个，显示前 ' + Math.min(found.length,30) + ' 个</p>' + found.slice(0,30).map(node => '<a href="' + route('graph',node.id) + '">' + escape((graphTypeLabels[node.type] || node.type) + ' · ' + node.label) + '</a>').join('');
    });
    $$('[name=graph-mode]',filterRoot).forEach(input => input.addEventListener('change',() => { graphState.mode = input.value; graphState.requests = []; graphState.selected = null; renderGraph(); }));
    const depth = $('#graph-depth',filterRoot);
    if (depth) depth.addEventListener('input',() => { graphState.depth = Number(depth.value); $('#graph-depth-label',filterRoot).textContent = depth.value; graphState.requests = [{id:center,depth:graphState.depth,level:0}]; graphPaint(); });
    const update = () => {
      graphState.filters.types = $$('[data-graph-type]:checked',filterRoot).map(input => input.dataset.graphType);
      graphState.filters.relations = $$('[data-graph-relation]:checked',filterRoot).map(input => input.dataset.graphRelation);
      if (implementation) {
        graphState.showRelated = $('#graph-related',filterRoot).checked;
        graphState.writesOnly = $('#graph-writes-only',filterRoot).checked;
        if (graphState.showRelated) graphState.filters.relations.push('shared_data');
      }
      graphState.filters.showWrite = $('#graph-write',filterRoot).checked; graphState.filters.showRead = $('#graph-read',filterRoot).checked;
      graphState.filters.certainOnly = $('#graph-certain',filterRoot).checked; graphState.filters.hideUnscanned = $('#graph-unscanned',filterRoot).checked; graphState.filters.showMocked = $('#graph-mocked',filterRoot).checked;
      graphPaint();
    };
    $$('input[type=checkbox]',filterRoot).forEach(input => input.addEventListener('change',update));
    graphPaint();
  }
'''
