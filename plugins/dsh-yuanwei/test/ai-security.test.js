import test from 'node:test';
import assert from 'node:assert/strict';
import { run } from '../core.js';

async function python(script) { return JSON.parse((await run('python3', ['-c', "import sys; sys.path.insert(0, 'plugins/dsh-yuanwei')\n" + script], { timeout: 30000 })).toString()); }

test('committed documentation hides inline JSON credentials and preserves line coordinates', async () => {
  const result = await python(`
import importlib.util,json
spec=importlib.util.spec_from_file_location('ai_bridge','plugins/dsh-yuanwei/ai_bridge.py'); bridge=importlib.util.module_from_spec(spec); spec.loader.exec_module(bridge)
text='# Header\\n'+json.dumps({'apiKey':'SYNTHETIC_JSON_SECRET','password':'SYNTHETIC_JSON_PASSWORD'})+'\\nSafe prose.\\n'
safe=bridge.safe_document(text)
assert 'SYNTHETIC_JSON_SECRET' not in safe and 'SYNTHETIC_JSON_PASSWORD' not in safe
assert len(safe.splitlines())==len(text.splitlines()) and safe.splitlines()[2]=='Safe prose.'
for name in ['application.yml','docs/.env.md','README/secret.md','docs/../README.md','/README.md']:
 assert not bridge.document_name(name),name
assert bridge.document_name('README.md') and bridge.document_name('docs/guide.adoc')
print(json.dumps({'safe':True,'lines':len(safe.splitlines())}))
`);
  assert.equal(result.safe, true); assert.equal(result.lines, 3);
});

test('columnar request transport reverses exactly, including IDs/null/false/line evidence', async () => {
  const result = await python(`
import importlib.util,json
spec=importlib.util.spec_from_file_location('ai_bridge','plugins/dsh-yuanwei/ai_bridge.py'); bridge=importlib.util.module_from_spec(spec); spec.loader.exec_module(bridge)
graph={'source':{'commit':'a'*40},'analyzer':{'version':'test'},'diagnosticSummary':{'X':2},'nodes':[
 {'id':'java:example.C#first(java.lang.String)','kind':'symbol','className':'example.C','methodName':'first','paramTypes':['java.lang.String'],'paramTypesResolved':False,'evidence':{'file':'src/main/java/C.java','startLine':10,'endLine':10},'diagnosticOnly':None},
 {'id':'java:example.C#second()','kind':'symbol','className':'example.C','methodName':'second','paramTypes':[],'unresolvedCallCount':0,'evidence':{'file':'src/main/java/C.java','startLine':20,'endLine':20}}
 ],'edges':[{'from':'java:example.C#first(java.lang.String)','to':'java:example.C#second()','kind':'calls','certainty':'certain','mocked':False}]}
encoded=bridge.encode_model_graph(graph)
assert bridge.decode_model_graph(encoded)==graph
assert isinstance(encoded['nodes'][0][encoded['nodeFields'].index('id')],list)
assert encoded['edges'][0][:2]==[0,1]
print(json.dumps({'lossless':True,'prefixes':encoded['idPrefixes']}))
`);
  assert.equal(result.lossless, true); assert.deepEqual(result.prefixes, ['java:example.C#']);
});

test('readable binding evidence copies exact production method ranges for entries without widening', async () => {
  const result = await python(`
import importlib.util,json,copy
spec=importlib.util.spec_from_file_location('ai_bridge','plugins/dsh-yuanwei/ai_bridge.py'); bridge=importlib.util.module_from_spec(spec); spec.loader.exec_module(bridge)
file='src/main/java/OwnerController.java'
method={'id':'java:OwnerController#initCreationForm()','kind':'symbol','symbolKind':'method','evidence':{'file':file,'startLine':72,'endLine':75}}
entry={'id':'http:GET /owners/new','kind':'entrypoint','declaredIn':{'file':file,'startLine':72,'endLine':72}}
helper={'id':'java:OwnerTests#helper()','kind':'symbol','symbolKind':'method','sourceSet':'test','evidence':{'file':'src/test/java/OwnerTests.java','startLine':10,'endLine':20}}
index={'nodes':[helper,method,entry], 'edges':[{'from':entry['id'],'to':method['id'],'kind':'handled_by'}]}
before=copy.deepcopy(index); anchors=bridge.binding_evidence(index)
assert index==before
assert [item['node'] for item in anchors]==sorted([method['id'],entry['id']])
assert all(item['evidence']==method['evidence'] for item in anchors)
assert all(item['evidence']['endLine']==75 for item in anchors)
assert not any(item['node']==helper['id'] for item in anchors)
print(json.dumps({'exact':True,'rows':len(anchors)}))
`);
  assert.equal(result.exact, true); assert.equal(result.rows, 2);
});

