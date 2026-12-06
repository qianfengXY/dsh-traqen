
(() => {
  if(globalThis.TraqenPrefs)return;
  const memory=Object.create(null),allowed=new Set(['traqen.edgeFilters','traqen.detailPanel.open','traqen.detailPanel.width','traqen.detailView','traqen.explorer']);
  const host=()=>typeof window!=='undefined'?window:globalThis;
  const storage={getItem(key){if(!allowed.has(key))return null;let value;try{value=host().localStorage.getItem(key);}catch(_){}if(value!=null)return value;if(Object.hasOwn(memory,key))return memory[key];try{value=host().__traqenPrefs?.[key];}catch(_){}return typeof value==='string'?value:null;},setItem(key,value){if(!allowed.has(key))return;value=String(value);if(value.length>2048)return;if(storage.getItem(key)===value)return;memory[key]=value;try{host().localStorage.setItem(key,value);}catch(_){}try{host().__traqenPrefsSet?.(key,value);}catch(_){}},removeItem(key){if(!allowed.has(key))return;delete memory[key];try{host().localStorage.removeItem(key);}catch(_){}}};
  function explorer(){let v;try{v=JSON.parse(storage.getItem('traqen.explorer')||'null');}catch(_){}return {tab:v?.tab==='api'?'api':'business',status:'',open:new Map(Array.isArray(v?.open)?v.open.filter(x=>Array.isArray(x)&&typeof x[0]==='string'&&typeof x[1]==='boolean'):[])};}
  function rememberExplorer(state){const open=[...state.open].slice(-32);let value;do{value=JSON.stringify({tab:state.tab,open});if(value.length<=1800)break;open.shift();}while(open.length);storage.setItem('traqen.explorer',value);}
  globalThis.TraqenPrefs={storage,explorer,rememberExplorer};
})();
