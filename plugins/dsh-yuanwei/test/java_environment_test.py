"""Owned subprocess contract tests; no Java, Git, model or corpus execution."""
import ast
from pathlib import Path
import subprocess
import tempfile
import types
import unittest
from unittest import mock

PACKAGE = Path(__file__).resolve().parents[1]


class JavaEnvironmentTest(unittest.TestCase):
    def load(self, environment, runner):
        source = PACKAGE / 'product_incremental.py'
        tree = ast.parse(source.read_text(encoding='utf-8'), filename=str(source))
        functions = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == 'java_run']
        self.assertEqual(len(functions), 1)
        namespace = {'Path': Path, 'RUNTIME': PACKAGE / 'runtime', 'os': types.SimpleNamespace(environ=environment),
                     'subprocess': types.SimpleNamespace(run=runner, DEVNULL=subprocess.DEVNULL)}
        exec(compile(ast.Module(body=functions, type_ignores=[]), str(source), 'exec'), namespace)
        return namespace['java_run']

    def invoke(self, environment, runner):
        function = self.load(environment, runner)
        with tempfile.TemporaryDirectory(prefix='java-env-owned-test-') as temporary:
            cache = Path(temporary).resolve()
            self.assertEqual(cache.parent, Path(tempfile.gettempdir()).resolve())
            self.assertTrue(cache.name.startswith('java-env-owned-test-'))
            function('OWNED_JAVA_NOT_EXECUTED', ['file-facts'], cache)
            args, options = runner.call_args
            self.assertEqual(args[0][0], 'OWNED_JAVA_NOT_EXECUTED')
            self.assertEqual(options['timeout'], 180)
            self.assertTrue(options['check'])
            self.assertEqual(options['stdout'], subprocess.DEVNULL)
            self.assertEqual(options['stderr'], subprocess.DEVNULL)
            return options['env']

    def test_systemroot_is_passed_without_provider_configuration(self):
        environment = {'PATH': 'OWNED_PATH', 'HOME': 'OWNED_HOME', 'TMPDIR': 'OWNED_TEMP',
                       'SYSTEMROOT': 'OWNED_OS_DIRECTORY', 'DUMMY_PROVIDER_KEY': 'MUST_NOT_INHERIT',
                       'JAVA_TOOL_OPTIONS': 'MUST_NOT_INHERIT', 'PYTHONPATH': 'MUST_NOT_INHERIT'}
        runner = mock.Mock()
        actual = self.invoke(environment, runner)
        self.assertEqual(actual, {key: environment[key] for key in ('PATH', 'HOME', 'TMPDIR', 'SYSTEMROOT')})
        self.assertNotIn('DUMMY_PROVIDER_KEY', actual)
        self.assertNotIn('JAVA_TOOL_OPTIONS', actual)
        self.assertNotIn('PYTHONPATH', actual)

    def test_absent_systemroot_keeps_existing_posix_allowlist(self):
        self.assertEqual(self.invoke({'PATH': 'OWNED_PATH', 'DUMMY_PROVIDER_KEY': 'MUST_NOT_INHERIT'}, mock.Mock()),
                         {'PATH': 'OWNED_PATH'})

    def test_java_failure_still_propagates(self):
        runner = mock.Mock(side_effect=subprocess.CalledProcessError(7, 'OWNED_JAVA_NOT_EXECUTED'))
        with tempfile.TemporaryDirectory(prefix='java-env-owned-test-') as temporary:
            cache = Path(temporary).resolve()
            self.assertEqual(cache.parent, Path(tempfile.gettempdir()).resolve())
            self.assertTrue(cache.name.startswith('java-env-owned-test-'))
            with self.assertRaises(subprocess.CalledProcessError):
                self.load({'SYSTEMROOT': 'OWNED_OS_DIRECTORY'}, runner)('OWNED_JAVA_NOT_EXECUTED', ['file-facts'], cache)
        runner.assert_called_once()


if __name__ == '__main__':
    unittest.main()
