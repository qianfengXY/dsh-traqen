"""8317 carrier for the same progress view used by the DSH React client.

8317 is a static viewer: real data here is an explicitly timestamped read-only
metadata snapshot. Playback is separately labelled synthetic, never a provider
or a workspace analysis API.
"""
import json
import re
from pathlib import Path


def site_document(root):
    root = Path(root)
    def read(name, default):
        target = root / 'results' / 'T76' / name
        return json.loads(target.read_text()) if target.is_file() else default
    data = {'snapshots': read('workspaces.json', {'workspaces': []}),
            'fixtures': read('fixtures.json', {'cases': {}, 'runs': []})}
    packed = json.dumps(data, ensure_ascii=False, separators=(',', ':'))
    for char, escaped in (('&', '\\u0026'), ('<', '\\u003c'), ('>', '\\u003e'),
                          ('\u2028', '\\u2028'), ('\u2029', '\\u2029')):
        packed = packed.replace(char, escaped)
    source = Path(__file__).with_name('analysis_progress.js').read_text()
    bootstrap = r"""
const data=JSON.parse(document.querySelector('#progress-data').textContent),select=document.querySelector('#workspace'),mode=document.querySelector('#mode'),notice=document.querySelector('#playback-notice');
for(const w of data.snapshots.workspaces){const option=document.createElement('option');option.value=w.id;option.textContent=w.title;select.append(option);}
let current,fixture=false,timer,view;
function action(kind,value){
 if(!fixture){notice.textContent='只读状态快照；此站点不会执行分析、修改设置或调用模型。';return;}
 if(kind==='stop'){current.status.analysis.state='cancelled';current.status.analysis.finishedAt=current.status.analysis.startedAt+current.status.analysis.elapsedMs;current.status.analysis.progress.state='cancelled';current.status.analysis.progress.stages.forEach(s=>{if(s.state==='running'){s.state='cancelled';s.finishedAt=current.status.analysis.finishedAt;}});current.status.analysis.progress.groups.forEach(g=>{if(!['passed','cached'].includes(g.status))g.status='cancelled';});clearInterval(timer);}
 else if(kind==='auto')current.status.autoIncrementalUpdate=value;
 else if(kind==='reason'){view.setState({tab:'current'});notice.textContent='Fixture 原因示例；未执行任何操作';return;}
 else{notice.textContent='Fixture 操作；真实 DSH 复用既有确认、停止和失败组重试入口。';return;}
 paint();
}
function closeProgress(){document.querySelector('#t76-progress-route a[href="/"]')?.click();}
window.addEventListener('keydown',e=>{const page=document.querySelector('#t76-progress-route');if(page&&!page.hidden&&TraqenAnalysisProgress.canClose(e)){e.preventDefault();closeProgress();}},true);
function paint(){view.update({close:closeProgress,status:current.status,runs:fixture?data.fixtures.runs:current.runs,estimate:current.estimate??null,readOnly:!fixture,onAction:action});}
function load(){
 clearInterval(timer);fixture=mode.value!=='snapshot';
 const w=data.snapshots.workspaces.find(w=>w.id===select.value)??{status:{},runs:[]};
 current=fixture?{status:structuredClone(mode.value==='live'?data.fixtures.live:data.fixtures.cases[mode.value]?.status??w.status),estimate:w.estimate}:structuredClone(w);
 notice.textContent=fixture?'FIXTURE 模拟回放 · 不是真实运行、不会写工作区或调用模型':'只读状态快照 · '+(data.snapshots.capturedAt??'暂无数据')+' · 历史仅从新版本开始记录';
 paint();
 if(mode.value==='live')timer=setInterval(()=>{current.status.analysis.elapsedMs+=1000;current.status.analysis.progress.elapsedMs=current.status.analysis.elapsedMs;current.status.analysis.progress.percent=Math.min(95,current.status.analysis.progress.percent+1);paint();},1000);
}
view=TraqenAnalysisProgress.mount(document.querySelector('#progress-root'),{status:{},runs:[],readOnly:true,onAction:action});select.onchange=load;mode.onchange=load;load();
window.__t76Fixture={load(modeValue){mode.value=modeValue;load();},view, get current(){return current;}, get fixture(){return fixture;}};
"""
    return ('<!doctype html><html lang="zh-CN"><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width,initial-scale=1">'
            '<title>分析进度 · 按图寻源</title><style>body{margin:0;background:#f4f5f7}'
            '.progress-carrier{padding:10px 24px;display:flex;gap:16px;flex-wrap:wrap;align-items:center;font:13px system-ui;color:#333;background:#fff;border-bottom:1px solid #ddd}'
            '.progress-carrier select{font:inherit;padding:5px}#playback-notice{color:#665228}'
            '@media(prefers-color-scheme:dark){body{background:#20242b}.progress-carrier{background:#292e37;color:#e9edf5;border-color:#454c58}#playback-notice{color:#f2cb86}.progress-carrier select{background:#292e37;color:#e9edf5}}</style>'
            '<body><div class="progress-carrier"><a href="/">返回图谱</a>'
            '<label>工作区 <select id="workspace"></select></label>'
            '<label>数据 <select id="mode"><option value="snapshot">既有工作区只读快照</option>'
            '<option value="live">Fixture · 当前运行</option><option value="success">Fixture · 成功全量</option>'
            '<option value="failed">Fixture · 失败增量</option><option value="partial">Fixture · 部分成功增量</option></select></label>'
            '<span id="playback-notice"></span></div><main id="progress-root"></main>'
            '<script id="progress-data" type="application/json">'+packed+'</script>'
            '<script>'+source+'</script><script>'+bootstrap+'</script></body></html>\n').encode('utf-8')


