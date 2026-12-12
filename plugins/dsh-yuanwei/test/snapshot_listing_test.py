"""Synthetic streaming Git listings only: no Git/Java/Host/model child runs."""
import importlib.util
from pathlib import Path
import tempfile
import tracemalloc
import unittest
from unittest.mock import patch

SPEC = importlib.util.spec_from_file_location('snapshot_listing', Path(__file__).resolve().parents[1] / 'snapshot.py')
snapshot = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(snapshot)


class ListingFinished(Exception):
    pass


class Stream:
    def __init__(self, chunks):
        self.chunks = iter(chunks)
        self.closed = False
        self.total = 0

    def read(self, size):
        assert size <= 64 * 1024
        block = next(self.chunks, b'')
        assert len(block) <= size
        self.total += len(block)
        return block

    def close(self):
        self.closed = True


class Child:
    def __init__(self, chunks):
        self.stdout = Stream(chunks)
        self.reaped = False
        self.killed = False

    def wait(self, **kwargs):
        self.reaped = True
        return 0

    def poll(self):
        return 0 if self.reaped else None

    def kill(self):
        self.killed = True


class ListingTests(unittest.TestCase):
    def simulate(self, chunks, expected=ListingFinished, pattern=None, members=2_000_000, budget=None):
        child = Child(chunks)
        with tempfile.TemporaryDirectory() as tmp, patch.object(snapshot, 'repository_context', return_value=(Path(tmp), 'project/')), patch.object(snapshot.subprocess, 'Popen', return_value=child), patch.object(snapshot.subprocess, 'run', side_effect=ListingFinished), patch.object(snapshot, 'MAX_MEMBERS', members), patch.object(snapshot, 'MAX_LISTING_BYTES', snapshot.MAX_LISTING_BYTES if budget is None else budget):
            with self.assertRaisesRegex(expected, pattern or ''):
                snapshot.snapshot(tmp, 'a' * 40, Path(tmp) / 'out')
        self.assertTrue(child.stdout.closed)
        self.assertTrue(child.reaped)
        return child

    def test_split_unicode_and_trailing_nul(self):
        raw = 'project/src/main/java/中文😀.java\0'.encode()
        child = self.simulate((raw[i:i+1] for i in range(len(raw))))
        self.assertFalse(child.killed)
        self.simulate([raw[:-1]], ValueError, 'unterminated path record')
        self.simulate([], ValueError, 'no standard Java sources')

    def test_invalid_utf8_including_excluded_names(self):
        for bad in [b'\xff', b'\xc0\xaf', b'\xed\xa0\x80', b'\xf0\x9f']:
            with self.subTest(bad=bad):
                child = self.simulate([b'other/' + bad + b'\0'], UnicodeDecodeError)
                self.assertTrue(child.killed)

    def test_record_and_pending_limits(self):
        prefix = b'project/src/main/java/'
        exact = prefix + b'x' * (65536 - len(prefix) - 5) + b'.java'
        self.assertEqual(len(exact), 65536)
        self.simulate([exact, b'\0'])
        self.simulate([exact, b'x\0'], ValueError, 'path record limit')
        self.simulate([exact, b'x'], ValueError, 'path record limit')
        self.simulate([b'x' * 65536, b'x' * 65536], ValueError, 'path record limit')

    def test_selected_member_cap_and_total_budget_remain_enforced(self):
        self.assertEqual(snapshot.MAX_MEMBERS, 2_000_000)
        rows = [b'other/a\0', b'project/src/main/java/A.java\0', b'project/b\0', b'project/c\0']
        self.simulate(rows, members=3)
        self.simulate(rows + [b'project/d\0'], ValueError, 'path member limit', members=3)
        self.simulate(rows, ValueError, 'path listing limit', budget=12)

    def test_more_than_16mib_stream_has_bounded_live_parser_allocations(self):
        chunk = (b'other/' + b'x' * 100 + b'\0') * 128
        self.assertLess(len(chunk), 65536)
        def chunks():
            total = 0
            while total <= 17 * 1024 * 1024:
                total += len(chunk)
                yield chunk
            yield b'project/src/main/java/A.java\0'
        tracemalloc.start()
        try:
            child = self.simulate(chunks())
            _, peak = tracemalloc.get_traced_memory()
        finally:
            tracemalloc.stop()
        self.assertGreater(child.stdout.total, 16 * 1024 * 1024)
        self.assertLess(peak, 3 * 1024 * 1024)


if __name__ == '__main__':
    unittest.main()
