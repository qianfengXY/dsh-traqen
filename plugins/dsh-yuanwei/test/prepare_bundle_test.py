"""Small prepare/real-plan v4 integration tests; no Git, Java, model or producer.

Extract only bridge functions to avoid runtime bootstrapping. The loader, seal,
plan and source-audit implementations are real; only Host/runtime boundaries and
privacy/model projection are isolated. Reuse the synthetic bundle fixture.
"""
import ast
import copy
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import types
import unittest
from unittest.mock import Mock, patch


PLUGIN = Path(__file__).resolve().parents[1]
RAW_MARKER = 'RAW_ONLY_CONFIG_SENTINEL'
PROJECTED_MARKER = 'PROJECTED_MODEL_SENTINEL'


def load_module(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


fixture_module = load_module('prepare_bundle_fixture', PLUGIN / 'test/fingerprint_bundle_test.py')


def isolated_bridge():
    names = {'encoded', '_json_chunks', 'digest', 'atomic_json', 'document_name',
             'safe_document', 'binding_evidence', 'prepare_receipt', 'prepare'}
    tree = ast.parse((PLUGIN / 'ai_bridge.py').read_text())
    functions = [node for node in tree.body if isinstance(node, ast.FunctionDef) and node.name in names]
    assert {node.name for node in functions} == names
    module = types.ModuleType('ai_bridge')
    from owned_inputs import index_reference, input_digest
    module.__dict__.update(index_reference=index_reference, input_digest=input_digest, hashlib=hashlib, json=json, os=os, Path=Path, re=re,
                           tempfile=tempfile, MAX_DOCUMENT=256 * 1024,
                           MAX_DOCUMENTS=2 * 1024 * 1024, PROMPT_VERSION='yuanwei-features-v1')
    exec(compile(ast.Module(body=functions, type_ignores=[]), str(PLUGIN / 'ai_bridge.py'), 'exec'),
         module.__dict__)
    return module


class PrepareBundleTest(unittest.TestCase):
    def setUp(self):
        self.fixture = fixture_module.FingerprintBundleTest()
        self.fixture.setUp()
        self.addCleanup(self.fixture.doCleanups)
        f = self.fixture
        self.bundle = fixture_module.bundle
        self.ai = isolated_bridge()
        self.groups = load_module('prepare_real_groups', PLUGIN / 'feature_groups.py')
        self.scope = load_module('prepare_real_scope', PLUGIN / 'scope_signatures.py')
        self.target = f.directory / 'ai-input.json'
        self.args = types.SimpleNamespace(input=str(self.target), repo=str(f.repo), expected_commit=f.commit)
        self.method = 'java:Owned#f()'
        self.entry = 'http:GET:/owned'
        self.java_name = f.java.relative_to(f.snapshot).as_posix()
        evidence = {'file': self.java_name, 'startLine': 2, 'endLine': 2}
        self.raw = {
            'source': {'commit': f.commit}, 'analyzer': {'version': 'synthetic-v4'},
            'privateConfiguration': RAW_MARKER,
            'nodes': [
                {'id': self.method, 'kind': 'symbol', 'symbolKind': 'method',
                 'className': 'Owned', 'evidence': evidence, 'privateValue': RAW_MARKER},
                {'id': self.entry, 'kind': 'entrypoint', 'protocol': 'http',
                 'httpMethod': 'GET', 'path': '/owned', 'declaredIn': evidence}],
            'edges': [{'from': self.entry, 'to': self.method, 'kind': 'handled_by'}],
        }
        f.index.write_text(json.dumps(self.raw))
        f.java.write_text('class Owned {\n String f() { return "literal hidden"; }\n}\n')
        f.facts_value[self.java_name].update(types=['Owned'], apiSha256='c' * 64,
                                           declaredNames=['f'], usedNames=['String'])
        f.facts.write_text(json.dumps({'files': f.facts_value}))
        f.seal()
        self.projected = copy.deepcopy(self.raw)
        self.projected.pop('privateConfiguration')
        self.projected['nodes'][0].pop('privateValue')
        self.projected['projection'] = PROJECTED_MARKER
        self.projector = Mock(side_effect=lambda raw: copy.deepcopy(self.projected))
        privacy = types.ModuleType('_yuanwei_viewer.plugin_privacy')
        privacy.plugin_index = self.projector
        viewer = types.ModuleType('_yuanwei_viewer')
        viewer.__path__ = []
        snapshot_module = types.ModuleType('snapshot')
        self.repository_context = Mock(return_value=(f.repo, ''))
        snapshot_module.repository_context = self.repository_context
        self.source_factory = Mock(return_value=types.SimpleNamespace(commit=f.commit, tree={}))
        self.ai.strict_source = Mock(return_value=self.source_factory)
        self.generate = types.SimpleNamespace(validate_graph=Mock())
        plugin = types.SimpleNamespace(_inside=lambda value, _cache: Path(value))
        self.ai.authorized = Mock(return_value=(self.generate, plugin, f.index, f.snapshot,
                                               f.directory / 'features.json', f.cache))
        self.ai.read_owned_code_index = Mock(side_effect=lambda path, _cache: json.loads(path.read_bytes()))
        self.ai.model_graph = Mock(side_effect=copy.deepcopy)
        self.ai.encode_model_graph = Mock(side_effect=copy.deepcopy)
        self.loaded = None
        real_load = self.bundle.load_bundle

        def load_fixture_bundle(**kwargs):
            # Only redirect package provenance to tiny non-executable fixture files.
            # All identity, snapshot, manifest and artifact checks run unchanged.
            self.loaded = real_load(**kwargs, package_root=f.package)
            return self.loaded

        self.loader = Mock(side_effect=load_fixture_bundle)
        self.audit = Mock(wraps=self.scope.model_source_facts)
        self.plan = Mock(wraps=self.groups.plan)
        for patcher in (
            patch.dict(sys.modules, {'ai_bridge': self.ai, 'feature_groups': self.groups,
                                     'fingerprint_bundle': self.bundle, 'scope_signatures': self.scope,
                                     'snapshot': snapshot_module, '_yuanwei_viewer': viewer,
                                     '_yuanwei_viewer.plugin_privacy': privacy}),
            patch.object(self.bundle, 'load_bundle', self.loader),
            patch.object(self.scope, 'model_source_facts', self.audit),
            patch.object(self.groups, 'plan', self.plan),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.forbidden = []
        for module, name in ((subprocess, 'run'), (subprocess, 'Popen'),
                             (subprocess, 'call'), (subprocess, 'check_call'),
                             (subprocess, 'check_output'), (os, 'system'),
                             (self.ai, 'fingerprints'), (self.ai, 'java_command'),
                             (self.ai, 'java_run'),
                             (self.ai, 'binding_module')):
            mock = Mock(side_effect=AssertionError('prepare must not launch ' + name))
            patcher = patch.object(module, name, mock, create=True)
            patcher.start()
            self.addCleanup(patcher.stop)
            self.forbidden.append(mock)

    def assert_no_launch(self):
        for forbidden in self.forbidden:
            forbidden.assert_not_called()

    def prepare_success(self, grouped=False):
        f = self.fixture
        original = {path: path.read_bytes() for path in
                    (f.index, f.manifest, f.output, f.facts, f.java)}
        with patch.object(self.groups, 'SINGLE_BYTES', 0 if grouped else 96 * 1024):
            receipt = self.ai.prepare(self.args)
        value = json.loads(self.target.read_bytes())
        self.assertEqual(receipt['sourceCommit'], f.commit)
        self.assertNotIn('index', value)
        self.assertEqual(value['schemaVersion'], '0.2')
        self.assertEqual(value['indexRef']['file'], 'index.json')
        self.assertEqual(value['indexRef']['sha256'], hashlib.sha256(f.index.read_bytes()).hexdigest())
        self.assertEqual(value['modelInput']['index'], self.projected)
        self.assertNotIn(RAW_MARKER, json.dumps(value))
        self.assertIn(PROJECTED_MARKER, json.dumps(value['modelInput']))
        self.projector.assert_called_once_with(self.raw)
        self.ai.model_graph.assert_called_once_with(self.projected)
        self.ai.encode_model_graph.assert_called_once_with(self.projected)
        self.generate.validate_graph.assert_called_once_with(self.projected, plugin_safe=True)
        self.source_factory.assert_called_once_with(str(f.repo), f.commit)
        self.repository_context.assert_called_once_with(str(f.repo))
        self.assertEqual(self.loader.call_args.kwargs['index_path'], f.index)
        self.assertEqual(self.loader.call_args.kwargs['trusted_commit'], f.commit)
        self.assertEqual(self.loader.call_args.kwargs['trusted_repo'], str(f.repo))
        self.assertEqual(self.loader.call_args.kwargs['trusted_git_root'], f.repo)
        self.assertIs(self.plan.call_args.kwargs['verified_fingerprints'], self.loaded[0])
        self.assertIs(self.plan.call_args.kwargs['verified_facts'], self.loaded[1])
        self.assertIs(self.audit.call_args.args[2], self.loaded[1])
        self.assertEqual(original, {path: path.read_bytes() for path in original})
        self.assert_no_launch()
        return value

    def rejected(self, error=ValueError, message=None):
        with self.assertRaisesRegex(error, message or 'Fingerprint bundle rejected'):
            self.ai.prepare(self.args)
        self.assertFalse(self.target.exists())
        self.assertEqual(list(self.fixture.directory.glob('feature-group-*.json')), [])
        self.plan.assert_not_called()
        self.audit.assert_not_called()
        self.assert_no_launch()

    def test_single_prepare_reuses_raw_v4_after_projection_without_launch(self):
        value = self.prepare_success()
        self.assertEqual(value['groupPlan']['mode'], 'single')
        self.assertEqual(value['groupPlan']['groupCount'], 1)
        self.assertEqual(self.loaded, (self.fixture.output_value, self.fixture.facts_value))

    def test_grouped_prepare_uses_verified_fingerprint_without_launch(self):
        value = self.prepare_success(grouped=True)
        plan = value['groupPlan']
        self.assertEqual(plan['mode'], 'grouped')
        self.assertEqual(plan['groupCount'], 1)
        group = json.loads((self.fixture.directory / plan['groups'][0]['file']).read_bytes())
        self.assertEqual(group['entryIds'], [self.entry])
        expected_semantics = {'entries': [self.entry],
                              'content': {self.method: self.fixture.output_value[self.method]},
                              'fallback': {}, 'facts': self.projected['edges'], 'dataOperations': {}}
        self.assertEqual(group['contentHash'], self.groups.digest(expected_semantics))
        self.assertNotIn(RAW_MARKER, json.dumps(group['input']))
        self.assertNotIn('literal hidden', json.dumps(group['input']))
        self.assertIn('<literal>', json.dumps(group['input']))

    def test_source_audit_consumes_same_verified_facts_as_plan(self):
        value = self.prepare_success()
        self.assertIs(self.audit.call_args.args[2], self.plan.call_args.kwargs['verified_facts'])
        self.assertEqual(value['sourceAudit']['types']['Owned'], {
            'file': self.java_name, 'apiSha256': 'c' * 64, 'names': ['f'], 'usedTypes': ['String']})
        self.assertIn(self.method, value['sourceAudit']['methods'])
        self.assertNotIn('literal hidden', json.dumps(value['sourceAudit']))

    def test_missing_bundle_is_rejected_before_input_write(self):
        self.fixture.manifest.unlink()
        self.rejected(self.bundle.BundleValidationError)

    def test_old_v3_bundle_is_rejected_before_input_write(self):
        manifest = json.loads(self.fixture.manifest.read_bytes())
        manifest['version'] = 3
        self.fixture.manifest.write_text(json.dumps(manifest))
        self.rejected(self.bundle.BundleValidationError)

    def test_tampered_facts_are_rejected_before_input_write(self):
        facts = json.loads(self.fixture.facts.read_bytes())
        facts['files'][self.java_name]['declaredNames'] = ['tampered']
        self.fixture.facts.write_text(json.dumps(facts))
        self.rejected(self.bundle.BundleValidationError)

    def test_tampered_raw_index_rejected_even_when_projection_unchanged(self):
        raw = copy.deepcopy(self.raw)
        raw['privateConfiguration'] += '-tampered'
        self.fixture.index.write_text(json.dumps(raw))
        self.rejected(self.bundle.BundleValidationError)
        self.projector.assert_called_once_with(raw)
        self.generate.validate_graph.assert_called_once_with(self.projected, plugin_safe=True)

    def test_tampered_snapshot_is_rejected_before_input_write(self):
        self.fixture.java.write_text('class Owned { int changed; }\n')
        self.rejected(self.bundle.BundleValidationError)

    def test_wrong_host_commit_is_rejected_before_bundle_or_input_write(self):
        self.args.expected_commit = 'b' * 40
        self.rejected(message='Host-pinned prepare commit required')
        self.source_factory.assert_not_called()
        self.loader.assert_not_called()

    def test_wrong_host_repository_rejected_despite_valid_source_stub(self):
        other = self.fixture.root / 'other-repo'
        other.mkdir()
        self.args.repo = str(other)
        self.repository_context.return_value = (other, '')
        self.rejected(self.bundle.BundleValidationError)
        self.source_factory.assert_called_once_with(str(other), self.fixture.commit)

    def test_missing_trust_rejected_by_prepare_and_real_plan(self):
        del self.args.expected_commit
        self.rejected(message='Host-pinned prepare commit required')
        self.loader.assert_not_called()
        f = self.fixture
        for force in (False, True):
            for trust in ({}, {'verified_fingerprints': {}}, {'verified_facts': {}},
                          {'verified_fingerprints': [], 'verified_facts': {}}):
                with self.subTest(force=force, trust=trust):
                    with self.assertRaisesRegex(ValueError, 'Verified fingerprint bundle required'):
                        self.groups.plan({}, f.snapshot, f.directory, f.cache, force=force, **trust)
        self.assertFalse(self.target.exists())
        self.assert_no_launch()


if __name__ == '__main__':
    unittest.main()
