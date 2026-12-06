"""T47 presentation-only classification of analyzer-supplied call diagnostics.

No diagnostic is promoted to a relation here. The analyzer owns categories and
filled; display helpers only aggregate those immutable records.
"""

UNRESOLVED_CALLS_JS = r'''
  // Bound visible expressions by Unicode characters, keeping full text for hover/search.
  function t48ExpressionPreview(expression){
    const full=String(expression??''),first=full.split(/\r\n|[\n\r]/,1)[0],chars=Array.from(first);
    return chars.length>120||first.length<full.length?chars.slice(0,119).join('')+'…':first;
  }
  function t47Categories(){return ['library','wrapper','accessor','query_condition','generated','framework','unknown'];}
  function t47Category(call){return t47Categories().includes(call?.category)?call.category:'unknown';}
  function t47CategoryLabel(call){return {library:'库调用',wrapper:'包装（内部已解析）',accessor:'数据对象访问器',query_condition:'查询条件构造',generated:'生成代码',framework:'框架方法',unknown:'未知'}[t47Category(call)];}
  function t47PossibleGap(call){const category=t47Category(call);return category==='unknown'||(call?.filled!==true&&(category==='generated'||category==='framework'));}
  function t47CallLocation(call){const ev=call?.evidence;return ev?.file?ev.file+':'+ev.startLine+(ev.endLine!==ev.startLine?'–'+ev.endLine:''):'位置未记录';}
  function t47MethodCalls(ids,nodes=byID){
    const calls=[],seen=new Set();
    for(const id of ids)for(const call of nodes.get(id)?.unresolvedCalls||[]){
      const key=JSON.stringify([id,call.evidence,call.expression,call.reason]);
      if(seen.has(key))continue;seen.add(key);calls.push({...call,sourceMethod:id});
    }
    return calls;
  }
  function t47NodeBadge(ids,nodes=byID){
    // T59: the badge is specifically unknown calls, not every possible gap.
    // Generated/framework records remain visible in the diagnostic/detail table.
    const calls=t47MethodCalls(ids,nodes).filter(call=>t47Category(call)==='unknown');if(!calls.length)return undefined;
    return {count:calls.length,title:'有 '+calls.length+' 处调用无法确定目标，可能漏画了线；点开查看。'+calls.slice(0,2).map(call=>t47CallLocation(call)+' · '+call.expression).join('；')+(calls.length>2?'；其余 '+(calls.length-2)+' 处见「未能解析的调用」':'')};
  }
  function t47CallSummary(items,nodes=byID){
    const result={main:{},test:{},mainGaps:[],total:0,filled:0};
    for(const scope of ['main','test'])for(const category of t47Categories())result[scope][category]={total:0,filled:0,gaps:0};
    for(const call of items){
      if(call.code!=='CALL_UNRESOLVED')continue;
      const test=nodes.get(call.sourceMethod)?.kind==='test'||nodes.get(call.sourceMethod)?.sourceSet==='test'||('/'+(call.evidence?.file||'')).includes('/src/test/java/');
      const scope=test?'test':'main',category=t47Category(call),bucket=result[scope][category];
      bucket.total++;result.total++;if(call.filled===true){bucket.filled++;result.filled++;}
      if(t47PossibleGap(call)){bucket.gaps++;if(!test)result.mainGaps.push(call);}
    }
    result.mainGaps.sort((a,b)=>t47CallLocation(a).localeCompare(t47CallLocation(b))||String(a.expression).localeCompare(String(b.expression)));
    return result;
  }
'''
