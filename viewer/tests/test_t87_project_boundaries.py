"""Display-only boundary notices: execute the actual shared application JS, no browser/model."""
import json
from pathlib import Path
import shutil
import subprocess
import unittest
from viewer.diagnostic_explanations import DIAGNOSTIC_EXPLANATIONS_JS

ROOT = Path(__file__).resolve().parents[2]

class ProjectBoundaryViewTests(unittest.TestCase):
    def run_js(self, diagnostics, expression):
        source = (ROOT / 'viewer/ui.py').read_text()
        start = source.index('  function t87ProjectBoundaryNotice(){')
        end = source.index('  const byID', start)
        before = json.dumps(diagnostics)
        script = ('const diagnostics=' + before + '; const before=JSON.stringify(diagnostics);'
                  + r'''const escape=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));'''
                  + source[start:end] + DIAGNOSTIC_EXPLANATIONS_JS
                  + '\nconsole.log(JSON.stringify(' + expression + '));')
        node = shutil.which('node')
        self.assertIsNotNone(node, 'Qualified Node must be on the owned test PATH')
        result = subprocess.run([node, '-e', script], capture_output=True, text=True, check=True)
        return json.loads(result.stdout)

    def test_xml_notice_and_diagnostic_never_claim_zero_means_no_tables(self):
        data = self.run_js([{'code':'XML_SQL_NOT_PARSED','message':'SYNTHETIC_SQL_DO_NOT_DISPLAY'}],
                           '({html:t87ProjectBoundaryNotice(),unchanged:before===JSON.stringify(diagnostics)})')
        self.assertIn('该工程使用 XML Mapper，SQL 暂不解析，表关系缺失', data['html'])
        self.assertIn('#diagnostics', data['html'])
        self.assertNotIn('SYNTHETIC_SQL_DO_NOT_DISPLAY', data['html'])
        self.assertTrue(data['unchanged'])

    def test_missing_parent_is_neutral_not_a_claim_generator_was_executed(self):
        html = self.run_js([{'code':'CONTROLLER_PARENT_UNRESOLVED'}], 't87ProjectBoundaryNotice()')
        self.assertIn('可能来自构建生成代码或外部依赖', html)
        self.assertIn('静态分析无法识别其路由', html)

    def test_no_known_boundary_code_does_not_invent_a_warning(self):
        for diagnostics in ([], [{'code':'OTHER','message':'XML SQL'}]):
            self.assertEqual('', self.run_js(diagnostics, 't87ProjectBoundaryNotice()'))

    def test_actual_route_shows_one_notice_for_detail_diagnostics_and_tables(self):
        source = (ROOT / 'viewer/linked_ui.py').read_text()
        self.assertIn("if(!main.querySelector('[data-t87-project-boundaries]'))", source)
        self.assertIn("main.insertAdjacentHTML('afterbegin',boundary)", source)
        self.assertIn("else if(page==='tables')renderTables()", source)
        self.assertIn("else if(page==='diagnostics'){renderDiagnostics(id)", source)

if __name__ == '__main__':
    unittest.main()
