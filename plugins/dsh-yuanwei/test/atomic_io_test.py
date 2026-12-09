"""Owned atomic-I/O tests: synthetic files only; no app, model, corpus or profile.

Windows-only cases use real CreateFileW sharing modes, not simulated OS errors.
Their skips on other platforms must not be counted as Windows regression passes.
"""
import errno
import importlib.util
import os
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest import mock


PACKAGE = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location('owned_atomic_io_test', PACKAGE / 'atomic_io.py')
atomic_io = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(atomic_io)
ACTUAL_WINDOWS = sys.platform == 'win32'
DELAYS = [0.010, 0.020, 0.040, 0.080, 0.160]


def permission_error(winerror=None):
    error = PermissionError(errno.EACCES, 'owned synthetic denial')
    if winerror is not None:
        error.winerror = winerror
    return error


class AtomicReplaceMockTest(unittest.TestCase):
    def test_success_is_one_replace_without_sleep_or_other_file_operations(self):
        source, target = object(), object()
        with mock.patch.object(atomic_io.os, 'replace', return_value=None) as replace, \
                mock.patch.object(atomic_io.time, 'sleep') as sleep, \
                mock.patch.object(atomic_io.os, 'chmod') as chmod, \
                mock.patch.object(atomic_io.os, 'unlink') as unlink:
            self.assertIsNone(atomic_io.replace_atomic(source, target))
        replace.assert_called_once_with(source, target)
        sleep.assert_not_called()
        chmod.assert_not_called()
        unlink.assert_not_called()

    def test_each_allowed_windows_code_can_recover(self):
        for code in (5, 32, 33):
            with self.subTest(winerror=code), \
                    mock.patch.object(atomic_io, 'IS_WINDOWS', True), \
                    mock.patch.object(atomic_io.os, 'replace',
                                      side_effect=[permission_error(code), permission_error(code), None]) as replace, \
                    mock.patch.object(atomic_io.time, 'sleep') as sleep:
                self.assertIsNone(atomic_io.replace_atomic('owned-source', 'owned-target'))
                self.assertEqual(replace.call_count, 3)
                self.assertEqual(sleep.call_args_list, [mock.call(0.010), mock.call(0.020)])
                self.assertEqual(replace.call_args_list, [mock.call('owned-source', 'owned-target')] * 3)

    def test_sixth_attempt_can_succeed_with_exact_310ms_sleep_budget(self):
        failures = [permission_error(32) for _ in range(5)]
        with mock.patch.object(atomic_io, 'IS_WINDOWS', True), \
                mock.patch.object(atomic_io.os, 'replace', side_effect=failures + [None]) as replace, \
                mock.patch.object(atomic_io.time, 'sleep') as sleep:
            self.assertIsNone(atomic_io.replace_atomic('owned-source', 'owned-target'))
        self.assertEqual(replace.call_count, 6)
        self.assertEqual(sleep.call_args_list, [mock.call(delay) for delay in DELAYS])
        self.assertAlmostEqual(sum(call.args[0] for call in sleep.call_args_list), 0.310)

    def test_permanent_denial_raises_final_original_exception_with_exact_budget(self):
        for code in (5, 32, 33):
            errors = [permission_error(code) for _ in range(6)]
            with self.subTest(winerror=code), \
                    mock.patch.object(atomic_io, 'IS_WINDOWS', True), \
                    mock.patch.object(atomic_io.os, 'replace', side_effect=errors) as replace, \
                    mock.patch.object(atomic_io.time, 'sleep') as sleep:
                with self.assertRaises(PermissionError) as caught:
                    atomic_io.replace_atomic('owned-source', 'owned-target')
                self.assertIs(caught.exception, errors[-1])
                self.assertEqual(replace.call_count, 6)
                self.assertEqual(sleep.call_args_list, [mock.call(delay) for delay in DELAYS])
                self.assertAlmostEqual(sum(call.args[0] for call in sleep.call_args_list), 0.310)

    def test_allowed_codes_on_non_windows_are_not_retried(self):
        for code in (5, 32, 33):
            with self.subTest(winerror=code):
                self.assert_immediate(permission_error(code), windows=False)

    def test_missing_or_other_winerror_and_other_error_types_are_not_retried(self):
        generic = OSError(errno.EIO, 'owned synthetic non-PermissionError')
        generic.winerror = 32
        for error in (permission_error(), permission_error(2), permission_error(19),
                      FileNotFoundError(errno.ENOENT, 'owned missing file'),
                      OSError(errno.ENOSPC, 'owned full device'), generic):
            with self.subTest(error_type=type(error).__name__, winerror=getattr(error, 'winerror', None)):
                self.assert_immediate(error)

    def test_replace_interrupts_are_preserved(self):
        interrupted = InterruptedError(errno.EINTR, 'owned interrupt')
        interrupted.winerror = 32
        for error in (interrupted, KeyboardInterrupt(), SystemExit(7)):
            with self.subTest(error_type=type(error).__name__):
                self.assert_immediate(error)

    def test_interrupt_during_backoff_is_preserved_without_further_attempt(self):
        for interrupt in (InterruptedError(errno.EINTR, 'owned sleep interrupt'), KeyboardInterrupt()):
            with self.subTest(error_type=type(interrupt).__name__), \
                    mock.patch.object(atomic_io, 'IS_WINDOWS', True), \
                    mock.patch.object(atomic_io.os, 'replace', side_effect=permission_error(32)) as replace, \
                    mock.patch.object(atomic_io.time, 'sleep', side_effect=interrupt) as sleep:
                with self.assertRaises(type(interrupt)) as caught:
                    atomic_io.replace_atomic('owned-source', 'owned-target')
                self.assertIs(caught.exception, interrupt)
                replace.assert_called_once_with('owned-source', 'owned-target')
                sleep.assert_called_once_with(0.010)

    def test_nonretryable_error_after_one_conflict_stops_immediately(self):
        final = OSError(errno.ENOSPC, 'owned full device')
        with mock.patch.object(atomic_io, 'IS_WINDOWS', True), \
                mock.patch.object(atomic_io.os, 'replace', side_effect=[permission_error(32), final]) as replace, \
                mock.patch.object(atomic_io.time, 'sleep') as sleep:
            with self.assertRaises(OSError) as caught:
                atomic_io.replace_atomic('owned-source', 'owned-target')
        self.assertIs(caught.exception, final)
        self.assertEqual(replace.call_count, 2)
        sleep.assert_called_once_with(0.010)

    def assert_immediate(self, error, windows=True):
        with mock.patch.object(atomic_io, 'IS_WINDOWS', windows), \
                mock.patch.object(atomic_io.os, 'replace', side_effect=error) as replace, \
                mock.patch.object(atomic_io.time, 'sleep') as sleep:
            with self.assertRaises(type(error)) as caught:
                atomic_io.replace_atomic('owned-source', 'owned-target')
        self.assertIs(caught.exception, error)
        replace.assert_called_once_with('owned-source', 'owned-target')
        sleep.assert_not_called()


