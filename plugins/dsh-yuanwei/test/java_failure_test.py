"""Synthetic bytes and mocked Popen only: NEVER launches a child or Java."""
import importlib.util
import io
import json
import re
from pathlib import Path
import subprocess
import threading
import unittest
from unittest.mock import Mock, patch

SPEC = importlib.util.spec_from_file_location('java_failure', Path(__file__).resolve().parents[1] / 'java_failure.py')
jf = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(jf)
HEADER = b'java.lang.OutOfMemoryError: secret=do-not-record\n'
FRAME = b'\tat java.base/java.util.Arrays.copyOf(Arrays.java:123)\n'
EXPECTED = {'type': 'java.lang.OutOfMemoryError', 'firstFrame': 'java.util.Arrays.copyOf'}


def collect(*chunks):
    collector = jf.JavaDiagnosticCollector()
    for chunk in chunks:
        collector.push(chunk)
    return collector.finish()


class CollectorTests(unittest.TestCase):
    def test_three_fixed_frame_allowlists_remain_identical(self):
        root = Path(__file__).resolve().parents[3]
        js = (root / 'plugins/dsh-yuanwei/java-diagnostics.js').read_text()
        java = (root / 'analyzer-java/src/main/java/io/traqen/javaindex/Main.java').read_text()
        js_frames = re.findall(r"^  '([^']+)',", js, re.MULTILINE)
        java_list = java.split('DIAGNOSTIC_FRAMES = Set.of(', 1)[1].split(');', 1)[0]
        java_frames = re.findall(r'"([^"]+)"', java_list)
        self.assertEqual(set(js_frames), jf.FRAMES)
        self.assertEqual(set(java_frames), jf.FRAMES)
        self.assertEqual(len(java_frames), len(set(java_frames)))

    def test_fragmentation_and_idempotence(self):
        data = HEADER + FRAME
        for cut in range(len(data) + 1):
            self.assertEqual(collect(data[:cut], data[cut:]), EXPECTED)
        collector = jf.JavaDiagnosticCollector()
        for byte in data:
            collector.push(bytes([byte]))
        result = collector.finish()
        result['type'] = 'tampered'
        collector.push(b'ignored')
        self.assertEqual(collector.finish(), EXPECTED)
        self.assertFalse(collector._line)

    def test_invalid_first_line_never_falls_through(self):
        for first in (b'\tat java.util.Arrays.copyOf(Secret.java:0)\n', b'\n', b'\xff\n', b'x' * 1025 + b'\n', b'\tat java.util.Arrays.copyOf(Secret.java:1)\x1b\n'):
            self.assertEqual(collect(HEADER, first, FRAME), {**EXPECTED, 'firstFrame': None})

    def test_header_and_frame_whitelists(self):
        for kind in jf.TYPES:
            for prefix in ('', 'Caused by: ', 'Exception in thread "main" '):
                self.assertEqual(collect((prefix + kind + ': private\n').encode(), FRAME)['type'], kind)
        for frame in jf.FRAMES:
            self.assertEqual(collect(HEADER, ('    at ' + frame + '(Unknown Source)\n').encode())['firstFrame'], frame)
        for bad in (b'java.lang.SecretException: token\n', b'java.lang.RuntimeExceptionEvil\n', b'java.lang.RuntimeException:\x00\n', b'java.lang.RuntimeException:\x1b[31m\n'):
            self.assertIsNone(collect(bad, FRAME))

    def test_non_ascii_messages_and_ascii_prefix_integrity(self):
        for prefix in ('', 'Caused by: ', 'Exception in thread "main" '):
            for message in ('秘密', '\u202esecret', 'café 😀'):
                data = (prefix + 'java.lang.OutOfMemoryError: ' + message + '\n').encode() + FRAME
                for cut in range(len(data) + 1):
                    self.assertEqual(collect(data[:cut], data[cut:]), EXPECTED)
        self.assertEqual(collect(b'java.lang.OutOfMemoryError: \xff\n', FRAME), EXPECTED)
        for bad in (b'\xeaava.lang.OutOfMemoryError', 'java.lang.OutOfMemoryError秘密: text'.encode()):
            self.assertIsNone(collect(bad, FRAME))

    def test_first_allowlisted_frame_within_sixteen(self):
        unknown = b'\tat evil.Secret.method(Secret.java:1)\n'
        self.assertEqual(collect(HEADER, unknown * (jf.MAX_FRAMES - 1), FRAME), EXPECTED)
        self.assertEqual(collect(HEADER, unknown * jf.MAX_FRAMES, FRAME), {**EXPECTED, 'firstFrame': None})
        for symbol in jf.FRAMES:
            data = ('\tat ' + symbol + '(Private.java:123)\n').encode()
            self.assertEqual(collect(HEADER, unknown, data, FRAME), {**EXPECTED, 'firstFrame': symbol})

    def test_total_budget_and_cut_lines(self):
        self.assertIsNone(collect(b'\n' * jf.MAX_BYTES, HEADER, FRAME))
        prefix = b'\n' * (jf.MAX_BYTES - len(HEADER) + 1)
        self.assertIsNone(collect(prefix + HEADER))
        prefix = b'\n' * (jf.MAX_BYTES - len(HEADER))
        self.assertEqual(collect(prefix + HEADER + FRAME), {**EXPECTED, 'firstFrame': None})
        prefix = b'\n' * (jf.MAX_BYTES - len(HEADER + FRAME))
        self.assertEqual(collect(prefix + HEADER + FRAME), EXPECTED)
        prefix = b'\n' * (jf.MAX_BYTES - len(HEADER + FRAME) + 1)
        self.assertEqual(collect(prefix + HEADER + FRAME), {**EXPECTED, 'firstFrame': None})

    def test_line_budget_eof_and_crlf(self):
        stem = b'java.lang.OutOfMemoryError:'
        self.assertEqual(collect(stem + b'x' * (1024 - len(stem)) + b'\n', FRAME), EXPECTED)
        self.assertIsNone(collect(stem + b'x' * (1025 - len(stem)) + b'\n', FRAME))
        self.assertEqual(collect(HEADER.replace(b'\n', b'\r\n'), FRAME.rstrip(b'\n')), EXPECTED)
        self.assertEqual(collect(HEADER.rstrip(b'\n')), {**EXPECTED, 'firstFrame': None})
        collector = jf.JavaDiagnosticCollector()
        collector.push(b'x' * (10 * jf.MAX_BYTES))
        self.assertEqual(collector._consumed, jf.MAX_BYTES)
        self.assertLessEqual(len(collector._line), jf.MAX_LINE_BYTES)

    def test_bad_inputs_disable_without_coercion(self):
        class Hostile:
            def __str__(self):
                raise AssertionError('coercion')
        for value in (Hostile(), 'text', bytearray(HEADER), None):
            self.assertIsNone(collect(HEADER, value, FRAME))
        self.assertEqual(collect(HEADER, FRAME, b'java.io.IOException\n'), EXPECTED)


