"""T23 edge presentation shared by the canvas and pure, synthetic JS tests.

No DOM, hover state, view cap, subject path or graph mutation participates. The
caller supplies the *complete* T19 selectionScope for the current raw node ID.
Arrow endpoints are raw fact IDs; layout alone aliases/reverses their geometry.
"""

EDGE_STYLE_PURE_JS = r'''
function t23EdgeDirection(edge, scope={}) {
  const own=(object,key)=>Object.prototype.hasOwnProperty.call(object||{},key);
  const id=scope.id,up=scope.up||{},down=scope.down||{};
  // Coverage is never a business path, even with an older caller's stale scope.
  const tests=new Set(scope.byType?.test||[]);
  if(id==null||edge.kind==='exercises'||tests.has(edge.from)||tests.has(edge.to)||edge.symmetric===true||edge.directed===false)return 'default';
  const inUp=node=>node===id||own(up,node),inDown=node=>node===id||own(down,node);
  const upstream=inUp(edge.from)&&inUp(edge.to),downstream=inDown(edge.from)&&inDown(edge.to);
  // T19 permits a cyclic node in both sets. Keep immediate arrows intuitive;
  // for the remaining SCC edges prefer downstream, just as routePath's tie.
  if(upstream&&downstream)return edge.to===id&&edge.from!==id?'upstream':'downstream';
  return upstream?'upstream':downstream?'downstream':'default';
}
function t23EdgeStyle(edge, scope={}, geometry={}) {
  const kind=edge.kind||'',direction=t23EdgeDirection(edge,scope),onPath=direction!=='default';
  // T30: explicit feature hierarchy/bindings are business flow, not prose.
  const call=['handled_by','calls','implemented_by','registers','reads_config',
    'feature_child','function_entry','binds_method','binds_table'].includes(kind);
  const document=['document_function','function_method','function_table',
    'binds_entry','describes','documents','document_binding'].includes(kind);
  const access=kind==='accesses',operation=access?edge.operation:null;
  const unknown=kind==='unknown'||access&&!['read','write'].includes(operation);
  const weak=document||edge.mocked===true||edge.certainty!=null&&edge.certainty!=='certain';
  const relationColors={reads_config:'var(--tq-read)',exercises:'var(--tq-cover)',function_depends_on:'var(--tq-callgrey)',
    function_data_flow:'var(--tq-weak)',shared_data:'var(--tq-weak)',shared_methods:'var(--tq-weak)'};
  let color=document?'var(--tq-weak)':access?(operation==='write'?'var(--tq-write)':operation==='read'?'var(--tq-read)':'var(--tq-faint)'):
    call?(direction==='upstream'?'var(--tq-up)':direction==='downstream'?'var(--tq-down)':'var(--tq-callgrey)'):
    relationColors[kind]||'var(--tq-callgrey)';
  let width=onPath?2:access?1.2:1,opacity=onPath?1:access?.35:.45,lineStyle='solid',dash='none';
  if(weak){width=1;lineStyle='dashed';dash='5 4';}
  // Unknown takes precedence over weak certainty: never invent read/write or
  // an arrow from aggregated operations, booleans, a selected path or geometry.
  if(unknown){color='var(--tq-faint)';width=1;lineStyle='dotted';dash='1 4';opacity=onPath?1:.45;}
  const arrow=!unknown&&edge.symmetric!==true&&edge.directed!==false&&!geometry.related&&!geometry.inline&&geometry.markerSide!=='none';
  const arrowFrom=arrow?(access&&operation==='read'?edge.to:edge.from):null;
  const arrowTo=arrow?(access&&operation==='read'?edge.from:edge.to):null;
  const markerSide=arrow?(geometry.markerSide==='start'?'start':'end'):'none';
  return {kind,operation,direction,onPath,color,width,opacity,lineStyle,dash,weak,arrow,arrowFrom,arrowTo,markerSide};
}
'''
