"""Small stdlib-only code-index tests; no runtime, Java, models or large fixtures."""
import importlib.util
import inspect
import json
import os
from pathlib import Path
import stat
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

SPEC = importlib.util.spec_from_file_location(
    'owned_code_index', Path(__file__).resolve().parents[1] / 'code_index.py')
reader = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(reader)


class CodeIndexTest(unittest.TestCase):
    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory(prefix='code-index-test-')
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name).resolve()
        self.cache = self.root / 'cache'
        self.directory = self.cache / 'build'
        self.directory.mkdir(parents=True)
        self.path = self.directory / 'index.json'
        self.path.write_bytes(b'{"nodes":[]}')

    def read(self, budget=128, path=None, cache=None):
        return reader._read_owned_code_index(
            self.path if path is None else path,
            self.cache if cache is None else cache, budget)

    def rejected(self, callback, exception=reader.CodeIndexError):
        with self.assertRaises(exception) as raised:
            callback()
        expected = ('Code index size limit exceeded' if
                    exception is reader.CodeIndexLimitError else 'Code index rejected')
        self.assertEqual(str(raised.exception), expected)
        self.assertTrue(raised.exception.__suppress_context__)

    def test_public_api_fixed_budget(self):
        self.assertEqual(list(inspect.signature(reader.read_owned_code_index).parameters),
                         ['path', 'cache'])
        self.assertEqual(reader.CODE_INDEX_BUDGET, 256 * 1024 * 1024)
        with patch.object(reader, '_read_owned_code_index', return_value={}) as call:
            self.assertEqual(reader.read_owned_code_index(self.path, self.cache), {})
        call.assert_called_once_with(self.path, self.cache, 256 * 1024 * 1024)
        with self.assertRaises(TypeError):
            reader.read_owned_code_index(self.path, self.cache, budget=1)

    def test_public_reads_owned_json(self):
        self.assertEqual(reader.read_owned_code_index(self.path, self.cache), {'nodes': []})

    def test_exact_byte_boundary_and_split_unicode(self):
        value = {'nodes': ['中🙂é', 'abc']}
        raw = json.dumps(value, ensure_ascii=False).encode('utf-8')
        self.path.write_bytes(raw)
        with patch.object(reader, '_READ_CHUNK', 2):
            self.assertEqual(self.read(len(raw)), value)
            self.assertEqual(self.read(len(raw) + 1), value)
            self.rejected(lambda: self.read(len(raw) - 1), reader.CodeIndexLimitError)

    def test_oversize_has_zero_open_and_read(self):
        with patch.object(reader.os, 'open') as opened, patch.object(reader.os, 'read') as read:
            self.rejected(lambda: self.read(3), reader.CodeIndexLimitError)
        opened.assert_not_called()
        read.assert_not_called()

    def test_growth_is_bounded_to_budget_plus_one(self):
        self.path.write_bytes(b'{}')
        actual_read = os.read
        requested, received = [], []

        def growing(fd, count):
            if not requested:
                with self.path.open('ab') as writer:
                    writer.write(b' ' * 100)
            requested.append(count)
            data = actual_read(fd, count)
            received.append(len(data))
            return data

        with patch.object(reader.os, 'read', side_effect=growing), patch.object(reader, '_READ_CHUNK', 4):
            self.rejected(lambda: self.read(13), reader.CodeIndexLimitError)
        self.assertEqual(sum(received), 14)
        self.assertEqual(sum(requested), 14)
        self.assertTrue(all(0 < count <= 4 for count in requested))

    def test_short_reads_keep_total_bounded(self):
        self.path.write_bytes(b'{}' + b' ' * 9)
        actual_read = os.read
        received = []

        def short(fd, count):
            data = actual_read(fd, min(2, count))
            received.append(len(data))
            return data

        with patch.object(reader.os, 'read', side_effect=short):
            self.assertEqual(self.read(11), {})
        self.assertEqual(sum(received), 11)

    def test_invalid_utf8_json_and_constants_have_fixed_errors(self):
        for raw in (b'"\xff"', b'"\xe4\xb8', b'{"secret-value":', b'',
                    b'{"secret": NaN}', b'{"secret": Infinity}', b'{} trailing',
                    b'\xef\xbb\xbf{}'):
            with self.subTest(raw=raw):
                self.path.write_bytes(raw)
                self.rejected(self.read)

    def test_payload_is_data_not_executable(self):
        payload = {'__class__': '__import__("os").system("never")',
                   'get': 'property', 'constructor': {'prototype': 'data'}}
        self.path.write_text(json.dumps(payload))
        self.assertEqual(self.read(512), payload)

    def test_no_custom_path_getters_are_called(self):
        class Trap:
            def __fspath__(self):
                raise AssertionError('must not execute')
        self.rejected(lambda: self.read(path=Trap()))
        self.rejected(lambda: self.read(cache=Trap()))

    def test_outside_cache_and_parent_traversal(self):
        outside = self.root / 'secret.json'
        outside.write_bytes(b'{}')
        self.rejected(lambda: self.read(path=outside))
        self.rejected(lambda: self.read(path=self.directory / '..' / 'build' / 'index.json'))
        self.rejected(lambda: self.read(path=self.cache))
        self.rejected(lambda: self.read(path=self.cache / 'missing.json'))

    def test_symlink_leaf_directory_and_cache_rejected(self):
        leaf = self.directory / 'link.json'
        leaf.symlink_to(self.path)
        self.rejected(lambda: self.read(path=leaf))
        directory = self.cache / 'linked-build'
        directory.symlink_to(self.directory, target_is_directory=True)
        self.rejected(lambda: self.read(path=directory / 'index.json'))
        cache_alias = self.root / 'linked-cache'
        cache_alias.symlink_to(self.cache, target_is_directory=True)
        self.rejected(lambda: self.read(path=cache_alias / 'build/index.json', cache=cache_alias))

    def test_alias_above_boundary_allowed_without_erasing_internal_links(self):
        alias = self.root / 'upper-alias'
        alias.symlink_to(self.root, target_is_directory=True)
        cache = alias / 'cache'
        self.assertEqual(self.read(path=cache / 'build/index.json', cache=cache), {'nodes': []})
        self.assertEqual(self.read(path=self.path, cache=cache), {'nodes': []})
        linked = self.cache / 'linked-build'
        linked.symlink_to(self.directory, target_is_directory=True)
        self.rejected(lambda: self.read(path=cache / 'linked-build/index.json', cache=cache))

    def test_hardlink_rejected_before_read(self):
        os.link(self.path, self.directory / 'second.json')
        with patch.object(reader.os, 'read') as read:
            self.rejected(self.read)
        read.assert_not_called()

    def test_nonregular_directory_and_fifo_rejected_before_open(self):
        with patch.object(reader.os, 'open') as opened:
            self.rejected(lambda: self.read(path=self.directory))
        opened.assert_not_called()
        if hasattr(os, 'mkfifo'):
            fifo = self.directory / 'fifo'
            os.mkfifo(fifo)
            with patch.object(reader.os, 'open') as opened:
                self.rejected(lambda: self.read(path=fifo))
            opened.assert_not_called()

    def test_reparse_attribute_rejected(self):
        actual_lstat = Path.lstat

        def reparse(path, *args, **kwargs):
            info = actual_lstat(path, *args, **kwargs)
            if path == self.path:
                return SimpleNamespace(st_mode=stat.S_IFREG | 0o600, st_file_attributes=0x400)
            return info

        with patch.object(Path, 'lstat', reparse):
            self.rejected(self.read)

    @unittest.skipUnless(hasattr(os, 'getuid'), 'POSIX owner check')
    def test_foreign_owner_rejected(self):
        with patch.object(reader.os, 'getuid', return_value=os.getuid() + 1):
            self.rejected(self.read)

    def test_open_identity_race_rejected_before_read(self):
        other = self.directory / 'other.json'
        other.write_bytes(b'{}')
        actual_open = os.open

        def replacement(path, flags):
            return actual_open(other, flags)

        with patch.object(reader.os, 'open', side_effect=replacement), patch.object(reader.os, 'read') as read:
            self.rejected(self.read)
        read.assert_not_called()

    def test_path_replacement_during_read_rejected(self):
        other = self.directory / 'other.json'
        other.write_bytes(self.path.read_bytes())
        actual_read = os.read
        replaced = False

        def replacement(fd, count):
            nonlocal replaced
            data = actual_read(fd, count)
            if not replaced:
                os.replace(other, self.path)
                replaced = True
            return data

        with patch.object(reader.os, 'read', side_effect=replacement):
            self.rejected(self.read)

    def test_in_place_change_during_read_rejected(self):
        actual_read = os.read
        changed = False

        def mutation(fd, count):
            nonlocal changed
            data = actual_read(fd, count)
            if not changed:
                with self.path.open('ab') as writer:
                    writer.write(b' ')
                changed = True
            return data

        with patch.object(reader.os, 'read', side_effect=mutation):
            self.rejected(self.read)

    def _during_read(self, action):
        actual_read = os.read
        changed = False

        def mutation(fd, count):
            nonlocal changed
            data = actual_read(fd, count)
            if not changed:
                action()
                changed = True
            return data

        return patch.object(reader.os, 'read', side_effect=mutation)

    def test_unrelated_sibling_create_delete_during_read_allowed(self):
        def worker():
            for directory in (self.cache, self.directory):
                temporary = directory / 'worker-temporary.json'
                temporary.write_bytes(b'{}')
                temporary.unlink()
                (directory / 'worker-response.json').write_bytes(b'{}')
                # A new subdirectory changes the parent's link count on POSIX.
                (directory / 'worker-stage').mkdir()

        with self._during_read(worker):
            self.assertEqual(self.read(), {'nodes': []})

    def test_directory_inode_replacement_during_read_rejected(self):
        def worker():
            # All paths are known synthetic fixture children under this cache.
            self.directory.rename(self.cache / 'old-build')
            self.directory.mkdir()
            self.path.write_bytes(b'{"nodes":[]}')

        with self._during_read(worker):
            self.rejected(self.read)

    def test_directory_mode_change_during_read_rejected(self):
        mode = stat.S_IMODE(self.directory.stat().st_mode)
        # Windows chmod only toggles READONLY, also covered by _directory_stamp.
        bit = stat.S_IWRITE if os.name == 'nt' else stat.S_IXGRP
        try:
            with self._during_read(lambda: self.directory.chmod(mode ^ bit)):
                self.rejected(self.read)
        finally:
            self.directory.chmod(mode)

    @unittest.skipUnless(hasattr(os, 'getuid'), 'POSIX owner check')
    def test_directory_owner_change_during_read_rejected(self):
        actual_lstat = Path.lstat
        changed = False

        def worker():
            nonlocal changed
            changed = True

        def changed_owner(path, *args, **kwargs):
            info = actual_lstat(path, *args, **kwargs)
            if changed and path == self.directory:
                return SimpleNamespace(st_dev=info.st_dev, st_ino=info.st_ino,
                                       st_mode=info.st_mode, st_uid=info.st_uid + 1,
                                       st_file_attributes=0)
            return info

        with patch.object(Path, 'lstat', changed_owner), self._during_read(worker):
            self.rejected(self.read)

    def test_open_uses_nofollow_and_fd_closes_on_error(self):
        actual_open, actual_close = os.open, os.close
        with patch.object(reader.os, 'open', wraps=actual_open) as opened, \
                patch.object(reader.os, 'close', wraps=actual_close) as closed, \
                patch.object(reader.os, 'read', side_effect=OSError('secret path/value')):
            self.rejected(self.read)
        flags = opened.call_args.args[1]
        if hasattr(os, 'O_NOFOLLOW'):
            self.assertTrue(flags & os.O_NOFOLLOW)
        closed.assert_called_once()


if __name__ == '__main__':
    unittest.main()