class ReceiptTests(unittest.TestCase):
    def save(self, diagnostic, **overrides):
        defaults = dict(open=Mock(return_value=41), write=Mock(side_effect=lambda fd, data: len(data)), fsync=Mock(), close=Mock())
        defaults.update(overrides)
        with patch.multiple(jf.os, **defaults), patch.object(jf.uuid, 'uuid4', return_value='00000000-0000-4000-8000-000000000001'):
            result = jf.save_receipt('/owned-private', diagnostic)
        return result, defaults

    def test_exclusive_mode_fsync_and_only_safe_fields(self):
        result, calls = self.save({**EXPECTED, 'raw': 'password'})
        self.assertEqual(result['status'], 'saved')
        args = calls['open'].call_args.args
        self.assertEqual(args[1], jf.os.O_WRONLY | jf.os.O_CREAT | jf.os.O_EXCL)
        self.assertEqual(args[2], 0o600)
        self.assertTrue(str(args[0]).endswith('java-failure-00000000-0000-4000-8000-000000000001.json'))
        payload = bytes(calls['write'].call_args.args[1])
        self.assertEqual(json.loads(payload), EXPECTED)
        calls['fsync'].assert_called_once_with(41)
        calls['close'].assert_called_once_with(41)

    def test_unknown_and_hostile_inputs(self):
        class Hostile(dict):
            def items(self):
                raise AssertionError('items called')
        class EvilStr(str):
            def __hash__(self):
                raise AssertionError('hash called')
        for value in (None, Hostile(type='java.lang.OutOfMemoryError'), {'type': 'secret', 'firstFrame': EXPECTED['firstFrame']}, {'type': EvilStr('java.lang.OutOfMemoryError')}):
            result, calls = self.save(value)
            self.assertEqual(result['status'], 'saved')
            self.assertEqual(json.loads(bytes(calls['write'].call_args.args[1])), {'type': 'Unclassified', 'firstFrame': None})
        _, calls = self.save({'type': EXPECTED['type'], 'firstFrame': 'evil.Secret.method'})
        self.assertEqual(json.loads(bytes(calls['write'].call_args.args[1]))['firstFrame'], None)

    def test_failures_never_expose_error_or_report_saved(self):
        for operation in ('open', 'write', 'fsync', 'close'):
            result, calls = self.save(EXPECTED, **{operation: Mock(side_effect=OSError('secret path token'))})
            self.assertEqual(result, {'status': 'not-saved'})
            if operation != 'open':
                self.assertTrue(calls['close'].called)
        result, _ = self.save(EXPECTED, write=Mock(return_value=0))
        self.assertEqual(result, {'status': 'not-saved'})

    def test_short_writes(self):
        pieces = []
        def short_write(fd, data):
            pieces.append(bytes(data[:3]))
            return min(3, len(data))
        result, _ = self.save(EXPECTED, write=Mock(side_effect=short_write))
        self.assertEqual(result['status'], 'saved')
        self.assertEqual(json.loads(b''.join(pieces)), EXPECTED)


