"""T23 detail selection transitions, shared verbatim by UI and Node unit tests."""
DETAIL_STATE_JS = r'''
  function t23DisplayId(id, aliases={}) {
    return id==null?null:(Object.prototype.hasOwnProperty.call(aliases,id)?aliases[id]:id);
  }
  function t23Transition(state, action) {
    const old=state||{subject:action.id,selected:action.id,previous:null};
    // Keep optional presentation depth through selection, double-click navigation
    // and history without adding a field to legacy T23-only reducer callers.
    const depth=old.relationDepth===undefined?{}:{relationDepth:old.relationDepth};
    if(action.type==='restore')return {subject:action.state.subject,selected:action.state.selected,previous:action.state.previous??null,...(action.state.relationDepth===undefined?{}:{relationDepth:action.state.relationDepth})};
    if(action.type==='enter')return {subject:action.id,selected:action.id,previous:action.previous??null,...(action.relationDepth===undefined?{}:{relationDepth:action.relationDepth})};
    if(action.type==='select')return t23DisplayId(action.id,action.aliases)===t23DisplayId(old.selected,action.aliases)?old:{subject:old.subject,selected:action.id,previous:old.selected,...depth};
    if(action.type==='navigate')return {subject:action.id,selected:action.id,previous:action.previous===undefined?(state?.selected??null):action.previous,...depth};
    return old;
  }
  function t23Hands(state, visibleIds, aliases={}) {
    const visible=new Set(visibleIds),display=id=>t23DisplayId(id,aliases);
    const current=display(state.selected),previous=display(state.previous);
    return {current:visible.has(current)?current:null,previous:previous!==current&&visible.has(previous)?previous:null};
  }
'''
