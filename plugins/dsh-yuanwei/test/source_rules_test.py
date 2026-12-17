import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

PLUGIN = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PLUGIN))
from feature_groups import plan


class SourceRules(unittest.TestCase):
    def test_example_entries_reach_groups(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            src = root / 'repo/src/main/java/demo'
            (src / 'web').mkdir(parents=True)
            sources = {
                'Web': '@org.springframework.web.bind.annotation.RestController\npublic @interface Web { String PREFIX = "/api"; }',
                'Task': 'public interface Task { void run(); }',
                'Worker': 'public @interface Worker {}',
                'Sync': '@Worker public class Sync implements Task { public void run() {} }',
                'web/Ping': '@demo.Web public class Ping { @org.springframework.web.bind.annotation.GetMapping("/ping") public void ping() {} }',
            }
            for name, body in sources.items():
                package = 'demo.web' if '/' in name else 'demo'
                (src / (name + '.java')).write_text(f'package {package};\n{body}\n', encoding='utf-8')
            commit = 'a' * 40
            output = root / 'graph.json'
            command = ['java', '-Dtraqen.workspace=' + str(root), '-jar', str(PLUGIN / 'runtime/traqen-java.jar'),
                       'index', '--repo-root', str(root / 'repo'), '--archive-commit', commit, '--all-methods',
                       '--discover-roots', '--no-config-values', '--framework-inference', '--out', str(output)]
            subprocess.run(command + ['--rules', str(PLUGIN / 'source-rules.example.json')], check=True)
            graph = json.loads(output.read_bytes())
            entries = [n for n in graph['nodes'] if n['kind'] == 'entrypoint']
            self.assertEqual(len(entries), 2, entries)
            self.assertIn('/api/ping', [n.get('path') for n in entries])
            result = plan({'index': graph, 'modelInput': {}, 'sourceCommit': commit}, root / 'repo', root, root,
                          force=True, verified_fingerprints={}, verified_facts={})
            self.assertGreaterEqual(result['groupCount'], 1)
            self.assertEqual(result['entryCount'], 2)
            subprocess.run(command[:-1] + [str(root / 'default.json')], check=True)
            default = json.loads((root / 'default.json').read_bytes())
            self.assertFalse(any(n['kind'] == 'entrypoint' for n in default['nodes']))
            default['nodes'].append({'id': 'test-only', 'kind': 'entrypoint', 'sourceSet': 'test'})
            for force in (True, False):
                empty = plan({'index': default, 'modelInput': {}, 'sourceCommit': commit}, root / 'repo', root, root,
                             force=force, verified_fingerprints={}, verified_facts={})
                self.assertEqual((empty['estimatedCalls'], empty['diagnostic']), (0, 'NO_ENTRYPOINTS'))
