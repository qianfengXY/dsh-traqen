import json
import os
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import code_index as index
import diagnostics
import fingerprint_bundle as bundle
from owned_inputs import hash_owned


class WindowsStampTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name).resolve()
        self.path = root / 'build' / 'index.json'
        self.path.parent.mkdir()
        self.path.write_bytes(b'{}')
        self.readers = (lambda: index.read_owned_code_index(self.path, root),
                        lambda: hash_owned(self.path, root), lambda: bundle._read(self.path, root))

    def simulate(self, read, *, windows=True, creation=True, field=None, during=False):
        actual, lstat = os.fstat, Path.lstat
        def clone(info, change):
            values = {key: getattr(info, key) for key in dir(info) if key.startswith('st_')}
            values.update(st_birthtime_ns=100, st_ctime_ns=change)
            return SimpleNamespace(**values)
        def named(path):
            info = lstat(path)
            return clone(info, 100 if creation else 200) if path == self.path else info
        calls = 0
        def handle(fd):
            nonlocal calls
            info = clone(actual(fd), 200)
            if field and (not during or calls):
                setattr(info, field, getattr(info, field, 0) + 1)
            calls += 1
            return info
        with patch.object(index, '_WINDOWS', windows), patch.object(Path, 'lstat', named), patch.object(os, 'fstat', handle):
            read()
        self.assertGreaterEqual(calls, 2)

    def test_windows_both_clocks(self):
        for read in self.readers:
            for creation in (True, False):
                self.simulate(read, creation=creation)
            with self.assertRaises(ValueError):
                self.simulate(read, windows=False)

    def test_open_identity(self):
        for read in self.readers:
            for field in ('st_ino', 'st_size', 'st_file_attributes', 'st_mtime_ns'):
                with self.assertRaises(ValueError):
                    self.simulate(read, field=field)

    def test_read_mutation(self):
        for read in self.readers:
            for field in ('st_ctime_ns', 'st_mtime_ns'):
                with self.assertRaises(ValueError):
                    self.simulate(read, field=field, during=True)

    def test_identity_frame(self):
        try:
            self.simulate(self.readers[0], field='st_ino')
        except index.CodeIndexIdentityError as error:
            marker = diagnostics.diagnostic_marker(error, 'FILE_FACTS')
            value = json.loads(marker[len(diagnostics.MARKER_PREFIX):])
            self.assertEqual(value['module'], 'code_index')
            self.assertEqual(value['kind'], 'CodeIndexIdentityError')
            self.assertEqual(value['code'], 'CODE_INDEX_IDENTITY')
            self.assertGreater(value['line'], 0)
            self.assertNotIn(str(self.path.parent), marker)
        else:
            self.fail('identity mismatch accepted')
