"""T19 selection-scoped details: a single directed scope drives every count/list."""

SELECTION_CSS = r'''
.t17-stats{min-height:0;margin:0;overflow:visible;white-space:normal}
#t19-stats{min-width:0;flex-shrink:0}
.t17-stats.t22-stat-cards{display:grid;grid-template-columns:minmax(0,1fr) minmax(180px,.9fr) minmax(0,1fr);gap:8px;padding:10px;border-bottom:1px solid var(--line);background:#f8fbfc}
.t22-stat-card{min-width:0;border:1px solid #cbdce6;border-radius:8px;padding:10px 12px;overflow-wrap:anywhere}
.t22-stat-up{background:color-mix(in srgb, var(--tq-up) 12%, transparent)}.t22-stat-down{background:color-mix(in srgb, var(--tq-down) 12%, transparent);border-color:var(--tq-down)}
.t22-stat-card h2{display:flex;align-items:center;gap:7px;margin:0 0 8px;font-size:14px;line-height:1.4;color:var(--tq-up-ink)}.t22-stat-down h2{color:var(--tq-down-ink)}.t22-stat-card h2>strong{font-size:19px}
.t22-stat-swatch{display:inline-block;width:12px;height:12px;flex-shrink:0;border:1px solid var(--tq-up);border-radius:3px;background:color-mix(in srgb, var(--tq-up) 12%, transparent)}.t22-stat-down .t22-stat-swatch{border-color:var(--tq-down);background:color-mix(in srgb, var(--tq-down) 12%, transparent)}
.t22-stat-types{display:flex;flex-wrap:wrap;align-items:flex-start;gap:6px;min-width:0}
.t22-stat-types .t22-stat-type{margin:0;max-width:100%;white-space:normal;text-align:left;font-size:12px;line-height:1.5;padding:4px 7px;border:1px solid var(--tq-up);border-radius:6px;color:var(--tq-up-ink);background:#ffffffbd}.t22-stat-down .t22-stat-type{border-color:var(--tq-down);color:var(--tq-down-ink)}
.t22-stat-type strong{white-space:nowrap}.t22-stat-types .t22-stat-type:hover,.t22-stat-types .t22-stat-type:focus-visible,.t22-stat-types .t22-stat-type.active{border-color:#007e86;background:#007e86;color:#fff;outline-offset:2px}
.t22-stat-selected{display:flex;flex-direction:column;justify-content:center;gap:5px;background:#007e86;color:#fff;border-color:#007e86;box-shadow:0 2px 6px #00636a28}.t22-stat-role{font-size:12px;font-weight:700;opacity:.9}.t22-stat-name{font-size:16px;line-height:1.5;overflow-wrap:anywhere}.t22-stat-kind{font-size:11px;opacity:.85}
.t22-stat-empty{font-size:13px;color:#5e7280}.t22-stat-down .t22-stat-empty{color:var(--tq-down-ink)}.t22-stat-note{grid-column:1/-1;margin:0;color:#566c76;font-size:11px;line-height:1.6;overflow-wrap:anywhere}
.t22-table-access{display:inline-flex;align-items:center;gap:4px;max-width:100%;border:1px solid #b8cedb;border-radius:4px;padding:2px 6px;background:color-mix(in srgb, var(--tq-read) 12%, transparent);color:var(--tq-read-ink);font-size:11px;line-height:1.5}.t22-table-access[data-t22-access="write"]{background:color-mix(in srgb, var(--tq-write) 12%, transparent);border-color:var(--tq-write);color:var(--tq-write-ink)}.t22-table-access[data-t22-access="read-write"]{background:color-mix(in srgb, var(--tq-read) 12%, transparent);border-color:var(--tq-read);color:var(--tq-read-ink)}.t22-table-access[data-t22-access="unknown"]{background:#f2f3f4;border-color:#ced3d6;color:#69747b}
.t22-table-methods>section{padding:8px 0}.t22-table-methods h3{font-size:14px;margin:0 0 8px}.t22-table-methods>section+section{border-top:1px solid var(--line)}
.t19-scope-note{display:flex;gap:12px;align-items:center;padding:9px 11px;margin-top:9px;border-radius:5px;background:#eaf4f3;color:#355b61;font-size:12px;overflow-wrap:anywhere}
.t19-scope-note span{min-width:0;flex:1}.t19-scope-note button{flex-shrink:0;max-width:40%;white-space:normal;font-size:11px}
.t19-relation{font-size:10px;color:#567680;min-width:75px;max-width:180px}
.t19-list-note{font-size:11px;color:#607a84;margin:0 0 8px}
.t19-document{border-top:1px solid var(--line);padding:10px 0}.t19-document h3{font-size:14px;margin:0 0 6px}.t19-document .doc-body{white-space:pre-wrap;overflow-wrap:anywhere;font:12px/1.8 inherit}
.t19-change pre,.t19-raw{white-space:pre-wrap;overflow-wrap:anywhere;font-size:11px}
@media(max-width:1000px){.t17-stats.t22-stat-cards{grid-template-columns:minmax(0,1fr) minmax(150px,.9fr) minmax(0,1fr);gap:6px;padding:8px}.t22-stat-card{padding:9px}.t22-stat-name{font-size:14px}.t19-scope-note{font-size:11px;gap:6px}.t19-scope-note button{font-size:10px}.t19-relation{min-width:52px;max-width:100px}.t17-related-row{flex-wrap:wrap}.t17-related-row>button:first-child{flex-basis:65%}}
@media(max-width:720px){.t17-stats.t22-stat-cards{grid-template-columns:minmax(0,1fr);gap:6px;padding:7px}.t22-stat-selected{order:-1}.t22-stat-card{padding:8px 10px}.t22-stat-card h2{margin-bottom:6px}.t22-stat-name{font-size:14px}.t22-stat-types{gap:5px}.t22-stat-types .t22-stat-type{font-size:11px}.t22-stat-note{font-size:11px}}
'''

