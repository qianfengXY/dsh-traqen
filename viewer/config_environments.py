"""T46b pure environment projection over indexed, embedded configuration text.

No runtime configuration is evaluated; placeholders remain source literals.
"""

CONFIG_ENVIRONMENTS_JS = r'''
  function t46bConfigFile(file){
    const match=/(?:^|\/)application(?:-([^/]+))?\.(?:ya?ml|properties)$/i.exec(file||'');
    return match?{file,environment:match[1]||'公共',profile:match[1]||null}:null;
  }
  function t46bConfigUncomment(text,properties=false){
    let quote=null,escaped=false;
    for(let i=0;i<text.length;i++){
      const c=text[i];
      if(escaped){escaped=false;continue;}if(c==='\\'){escaped=true;continue;}
      if(quote){if(c===quote){if(quote==="'"&&text[i+1]==="'"){i++;continue;}quote=null;}continue;}
      if(c==='"'||c==="'"){quote=c;continue;}
      if(!properties&&c==='#'&&(i===0||/\s/.test(text[i-1])))return text.slice(0,i).trim();
    }
    return text.trim();
  }
  function t46bConfigScalar(text,properties=false){
    const value=t46bConfigUncomment(text,properties);
    if(properties)return value.replace(/\\([:= !#])/g,'$1').replace(/\\t/g,'\t').replace(/\\n/g,'\n');
    if(value.startsWith('"')&&value.endsWith('"')){try{return JSON.parse(value);}catch(_){return value.slice(1,-1);}}
    if(value.startsWith("'")&&value.endsWith("'"))return value.slice(1,-1).replace(/''/g,"'");
    if(/^(?:null|~)$/i.test(value)||value==='')return null;
    if(/^(?:true|false)$/i.test(value))return value.toLowerCase()==='true';
    if(/^-?(?:0|[1-9]\d*)(?:\.\d+)?$/.test(value)&&Number.isSafeInteger(Number(value)))return Number(value);
    if(value==='[]')return [];if(value==='{}')return {};
    return value;
  }
  function t46bConfigDefinition(file,evidences,text){
    const info=t46bConfigFile(file),lines=(text||'').split('\n'),refs=[...evidences].sort((a,b)=>a.startLine-b.startLine||a.endLine-b.endLine);
    const startLine=refs[0].startLine,endLine=Math.max(...refs.map(e=>e.endLine||e.startLine)),properties=/\.properties$/i.test(file);
    const selected=refs.flatMap(e=>lines.slice(e.startLine-1,e.endLine||e.startLine));
    const items=selected.filter(line=>/^\s*-\s+/.test(line)).map(line=>t46bConfigScalar(line.replace(/^\s*-\s+/,'')));
    let value;
    if(items.length)value=items;
    else if(properties){const line=selected.find(line=>!/^\s*[#!]/.test(line))||'';value=t46bConfigScalar(line.replace(/^\s*(?:\\.|[^:=\s])+\s*(?:[=:]\s*|\s+)/,''),true);}
    else {const line=selected[0]||'',match=/^\s*(?:"[^"]+"|'[^']+'|[^:]+):(?:\s+(.*)|\s*)$/.exec(line);value=match?t46bConfigScalar(match[1]||''):selected.join('\n');}
    return {...info,startLine,endLine,evidences:refs,value};
  }
  function t46bConfigActive(index,originals){
    for(const file of [...(index.source?.configFiles||[])].sort()){
      if(t46bConfigFile(file)?.environment!=='公共')continue;
      const lines=(originals[file]||'').split('\n'),stack=[];
      for(let i=0;i<lines.length;i++){
        const line=lines[i];if(/^\s*(?:#|!|$)/.test(line))continue;
        if(/^\s*---/.test(line)){stack.length=0;continue;}
        if(/\.properties$/i.test(file)){
          const match=/^\s*spring\.profiles\.active\s*[=:]\s*(.*)$/.exec(line);
          if(match)return {value:String(t46bConfigScalar(match[1],true)).split(',')[0].trim(),evidence:{file,startLine:i+1,endLine:i+1}};
          continue;
        }
        const match=/^(\s*)([^:#][^:]*):(?:\s+(.*)|\s*)$/.exec(line);if(!match)continue;
        const indent=match[1].length;while(stack.length&&stack.at(-1).indent>=indent)stack.pop();
        const key=match[2].trim().replace(/^['"]|['"]$/g,''),path=[...stack.map(x=>x.key),key].join('.');
        if(path==='spring.profiles.active'){
          const value=t46bConfigScalar(match[3]||'');return {value:String(Array.isArray(value)?value[0]:value??'').split(',')[0].trim(),evidence:{file,startLine:i+1,endLine:i+1}};
        }
        stack.push({indent,key});
      }
    }
    return {value:null,evidence:null};
  }
  function t46bConfigValueText(value){return typeof value==='string'?(value===''?'""':value):JSON.stringify(value);}
  function t46bConfigDefaultText(defaultValue){
    if(!defaultValue)return '代码中没有默认值';
    if(!Object.hasOwn(defaultValue,'value'))return defaultValue.expr+'（表达式，静态值未解析）';
    const value=t46bConfigValueText(defaultValue.value);
    return value+(defaultValue.expr&&defaultValue.expr!==value?'（表达式 '+defaultValue.expr+'）':'');
  }
  function t46bConfigModel(index,originals,id,privacy=null){
    const raw=(index.nodes||[]).find(n=>n.id===id&&n.kind==='config');if(!raw)return null;
    // This branch must precede every originals/defaultValue access. Metadata only.
    if(privacy?.mode==='plugin')return {id,key:raw.key,restricted:true,activeProfile:null,activeProfileSource:null,profiles:[],defaultValue:null,definitions:[],effectiveRows:[],empty:'配置文件不读取，配置取值与配置默认值：插件版暂不展示。',defaultDefinition:null};
    const files=[...new Set(index.source?.configFiles||[])].map(t46bConfigFile).filter(Boolean);
    const active=t46bConfigActive(index,originals),profiles=[...new Set(files.map(x=>x.profile).filter(Boolean))].sort((a,b)=>Number(b===active.value)-Number(a===active.value)||a.localeCompare(b,'en'));
    const byFile=new Map();for(const ev of raw.definedIn||[]){if(!t46bConfigFile(ev.file))continue;if(!byFile.has(ev.file))byFile.set(ev.file,[]);byFile.get(ev.file).push(ev);}
    const definitions=[...byFile].map(([file,refs])=>t46bConfigDefinition(file,refs,originals[file])).sort((a,b)=>Number(b.environment===active.value)-Number(a.environment===active.value)||Number(b.environment==='公共')-Number(a.environment==='公共'));
    const common=definitions.find(d=>d.environment==='公共'),defaultValue=raw.defaultValue&&typeof raw.defaultValue==='object'&&typeof raw.defaultValue.expr==='string'?raw.defaultValue:null;
    const effectiveRows=[...profiles,'公共'].map(environment=>{
      const definition=definitions.find(d=>d.environment===environment)||common;
      if(definition)return {environment,value:definition.value,source:{kind:definition.environment==='公共'?'common':'environment',file:definition.file,startLine:definition.startLine,endLine:definition.endLine},active:environment===active.value};
      if(defaultValue)return {environment,value:Object.hasOwn(defaultValue,'value')?defaultValue.value:defaultValue.expr,valueState:Object.hasOwn(defaultValue,'value')?'resolved':'expression',source:{kind:'default',...(defaultValue.evidence||{})},active:environment===active.value};
      return {environment,value:null,valueState:'unset',source:{kind:'unset'},active:environment===active.value};
    });
    const empty='所有环境的配置文件都没有定义这个键，'+(defaultValue?'运行时使用代码默认值 '+t46bConfigDefaultText(defaultValue):'代码中没有默认值（运行时未设置）');
    return {id,key:raw.key,activeProfile:active.value,activeProfileSource:active.evidence,profiles,defaultValue:defaultValue||null,definitions,effectiveRows,empty,defaultDefinition:definitions[0]||null};
  }
'''