def attach_progress(html, root):
    """Add a hash route to the existing root; no server restart/new allowlist.

    Keep graph markup/data intact. The opaque view owns its own scroll element;
    opening/closing it doesn't replace the graph or its preserved preferences.
    """
    page = site_document(root).decode('utf-8')
    markup = re.search(r'<body>(.*?)<script id="progress-data"', page, re.S).group(1)
    data = re.search(r'<script id="progress-data"[^>]*>(.*?)</script>', page, re.S).group(1)
    source, bootstrap = re.findall(r'<script>(.*?)</script>', page, re.S)
    style = re.search(r'<style>(.*?)</style>', page, re.S).group(1)
    style = style.replace('body{margin:0;background:#f4f5f7}', '').replace('body{background:#20242b}', '')
    def literal(value):
        return json.dumps(value, ensure_ascii=True).replace('<', '\\u003c').replace('>', '\\u003e').replace('&', '\\u0026')
    script = r"""
(()=>{let overlay,previous=location.hash==='#analysis-progress'?'':location.hash,showing=false,graphReady=location.hash!=='#analysis-progress',savedOverflow=document.body.style.overflow;
const entry=document.createElement('a');entry.id='t76-open-progress';entry.href='#analysis-progress';entry.textContent='分析进度';
entry.onclick=e=>{e.preventDefault();e.stopImmediatePropagation();previous=location.hash;graphReady=true;history.pushState(null,'','#analysis-progress');update();};
// The owned top bar recreates its navigation on subject changes. Reattach this
// site-only entry without altering the kit or adding it to plugin graph HTML.
function ensureEntry(){const nav=document.querySelector('#navigation');if(nav&&!nav.querySelector('#t76-open-progress'))nav.append(entry);}
new MutationObserver(ensureEntry).observe(document.body,{childList:true,subtree:true});ensureEntry();
function initialize(){
 overlay=document.createElement('div');overlay.id='t76-progress-route';overlay.style.cssText='position:fixed;inset:0;z-index:30000;overflow:auto;background:#f4f5f7';
 overlay.innerHTML=MARKUP;const json=document.createElement('script');json.id='progress-data';json.type='application/json';json.textContent=DATA;overlay.append(json);
 const style=document.createElement('style');style.textContent=STYLE;overlay.append(style);document.body.append(overlay);
 (()=>{BOOTSTRAP})();
 overlay.querySelector('a[href="/"]').onclick=e=>{e.preventDefault();e.stopImmediatePropagation();if(graphReady){history.replaceState(null,'',previous||location.pathname+location.search);update();}else location.hash=previous||'#functions';};
}
function update(){const open=location.hash==='#analysis-progress';if(open&&!showing)savedOverflow=document.body.style.overflow;if(open&&!overlay)initialize();if(overlay)overlay.hidden=!open;document.body.style.overflow=open?'hidden':savedOverflow;if(!open){previous=location.hash;graphReady=true;}showing=open;}
// Capture this one carrier route before the existing graph router: a progress
// visit must not render a missing graph page or reset selection/detail/depth.
window.addEventListener('hashchange',event=>{if(location.hash==='#analysis-progress'||showing&&location.hash===previous&&graphReady){event.stopImmediatePropagation();update();}},true);
window.addEventListener('hashchange',update);update();
})();
""".replace('MARKUP', literal(markup)).replace('DATA', literal(data)).replace('STYLE', literal(style)).replace('BOOTSTRAP', bootstrap)
    addition = '<script id="t76-shared-progress">'+source+'</script><script>'+script+'</script>'
    output = html.decode('utf-8')
    position = output.rfind('</body>')
    if position < 0:
        raise ValueError('Missing root document body')
    return (output[:position]+addition+output[position:]).encode('utf-8')
