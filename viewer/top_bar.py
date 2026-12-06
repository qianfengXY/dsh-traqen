"""Page-owned top-bar metadata and routing; design-kit output stays untouched."""
from pathlib import PurePosixPath


# UI translations are keyed by the actual scanned module, not the current site.
MODULE_LABELS = {'pay': '支付模块'}


def top_bar_metadata(payload):
    """Project the same build facts into the page and version receipt."""
    index = payload.get('index', {})
    source = index.get('source', {})
    repo = str(source.get('repo') or '').rstrip('/')
    name = repo.rsplit('/', 1)[-1].removesuffix('.git')
    modules = []
    for root in source.get('scanRoots', []):
        module = PurePosixPath(root.split('/src/', 1)[0]).name
        key = module.removeprefix('yudao-module-')
        label = MODULE_LABELS.get(key, module)
        if label and label not in modules:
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
    const bar=TraqenKit.renderTopBar(legacyBar,{...kitTopBarData,
      brand:'按图寻源',tagline:'从业务读起，到源码求证',homeHref:'#functions',tabs:kitTopBarTabs,active});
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