class WrapperTests(unittest.TestCase):
    def process(self, data=HEADER + FRAME, code=1):
        process = Mock()
        process.stderr = io.BytesIO(data)
        process.wait.return_value = code
        process.poll.return_value = code
        return process

    def test_streaming_no_capture_stdout_and_drains_past_budget(self):
        data = HEADER + FRAME + b'x' * (3 * jf.MAX_BYTES)
        process = self.process(data)
        stream = Mock(wraps=process.stderr)
        process.stderr = stream
        with patch.object(jf.subprocess, 'Popen', return_value=process) as popen:
            result = jf.run_owned_java(['mock-java'], env={}, timeout=1)
        self.assertEqual(result, {'status': 'failed', 'returncode': 1, 'diagnostic': EXPECTED})
        self.assertGreater(stream.read.call_count * 4096, len(data))
        self.assertTrue(all(call.args == (4096,) for call in stream.read.call_args_list))
        kwargs = popen.call_args.kwargs
        self.assertEqual(kwargs['stdout'], subprocess.DEVNULL)
        self.assertEqual(kwargs['stderr'], subprocess.PIPE)
        self.assertFalse(kwargs['shell'])
        process.communicate.assert_not_called()
        process.kill.assert_not_called()

    def test_timeout_kills_and_reaps_owned_child(self):
        process = self.process()
        process.poll.return_value = None
        process.wait.side_effect = [subprocess.TimeoutExpired('secret argv', 0.01), -9]
        with patch.object(jf.subprocess, 'Popen', return_value=process), patch.object(jf.time, 'monotonic', side_effect=[0, 0, 2]):
            result = jf.run_owned_java(['mock-java'], env={}, timeout=1)
        self.assertEqual(result['status'], 'timeout')
        self.assertIsNone(result['diagnostic'])
        process.kill.assert_called_once_with()
        self.assertEqual(process.wait.call_args.args, ())
        self.assertTrue(process.stderr.closed)

    def test_cancel_and_keyboard_interrupt_cleanup(self):
        for interrupt in (False, True):
            process = self.process()
            process.poll.return_value = None
            cancel = threading.Event()
            if interrupt:
                process.wait.side_effect = [KeyboardInterrupt(), -9]
            else:
                cancel.set()
            with patch.object(jf.subprocess, 'Popen', return_value=process):
                result = jf.run_owned_java(['mock-java'], env={}, timeout=1, cancel=cancel)
            self.assertEqual(result['status'], 'cancelled')
            self.assertIsNone(result['diagnostic'])
            process.kill.assert_called_once_with()
            self.assertTrue(process.stderr.closed)

    def test_spawn_read_cleanup_errors_are_sanitized(self):
        with patch.object(jf.subprocess, 'Popen', side_effect=OSError('secret')):
            self.assertEqual(jf.run_owned_java(['mock-java'], env={}, timeout=1), {'status': 'failed', 'returncode': None, 'diagnostic': None})
        process = self.process()
        process.stderr = Mock()
        process.stderr.read.side_effect = OSError('secret')
        with patch.object(jf.subprocess, 'Popen', return_value=process):
            self.assertEqual(jf.run_owned_java(['mock-java'], env={}, timeout=1)['status'], 'io-error')
        process = self.process()
        process.poll.return_value = None
        process.kill.side_effect = OSError('secret')
        cancel = threading.Event()
        cancel.set()
        with patch.object(jf.subprocess, 'Popen', return_value=process):
            result = jf.run_owned_java(['mock-java'], env={}, timeout=1, cancel=cancel)
        self.assertEqual(result['status'], 'cleanup-error')

    def test_reader_start_failure_cleans_child_and_pipe(self):
        process = self.process()
        process.poll.return_value = None
        with patch.object(jf.subprocess, 'Popen', return_value=process), patch.object(jf.threading.Thread, 'start', side_effect=RuntimeError('secret')):
            result = jf.run_owned_java(['mock-java'], env={}, timeout=1)
        self.assertEqual(result['status'], 'failed')
        process.kill.assert_called_once_with()
        self.assertTrue(process.stderr.closed)

    def test_stuck_reader_is_bounded_and_not_finished_concurrently(self):
        process = self.process()
        reader = Mock()
        reader.is_alive.return_value = True
        with patch.object(jf.subprocess, 'Popen', return_value=process), patch.object(jf.threading, 'Thread', return_value=reader):
            result = jf.run_owned_java(['mock-java'], env={}, timeout=1)
        reader.join.assert_called_once_with(timeout=1.0)
        self.assertEqual(result['status'], 'io-error')
        self.assertIsNone(result['diagnostic'])

    def test_early_valid_oom_is_not_a_termination_diagnosis(self):
        # Run the synthetic drain synchronously, proving valid OOM was collected
        # BEFORE observing timeout/cancel/error rather than relying on scheduling.
        def synchronous_reader(*, target, daemon):
            reader = Mock()
            reader.start.side_effect = target
            reader.is_alive.return_value = False
            return reader
        for expected in ('timeout', 'cancelled', 'ok', 'cleanup-error', 'io-error'):
            with self.subTest(status=expected):
                process = self.process(code=0 if expected == 'ok' else 1)
                cancel = threading.Event()
                clock = [0, 2] if expected == 'timeout' else [0, 0]
                if expected in ('timeout', 'cancelled'):
                    process.poll.return_value = None
                if expected == 'cancelled':
                    cancel.set()
                if expected == 'cleanup-error':
                    process.poll.return_value = None
                    process.kill.side_effect = OSError('secret cleanup')
                if expected == 'io-error':
                    process.stderr = Mock()
                    process.stderr.read.side_effect = [HEADER + FRAME, OSError('secret read')]
                with patch.object(jf.subprocess, 'Popen', return_value=process), patch.object(jf.threading, 'Thread', side_effect=synchronous_reader), patch.object(jf.time, 'monotonic', side_effect=clock):
                    result = jf.run_owned_java(['mock-java'], env={}, timeout=1, cancel=cancel)
                self.assertEqual(result['status'], expected)
                self.assertIsNone(result['diagnostic'])

    def test_invalid_timeouts_never_spawn(self):
        with patch.object(jf.subprocess, 'Popen') as popen:
            for timeout in (0, -1, True, '1', float('inf'), float('nan')):
                with self.assertRaises(ValueError):
                    jf.run_owned_java(['mock-java'], env={}, timeout=timeout)
            popen.assert_not_called()


if __name__ == '__main__':
    unittest.main()
