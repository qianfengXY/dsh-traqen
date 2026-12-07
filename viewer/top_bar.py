"""Page-owned top-bar metadata and routing; design-kit output stays untouched."""
from pathlib import PurePosixPath


def top_bar_metadata(payload):
    """Project the same build facts into the page and version receipt."""
    index = payload.get('index', {})
    source = index.get('source', {})
    repo = str(source.get('repo') or '').replace('\\', '/').rstrip('/')
    name = repo.rsplit('/', 1)[-1].removesuffix('.git')
    supplied = payload.get('topBar')
    labels = supplied.get('moduleLabels', {}) if isinstance(supplied, dict) else {}
    modules = []
    for root in source.get('scanRoots', []):
        root = str(root).replace('\\', '/')
        module = '' if root.startswith('src/') else PurePosixPath(root.split('/src/', 1)[0]).name
        label = labels.get(module, module) if isinstance(labels, dict) else module
        if isinstance(label, str) and label and label not in modules:
            modules.append(label)
    report = payload.get('evidenceCheck')
    counts = report.get('counts') if isinstance(report, dict) else None
    counts = counts if isinstance(counts, dict) else {}
    evidence = ({key: counts[key] for key in ('passed', 'total')}
                if all(type(counts.get(key)) is int and counts[key] >= 0
                       for key in ('passed', 'total')) else None)
    project = {'name': name, 'module': '、'.join(modules),
               'commit': str(source.get('commit') or '')[:7]}
    # Deployment and plugin builders supply real local roots; never infer them
    # from a repository URL, scan-root prefix, browser URL or historical cache.
    supplied = payload.get('topBar')
    roots = supplied.get('projectPaths', {}) if isinstance(supplied, dict) else {}
    if isinstance(roots, dict) and all(isinstance(roots.get(key), str) and roots[key]
                                       for key in ('sourceRoot', 'cacheRoot')):
        project['paths'] = [{'label': '分析目录', 'value': roots['sourceRoot']},
                            {'label': '结果存放', 'value': roots['cacheRoot']}]
    return {
        'project': project,
        'evidence': evidence,
        'analyzer': index.get('analyzer', {}).get('version', ''),
    }


TOP_BAR_JS = r'''
  const kitTopBarData=@@TOP_BAR@@;
  const kitTopBarTabs=[
    {key:'functions',label:'功能浏览',href:'#functions'},
    {key:'graph',label:'关系图谱',href:'#graph'},
    {key:'docs',label:'参考材料',href:'#docs'},
    {key:'diagnostics',label:'诊断',href:'#diagnostics'}
  ];
  function kitScrollEvidence(){
    const target=$('#evidence-check');if(!target)return;
    target.scrollIntoView({block:'start'});
    window.scrollBy(0,-legacyBar.getBoundingClientRect().height);
  }
  function kitRenderTopBar(page){
    const active=['doc','material'].includes(page)?'docs':(['graph','docs','diagnostics'].includes(page)?page:'functions');
    document.querySelectorAll('link[rel~="icon"]:not([data-tq])').forEach(link=>link.remove());
    const {paths,...project}=kitTopBarData.project||{};
    const bar=TraqenKit.renderTopBar(legacyBar,{...kitTopBarData,project,
      brand:'按图寻源',tagline:'从业务读起，到源码求证',homeHref:'#functions',tabs:kitTopBarTabs,active});
    if(paths?.length){
      const box=document.createElement('details');box.className='t80-project-paths';
      const summary=document.createElement('summary');summary.textContent='工作区路径';summary.title=paths.map(p=>p.label+'：'+p.value).join('\n');box.append(summary);
      const panel=document.createElement('div');panel.className='t80-path-panel';
      for(const p of paths){
        const row=document.createElement('div'),label=document.createElement('b'),value=document.createElement('code'),copy=document.createElement('button');
        label.textContent=p.label;value.textContent=p.value;copy.type='button';copy.textContent='复制';copy.setAttribute('aria-label','复制'+p.label);
        copy.addEventListener('click',async()=>{try{await navigator.clipboard.writeText(p.value);copy.textContent='已复制';}catch(_){copy.textContent='复制失败，请手动复制';}});
        row.append(label,value,copy);panel.append(row);
      }
      box.append(panel);bar.append(box);
    }
    const nav=bar.querySelector('nav');nav.id='navigation';
    [...nav.children].forEach((link,i)=>{link.dataset.nav=kitTopBarTabs[i].key;});
    const chip=bar.querySelector('.tq-tb-chip:not(.ver)');
    if(chip){
      // Only add navigation semantics: keep the kit span and all its styles.
      chip.setAttribute('role','link');chip.tabIndex=0;
      const jump=()=>{
        if(location.hash==='#diagnostics?section=evidence-check')kitScrollEvidence();
        else location.hash='#diagnostics?section=evidence-check';
      };
      chip.addEventListener('click',jump);
      chip.addEventListener('keydown',event=>{if(event.key==='Enter'){event.preventDefault();jump();}});
    }
  }
'''
