"""T44 page-only project search over existing display identities and source tree.

The immutable metadata catalog is built once from page tables, never embedded as
another payload. Only graph membership/direction/visibility change on repaint.
Matching, keyboard interaction and dimming belong to the unmodified design kit.
"""

GRAPH_SEARCH_JS = r'''
  let kitGraphSearch=null,kitGraphSearchData=[];
  function kitClearGraphSearch(){
    kitGraphSearch?.clear();kitGraphSearch=null;kitGraphSearchData=[];
  }
  function kitSearchKeys(id){
    const node=t17Graph.nodes[id],raw=byID.get(id),keys=[];
    const add=value=>{if(typeof value==='string'&&value.trim())keys.push(value);};
    // Configuration is strictly key-only; functions match authored identity and
    // hierarchy, not the classes/methods/files mentioned in their evidence.
    if(node?.type==='config'){add(raw?.key||node.label);return [...new Set(keys)];}
    add(node?.label);add(t33Short(id));
    if(node?.type==='function'){
      add(functions[id]?.title);add(kitDetailFunctionPath(id));
      return [...new Set(keys)];
    }
    for(const field of ['name','owner','className','methodName','httpMethod','path','declaredPath','beanName','tableName','entity','entityClass'])add(raw?.[field]);
    const file=ev=>{if(typeof ev?.file==='string'){add(ev.file);add(ev.file.split('/').at(-1));}};
    file(kitDetailEvidence(raw));
    if(node?.type==='entry'||node?.type==='task'){
      // Handler identity and declaration path, never API examples/body values.
      for(const edge of t17Graph.edges)if(edge.from===id&&edge.kind==='handled_by'){
        const handler=byID.get(edge.to);add(t33Short(edge.to));
        for(const field of ['name','owner','className','methodName'])add(handler?.[field]);
        file(kitDetailEvidence(handler));
      }
    }
    if(raw?.dataOperation){add(raw.dataOperation.entity);add(byID.get(raw.dataOperation.table)?.name);}
    return [...new Set(keys)];
  }
  function kitProjectSearchCatalog(){
    if(kitProjectSearchCatalog.cache?.graph===t17Graph)return kitProjectSearchCatalog.cache.items;
    const {aliases,members}=t32DisplayModel(t17Graph),seen=new Set(),items=[];
    for(const rawId of Object.keys(t17Graph.nodes)){
      const id=aliases.get(rawId)||rawId,node=t17Graph.nodes[id];
      if(seen.has(id)||!node?.route||!kitLane[node.type]||node.type==='section')continue;
      seen.add(id);
      const group=members.get(id)||[id],raw=byID.get(id),config=node.type==='config';
      const label=config?(raw?.key||node.label):t33Short(id);
      items.push(Object.freeze({id,label,sub:config?'':t33Sub(id),scope:'project',hint:'打开',route:t17Route(id),
        typeLabel:node.type==='function'?kitFunctionTypeLabel(id):node.type==='method'&&raw?.dataOperation?'数据操作':t17Names[node.type],lane:kitLane[node.type],
        keys:Object.freeze([...new Set(group.flatMap(kitSearchKeys))]),title:config?label:group.map(t33Short).join(' · ')}));
    }
    for(const file of kitSourceTree.files){
      const parts=file.split('/');items.push(Object.freeze({id:'file:'+file,file,label:parts.pop(),sub:parts.join('/'),
        scope:'project',typeLabel:'文件',lane:'file',hint:'看文件',keys:Object.freeze([file]),title:file}));
    }
    kitProjectSearchCatalog.cache={graph:t17Graph,items:Object.freeze(items)};
    return kitProjectSearchCatalog.cache.items;
  }
  function kitGraphSearchItems(id=t17Current,model=kitModel){
    if(!id||!t17Graph.nodes[id])return [];
    const {aliases,members}=t32DisplayModel(t17Graph),subject=aliases.get(id)||id;
    const rows=new Map([{id:subject,dir:'current'},...t33Rows(id,'all',model).allRows].map(row=>[row.id,row]));
    const shown=new Set((model?.nodes||[]).flatMap(n=>[n.id,...(n.members||[])]));
    return kitProjectSearchCatalog().map(item=>{
      const row=rows.get(item.id);if(!row)return item;
      const group=members.get(item.id)||[item.id];
      return {...item,scope:'graph',hint:undefined,
        dir:row.dir==='current'?'当前':row.dir==='up'?'上游':row.dir==='down'?'下游':row.dir==='both'?'上游 / 下游':row.dir==='cover'?'覆盖':'验证背景',
        drawn:group.some(member=>shown.has(member))||shown.has(item.id)};
    });
  }
  function kitRenderGraphSearch(){
    const target=$('#kit-graph-search');if(!target||!t17Current)return;
    kitClearGraphSearch();kitGraphSearchData=kitGraphSearchItems();
    kitGraphSearch=TraqenKit.renderSearch(target,{items:kitGraphSearchData,scope:kitShell,onPick:item=>{
      kitLastClick=null;
      if(item.file)kitOpenSourceFile(item.file);
      else if(item.scope==='graph')t33Choose(item.id);
      else location.hash=item.route;
    }});
  }
  globalThis.__t44Inspect=()=>({...globalThis.__t43Inspect(),subjects:kitProjectSearchCatalog().filter(item=>!item.file).length,files:kitSourceTree.files.length});
  globalThis.__t44InspectFor=id=>({items:kitGraphSearchItems(id,null)});
'''