class AtomicReplaceNativeFileTest(unittest.TestCase):
    def test_real_replace_publishes_complete_new_bytes_and_consumes_source(self):
        with tempfile.TemporaryDirectory(prefix='owned-atomic-io-') as temporary:
            source, target = self.files(temporary)
            with mock.patch.object(atomic_io.time, 'sleep') as sleep:
                atomic_io.replace_atomic(source, target)
            self.assertEqual(target.read_bytes(), b'{"state":"done"}\n')
            self.assertFalse(source.exists())
            sleep.assert_not_called()

    def test_missing_source_preserves_existing_target_without_retry(self):
        with tempfile.TemporaryDirectory(prefix='owned-atomic-io-') as temporary:
            source, target = self.files(temporary)
            missing = source.with_name('never-created.tmp')
            with mock.patch.object(atomic_io.time, 'sleep') as sleep:
                with self.assertRaises(FileNotFoundError):
                    atomic_io.replace_atomic(missing, target)
            self.assertEqual(target.read_bytes(), b'{"state":"running"}\n')
            self.assertEqual(source.read_bytes(), b'{"state":"done"}\n')
            sleep.assert_not_called()

    def test_open_reader_platform_contract_preserves_complete_bytes(self):
        with tempfile.TemporaryDirectory(prefix='owned-atomic-io-') as temporary:
            source, target = self.files(temporary)
            with target.open('rb') as reader, mock.patch.object(atomic_io.time, 'sleep') as sleep:
                if ACTUAL_WINDOWS:
                    with self.assertRaises(PermissionError):
                        atomic_io.replace_atomic(source, target)
                    self.assertEqual(target.read_bytes(), b'{"state":"running"}\n')
                    self.assertEqual(source.read_bytes(), b'{"state":"done"}\n')
                    self.assertEqual(sleep.call_args_list, [mock.call(delay) for delay in DELAYS])
                else:
                    atomic_io.replace_atomic(source, target)
                    self.assertEqual(reader.read(), b'{"state":"running"}\n')
                    self.assertEqual(target.read_bytes(), b'{"state":"done"}\n')
                    self.assertFalse(source.exists())
                    sleep.assert_not_called()
            if ACTUAL_WINDOWS:
                atomic_io.replace_atomic(source, target)
                self.assertEqual(target.read_bytes(), b'{"state":"done"}\n')
                self.assertFalse(source.exists())

    @staticmethod
    def files(directory):
        directory = Path(directory)
        source, target = directory / 'owned-stage.tmp', directory / 'owned-stage.json'
        source.write_bytes(b'{"state":"done"}\n')
        target.write_bytes(b'{"state":"running"}\n')
        return source, target


