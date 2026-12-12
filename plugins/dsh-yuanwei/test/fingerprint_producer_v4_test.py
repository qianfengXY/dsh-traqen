"""Synthetic producer/CLI tests. Every process launch is mocked or forbidden."""
import contextlib
import io
import json
from pathlib import Path
import subprocess
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import fingerprint_bundle as bundle
import product_incremental as producer
import scope_signatures
import snapshot as snapshot_module
import fingerprint_bundle_test as fixtures


class ProducerV4Test(unittest.TestCase):
    seal = fixtures.FingerprintBundleTest.seal

    def setUp(self):
        fixtures.FingerprintBundleTest.setUp(self)
        self.index_value = json.loads(self.index.read_bytes())
        self.index_value.update(analyzer={'version': 'fixture'}, edges=[], diagnostics=[])
        self.index.write_text(json.dumps(self.index_value))
        self.seal()
        self.inputs = {key: self.kwargs[key] for key in
                       ('index_path', 'trusted_repo', 'trusted_git_root', 'trusted_commit')}
        self.stack = contextlib.ExitStack()
        self.addCleanup(self.stack.close)
        self.stack.enter_context(patch.object(producer, 'PACKAGE', self.package))
        self.stack.enter_context(patch.object(subprocess, 'run', side_effect=AssertionError('launch forbidden')))
        self.stack.enter_context(patch.object(subprocess, 'Popen', side_effect=AssertionError('launch forbidden')))
        self.launch = self.stack.enter_context(patch.object(producer, 'java_run', side_effect=self.fake_java))
        self.sql = self.stack.enter_context(patch.object(scope_signatures, 'mapper_sql_signatures', return_value={}))
        self.config = self.stack.enter_context(patch.object(scope_signatures, 'referenced_config_signatures', return_value={}))
        self.stack.enter_context(patch.object(scope_signatures, 'enrich_fingerprints', return_value=self.output_value))
        self.stack.enter_context(patch.object(producer, 'method_fingerprints', return_value={}))

    def fake_java(self, java, arguments, cache, heap):
        Path(arguments[arguments.index('--out') + 1]).write_text(json.dumps({'files': self.facts_value}))

    def produce(self, **changes):
        return producer.fingerprints(self.index_value, self.snapshot, self.directory, self.cache,
                                     'mock-java', **{**self.inputs, **changes})

    def test_missing_trusted_context_fails_before_java(self):
        for field in self.inputs:
            with self.subTest(field=field), self.assertRaises(bundle.BundleValidationError):
                self.produce(**{field: None})
        self.launch.assert_not_called()

    def test_v3_recomputed_then_repeated_hit_never_launches(self):
        self.manifest.write_text(json.dumps({'version': 3}))
        self.assertEqual(self.produce(), self.output_value)
        self.assertEqual(self.launch.call_count, 1)
        self.assertEqual(json.loads(self.manifest.read_bytes())['version'], 4)
        self.sql.assert_called_once_with(self.repo, self.commit)
        self.config.assert_called_once_with(self.repo, self.commit, self.index_value)
        self.assertEqual(self.produce(), self.output_value)
        self.assertEqual(self.launch.call_count, 1)
        self.produce(force=True, heap='4g')
        self.assertEqual(self.launch.call_count, 2)
        self.assertEqual(self.launch.call_args.args[-1], '4g')

    def test_artifact_and_identity_tampering_recompute(self):
        for path in (self.output, self.facts, self.jar, self.scope, self.rules, self.java, self.index):
            with self.subTest(path=path.name):
                path.write_bytes(path.read_bytes() + b' ')
                before = self.launch.call_count
                self.produce()
                self.assertEqual(self.launch.call_count, before + 1)
                self.produce()
                self.assertEqual(self.launch.call_count, before + 1)

    def test_missing_artifacts_recomputed_but_missing_source_rejected(self):
        for path in (self.output, self.facts, self.manifest):
            path.unlink()
            before = self.launch.call_count
            self.produce()
            self.assertEqual(self.launch.call_count, before + 1)
        for path in (self.proof, self.index):
            original = path.read_bytes()
            path.unlink()
            before = self.launch.call_count
            with self.assertRaises(bundle.BundleValidationError):
                self.produce()
            self.assertEqual(self.launch.call_count, before)
            path.write_bytes(original)

    def test_output_link_rejected_before_any_launch_or_write(self):
        outside = self.root / 'outside.json'
        outside.write_bytes(b'untouched')
        self.output.unlink()
        self.output.symlink_to(outside)
        with self.assertRaises(bundle.BundleValidationError):
            self.produce(force=True)
        self.assertEqual(outside.read_bytes(), b'untouched')
        self.launch.assert_not_called()

    def test_untrusted_proof_commit_or_projected_index_rejected(self):
        for changes in ({'trusted_commit': 'b' * 40}, {'trusted_repo': self.package},
                        {'trusted_git_root': self.package}, {'prefix': '../'}):
            with self.subTest(changes=changes), self.assertRaises((ValueError, bundle.BundleValidationError)):
                self.produce(**changes)
        with self.assertRaises(bundle.BundleValidationError):
            producer.fingerprints({'source': {'commit': self.commit}}, self.snapshot,
                                  self.directory, self.cache, 'mock', **self.inputs)
        self.proof.write_text(json.dumps({'version': 1, 'root': str(self.repo), 'commit': 'c' * 40}))
        with self.assertRaises(bundle.BundleValidationError):
            self.produce()
        self.launch.assert_not_called()

    def test_previous_prefix_uses_previous_raw_source(self):
        current = self.cache / 'build-current'
        current.mkdir()
        result = producer.fingerprints(self.index_value, self.snapshot, current, self.cache,
                                       'mock', 'previous-', **self.inputs)
        self.assertEqual(result, self.output_value)
        kwargs = {**self.kwargs, 'directory': current, 'prefix': 'previous-'}
        self.assertEqual(bundle.load_bundle(**kwargs)[0], self.output_value)
        self.assertFalse((self.directory / 'previous-fingerprints.json').exists())
        wrong_index = current / 'index.json'
        wrong_index.write_bytes(self.index.read_bytes())
        with self.assertRaises(bundle.BundleValidationError):
            producer.fingerprints(self.index_value, self.snapshot, current, self.cache,
                                  'mock', 'previous-', **{**self.inputs, 'index_path': wrong_index})
        producer.fingerprints(self.index_value, self.snapshot, current, self.cache,
                              'mock', 'previous-', **self.inputs)
        self.assertEqual(self.launch.call_count, 1)

    def test_input_mutation_during_java_cannot_publish(self):
        original = self.manifest.read_bytes()
        def mutate(*args):
            self.fake_java(*args)
            self.java.write_bytes(b'class Changed {}')
        self.launch.side_effect = mutate
        with self.assertRaises(bundle.BundleValidationError):
            self.produce(force=True)
        self.assertEqual(self.manifest.read_bytes(), original)
        with self.assertRaises(bundle.BundleValidationError):
            bundle.load_bundle(directory=self.directory, **self.kwargs)

    def test_failed_java_does_not_reseal_old_facts(self):
        original = self.manifest.read_bytes()
        self.launch.side_effect = RuntimeError('mock failure')
        with self.assertRaises(RuntimeError):
            self.produce(force=True)
        self.assertEqual(self.manifest.read_bytes(), original)

    def test_manifest_is_published_last(self):
        events = []
        atomic = producer._atomic_json
        identity = bundle.compute_identity
        def record(path, value, cache):
            events.append(path.name)
            return atomic(path, value, cache)
        def compute(**kwargs):
            events.append('identity')
            return identity(**kwargs)
        with patch.object(producer, '_atomic_json', side_effect=record), patch.object(bundle, 'compute_identity', side_effect=compute):
            self.produce(force=True)
        self.assertEqual(events[-2:], ['identity', 'fingerprints-manifest.json'])

    def cli(self, extra):
        argv = ['product_incremental.py', 'facts', '--repo', str(self.repo), '--commit', self.commit,
                '--directory', str(self.directory), '--cache', str(self.cache), '--java', 'mock', *extra]
        with patch.object(sys, 'argv', argv), contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            producer.main()

    def test_cli_previous_arguments_must_pair(self):
        for extra in (['--previous-build', 'build-old'], ['--previous-commit', self.commit],
                      ['--previous-build', 'build-old', '--previous-commit', 'HEAD']):
            with self.subTest(extra=extra), self.assertRaises(SystemExit):
                self.cli(extra)
        self.launch.assert_not_called()

    def test_cli_uses_host_previous_commit_not_old_claim(self):
        with patch.object(snapshot_module, 'repository_context', return_value=(self.repo, '')):
            with self.assertRaises(bundle.BundleValidationError):
                self.cli(['--previous-build', self.directory.name, '--previous-commit', 'b' * 40])
            self.cli(['--previous-build', self.directory.name, '--previous-commit', self.commit])
        manifest = json.loads((self.directory / 'previous-fingerprints-manifest.json').read_bytes())
        self.assertEqual(manifest['sourceCommit'], self.commit)
        self.assertEqual(self.launch.call_count, 1)


if __name__ == '__main__':
    unittest.main()
