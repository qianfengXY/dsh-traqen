"""T63 page scroll geometry; the design kit remains byte-for-byte immutable."""

PAGE_SCROLL_CSS = r'''
/* Page layout only: do not constrain the map to a second vertical viewport. */
.kit-host .page-topbar{position:sticky;top:0;z-index:30;align-self:start}
.kit-host .t63-page-map{height:auto;max-height:none;overflow:visible}
.kit-host .t63-map-tools{display:flow-root;position:sticky;top:var(--t63-top,56px);z-index:20;flex:none;background:var(--tq-card,#fff);border-radius:12px 12px 0 0}
.kit-host .t63-page-map>.t48-map-viewport{flex:none!important;height:auto;max-height:none}
.kit-host .t63-page-map .tq-canvas{flex:none;height:auto;max-height:none;overflow-x:auto;overflow-y:hidden;overscroll-behavior:auto}
@media(min-width:1001px){.kit-host .tq-main.with-detail>.tq-detail,.kit-host .tq-main.with-detail>.tq-splitter{top:calc(var(--t63-top,56px) + 16px);height:calc(100vh - var(--t63-top,56px) - 32px)}}
'''

PAGE_SCROLL_JS = r'''
  function t63PageTop(){return document.getElementById('page-topbar')?.getBoundingClientRect().height||56;}
  function t63SyncChrome(){document.documentElement.style.setProperty('--t63-top',t63PageTop()+'px');}
  function t63CanvasSize(canvas,original){
    const card=canvas.closest?.('.t63-page-map');if(!card)return original;
    // Keep the prior logical layout window, not the now content-sized element.
    // Otherwise ResizeObserver feeds model.height back into availableHeight and
    // changes the graph/test projection on every paint. No CSS height is fixed.
    const tools=card.querySelector('.t63-map-tools');
    return {...original,availableHeight:Math.max(0,Math.min(940,Math.max(600,innerHeight*.76))-(tools?.getBoundingClientRect().height||0)-(canvas.offsetHeight-canvas.clientHeight))};
  }
  function t63VisiblePosition(p,canvas){
    if(!p)return false;const r=canvas.getBoundingClientRect(),tools=canvas.closest('.t63-page-map')?.querySelector('.t63-map-tools');
    const top=t63PageTop()+(tools?.getBoundingClientRect().height||0)+8;
    return r.top+p.y-6>=top&&r.top+p.y+p.height+6<=innerHeight-16;
  }
  function t63RevealNode(node,center=false){
    node.scrollIntoView({block:'nearest',inline:'nearest'});
    const r=node.getBoundingClientRect(),tools=node.closest('.t63-page-map')?.querySelector('.t63-map-tools');
    const top=t63PageTop()+(tools?.getBoundingClientRect().height||0)+8,bottom=innerHeight-16;
    if(r.top<top||r.bottom>bottom){
      const delta=center?(r.top+r.bottom-top-bottom)/2:r.top<top?r.top-top:r.bottom-bottom;
      window.scrollBy({top:delta,behavior:'instant'});
    }
  }
'''
