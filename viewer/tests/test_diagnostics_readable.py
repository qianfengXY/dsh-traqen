"""T59 focused source-only diagnostic rendering contracts (no browser/model)."""
import json
import shutil
import subprocess
import unittest

from viewer.content_detail import CONTENT_DETAIL_JS
from viewer.detail_ui import DETAIL_CSS, DETAIL_JS
from viewer.diagnostic_explanations import DIAGNOSTIC_EXPLANATIONS_JS
from viewer.unresolved_calls import UNRESOLVED_CALLS_JS


FILE = 'src/main/java/example/PetController.java'
METHOD = 'java:example.PetController#isDuplicatePetNameViolation(DataIntegrityViolationException)'
CALLER = 'java:example.PetController#processCreationForm()'
TARGET = 'java:example.Pet#name()'
EV = {'file': FILE, 'startLine': 3, 'endLine': 5}
CALL = {'code': 'CALL_UNRESOLVED', 'expression': 'ex.getMostSpecificCause()',
        'message': 'Method call could not be resolved.', 'reason': 'SYMBOL_UNSOLVED',
        'sourceMethod': METHOD, 'evidence': {'file': FILE, 'startLine': 4, 'endLine': 4},
        'category': 'unknown', 'filled': False}
PARAM = {'code': 'PARAM_TYPE_UNRESOLVED', 'message': 'Method parameter type could not be resolved.',
         'evidence': EV}


def fixture():
    def edge(target, **extra):
        return dict({'from': METHOD, 'to': target, 'kind': 'calls', 'certainty': 'certain',
                     'origin': 'derived', 'evidence': CALL['evidence']}, **extra)
    return {'nodes': [
        {'id': METHOD, 'kind': 'symbol', 'methodName': 'isDuplicatePetNameViolation',
         'paramTypes': ['DataIntegrityViolationException'], 'evidence': EV,
         'unresolvedCalls': [CALL]},
        {'id': CALLER, 'kind': 'symbol', 'methodName': 'processCreationForm',
         'evidence': {'file': FILE, 'startLine': 1, 'endLine': 2}},
        {'id': TARGET, 'kind': 'symbol', 'methodName': 'name'}],
        'edges': [dict(edge(METHOD), **{'from': CALLER}), edge(TARGET),
                  edge('ambiguous', certainty='ambiguous'), edge('mocked', mocked=True),
                  edge('reachable', kind='function_depends_on'), edge('unresolved', certainty='unresolved'),
                  edge('ai', origin='ai'), edge('document', origin='document')]}


