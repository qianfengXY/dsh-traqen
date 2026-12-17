"""Small transport fixtures only: never run a model or real graph verification."""
import contextlib
import hashlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[3]
PACKAGE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(PACKAGE))
import analysis_bridge as bridge


def safe_cli_categories(stderr):
    from diagnostics import MARKER_PREFIX, PHASES, CODES
    result = []
    for line in stderr.splitlines():
        if not line.startswith(MARKER_PREFIX):
            continue
        try:
            value = json.loads(line[len(MARKER_PREFIX):])
            phase, code = value['phase'], value['code']
            if (set(value) == {'version', 'phase', 'code'} and type(value['version']) is int
                    and value['version'] == 1 and type(phase) is str and phase in PHASES
                    and type(code) is str and code in CODES):
                result.append((phase, code))
        except (ValueError, TypeError, KeyError):
            pass
    return result or [('INTERNAL', 'UNCLASSIFIED_TEST_FAILURE')]


class VerificationReportTests(unittest.TestCase):
    def test_cli_assertion_diagnostics_never_echo_raw_stderr(self):
        from diagnostics import MARKER_PREFIX
        valid = MARKER_PREFIX + json.dumps({'version': 1, 'phase': 'CODE_VERIFY', 'code': 'INPUT_INVALID'})
        secret = 'SYNTHETIC_PATH_ENV_SECRET'
        self.assertEqual(safe_cli_categories(secret + '\n' + valid), [('CODE_VERIFY', 'INPUT_INVALID')])
        for value in ({'version': 1, 'phase': secret, 'code': 'INPUT_INVALID'},
                      {'version': 1, 'phase': 'CODE_VERIFY', 'code': secret},
                      {'version': 1, 'phase': 'CODE_VERIFY', 'code': 'INPUT_INVALID', 'message': secret},
                      {'version': 1, 'phase': [], 'code': 'INPUT_INVALID'}, [], None):
            self.assertNotIn(secret, str(safe_cli_categories(MARKER_PREFIX + json.dumps(value))))

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix='verification-report-')
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.cache = self.root / 'cache'
        self.directory = self.cache / 'builds' / 'one'
        self.directory.mkdir(parents=True)
        self.args = types.SimpleNamespace(cache_root=str(self.cache), out=str(self.directory / 'index.html'))
        self.target = self.directory / bridge.VERIFICATION_REPORT_NAME
        self.report = {'ok': True, 'hasAI': True, 'sourceCommit': 'abc123', 'issues': [],
                       'issueCount': 0, 'issuesTruncated': False, 'errorCount': 0, 'pendingCount': 0,
                       'summary': {'total': 1, 'verified': 1, 'pending': 0},
                       'unassignedEntries': [{'id': 'entry', 'title': '完整中文'}],
                       'unassignedEntryCount': 1, 'future': {'nested': [1, 2, 3]}}

    def assert_rejected(self, call):
        with self.assertRaisesRegex(bridge.VerificationReportError, '^Verification report rejected$'):
            call()

    def test_windows_report_split_clocks(self):
        original = os.fstat
        def handle(fd):
            info = original(fd)
            values = {k: getattr(info, k) for k in dir(info) if k.startswith('st_')}
            values['st_ctime_ns'] += 12345
            return types.SimpleNamespace(**values)
        with patch('code_index._WINDOWS', True), patch('os.fstat', handle):
            bridge.publish_verification_report(self.args, self.report)
        self.assertEqual(json.loads(self.target.read_bytes()), self.report)
        self.assertEqual(list(self.directory.glob('.*.tmp')), [])

    def test_complete_report_and_receipt(self):
        receipt = bridge.publish_verification_report(self.args, self.report)
        data = self.target.read_bytes()
        self.assertEqual(json.loads(data), self.report)
        self.assertEqual(receipt, {'kind': 'yuanwei-verification-report', 'version': 1,
                                  'bytes': len(data), 'sha256': hashlib.sha256(data).hexdigest()})
        self.assertLess(len(json.dumps(receipt)), 256)
        self.assertEqual(list(self.directory.glob('.*.tmp')), [])
        if os.name != 'nt':
            self.assertEqual(self.target.stat().st_mode & 0o777, 0o600)

    def test_exact_encoded_budget_and_oversize_fail_closed(self):
        # ASCII JSON overhead is 11 bytes; UTF-8 rather than character count is enforced.
        report = {'text': 'x' * (bridge.VERIFICATION_REPORT_BUDGET - 11)}
        receipt = bridge.publish_verification_report(self.args, report)
        self.assertEqual(receipt['bytes'], bridge.VERIFICATION_REPORT_BUDGET)
        previous = self.target.read_bytes()
        for text in [report['text'] + 'x', '汉' * (bridge.VERIFICATION_REPORT_BUDGET // 3)]:
            self.assert_rejected(lambda: bridge.publish_verification_report(self.args, {'text': text}))
            self.assertEqual(self.target.read_bytes(), previous)
        self.assertEqual(list(self.directory.glob('.*.tmp')), [])

    def test_atomic_failure_cleanup_and_old_report_preserved(self):
        self.target.write_text('old report')
        with patch('atomic_io.replace_atomic', side_effect=OSError('secret/raw/path')):
            self.assert_rejected(lambda: bridge.publish_verification_report(self.args, self.report))
        self.assertEqual(self.target.read_text(), 'old report')
        self.assertEqual(list(self.directory.glob('.*.tmp')), [])

    def test_fsync_failure_cleans_temporary(self):
        with patch('os.fsync', side_effect=OSError('private/error')):
            self.assert_rejected(lambda: bridge.publish_verification_report(self.args, self.report))
        self.assertFalse(self.target.exists())
        self.assertEqual(list(self.directory.glob('.*.tmp')), [])

    def test_replacement_before_publish_is_detected(self):
        self.target.write_text('original')
        original = os.fsync
        def swap(fd):
            original(fd)
            replacement = self.directory / 'replacement'
            replacement.write_text('concurrent writer')
            os.replace(replacement, self.target)
        with patch('os.fsync', side_effect=swap):
            self.assert_rejected(lambda: bridge.publish_verification_report(self.args, self.report))
        self.assertEqual(self.target.read_text(), 'concurrent writer')
        self.assertEqual(list(self.directory.glob('.*.tmp')), [])

    def test_encode_failure_does_not_publish(self):
        for report in [{'bad': float('nan')}, {'bad': object()}, {'bad': '\ud800'}]:
            self.assert_rejected(lambda: bridge.publish_verification_report(self.args, report))
        self.assertFalse(self.target.exists())
        self.assertEqual(list(self.directory.glob('.*.tmp')), [])

    @unittest.skipIf(os.name == 'nt', 'symlink creation requires Windows privilege')
    def test_links_and_boundary(self):
        bridge.publish_verification_report(self.args, self.report)
        extra = self.root / 'extra'
        os.link(self.target, extra)
        self.assert_rejected(lambda: bridge.publish_verification_report(self.args, self.report))
        self.target.unlink()
        self.target.symlink_to(extra)
        self.assert_rejected(lambda: bridge.publish_verification_report(self.args, self.report))
        self.target.unlink()
        alias = self.root / 'alias'
        alias.symlink_to(self.root, target_is_directory=True)
        args = types.SimpleNamespace(cache_root=str(alias / 'cache'), out=str(alias / 'cache/builds/one/index.html'))
        bridge.publish_verification_report(args, self.report)
        args.out = str(self.root / 'outside/index.html')
        self.assert_rejected(lambda: bridge.publish_verification_report(args, self.report))
        cache_alias = self.root / 'cache-alias'
        cache_alias.symlink_to(self.cache, target_is_directory=True)
        args.cache_root = str(cache_alias)
        args.out = str(cache_alias / 'builds/one/index.html')
        self.assert_rejected(lambda: bridge.publish_verification_report(args, self.report))

    def test_direct_verify_remains_full_dict_and_restores_derive(self):
        original = lambda: None
        generate = types.SimpleNamespace(derive=original, __file__=bridge.__file__)
        authorized = (generate, None, None, None, Path(self.args.out), self.cache)
        with patch.object(bridge.ai, 'authorized', return_value=authorized), \
             patch.object(bridge, '_verify', return_value=self.report), patch.object(bridge, 'stage'), \
             patch.object(bridge, 'publish_verification_report', side_effect=AssertionError('CLI only')):
            self.assertIs(bridge.verify(self.args), self.report)
        self.assertIs(generate.derive, original)
        self.assertFalse(self.target.exists())

    def test_real_small_code_fixture_cli_and_node_reader(self):
        import subprocess
        # ai.runtime() may alias viewer to the prepared runtime, including its
        # copied tests. That fixture's PLUGIN then points inside runtime/plugins,
        # not this checkout. Only borrow fixture data/classes, never its CLI path.
        from viewer.tests.test_t58c_analysis_bridge import T58cBridgeTests, COMMIT
        fixture = T58cBridgeTests('test_code_publishes_plain_graph_ignoring_bad_pointer_and_staged_symlink')
        self.addCleanup(fixture.doCleanups)
        fixture.setUp()
        fixture.args.mode = 'code'
        report = bridge.verify(fixture.args)
        self.assertTrue(report['ok'])
        self.assertFalse(report['hasAI'])
        argv = [sys.executable, '-B', str(PACKAGE / 'analysis_bridge.py'), 'verify',
                '--mode', 'code', '--expected-commit', COMMIT]
        for name in ('index', 'snapshot', 'out', 'cache_root', 'repo'):
            argv += ['--' + name.replace('_', '-'), getattr(fixture.args, name)]
        result = subprocess.run(argv, capture_output=True, text=True, timeout=20)
        # Keep the real CLI assertion. If it regresses, report only allowlisted
        # protocol categories rather than discarding all diagnostics or exposing
        # raw child stderr, paths, exception text or environment values.
        self.assertEqual(result.returncode, 0, safe_cli_categories(result.stderr))
        receipt = json.loads(result.stdout)
        published = (fixture.directory / bridge.VERIFICATION_REPORT_NAME).read_bytes()
        self.assertEqual(json.loads(published), report)
        self.assertEqual(receipt['bytes'], len(published))
        self.assertEqual(receipt['sha256'], hashlib.sha256(published).hexdigest())
        self.assertLess(len(result.stdout), 256)
        if os.name != 'nt':  # Windows fixture DACLs need the host's native setup.
            script = ('import {readVerificationReport} from ' + json.dumps((PACKAGE / 'verify-report.js').as_uri())
                      + ';import fs from "node:fs";'
                      + 'console.log(JSON.stringify(readVerificationReport(JSON.parse(fs.readFileSync(0,"utf8")))));')
            result = subprocess.run(['node', '--input-type=module', '-e', script], capture_output=True,
                                    text=True, timeout=20, input=json.dumps({
                                        'directory': str(fixture.directory), 'cacheRoot': str(fixture.cache),
                                        'receipt': receipt, 'sourceCommit': COMMIT}))
            self.assertEqual(result.returncode, 0)
            self.assertEqual(json.loads(result.stdout), report)

    def test_real_cli_path_survives_prepared_runtime_viewer_fixture_alias(self):
        import importlib.util
        # Reproduce the prepared-runtime module origin with one small fixture
        # file. No copied JAR, full runtime tree, Host or Java is needed.
        copied = self.root / 'runtime/viewer/tests/test_t58c_analysis_bridge.py'
        copied.parent.mkdir(parents=True)
        copied.write_bytes((ROOT / 'viewer/tests/test_t58c_analysis_bridge.py').read_bytes())
        name = 'viewer.tests.test_t58c_analysis_bridge'
        spec = importlib.util.spec_from_file_location(name, copied)
        fixture_module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(fixture_module)
        self.assertFalse((fixture_module.PLUGIN / 'analysis_bridge.py').exists())
        self.assertTrue((PACKAGE / 'analysis_bridge.py').is_file())
        with patch.dict(sys.modules, {name: fixture_module}):
            case = type(self)('test_real_small_code_fixture_cli_and_node_reader')
            try:
                case.setUp()
                case.test_real_small_code_fixture_cli_and_node_reader()
            finally:
                case.doCleanups()

    def cli(self):
        return ['analysis_bridge.py', 'verify', '--index', 'unused', '--snapshot', 'unused',
                '--repo', 'unused', '--out', self.args.out, '--cache-root', self.args.cache_root,
                '--expected-commit', 'abc123', '--previous-commit', 'previous123']

    def test_cli_receipt_only_and_transport_failure_is_not_model_rejection(self):
        stdout, stderr = io.StringIO(), io.StringIO()
        with patch.object(sys, 'argv', self.cli()), patch.object(bridge, 'verify', return_value=self.report), \
             contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            self.assertEqual(bridge.main(), 0)
        self.assertEqual(set(json.loads(stdout.getvalue())), {'kind', 'version', 'bytes', 'sha256'})
        self.assertEqual(stderr.getvalue(), '')
        self.assertEqual(json.loads(self.target.read_bytes()), self.report)
        stdout, stderr = io.StringIO(), io.StringIO()
        with patch.object(sys, 'argv', self.cli()), patch.object(bridge, 'verify', return_value=self.report), \
             patch('atomic_io.replace_atomic', side_effect=OSError('secret/path/value')), \
             contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            self.assertEqual(bridge.main(), 2)
        self.assertEqual(stdout.getvalue(), '')
        self.assertNotIn('secret', stderr.getvalue())
        self.assertNotIn('FEATURE_VERIFICATION_FAILED', stderr.getvalue())
        self.assertIn('CODE_VERIFY', stderr.getvalue())
        from diagnostics import MARKER_PREFIX
        frame = json.loads(stderr.getvalue().split(MARKER_PREFIX)[1])
        self.assertEqual((frame['module'], frame['kind']), ('analysis_bridge', 'OSError'))
        self.assertGreater(frame['line'], 0)


if __name__ == '__main__':
    unittest.main()
