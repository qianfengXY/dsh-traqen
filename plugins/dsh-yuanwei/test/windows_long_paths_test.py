import os
from pathlib import Path, PureWindowsPath
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from runtime.viewer.winpaths import extended, io_path
from owned_inputs import hash_owned
from fingerprint_bundle import _owned


class LongPaths(unittest.TestCase):
    def test_spelling(self):
        for root, expected in [(r'C:\cache', r'\\?\C:\cache'),
                               (r'\\server\share\cache', r'\\?\UNC\server\share\cache')]:
            self.assertEqual(str(extended(root)), expected)
            self.assertEqual(extended(root + r'\a\b').relative_to(extended(root)), PureWindowsPath('a/b'))
            with self.assertRaises(ValueError):
                extended(root + '2').relative_to(extended(root))
        for bad in [r'C:cache', r'\cache', r'C:\a\..\b', r'C:\a.', 'C:\\x ',
                    r'\\?\C:\cache', r'\\.\C:\cache', r'C:\cache\x:ads']:
            with self.assertRaises(ValueError):
                extended(bad)

    @unittest.skipUnless(os.name == 'nt', 'Win32 identity')
    def test_real_identity_and_link(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache = Path(tmp).resolve()
            leaf = cache.joinpath(*(['deep' * 10] * 7), 'A.java')
            native = io_path(leaf)
            io_path(cache).mkdir(exist_ok=True)
            native.parent.mkdir(parents=True)
            try:
                native.write_bytes(b'')
                self.assertEqual(native.resolve(strict=True).relative_to(io_path(cache).resolve(strict=True)), leaf.relative_to(cache))
                self.assertEqual(os.path.realpath(native), str(native.resolve(strict=True)))
                self.assertEqual(_owned(leaf, cache), leaf)
                self.assertEqual(hash_owned(leaf, cache), 'e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855')
                with self.assertRaises(ValueError):
                    _owned(native, cache)
                os.link(native, cache / 'link')
                with self.assertRaises(ValueError):
                    _owned(leaf, cache)
                with self.assertRaises(ValueError):
                    hash_owned(leaf, cache)
            finally:
                import shutil
                shutil.rmtree(io_path(cache / leaf.relative_to(cache).parts[0]))
