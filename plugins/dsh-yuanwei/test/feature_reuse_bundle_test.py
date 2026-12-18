"""Tiny read-only v4 consumption regressions; no Java, models or real analyzer."""
import copy
import importlib.util
import json
from pathlib import Path
import sys
import tempfile
import types
import unittest
from unittest.mock import patch, Mock

PACKAGE = Path(__file__).resolve().parents[1]
ROOT = PACKAGE.parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(PACKAGE))
import feature_reuse as reuse
import fingerprint_bundle as bundle
from viewer import plugin_privacy

OLD, NEW = 'a' * 40, 'b' * 40
FILE = 'src/main/java/Tiny.java'


class FeatureReuseBundleTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.cache = Path(self.temp.name).resolve()
        self.repo = self.cache / 'repo'
        self.repo.mkdir()
        self.previous = self.cache / 'old'
        self.directory = self.cache / 'current'
        self.package = self.cache / 'package'
        (self.package / 'runtime').mkdir(parents=True)
        for name in ('scope_signatures.py', 'source-rules.json', 'runtime/traqen-java.jar'):
            (self.package / name).write_text('fixture only')
        self.old = self.graph(OLD, 1)
        self.raw = self.graph(NEW, 2)
        for directory, graph in ((self.previous, self.old), (self.directory, self.raw)):
            snapshot = directory / 'snapshot'
            (snapshot / FILE).parent.mkdir(parents=True)
            (snapshot / FILE).write_text('void f() {}\nvoid f() {}\n')
            (directory / 'index.json').write_text(json.dumps(graph))
            (directory / 'snapshot-source.json').write_text(json.dumps({
                'version': 1, 'root': str(self.repo), 'commit': graph['source']['commit']}))
        self.index = plugin_privacy.plugin_index(self.raw)
        self.data = {'source': {'indexCommit': OLD}, 'features': [{
            'id': 'f_test0001', 'title': 'Immutable title', 'summary': 'Immutable prose',
            'bindings': [{'node': 'method', 'role': 'method'}],
            'statements': [{'text': 'Immutable statement', 'evidence': [
                {'type': 'code', 'file': FILE, 'startLine': 1, 'endLine': 1}]}]}]}
        self.inputs = {'sourceCommit': OLD}
        self.kwargs = dict(trusted_repo=self.repo, trusted_commit=NEW, trusted_previous_commit=OLD)
        privacy = patch.dict(sys.modules, {'_yuanwei_viewer.plugin_privacy': plugin_privacy})
        privacy.start()
        self.addCleanup(privacy.stop)
        for target in ('java', 'current_baseline'):
            guard = patch.object(reuse, target, side_effect=AssertionError('No Java/rebuild'))
            guard.start()
            self.addCleanup(guard.stop)
        context = patch.object(reuse, 'repository_context', return_value=(self.repo, ''))
        self.context = context.start()
        self.addCleanup(context.stop)
        # Any unexpected process, including Java or a model launcher, fails.
        process = patch('subprocess.Popen', side_effect=AssertionError('No subprocess'))
        process.start()
        self.addCleanup(process.stop)

    def graph(self, commit, line):
        return {'schemaVersion': 1, 'source': {'commit': commit, 'repo': 'SECRET'},
                'analyzer': {'name': 'fixture', 'version': '1'}, 'edges': [], 'diagnostics': [],
                'nodes': [{'id': 'method', 'kind': 'symbol', 'symbolKind': 'method',
                           'description': 'SECRET', 'evidence': {
                               'file': FILE, 'startLine': line, 'endLine': line}}]}

    def project(self, **kwargs):
        return reuse.project(self.data, self.inputs, {}, self.index, self.directory / 'snapshot',
                             self.directory, self.cache, self.previous, **kwargs)

    def seal(self, destination, source, commit, prefix=''):
        (destination / (prefix + 'fingerprints.json')).write_text(json.dumps({'method': 'c' * 64}))
        (destination / (prefix + 'file-facts.json')).write_text(json.dumps({'files': {FILE: {'methods': []}}}))
        identity = bundle.compute_identity(index_path=source / 'index.json', snapshot=source / 'snapshot',
            cache_root=self.cache, trusted_repo=self.repo, trusted_git_root=self.repo,
            trusted_commit=commit, package_root=self.package)
        manifest = bundle.make_manifest(identity, directory=destination, cache_root=self.cache, prefix=prefix)
        (destination / (prefix + 'fingerprints-manifest.json')).write_text(json.dumps(manifest))

    def real_loader(self, **kwargs):
        return bundle.load_bundle(**kwargs, package_root=self.package)

    def test_t129_code_advanced_while_ai_receipt_predates_long_paths(self):
        self.package = PACKAGE
        self.seal(self.directory, self.directory, NEW)
        self.seal(self.directory, self.directory, NEW, 'previous-')
        self.seal(self.previous, self.previous, OLD)
        path = self.previous / 'fingerprints-manifest.json'
        receipt = json.loads(path.read_bytes())
        receipt['scopeImplementation'] = '94b671fbb9ade5358d5d038cdc1a34f7cd33bd00ead86ab7f860646f9ca4e133'
        path.write_text(json.dumps(receipt))
        before = path.read_bytes()
        with patch('scope_signatures.mapper_sql_signatures', return_value={}), \
             patch('scope_signatures.referenced_config_signatures', return_value={}), \
             patch('scope_signatures.enrich_fingerprints', return_value={'method': 'c' * 64}) as derive:
            projected, status, impact = self.project(**self.kwargs)
            self.assertEqual(status['features'][0]['status'], 'verified')
            self.assertEqual(path.read_bytes(), before)
            derive.assert_called_once()
            derive.return_value = {'method': 'd' * 64}
            with self.assertRaisesRegex(ValueError, reuse.BUNDLE_ERROR):
                self.project(**self.kwargs)
            derive.reset_mock()
            path.write_text(json.dumps(dict(receipt, snapshotSha256='0' * 64)))
            with self.assertRaisesRegex(ValueError, reuse.BUNDLE_ERROR):
                self.project(**self.kwargs)
            derive.assert_not_called()

    def test_mock_loader_binds_old_raw_and_snapshot_not_current_or_projection(self):
        original = copy.deepcopy(self.data)
        with patch.object(reuse, 'load_bundle', return_value=({'method': 'c' * 64}, {})) as load:
            projected, status, impact = self.project(**self.kwargs)
        calls = [call.kwargs for call in load.call_args_list]
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[0]['index_path'], self.directory / 'index.json')
        self.assertEqual(calls[0]['snapshot'], self.directory / 'snapshot')
        self.assertEqual(calls[1]['index_path'], self.previous / 'index.json')
        self.assertEqual(calls[1]['snapshot'], self.previous / 'snapshot')
        self.assertEqual(calls[1]['directory'], self.directory)
        self.assertEqual(calls[1]['prefix'], 'previous-')
        self.assertEqual(calls[1]['trusted_commit'], OLD)
        self.assertEqual(calls[1]['trusted_repo'], self.repo)
        self.assertEqual(self.data, original)
        self.assertEqual(projected['features'][0]['summary'], 'Immutable prose')
        self.assertEqual(projected['features'][0]['statements'][0]['evidence'][0]['startLine'], 2)
        self.assertEqual(status['features'][0]['status'], 'verified')
        self.assertFalse(impact['sourceChanged'])

    def test_new_snapshot_missing_reports_owned_inner_frame_only(self):
        import diagnostics
        self.seal(self.directory, self.directory, NEW)
        self.seal(self.previous, self.previous, OLD)
        # Windows can enumerate a name but fail the subsequent long-path lstat.
        target = self.directory / 'snapshot' / FILE
        original = Path.lstat
        def inaccessible(path, *args, **kwargs):
            from runtime.viewer.winpaths import io_path
            if path == io_path(target):
                raise FileNotFoundError(str(target))
            return original(path, *args, **kwargs)
        fault = patch.object(Path, 'lstat', inaccessible)
        fault.start()
        self.addCleanup(fault.stop)
        with patch.object(reuse, 'load_bundle', side_effect=self.real_loader), self.assertRaises(ValueError) as caught:
            self.project(**self.kwargs)
        marker = diagnostics.diagnostic_marker(caught.exception, 'AI_PREPARE', location=True)
        value = json.loads(marker[len(diagnostics.MARKER_PREFIX):])
        self.assertEqual((value['kind'], value['module'], value['code']),
                         ('FileNotFoundError', 'fingerprint_bundle', 'INPUT_INVALID'))
        self.assertGreater(value['line'], 0)
        self.assertNotIn(str(self.directory), marker)

    def test_real_v4_and_previous_unprefixed_fallback(self):
        self.seal(self.directory, self.directory, NEW)
        self.seal(self.previous, self.previous, OLD)
        with patch.object(reuse, 'load_bundle', side_effect=self.real_loader) as load:
            self.project(**self.kwargs)
        self.assertEqual(len(load.call_args_list), 3)
        self.assertEqual(load.call_args_list[-1].kwargs['directory'], self.previous)
        self.assertNotIn('prefix', load.call_args_list[-1].kwargs)

    def test_real_v4_previous_prefix_preferred(self):
        self.seal(self.directory, self.directory, NEW)
        self.seal(self.directory, self.previous, OLD, 'previous-')
        with patch.object(reuse, 'load_bundle', side_effect=self.real_loader) as load:
            self.project(**self.kwargs)
        self.assertEqual(load.call_count, 2)

    def test_missing_old_or_v3_bundle_requires_explicit_rebuild(self):
        self.seal(self.directory, self.directory, NEW)
        for version in (None, 3):
            if version:
                (self.directory / 'previous-fingerprints-manifest.json').write_text(json.dumps({'version': version}))
            with self.subTest(version=version), patch.object(reuse, 'load_bundle', side_effect=self.real_loader):
                with self.assertRaisesRegex(ValueError, '^' + reuse.BUNDLE_ERROR + '$'):
                    self.project(**self.kwargs)
        self.assertFalse((self.directory / 'feature-impact.json').exists())

    def test_proof_root_is_validated_not_trusted(self):
        self.seal(self.directory, self.directory, NEW)
        self.seal(self.directory, self.previous, OLD, 'previous-')
        for directory in (self.previous, self.directory):
            path = directory / 'snapshot-source.json'
            original = path.read_text()
            proof = json.loads(original)
            proof['root'] = '/private/SECRET-NOT-TRUSTED'
            path.write_text(json.dumps(proof))
            with self.subTest(directory=directory.name), patch.object(reuse, 'load_bundle', side_effect=self.real_loader) as load:
                with self.assertRaisesRegex(ValueError, '^' + reuse.BUNDLE_ERROR + '$'):
                    self.project(**self.kwargs)
                self.assertTrue(all(call.kwargs['trusted_repo'] == self.repo for call in load.call_args_list))
            path.write_text(original)
        self.context.assert_called_with(self.repo)

    def test_missing_or_wrong_host_pins_fail_closed_before_bundle(self):
        for kwargs in ({}, {**self.kwargs, 'trusted_commit': OLD},
                       {**self.kwargs, 'trusted_previous_commit': NEW},
                       {**self.kwargs, 'trusted_repo': None},
                       {**self.kwargs, 'trusted_commit': 'HEAD'}):
            with self.subTest(kwargs=kwargs), patch.object(reuse, 'load_bundle') as load:
                with self.assertRaisesRegex(ValueError, '^' + reuse.BUNDLE_ERROR + '$'):
                    self.project(**kwargs)
                load.assert_not_called()

    def test_same_commit_needs_no_old_bundle_or_previous_directory(self):
        self.data['source']['indexCommit'] = NEW
        self.inputs['sourceCommit'] = NEW
        self.previous = None
        self.seal(self.directory, self.directory, NEW)
        with patch.object(reuse, 'load_bundle', side_effect=self.real_loader) as load:
            self.project(**{**self.kwargs, 'trusted_previous_commit': NEW})
        self.assertEqual(load.call_count, 1)

    def test_raw_old_graph_is_privacy_projected(self):
        import incremental.features
        actual = incremental.features.affected_features
        with patch.object(reuse, 'load_bundle', return_value=({'method': 'c' * 64}, {})), \
                patch.object(incremental.features, 'affected_features', wraps=actual) as affected:
            self.project(**self.kwargs)
        old, current = affected.call_args.args[:2]
        self.assertNotIn('SECRET', json.dumps(old))
        self.assertNotIn('SECRET', json.dumps(current))
        self.assertEqual(old, plugin_privacy.plugin_index(self.old))

    def pending_cli(self, source_commit=NEW, same=False):
        ai = types.ModuleType('ai_bridge')
        plugin = Mock()
        plugin._inside.side_effect = lambda path, cache: path
        ai.authorized = Mock(return_value=(None, plugin, self.directory / 'index.json',
            self.directory / 'snapshot', self.directory / 'projection-status.json', self.cache))
        ai.read_owned_code_index = Mock(return_value=self.raw)
        ai.strict_source = Mock(return_value=Mock(return_value=types.SimpleNamespace(commit=source_commit)))
        if same:
            self.data['source']['indexCommit'] = NEW
            self.inputs['sourceCommit'] = NEW
        ai.accepted_features = Mock(return_value=(self.data, self.inputs, {}, {}, self.previous))
        ai.reused_status = Mock(return_value={'summary': {}, 'features': []})
        ai.atomic_json = Mock()
        projection = types.ModuleType('_yuanwei_viewer.feature_projection')
        projection.feature_entry_assignment = Mock(return_value={'unassignedEntries': [], 'unassignedEntryCount': 0})
        spec = importlib.util.spec_from_file_location('pending_bundle_fixture', PACKAGE / 'pending_projection.py')
        module = importlib.util.module_from_spec(spec)
        args = ['pending_projection.py']
        flags = {'index': self.directory / 'index.json', 'snapshot': self.directory / 'snapshot',
                 'out': self.directory / 'projection-status.json', 'cache-root': self.cache,
                 'repo': self.repo, 'version': 'fixture', 'expected-commit': NEW,
                 'previous-commit': NEW if same else OLD}
        for name, value in flags.items():
            args.extend(['--' + name, str(value)])
        with patch.dict(sys.modules, {'ai_bridge': ai, '_yuanwei_viewer.feature_projection': projection}), \
                patch.object(sys, 'argv', args), patch('builtins.print'):
            spec.loader.exec_module(module)
            module.main()
        return ai

    def test_cli_same_commit_does_not_request_old_bundle(self):
        with patch.object(reuse, 'project', side_effect=AssertionError('No old bundle')):
            ai = self.pending_cli(same=True)
        ai.strict_source.return_value.assert_called_once_with(str(self.repo), NEW)
        self.assertEqual(ai.atomic_json.call_count, 3)

    def test_cli_passes_host_pins_after_strict_source_validation(self):
        result = (self.data, {'summary': {}, 'features': []}, {
            'pendingFeatureIds': [], 'entryReviewIds': [], 'newEntryCount': 0, 'sourceChanged': False})
        with patch.object(reuse, 'project', return_value=result) as project:
            self.pending_cli()
        self.assertEqual(project.call_args.kwargs, dict(trusted_repo=str(self.repo),
            trusted_commit=NEW, trusted_previous_commit=OLD))
        with patch.object(reuse, 'project') as project:
            with self.assertRaisesRegex(ValueError, '^' + reuse.BUNDLE_ERROR + '$'):
                self.pending_cli(source_commit=OLD)
            project.assert_not_called()


if __name__ == '__main__':
    unittest.main()
