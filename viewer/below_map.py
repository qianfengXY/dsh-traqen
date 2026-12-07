"""T33 below-map adapter. Only consumes existing selection/depth/fact models.

Kit assets remain byte-identical. DOM annotations expose audit identity, not style.
"""

if __package__:
    from .edge_provenance import EDGE_PROVENANCE_JS
else:
    from edge_provenance import EDGE_PROVENANCE_JS

BELOW_MAP_JS = EDGE_PROVENANCE_JS + r'''
  const t33ListState={tab:'all',filter:'',direction:'all',sort:'depth',selected:null};
  const t33PathCache=new Map();
  let t33Snapshot=null;
  function t33Short(id){
    const raw=byID.get(id),node=t17Graph.nodes[id],type=node?.type;
    if(type==='method'||type==='test'){
      const name=raw?.owner||raw?.className||id.replace(/^(java|test|dataop):/,'').split('#')[0];
      return name.split('.').at(-1)+'#'+(raw?.methodName||raw?.name||id.split('#')[1]?.split('(')[0]||node.label);
    }
    if(type==='function')return kitDetailFunctionPath(id).split(' › ').at(-1);
    return node?.label||raw?.name||id;
  }
  function t33Sub(id){
    const raw=byID.get(id),type=t17Graph.nodes[id]?.type;
    if(type==='method'||type==='test')return [raw?.dataOperation?'数据操作':null,raw?.dataOperation&&raw.declared===false?'框架自带':null,(raw?.owner||raw?.className||id.replace(/^(java|test|dataop):/,'').split('#')[0]).split('.').slice(0,-1).join('.')].filter(Boolean).join(' · ');
    if(type==='function')return kitDetailFunctionPath(id).split(' › ').slice(0,-1).join(' › ');
    return '';
  }
  function t33Evidence(edge){return edge?.evidence||(edge?.evidences||[])[0]||null;}
  function t33TestTargets(test,selected){
    const {aliases}=t32DisplayModel(t17Graph),center=aliases.get(selected)||selected;
    const targets=[...new Set((index.edges||[]).filter(e=>e.kind==='exercises'&&e.from===test&&!e.mocked).map(e=>e.to))];
    const rank=id=>{
      if((aliases.get(id)||id)===center)return 0;
      const file=kitDetailEvidence(byID.get(id))?.file||'';
      return (source.scanRoots||[]).some(root=>file.startsWith(root.replace(/\/+$/,'')+'/'))?1:2;
    };
    // Sort the existing raw targets only: certain implementation aliases count
    // as the selected display node; sourceRoots-only utilities remain last.
    // Stable ties retain index order, membership and the original "等 N 个".
    return targets.sort((a,b)=>rank(a)-rank(b));
  }
  function t33Paths(id){
    const {aliases}=t32DisplayModel(t17Graph),center=aliases.get(id);
    if(t33PathCache.has(center))return t33PathCache.get(center);
    const result={up:new Map(),down:new Map()},adj={up:new Map(),down:new Map()};
    for(const e of t31DrawingEdges(t17Graph)){
      if(!t28BusinessEdge(t17Graph.nodes,e)||e.kind==='function_depends_on')continue;
      const a=aliases.get(e.from),b=aliases.get(e.to);if(a===b)continue;
      for(const [d,from,to] of [['up',b,a],['down',a,b]]){if(!adj[d].has(from))adj[d].set(from,[]);adj[d].get(from).push([to,e]);}
    }
    if(t17Graph.nodes[id]?.type!=='test')for(const d of ['up','down']){
      const queue=[center],seen=new Set(queue);
      for(let i=0;i<queue.length;i++)for(const [other,edge] of adj[d].get(queue[i])||[]){
        if(seen.has(other))continue;seen.add(other);queue.push(other);
        result[d].set(other,{distance:(result[d].get(queue[i])?.distance||0)+1,edge});
      }
    }
    t33PathCache.set(center,result);return result;
  }
  function t33Rows(id,depth=t31Depth,model=kitModel){
    const limited=t31LimitScope(t17Graph,id,depth,kitFullScope(id));
    // T48d: business depth never substitutes another test-coverage rule.
    const scope=t32DisplayScope(t17Graph,typeof t48cScope==='function'?t48cScope(t17Graph,id,id,limited):limited);
    const {aliases,members}=t32DisplayModel(t17Graph),paths=t33Paths(id);
    const methods=new Set(t32MemberIds(t17Graph,[id,...Object.keys(scope.down)]).filter(x=>t17Graph.nodes[x]?.type==='method'));
    const shown=new Set((model?.nodes||[]).flatMap(n=>[n.id,...(n.members||[])]));
    // Test subjects retain validation background in the map's legacy scope,
    // but background is not business upstream/downstream and must not inflate
    // list tabs above their statistics. Keep scoped tests (not full coverage,
    // which is deliberately retained unchanged even at finite depth).
    const related=new Set([...Object.keys(scope.up),...Object.keys(scope.down),...scope.ids.filter(x=>t17Graph.nodes[x]?.type==='test')]);
    const rows=scope.ids.filter(x=>related.has(x)&&t17Graph.nodes[x]?.type!=='section').map(other=>{
      const type=t17Graph.nodes[other].type,up=Object.hasOwn(scope.up,other),down=Object.hasOwn(scope.down,other);
      const dir=type==='test'?'cover':up&&down?'both':up?'up':down?'down':'other';
      const candidates=['up','down'].filter(d=>Object.hasOwn(scope[d],other)).map(d=>paths[d].get(other)).filter(Boolean).sort((a,b)=>a.distance-b.distance);
      const path=candidates[0],distances=['up','down'].map(d=>scope[d][other]).filter(Number.isFinite);
      const distance=path?.distance??(distances.length?Math.min(...distances):null);
      const coverage=type==='test'?(scope.coverage.direct.includes(other)?'direct':'indirect'):null;
      const targets=type==='test'?t33TestTargets(other,id):[];
      const accesses=type==='table'?(index.edges||[]).filter(e=>e.kind==='accesses'&&e.to===other&&methods.has(e.from)):[];
      const operations=['read','write','unknown'].filter(op=>accesses.some(e=>(e.operation||'unknown')===op));
      // A relation location belongs to the LAST real edge of the shortest
      // reduced path, not the definition of the related method. Feature edges
      // without source evidence stay blank. Test locations are test declarations.
      let sourceEdge=path?.edge,location=type==='test'?kitDetailEvidence(byID.get(other)):t33Evidence(sourceEdge);
      if(!path&&type!=='function'&&type!=='test'){
        const fallback=routePath(t17Graph,id,other);sourceEdge=t17Graph.edges[fallback.edges.at(-1)];location=t33Evidence(sourceEdge);
      }
      if(type==='table'&&!location){sourceEdge??=accesses[0];location=t33Evidence(accesses[0]);}
      const provenance=t46dEdgeProvenance(sourceEdge);
      if(!location&&provenance.ai)location=provenance.evidences[0];
      return {id:other,type,dir,distance,operations,coverage,targets,provenance,sourceLabel:provenance.label,location:location?.file?location:null,
        label:t33Short(other),sub:t33Sub(other),merged:(members.get(aliases.get(other))||[]).length>1,
        visible:shown.has(other)||(members.get(other)||[]).some(x=>shown.has(x))};
    });
    return {scope,allRows:rows};
  }
  function t33Tabs(rows,scope){
    const tabs=[{key:'all',label:'全部',count:rows.length}];
    for(const type of kitTypes.filter(t=>t!=='section')){
      const items=rows.filter(r=>r.type===type);if(!items.length)continue;
      const tab={key:type,label:t17Names[type],lane:kitLane[type],count:items.length};
      if(type==='test')tab.countText='直接 '+items.filter(r=>r.coverage==='direct').length+' · 间接 '+items.filter(r=>r.coverage==='indirect').length;
      tabs.push(tab);
    }
    return tabs;
  }
  function t33Filtered(rows,state){
    const query=state.filter.trim().toLocaleLowerCase();
    return rows.filter(r=>(state.tab==='all'||r.type===state.tab)&&(!query||(r.label+' '+r.sub).toLocaleLowerCase().includes(query))&&
      (state.tab==='test'||state.direction==='all'||r.dir===state.direction||r.dir==='both'))
      .sort((a,b)=>state.sort==='name'?a.label.localeCompare(b.label)||a.id.localeCompare(b.id):
        (({up:0,both:0,down:1,cover:2,other:3}[a.dir])-({up:0,both:0,down:1,cover:2,other:3}[b.dir]))||
        (a.distance??Infinity)-(b.distance??Infinity)||a.label.localeCompare(b.label)||a.id.localeCompare(b.id));
  }
  function t33LocCell(ev){
    if(!ev?.file)return {label:''};
    return {type:'link',label:ev.file.split('/').at(-1)+':'+ev.startLine,onClick:()=>{
      if(!kitOpenSource(ev))t17Dialog('关系位置','<p>'+escape(kitDetailLoc(ev))+'；配置文件只显示定义位置，不显示值。</p>');
    }};
  }
  function t33DirectionCell(row){return ['up','down'].includes(row.dir)?{type:'dir',dir:row.dir}:{label:row.dir==='both'?'上游 / 下游':row.dir==='cover'?'覆盖':'验证背景'};}
  function t33MetricCell(row){
    if(row.type==='test')return {type:'tag',label:row.coverage==='direct'?'直接':'间接'};
    if(row.type==='table'){
      const operation=row.operations.find(op=>op==='read'||op==='write');
      return operation?{type:'tag',variant:operation,label:operation==='read'?'读':'写'}:{label:'读写未判定'};
    }
    return {label:row.distance==null?'业务背景':row.distance+' 层'};
  }
  function t33Choose(id){
    const s=t17State(t17Current),ui=t20State(t17Current),type=t17Graph.nodes[id]?.type;
    ui.collapsed.delete(kitLane[type]);if(type==='test')s.tests=true;
    // t17Choose inserts the selected node before the 150-candidate cap, and
    // layout's focus column ensures a capped code layer can be revealed.
    t17Choose(id,false);
    const display=kitModel?.aliases[id]||id;
    if(!kitModel?.positions[display]){kitDepthState(ui).levels=Number.MAX_SAFE_INTEGER;t20Paint(false,true);}
    kitFocus(kitModel?.positions[display],$('#t17-map-scroll'));
  }
  function t33MockedRows(id){
    const {aliases}=t32DisplayModel(t17Graph),alias=x=>aliases.get(x)||x,subject=alias(id);
    // The route graph intentionally excludes mock edges. Disclose raw indexed
    // facts without adding them back to routes, scope, counts or coverage.
    const edges=typeof payload!=='undefined'&&Array.isArray(payload.index?.edges)?payload.index.edges:(t17Graph.edges||[]);
    return edges.filter(e=>e.kind==='exercises'&&(e.flags?.mocked===true||e.mocked===true)&&(alias(e.from)===subject||alias(e.to)===subject))
      .map(e=>({from:e.from,to:e.to,label:'mock，不算覆盖',sourceLabel:'代码解析',location:t33Evidence(e),
        locations:[...new Map([e.evidence,...(e.evidences||[])].filter(Boolean).map(ev=>[[ev.file,ev.startLine,ev.endLine].join('\u0000'),ev])).values()]}));
  }
  function t33HelperRows(id,subjectId=t17Current){
    const policy=t46gCoverageContext(t17Graph,subjectId);if(policy.testSubject)return [];
    const selectedTest=t17Graph.nodes[id]?.type==='test',selectedSubject=policy.alias(id)===policy.alias(subjectId);
    const edges=typeof payload!=='undefined'&&Array.isArray(payload.index?.edges)?payload.index.edges:(t17Graph.edges||[]);
    return edges.filter(e=>policy.helper(e)&&(selectedTest?e.from===id:policy.tests.has(e.from)&&(selectedSubject||policy.alias(e.to)===policy.alias(id))))
      .map(e=>({from:e.from,to:e.to,label:'测试辅助调用',sourceLabel:'代码解析',location:t33Evidence(e),
        locations:[...new Map([e.evidence,...(e.evidences||[])].filter(Boolean).map(ev=>[[ev.file,ev.startLine,ev.endLine??ev.startLine].join('\u0000'),ev])).values()]}));
  }
  function t33RenderList(){
    const target=$('#kit-list');if(!target||!t17Current)return;
    const selected=t17State(t17Current).selected,state=t33ListState;
    if(state.selected!==selected){state.selected=selected;state.filter='';}
    const {scope,allRows}=t33Rows(selected),tabs=t33Tabs(allRows,scope);
    if(!tabs.some(t=>t.key===state.tab))state.tab='all';
    const rows=t33Filtered(allRows,state),type=state.tab;
    const columns=type==='all'?[['name','名称'],['type','类型'],['direction','方向'],['metric','相隔'],['shown','在图上']]:
      type==='test'?[['name','名称'],['metric','直接 / 间接'],['targets','验证的方法'],['location','位置'],['shown','在图上']]:
      [['name','名称'],['direction','方向'],['metric',type==='table'?'读 / 写':'相隔'],['location','关系位置'],['shown','在图上']];
    columns.splice(columns.length-1,0,['provenance','关系来源']);
    const hidden=rows.filter(r=>!r.visible).length,up=rows.filter(r=>['up','both'].includes(r.dir)).length,down=rows.filter(r=>['down','both'].includes(r.dir)).length;
    const direct=rows.filter(r=>r.coverage==='direct').length,indirect=rows.filter(r=>r.coverage==='indirect').length;
    const missing=kitTypes.filter(t=>t!=='section'&&!tabs.some(tab=>tab.key===t)).map(t=>t17Names[t]);
    const m={title:'关联清单',sub:t33Short(selected)+' · '+(t31Depth==='all'?'全部层数':t31Depth+' 层以内'),tabs,activeTab:type,
      tabsNote:missing.length?missing.join('、')+'为 0，不显示':'',onTab:key=>{state.tab=key;t33RenderList();},
      filter:{value:state.filter,onInput:value=>{state.filter=value;t33RenderList();}},
      ...(type==='test'?{}:{direction:{value:state.direction,label:'方向过滤',options:[{value:'all',label:'全部方向'},{value:'up',label:'只看上游'},{value:'down',label:'只看下游'}],onChange:value=>{state.direction=value;t33RenderList();}}}),
      sort:{value:state.sort,label:'清单排序',options:[{value:'depth',label:'按层数排序'},{value:'name',label:'按名称排序'}],onChange:value=>{state.sort=value;t33RenderList();}},
      columns:columns.map(([key,label])=>({key,label})),rows:rows.map(row=>({selected:row.id===selected,onClick:()=>t33Choose(row.id),cells:{
        name:{label:row.label,sub:row.sub,...(row.merged?{tag:'+ 实现'}:{})},type:{label:row.type==='function'?kitFunctionTypeLabel(row.id):t17Names[row.type]},direction:t33DirectionCell(row),metric:t33MetricCell(row),
        targets:{label:row.targets.slice(0,2).map(t33Short).join('、')+(row.targets.length>2?' 等 '+row.targets.length+' 个':'')||'索引未记录'},location:t33LocCell(row.location),
        provenance:{type:'tag',label:row.sourceLabel},shown:{type:'tag',label:row.visible?'图上已显示':'未画出 · 点击展开',...(row.visible?{}:{variant:'off',onClick:()=>t33Choose(row.id)})}
      }})),foot:type==='test'?'共 '+rows.length+' 个测试 · 直接 '+direct+' · 间接 '+indirect+' · 其中 '+hidden+' 个未画出':
        '共 '+rows.length+' 个'+(type==='all'?'关联':t17Names[type])+' · 上游 '+up+' · 下游 '+down+' · 其中 '+hidden+' 个未画出　点一行：在图上选中它，侧栏显示内容'+
        (t17Graph.nodes[selected]?.type==='test'?'；验证背景不计业务上下游':'')};
    const focused=document.activeElement,wasFilter=focused===target.querySelector('input'),start=wasFilter?focused.selectionStart:null;
    TraqenKit.renderList(target,m);
    // The kit cell API accepts a single tag. Render the second operation with
    // the SAME kit renderer, then move that rendered tag into the metric cell.
    // No kit class is authored or restyled by the adapter.
    const metricIndex=columns.findIndex(([key])=>key==='metric');
    const trs=$$('tbody tr',target);trs.forEach((tr,i)=>{
      const row=rows[i];tr.dataset.t33Id=row.id;tr.title=t17Label(row.id)+' · '+row.provenance.title;tr.setAttribute('aria-label',row.label);
      if(row.type==='table'&&row.operations.includes('read')&&row.operations.includes('write')){
        const scratch=document.createElement('div');
        TraqenKit.renderList(scratch,{tabs:[],columns:[{key:'op',label:''}],rows:[{cells:{op:{type:'tag',variant:'write',label:'写'}}}]});
        tr.children[metricIndex].append(' ',scratch.querySelector('tbody .tq-tag'));
      }
    });
    const input=$('input',target);input.dataset.t33Filter='';
    if(wasFilter){input.focus({preventScroll:true});if(start!=null)input.setSelectionRange(start,start);}
    $$('.tq-tab',target).forEach((el,i)=>el.dataset.t33Tab=tabs[i].key);
    const selects=$$('select',target);if(type!=='test')selects[0].dataset.t33Direction='';selects.at(-1).dataset.t33Sort='';
    const helperRows=t33HelperRows(selected);
    if(helperRows.length){
      const extra=document.createElement('div');extra.dataset.t46gHelpers='true';
      const references=helperRows.flatMap(row=>(row.locations.length?row.locations:[row.location]).map(location=>({...row,location})));
      TraqenKit.renderList(extra,{title:'测试辅助调用',sub:'测试自己调用的辅助方法，不代表覆盖当前节点；不计入上方统计或覆盖数字',tabs:[],columns:[{key:'relation',label:'测试 → 被调方法'},{key:'kind',label:'分类'},{key:'provenance',label:'关系来源'},{key:'location',label:'源码位置'}],
        rows:references.map(row=>({cells:{relation:{label:t33Short(row.from)+' → '+t33Short(row.to)},kind:{type:'tag',label:row.label},provenance:{type:'tag',label:row.sourceLabel},location:t33LocCell(row.location)}})),foot:'共 '+helperRows.length+' 条测试辅助调用 · '+references.length+' 处原始引用，不代表覆盖当前节点'});
      target.append(extra);
    }
    // Mock is an indexed code fact, but never part of coverage/statistics or a
    // reason to draw a test lane. Keep its separate related-list disclosure.
    const mockedRows=t33MockedRows(selected);
    if(mockedRows.length){
      const extra=document.createElement('div');extra.dataset.t46fMocked='true';
      const references=mockedRows.flatMap(row=>(row.locations.length?row.locations:[row.location]).map((location,reference)=>({...row,location,reference})));
      TraqenKit.renderList(extra,{title:'mock，不算覆盖',sub:'仅展示直接相关 mock 事实，不计入上方统计、覆盖或业务上下游；同一关系的不同源码引用分行列出，不重复计数',tabs:[],columns:[{key:'relation',label:'关系'},{key:'kind',label:'分类'},{key:'provenance',label:'关系来源'},{key:'location',label:'源码位置'}],
        rows:references.map(row=>({cells:{relation:{label:t33Short(row.from)+' → '+t33Short(row.to)+(row.locations.length>1?' · 同一 mock 第 '+(row.reference+1)+' 处':'')},kind:{type:'tag',label:row.label},provenance:{type:'tag',label:row.sourceLabel},location:t33LocCell(row.location)}})),foot:'共 '+mockedRows.length+' 条 mock · '+references.length+' 处原始引用，不算覆盖'});
      target.append(extra);
    }
    t33Snapshot={subject:t17Current,selected,depth:t31Depth,...state,tabs,rows,allRows,scope,mockedRows,helperRows};
  }
  function t33AlertDetail(name){
    const host=$('#kit-alert-details'),existing=$('[data-t33-detail="'+name+'"]',host);
    if(existing){existing.remove();return;}
    const scope=t19Scope(),count=name==='diagnostics'?t19Diagnostics(scope).length:t19Changes(scope).length;
    const section=document.createElement('section');section.dataset.t33Detail=name;section.dataset.t33AlertDetail=name;
    section.innerHTML=t17FoldHTML(name,name==='diagnostics'?'关联诊断':'变化明细',count);
    const fold=$('details',section);fold.open=true;t19FillFold(fold);
    fold.addEventListener('toggle',()=>{if(!fold.open)section.remove();});host.append(section);
  }
  function t33DiagnosticSummary(record){
    if(typeof t59DiagnosticExplanation==='function')return t59DiagnosticExplanation(record);
    const code=record?.code||'',summaries={
      INTERFACE_IMPLEMENTATION_MISSING:'未解析到源码实现。',
      INTERFACE_IMPLEMENTATION_INCOMPLETE:'源码实现解析不完整，请复核关联范围。',
      CALL_UNRESOLVED:'部分方法调用未能解析，下游可能还有未显示的关系。',
      TEST_CALL_UNRESOLVED:'部分测试调用未能解析，请复核直接验证的方法。',
      JAVA_PARSE_ERROR:'部分源码无法解析，相关内容尚未提取。',
      SOURCE_TYPE_COLLISION:'源码类型声明存在冲突，请复核关联身份。',
      SYMBOL_ID_COLLISION:'源码方法标识存在冲突，请复核关联身份。'
    };
    return summaries[code]||(/^CONFIG_/.test(code)?'配置关联尚有未解析或未支持的情况，请复核声明依据。':
      /^TEST_/.test(code)?'测试关联尚有未解析或未支持的情况，请复核验证依据。':
      '存在需复核的静态关联，请展开查看依据。');
  }
  function t33RenderAlerts(){
    const target=$('#kit-alerts');if(!target)return;const scope=t19Scope(),items=[];
    for(const [name,label,itemsOf] of [['diagnostics','关联诊断',t19Diagnostics],['changes','变化明细',t19Changes]]){
      const records=itemsOf(scope);if(!records.length)continue;
      let text;
      if(name==='diagnostics'){
        const first=records[0],record=typeof first==='object'?first:diagnostics[first];
        text=t33DiagnosticSummary(record);
      }else text=records.some(record=>record.group==='代码变化')?'关联代码发生变化；展开查看前后版本。':'分析器范围发生变化；展开查看前后版本。';
      items.push({label:label+' '+records.length+' 条',text:String(text).slice(0,110),onClick:()=>t33AlertDetail(name)});
    }
    TraqenKit.renderAlert(target,{items});target.hidden=!items.length;$('#kit-alert-region').hidden=!items.length;
    $$('b,a',target).forEach(element=>{const label=document.createElement('span');label.className='t80-nowrap';label.textContent=element.textContent;element.replaceChildren(label);});
    $$('a',target).forEach((a,i)=>a.dataset.t33Alert=items[i].label.startsWith('关联诊断')?'diagnostics':'changes');
  }
  let t33HelpDialog=null;
  // Shell lifecycle hook: call before leaving a page or entering a new subject.
  // Only this help is owned here; source/about/location dialogs are untouched.
  function t33CloseHelp(){
    const dialog=t33HelpDialog;if(!dialog)return;t33HelpDialog=null;
    if(dialog.open)dialog.close();dialog.remove();
  }
  function t33Help(){
    if(t33HelpDialog?.isConnected&&t33HelpDialog.open){t33CloseHelp();return;}
    t33CloseHelp();$('#t17-dialog')?.remove();
    const dialog=document.createElement('dialog');dialog.id='t17-dialog';dialog.className='t17-dialog';
    // show() has no modal top layer; position only this legacy dialog, not kit.
    Object.assign(dialog.style,{position:'fixed',inset:'0',margin:'auto',zIndex:'100'});
    dialog.setAttribute('aria-labelledby','t33-help-title');
    const missing=(t17Graph.views[t17Current]?.missing||[]).join('；');
    dialog.innerHTML='<button type="button" data-t17-close>关闭 ×</button><h2 id="t33-help-title">线路图显示选项与说明</h2><div data-t33-help-detail><p>'+escape(missing)+'</p><p>单击选中 · 双击以它为中心；点空白或 Esc 回到本页主体。关联清单与统计跟随当前选中节点及关联层数；接口与确定实现合并为一个节点。泳道标题可收起与展开，「还有 N 层」展开后续代码层。</p><p>实线 = 代码解析，每条都能在源码行核对。虚线 = AI 生成的关系，颜色表示方向（上游蓝、下游橙；无方向时为灰色）。开关按「与」组合：一条线所属的每个开关都勾着才画。业务链上的 AI 线同时属于方向与「AI 生成」；取消上游或下游会隐藏该方向的实线和 AI 虚线，取消「AI 生成」会隐藏所有 AI 线；无方向的灰色 AI 线只属于「AI 生成」。点线 = 代码无法确定具体实现；这类代码线仍跟随上游 / 下游，不受「AI 生成」勾选影响。</p><p>?N 未确定调用：业务节点右下角出现 ?N，表示有 N 处 unknown（未知）调用无法确定目标，可能漏画了线；只有未知类计数，库 / 包装 / 生成 / 框架等类别仍在详情中展示。不一定是代码错误：静态分析可能缺少依赖实现或运行时信息，但没有证据时也不能断言来自依赖库。悬停看说明与调用位置；点击 ?N 直接打开该节点的「未能解析的调用」，再点源码位置查看原始代码。测试节点不显示此业务标记，测试方法内部未解析调用仍可在详情查看。</p><p>图例前的勾选框可以隐藏 / 显示对应类型的线，只影响显示，不影响统计与清单。关联清单的关系来源标注对应关系位置的末段边。</p><p>测试不在业务流上，独立按直接覆盖与间接覆盖计数；测试不算业务直接邻居，测试泳道默认收起，可按需展开。深紫色线 = 测试直接调用当前节点；浅紫色线 = 测试经由调用链间接走到当前节点。两者都是代码解析，都是同粗实线；虚线只代表 AI 生成，代码不确定关系使用点线。只有指向本页业务链上已画节点的真实间接覆盖才画浅紫线；测试自己调用的造数、断言等辅助方法默认不画线和专属节点，在独立「测试辅助调用」清单列出原始调用位置，不代表覆盖当前节点。测试主体页保持原有显示；mock 默认不画，仅在关联清单标「mock，不算覆盖」。展开时显示覆盖测试与符合本页覆盖规则的方法，覆盖线方向为测试 → 方法。间接覆盖只说明「测试走得到这里」，不代表验证了它。间接覆盖不经过框架公共方法（异常、返回值、JSON、集合等工具），以免只调用了这些工具的测试被算进来。查看测试时，其直接验证方法的业务下游仅作背景，不标为下游。</p><p>数据操作是仓储或模型对表的一次读写落点，计入方法与关联层数；「框架自带」表示由框架提供，项目里没有实现源码，可看调用处。只显示源码确实存在的 SQL，运行时生成的 SQL 不拼造。</p><p>写入、读取依原始 accesses.operation 判断；方法到表的箭头保持原始业务方向，业务线右出左进。AI 生成仅表示已有功能树归类的关系，不把歧义、未知或模拟的代码关系标为 AI；mock 仅在清单中披露，不算覆盖。普通候选最多 150 个，主体直接邻居、显式展开的测试与覆盖目标不受此上限；统计始终基于完整索引。图下清单可展开未画出的节点，源码查看位置在详情侧栏。</p></div>';
    dialog.addEventListener('close',()=>{if(t33HelpDialog===dialog)t33HelpDialog=null;dialog.remove();});
    dialog.addEventListener('cancel',event=>{event.preventDefault();t33CloseHelp();});
    document.body.append(dialog);t33HelpDialog=dialog;
    // Non-modal keeps the original ? reachable for a real second click.
    dialog.show();
  }
  document.addEventListener('click',event=>{
    if(!t33HelpDialog?.open||t33HelpDialog.contains(event.target)||event.target.closest('.tq-help,[data-t33-help]'))return;
    t33CloseHelp();
  },true);
  document.addEventListener('keydown',event=>{
    if(event.key!=='Escape'||!t33HelpDialog?.open)return;
    // Closing help must not also trigger the map's Escape-to-subject handler.
    event.preventDefault();event.stopImmediatePropagation();t33CloseHelp();
  },true);
  globalThis.__t33Inspect=()=>t33Snapshot;
  globalThis.__t33InspectFor=(id,depth='all')=>{const {scope,allRows}=t33Rows(id,depth,null);return {selected:id,depth,allRows,rows:allRows,tabs:t33Tabs(allRows,scope),scope};};
'''