@unittest.skipUnless(shutil.which('node'), 'Node.js is required for embedded-JS contracts')
class ReadableDiagnosticsTests(unittest.TestCase):
    def run_js(self, expression, extra=''):
        setup = r'''
const escape=value=>String(value??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const byID=new Map(payload.index.nodes.map(n=>[n.id,n]));
const nodeLink=id=>'<a data-node="'+escape(id)+'">'+escape(id)+'</a>';
const evidenceButton=(ev,label='源码')=>'<button data-source="'+escape(ev.file)+'" data-start="'+ev.startLine+'" data-end="'+(ev.endLine||ev.startLine)+'">'+label+' L'+ev.startLine+'</button>';
const evidenceRow=ev=>ev?.file?evidenceButton(ev):'';
const kitDetailSourceLink=ev=>({label:ev.file+':'+ev.startLine});
'''
        source = '\n'.join(['void processCreationForm() {', '  isDuplicatePetNameViolation(ex); }',
                            'boolean isDuplicatePetNameViolation(DataIntegrityViolationException ex) {',
                            '  return ex.getMostSpecificCause() != null; // 原始代码', '}'])
        script = ('const payload=' + json.dumps({'index': fixture()}) + ';\nconst sources='
                  + json.dumps({FILE: source}) + ';\nconst call=' + json.dumps(CALL)
                  + ';\nconst param=' + json.dumps(PARAM) + ';\nconst method=' + json.dumps(METHOD) + ';\n'
                  + setup + UNRESOLVED_CALLS_JS + DIAGNOSTIC_EXPLANATIONS_JS + extra
                  + '\nconsole.log(JSON.stringify(' + expression + '));')
        # Keep the complete contract script off Windows' bounded command line.
        result = subprocess.run(['node', '-'], input=script, capture_output=True,
                                text=True, encoding='utf-8', check=True)
        return json.loads(result.stdout)

    def test_petclinic_two_diagnostics_are_human_readable_with_raw_source(self):
        result = self.run_js('[t59DiagnosticHTML(param,[method]),t59DiagnosticHTML(call,[method])]')
        self.assertIn('参数类型 DataIntegrityViolationException', result[0])
        self.assertIn('不能据此认定来自依赖库', result[0])
        self.assertIn('PARAM_TYPE_UNRESOLVED', result[0])
        self.assertIn('ex.getMostSpecificCause()', result[1])
        self.assertIn('CALL_UNRESOLVED', result[1])
        self.assertIn('4    return ex.getMostSpecificCause() != null; // 原始代码', result[1])
        self.assertIn('data-start="4"', result[1])
        self.assertIn('Method call could not be resolved.', result[1])
        self.assertIn('未确认：此处调用的具体目标', result[1])

    def test_confirmed_relations_are_only_actual_certain_non_mock_direct_edges(self):
        result = self.run_js('t59DiagnosticHTML(call,[method])')
        self.assertIn('被调用：', result)
        self.assertIn(CALLER, result)
        self.assertIn(TARGET, result)
        self.assertIn('确定 · 代码解析', result)
        self.assertIn('关系源码 L4', result)
        for forbidden in ('data-node="ambiguous"', 'data-node="mocked"', 'data-node="reachable"', 'data-node="unresolved"', 'data-node="ai"', 'data-node="document"'):
            self.assertNotIn(forbidden, result)

    def test_source_association_is_not_presented_as_incoming_call(self):
        result = self.run_js('t59DiagnosticOwners(param,[method,' + json.dumps(CALLER) + '])')
        self.assertEqual([METHOD], result)
        self.assertEqual([], self.run_js('t59DiagnosticOwners({...param,evidence:{file:"other.java",startLine:3,endLine:5}},[method])'))

    def test_missing_or_external_does_not_automatically_mean_library(self):
        result = self.run_js('[t59DiagnosticExplanation({...call,category:"external"}),t59DiagnosticExplanation({...call,category:"library"})]')
        self.assertIn('来源也尚不明确', result[0])
        self.assertNotIn('归为库调用', result[0])
        self.assertIn('索引将其归为库调用', result[1])

    def test_generated_framework_and_filled_impacts_stay_distinct(self):
        result = self.run_js('[t59DiagnosticImpact({...call,category:"generated"}),t59DiagnosticImpact({...call,category:"framework",filled:true}),t59DiagnosticImpact({...call,category:"wrapper"})]')
        self.assertIn('可能漏画', result[0])
        self.assertIn('已补线', result[1])
        self.assertIn('不计作业务漏线', result[2])

    def test_expression_is_full_escaped_and_not_executable_html(self):
        expression = '<img src=x onerror=alert(1)>("' + '长' * 150 + '")\nnext()'
        result = self.run_js('t59DiagnosticHTML({...call,expression:' + json.dumps(expression) + '},[method])')
        self.assertIn('&lt;img src=x onerror=alert(1)&gt;', result)
        self.assertIn('长' * 150, result)
        self.assertIn('next()', result)
        self.assertNotIn('<img', result)
        self.assertNotIn('…', result)

    def test_unknown_code_missing_evidence_and_no_edges_remain_conservative(self):
        result = self.run_js('t59DiagnosticHTML({code:"NEW_CODE",message:"Raw reason"},[])')
        self.assertIn('此处静态分析尚未完成确认', result)
        self.assertIn('源码未嵌入或行号无效', result)
        self.assertIn('不代表不存在', result)
        self.assertIn('Raw reason', result)

    def test_unresolved_click_section_marker_and_full_expression_survive(self):
        start = CONTENT_DETAIL_JS.index('  function kitDetailUnresolvedCalls(')
        end = CONTENT_DETAIL_JS.index('  function kitDetailModel(', start)
        result = self.run_js('kitDetailUnresolvedCalls([method])', CONTENT_DETAIL_JS[start:end])
        self.assertTrue(result['t47UnresolvedCalls'])
        self.assertEqual('text', result['kind'])
        self.assertNotIn('columns', result)
        self.assertEqual(CALL['expression'], result['rows'][0]['expression'])
        self.assertIn('未确认', result['rows'][0]['explanation'])
        self.assertIn('只有未知计入节点 ?N', result['note'])

    def test_rendering_never_mutates_index(self):
        self.assertTrue(self.run_js('(function(){const before=JSON.stringify(payload.index);t59DiagnosticHTML(call,[method]);return before===JSON.stringify(payload.index);})()'))

    def test_t84_same_file_code_and_line_merge_without_losing_raw_reasons_or_graph_facts(self):
        extra = 'const diagnostics=[call,{...call,message:"Second parser pass",reason:"SECOND_PASS"},param,{...call,evidence:{...call.evidence,startLine:5,endLine:5}}];'
        result = self.run_js('(function(){const before=JSON.stringify([payload.index,diagnostics]);const rows=t84DiagnosticRows([0,1,2,3]);const html=t59DiagnosticHTML(rows[0].d,[method]);return {rows:rows.length,indices:rows[0].indices,html,unchanged:before===JSON.stringify([payload.index,diagnostics])};})()', extra)
        self.assertEqual(3, result['rows'])
        self.assertEqual([0,1], result['indices'])
        self.assertTrue(result['unchanged'])
        self.assertIn('Second parser pass', result['html'])
        self.assertIn('SECOND_PASS', result['html'])
        self.assertNotIn('Second parser pass', result['html'].split('<details class="t59-diagnostic-raw">')[0])
        self.assertIn('原始分析说明', result['html'])

    def test_embedded_js_compiles_and_boundary_copy_only_hides_config_values(self):
        self.run_js('true', '\nnew Function(' + json.dumps(CONTENT_DETAIL_JS) + ');')
        self.assertIn('仅配置取值隐藏', CONTENT_DETAIL_JS)
        self.assertNotIn('源码字面量：插件版暂不展示', DETAIL_JS)
        self.assertIn('Java 源码与方法签名正常展示', DETAIL_JS)
        self.assertIn('white-space:pre-wrap', DETAIL_CSS)


if __name__ == '__main__':
    unittest.main()
