"""Owned progress-transaction regressions; no corpus, model or DSH execution."""
import errno
import json
from pathlib import Path
import sys
import tempfile
import unittest
from types import SimpleNamespace
from unittest import mock

PACKAGE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PACKAGE))
import atomic_io
from diagnostics import diagnostic_marker
import stage_events


class StageEventsTest(unittest.TestCase):
    def directory(self):
        temporary = tempfile.TemporaryDirectory(prefix='owned-stage-')
        self.addCleanup(temporary.cleanup)
        return Path(temporary.name)

    def current(self, directory):
        return json.loads((directory / 'stage-events.json').read_text(encoding='utf-8'))

    def denial(self):
        error = PermissionError(errno.EACCES, 'DUMMY_PRIVATE_TOKEN secret-path password=value')
        error.winerror = 5
        return error

    def test_complete_ordered_events_are_atomically_published(self):
        directory = self.directory()
        stage_events.stage(directory, 'page', 'running')
        stage_events.stage(directory, 'page', 'done')
        value = self.current(directory)
        self.assertEqual([row['state'] for row in value['events']], ['running', 'done'])
        self.assertEqual(value['stages'][0]['state'], 'done')
        self.assertEqual(list(directory.glob('*.tmp')), [])

    def test_history_remains_bounded(self):
        directory = self.directory()
        old = {'version': 1, 'stages': [], 'events': [{'id': 'old', 'sequence': i} for i in range(512)]}
        (directory / 'stage-events.json').write_text(json.dumps(old), encoding='utf-8')
        stage_events.stage(directory, 'page', 'running')
        value = self.current(directory)
        self.assertEqual(len(value['events']), 512)
        self.assertEqual(value['events'][0]['sequence'], 1)
        self.assertEqual(value['events'][-1]['id'], 'page')

    def test_corrupt_history_is_not_silently_replaced(self):
        directory = self.directory()
        target = directory / 'stage-events.json'
        target.write_bytes(b'not-json')
        with self.assertRaises(ValueError):
            stage_events.stage(directory, 'page', 'done')
        self.assertEqual(target.read_bytes(), b'not-json')
        self.assertEqual(list(directory.glob('*.tmp')), [])

    def test_read_denial_does_not_reset_existing_history(self):
        directory = self.directory()
        stage_events.stage(directory, 'page', 'running')
        target = directory / 'stage-events.json'
        before = target.read_bytes()
        with mock.patch.object(stage_events.Path, 'read_text', side_effect=self.denial()):
            with self.assertRaises(stage_events.StageWriteError):
                stage_events.stage(directory, 'page', 'done')
        self.assertEqual(target.read_bytes(), before)
        self.assertEqual(list(directory.glob('*.tmp')), [])

    def test_transient_native_code_reuses_same_transaction_and_recovers(self):
        directory = self.directory()
        stage_events.stage(directory, 'page', 'running')
        native_replace = atomic_io.os.replace
        calls = []
        def observed(source, target):
            calls.append((source, target))
            if len(calls) == 1:
                raise self.denial()
            return native_replace(source, target)
        with mock.patch.object(atomic_io, 'IS_WINDOWS', True), \
                mock.patch.object(atomic_io.os, 'replace', side_effect=observed), \
                mock.patch.object(atomic_io.time, 'sleep') as sleep:
            stage_events.stage(directory, 'page', 'done')
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[0], calls[1])
        sleep.assert_called_once_with(0.010)
        self.assertEqual(self.current(directory)['stages'][0]['state'], 'done')
        self.assertEqual(list(directory.glob('*.tmp')), [])

    def test_permanent_denial_preserves_target_cleans_only_temp_and_reports_safe_code(self):
        directory = self.directory()
        stage_events.stage(directory, 'page', 'running')
        target = directory / 'stage-events.json'
        before = target.read_bytes()
        with mock.patch.object(atomic_io, 'IS_WINDOWS', True), \
                mock.patch.object(atomic_io.os, 'replace', side_effect=self.denial()) as replace, \
                mock.patch.object(atomic_io.time, 'sleep'):
            with self.assertRaises(stage_events.StageWriteError) as caught:
                stage_events.stage(directory, 'page', 'done')
        self.assertEqual(replace.call_count, 6)
        self.assertEqual(target.read_bytes(), before)
        self.assertEqual(list(directory.glob('*.tmp')), [])
        marker = diagnostic_marker(caught.exception, 'STAGE_WRITE')
        self.assertIn('CACHE_ACCESS_DENIED', marker)
        for forbidden in ('DUMMY_PRIVATE_TOKEN', 'secret-path', 'password', str(directory)):
            self.assertNotIn(forbidden, marker)

    def test_interrupt_is_not_retried_or_masked_and_temp_is_cleaned(self):
        directory = self.directory()
        stage_events.stage(directory, 'page', 'running')
        with mock.patch.object(stage_events, 'replace_atomic', side_effect=KeyboardInterrupt()):
            with self.assertRaises(KeyboardInterrupt):
                stage_events.stage(directory, 'page', 'done')
        self.assertEqual(self.current(directory)['stages'][0]['state'], 'running')
        self.assertEqual(list(directory.glob('*.tmp')), [])

    def test_exclusive_temp_collision_never_deletes_preexisting_file(self):
        directory = self.directory()
        stage_events.stage(directory, 'page', 'running')
        collision = directory / 'stage-events.json.ownedcollision.tmp'
        collision.write_bytes(b'preexisting-owned-control')
        with mock.patch.object(stage_events.uuid, 'uuid4', return_value=SimpleNamespace(hex='ownedcollision')):
            with self.assertRaises(stage_events.StageWriteError):
                stage_events.stage(directory, 'page', 'done')
        self.assertEqual(collision.read_bytes(), b'preexisting-owned-control')
        self.assertEqual(self.current(directory)['stages'][0]['state'], 'running')

    def test_linked_metadata_is_rejected_before_read_or_overwrite(self):
        directory = self.directory()
        with mock.patch.object(stage_events.Path, 'is_symlink', return_value=True), \
                mock.patch.object(stage_events.Path, 'read_text') as read:
            with self.assertRaises(ValueError):
                stage_events.stage(directory, 'page', 'done')
        read.assert_not_called()
        self.assertEqual(list(directory.iterdir()), [])

    def test_page_end_real_open_reader_platform_contract(self):
        directory = self.directory()
        target = directory / 'stage-events.json'
        view = directory / 'view.html'
        if sys.platform == 'win32':
            from atomic_io_test import WindowsReadHandle
            holder = None
            try:
                with self.assertRaises(stage_events.StageWriteError):
                    with stage_events.measure(directory, 'page'):
                        view.write_bytes(b'<!doctype html><title>Owned completed page</title>')
                        holder = WindowsReadHandle(target, share_delete=False)
                self.assertTrue(view.is_file())
                self.assertEqual(self.current(directory)['stages'][0]['state'], 'running')
                self.assertEqual(list(directory.glob('*.tmp')), [])
            finally:
                if holder is not None:
                    holder.close()
            stage_events.stage(directory, 'page', 'done')
        else:
            reader = None
            try:
                with stage_events.measure(directory, 'page'):
                    view.write_bytes(b'<!doctype html><title>Owned completed page</title>')
                    reader = target.open('rb')
                self.assertIn(b'running', reader.read())
            finally:
                if reader is not None:
                    reader.close()
        self.assertEqual(self.current(directory)['stages'][0]['state'], 'done')


if __name__ == '__main__':
    unittest.main()
