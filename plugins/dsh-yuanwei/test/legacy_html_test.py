"""Tiny legacy writer fixtures: no graph generation, Java, model or Host."""
import os
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import ai_bridge as ai


class LegacyHTMLTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix='t88-legacy-')
        self.addCleanup(temporary.cleanup)
        self.cache = Path(temporary.name).resolve()
        self.directory = self.cache / 'build-one'
        self.directory.mkdir()
        self.out = self.directory / 'view.html'
        self.receipt = self.directory / 'view-artifact.json'
        self.out.write_text('previous HTML')
        self.receipt.write_text('previous packed receipt')
        self.plugin = types.SimpleNamespace(authorized_paths=lambda *a: None)

    def write(self, text):
        ai.write_html(self.plugin, self.directory / 'index.json', self.directory / 'snapshot',
                      self.out, self.cache, text)

    def assert_previous(self):
        self.assertEqual(self.out.read_text(), 'previous HTML')
        self.assertEqual(self.receipt.read_text(), 'previous packed receipt')
        self.assertFalse(list(self.directory.glob('.ai-view-*')))

    def test_success_removes_only_owned_fixed_receipt_and_counts_utf8(self):
        with patch.object(ai, 'LEGACY_HTML_BUDGET', 6):
            self.write('中文')
        self.assertEqual(self.out.read_text(), '中文')
        self.assertFalse(self.receipt.exists())
        self.assertFalse(list(self.directory.glob('.ai-view-*')))
        if os.name != 'nt':
            self.assertEqual(self.out.stat().st_mode & 0o777, 0o600)
        self.write('legacy without receipt')
        self.assertEqual(self.out.read_text(), 'legacy without receipt')

    def test_budget_encoding_and_replace_failures_preserve_both(self):
        with patch.object(ai, 'LEGACY_HTML_BUDGET', 5):
            with self.assertRaises(ValueError):
                self.write('中文')
        self.assert_previous()
        with self.assertRaises(UnicodeError):
            self.write('\ud800')
        self.assert_previous()
        with patch('atomic_io.replace_atomic', side_effect=OSError('unavailable')):
            with self.assertRaises(OSError):
                self.write('next')
        self.assert_previous()
        with patch('os.fsync', side_effect=OSError('unavailable')):
            with self.assertRaises(OSError):
                self.write('next')
        self.assert_previous()

    def test_chunked_encoding_never_encodes_the_whole_input(self):
        class Text(str):
            def encode(self, *args, **kwargs):
                raise AssertionError('whole input encode forbidden')
        self.write(Text('x' * 40000))
        self.assertEqual(self.out.stat().st_size, 40000)

    def test_receipt_identity_change_before_publication_preserves_html(self):
        original = os.fsync
        def swap(fd):
            original(fd)
            replacement = self.directory / 'replacement'
            replacement.write_text('concurrent receipt')
            os.replace(replacement, self.receipt)
        with patch('os.fsync', side_effect=swap):
            with self.assertRaises(ValueError):
                self.write('next')
        self.assertEqual(self.out.read_text(), 'previous HTML')
        self.assertEqual(self.receipt.read_text(), 'concurrent receipt')
        self.assertFalse(list(self.directory.glob('.ai-view-*')))

    def test_post_publish_unlink_failure_retains_proof_and_reports_failure(self):
        original = Path.unlink
        def fail_receipt(path, *args, **kwargs):
            if path == self.receipt:
                raise OSError('unlink unavailable')
            return original(path, *args, **kwargs)
        with patch.object(Path, 'unlink', fail_receipt):
            with self.assertRaises(OSError):
                self.write('next')
        self.assertEqual(self.out.read_text(), 'next')
        self.assertEqual(self.receipt.read_text(), 'previous packed receipt')

    def test_replaced_receipt_after_publish_is_never_deleted(self):
        import atomic_io
        original = atomic_io.replace_atomic
        def replace(source, target):
            original(source, target)
            replacement = self.directory / 'replacement'
            replacement.write_text('concurrent receipt')
            os.replace(replacement, self.receipt)
        with patch.object(atomic_io, 'replace_atomic', replace):
            with self.assertRaises(ValueError):
                self.write('next')
        self.assertEqual(self.receipt.read_text(), 'concurrent receipt')

    @unittest.skipIf(os.name == 'nt', 'link privilege differs on Windows')
    def test_linked_receipts_reject_before_publish_without_removing_target(self):
        other = self.cache / 'other'
        self.receipt.rename(other)
        self.receipt.symlink_to(other)
        with self.assertRaises(ValueError):
            self.write('next')
        self.assertTrue(self.receipt.is_symlink())
        self.assertEqual(other.read_text(), 'previous packed receipt')
        self.assertEqual(self.out.read_text(), 'previous HTML')
        self.receipt.unlink()
        os.link(other, self.receipt)
        with self.assertRaises(ValueError):
            self.write('next')
        self.assertEqual(other.read_text(), 'previous packed receipt')
        self.assertEqual(self.out.read_text(), 'previous HTML')


if __name__ == '__main__':
    unittest.main()
