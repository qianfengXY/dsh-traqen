"""AST-isolated owned subprocess contract; no Java/Git/model/child execution."""
import ast
import os
from pathlib import Path
import re
import stat
import tempfile
import types
import unittest
from unittest import mock

PACKAGE = Path(__file__).resolve().parents[1]
DIAGNOSTIC = {'type': 'java.lang.OutOfMemoryError', 'firstFrame': 'java.util.Arrays.copyOf'}


class JavaEnvironmentTest(unittest.TestCase):
    def load(self, environment, runner, save=None):
        source = PACKAGE / 'product_incremental.py'
        tree = ast.parse(source.read_text(encoding='utf-8'), filename=str(source))
        functions = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name == 'java_run']
        self.assertEqual(len(functions), 1)
        namespace = {'Path': Path, 'io_path': lambda path: path, 'RUNTIME': PACKAGE / 'runtime', 'JAVA': re.compile(r'.*\.java'),
                     'os': types.SimpleNamespace(environ=environment, path=os.path), 'stat': stat, 're': re,
                     'run_owned_java': runner, 'save_receipt': save if save is not None else mock.Mock()}
        exec(compile(ast.Module(body=functions, type_ignores=[]), str(source), 'exec'), namespace)
        return namespace['java_run']

    def invoke(self, environment):
        runner = mock.Mock(return_value={'status': 'ok', 'returncode': 0, 'diagnostic': None})
        save = mock.Mock()
        function = self.load(environment, runner, save)
        with tempfile.TemporaryDirectory(prefix='java-env-owned-test-') as temporary:
            cache = Path(temporary).resolve()
            self.assertIsNone(function('OWNED_JAVA_NOT_EXECUTED', ['file-facts'], cache))
            args, options = runner.call_args
            self.assertEqual(args[0][0], 'OWNED_JAVA_NOT_EXECUTED')
            self.assertEqual(args[0][1], '-Xmx2g')
            self.assertIn('-Duser.home=' + str(cache / 'jvm-home'), args[0])
            self.assertIn('-Djava.io.tmpdir=' + str(cache / 'jvm-tmp'), args[0])
            self.assertEqual(options['timeout'], 180)
            self.assertEqual(set(options), {'env', 'timeout'})
            save.assert_not_called()
            return options['env']

    def test_systemroot_is_passed_without_provider_configuration(self):
        environment = {'PATH': 'OWNED_PATH', 'HOME': 'OWNED_HOME', 'TMPDIR': 'OWNED_TEMP',
                       'SYSTEMROOT': 'OWNED_OS_DIRECTORY', 'DUMMY_PROVIDER_KEY': 'MUST_NOT_INHERIT',
                       'JAVA_TOOL_OPTIONS': 'MUST_NOT_INHERIT', 'PYTHONPATH': 'MUST_NOT_INHERIT'}
        actual = self.invoke(environment)
        self.assertEqual(actual, {key: environment[key] for key in ('PATH', 'HOME', 'TMPDIR', 'SYSTEMROOT')})

    def test_absent_systemroot_keeps_existing_posix_allowlist(self):
        self.assertEqual(self.invoke({'PATH': 'OWNED_PATH', 'DUMMY_PROVIDER_KEY': 'MUST_NOT_INHERIT'}), {'PATH': 'OWNED_PATH'})

    def test_explicit_heap_is_bounded_and_not_environment_driven(self):
        runner = mock.Mock(return_value={'status': 'ok'})
        function = self.load({'JAVA_TOOL_OPTIONS': '-Xmx99g'}, runner)
        with tempfile.TemporaryDirectory(prefix='java-env-owned-test-') as temporary:
            cache = Path(temporary).resolve()
            # T89 permits an explicit positive 1..999 GiB cap; a provider/env
            # value still cannot supply it, and no option/string injection fits.
            for heap in ('1g', '2g', '4g', '6g', '99g', '999g'):
                function('OWNED_JAVA_NOT_EXECUTED', ['file-facts'], cache, heap)
                self.assertEqual(runner.call_args.args[0][1], '-Xmx' + heap)
                self.assertNotIn('JAVA_TOOL_OPTIONS', runner.call_args.kwargs['env'])
            for heap in ('0g', '1000g', '01g', '2G', '2m', '2g -jar injected', '', None, 2):
                with self.subTest(heap=heap), self.assertRaises(ValueError):
                    function('OWNED_JAVA_NOT_EXECUTED', ['file-facts'], cache, heap)
        self.assertEqual(runner.call_count, 6)

    def failure(self, cache, args, result=None, save=None, runner=None):
        if runner is None:
            runner = mock.Mock(return_value=result or {'status': 'failed', 'returncode': 7, 'diagnostic': DIAGNOSTIC})
        if save is None:
            save = mock.Mock()
        with self.assertRaisesRegex(RuntimeError, '^Java execution failed$') as raised:
            self.load({}, runner, save)('OWNED_JAVA_NOT_EXECUTED', args, cache)
        self.assertIsNone(raised.exception.__cause__)
        runner.assert_called_once()
        return save

    def test_classified_failure_receipt_in_owned_output_parent(self):
        with tempfile.TemporaryDirectory() as temporary:
            cache = Path(temporary).resolve()
            target = cache / 'run' / 'nested'
            target.mkdir(parents=True)
            save = self.failure(cache, ['file-facts', '--out', str(target / 'facts.json')])
            save.assert_called_once_with(target, DIAGNOSTIC)
            self.failure(cache, ['file-facts']).assert_called_once_with(cache, DIAGNOSTIC)

    def test_timeout_cancel_and_other_errors_never_classify_early_oom(self):
        with tempfile.TemporaryDirectory() as temporary:
            cache = Path(temporary).resolve()
            for status in ('timeout', 'cancelled', 'cleanup-error', 'io-error'):
                with self.subTest(status=status):
                    save = self.failure(cache, [], {'status': status, 'returncode': -9, 'diagnostic': DIAGNOSTIC})
                    # Cancellation/non-positive exit is never classified or
                    # written as a JVM OOM receipt, even with injected diagnostics.
                    save.assert_not_called()
            for code in (None, 0, -9, True):
                save = self.failure(cache, [], {'status': 'failed', 'returncode': code, 'diagnostic': DIAGNOSTIC})
                save.assert_not_called()

    def test_external_output_missing_parent_and_ambiguous_output_never_write(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            cache = root / 'owned'
            cache.mkdir()
            for arguments in (['--out', str(root / 'external.json')], ['--out', str(cache / 'missing' / 'facts.json')], ['--out'], ['--out', str(cache / 'facts.json'), '--out', str(root / 'other.json')]):
                with self.subTest(arguments=arguments):
                    self.failure(cache, arguments).assert_not_called()

    def test_symlink_at_boundary_or_nested_level_never_writes(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary).resolve()
            cache, outside = root / 'owned', root / 'outside'
            cache.mkdir()
            outside.mkdir()
            link = cache / 'linked'
            try:
                link.symlink_to(outside, target_is_directory=True)
                alias = root / 'cache-link'
                alias.symlink_to(cache, target_is_directory=True)
            except OSError:
                self.skipTest('symlink creation unavailable')
            self.failure(cache, ['--out', str(link / 'facts.json')]).assert_not_called()
            self.failure(alias, []).assert_not_called()
            (outside / 'nested').mkdir()
            self.failure(cache, ['--out', str(link / 'nested' / 'facts.json')]).assert_not_called()

    def test_windows_reparse_attribute_rejected_without_windows(self):
        with tempfile.TemporaryDirectory() as temporary:
            cache = Path(temporary).resolve()
            target = cache / 'junction'
            target.mkdir()
            original = Path.lstat
            def lstat(path, *args, **kwargs):
                if path == target:
                    return types.SimpleNamespace(st_mode=stat.S_IFDIR | 0o700, st_file_attributes=0x400)
                return original(path, *args, **kwargs)
            with mock.patch.object(Path, 'lstat', lstat):
                self.failure(cache, ['--out', str(target / 'facts.json')]).assert_not_called()

    def test_receipt_failure_never_masks_original_failure(self):
        with tempfile.TemporaryDirectory() as temporary:
            cache = Path(temporary).resolve()
            for save in (mock.Mock(side_effect=OSError('private path secret')), mock.Mock(return_value={'status': 'not-saved'})):
                self.failure(cache, [], save=save)
                save.assert_called_once_with(cache, DIAGNOSTIC)
            runner = mock.Mock(side_effect=OSError('argv/env secret'))
            self.failure(cache, [], runner=runner).assert_not_called()

    def test_timeout_follows_file_count_up_to_six_hours_without_real_source_tree(self):
        # T89: the former 30-minute cap stopped every project beyond ~1,700 files.
        runner = mock.Mock(return_value={'status': 'ok'})
        function = self.load({}, runner)
        with tempfile.TemporaryDirectory() as temporary:
            cache = Path(temporary).resolve()
            fake_file = mock.Mock()
            fake_file.is_symlink.return_value = False
            fake_file.relative_to.return_value.as_posix.return_value = 'A.java'
            for count, expected in ((0, 180), (200, 260), (2000, 2060), (100000, 21600)):
                with mock.patch.object(Path, 'rglob', return_value=[fake_file] * count):
                    function('OWNED_JAVA_NOT_EXECUTED', ['--repo-root', '/synthetic-not-read'], cache)
                self.assertEqual(runner.call_args.kwargs['timeout'], expected)


if __name__ == '__main__':
    unittest.main()