class WindowsReadHandle:
    """A real reader with explicit delete-sharing policy; used only on Windows."""
    def __init__(self, target, share_delete):
        import ctypes
        from ctypes import wintypes
        self.ctypes = ctypes
        self.kernel = ctypes.WinDLL('kernel32', use_last_error=True)
        self.kernel.CreateFileW.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                                           wintypes.LPVOID, wintypes.DWORD, wintypes.DWORD,
                                           wintypes.HANDLE)
        self.kernel.CreateFileW.restype = wintypes.HANDLE
        self.kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
        self.kernel.CloseHandle.restype = wintypes.BOOL
        # GENERIC_READ; FILE_SHARE_READ | FILE_SHARE_WRITE [| FILE_SHARE_DELETE].
        sharing = 0x1 | 0x2 | (0x4 if share_delete else 0)
        self.handle = self.kernel.CreateFileW(str(target), 0x80000000, sharing,
                                               None, 3, 0x80, None)
        if self.handle == ctypes.c_void_p(-1).value:
            raise ctypes.WinError(ctypes.get_last_error())
        self.closed = False

    def close(self):
        if not self.closed:
            if not self.kernel.CloseHandle(self.handle):
                raise self.ctypes.WinError(self.ctypes.get_last_error())
            self.closed = True

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.close()