SELECTION_JS = r'''
  const t19ScopeCache=new Map();
  function t19Stats(id) { return t21Stats(id); }
  function t19Scope(id=t17State(t17Current).selected) {
    if(!t19ScopeCache.has(id))t19ScopeCache.set(id,t21Scope(id));
    return t19ScopeCache.get(id);
  }
  function t19SelectedSections(scope) {
    return scope.byType.section.map(id=>t17Graph.nodes[id]?.sectionKey).filter(key=>docByKey.has(key));
  }
  function t19Diagnostics(scope) {
    const n=t17Graph.nodes[scope.id],key=n.sectionKey||functions[scope.id]?.sectionKey;
    const items=byID.has(scope.id)?nodeDiagnostics(scope.id):docByKey.get(key)?.diagnostics||[];
    return [...new Map(items.map(x=>[typeof x==='string'?x:JSON.stringify(x),x])).values()];
  }
  function t19BindingTarget(b) {return b.kind==='table'&&!t17Graph.nodes[b.target]?'table:'+b.target:b.target;}
  function t19EntityTables(version,allowed) {
    const evidence=version?.evidence;
    if(!evidence?.file||!Number.isInteger(evidence.startLine)||!Number.isInteger(evidence.endLine))return [];
    return [...allowed].filter(id=>{
      const node=byID.get(id),point=node?.evidence;
      return t17Graph.nodes[id]?.type==='table'&&point?.file===evidence.file&&point.startLine>=evidence.startLine&&point.startLine<=evidence.endLine;
    });
  }
  function t19Changes(scope) {
    const allowed=new Set([scope.id,...scope.ids]),keys=t19SelectedSections(scope);
    const ownKey=t17Graph.nodes[scope.id]?.sectionKey;
    if(ownKey&&docByKey.has(ownKey)&&!keys.includes(ownKey))keys.push(ownKey);
    const result=[],seen=new Set();
    keys.forEach(key=>(docByKey.get(key)?.bindings||[]).forEach(b=>{
      for(const [group,changes] of [['代码变化',b.changes||[]],['分析器范围变化',b.analyzerScopeChanges||[]]])for(const change of changes){
        const versions=[change.before,change.after].filter(x=>x?.id),detailIds=[],relatedIds=[];
        for(const version of versions){
          const matches=allowed.has(version.id)?[version.id]:change.kind.startsWith('entity_')?t19EntityTables(version,allowed):[];
          if(matches.length){relatedIds.push(...matches);detailIds.push(version.id);}
        }
        const bindingTarget=t19BindingTarget(b);
        if(!(versions.length?relatedIds.length:allowed.has(bindingTarget)))continue;
        const stamp=JSON.stringify([group,change]);if(seen.has(stamp))continue;seen.add(stamp);
        result.push({group,target:allowed.has(bindingTarget)?bindingTarget:relatedIds[0],change,detailIds});
      }
    }));return result;
  }
  function t19Trim(value,allowed) {
    if(Array.isArray(value))return value.map(v=>t19Trim(v,allowed)).filter(v=>v!==undefined);
    if(value&&typeof value==='object'){
      if(typeof value.id==='string'&&!allowed.has(value.id))return undefined;
      return Object.fromEntries(Object.entries(value).map(([k,v])=>[k,t19Trim(v,allowed)]).filter(([,v])=>v!==undefined));
    }return value;
  }
  // Table attributes use raw single-valued operation facts, not route read/write
  // flags (which may expand operations). Route method IDs equal raw symbol IDs.
  const t22TableAccessCache=new Map();
  let t22TableAccessReady=false;
  function t22TableAccess(id) {
    if(!t22TableAccessReady){
      const collected=new Map();
      for(const edge of index.edges||[]){
        if(edge.kind!=='accesses'||!['symbol','data_operation'].includes(byID.get(edge.from)?.kind)||byID.get(edge.to)?.kind!=='table')continue;
        const operation=edge.operation;if(!['write','read','unknown'].includes(operation))continue;
        if(!collected.has(edge.to))collected.set(edge.to,{write:new Set(),read:new Set(),unknown:new Set()});
        collected.get(edge.to)[operation].add(edge.from);
      }
      for(const [table,groups] of collected)t22TableAccessCache.set(table,Object.freeze(Object.fromEntries(Object.entries(groups).map(([operation,methods])=>[operation,Object.freeze([...methods].sort())]))));
      t22TableAccessReady=true;
    }
    if(!t22TableAccessCache.has(id))t22TableAccessCache.set(id,Object.freeze({write:Object.freeze([]),read:Object.freeze([]),unknown:Object.freeze([])}));
    return t22TableAccessCache.get(id);
  }
  function t22ScopeTableAccess(id,scope) {
    const methods=new Set([scope.id,...Object.keys(scope.down)].filter(mid=>['symbol','data_operation'].includes(byID.get(mid)?.kind)));
    return Object.fromEntries(Object.entries(t22TableAccess(id)).map(([operation,ids])=>[operation,ids.filter(mid=>methods.has(mid))]));
  }
  function t22TableAccessBadge(id,scope) {
    const access=t22ScopeTableAccess(id,scope),read=access.read.length>0,write=access.write.length>0;
    const kind=read&&write?'read-write':write?'write':read?'read':'unknown',label=read&&write?'读写':write?'写':read?'读':'读写未判定';
    const note='仅按当前节点自身及其下游方法的原始 accesses.operation 单值标注；不由表绑定或反向展示箭头猜测读写。'+(access.unknown.length?' 含 '+access.unknown.length+' 个读写未判定方法，不计入读/写。':'');
    return '<span class="t22-table-access" data-t22-access="'+kind+'" title="'+escape(note)+'">'+label+(access.unknown.length&&(read||write)?' · 含未判定':'')+'</span>';
  }
  function t22TableMethods(scope) {
    const total=t22TableAccess(scope.id),finite=scope.depth&&scope.depth!=='all',allowed=new Set([scope.id,...scope.ids]);
    const access=finite?Object.fromEntries(Object.entries(total).map(([operation,ids])=>[operation,ids.filter(id=>allowed.has(id))])):total;
    return '<div class="t22-table-methods"><p class="t19-list-note">只列原始 accesses 直接访问方法，按 operation 单值分类、组内按方法去重；同一方法有独立读/写事实时可在两组各出现一次。读写未判定不计入读/写，展示箭头反向不改变这些事实。</p>'+[['write','写入它的方法'],['read','读取它的方法'],['unknown','读写未判定的方法']].filter(([operation])=>operation!=='unknown'||total.unknown.length).map(([operation,label])=>'<section data-t22-table-methods="'+operation+'"><h3>'+label+' · '+access[operation].length+(finite?' / '+total[operation].length:'')+'</h3>'+t19List(access[operation],scope)+'</section>').join('')+'</div>';
  }
  function t19Relation(id,scope) {
    if(t17Graph.nodes[id]?.type==='test')return scope.coverage.direct.includes(id)?'直接覆盖':scope.coverage.indirect.includes(id)?'间接覆盖 · 静态可达，不代表验证了它':'';
    if(t17Graph.nodes[scope.id]?.type==='test'){
      const c=coverageScope(t17Graph,id);
      return c.direct.includes(scope.id)?'覆盖':c.indirect.includes(scope.id)?'间接覆盖 · 业务背景，不代表验证了它':'业务背景';
    }
    if(t17Graph.nodes[scope.id]?.type==='function'&&t17Graph.nodes[id]?.type==='function'){const labels=[];for(const [name,graph] of [['调用依赖',t20dRelations(scope.id).scope],['数据流向',t21Relations(scope.id).scope]])for(const [d,label] of [['up','上游'],['down','下游']])if(graph[d][id]!=null)labels.push(name+' · '+label+(graph[d][id]===1?'直接':'可达 '+graph[d][id]+' 步'));return labels.join('；');}
    const rel=[];
    for(const [d,label] of [['up','上游'],['down','下游']])if(scope[d][id]!=null)rel.push(label+(scope[d][id]===1?'直接':'可达 '+scope[d][id]+' 步'));
    return rel.join(' · ');
  }
  function t19List(ids,scope) {
    return ids.length?'<p class="t19-list-note">按节点去重；业务上下游与测试覆盖分别标注。静态分析下的间接覆盖只说明「测试走得到这里」，不代表验证了它。</p>'+ids.map(id=>'<div class="t17-related-row" data-t19-related="'+escape(id)+'"><button type="button" data-t17-select="'+escape(id)+'">'+escape(t17Label(id))+'</button>'+(t17Graph.nodes[id]?.type==='table'?t22TableAccessBadge(id,scope):'')+'<span class="t19-relation">'+escape(t19Relation(id,scope))+'</span><a href="'+escape(t17Route(id))+'" data-t17-open="'+escape(id)+'">打开 ↗</a></div>').join(''):'<p class="muted" data-t19-empty>无</p>';
  }
  function t19IndexDiagnostics(ids,scope) {
    const allowed=new Set([scope.id,...scope.ids]);
    return t84DiagnosticRows(ids).map(({i,d,indices})=>{
      const related=[...new Set(indices.flatMap(j=>diagnosticNodes.get(j)||[]))].filter(id=>allowed.has(id));
      return '<article class="row diagnostic-row" data-diagnostic-index="'+escape(i)+'"><div class="row-body">'+t59DiagnosticHTML(d,related)+(related.length?'<div class="diagnostic-related"><span class="muted">关联位置（当前范围）：</span>'+related.map(id=>nodeLink(id)).join('<span class="muted"> / </span>')+'</div>':'')+'</div></article>';
    }).join('');
  }
  function t26FeatureDescription(id) {
    const fn=functions[id];if(!fn?.featureLevel)return '<p class="muted">无</p>';
    const link=e=>{const label=String(e.file||'').split('/').pop()+':'+e.startLine+(e.endLine!==e.startLine?'–'+e.endLine:'');
      if(e.type==='code')return evidenceButton(e,label).replace(' L'+escape(e.startLine)+(e.endLine&&e.endLine!==e.startLine?'–'+escape(e.endLine):'')+'</button>','</button>');
      if(e.type==='material')return '<a href="'+escape(route('material',e.file)+'?line='+e.startLine+'&end='+e.endLine)+'" title="'+escape(e.file)+'">'+escape(label)+'</a>';
      return escape(label);};
    return '<p class="notice" data-feature-status="'+escape(fn.status)+'">'+(fn.status==='verified'?'AI 撰写 · 与代码一致':'AI 撰写 · 待更新')+'</p>'+(fn.status==='pending'&&typeof t52Send==='function'?'<button type="button" data-yuanwei-update-pending>更新待更新功能（调用模型）</button>':'')+'<p>'+escape(kitFeatureText(fn.summary))+'</p>'+(fn.reasons?.length?'<ul class="feature-reasons">'+fn.reasons.map(reason=>'<li>'+escape(kitFeatureText(reason))+'</li>').join('')+'</ul>':'')+'<ol class="feature-statements">'+(fn.statements||[]).map(statement=>'<li><p>'+escape(kitFeatureText(statement.text))+'</p><p class="small">'+(statement.evidence||[]).map(link).join(' · ')+'</p></li>').join('')+'</ol>';
  }
  function t19FillFold(el) {
    if(!el.open||el.dataset.initialized)return;el.dataset.initialized='true';
    const scope=t19Scope(),name=el.dataset.t17Fold,body=$('[data-t17-lazy]',el);
    body.dataset.scopeId=scope.id;
    if(name==='description'){body.innerHTML=t26FeatureDescription(scope.id);
    } else if(name==='method'&&t17Graph.nodes[scope.id]?.type==='table'){body.innerHTML=t22TableMethods(scope);
    } else if(name==='dependencies'&&typeof t20dFillDependencies==='function'){
      if(scope.depth&&scope.depth!=='all'&&typeof kitDepthDependencies==='function')kitDepthDependencies(scope,body);else t21FillDependencies(scope,body);
    } else if(name==='document'){
      const keys=t19SelectedSections(scope);
      body.innerHTML=keys.length?keys.map(key=>{const section=docByKey.get(key),text=workbench.sectionText?.[key]??section.body??'';return '<article class="t19-document" data-t19-related="'+escape('section:'+key)+'"><h3>'+escape(section.title)+'</h3><p class="small muted">'+escape(section.file)+':'+section.startLine+' '+docBadge(section.status)+'</p><pre class="doc-body">'+escape(text)+'</pre></article>';}).join(''):'<p class="muted" data-t19-empty>无</p>';
    } else if(name==='changes'){
      const changes=t19Changes(scope),allowed=new Set([scope.id,...scope.ids]);
      body.innerHTML=changes.length?changes.map(x=>'<article class="t19-change"><strong>'+escape(x.group+' · '+x.change.kind)+'</strong><p class="small">'+escape(t17Label(x.target))+'</p><pre>'+escape(JSON.stringify(t19Trim(x.change,new Set([...allowed,...x.detailIds])),null,2))+'</pre></article>').join(''):'<p class="muted" data-t19-empty>无</p>';
    } else if(name==='diagnostics'){
      const ids=t19Diagnostics(scope),indexIds=ids.filter(x=>typeof x==='number'||typeof x==='string'),docIds=ids.filter(x=>x!==null&&typeof x==='object');body.innerHTML=ids.length?(indexIds.length?t19IndexDiagnostics(indexIds,scope):'')+(docIds.length?'<ul>'+docIds.map(docDiagnostic).join('')+'</ul>':''):'<p class="muted" data-t19-empty>无</p>';
    } else if(name==='evidence'){
      const n=byID.get(scope.id)||t17Graph.nodes[scope.id];
      body.innerHTML='<pre class="t19-raw">'+escape(JSON.stringify(n,null,2))+'</pre>';
      if(n.type==='section'&&n.sectionKey){const section=docByKey.get(n.sectionKey);if(section)body.innerHTML+='<pre class="doc-body">'+escape(workbench.sectionText?.[n.sectionKey]??section.body??'')+'</pre>';}
    } else body.innerHTML=t19List(scope.byType[name]||[],scope);
  }
  function t19RefreshScope() {
    const scope=t19Scope(),s=t17State(t17Current),n=t17Graph.nodes[scope.id];
    $('#t19-stats').innerHTML=t17Stats(scope.id);
    const area=$('#t19-scoped');area.dataset.scopeId=scope.id;area.dataset.subject=t17Current;area.dataset.previous=s.previous??'';
    const types=['function','section','entry','task','method','table','config','test'];
    const count=Object.fromEntries(types.map(t=>[t,scope.byType[t].length]));
    if(n.type==='table')count.method=new Set(Object.values(t22TableAccess(scope.id)).flat()).size;
    const diagnostics=t19Diagnostics(scope),changes=t19Changes(scope);
    const fold=(name,label,c,type=name)=>t17FoldHTML(name,label,c).replace('<details ','<details data-t19-type="'+type+'" data-count="'+c+'" ');
    const chipColor={function:'color-mix(in srgb, var(--tq-doc) 10%, transparent)',section:'color-mix(in srgb, var(--tq-doc) 10%, transparent)',entry:'color-mix(in srgb, var(--tq-entry) 10%, transparent)',task:'color-mix(in srgb, var(--tq-entry) 10%, transparent)',method:'color-mix(in srgb, var(--tq-code) 16%, transparent)',table:'color-mix(in srgb, var(--tq-data) 15%, transparent)',config:'color-mix(in srgb, var(--tq-config) 10%, transparent)',test:'color-mix(in srgb, var(--tq-test) 13%, transparent)'};
    area.innerHTML='<div class="t23-detail-cards"><section class="t23-associations"><h2><code>'+escape(n.label)+'</code> 的关联</h2><div class="t17-cards" aria-label="当前查看节点的关联数量">'+types.filter(t=>count[t]>0).map(t=>'<button type="button" style="--chip-bg:'+chipColor[t]+'" data-t17-card="'+(t==='section'?'document':t)+'" data-t19-type="'+t+'" data-count="'+count[t]+'"><strong>'+count[t]+'</strong><span>'+t17Names[t]+'</span></button>').join('')+(diagnostics.length?'<button type="button" style="--chip-bg:#f0f0ec" data-t17-card="diagnostics" data-count="'+diagnostics.length+'"><strong>'+diagnostics.length+'</strong><span>诊断</span></button>':'')+'</div><div class="t23-card-actions"><button type="button" data-t19-return'+(scope.id===t17Current?' disabled':'')+'>回到此页主体</button><button type="button" data-t17-center="'+escape(scope.id)+'"'+(scope.id===t17Current?' disabled':'')+'>以它为中心 ↗</button></div></section></div><details class="t17-fold"><summary>线路图显示选项与说明</summary><div class="t17-fold-body"><div id="t22-map-controls" class="t22-map-controls" data-t20-control></div><p id="t19-map-note" class="t17-map-note"></p></div></details>'+fold('document','关联文档章节',count.section,'section')+types.filter(t=>t!=='section').map(t=>fold(t,t17Names[t]+'清单',count[t])).join('')+(n.type==='function'&&typeof t20dCount==='function'?fold('dependencies','功能依赖 · 调用 '+t20dCount(scope.id)+' / 数据流向 '+((t21Data().incoming[scope.id]||[]).length+(t21Data().outgoing[scope.id]||[]).length),'分列'):'')+(n.type==='table'?t21TableSection(scope.id):'')+fold('changes','变化明细',changes.length)+fold('diagnostics','关联诊断',diagnostics.length)+fold('evidence','当前节点 / 证据',1);
    $$('[data-t17-fold]',area).forEach(el=>{el.addEventListener('toggle',()=>t17RememberFold(el));t17FillFold(el);});
    const note=$('#t19-map-note'),v=t17Graph.views[scope.id];
    note.textContent=[(v?.missing||[]).join('；'),typeof t20Note==='function'?t20Note():''].filter(Boolean).join(' · ');note.title=note.textContent;
    $$('[data-t17-filter]',main).forEach(b=>b.classList.toggle('active',b.dataset.t17Filter===s.filter));
  }
  function t19Return() {
    if(!t17Current)return;t17LastStationClick=null;const s=t17State(t17Current);s.filter=null;if(typeof t20Reset==='function')t20Reset(t17Current);t17Choose(t17Current,false);s.scroll=null;t17Paint(true);
  }
  document.addEventListener('click',event=>{
    if(event.target.closest('[data-t19-return]')){event.preventDefault();t19Return();return;}
    const canvas=event.target.closest('#t17-map-scroll');
    if(canvas&&!event.target.closest('[data-t17-node],[data-t17-expand],.t19-column-heads,[data-t20-control],.t20-layer-heads'))t19Return();
  });
  document.addEventListener('keydown',event=>{
    if(event.key==='Escape'&&t17Current&&!$('#t17-dialog')?.open&&$('#source-panel').hidden&&!event.target.closest('input,textarea,[contenteditable="true"]')){event.preventDefault();t19Return();}
  });
'''
