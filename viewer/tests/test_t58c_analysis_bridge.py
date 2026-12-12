"""T58c fixture-only staging/reuse/report regressions; no model or real repo IO."""
import io
import json
from contextlib import redirect_stdout
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from viewer.feature_verify import CommitSource

ROOT = Path(__file__).resolve().parents[2]
PLUGIN = ROOT / 'plugins/dsh-yuanwei'
# Load the owned bridges exactly as their CLI does, without changing PYTHONPATH.
_previous_sys_path = list(sys.path)
sys.path.insert(0, str(PLUGIN))
try:
    import ai_bridge as ai
    import analysis_bridge as analysis
    import feature_reuse as reuse
    import pending_projection as pending
finally:
    sys.path[:] = _previous_sys_path

COMMIT = 'a' * 40
JAVA = 'app/src/main/java/C.java'
FIRST = 'java:example.C#first()'
SECOND = 'java:example.C#second()'
SECRET = 'SYNTHETIC_DRAFT_SECRET_NEVER_PUBLIC_92347'
TEXT = ('class C {\n void first() {\n  int x = 1;\n }\n'
        ' void second() {\n  int y = 2;\n }\n}\n')


class FixtureSource:
    """Committed synthetic blobs; use the unchanged verifier's real Java ranges."""
    range = CommitSource.range

    def __init__(self, repo, commit):
        if commit != COMMIT:
            raise ValueError('fixture commit mismatch')
        self.commit = COMMIT
        self.tree = {JAVA: ('100644', 'blob')}
        self.files, self.parsers, self.ranges = {}, {}, {}

    def read(self, name):
        if name != JAVA:
            raise ValueError('fixture non-allowlisted source')
        return TEXT


def graph():
    def method(identifier, name, line):
        return {'id': identifier, 'kind': 'symbol', 'symbolKind': 'method',
                'className': 'example.C', 'methodName': name, 'paramTypes': [],
                'evidence': {'file': JAVA, 'startLine': line, 'endLine': line}}
    return {'schemaVersion': '0.11.0', 'source': {'repo': 'fixture', 'commit': COMMIT,
            'scanRoots': ['app/src/main/java']},
            'analyzer': {'name': 'traqen-analyzer-java', 'version': '0.11.1'},
            'nodes': [method(FIRST, 'first', 2), method(SECOND, 'second', 5)],
            'edges': [], 'diagnostics': []}


def draft():
    material = [{'text': 'Fixture material.', 'evidence': [
        {'type': 'material', 'file': 'README.md', 'startLine': 1, 'endLine': 1}]}]
    def feature(fid, parent, bindings, statements):
        return {'id': fid, 'parent': parent, 'order': 0, 'title': 'Fixture',
                'summary': 'Fixture only.', 'bindings': bindings, 'statements': statements}
    def code(line):
        return [{'text': 'Fixture implementation.', 'evidence': [
            {'type': 'code', 'file': JAVA, 'startLine': line, 'endLine': line}]}]
    return {'schemaVersion': '0.1', 'source': {'indexCommit': COMMIT, 'analyzer': '0.11.1',
            'draftedBy': 'ai', 'materials': ['README.md']},
            'features': [feature('f_root0001', None, [], material),
                         feature('f_group001', 'f_root0001', [], material),
                         feature('f_leaf0001', 'f_group001', [{'node': FIRST, 'role': 'method'}], code(3)),
                         feature('f_leaf0002', 'f_group001', [{'node': SECOND, 'role': 'method'}], code(6))],
            'unassigned': {'entries': []}}