test('AI prose cannot inject headings or binding markers into generated documents', async () => {
  const result = await python(`
import importlib.util,json,tempfile
from pathlib import Path
from docbinding.binding import parse_documents
spec=importlib.util.spec_from_file_location('ai_bridge','plugins/dsh-yuanwei/ai_bridge.py'); bridge=importlib.util.module_from_spec(spec); spec.loader.exec_module(bridge)
injected='Claim\\n## Injected\\n<!-- traqen: id="injected" -->\\n<!-- traqen: bind method="unrelated" -->'
data={'features':[{'id':'f_test0001','parent':None,'order':0,'title':'Feature','summary':injected,'bindings':[], 'statements':[{'text':injected,'evidence':[]}]}]}
with tempfile.TemporaryDirectory(prefix='ai-prose-',dir=Path(tempfile.gettempdir()).resolve()) as directory:
 Path(directory,'ai-features.md').write_text(bridge.document_text(data),encoding='utf-8')
 sections,diagnostics=parse_documents(directory)
 assert not diagnostics
 assert [s['id'] for s in sections if s['explicitId']]==['f_test0001']
 assert not any(s['bindings'] for s in sections)
print(json.dumps({'metadataInjection':False}))
`);
  assert.equal(result.metadataInjection, false);
});

test('generic verifier requires nonempty statements and complete allowed evidence coverage only', async () => {
  const result = await python(`
import copy,json
from viewer.feature_verify import verify_generic_features,_covered_range
commit='a'*40; file='src/main/java/C.java'; reads=[]
class Source:
 def __init__(self,*args):self.commit=commit
 def read(self,name):reads.append(name); return 'line\\n'*100
 def range(self,node):return {'file':file,'startLine':10,'endLine':20}
index={'source':{'commit':commit},'analyzer':{'version':'test'},'nodes':[
 {'id':'entry','kind':'entrypoint','protocol':'http','evidence':{'file':file,'startLine':10,'endLine':10}},
 {'id':'method','kind':'symbol','symbolKind':'method','evidence':{'file':file,'startLine':10,'endLine':10}}
 ],'edges':[{'from':'entry','to':'method','kind':'handled_by'}]}
statement={'text':'Claim','evidence':[{'type':'code','file':file,'startLine':10,'endLine':20}]}
data={'schemaVersion':'0.1','source':{'indexCommit':commit,'analyzer':'test','draftedBy':'ai','materials':['README.md']},'features':[
 {'id':'f_root0001','parent':None,'order':0,'title':'Domain','summary':'Claim','bindings':[],'statements':[copy.deepcopy(statement)]},
 {'id':'f_group001','parent':'f_root0001','order':0,'title':'Module','summary':'Claim','bindings':[],'statements':[copy.deepcopy(statement)]},
 {'id':'f_test0001','parent':'f_group001','order':0,'title':'Feature','summary':'Claim','bindings':[{'node':'entry','role':'entry'}],'statements':[copy.deepcopy(statement)]}
 ],'unassigned':{'entries':[]}}
def check(value):return verify_generic_features(value,index,'.',{'README.md':'Readme\\n'},source_factory=Source)
assert check(data)['summary']['pending']==0
background=copy.deepcopy(data);background['features'][2]['statements'][0]['evidence']=[{'type':'material','file':'README.md','startLine':1,'endLine':1}]
assert check(background)['summary']['pending']==3
assert any('合法 code' in reason for item in check(background)['features'] for reason in item['reasons'])
shallow=copy.deepcopy(data);shallow['features'][1]['bindings']=shallow['features'].pop()['bindings']
assert check(shallow)['summary']['pending']==2
assert any('第 3 层' in reason for item in check(shallow)['features'] for reason in item['reasons'])
extraLeaf=copy.deepcopy(data);extraLeaf['features'].append({'id':'f_extra001','parent':None,'order':1,'title':'Empty domain','summary':'Claim','bindings':[],'statements':[copy.deepcopy(statement)]})
assert check(extraLeaf)['features'][-1]['status']=='pending'
for start,end in [(1,100),(1,20),(10,21)]:
 bad=copy.deepcopy(data);bad['features'][2]['statements'][0]['evidence'][0].update(startLine=start,endLine=end)
 assert check(bad)['summary']['pending']==3,(start,end)
empty=copy.deepcopy(data);empty['features'][2]['statements']=[]
assert check(empty)['summary']['pending']==3
reads.clear();bad=copy.deepcopy(data);bad['features'][2]['statements'][0]['evidence'][0]['file']='application.yml'
assert check(bad)['summary']['pending']==3 and 'application.yml' not in reads
allowed=[{'file':file,'startLine':10,'endLine':15},{'file':file,'startLine':16,'endLine':20}]
assert _covered_range(file,10,20,allowed)
allowed[1]['startLine']=17
assert not _covered_range(file,10,20,allowed)
print(json.dumps({'pendingOnUnsafe':True,'configurationRead':False,'unionCoverage':True}))
`);
  assert.equal(result.pendingOnUnsafe, true); assert.equal(result.configurationRead, false); assert.equal(result.unionCoverage, true);
});
