"""Static integration checks: no bridge entry point, model, Java or large file run."""
import ast
import json
from pathlib import Path
import unittest

PACKAGE = Path(__file__).resolve().parents[1]


def function(file, name):
    tree = ast.parse((PACKAGE / file).read_text())
    return next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == name)


class CodeIndexConsumersTest(unittest.TestCase):
    def test_authorized_code_paths_keep_owned_readers_and_attested_input_routes(self):
        # Prepare now retains an immutable raw-byte attestation; group consumers
        # resolve the fixed, digest-bound input reference instead of reparsing raw
        # and accepting a separately supplied projection. Neither may fall back
        # to the generic JSON reader.
        consumers = [('ai_bridge.py', 'prepare', 'RawIndex'),
                     ('ai_bridge.py', 'render', 'read_owned_code_index'),
                     ('ai_bridge.py', 'refresh_saved', 'read_owned_code_index'),
                     ('analysis_bridge.py', '_verify', 'read_owned_code_index'),
                     ('group_bridge.py', 'main', 'read_input_index'),
                     ('pending_projection.py', 'main', 'read_owned_code_index')]
        def call_name(call):
            return call.func.id if isinstance(call.func, ast.Name) else getattr(call.func, 'attr', '')
        for file, name, expected in consumers:
            with self.subTest(file=file, function=name):
                calls = [n for n in ast.walk(function(file, name)) if isinstance(n, ast.Call)]
                readers = [n for n in calls if call_name(n) == expected]
                self.assertEqual(len(readers), 1)
                if expected == 'read_input_index':
                    self.assertEqual([ast.unparse(arg) for arg in readers[0].args], ['inputs'])
                    self.assertEqual({k.arg: ast.unparse(k.value) for k in readers[0].keywords},
                                     {'directory': 'index_path.parent', 'cache_root': 'cache',
                                      'source_commit': 'args.expected_commit'})
                else:
                    self.assertEqual(len(readers[0].args), 2)
                    self.assertEqual(ast.unparse(readers[0].args[1]), 'cache')
                    self.assertFalse(readers[0].keywords)
                for call in calls:
                    if call_name(call) == 'json_file':
                        self.assertNotIn(ast.unparse(call.args[0]), ('index_path', 'index_file'))
        owned = ast.parse((PACKAGE / 'owned_inputs.py').read_text())
        raw = next(n for n in owned.body if isinstance(n, ast.ClassDef) and n.name == 'RawIndex')
        init = next(n for n in raw.body if isinstance(n, ast.FunctionDef) and n.name == '__init__')
        attested = [n for n in ast.walk(init) if isinstance(n, ast.Call) and call_name(n) == '_read_attested_code_index']
        self.assertEqual(len(attested), 1)
        self.assertEqual([ast.unparse(a) for a in attested[0].args], ['path', 'cache'])
        reference_calls = [n for n in ast.walk(function('owned_inputs.py', 'read_input_index')) if isinstance(n, ast.Call)]
        self.assertEqual(len([n for n in reference_calls if call_name(n) == 'RawIndex']), 1)
        self.assertEqual(len([n for n in reference_calls if call_name(n) == 'read_owned_code_index']), 1,
                         'bounded legacy path must also use the owned reader')

    def test_generic_and_payload_budgets_are_unchanged(self):
        tree = ast.parse((PACKAGE / 'ai_bridge.py').read_text())
        constants = {n.targets[0].id: n.value for n in tree.body if isinstance(n, ast.Assign)
                     and len(n.targets) == 1 and isinstance(n.targets[0], ast.Name)}
        for name, expected in [('MAX_INDEX', '64 * 1024 * 1024'), ('MAX_FEATURES', '64 * 1024 * 1024'),
                               ('MAX_DOCUMENT', '256 * 1024'),
                               ('MAX_DOCUMENTS', '2 * 1024 * 1024')]:
            self.assertEqual(ast.unparse(constants[name]), expected)
        self.assertEqual(ast.unparse(function('ai_bridge.py', 'json_file').args.defaults[0]), 'MAX_INDEX')
        # Packed rendering moved to a duplicate-key rejecting owned stream reader,
        # not an enlarged generic json_file budget.
        render = function('analysis_bridge.py', 'render')
        calls = [n for n in ast.walk(render) if isinstance(n, ast.Call)
                 and isinstance(n.func, ast.Name) and n.func.id == 'read_artifact']
        self.assertEqual(len(calls), 1)
        self.assertEqual(ast.unparse(calls[0].args[1]), 'cache')
        bridge_tree = ast.parse((PACKAGE / 'analysis_bridge.py').read_text())
        budget = next(n.value for n in bridge_tree.body if isinstance(n, ast.Assign)
                      and any(isinstance(t, ast.Name) and t.id == 'ARTIFACT_BUDGET' for t in n.targets))
        self.assertEqual(ast.unparse(budget), '256 * 1024 * 1024')
        bounded = [n for n in ast.walk(function('analysis_bridge.py', 'read_artifact')) if isinstance(n, ast.Call)
                   and isinstance(n.func, ast.Name) and n.func.id == '_text']
        self.assertEqual(len(bounded), 1)
        self.assertEqual([ast.unparse(a) for a in bounded[0].args], ['path', 'cache', 'ARTIFACT_BUDGET'])
        group = function('group_bridge.py', 'main')
        budgets = [ast.unparse(n.args[1]) for n in ast.walk(group) if isinstance(n, ast.Call)
                   and isinstance(n.func, ast.Attribute) and n.func.attr == 'json_file' and len(n.args) > 1]
        self.assertIn('64 * 1024 * 1024', budgets)
        self.assertIn('256 * 1024', budgets)
        self.assertIn('2 * 1024 * 1024', budgets)

    def test_reader_is_packaged_and_no_runtime_artifact_is_required(self):
        package = json.loads((PACKAGE / 'package.json').read_text())
        self.assertIn('code_index.py', package['files'])
        tree = ast.parse((PACKAGE / 'ai_bridge.py').read_text())
        self.assertTrue(any(isinstance(n, ast.ImportFrom) and n.module == 'code_index'
                            and any(a.name == 'read_owned_code_index' for a in n.names) for n in tree.body))


if __name__ == '__main__':
    unittest.main()
