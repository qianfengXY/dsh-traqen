"""Presentation-only provenance for authored feature-tree relations.

An edge kind alone never establishes AI origin: the feature must be present in
payload.featureData. Code index facts and semantic reachability are untouched.
"""

EDGE_PROVENANCE_JS = r'''
  function t46dEdgeProvenance(edge,features=(typeof payload==='undefined'?[]:payload.featureData?.features||[])){
    const code={kind:'code',label:'代码解析',ai:false,title:'代码解析',evidences:[]};
    if(!edge||!Array.isArray(features)||!features.length)return code;
    const cache=t46dEdgeProvenance.cache??=new WeakMap();
    let byFeature=cache.get(features);
    if(!byFeature){byFeature=new Map(features.map(feature=>[feature.id,feature]));cache.set(features,byFeature);}
    const kinds=new Set(['feature_child','function_entry','binds_entry','function_method','binds_method']);
    const feature=byFeature.get(edge.kind==='feature_child'?edge.to:edge.from);
    if(!feature||!kinds.has(edge.kind)||!byFeature.has(edge.from))return code;
    const evidences=[],seen=new Set();
    for(const statement of feature.statements||[])for(const ev of statement.evidence||[]){
      if(!ev?.file||!Number.isInteger(ev.startLine))continue;
      const key=JSON.stringify([ev.type,ev.file,ev.startLine,ev.endLine]);
      if(!seen.has(key)){seen.add(key);evidences.push({...ev});}
    }
    const locations=evidences.slice(0,2).map(ev=>ev.file+':'+ev.startLine+(ev.endLine&&ev.endLine!==ev.startLine?'–'+ev.endLine:''));
    const text=feature.statements?.[0]?.text||feature.title;
    const title='AI 生成：'+text+'　依据 '+(locations.join('；')||'未提供（待核对）')+(evidences.length>2?' 等 '+evidences.length+' 处':'');
    return {kind:'ai',label:'AI 生成',ai:true,featureId:feature.id,text,title,evidences};
  }
'''
