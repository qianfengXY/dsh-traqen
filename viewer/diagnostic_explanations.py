"""T59 display-only diagnostic explanations; never infer or add graph edges."""

DIAGNOSTIC_EXPLANATIONS_JS = r'''
  function t59DiagnosticOwners(d,related=[]){
    if(d?.sourceMethod&&byID.has(d.sourceMethod))return [d.sourceMethod];
    const ev=d?.evidence;if(!ev?.file)return [];
    const candidates=[...new Set(related)].map(id=>byID.get(id)).filter(n=>{
      const ref=n?.evidence||n?.declaredIn;
      return ['symbol','data_operation','test'].includes(n?.kind)&&ref?.file===ev.file&&
        ref.startLine<=ev.startLine&&(ref.endLine||ref.startLine)>=(ev.endLine||ev.startLine);
    });
    // Position association is not a call. Only the narrowest containing method
    // supplies context; never present every file-associated node as a caller.
    const span=n=>(n.evidence||n.declaredIn).endLine-(n.evidence||n.declaredIn).startLine||0;
    candidates.sort((a,b)=>span(a)-span(b));
    return candidates.filter(n=>span(n)===span(candidates[0])).map(n=>n.id);
  }
  function t59DiagnosticExplanation(d,related=[]){
    const owners=t59DiagnosticOwners(d,related),category=t47Category(d),expression=d?.expression||'此处调用';
    if(d?.code==='XML_SQL_NOT_PARSED')return '该工程使用 XML Mapper，SQL 暂不解析，表关系缺失。仅统计固定提交中的 Mapper 标识与语句数量，不执行 SQL、不从 XML 猜测表或补造关系。';
    if(d?.code==='CONTROLLER_PARENT_UNRESOLVED')return '控制器的父接口/父类不在本次可分析源码中；继承路由可能定义于未提交的构建生成代码或外部依赖，静态分析无法识别其路由。缺失源码本身不证明是生成接口。';
    if(d?.code==='PARAM_TYPE_UNRESOLVED'){
      const types=[...new Set(owners.flatMap(id=>byID.get(id)?.paramTypes||[]))];
      return '参数类型'+(types.length?' '+types.join('、'):'')+' 未能完整解析，无法确定参数的具体类型；当前证据未确定类型来源，不能据此认定来自依赖库。';
    }
    if(d?.code==='CALL_UNRESOLVED'){
      const why={library:'索引将其归为库调用，目标不作为本工程源码方法展开',wrapper:'索引将其归为包装调用，内部关系已另行解析',accessor:'索引将其归为数据对象访问器',query_condition:'索引将其归为查询条件构造',generated:'索引将其归为生成代码调用',framework:'索引将其归为框架方法调用',unknown:'目标方法未能确定，来源也尚不明确'}[category];
      return '调用 '+expression+' 未能直接解析；'+why+'。';
    }
    const known={INTERFACE_IMPLEMENTATION_MISSING:'此接口尚未解析到源码实现，可能缺少实现关系。',INTERFACE_IMPLEMENTATION_INCOMPLETE:'此接口的源码实现未完整解析，请核对实现关系。',TEST_CALL_UNRESOLVED:'此处测试调用的目标未能确定，测试关联可能不完整。',JAVA_PARSE_ERROR:'此处 Java 源码无法解析，相关方法或关系可能未被提取。',SOURCE_TYPE_COLLISION:'源码类型声明存在冲突，相关类型身份尚不能确定。',SYMBOL_ID_COLLISION:'源码方法标识存在冲突，相关方法身份尚不能确定。'};
    return known[d?.code]||(/^(?:CONFIG_)/.test(d?.code||'')?'此处配置关联未能完整解析，请核对配置键与源码声明。':/[\u3400-\u9fff]/.test(d?.message||'')?d.message:'此处静态分析尚未完成确认，请核对下面的原始说明与源码；这不等于程序运行出错。');
  }
  function t59DiagnosticImpact(d){
    if(d?.code==='XML_SQL_NOT_PARSED')return '未解析：XML SQL 与对应表关系；当前表数和表访问数不是完整数据库覆盖率，0 不表示工程没有表。';
    if(d?.code==='CONTROLLER_PARENT_UNRESOLVED')return '未确认：父类型中的继承路由；当前 HTTP 入口数不等于完整运行时接口清单，不据此补造路由。';
    if(d?.code==='PARAM_TYPE_UNRESOLVED')return '未确认：此处参数的完整类型；可能影响依赖该类型的调用目标识别，但本条诊断本身不是调用，也不新增图上的线。';
    if(d?.code==='CALL_UNRESOLVED'){
      if(d.filled===true)return '未确认：原始直接解析仍失败；索引记录此处已补线，已确认关系须以下方实际索引边为准。';
      if(t47PossibleGap(d))return '未确认：此处调用的具体目标；图上可能漏画此处及其下游关系，不能把诊断当作已确认调用线。';
      return '未确认：此处调用的具体目标；按索引分类作为链路叶子或内部已解析包装，不计作业务漏线，不由诊断新增调用线。';
    }
    return '未确认：本条诊断所指的静态分析结果；是否漏线需结合源码复核，不由诊断推断新关系。';
  }
  function t59ConfirmedRelations(ids){
    const selected=new Set(ids),kinds=new Set(['calls','handled_by','implemented_by','accesses','exercises','registers']);
    return (payload.index?.edges||[]).filter(e=>e.certainty==='certain'&&!e.mocked&&['derived','inferred','declared_rule'].includes(e.origin)&&kinds.has(e.kind)&&(selected.has(e.from)||selected.has(e.to)));
  }
  function t59RelationHTML(edge,ids){
    const incoming=ids.includes(edge.to),other=incoming?edge.from:edge.to;
    const verbs={calls:incoming?'被调用：':'调用：',handled_by:incoming?'处理入口：':'由方法处理：',implemented_by:incoming?'实现声明：':'由方法实现：',accesses:incoming?'被访问：':'访问表：',exercises:incoming?'测试静态关联：':'静态关联目标：',registers:incoming?'被注册为回调：':'注册回调：'};
    const refs=[...new Map([edge.evidence,...(edge.evidences||[])].filter(ev=>ev?.file).map(ev=>[JSON.stringify(ev),ev])).values()];
    const origin=edge.origin==='derived'?'代码解析':edge.origin==='inferred'?'规则推断':edge.origin==='declared_rule'?'显式规则声明':'索引未记录来源';
    return '<li>'+escape(verbs[edge.kind]||'关系：')+nodeLink(other)+' <span class="small muted">确定 · '+escape(origin)+(edge.resolution?' · '+escape(edge.resolution):'')+'</span> '+(refs.length?refs.map(ev=>evidenceButton(ev,'关系源码')).join(' '):'<span class="small muted">源码位置未记录</span>')+'</li>';
  }
  function t84DiagnosticRows(ids){
    const groups=new Map();
    for(const i of ids){const d=diagnostics[i];if(!d)continue;const e=d.evidence,key=e?.file&&Number.isInteger(e.startLine)?JSON.stringify([e.file,d.code,e.startLine]):'unknown:'+i;
      if(!groups.has(key))groups.set(key,{i,indices:[]});groups.get(key).indices.push(i);}
    return [...groups.values()].map(({i,indices})=>({i,indices,d:indices.length>1?{...diagnostics[i],_sameLocation:indices.map(j=>diagnostics[j])}:diagnostics[i]}));
  }
  function t59DiagnosticHTML(d,related=[]){
    const ids=t59DiagnosticOwners(d,related),confirmed=t59ConfirmedRelations(ids),ev=d?.evidence;
    const text=ev?.file&&typeof sources[ev.file]==='string'?sources[ev.file].split('\n'):[];
    const start=ev?.startLine,end=ev?.endLine||start,valid=Number.isInteger(start)&&start>0&&end>=start&&start<=text.length;
    const code=valid?text.slice(start-1,Math.min(end,start+7,text.length)).map((line,i)=>(start+i)+'  '+line).join('\n'):'';
    const raw=(d?._sameLocation||[d]).map((item,i)=>[d?._sameLocation?'记录 '+(i+1):'',item?.message,item?.reason,item?.expression].filter(Boolean).join(' · ')).join('\n\n');
    return '<div class="diagnostic-message t59-diagnostic-explanation">'+escape(t59DiagnosticExplanation(d,related))+'</div>'+
      '<div class="small muted t59-diagnostic-code"><code>'+escape(d?.code||'UNKNOWN')+'</code>'+(d?.code==='CALL_UNRESOLVED'?' · '+escape(t47CategoryLabel(d)):d?.code==='PARAM_TYPE_UNRESOLVED'?' · 类型来源未知':'')+'</div>'+
      (d?.expression?'<pre class="diagnostic-expression" title="'+escape(d.expression)+'">'+escape(d.expression)+'</pre>':'')+
      (code?'<pre class="t59-diagnostic-source">'+escape(code)+'</pre>'+(end>start+7?'<p class="small muted">仅摘录前 8 行；点击源码位置查看完整范围。</p>':''):'<p class="small muted">此位置源码未嵌入或行号无效，请在原始文件中复核。</p>')+evidenceRow(ev)+
      '<div class="t59-diagnostic-unconfirmed">'+escape(t59DiagnosticImpact(d))+'</div>'+
      '<section class="t59-diagnostic-confirmed"><strong>已确认 · 当前方法的直接关系</strong>'+(confirmed.length?'<ul>'+confirmed.map(edge=>t59RelationHTML(edge,ids)).join('')+'</ul>':'<p class="small muted">索引未记录此方法可展示的确定关系；不代表不存在。</p>')+'</section>'+
      (raw?'<details class="t59-diagnostic-raw"><summary>原始分析说明</summary><pre>'+escape(raw)+'</pre></details>':'')+
      (ids.length?'<div class="diagnostic-related small"><span class="muted">诊断所在方法（位置关联，不是调用线）：</span>'+ids.map(id=>nodeLink(id)).join(' / ')+'</div>':'');
  }
'''
