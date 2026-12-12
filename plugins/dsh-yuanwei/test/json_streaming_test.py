#!/usr/bin/env python3
"""Small, runtime-free regression tests for ai_bridge JSON streaming."""
import ast
import hashlib
import io
import json
import os
from pathlib import Path
import tempfile
import types
import unittest
from unittest import mock


def load_helpers():
    source = Path(__file__).resolve().parents[1] / 'ai_bridge.py'
    tree = ast.parse(source.read_text(encoding='utf-8'), filename=str(source))
    names = {'encoded', '_json_chunks', 'digest', 'atomic_json'}
    functions = [node for node in tree.body
                 if isinstance(node, ast.FunctionDef) and node.name in names]
    if {node.name for node in functions} != names:
        raise AssertionError('missing scoped JSON helper')
    module = types.ModuleType('json_helpers_under_test')
    module.__dict__.update(json=json, hashlib=hashlib, os=os,
                           Path=Path, tempfile=tempfile)
    exec(compile(ast.Module(body=functions, type_ignores=[]), str(source), 'exec'),
         module.__dict__)
    return module


def old_encoded(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True,
                       separators=(',', ':')) + '\n').encode('utf-8')


class JsonStreamingTest(unittest.TestCase):
    def setUp(self):
        self.helpers = load_helpers()
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.target = Path(self.directory.name) / 'target.json'
        self.original = b'original target\n'
        self.target.write_bytes(self.original)

    def assert_preserved_and_clean(self):
        self.assertEqual(self.target.read_bytes(), self.original)
        self.assertEqual(set(Path(self.directory.name).iterdir()), {self.target})

    def test_bytes_hash_and_atomic_match_old_encoding(self):
        fixtures = (
            None, True, False, 0, -10, 2 ** 80,
            1.25, -0.0, 1e-100, 1e100,
            float('nan'), float('inf'), float('-inf'),
            '', '中文 café 🐈\n\t"\\',
            [], {}, (), (1, '二', None),
            {9: 'nine', -2: 'minus', 0: 'zero'},
            {'z': [1, {'é': (False, -0.0)}], 'a': '先'},
            {'floats': [float('nan'), float('inf'), float('-inf')]},
        )
        for value in fixtures:
            with self.subTest(value=value):
                expected = old_encoded(value)
                self.assertEqual(self.helpers.encoded(value), expected)
                streamed = io.BytesIO()
                last = None
                for chunk in self.helpers._json_chunks(value):
                    self.assertIsInstance(chunk, bytes)
                    streamed.write(chunk)
                    last = chunk
                self.assertEqual(last, b'\n')
                self.assertEqual(streamed.getvalue(), expected)
                self.assertEqual(self.helpers.digest(value), hashlib.sha256(expected).hexdigest())
                self.helpers.atomic_json(self.target, value)
                self.assertEqual(self.target.read_bytes(), expected)
                self.assertEqual(set(Path(self.directory.name).iterdir()), {self.target})

    def test_failure_categories_match_and_atomic_cleans(self):
        circular = []
        circular.append(circular)
        fixtures = ('\ud800', {'bad': '\udfff'}, circular, object(),
                    {'ok': [1, object()]}, {1: 'one', 'two': 2})
        for value in fixtures:
            with self.subTest(value=repr(value)):
                try:
                    old_encoded(value)
                except Exception as error:
                    expected_error = type(error)
                else:
                    self.fail('invalid fixture unexpectedly encoded')
                with self.assertRaises(expected_error):
                    self.helpers.encoded(value)
                with self.assertRaises(expected_error):
                    self.helpers.digest(value)
                with self.assertRaises(expected_error):
                    self.helpers.atomic_json(self.target, value)
                self.assert_preserved_and_clean()

    def test_digest_and_atomic_do_not_call_encoded(self):
        value = {'a': ['一', 2, -0.0]}
        expected = old_encoded(value)
        with mock.patch.object(self.helpers, 'encoded', side_effect=AssertionError('not streaming')):
            self.assertEqual(self.helpers.digest(value), hashlib.sha256(expected).hexdigest())
            self.helpers.atomic_json(self.target, value)
        self.assertEqual(self.target.read_bytes(), expected)

    def test_digest_updates_per_chunk(self):
        hasher = mock.Mock()
        hasher.hexdigest.return_value = 'incremental'
        chunks = (b'{', b'}', b'\n')
        with mock.patch.object(self.helpers, '_json_chunks', return_value=iter(chunks)), \
                mock.patch.object(hashlib, 'sha256', return_value=hasher) as factory:
            self.assertEqual(self.helpers.digest({}), 'incremental')
        factory.assert_called_once_with()
        self.assertEqual(hasher.update.call_args_list, [mock.call(chunk) for chunk in chunks])

    def test_atomic_writes_per_chunk(self):
        real_fdopen = os.fdopen
        write_count = 0
        last_chunk = None

        def recording_fdopen(fd, mode):
            self.assertEqual(mode, 'wb')
            stream = real_fdopen(fd, mode)
            wrapper = mock.MagicMock(wraps=stream)
            wrapper.__enter__.return_value = wrapper
            wrapper.__exit__.side_effect = stream.__exit__

            def write(chunk):
                nonlocal write_count, last_chunk
                write_count += 1
                last_chunk = chunk
                return stream.write(chunk)

            wrapper.write.side_effect = write
            return wrapper

        with mock.patch.object(os, 'fdopen', side_effect=recording_fdopen):
            self.helpers.atomic_json(self.target, {'a': 1})
        self.assertGreater(write_count, 1)
        self.assertEqual(last_chunk, b'\n')
        self.assertEqual(self.target.read_bytes(), old_encoded({'a': 1}))

    def test_partial_write_failure_preserves_target_and_cleans(self):
        real_fdopen = os.fdopen
        calls = 0

        def failing_fdopen(fd, mode):
            stream = real_fdopen(fd, mode)
            wrapper = mock.MagicMock(wraps=stream)
            wrapper.__enter__.return_value = wrapper
            wrapper.__exit__.side_effect = stream.__exit__

            def write(chunk):
                nonlocal calls
                calls += 1
                if calls == 2:
                    raise OSError('injected write failure')
                return stream.write(chunk)

            wrapper.write.side_effect = write
            return wrapper

        with mock.patch.object(os, 'fdopen', side_effect=failing_fdopen), \
                mock.patch.object(os, 'replace') as replace:
            with self.assertRaisesRegex(OSError, 'injected write failure'):
                self.helpers.atomic_json(self.target, {'a': [1, 2]})
        self.assertEqual(calls, 2)
        replace.assert_not_called()
        self.assert_preserved_and_clean()

    def test_replace_failure_preserves_target_and_cleans(self):
        with mock.patch.object(os, 'replace', side_effect=OSError('injected replace failure')):
            with self.assertRaisesRegex(OSError, 'injected replace failure'):
                self.helpers.atomic_json(self.target, {'a': 1})
        self.assert_preserved_and_clean()

    def test_encoding_failure_after_output_preserves_target_and_cleans(self):
        with mock.patch.object(os, 'replace') as replace:
            with self.assertRaises(UnicodeEncodeError):
                self.helpers.atomic_json(self.target, ['valid prefix', '\ud800'])
        replace.assert_not_called()
        self.assert_preserved_and_clean()


if __name__ == '__main__':
    unittest.main()