class T58cBridgeTests(unittest.TestCase):
    def setUp(self):
        # runtime() intentionally installs its private product package aliases;
        # keep the fixture runner from changing unrelated source-viewer suites.
        modules_patch = patch.dict(sys.modules)
        modules_patch.start()
        self.addCleanup(modules_patch.stop)
        self.temp = tempfile.TemporaryDirectory(prefix='t58c-unit-fixture-')
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name).resolve()
        self.cache = self.base / 'cache'
        self.repo = self.base / 'repo'
        self.cache.mkdir()
        self.repo.mkdir()
        self.directory = self.cache / 'build-current'
        self.snapshot = self.directory / 'snapshot'
        (self.snapshot / JAVA).parent.mkdir(parents=True)
        (self.snapshot / JAVA).write_text(TEXT)
        self.index = graph()
        self.write('index.json', self.index)
        self.write('snapshot-source.json', {'version': 1, 'root': str(self.repo), 'commit': COMMIT})
        self.args = SimpleNamespace(index=str(self.directory / 'index.json'), snapshot=str(self.snapshot),
                                    out=str(self.directory / 'view.html'), cache_root=str(self.cache),
                                    repo=str(self.repo), mode='reuse', expected_commit=COMMIT,
                                    previous_commit=COMMIT)
        self.source_patch = patch.object(ai, 'strict_source', return_value=FixtureSource)
        self.source_patch.start()
        self.addCleanup(self.source_patch.stop)
        self.docs_patch = patch.object(ai, 'doc_status', return_value=(
            {'schemaVersion': '0.1', 'sections': [], 'summary': {'fresh': 0, 'stale': 0}}, {}, ''))
        self.docs_patch.start()
        self.addCleanup(self.docs_patch.stop)
        ai.runtime()
        from _yuanwei_viewer.plugin_privacy import plugin_index
        self.project = plugin_index

    def write(self, name, value, directory=None):
        path = (directory or self.directory) / name
        path.write_text(json.dumps(value), encoding='utf-8')
        return path

    def input(self):
        from owned_inputs import index_reference, input_digest
        value = {'schemaVersion':'0.2', 'sourceCommit': COMMIT,
                 'indexRef':index_reference(self.directory / 'index.json', self.cache, COMMIT),
                 'documents': {'README.md': 'Fixture documentation.\n'}, 'modelInput': {'privacy': 'fixture'}}
        value['inputDigest'] = input_digest(value)
        return value

    def accepted(self, data=None):
        directory = self.cache / 'build-accepted'
        directory.mkdir()
        data, inputs = data if data is not None else draft(), self.input()
        from _yuanwei_viewer.feature_verify import verify_generic_features
        status = verify_generic_features(data, self.project(self.index), str(self.repo), inputs['documents'],
                                         source_factory=FixtureSource)
        self.assertEqual(0, status['summary']['pending'], status)
        for name, value in [('index.json', self.index), ('ai-features.json', data), ('ai-input.json', inputs),
                            ('ai-feature-status.json', status), ('ai-doc-lock.json', {'sections': {}})]:
            self.write(name, value, directory)
        self.write('ai-last-good.json', {'version': 1, 'root': str(self.repo),
                   'buildId': directory.name, 'sourceCommit': COMMIT}, self.cache)
        return directory

    def payload(self):
        from _yuanwei_viewer.packing import unpack
        return unpack(json.loads((self.directory / 'analysis-payload.json').read_text()))

    def unassigned_fixture(self):
        entry = 'http:GET /unassigned'
        evidence = {'file': JAVA, 'startLine': 2, 'endLine': 2}
        self.index['nodes'].append({'id': entry, 'kind': 'entrypoint', 'httpMethod': 'GET',
                                   'path': '/unassigned', 'declaredPath': '/unassigned',
                                   'pathResolved': True, 'certainty': 'certain',
                                   'declaredIn': evidence, 'declarations': [evidence]})
        self.write('index.json', self.index)
        data = draft()
        data['unassigned']['entries'] = [entry]
        return entry, data

    def run_pending_projection(self):
        argv = ['pending_projection.py', '--version', 't87-fixture']
        for name in ('index', 'snapshot', 'out', 'cache_root', 'repo', 'expected_commit', 'previous_commit'):
            argv += ['--' + name.replace('_', '-'), getattr(self.args, name)]
        output = io.StringIO()
        with patch.object(sys, 'argv', argv), redirect_stdout(output):
            pending.main()
        return json.loads(output.getvalue())

    def test_t87_draft_reuse_and_partial_report_the_sidebar_collection_not_review_queue(self):
        entry, data = self.unassigned_fixture()
        accepted = self.accepted(data)
        before = {path.name: path.read_bytes() for path in accepted.iterdir()}
        self.write('ai-input.json', self.input())
        self.write('ai-features.json', data)
        for mode in ('reuse', 'draft', 'partial-update'):
            with self.subTest(mode=mode):
                self.args.mode = mode
                if mode == 'partial-update':
                    data['generation'] = {'partialUpdate': True, 'pendingFeatureIds': []}
                    self.write('ai-features.json', data)
                    self.write('feature-impact.json', {'pendingFeatureIds': [], 'features': [],
                               'unassignedEntries': [], 'newEntryCount': 0, 'sourceChanged': False})
                report = analysis.verify(self.args)
                self.assertTrue(report['ok'], report)
                self.assertEqual(0, report['pendingCount'])
                self.assertEqual(0, report.get('newEntryCount', 0))
                self.assertEqual([entry], report['unassignedEntries'])
                self.assertEqual(1, report['unassignedEntryCount'])
                self.assertEqual(self.payload()['workbench']['unassignedEntries'], report['unassignedEntries'])
                self.assertEqual(self.payload()['workbench']['unassignedEntryCount'], report['unassignedEntryCount'])
        self.assertEqual(before, {path.name: path.read_bytes() for path in accepted.iterdir()})

    def test_t87_same_source_pending_projection_keeps_explicit_unassigned_without_paid_work(self):
        entry, data = self.unassigned_fixture()
        accepted = self.accepted(data)
        before = {path.name: path.read_bytes() for path in accepted.iterdir()}
        report = self.run_pending_projection()
        self.assertEqual(0, report['newEntryCount'])
        self.assertEqual(0, report['summary']['pending'])
        self.assertFalse(report['sourceChanged'])
        self.assertEqual([entry], report['unassignedEntries'])
        self.assertEqual(1, report['unassignedEntryCount'])
        self.assertEqual(before, {path.name: path.read_bytes() for path in accepted.iterdir()})
        self.assertFalse((self.directory / 'view.html').exists())

    def test_t87_pending_projection_counts_verified_partial_tree_not_old_accepted_tree(self):
        entry, data = self.unassigned_fixture()
        self.accepted(data)
        data['features'][2]['bindings'].append({'node': entry, 'role': 'entry'})
        data['unassigned']['entries'] = []
        data['generation'] = {'sourceCommit': COMMIT, 'updatedFeatureIds': ['f_leaf0001']}
        self.write('published-projection.json', data)
        self.write('published-input.json', self.input())
        report = self.run_pending_projection()
        self.assertEqual(0, report['newEntryCount'])
        self.assertEqual([], report['unassignedEntries'])
        self.assertEqual(0, report['unassignedEntryCount'])
        self.assertEqual(data, json.loads((self.directory / 'feature-projection.json').read_text()))

    def test_code_publishes_plain_graph_ignoring_bad_pointer_and_staged_symlink(self):
        self.args.mode = 'code'
        (self.cache / 'ai-last-good.json').write_text('{broken accepted pointer')
        (self.directory / 'ai-features.json').symlink_to(self.base / 'absent')
        with patch.object(ai, 'accepted_features', side_effect=AssertionError('code must not load accepted AI')):
            report = analysis.verify(self.args)
        self.assertTrue(report['ok'])
        self.assertFalse(report['hasAI'])
        self.assertEqual([], report['issues'])
        self.assertNotIn('featureData', self.payload())
        self.assertEqual(COMMIT, self.payload()['index']['source']['commit'])
        self.assertEqual([], report['unassignedEntries'])
        self.assertEqual(0, report['unassignedEntryCount'])

    def test_same_commit_new_jpa_index_reverifies_without_invalidating_valid_tree(self):
        accepted = self.accepted()
        before = {path.name: path.read_bytes() for path in accepted.iterdir()}
        self.index['nodes'] += [
            {'id': 'java:example.Entity', 'kind': 'symbol', 'symbolKind': 'class',
             'className': 'example.Entity', 'evidence': {'file': JAVA, 'startLine': 1, 'endLine': 8}},
            {'id': 'table:fixture', 'kind': 'table', 'name': 'fixture',
             'evidence': {'file': JAVA, 'startLine': 1, 'endLine': 8}}]
        self.write('index.json', self.index)
        with patch.object(ai, 'reused_status', wraps=ai.reused_status) as reverify:
            report = analysis.verify(self.args)
        self.assertEqual(1, reverify.call_count)
        self.assertTrue(report['hasAI'])
        self.assertEqual(0, report['pendingCount'])
        self.assertEqual(4, report['summary']['verified'])
        self.assertFalse(self.payload()['ai']['stale'])
        self.assertEqual(draft(), self.payload()['featureData'])
        self.assertEqual(before, {path.name: path.read_bytes() for path in accepted.iterdir()})

    def test_same_commit_only_bad_feature_and_ancestors_pending(self):
        self.accepted()
        self.index['nodes'][1]['methodName'] = 'noLongerResolves'
        self.write('index.json', self.index)
        report = analysis.verify(self.args)
        self.assertTrue(report['ok'])
        self.assertEqual(3, report['pendingCount'])
        states = {item['id']: item['status'] for item in self.payload()['featureStatus']['features']}
        self.assertEqual('verified', states['f_leaf0001'])
        self.assertEqual('pending', states['f_leaf0002'])
        self.assertTrue(any(item['featureId'] == 'f_leaf0002' and item['code'] == 'IMPLEMENTATION_SCOPE'
                            for item in report['issues']), report)

    def test_strict_draft_reports_precise_safe_ids_and_reuse_ignores_rejected_candidate(self):
        accepted = self.accepted()
        baseline = {path.name: path.read_bytes() for path in accepted.iterdir()}
        self.write('ai-input.json', self.input())
        candidate = draft()
        candidate['features'][3]['bindings'][0]['node'] = SECRET
        candidate['features'][3]['title'] = SECRET
        self.write('ai-features.json', candidate)
        self.args.mode = 'draft'
        report = analysis.verify(self.args)
        self.assertFalse(report['ok'])
        self.assertEqual(COMMIT, report['sourceCommit'])
        issue = next(item for item in report['issues'] if item['featureId'] == 'f_leaf0002'
                     and item['code'] == 'BINDING_NODE_MISSING')
        self.assertEqual('/features/3/bindings/0', issue['path'])
        self.assertNotIn(SECRET, json.dumps(report))
        self.assertTrue((self.directory / 'ai-rejected-status.json').is_file())
        self.assertFalse((self.directory / 'analysis-payload.json').exists())
        self.args.mode = 'reuse'
        # Reuse cannot even open the candidate or its input, not just select the
        # accepted result after accidentally parsing a failed candidate first.
        original = ai.json_file
        def guarded(path, *args, **kwargs):
            if Path(path) in (self.directory / 'ai-features.json', self.directory / 'ai-input.json'):
                raise AssertionError('reuse opened staged AI')
            return original(path, *args, **kwargs)
        with patch.object(ai, 'json_file', side_effect=guarded):
            reused = analysis.verify(self.args)
        self.assertTrue(reused['ok'])
        self.assertEqual(0, reused['pendingCount'])
        self.assertEqual(draft(), self.payload()['featureData'])
        self.assertEqual(baseline, {path.name: path.read_bytes() for path in accepted.iterdir()})

    def test_draft_input_digest_and_new_index_mismatch_fail_closed_with_global_issue(self):
        self.args.mode = 'draft'
        self.write('ai-features.json', draft())
        # Reference/digest integrity now rejects at read_input_index, before the
        # semantic verifier; the public envelope deliberately uses DRAFT_JSON.
        for key, value in [('inputDigest', SECRET), ('sourceCommit', 'b' * 40)]:
            with self.subTest(key=key):
                inputs = self.input()
                inputs[key] = value
                self.write('ai-input.json', inputs)
                before = (self.directory / 'ai-input.json').read_bytes()
                with patch.object(ai, 'draft_status', side_effect=AssertionError('Invalid input reached semantic verification')):
                    report = analysis.verify(self.args)
                self.assertEqual(before, (self.directory / 'ai-input.json').read_bytes())
                self.assertFalse(report['ok'])
                self.assertEqual(None, report['issues'][0]['featureId'])
                self.assertEqual('DRAFT_JSON', report['issues'][0]['code'])
                self.assertNotIn(SECRET, json.dumps(report))
                self.assertFalse((self.directory / 'analysis-payload.json').exists())

    def test_new_commit_uses_content_fingerprints_for_only_affected_prose_without_model_calls(self):
        entry, data = self.unassigned_fixture()
        accepted = self.accepted(data)
        old_source = accepted / 'snapshot' / JAVA
        old_source.parent.mkdir(parents=True)
        old_source.write_text(TEXT)
        new_commit = 'b' * 40
        self.args.expected_commit = new_commit
        self.index['source']['commit'] = new_commit
        self.write('index.json', self.index)
        self.write('snapshot-source.json', {'version': 1, 'root': str(self.repo), 'commit': new_commit})
        # Projection consumes validated bundles, never a producer. Mock only the
        # validation boundary here; real v4 integrity has its dedicated suite.
        # Current then prior: FIRST changes, SECOND remains semantically equal.
        with patch.object(ai, 'strict_source', side_effect=AssertionError('projection must not pretend to be fresh AI verification')), patch.object(reuse, 'current_baseline', side_effect=AssertionError('projection must never launch a producer')), patch.object(reuse, 'repository_context', return_value=(self.repo, '')), patch.object(reuse, 'load_bundle', side_effect=[({FIRST: 'b'*64, SECOND: 'c'*64}, {}), ({FIRST: 'a'*64, SECOND: 'c'*64}, {})]) as bundles:
            report = analysis.verify(self.args)
        self.assertEqual(2, bundles.call_count)
        self.assertEqual(new_commit, bundles.call_args_list[0].kwargs['trusted_commit'])
        self.assertEqual(COMMIT, bundles.call_args_list[1].kwargs['trusted_commit'])
        self.assertEqual('previous-', bundles.call_args_list[1].kwargs['prefix'])
        self.assertTrue(report['ok'])
        self.assertTrue(report['hasAI'])
        self.assertEqual(3, report['pendingCount'])
        self.assertEqual([], report['issues'])
        self.assertEqual(1, report['summary']['ownPending'])
        self.assertEqual(2, report['summary']['descendantPending'])
        self.assertEqual([1, 1, 2], [report['summary']['levels'][str(i)]['total'] for i in (1, 2, 3)])
        pending = self.payload()['featureStatus']['features']
        self.assertTrue(pending[0]['reasons'][0].startswith('下级功能待更新：'))
        self.assertEqual([], pending[0]['changedMethods'])
        self.assertEqual(draft()['features'], self.payload()['featureData']['features'])
        statuses = {row['id']: row['status'] for row in self.payload()['featureStatus']['features']}
        self.assertEqual('pending', statuses['f_leaf0001'])
        self.assertEqual('verified', statuses['f_leaf0002'])
        self.assertEqual(0, report['newEntryCount'])
        self.assertEqual([entry], report['unassignedEntries'])
        self.assertEqual(1, report['unassignedEntryCount'])
        self.assertEqual(report['unassignedEntries'], self.payload()['workbench']['unassignedEntries'])

    def test_root_and_snapshot_source_guards_preserved(self):
        self.accepted()
        pointer = json.loads((self.cache / 'ai-last-good.json').read_text())
        pointer['root'] = str(self.base / 'other-root')
        self.write('ai-last-good.json', pointer, self.cache)
        report = analysis.verify(self.args)
        self.assertFalse(report['hasAI'])
        pointer['root'] = str(self.repo)
        self.write('ai-last-good.json', pointer, self.cache)
        self.write('snapshot-source.json', {'version': 1, 'root': str(self.repo), 'commit': 'b' * 40})
        with self.assertRaisesRegex(ValueError, 'accepted feature source mismatch'):
            analysis.verify(self.args)

    def test_reuse_ignores_staged_symlink_but_draft_rejects_it(self):
        self.accepted()
        (self.directory / 'ai-features.json').symlink_to(self.base / 'absent')
        self.assertTrue(analysis.verify(self.args)['hasAI'])
        self.args.mode = 'draft'
        with self.assertRaisesRegex(ValueError, 'Symlinks are not allowed'):
            analysis.verify(self.args)

    def test_structural_global_and_bounded_issues_never_echo_private_reasons(self):
        status = {'errors': ['功能树必须包含第 3 层功能 ' + SECRET], 'features': [],
                  'summary': {'pending': 0}}
        report = ai.verification_report(status, draft(), COMMIT)
        self.assertEqual(None, report['issues'][0]['featureId'])
        self.assertEqual('TREE_DEPTH', report['issues'][0]['code'])
        self.assertNotIn(SECRET, json.dumps(report))
        data = {'features': [{'id': 'f_' + format(number, '08d')} for number in range(100)]}
        status['errors'] = []
        status['features'] = [{'reasons': ['绑定节点不存在: ' + SECRET]} for _ in range(100)]
        report = ai.verification_report(status, data, COMMIT)
        self.assertEqual(64, len(report['issues']))
        self.assertEqual(100, report['issueCount'])
        self.assertTrue(report['issuesTruncated'])
        self.assertNotIn(SECRET, json.dumps(report))

    def test_successful_draft_and_legacy_auto_still_verify_strictly(self):
        self.write('ai-input.json', self.input())
        self.write('ai-features.json', draft())
        for mode in ('draft', 'auto'):
            with self.subTest(mode=mode):
                self.args.mode = mode
                report = analysis.verify(self.args)
                self.assertTrue(report['ok'])
                self.assertTrue(report['hasAI'])
                self.assertEqual(4, report['summary']['verified'])
                self.assertEqual([], report['issues'])
                self.assertEqual(draft(), self.payload()['featureData'])

    def test_global_draft_source_and_structure_issues_have_exact_repair_fields(self):
        self.args.mode = 'draft'
        self.write('ai-input.json', self.input())
        for field, value, expected, path in [
                ('indexCommit', 'b' * 40, 'SOURCE_COMMIT', '/source/indexCommit'),
                ('analyzer', '0.0.invalid', 'SOURCE_ANALYZER', '/source/analyzer'),
                ('draftedBy', 'human', 'SOURCE_AUTHOR', '/source/draftedBy'),
                ('materials', SECRET, 'MATERIALS_SCHEMA', '/source/materials')]:
            with self.subTest(field=field):
                candidate = draft()
                candidate['source'][field] = value
                self.write('ai-features.json', candidate)
                report = analysis.verify(self.args)
                issue = next(item for item in report['issues'] if item['code'] == expected)
                self.assertFalse(report['ok'])
                self.assertEqual(None, issue['featureId'])
                self.assertEqual(path, issue['path'])
                self.assertNotIn(SECRET, json.dumps(report))
        candidate = draft()
        candidate['features'] = candidate['features'][:1]
        self.write('ai-features.json', candidate)
        report = analysis.verify(self.args)
        issue = next(item for item in report['issues'] if item['code'] == 'TREE_DEPTH')
        self.assertEqual(None, issue['featureId'])
        self.assertEqual('/features', issue['path'])

    def test_direct_legacy_render_rejects_precisely_without_touching_good_html(self):
        self.write('ai-input.json', self.input())
        candidate = draft()
        candidate['features'][3]['bindings'][0]['node'] = SECRET
        self.write('ai-features.json', candidate)
        out = Path(self.args.out)
        out.write_text('previous good HTML')
        args = SimpleNamespace(**vars(self.args), input=str(self.directory / 'ai-input.json'),
                               features=str(self.directory / 'ai-features.json'))
        with patch.object(ai, 'write_html', side_effect=AssertionError('rejected render wrote HTML')):
            report = ai.render(args)
        self.assertFalse(report['ok'])
        self.assertIn('BINDING', report['categories'])
        self.assertTrue(any(item['featureId'] == 'f_leaf0002' and item['code'] == 'BINDING_NODE_MISSING'
                            for item in report['issues']))
        self.assertEqual('previous good HTML', out.read_text())
        self.assertNotIn(SECRET, json.dumps(report))

    def test_accepted_build_cannot_be_reverified_in_place_and_digest_guard_remains(self):
        accepted = self.accepted()
        inputs = json.loads((accepted / 'ai-input.json').read_text())
        inputs['documents']['README.md'] = SECRET
        self.write('ai-input.json', inputs, accepted)
        # Tampered accepted input now fails at the fixed-reference digest gate.
        with self.assertRaisesRegex(ValueError, 'Fixed input mismatch'):
            analysis.verify(self.args)
        self.write('ai-last-good.json', {'version': 1, 'root': str(self.repo),
                   'buildId': self.directory.name, 'sourceCommit': COMMIT}, self.cache)
        with self.assertRaisesRegex(ValueError, 'accepted feature baseline is immutable'):
            analysis.verify(self.args)

    def test_private_values_cannot_reclassify_safe_issue_prefixes(self):
        candidate = draft()
        injected = 'source.analyzer/features/parent/schemaVersion'
        candidate['features'][3]['bindings'][0]['node'] = injected
        self.write('ai-features.json', candidate)
        self.write('ai-input.json', self.input())
        self.args.mode = 'draft'
        report = analysis.verify(self.args)
        issue = next(item for item in report['issues'] if item['featureId'] == 'f_leaf0002'
                     and item['code'] == 'BINDING_NODE_MISSING')
        self.assertEqual('/features/3/bindings/0', issue['path'])
        self.assertNotIn(injected, json.dumps(report))
        self.assertFalse(any(item['code'] == 'SOURCE_ANALYZER' for item in report['issues']))

    def test_malformed_candidate_json_reports_safe_global_issue(self):
        self.args.mode = 'draft'
        self.write('ai-input.json', self.input())
        (self.directory / 'ai-features.json').write_text('{"bad": ' + SECRET)
        report = analysis.verify(self.args)
        self.assertFalse(report['ok'])
        self.assertEqual('DRAFT_JSON', report['issues'][0]['code'])
        self.assertEqual(None, report['issues'][0]['featureId'])
        self.assertNotIn(SECRET, json.dumps(report))

    def test_legacy_refresh_uses_same_commit_per_feature_reverification(self):
        self.accepted()
        self.index['nodes'][1]['methodName'] = 'noLongerResolves'
        self.write('index.json', self.index)
        with patch.object(ai, 'write_html') as write_html, patch.object(ai, 'runtime', wraps=ai.runtime):
            result = ai.refresh_saved(self.args.index, self.args.snapshot, self.args.out, self.args.cache_root,
                                      trusted_repo=self.repo, trusted_commit=self.args.expected_commit)
        self.assertFalse(result['stale'])
        self.assertEqual(1, write_html.call_count)
        status = json.loads((self.directory / 'ai-feature-status.json').read_text())
        self.assertEqual('verified', status['features'][2]['status'])
        self.assertEqual('pending', status['features'][3]['status'])


if __name__ == '__main__':
    unittest.main()
