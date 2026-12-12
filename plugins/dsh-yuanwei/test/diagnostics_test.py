"""Safe diagnostic protocol tests; synthetic exceptions only, no subprocesses."""
import errno
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import unittest


PACKAGE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PACKAGE))
from code_index import CodeIndexLimitError
SPEC = importlib.util.spec_from_file_location('owned_diagnostics_test', PACKAGE / 'diagnostics.py')
diagnostics = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(diagnostics)
SECRET = 'DUMMY_SECRET_MUST_NEVER_APPEAR'
PATH = 'C:\\DUMMY_PRIVATE_PATH\\配置\\secret.json'
ENV = 'DUMMY_TOKEN=DUMMY_PRIVATE_ENV_VALUE'


def os_error(number=None, winerror=None):
    error = OSError(number, SECRET, PATH) if number is not None else OSError(SECRET)
    if winerror is not None:
        error.winerror = winerror
    return error


class DiagnosticsTest(unittest.TestCase):
    def value(self, error, phase='CODE_RENDER'):
        marker = diagnostics.diagnostic_marker(error, phase)
        self.assertTrue(marker.isascii())
        self.assertTrue(marker.startswith(diagnostics.MARKER_PREFIX))
        for forbidden in (SECRET, PATH, ENV, 'DUMMY_PRIVATE', 'Traceback', '\n', '\r'):
            self.assertNotIn(forbidden, marker)
        value = json.loads(marker[len(diagnostics.MARKER_PREFIX):])
        self.assertEqual(set(value), {'version', 'phase', 'code'})
        self.assertEqual(value['version'], 1)
        self.assertIn(value['phase'], diagnostics.PHASES)
        self.assertIn(value['code'], diagnostics.CODES)
        self.assertEqual(marker, diagnostics.MARKER_PREFIX + json.dumps(value, separators=(',', ':')))
        return value

    def test_code_index_size_has_a_value_free_dedicated_code(self):
        self.assertEqual(self.value(CodeIndexLimitError(SECRET), 'CODE_VERIFY')['code'], 'CODE_INDEX_TOO_LARGE')
        self.assertEqual(self.value(ValueError(SECRET), 'AI_PREPARE')['code'], 'INPUT_INVALID')

    def test_canonical_marker_has_only_fixed_fields(self):
        self.assertEqual(diagnostics.diagnostic_marker(PermissionError(SECRET), 'CODE_RENDER'),
                         'YUANWEI_DIAGNOSTIC_V1:{"version":1,"phase":"CODE_RENDER","code":"CACHE_ACCESS_DENIED"}')

    def test_all_fixed_phases_are_preserved(self):
        for phase in diagnostics.PHASES:
            with self.subTest(phase=phase):
                self.assertEqual(self.value(RuntimeError(SECRET), phase)['phase'], phase)

    def test_unknown_or_non_string_phase_is_internal(self):
        class Hostile:
            def __str__(self):
                raise AssertionError('must not stringify a phase')
        for phase in (SECRET, None, 1, True, [], {}, Hostile()):
            self.assertEqual(self.value(RuntimeError(SECRET), phase)['phase'], 'INTERNAL')

    def test_windows_numeric_codes_and_precedence_without_assuming_transience(self):
        expected = {5: 'CACHE_ACCESS_DENIED', 32: 'CACHE_SHARING_BUSY', 33: 'CACHE_SHARING_BUSY',
                    2: 'ARTIFACT_MISSING', 3: 'ARTIFACT_MISSING', 39: 'STORAGE_FULL',
                    112: 'STORAGE_FULL', 87: 'INPUT_INVALID', 1113: 'ENCODING_FAILED'}
        for winerror, code in expected.items():
            with self.subTest(winerror=winerror):
                self.assertEqual(self.value(os_error(errno.EIO, winerror))['code'], code)

    def test_posix_numeric_errno_mapping(self):
        expected = {errno.EACCES: 'CACHE_ACCESS_DENIED', errno.EPERM: 'CACHE_ACCESS_DENIED',
                    errno.ENOENT: 'ARTIFACT_MISSING', errno.ENOTDIR: 'ARTIFACT_MISSING',
                    errno.ENOSPC: 'STORAGE_FULL', errno.EINVAL: 'INPUT_INVALID',
                    errno.EILSEQ: 'ENCODING_FAILED'}
        if hasattr(errno, 'EDQUOT'):
            expected[errno.EDQUOT] = 'STORAGE_FULL'
        for number, code in expected.items():
            with self.subTest(errno=number):
                self.assertEqual(self.value(os_error(number))['code'], code)

    def test_non_integer_os_fields_are_not_interpreted(self):
        class SecretInt(int):
            def __str__(self):
                raise AssertionError('must not stringify an OS field')
        for value in ('32', True, {'secret': SECRET}, SecretInt(32)):
            error = os_error()
            error.winerror, error.errno = value, value
            self.assertEqual(self.value(error)['code'], 'IO_FAILED')

    def test_builtin_exception_classes_are_mapped_without_their_messages(self):
        examples = [(PermissionError(SECRET), 'CACHE_ACCESS_DENIED'),
                    (FileNotFoundError(SECRET), 'ARTIFACT_MISSING'),
                    (NotADirectoryError(SECRET), 'ARTIFACT_MISSING'),
                    (ValueError(SECRET), 'INPUT_INVALID'), (TypeError(SECRET), 'INPUT_INVALID'),
                    (UnicodeError(SECRET), 'ENCODING_FAILED'),
                    (UnicodeDecodeError('utf-8', SECRET.encode(), 0, 1, SECRET), 'ENCODING_FAILED'),
                    (os_error(errno.EIO), 'IO_FAILED'),
                    (RuntimeError(SECRET), 'INTERNAL_FAILURE'),
                    (Exception({'path': PATH, 'environment': ENV}), 'INTERNAL_FAILURE')]
        for error, code in examples:
            with self.subTest(code=code):
                self.assertEqual(self.value(error)['code'], code)

    def test_subprocess_fields_are_never_serialized_or_executed(self):
        timeout = subprocess.TimeoutExpired([PATH, SECRET], 1, output=SECRET, stderr=ENV)
        failed = subprocess.CalledProcessError(2, [PATH, SECRET], output=SECRET, stderr=ENV)
        timeout.env = failed.env = {'DUMMY_SECRET_ENV': ENV}
        self.assertEqual(self.value(timeout)['code'], 'SUBPROCESS_TIMEOUT')
        self.assertEqual(self.value(failed)['code'], 'SUBPROCESS_FAILED')

    def test_unknown_exception_is_not_stringified_or_named(self):
        class DUMMY_SECRET_TYPE(Exception):
            def __str__(self):
                raise AssertionError('must not stringify an exception')
            def __repr__(self):
                raise AssertionError('must not repr an exception')
        error = DUMMY_SECRET_TYPE(SECRET, PATH, ENV)
        marker = diagnostics.diagnostic_marker(error, 'INTERNAL')
        self.assertNotIn('DUMMY_SECRET_TYPE', marker)
        self.assertEqual(self.value(error)['code'], 'INTERNAL_FAILURE')

    def test_exception_shaped_non_exception_os_fields_are_ignored(self):
        class Fake:
            errno = errno.ENOSPC
            winerror = 5
            def __str__(self):
                raise AssertionError('must not stringify unknown objects')
        self.assertEqual(self.value(Fake())['code'], 'INTERNAL_FAILURE')

    def test_hostile_os_field_does_not_break_diagnostics(self):
        class HostileOSError(OSError):
            @property
            def winerror(self):
                raise ValueError(SECRET)
        self.assertEqual(self.value(HostileOSError(errno.EIO, SECRET))['code'], 'IO_FAILED')


if __name__ == '__main__':
    unittest.main()
