"""T32 selected-subject content adapter; consumes embedded data only.

Append CONTENT_DETAIL_JS inside the existing viewer closure, then call
kitRenderDetail(aside, reset) from the shell's sidebar handler. No kit assets,
source files, graph relations, or authored knowledge are modified here.
"""

if __package__:
    from .config_environments import CONFIG_ENVIRONMENTS_JS
    from .diagnostic_explanations import DIAGNOSTIC_EXPLANATIONS_JS
else:
    from config_environments import CONFIG_ENVIRONMENTS_JS
    from diagnostic_explanations import DIAGNOSTIC_EXPLANATIONS_JS

CONTENT_DETAIL_JS = CONFIG_ENVIRONMENTS_JS + DIAGNOSTIC_EXPLANATIONS_JS + r'''
  const kitDetailLexCache=new Map();
  // Original files are immutable repository text, never generated descriptions.
  const kitOriginalFiles={...sources,...(payload.featureMaterials||{})};
  const kitProvenance=payload.provenance||{materials:{},features:{},apis:{}};
  const kitCheckExpanded=new Set();
  function kitDetailCheck(key,result){
    if(!result)return {state:'na'};
    return {state:result.state,count:result.count,...(result.state==='diff'?{onClick:()=>{
      if(kitCheckExpanded.has(key))kitCheckExpanded.delete(key);else kitCheckExpanded.add(key);
      kitRenderDetail($('.tq-detail',main),false);
    }}:{})};
  }
  function kitMaterialNote(file){
    const check=kitProvenance.materials[file];
    return '仓库文件'+(check?' · '+(check.state==='ok'?'与代码一致':check.state==='diff'?check.count+' 处不符':'无法核对'):'');
  }
  function kitDetailProvenanceAt(ev){
    return {kind:'parsed',...(ev?.file?{onClick:()=>kitOpenSource(ev)}:{})};
  }
  function kitDetailSectionOrigin(section,ev){
    section.source=kitDetailProvenanceAt(ev);section.sourceEvidence=ev||null;
    if(ev?.file){section.loc=ev.file.split('/').at(-1)+':'+ev.startLine+'–'+(ev.endLine||ev.startLine);section.locTitle=kitDetailLoc(ev);section.onLoc=()=>kitOpenSource(ev);}
    return section;
  }
  // Persist only explicit tab choices. Document-only subjects always select
  // node content without overwriting the preference; position links are temporary.
  const kitDetailViewKey='traqen.detailView';
  function kitDetailViewRead(){try{return globalThis.TraqenPrefs.storage.getItem(kitDetailViewKey)==='source'?'source':'node';}catch(_){return 'node';}}
  let kitDetailView=kitDetailViewRead(),kitDetailSelection=null,kitDetailSource=null,kitDetailSourceEmpty=null,kitDetailSourceMode='follow';
  function kitDetailSetView(view){kitDetailView=view==='source'?'source':'node';try{globalThis.TraqenPrefs.storage.setItem(kitDetailViewKey,kitDetailView);}catch(_){}}
  function kitDetailIsConfig(file){return /\.(?:ya?ml|properties)$/i.test(file||'');}
  let kitSourceTreeBuildCount=0,kitDetailContainer=null,kitDetailContainerBuildCount=0;
  let kitSourceLastTree=null,kitSourceTreeRenderCount=0,kitSourceLastRenderMs=0,kitSourceMaxRenderMs=0;
  const kitSourceRenderContainers=new Set(),kitSourceRenderNodes=new Set();
  function kitBuildSourceTree(){
    kitSourceTreeBuildCount++;
    const files=Object.keys(kitOriginalFiles).filter(file=>typeof kitOriginalFiles[file]==='string').sort((a,b)=>a.localeCompare(b,'en'));
    const root=new Map();
    for(const file of files){
      const parts=file.split('/');let children=root;
      parts.forEach((name,i)=>{
        const path=parts.slice(0,i+1).join('/'),last=i===parts.length-1;
        if(!children.has(name))children.set(name,last?{name,path,type:'file'}:{name,path,type:'dir',count:0,children:new Map()});
        const node=children.get(name);if(!last){node.count++;children=node.children;}
      });
    }
    const finish=children=>{
      const nodes=[...children.values()].sort((a,b)=>Number(b.type==='dir')-Number(a.type==='dir')||a.name.localeCompare(b.name,'en'));
      for(const node of nodes){if(node.type==='dir')node.children=finish(node.children);Object.freeze(node);}return Object.freeze(nodes);
    };
    return Object.freeze({nodes:finish(root),files:Object.freeze(files)});
  }
  const kitSourceTree=kitBuildSourceTree(),kitSourceFileSet=new Set(kitSourceTree.files);
  function kitDetailHost(){
    if(!kitDetailContainer){kitDetailContainer=document.createElement('aside');kitDetailContainer.className='tq-detail';kitDetailContainerBuildCount++;}
    return kitDetailContainer;
  }
  function kitDetailSourceTree(activePath){
    return {title:'目录',note:'共 '+kitSourceTree.files.length+' 个文件',nodes:kitSourceTree.nodes,onSelect:kitOpenSourceFile,...(activePath&&kitSourceFileSet.has(activePath)?{activePath}:{})};
  }
  function kitDetailSourceRange(ev){
    if(!ev?.file)return null;
    const count=typeof kitOriginalFiles[ev.file]==='string'?kitOriginalFiles[ev.file].split('\n').length:Number.MAX_SAFE_INTEGER;
    const line=value=>Math.max(1,Math.min(count,Number.isSafeInteger(value)?value:1));
    const startLine=line(ev.startLine);return {file:ev.file,startLine,endLine:Math.max(startLine,line(ev.endLine??ev.startLine)),...(!Number.isSafeInteger(ev.startLine)?{wholeFile:true}:{})};
  }
  function kitDetailNodeSource(id){
    const selected=id||null,raw=kitDetailRaw(id),node=t17Graph.nodes[id],type=node?.type||(functions[id]?'function':{entrypoint:raw?.protocol==='job'?'task':'entry',symbol:'method',data_operation:'method',table:'table',test:'test',config:'config'}[raw?.kind]);
    const empty=text=>({selected,source:null,empty:text});
    if(!id)return empty('点任意源码位置（如清单里的关系位置、依据位置），在这里查看文件');
    if(raw?.kind==='data_operation'&&raw.declared===false)return empty('这个操作由框架提供，项目源码里没有它的实现。可点调用处查看');
    if(type==='function'){
      const material=(functions[id]?.statements||[]).flatMap(s=>s.evidence||[]).find(ev=>ev.type==='material'&&typeof kitOriginalFiles[ev.file]==='string');
      if(material)return {selected,source:kitDetailSourceRange(material),empty:null};
      return empty('功能节点没有自己的原始文件。可点功能文档里的依据位置，或从目录树选择文件');
    }
    if(type==='entry'||type==='task')return empty('接口节点没有自己的原始文件。可点文档里的处理方法，或从目录树选择文件');
    let ev=null;
    if(type==='method')ev=kitDetailMethodMembers(id).reverse().map(member=>kitDetailEvidence(kitDetailRaw(member))).find(ref=>ref?.file);
    else if(type==='table'){
      const ref=kitDetailEvidence(raw);if(ref)ev={...ref,endLine:ref.startLine};
    }else if(type==='test')ev=kitDetailEvidence(raw);
    else if(type==='config'){
      const config=t46bConfigModel(payload.index,kitOriginalFiles,id,payload.privacy),definition=config?.defaultDefinition;
      if(!definition)return empty(config?.empty||'所有环境的配置文件都没有定义这个键');
      ev=definition;
    }
    const source=kitDetailSourceRange(ev);
    return source?{selected,source,empty:typeof kitOriginalFiles[source.file]==='string'?null:'这个文件没有内嵌源码'}:empty('这个节点没有可用的源码位置');
  }
  function kitDetailSourceModel(ev){
    if(!ev)return null;const file=ev.file,lines=typeof kitOriginalFiles[file]==='string'?kitOriginalFiles[file].split('\n'):[],whole=ev.wholeFile===true;
    const material=Object.hasOwn(payload.featureMaterials||{},file);
    return {fileName:file.slice(file.lastIndexOf('/')+1),tree:kitDetailSourceTree(file),paths:[{k:'完整路径',v:file,copy:true}],title:payload.privacy?.mode==='plugin'?'原始文件（仅配置取值隐藏）':'原始文件',
      typeLabel:material?'参考材料':kitDetailIsConfig(file)?'配置文件':'源码',source:{kind:'repo'},...(material?{check:kitDetailCheck('material:'+file,kitProvenance.materials[file])}:{}),
      rangeLabel:whole?'共 '+lines.length+' 行':'第 '+ev.startLine+'–'+ev.endLine+' 行',...(whole?{}:{range:{start:ev.startLine,end:ev.endLine}}),startLine:1,lines};
  }
  function kitDetailEmptySourceModel(empty){return {tree:kitDetailSourceTree(),empty};}
  function kitDetailSelect(force=false){
    const selected=t17Current?t17State(t17Current).selected:null,key=t17Current+'\u0000'+selected;
    if(force||key!==kitDetailSelection){
      kitDetailSelection=key;kitDetailSourceMode='follow';
      const resolved=kitDetailNodeSource(selected);kitDetailSource=resolved.source;kitDetailSourceEmpty=resolved.empty;
      kitDetailView=kitDetailIsDocument(selected)?'node':kitDetailViewRead();
    }
  }
  function kitDetailTabs(){return {items:[{key:'node',label:'节点内容'},{key:'source',label:'原始文件'}],active:kitDetailView,onChange:key=>{
    if(key==='source'&&kitDetailIsDocument(t17State(t17Current).selected)){
      const resolved=kitDetailNodeSource(t17State(t17Current).selected);
      kitDetailSourceMode='follow';kitDetailSource=resolved.source;kitDetailSourceEmpty=resolved.empty;
    }
    kitDetailSetView(key);kitRenderDetail($('.tq-detail',main),true);
  }};}
  function kitShowSourcePanel(persist=false){
    if(persist)kitDetailSetView('source');else kitDetailView='source';
    const wasOpen=kitPanelOpen;kitPanelOpen=t31PanelWrite(()=>globalThis.TraqenPrefs.storage,true);
    kitPanel(true);if(!wasOpen){kitMapBar();t20Paint(false,true);}
  }
  function kitOpenNodeSource(){kitDetailSelect(true);kitShowSourcePanel(true);}
  function kitOpenSourceFile(file){
    if(!kitSourceFileSet.has(file))return false;
    kitDetailSelect();kitDetailSourceMode='location';kitDetailSourceEmpty=null;
    kitDetailSource={file,startLine:1,endLine:kitOriginalFiles[file].split('\n').length,wholeFile:true};
    kitShowSourcePanel();return true;
  }
  function kitOpenSource(ev){
    const source=kitDetailSourceRange(ev);if(!source)return false;
    kitDetailSelect();kitDetailSourceMode='location';kitDetailSource=source;
    kitDetailSourceEmpty=typeof kitOriginalFiles[source.file]==='string'?null:'这个文件没有内嵌源码';
    kitShowSourcePanel();return true;
  }
  function kitDetailMaterialIssues(file){
    const result=kitProvenance.materials[file];
    if(!kitCheckExpanded.has('material:'+file)||result?.state!=='diff')return null;
    const items=(result.issues||[]).flatMap(issue=>(issue.lines||[]).map(line=>({
      label:'第 '+line+' 行 · '+issue.reference,note:issue.kind+' · 引用不存在',
      href:'#material/'+encodeURIComponent(file)+'?line='+line,
      onClick:()=>kitOpenSource({file,startLine:line,endLine:line})
    })));
    return {kind:'list',title:'核对明细',source:{kind:'repo'},items};
  }
  function kitDetailConfigVariants(id,file){
    const config=t46bConfigModel(payload.index,kitOriginalFiles,id,payload.privacy);if(!config)return null;
    return {label:'环境',items:config.definitions.map(definition=>({label:definition.environment,title:definition.file.split('/').at(-1),active:definition.file===file,
      ...(definition.environment===config.activeProfile?{note:'默认激活'}:{}),onClick:()=>{
        if(t17State(t17Current).selected!==id)return;
        kitDetailSelect();kitDetailSourceMode='location';kitDetailSource=kitDetailSourceRange(definition);kitDetailSourceEmpty=null;
        // A file alternative is not a navigation or a persistent tab choice.
        kitRenderDetail($('.tq-detail',main),true);
      }}))};
  }
  function kitRenderSource(aside,tabs){
    const started=performance.now(),ev=kitDetailSource,model=ev?kitDetailSourceModel(ev):kitDetailEmptySourceModel(kitDetailSourceEmpty);
    const selected=t17Current?t17State(t17Current).selected:null,feature=kitDetailSourceMode==='follow'&&functions[selected]?selected:null;
    const variants=kitDetailConfigVariants(selected,ev?.file);if(variants)model.variants=variants;
    if(feature){
      model.typeLabel=kitFunctionTypeLabel(feature);
      if(!ev){model.source={kind:'ai'};model.check=kitDetailCheck('feature:'+feature,kitProvenance.features[feature]);}
    }
    kitSourceLastTree=model.tree;kitSourceRenderContainers.add(aside);kitSourceRenderNodes.add(model.tree.nodes);
    try{
      for(const key of ['sourceFile','sourceStart','sourceEnd'])delete aside.dataset[key];
      if(!ev){
        TraqenKit.renderSource(aside,{...model,tabs});
        // The kit intentionally omits the file header for an empty source. Keep
        // the followed feature's one hierarchy label above the unchanged tree.
        if(feature&&aside.querySelector){
          const scratch=document.createElement('div');TraqenKit.renderDetail(scratch,{typeLabel:model.typeLabel,name:kitFeatureText(kitDetailLabel(feature)),source:model.source,check:model.check});
          const header=scratch.querySelector('.tq-dv-head'),before=aside.querySelector('.tq-ftree')||aside.querySelector('.tq-dv-empty');
          if(header&&before)before.before(header);
        }
        return;
      }
      TraqenKit.renderSource(aside,{...model,tabs,
        actions:[{label:'在原始文件页打开',onClick:()=>{location.hash=(Object.hasOwn(payload.featureMaterials||{},ev.file)?'#material/':'#file/')+encodeURIComponent(ev.file)+'?line='+ev.startLine+'&end='+ev.endLine;}}]});
      const details=kitDetailMaterialIssues(ev.file);
      if(details){
        const scratch=document.createElement('div');TraqenKit.renderDetail(scratch,{sections:[details]});
        const section=$('.tq-dv-sec',scratch);section.dataset.t40CheckDetails='material';
        for(const link of section.querySelectorAll('a')){const match=link.textContent.match(/^第 (\d+) 行/);if(match)link.dataset.t40Line=match[1];}
        const code=$('pre',aside)?.closest('.tq-dv-sec');if(code)code.before(section);
      }
      if(kitDetailSourceEmpty){
        // Keep the source shell/path and reuse kit's own empty paragraph. Only
        // the stable aside ever receives renderSource, always with the tree.
        const scratch=document.createElement('div');TraqenKit.renderDetail(scratch,{sections:[{kind:'empty',text:kitDetailSourceEmpty}]});
        $('pre',aside).replaceWith($('.tq-dv-empty',scratch));
      }
      aside.dataset.sourceFile=ev.file;aside.dataset.sourceStart=ev.startLine;aside.dataset.sourceEnd=ev.endLine;
    }finally{
      kitSourceTreeRenderCount++;kitSourceLastRenderMs=performance.now()-started;kitSourceMaxRenderMs=Math.max(kitSourceMaxRenderMs,kitSourceLastRenderMs);
    }
  }
  globalThis.__t46bConfigInspect=(id=t17Current?t17State(t17Current).selected:null)=>{
    const config=t46bConfigModel(payload.index,kitOriginalFiles,id,payload.privacy);if(!config)return null;
    const live=t17Current&&t17State(t17Current).selected===id,resolved=kitDetailNodeSource(id),ev=live?kitDetailSource:resolved.source;
    const variants=kitDetailConfigVariants(id,ev?.file);
    return JSON.parse(JSON.stringify({...config,source:{empty:live?kitDetailSourceEmpty:resolved.empty,selectedEnvironment:config.definitions.find(d=>d.file===ev?.file)?.environment||null,file:ev?.file||null,startLine:ev?.startLine||null,endLine:ev?.endLine||null,variants:variants.items},detailTab:kitDetailView,preference:kitDetailViewRead(),temporaryJava:!!(live&&ev?.file?.endsWith('.java')&&kitDetailSourceMode==='location')}));
  };
  globalThis.__t40Model=id=>JSON.parse(JSON.stringify(kitDetailModel(id)));
  globalThis.__t40Provenance=()=>kitProvenance;
  globalThis.__t40SourceModel=file=>JSON.parse(JSON.stringify(kitDetailSourceModel({file,startLine:1,endLine:1,wholeFile:true})));
  globalThis.__t36Inspect=()=>({view:kitDetailView,source:kitDetailSource?{...kitDetailSource}:null});
  globalThis.__t36bInspect=()=>({...globalThis.__t36Inspect(),subject:t17Current,selected:t17Current?t17State(t17Current).selected:null,mode:kitDetailSourceMode,empty:kitDetailSourceEmpty});
  globalThis.__t36bSourceFor=id=>{const resolved=kitDetailNodeSource(id);return {...resolved,model:kitDetailSourceModel(resolved.source)};};
  globalThis.__t37SourceFor=id=>{const resolved=kitDetailNodeSource(id);return {...resolved,model:resolved.source?kitDetailSourceModel(resolved.source):kitDetailEmptySourceModel(resolved.empty)};};
  globalThis.__t37TreeNodes=()=>kitSourceTree.nodes;
  globalThis.__t37Inspect=()=>({...globalThis.__t36bInspect(),wholeFile:kitDetailSource?.wholeFile===true,
    treeBuildCount:kitSourceTreeBuildCount,fileCount:kitSourceTree.files.length,treeRenderCount:kitSourceTreeRenderCount,
    container:kitDetailContainer,nodes:kitSourceTree.nodes,tree:kitSourceLastTree,containerIdentity:kitDetailContainerBuildCount,nodesIdentity:kitSourceTreeBuildCount,
    containerCount:kitSourceRenderContainers.size,nodesReferenceCount:kitSourceRenderNodes.size,containerConnected:!!kitDetailContainer?.isConnected,
    lastRenderMs:kitSourceLastRenderMs,maxRenderMs:kitSourceMaxRenderMs});
  function kitDetailIsDocument(id){return !!functions[id]||['entry','task','function'].includes(t17Graph.nodes[id]?.type)||kitDetailRaw(id)?.kind==='entrypoint';}
  function kitDetailRaw(id){return byID.get(id)||null;}
  function kitDetailLabel(id){return functions[id]?.title||t17Graph.nodes[id]?.label||kitDetailRaw(id)?.name||id;}
  function kitDetailJump(id){if(t17Graph.nodes[id])t17Choose(id,false);else location.hash=kitDetailHref(id);}
  function kitDetailHref(id){return t17Graph.nodes[id]?t17Route(id):'#rule/'+encodeURIComponent(id);}
  function kitDetailLink(id,note){return {label:kitDetailLabel(id),href:kitDetailHref(id),onClick:()=>kitDetailJump(id),...(note?{note}:{})};}
  function kitDetailMetaLink(k,id){const link=kitDetailLink(id);return {k,v:link.label,href:link.href,onClick:link.onClick};}
  function kitDetailEmpty(title,text='索引未记录可用证据；不代表不存在。'){return {kind:'empty',title,text};}
  function kitDetailEdges(kind){return (payload.index?.edges||[]).filter(e=>e.kind===kind);}
  function kitDetailUnique(ids){return [...new Set(ids.filter(Boolean))];}
  function kitDetailEvidence(node){return node?.evidence||node?.declaredIn||null;}
  function kitDetailLoc(ev){return ev.file+':'+ev.startLine+(ev.endLine&&ev.endLine!==ev.startLine?'–'+ev.endLine:'');}
  function kitDetailSourceLink(ev){
    const href='#file/'+encodeURIComponent(ev.file);
    return {label:kitDetailLoc(ev),mono:true,href,onClick:()=>{
      if(!kitOpenSource(ev))location.hash=href;
    }};
  }
  function kitDetailAction(id){
    if(!kitDetailNodeSource(id).source)return [];
    return [{label:'在侧栏看源码',onClick:kitOpenNodeSource}];
  }
  // Mask Java comments, chars, strings and text blocks without changing offsets.
  // The mask is for delimiter matching only; rendered lines ALWAYS use raw source.
  function kitDetailLex(text){
    if(kitDetailLexCache.has(text))return kitDetailLexCache.get(text);
    const out=text.split('');
    const blank=(a,b)=>{for(let j=a;j<b;j++)if(text[j]!=='\n'&&text[j]!=='\r')out[j]=' ';};
    let i=0;
    while(i<text.length){
      const start=i;
      if(text[i]==='/'&&text[i+1]==='/'){
        i+=2;while(i<text.length&&text[i]!=='\n'&&text[i]!=='\r')i++;blank(start,i);
      }else if(text[i]==='/'&&text[i+1]==='*'){
        i+=2;while(i<text.length&&!(text[i]==='*'&&text[i+1]==='/'))i++;i=Math.min(text.length,i+2);blank(start,i);
      }else if(text[i]==='"'||text[i]==="'"){
        const quote=text[i],block=quote==='"'&&text.slice(i,i+3)==='"""';i+=block?3:1;
        while(i<text.length){
          if(text[i]==='\\'){i=Math.min(text.length,i+2);continue;}
          if(block&&text.slice(i,i+3)==='"""'){i+=3;break;}
          if(!block&&text[i]===quote){i++;break;}i++;
        }blank(start,i);
      }else i++;
    }
    const masked=out.join('');kitDetailLexCache.set(text,masked);return masked;
  }
  function kitDetailMethodEnd(text,startLine,methodName){
    // Java unicode escapes are processed before lexical analysis. Do not claim
    // an exact method boundary when such preprocessing could alter delimiters.
    if(!methodName||/\\u+[0-9a-fA-F]{4}/.test(text))return null;
    const masked=kitDetailLex(text),lines=masked.split('\n');
    if(startLine<1||startLine>lines.length)return null;
    const offset=lines.slice(0,startLine-1).reduce((n,line)=>n+line.length+1,0);
    const escaped=methodName.replace(/[.*+?^${}()|[\]\\]/g,'\\$&');
    const match=new RegExp('(?:^|[^\\w$])'+escaped+'\\s*\\(').exec(lines[startLine-1]);
    if(!match)return null;
    let i=offset+match.index+match[0].lastIndexOf('('),parens=0;
    for(;i<masked.length;i++){
      if(masked[i]==='(')parens++;
      else if(masked[i]===')'&&--parens===0){i++;break;}
    }
    if(parens!==0)return null;
    parens=0;let brackets=0,open=-1;
    for(;i<masked.length;i++){
      const c=masked[i];
      if(c==='(')parens++;else if(c===')')parens--;
      else if(c==='[')brackets++;else if(c===']')brackets--;
      if(parens<0||brackets<0)return null;
      if(parens===0&&brackets===0){
        if(c===';')return masked.slice(0,i).split('\n').length;
        if(c==='{'){open=i;break;}
        if(c==='}')return null;
      }
    }
    if(open<0)return null;
    let braces=0;
    for(i=open;i<masked.length;i++){
      if(masked[i]==='{')braces++;
      else if(masked[i]==='}'&&--braces===0)return masked.slice(0,i).split('\n').length;
    }
    return null;
  }
  function kitDetailCode(title,ev,methodName=null,whole=false){
    if(!ev?.file)return kitDetailEmpty(title,'索引未记录源码位置。');
    const text=sources[ev.file];
    if(typeof text!=='string')return kitDetailEmpty(title,'页面未嵌入源码：'+ev.file);
    const lines=text.split('\n'),start=ev.startLine,end=ev.endLine??start;
    if(!Number.isInteger(start)||!Number.isInteger(end)||start<1||end<start||end>lines.length)
      return kitDetailEmpty(title,'证据行范围无效：'+ev.file);
    let from=whole?1:start,to=whole?lines.length:end,context=false;
    if(!whole&&start===end&&methodName){
      const bodyEnd=kitDetailMethodEnd(text,start,methodName);
      if(bodyEnd===null){from=Math.max(1,start-3);to=Math.min(lines.length,start+3);context=true;}
      else to=bodyEnd;
    }
    const sourceRange={file:ev.file,startLine:from,endLine:to};
    return {kind:'code',title,loc:ev.file.split('/').at(-1)+':'+from+'–'+to,
      locTitle:kitDetailLoc(sourceRange)+(context?' · 声明附近上下文（无法确定方法末尾）':''),onLoc:()=>kitOpenSource(sourceRange),
      startLine:from,lines:lines.slice(from-1,to),highlight:[start]};
  }
  function kitDetailMethodEdges(){
    return (t17Graph.edges||[]).filter(e=>e.kind==='implemented_by'&&e.certainty==='certain'&&!e.mocked&&t17Graph.nodes[e.from]?.type==='method'&&t17Graph.nodes[e.to]?.type==='method');
  }
  function kitDetailMethodTitle(id,role=null){
    const node=kitDetailRaw(id),signature=id.replace(/^java:/,'').split('(')[0],split=signature.lastIndexOf('#');
    const owner=(node?.className||(split>=0?signature.slice(0,split):'')).split('.').pop();
    const name=node?.methodName||(split>=0?signature.slice(split+1):signature),short=owner?owner+'#'+name:name;
    if(!role){
      const edges=kitDetailMethodEdges();
      role=edges.some(e=>e.to===id)?'实现':edges.some(e=>e.from===id)?'接口声明':
        kitDetailEdges('handled_by').some(e=>e.to===id&&!e.mocked)?'处理方法':'实现';
    }
    return role+' · '+short;
  }
  function kitDetailMethodMembers(id){
    const members=new Set([id]),edges=kitDetailMethodEdges();
    let changed=true;while(changed){changed=false;for(const e of edges)if(members.has(e.from)||members.has(e.to)){
      if(!members.has(e.from)){members.add(e.from);changed=true;}if(!members.has(e.to)){members.add(e.to);changed=true;}
    }}
    const implementations=new Set(edges.filter(e=>members.has(e.from)&&members.has(e.to)).map(e=>e.to));
    // The substantive implementation comes last: kit 1.8 fills the last code block.
    return [...members].sort((a,b)=>Number(implementations.has(a))-Number(implementations.has(b))||a.localeCompare(b));
  }
  function kitDetailOwners(ids,type){
    const sought=new Set(ids),entries=new Set(type==='entry'?ids:[]);
    // Own bindings are authored facts. directBindings/entries/methods include
    // descendants or transitive reach and must never imply direct ownership.
    if(type==='method')for(const edge of kitDetailEdges('handled_by'))
      if(!edge.mocked&&sought.has(edge.to))entries.add(edge.from);
    return kitDetailUnique(Object.values(functions).filter(fn=>(fn.ownDirectBindings||[]).some(binding=>
      (binding.kind==='entry'&&entries.has(binding.target))||
      (type==='method'&&binding.kind==='method'&&sought.has(binding.target)))).map(fn=>fn.id));
  }
  const kitDetailFunctionInfoCache=new Map();
  function kitDetailFunctionInfo(id){
    // The projected tree preserves authored document order. Build display-only
    // numbering once; never use bindings/reachability to infer document children.
    if(!kitDetailFunctionInfoCache.size){
      const visit=(rows,parents=[],numbers=[]) => (rows||[]).map((row,i)=>{
        const fid=row.functionId||row.id,number=[...numbers,i+1],title=number.join('.')+' '+(functions[fid]?.title||row.label||fid),path=[...parents,title];
        const info={id:fid,title,level:number.length,path:path.join(' › '),children:[]};
        kitDetailFunctionInfoCache.set(fid,info);info.children=visit(row.children,path,number);return info;
      });
      visit(workbench.functionTree);
    }
    return kitDetailFunctionInfoCache.get(id);
  }
  // Normalize legacy display text only; authored data and source bytes stay intact.
  function kitFeatureText(text){return typeof text==='string'?text.replace(/子功能/g,'功能').replace(/依据已核对/g,'与代码一致'):text;}
  function kitFunctionTypeLabel(id){
    const level=functions[id]?.featureLevel||kitDetailFunctionInfo(id)?.level;
    return [null,'业务域','模块','功能'][level]||'功能';
  }
  function kitDetailFunctionPath(id){
    const info=kitDetailFunctionInfo(id);if(info)return info.path;
    const path=[],seen=new Set();let current=id;
    while(current&&functions[current]&&!seen.has(current)){seen.add(current);const fn=functions[current];path.unshift(fn.title||current);current=fn.parent;}
    return path.join(' › ')||'索引未记录层级路径';
  }
  function kitDetailFunction(id,model){
    const fn=functions[id];if(!fn){model.sections=[kitDetailEmpty('功能说明','页面未嵌入此功能的知识记录。')];return model;}
    const info=kitDetailFunctionInfo(id);
    model.typeLabel=kitFunctionTypeLabel(id);model.name=kitFeatureText(info?.title||fn.title);model.sub=kitFeatureText(kitDetailFunctionPath(id));
    model.tags=[];
    model.source={kind:'ai'};model.check=kitDetailCheck('feature:'+id,kitProvenance.features[id]);
    const description=feature=>[feature?.summary,...(feature?.statements||[]).map(s=>s.text)].filter(t=>typeof t==='string'&&t.length).map(kitFeatureText);
    const section=(fid,title)=>({kind:'text',title:kitFeatureText(title),text:description(functions[fid]),source:{kind:'ai'},check:kitDetailCheck('feature:'+fid,kitProvenance.features[fid]),featureId:fid});
    const details=fid=>{
      const result=kitProvenance.features[fid];
      if(!kitCheckExpanded.has('feature:'+fid)||result?.state!=='diff')return;
      const items=(result.issues||[]).map(issue=>{
        const ev=issue.evidence,label=kitFeatureText(issue.text||'绑定引用'),note=[kitFeatureText(issue.reason),ev?.file?kitDetailLoc(ev):issue.binding?.node||''].filter(Boolean).join(' · ');
        return {label,note,...(ev?.file?{href:'#file/'+encodeURIComponent(ev.file),onClick:()=>kitOpenSource(ev)}:{})};
      });
      model.sections.push({kind:'list',title:'核对明细',source:{kind:'ai'},featureId:fid,items,checkDetails:true});
    };
    model.sections=[section(id,'功能说明')];details(id);
    const append=child=>{
      model.sections.push(section(child.id,child.title));details(child.id);
      child.children.forEach(append);
    };
    (info?.children||[]).forEach(append);
    // Only this feature's own statements supply locations. Descendant evidence
    // is not inherited; code ranges and material paths are deduplicated in order.
    const locations=new Map();
    for(const ev of (fn.statements||[]).flatMap(s=>s.evidence||[])){
      if(!ev.file)continue;
      if(ev.type==='code'){
        const range=ev.startLine+'-'+(ev.endLine||ev.startLine),key=ev.file+':'+range,label=ev.file.split('/').at(-1)+':'+range;
        if(!locations.has('code:'+key))locations.set('code:'+key,{...kitDetailSourceLink(ev),label,note:'仓库文件'});
      }else if(ev.type==='material'&&!locations.has('material:'+ev.file)){
        locations.set('material:'+ev.file,{...kitDetailSourceLink(ev),label:ev.file,note:kitMaterialNote(ev.file)});
      }
    }
    if(locations.size)model.sections.push({kind:'list',title:'依据位置',items:[...locations.values()]});
    return model;
  }
  function kitDetailTypeName(type){return String(type||'').replace(/\b(?:[a-zA-Z_$][\w$]*\.)+([a-zA-Z_$][\w$]*)/g,'$1');}
  function kitDetailRequired(required){return required===true?'是':required===false?'否':'未声明';}
  function kitDetailFieldRows(fields,indent=0){
    return (fields||[]).flatMap(field=>[{name:{label:field.name||'—',indent,...(field.truncated?{tag:'未展开'}:{})},
      type:kitDetailTypeName(field.type)||'—',required:kitDetailRequired(field.required),description:field.description||'—'},
      ...kitDetailFieldRows(field.children,indent+1)]);
  }
  function kitDetailParameterRows(parameters,indent=0,location='query'){
    return (parameters||[]).flatMap(p=>[{name:{label:p.name||'—',indent,...(p.truncated?{tag:'未展开'}:{})},in:p.in||location,
      type:kitDetailTypeName(p.type)||'—',required:kitDetailRequired(p.required),description:p.description||'—'},
      ...kitDetailParameterRows(p.children,indent+1,p.in||location)]);
  }
  function kitDetailContainerNote(containers){
    const notes={CommonResult:'统一返回结构 CommonResult（code / msg / data）',PageResult:'分页结果 PageResult（list / total）',List:'列表 List',Set:'集合 Set',Collection:'集合 Collection',Optional:'可选值 Optional',Map:'映射 Map'};
    return (containers||[]).map((name,i)=>(i?'data 为':'外层为')+(notes[name]||kitDetailTypeName(name))).join('；');
  }
  function kitDetailHandlerLink(id){
    const raw=kitDetailRaw(id),ev=kitDetailEvidence(raw),label=kitDetailMethodTitle(id,'处理方法').replace(/^处理方法 · /,'');
    return {k:'处理方法',v:label,mono:true,...(ev?.file?{href:'#file/'+encodeURIComponent(ev.file)+'?line='+ev.startLine+'&end='+(ev.endLine||ev.startLine),onClick:()=>kitOpenSource(ev)}:{})};
  }
  function kitDetailEntry(id,raw,model){
    const job=raw?.protocol==='job'||t17Graph.nodes[id]?.type==='task',doc=raw?.apiDoc||{};
    model.typeLabel=job?'任务':'接口';model.name=job?(raw?.beanName||kitDetailLabel(id)):[raw?.httpMethod,raw?.path].filter(Boolean).join(' ')||kitDetailLabel(id);
    const handlers=kitDetailUnique(kitDetailEdges('handled_by').filter(e=>e.from===id&&!e.mocked).map(e=>e.to));
    model.meta=job?[{k:'Bean 名',v:raw?.beanName||'索引未记录'},{k:'类名',v:raw?.className||'索引未记录',mono:true},
      {k:'执行计划说明',v:raw?.scheduleExplanation||'索引未记录'}]:[
      {k:'完整路径',v:raw?.path||'索引未记录',mono:true},{k:'声明路径',v:raw?.declaredPath||'索引未记录',mono:true}];
    if(!job){
      model.tags=[];if(doc.summary)model.sub=doc.summary;
      const rules=kitDetailUnique(kitDetailEdges('path_rule').filter(e=>e.from===id).map(e=>e.to));
      if(rules.length)for(const rule of rules){const target=kitDetailRaw(rule);model.meta.push({k:'路径来源规则',v:target?.description||rule,href:kitDetailHref(rule),onClick:()=>kitDetailJump(rule)});}
      else model.meta.push({k:'路径来源规则',v:raw?.pathOrigin||'索引未记录'});
      if(doc.group)model.meta.push({k:'所属分组',v:doc.group});
      model.meta.push({k:'权限',v:doc.permitAll?'无需登录':(Array.isArray(doc.permission)?doc.permission.join(' / '):doc.permission)||'未声明'});
    }
    const owners=kitDetailOwners([id],'entry');
    for(const owner of owners)model.meta.push(kitDetailMetaLink('所属功能',owner));
    if(!owners.length)model.meta.push({k:'所属功能',v:'无直接绑定'});
    for(const handler of handlers)model.meta.push(kitDetailHandlerLink(handler));
    if(!handlers.length)model.meta.push({k:'处理方法',v:'索引未记录'});
    model.sections=[];
    if(job)model.sections.push({kind:'text',title:'任务说明',text:raw?.scheduleExplanation||'源码索引未记录执行计划说明。'});
    else{
      if(doc.description||!doc.summary)model.sections.push({kind:'text',title:'接口说明',text:doc.description||'源码里没有接口说明（@Operation）'});
      const columns=[{key:'name',label:'字段',mono:true},{key:'type',label:'类型',mono:true},{key:'required',label:'必填'},{key:'description',label:'说明'}];
      if(doc.parameters?.length){
        const types=kitDetailUnique(doc.parameters.map(p=>p.sourceType)),title='请求参数'+(types.length?' · '+types.map(kitDetailTypeName).join(' / '):'');
        model.sections.push({kind:'table',title,columns:[{key:'name',label:'名称',mono:true},{key:'in',label:'位置',mono:true},...columns.slice(1)],
          rows:kitDetailParameterRows(doc.parameters)});
      }
      if(doc.requestBody?.type||doc.requestBody?.fields?.length){
        const body=doc.requestBody,rows=kitDetailFieldRows(body.fields);
        // A raw String callback body (or an unavailable DTO) still has a known
        // body type. This is the whole body, not an invented object field.
        if(!rows.length)rows.push({name:{label:'body'},type:kitDetailTypeName(body.type)||'—',required:'未声明',description:'原始请求体（未展开字段）'});
        model.sections.push({kind:'table',title:'请求体 · '+kitDetailTypeName(body.type),columns,rows});
      }
      if(doc.response?.type||doc.response?.dataType||doc.response?.fields?.length){
        const response=doc.response,rows=kitDetailFieldRows(response.fields),type=kitDetailTypeName(response.dataType||response.type);
        if(!rows.length&&/^(?:boolean|Boolean|byte|Byte|short|Short|int|Integer|long|Long|float|Float|double|Double|char|Character|String|BigDecimal|BigInteger)$/.test(type))
          rows.push({name:{label:'data'},type,description:'—'});
        // Preserve a declared void/external type without claiming a data field.
        if(!rows.length)rows.push({name:{label:'—',...(type==='void'?{}:{tag:'未展开'})},type:type||'—',description:type==='void'?'无返回内容（void）':'索引未展开返回字段'});
        model.sections.push({kind:'table',title:'返回 · '+kitDetailTypeName(response.type),columns:columns.filter(c=>c.key!=='required'),rows,
          ...(response.container?.length?{note:kitDetailContainerNote(response.container)}:{})});
      }
      if(doc.unresolved?.length)model.sections.push({kind:'text',text:'以下类型不在已解析的源码内，未展开：'+doc.unresolved.join('、')});
    }
    const origins=kitProvenance.apis[id]||{},top=origins.top||kitDetailEvidence(raw);
    model.source=job?{kind:'parsed'}:kitDetailProvenanceAt(top);model.sourceEvidence=top||null;
    for(const section of model.sections){
      const key=section.title?.startsWith('请求参数')?'parameters':section.title?.startsWith('请求体')?'requestBody':section.title?.startsWith('返回')?'response':'description';
      if(job)section.source={kind:'parsed'};else kitDetailSectionOrigin(section,origins[key]||top);
    }
    model.actions=handlers.filter(handler=>kitDetailEvidence(kitDetailRaw(handler))?.file).map(handler=>({label:'看处理方法源码',onClick:()=>kitOpenSource(kitDetailEvidence(kitDetailRaw(handler)))}));
    return model;
  }
  function kitDetailDataValue(param,wholeEntity=false){
    if(typeof param!=='string'||!param)return '索引未记录';
    const positional=/^arg(\d+)$/.exec(param);
    if(positional&&Number.isSafeInteger(Number(positional[1])+1))return wholeEntity?'调用方传入的实体（见调用处）':'调用方传入的第 '+(Number(positional[1])+1)+' 个参数';
    return /^arg\d+\.id$/.test(param)?'传入实体的 id':param;
  }
  function kitDetailConditionStatus(op){
    const conditions=op.conditions||[],reasons=op.unresolved||[];
    // Display-only, narrow allowlist: optional:true alone also describes dynamic
    // boolean guards. Unknown chains, external wrappers, multiple statements,
    // overload failures, and all new/unrecognized reasons remain conservative.
    const optionalOps={'Optional condition: eqIfPresent':'=','Optional condition: likeIfPresent':'like','Optional condition: betweenIfPresent':'between'};
    const paginationReason='Pagination/order may depend on external page arguments';
    const conditionReasons=reasons.filter(reason=>reason!==paginationReason),optional=conditions.filter(c=>c.optional===true);
    const optionalOnly=op.conditionsComplete===false&&conditions.length>0&&optional.length>0&&conditionReasons.length>0&&
      conditionReasons.every(reason=>Object.hasOwn(optionalOps,reason))&&
      conditions.every(c=>typeof c.column==='string'&&c.column.trim()&&typeof c.op==='string'&&c.op&&c.op!=='unknown')&&
      optional.every(c=>typeof c.param==='string'&&c.param.trim()&&conditionReasons.some(reason=>optionalOps[reason]===c.op))&&
      conditionReasons.every(reason=>optional.some(c=>c.op===optionalOps[reason]));
    return {optionalOnly,reasons,paginationReason};
  }
  function kitDetailProviderShort(provider){
    if(typeof provider!=='string'||!provider.trim())return '';
    const name=provider.trim();
    if(/^com\.baomidou\.mybatisplus(?:\.|$)/.test(name)||/^mybatis-plus$/i.test(name))return 'MyBatis-Plus';
    return /^[\w$]+(?:\.[\w$]+)*$/.test(name)?name.split('.').at(-1):'';
  }
  function kitDetailUnresolvedText(reason){
    const text=String(reason??''),known={
      'Pagination/order may depend on external page arguments':'分页与排序取决于调用方传入的分页参数',
      'Overload unresolved; table/operation only':'未能确定方法重载，仅确认表与操作类型',
      'External Wrapper; conditions depend on caller':'条件取决于调用方传入的条件构造器',
      'Field/value shorthand depends on caller arguments':'字段与值的简写取决于调用方参数',
      'Parameter type unresolved':'参数类型未能解析',
      'Shorthand parameter type unresolved':'简写参数的类型未能解析',
      'Entity primary key is not established':'未能确定实体主键',
      'Data operation is conditional':'此数据操作仅在特定条件下执行',
      'Wrapper constructor arguments are not modeled':'未解析条件构造器的构造参数',
      'Wrapper chain has no established construction':'未能确定条件构造器的创建位置',
      'Unrecognized field/value shorthand':'未能识别字段与值的简写',
      'Multiple data-operation statements; conditions cannot be flattened':'包含多个数据操作语句，无法合并其条件',
      'No proven data-operation statement':'未能确认数据操作语句',
      'Declaration syntax only; historical resolver proved no access edge':'仅识别声明语法；既有解析结果未确认数据访问关系',
      'Mapper statement cannot be statically analyzed':'无法静态解析映射器语句',
      'SQL contains unmodeled or dynamic clauses':'SQL 含未支持解析或动态生成的子句'
    };
    if(Object.hasOwn(known,text))return known[text];
    const patterns=[
      [/^Optional condition: (.+)$/,'可选条件（取值为空时不生效）：'],
      [/^Dynamic condition flag: (.+)$/,'是否生效取决于运行时条件标志：'],
      [/^External or mutable Wrapper: (.+)$/,'条件构造器来自外部或可能被修改：'],
      [/^Unrecognized Wrapper chain method: (.+)$/,'未能识别条件构造器的链式方法：'],
      [/^Unrecognized Wrapper type: (.+)$/,'未能识别条件构造器类型：'],
      [/^Arguments are not modeled for (.+)$/,'尚未解析此方法的参数：'],
      [/^Unrecognized arguments(?: to |: )(.+)$/,'未能识别此方法的参数：'],
      [/^Unresolved column: (.+)$/,'未能解析条件列：'],
      [/^Unresolved ordering: (.+)$/,'未能解析排序列：'],
      [/^Unrecognized data operation: (.+)$/,'未能识别数据操作：']
    ];
    for(const [pattern,label] of patterns){const match=pattern.exec(text);if(match)return label+match[1];}
    // Unknown future reasons stay conservative; never expose English prose as
    // the explanation or interpret it as a recognized optional-only exception.
    return /[\u3400-\u9fff]/.test(text)?kitFeatureText(text):'未能完整解析此操作，请以源码为准（悬停查看原始原因）';
  }
  function kitDetailReasonItem(reason){return {label:kitDetailUnresolvedText(reason),title:String(reason??'')};}
  function kitDetailDataOperation(id,raw,model){
    const op=raw.dataOperation||{},status=kitDetailConditionStatus(op),inherited=raw.declared===false,table=kitDetailRaw(op.table),tableName=table?.name||op.table||'未记录的表';
    const verbs={select:'查询',insert:'插入',update:'更新',delete:'删除',upsert:'插入或更新',count:'计数',exists:'检查存在',unknown:'数据操作'},verb=verbs[op.verb]||'数据操作';
    model.name=(raw.owner||raw.className||'').split('.').pop()+'#'+(raw.methodName||raw.name||'');
    const provider=kitDetailProviderShort(raw.provider);
    model.tags=['数据操作',...(inherited?[{label:'框架自带',title:'项目中没有这段代码，'+(provider?'由 '+provider+' 提供':'由框架提供')}]:[])];model.source={kind:'parsed'};
    const columns=kitDetailUnique((op.conditions||[]).map(c=>c.column));
    model.sub=(columns.length?'按 '+columns.join('、')+' ':'')+verb+' '+tableName;
    if(op.conditionsComplete===false&&!status.optionalOnly)model.sub+='（条件未完整解析）';
    model.meta=[{k:'操作',v:verb},...(op.table?[kitDetailMetaLink('表',op.table)]:[{k:'表',v:'索引未记录'}])];
    const entity=op.entity,entityNode=(payload.index?.nodes||[]).find(n=>n.className===entity&&n.symbolKind&&n.symbolKind!=='method');
    const entityEvidence=kitDetailEvidence(entityNode)||kitDetailEvidence(table);
    model.meta.push({k:'实体类',v:entity||'索引未记录',mono:true,...(entity&&entityEvidence?.file?{href:'#file/'+encodeURIComponent(entityEvidence.file),onClick:()=>kitOpenSource(entityEvidence)}:{})});
    if(inherited)model.meta.push({k:'提供方',v:raw.provider||'索引未记录',mono:true});
    model.meta.push({k:'识别方式',v:[raw.adapter,op.style].filter(Boolean).join(' · ')||'索引未记录'});
    const owners=kitDetailOwners(kitDetailMethodMembers(id),'method');if(owners.length)model.meta.push({k:'所属功能',v:owners.map(kitDetailFunctionPath).join(' / ')});
    if(op.orderBy?.length)model.meta.push({k:'排序',v:op.orderBy.map(o=>o.column+' '+(o.direction||'')).join('、'),mono:true});
    if(op.limit!=null)model.meta.push({k:'数量限制',v:String(op.limit),mono:true});
    const hasConditions=!!op.conditions?.length,unparsed=hasConditions?'还有未能解析的条件，以源码为准':'条件未能解析，以源码为准';
    const parsed={kind:'parsed'},conditions={kind:'table',title:'条件',source:parsed,
      columns:[{key:'column',label:'列',mono:true},{key:'op',label:'运算',mono:true},{key:'param',label:'取值来源',mono:true},{key:'optional',label:'是否可选'}],
      rows:(op.conditions||[]).map(c=>({column:c.column||'—',op:c.op||'unknown',param:kitDetailDataValue(c.param),optional:c.optional===true?'是':'否'})),
      ...(status.optionalOnly?{note:'部分条件为可选：取值为空时不生效'}:op.conditionsComplete===false?{note:unparsed,empty:unparsed}:!hasConditions?{empty:op.conditionsComplete===true?'无条件':'条件未能解析，以源码为准'}:{})};
    model.sections=[conditions];
    if(op.conditionsComplete===false&&status.reasons.length){
      const reasons=status.optionalOnly?status.reasons.filter(reason=>reason===status.paginationReason):status.reasons;
      if(reasons.length)model.sections.push({kind:'list',title:status.optionalOnly?'分页 / 排序说明':'未解析原因',source:parsed,items:reasons.map(kitDetailReasonItem)});
    }
    if(['insert','update','upsert'].includes(op.verb)||op.set?.length)model.sections.push({kind:'table',title:'写入列',source:parsed,
      columns:[{key:'column',label:'列',mono:true},{key:'param',label:'取值来源',mono:true}],
      rows:(op.set||[]).map(s=>({column:s.entity===true?'整实体（具体列以源码为准）':s.column||'—',param:kitDetailDataValue(s.param,s.entity===true)})),
      ...(!op.set?.length?{empty:'索引未确定写入列，以源码为准'}:{})});
    if(typeof op.sql==='string'&&op.sql.length){
      const ev=op.sqlSource?.evidence,section={kind:'code',title:'SQL（源码原文）',source:{kind:'repo',...(ev?.file?{onClick:()=>kitOpenSource(ev)}:{})},lines:op.sql.split('\n')};
      if(ev?.file)Object.assign(section,{loc:ev.file.split('/').at(-1)+':'+ev.startLine,locTitle:kitDetailLoc(ev),onLoc:()=>kitOpenSource(ev)});
      model.sections.push(section);
    }
    if(inherited){
      const refs=kitDetailEdges('calls').filter(e=>e.to===id&&!e.mocked).flatMap(e=>[e.evidence,...(e.evidences||[])]).filter(ev=>ev?.file);
      if(!refs.length&&raw.evidence?.file)refs.push(raw.evidence);
      const unique=[...new Map(refs.map(ev=>[kitDetailLoc(ev),ev])).values()];
      model.actions=unique.map((ev,i)=>({label:'看调用处源码'+(unique.length>1?' · '+(i+1):''),onClick:()=>kitOpenSource(ev)}));
    }else{
      for(const member of kitDetailMethodMembers(id)){const node=kitDetailRaw(member),section=kitDetailCode(kitDetailMethodTitle(member),kitDetailEvidence(node),node?.methodName);section.source={kind:'repo'};model.sections.push(section);}
      model.actions=kitDetailAction(id);
    }
    return model;
  }
  function kitDetailMethod(id,raw,model){
    if(raw?.dataOperation)return kitDetailDataOperation(id,raw,model);
    const ids=kitDetailMethodMembers(id),members=ids.map(kitDetailRaw).filter(Boolean);
    if(ids.length>1)model.tags=['接口 + 实现'];
    model.meta=[{k:'类名',v:kitDetailUnique(members.map(n=>n.className)).join(' / ')||'索引未记录',mono:true},
      {k:'参数类型',v:members.length?members.map(n=>n.methodName+'('+(Array.isArray(n.paramTypes)?n.paramTypes.join(', '):'索引未记录')+')').join(' / '):'索引未记录',mono:true}];
    const owners=kitDetailOwners(ids,'method');
    for(const owner of owners)model.meta.push(kitDetailMetaLink('所属功能',owner));
    if(!owners.length)model.meta.push({k:'所属功能',v:'无直接绑定'});
    model.sections=ids.map(member=>{const node=kitDetailRaw(member);return kitDetailCode(kitDetailMethodTitle(member),kitDetailEvidence(node),node?.methodName);});
    model.actions=kitDetailAction(id);
    return model;
  }
  function kitDetailTable(id,raw,model){
    const ev=kitDetailEvidence(raw);model.meta=[{k:'表名',v:raw?.name||kitDetailLabel(id),mono:true}];
    if(ev?.file){const link=kitDetailSourceLink(ev);model.meta.push({k:'实体类',v:ev.file.split('/').pop().replace(/\.java$/,''),href:link.href,onClick:link.onClick});}
    else model.meta.push({k:'实体类',v:'索引未记录'});
    model.sections=[kitDetailCode('字段（来自实体类）',ev,null,true)];
    model.actions=kitDetailAction(id);return model;
  }
  function kitDetailTest(id,raw,model){
    model.meta=[{k:'测试类',v:raw?.className||'索引未记录',mono:true}];
    // Verification targets belong to the relation list below, not this content panel.
    const ev=kitDetailEvidence(raw);model.sections=[kitDetailCode('测试方法源码',ev,raw?.methodName)];model.actions=kitDetailAction(id);return model;
  }
  function kitDetailConfigSnippet(ev){
    const title=ev.file.split('/').at(-1),lines=(sources[ev.file]||'').split('\n');
    const context={file:ev.file,startLine:Math.max(1,ev.startLine-3),endLine:Math.min(lines.length,(ev.endLine||ev.startLine)+3)};
    const section=kitDetailCode(title,context);
    // The excerpt includes context, but its location always targets the actual
    // definition/declaration, not the start of that surrounding excerpt.
    return {...section,source:{kind:'repo'},sourceEvidence:ev,
      loc:title+':'+ev.startLine+(ev.endLine&&ev.endLine!==ev.startLine?'–'+ev.endLine:''),
      locTitle:kitDetailLoc(ev),onLoc:()=>kitOpenSource(ev),highlight:[ev.startLine]};
  }
  function kitDetailConfig(id,raw,model){
    const config=t46bConfigModel(payload.index,kitOriginalFiles,id,payload.privacy),declarations=(raw?.declarations||[]).filter(ev=>ev?.file);
    if(config.restricted){
      model.meta=[{k:'键名',v:config.key,mono:true},{k:'配置取值 / 代码默认值',v:'插件版暂不展示'}];
      model.sections=[{kind:'text',title:'隐私边界',text:config.empty},
        {kind:'list',title:'配置定义位置（仅位置）',items:(raw.definedIn||[]).map(ev=>({label:kitDetailLoc(ev),mono:true}))},
        {kind:'list',title:'Java 声明位置（源码取值已屏蔽）',items:declarations.map(ev=>({...kitDetailSourceLink(ev),mono:true}))}];
      model.actions=[];return model;
    }
    const location=ev=>ev?.file?{href:'#file/'+encodeURIComponent(ev.file),onClick:()=>kitOpenSource(ev)}:{};
    const active=config.activeProfileSource,defaultValue=config.defaultValue;
    model.meta=[{k:'键名',v:config.key,mono:true},
      {k:'默认激活环境',v:config.activeProfile?config.activeProfile+'（'+active.file.split('/').at(-1)+' 中 spring.profiles.active）':'配置文件中未指定',...location(active)},
      {k:'代码默认值',v:t46bConfigDefaultText(defaultValue),mono:true,...location(defaultValue?.evidence)}];
    model.sections=[{kind:'table',title:'各环境取值',source:{kind:'parsed'},
      columns:[{key:'environment',label:'环境'},{key:'value',label:'取值',mono:true},{key:'source',label:'来源'}],
      rows:config.effectiveRows.map(row=>{
        const source=row.source,sourceLabel=source.kind==='unset'?'未设置':source.kind==='default'?'代码默认值':(source.kind==='common'?'公共 ':'')+source.file.split('/').at(-1)+':'+source.startLine;
        return {environment:row.environment+(row.active?' · 默认激活':''),value:row.valueState==='unset'?'未设置':t46bConfigValueText(row.value)+(row.valueState==='expression'?'（表达式，静态值未解析）':''),source:{label:sourceLabel,...location(source)}};
      }),note:'取值优先级：环境文件 > 公共文件 > 代码默认值；占位符保留源码原文，不执行运行时求值。'}];
    if(config.definitions.length)model.sections.push(...config.definitions.map(definition=>({...kitDetailConfigSnippet({file:definition.file,startLine:definition.startLine,endLine:definition.endLine}),title:definition.environment+' · '+definition.file.split('/').at(-1),highlight:[...new Set(definition.evidences.flatMap(ev=>Array.from({length:Math.max(1,(ev.endLine||ev.startLine)-ev.startLine+1)},(_,i)=>ev.startLine+i)))]})));
    else model.sections.push(kitDetailEmpty('配置文件中的定义',config.empty));
    model.sections.push({kind:'text',title:'读取它的代码',text:[],source:{kind:'repo'}},...declarations.slice(0,5).map(kitDetailConfigSnippet));
    if(!declarations.length)model.sections.push(kitDetailEmpty('声明位置','索引未记录声明位置。'));
    if(declarations.length>5)model.sections.push({kind:'list',title:'其余声明（'+(declarations.length-5)+' 处）',collapsed:true,source:{kind:'repo'},
      items:declarations.slice(5).map(ev=>({...kitDetailSourceLink(ev),mono:true}))});
    model.actions=[];return model;
  }
  function kitDetailUnresolvedCalls(ids){
    const calls=t47MethodCalls(ids);if(!calls.length)return null;
    return {kind:'text',text:[],title:'未能解析的调用 · '+calls.length,t47UnresolvedCalls:true,source:{kind:'parsed'},
      rows:calls.map(call=>({location:call.evidence?.file?kitDetailSourceLink(call.evidence):'位置未记录',expression:call.expression,expressionFull:call.expression,explanation:t59DiagnosticExplanation({...call,code:'CALL_UNRESOLVED'})+' '+t59DiagnosticImpact({...call,code:'CALL_UNRESOLVED'}),category:t47CategoryLabel(call),gap:t47PossibleGap(call)?'是':call.filled===true?'否 · 已补线':'否 · 链路叶子'})),
      note:'分类及已补线状态来自索引，不凭类型缺失认定依赖库。只有未知计入节点 ?N；生成 / 框架调用是否可能漏线仍按已补线状态标注。诊断本身不是已确认关系；点击位置查看原始源码。'};
  }
  function kitUnresolvedCards(host,section){
    for(const row of section.rows||[]){
      const card=document.createElement('article');card.className='t80-call-card';
      const head=document.createElement('div');head.className='t80-call-head';
      const link=typeof row.location==='object'?document.createElement('a'):document.createElement('span');
      const full=typeof row.location==='object'?row.location.label:row.location;
      link.textContent=String(full||'位置未记录').split(/[\\/]/).at(-1);link.title=full||'';link.className='t80-call-location';
      if(typeof row.location==='object'){link.href=row.location.href||'#';link.addEventListener('click',e=>{e.preventDefault();row.location.onClick?.();});}
      head.append(link);
      for(const text of [row.category,'可能漏线：'+row.gap]){const tag=document.createElement('span');tag.className='t80-call-tag';tag.textContent=text;head.append(tag);}
      const code=document.createElement('pre');code.className='t80-call-expression';code.textContent=row.expressionFull||row.expression||'';
      const details=document.createElement('details'),summary=document.createElement('summary'),reason=document.createElement('p');
      summary.textContent='说明 / 未确认影响';reason.textContent=row.explanation;details.append(summary,reason);card.append(head,code,details);host.append(card);
    }
    if(section.note){const note=document.createElement('p');note.className='t80-call-note';note.textContent=section.note;host.append(note);}
  }
  function kitDetailModel(id){
    const raw=kitDetailRaw(id),node=t17Graph.nodes[id],type=node?.type||(functions[id]?'function':{entrypoint:raw?.protocol==='job'?'task':'entry',symbol:'method',data_operation:'method',table:'table',test:'test',config:'config'}[raw?.kind]);
    const names={function:'功能',entry:'接口',task:'任务',method:'方法',table:'表',test:'测试',config:'配置'};
    const lanes={function:'doc',entry:'entry',task:'entry',method:'code',table:'data',test:'test',config:'config'};
    const model={lane:lanes[type]||'doc',typeLabel:names[type]||'内容',name:kitDetailLabel(id),source:{kind:'parsed'},meta:[],sections:[],actions:[]};
    if(type==='function')kitDetailFunction(id,model);
    else if(type==='entry'||type==='task')kitDetailEntry(id,raw,model);
    else if(type==='method')kitDetailMethod(id,raw,model);
    else if(type==='table')kitDetailTable(id,raw,model);
    else if(type==='test')kitDetailTest(id,raw,model);
    else if(type==='config')kitDetailConfig(id,raw,model);
    else model.sections=[kitDetailEmpty('内容','当前节点类型没有可用的内容记录。')];
    if(type==='method'||type==='test'){
      const ids=type==='method'?kitDetailMethodMembers(id):[id];
      if(ids.some(member=>kitDetailRaw(member)?.unresolvedCalls?.length)){const calls=kitDetailUnresolvedCalls(ids);if(calls)model.sections.push(calls);}
    }
    if(['method','table','test','config'].includes(type))for(const section of model.sections)section.source??={kind:type==='config'?'parsed':'repo'};
    return model;
  }
  function kitRenderDetail(aside,reset=false){
    if(!aside)return;
    kitDetailSelect();
    const id=t17State(t17Current).selected,changed=aside.dataset.kitDetailId!==id,scrollTop=aside.scrollTop,tabs=kitDetailTabs();
    if(kitDetailView==='source')kitRenderSource(aside,tabs);
    else{
      const model=kitDetailModel(id);model.tabs=tabs;
      if(model.lane!=='config')model.sections=[...model.sections.filter(s=>s.kind!=='code'),...model.sections.filter(s=>s.kind==='code')];
      TraqenKit.renderDetail(aside,model);
      const rendered=[...(aside.querySelectorAll?.('.tq-dv-sec')||[])];
      model.sections.forEach((section,i)=>{
        if(!rendered[i])return;
        if(section.checkDetails)rendered[i].dataset.t40CheckDetails='feature';
        if(section.t47UnresolvedCalls){
          rendered[i].dataset.t47UnresolvedCalls='true';
          // Page-owned cards, not a kit table or a vendor style override.
          kitUnresolvedCards(rendered[i],section);
        }
        if(section.collapsed){
          // Host-only disclosure around the kit-rendered list; the visual kit
          // remains byte-identical and retains all location click handlers.
          const details=document.createElement('details'),summary=document.createElement('summary'),heading=rendered[i].querySelector('h3');
          summary.append(...heading.childNodes);heading.remove();details.appendChild(summary);
          details.append(...rendered[i].childNodes);rendered[i].appendChild(details);
        }
        // Kit 1.14 accepts tag titles, but not list-item titles. Add only the
        // original unresolved explanation as a native hover, without kit edits.
        if(section.kind==='list'){
          const items=rendered[i].querySelectorAll('.tq-dv-list > li');
          (section.items||[]).forEach((item,j)=>{if(item.title&&items[j])items[j].title=item.title;});
        }
      });
      for(const key of ['sourceFile','sourceStart','sourceEnd'])delete aside.dataset[key];
    }
    aside.dataset.kitDetailId=id;aside.dataset.kitView=kitDetailView;
    aside.scrollTop=reset||changed?0:scrollTop;
  }
'''