@unittest.skipUnless(ACTUAL_WINDOWS, 'requires real Windows CreateFileW; not a Windows pass when skipped')
class AtomicReplaceWindowsNativeTest(unittest.TestCase):
    def test_no_reader_control_allows_replace_without_retry(self):
        with tempfile.TemporaryDirectory(prefix='owned-atomic-win-') as temporary:
            source, target = AtomicReplaceNativeFileTest.files(temporary)
            with mock.patch.object(atomic_io.time, 'sleep') as sleep:
                atomic_io.replace_atomic(source, target)
            self.assertEqual(target.read_bytes(), b'{"state":"done"}\n')
            self.assertFalse(source.exists())
            sleep.assert_not_called()

    def test_delete_sharing_reader_native_outcome_and_release_safety(self):
        # FILE_SHARE_DELETE does not guarantee that every Windows/Python
        # MoveFileEx replacement combination permits an open destination.
        # Either native outcome must preserve complete bytes and recover after
        # release. A denial is not misreported as share-delete replacement success.
        with tempfile.TemporaryDirectory(prefix='owned-atomic-win-') as temporary:
            source, target = AtomicReplaceNativeFileTest.files(temporary)
            denied = False
            with WindowsReadHandle(target, share_delete=True), \
                    mock.patch.object(atomic_io.time, 'sleep') as sleep:
                try:
                    atomic_io.replace_atomic(source, target)
                except PermissionError as error:
                    self.assertIn(error.winerror, (5, 32, 33))
                    self.assertEqual(target.read_bytes(), b'{"state":"running"}\n')
                    self.assertEqual(source.read_bytes(), b'{"state":"done"}\n')
                    self.assertEqual(sleep.call_args_list, [mock.call(delay) for delay in DELAYS])
                    denied = True
                else:
                    self.assertEqual(target.read_bytes(), b'{"state":"done"}\n')
                    self.assertFalse(source.exists())
                    sleep.assert_not_called()
            if denied:
                atomic_io.replace_atomic(source, target)
                self.assertEqual(target.read_bytes(), b'{"state":"done"}\n')
                self.assertFalse(source.exists())
                # The tested contract is preservation plus release recovery,
                # not an assumption that share-delete permits replacement.

    def test_real_denial_then_handle_release_succeeds_during_bounded_backoff(self):
        native_replace, native_sleep = os.replace, time.sleep
        errors = []
        with tempfile.TemporaryDirectory(prefix='owned-atomic-win-') as temporary:
            source, target = AtomicReplaceNativeFileTest.files(temporary)
            with WindowsReadHandle(target, share_delete=False) as holder:
                def observed_replace(src, dst):
                    try:
                        return native_replace(src, dst)
                    except PermissionError as error:
                        errors.append(error)
                        raise

                def release_during_backoff(delay):
                    self.assertEqual(target.read_bytes(), b'{"state":"running"}\n')
                    self.assertEqual(source.read_bytes(), b'{"state":"done"}\n')
                    holder.close()
                    native_sleep(delay)

                with mock.patch.object(atomic_io.os, 'replace', side_effect=observed_replace) as replace, \
                        mock.patch.object(atomic_io.time, 'sleep', side_effect=release_during_backoff) as sleep:
                    atomic_io.replace_atomic(source, target)
                self.assertEqual(len(errors), 1, 'the first replace must actually fail in Windows')
                self.assertIn(errors[0].winerror, (5, 32, 33))
                self.assertEqual(replace.call_count, 2)
                sleep.assert_called_once_with(0.010)
                self.assertEqual(target.read_bytes(), b'{"state":"done"}\n')
                self.assertFalse(source.exists())

    def test_real_persistent_deny_delete_has_six_attempts_and_preserves_both_files(self):
        native_replace = os.replace
        errors = []
        with tempfile.TemporaryDirectory(prefix='owned-atomic-win-') as temporary:
            source, target = AtomicReplaceNativeFileTest.files(temporary)
            with WindowsReadHandle(target, share_delete=False):
                def observed_replace(src, dst):
                    try:
                        return native_replace(src, dst)
                    except PermissionError as error:
                        errors.append(error)
                        raise

                with mock.patch.object(atomic_io.os, 'replace', side_effect=observed_replace) as replace:
                    with self.assertRaises(PermissionError) as caught:
                        atomic_io.replace_atomic(source, target)
                self.assertEqual(replace.call_count, 6)
                self.assertEqual(len(errors), 6)
                self.assertIs(caught.exception, errors[-1])
                self.assertTrue(all(error.winerror in (5, 32, 33) for error in errors))
                self.assertEqual(target.read_bytes(), b'{"state":"running"}\n')
                self.assertEqual(source.read_bytes(), b'{"state":"done"}\n')
            # Releasing the real denial makes an unchanged subsequent operation succeed.
            atomic_io.replace_atomic(source, target)
            self.assertEqual(target.read_bytes(), b'{"state":"done"}\n')
            self.assertFalse(source.exists())


if __name__ == '__main__':
    unittest.main()
