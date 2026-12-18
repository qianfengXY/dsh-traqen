"""Zero-model cross-commit projection. Accepted prose and pointers are immutable."""
from copy import deepcopy
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import re


def diagnostic_text_only(before, after):
    """Only trailing space/full-stop in literal exception messages; no business literals."""
    def normalize(source):
        def message(match):
            return re.sub(r'"([^"\\\n]*)"', lambda s: '"' + (s[1].rstrip(' .') if len(s[1].split()) > 1 else s[1]) + '"', match[0])
        return re.sub(r'new\s+(?:IllegalArgumentException|IllegalStateException)\s*\([^;]*', message, source).strip()
    return before != after and normalize(before) == normalize(after)

from code_index import read_owned_code_index
from fingerprint_bundle import BundleValidationError, load_bundle
from snapshot import repository_context

PACKAGE = Path(__file__).resolve().parent
# Import the owned pure incremental library without importing its Java producer.
_RUNTIME = str(PACKAGE / 'runtime')
if _RUNTIME not in sys.path:
    sys.path.insert(0, _RUNTIME)
BUNDLE_ERROR = 'Fingerprint bundle unavailable; explicit rebuild required'


def java():
    candidates = [Path(os.environ.get('JAVA_HOME', '/nonexistent')) / 'bin/java',
                  PACKAGE.parent.parent / '.toolchain/jdk/Contents/Home/bin/java']
    return str(next((p for p in candidates if p.is_file()), Path(shutil.which('java') or '/nonexistent')))


def current_baseline(data, inputs, directory, cache, repo, executable):
    """Rebuild the AI sourceCommit with today's analyzer, never yesterday's graph/FP format."""
    from product_incremental import java_run
    from snapshot import snapshot as export_snapshot
    from _yuanwei_viewer.plugin_privacy import plugin_index
    commit = data['source']['indexCommit']
    if commit != inputs['sourceCommit']:
        raise ValueError('Accepted feature source commit mismatch')
    # A projection already nests a hashed build below the workspace cache.
    # A second baseline/archive context there exceeds Windows path limits.
    # Keep the owned scratch baseline directly inside the SAME private cache.
    baseline = Path(tempfile.mkdtemp(prefix='baseline-current-', dir=cache))
    if baseline.is_symlink() or baseline.parent.resolve() != cache.resolve() or not baseline.name.startswith('baseline-current-'):
        raise ValueError('Private baseline cache path required')
    source = baseline / 'snapshot'
    export_snapshot(repo, commit, source)
    output = baseline / 'index.json'
    from xml_mapper_metadata import write_metadata
    metadata = baseline / 'project-metadata.json'
    write_metadata(repo, commit, metadata)
    java_run(executable, ['index', '--repo-root', str(source), '--archive-commit', commit,
                         '--discover-roots', '--all-methods', '--no-config-values', '--framework-inference',
                         '--project-metadata', str(metadata), '--out', str(output)], cache)
    return plugin_index(json.loads(output.read_bytes())), source


def _verified_source(**args):
    try:
        return load_bundle(**args)
    except BundleValidationError as rejected:
        # last-good can advance independently of ai-last-good. Either source
        # may predate T127. Never retarget previous- or launch Java here.
        from fingerprint_bundle import rederive_016
        try:
            return rederive_016(**args)
        except (ValueError, OSError):
            raise rejected from rejected.__cause__


def project(data, inputs, original, index, snapshot, directory, cache, previous, *,
            trusted_repo=None, trusted_commit=None, trusted_previous_commit=None):
    from incremental.features import affected_features
    from _yuanwei_viewer.plugin_privacy import plugin_index
    # Host-pinned identity is the only trust source. Neither AI metadata nor the
    # snapshot proof may choose the repository or either commit.
    try:
        if trusted_repo is None or any(not isinstance(commit, str) or not re.fullmatch(r'[0-9a-f]{40}', commit)
                                       for commit in (trusted_commit, trusted_previous_commit)):
            raise ValueError(BUNDLE_ERROR)
        if (index['source']['commit'] != trusted_commit
                or data['source']['indexCommit'] != trusted_previous_commit
                or inputs['sourceCommit'] != trusted_previous_commit):
            raise ValueError(BUNDLE_ERROR)
        directory, snapshot, cache = Path(directory), Path(snapshot), Path(cache)
        repo = Path(trusted_repo).resolve(strict=True)
        git_root, _ = repository_context(repo)
        common = dict(cache_root=cache, trusted_repo=repo, trusted_git_root=git_root)
        new_fp, after = _verified_source(directory=directory, index_path=directory / 'index.json',
                                    snapshot=snapshot, trusted_commit=trusted_commit, **common)
        current_index = plugin_index(read_owned_code_index(directory / 'index.json', cache))
        if current_index != index:
            raise ValueError(BUNDLE_ERROR)
        if trusted_previous_commit == trusted_commit:
            old_index, old_snapshot = current_index, snapshot
            old_fp, before = deepcopy(new_fp), deepcopy(after)
        else:
            previous = Path(previous)
            old_snapshot = previous / 'snapshot'
            old_args = dict(index_path=previous / 'index.json', snapshot=old_snapshot,
                            trusted_commit=trusted_previous_commit, **common)
            try:
                old_fp, before = load_bundle(directory=directory, prefix='previous-', **old_args)
            except BundleValidationError:
                old_fp, before = _verified_source(directory=previous, **old_args)
            old_index = plugin_index(read_owned_code_index(previous / 'index.json', cache))
            if old_index['source']['commit'] != trusted_previous_commit:
                raise ValueError(BUNDLE_ERROR)
    except (OSError, ValueError, TypeError, KeyError, RecursionError, subprocess.SubprocessError) as cause:
        raise ValueError(BUNDLE_ERROR) from cause
    # Diagnostic normalization must not mutate the validated bundle's mapping.
    new_fp = deepcopy(new_fp)
    # Diagnostic-message punctuation is not a functional prose change. Do not
    # change hashes for return values, validation codes, paths or other literals.
    old_by = {n['id']: n for n in old_index['nodes']}
    normalized_diagnostics = []
    for node in index['nodes']:
        identity = node['id']
        if identity not in old_fp or identity not in new_fp or old_fp[identity] == new_fp[identity]:
            continue
        a, b = old_by[identity].get('evidence'), node.get('evidence')
        if not a or not b:
            continue
        def snippet(root, ev):
            from runtime.viewer.winpaths import io_path
            root = io_path(root)
            target = (root / ev['file']).resolve(strict=True)
            target.relative_to(root.resolve())
            return ''.join(target.read_text().splitlines(keepends=True)[ev['startLine']-1:ev['endLine']])
        if diagnostic_text_only(snippet(old_snapshot, a), snippet(snapshot, b)):
            new_fp[identity] = old_fp[identity]
            normalized_diagnostics.append(identity)
    result = affected_features(old_index, index, data, old_fp, new_fp, include_descendants=False)
    result['diagnosticTextOnlyMethods'] = normalized_diagnostics
    projected = deepcopy(data)
    projected['source']['indexCommit'] = index['source']['commit']
    projected['source']['analyzer'] = index.get('analyzer', {}).get('version', projected['source'].get('analyzer'))
    # Refresh only code citations, to exact current method ranges. No statement/title/summary is rewritten.
    old_nodes = [n for n in old_index['nodes'] if n.get('kind') == 'symbol' and n.get('evidence')]
    new_nodes = {n['id']: n for n in index['nodes']}
    def refresh(value):
        if isinstance(value, dict):
            if value.get('type') == 'code' and isinstance(value.get('file'), str) and isinstance(value.get('startLine'), int):
                matches = [n for n in old_nodes if n['evidence'].get('file') == value['file']
                           and n['evidence']['startLine'] <= value['startLine'] <= value.get('endLine', value['startLine']) <= n['evidence']['endLine']
                           and n['id'] in new_nodes and new_nodes[n['id']].get('evidence')]
                if matches:
                    node = min(matches, key=lambda n: n['evidence']['endLine'] - n['evidence']['startLine'])
                    value.update({key: new_nodes[node['id']]['evidence'][key] for key in ('file', 'startLine', 'endLine')})
            for child in value.values():
                refresh(child)
        elif isinstance(value, list):
            for child in value:
                refresh(child)
    refresh(projected.get('features', []))
    projected.setdefault('unassigned', {})['entries'] = [row['node'] for row in result['unassignedEntries']]
    # Compare each feature's OWN bindings first; inheritance is a separate badge/count.
    definitions = {f['id']: f for f in projected['features']}
    children = {fid: [f['id'] for f in projected['features'] if f.get('parent') == fid] for fid in definitions}
    own = {r['id']: r for r in result['features']}
    by_id = {}
    def evaluate(fid):
        if fid in by_id:
            return by_id[fid]
        feature, row = definitions[fid], own[fid]
        own_pending = bool(feature.get('bindings') or not children[fid]) and row['status'] != '与代码一致'
        child_rows = [evaluate(child) for child in children[fid]]
        pending_children = [child for child in child_rows if child['status'] == 'pending']
        descendant_pending = bool(pending_children)
        methods = row.get('changedMethods', []) if own_pending else []
        def method_reason(method):
            evidence = new_nodes.get(method, {}).get('evidence', {})
            location = (f"（{evidence['file']}:{evidence['startLine']}–{evidence['endLine']}）"
                        if all(key in evidence for key in ('file', 'startLine', 'endLine')) else '')
            return f'方法内容变化：{method}{location}'
        reasons = ([method_reason(method) for method in methods] or ['调用范围或数据操作变化']) if own_pending else []
        if own_pending and row['status'] == '需要你看':
            reasons = ['内容指纹或绑定不足，需要人工核对']
        reasons += ['下级功能待更新：' + definitions[child['id']]['title'] for child in pending_children]
        value = {'id': fid, 'status': 'pending' if own_pending or descendant_pending else 'verified',
                 'ownPending': own_pending, 'descendantPending': descendant_pending,
                 'needsReview': own_pending and row['status'] == '需要你看',
                 'reasons': reasons, 'changedMethods': methods}
        by_id[fid] = value
        return value
    rows = [evaluate(f['id']) for f in projected['features']]
    summary = deepcopy(original.get('summary', {}))
    summary.update(total=len(rows), verified=sum(r['status'] == 'verified' for r in rows),
                   pending=sum(r['status'] == 'pending' for r in rows),
                   ownPending=sum(r['ownPending'] for r in rows),
                   descendantPending=sum(r['descendantPending'] for r in rows))
    levels = {}
    def depth(fid):
        parent = definitions[fid].get('parent')
        return 1 + depth(parent) if parent in definitions else 1
    for feature in projected['features']:
        level = str(depth(feature['id']))
        values = levels.setdefault(level, {'total': 0, 'verified': 0, 'pending': 0, 'ownPending': 0, 'descendantPending': 0})
        values['total'] += 1; values[by_id[feature['id']]['status']] += 1
        values['ownPending'] += int(by_id[feature['id']]['ownPending'])
        values['descendantPending'] += int(by_id[feature['id']]['descendantPending'])
    summary['levels'] = levels
    status = {**deepcopy(original), 'features': rows, 'errors': [], 'summary': summary,
              'verificationMode': 'source-content-reuse'}
    status.setdefault('source', {})['indexCommit'] = index['source']['commit']
    # Only own changes need prose updates; inherited badges do not widen a paid update.
    pending_ids = [r['id'] for r in rows if r['ownPending']]
    current_entry_ids = {n['id'] for n in index['nodes'] if n.get('kind') == 'entrypoint'}
    deleted = []
    for feature in data['features']:
        old_entries = [b['node'] for b in feature.get('bindings', []) if b.get('role') == 'entry']
        missing = sorted(set(old_entries) - current_entry_ids)
        if missing:
            deleted.append({'featureId': feature['id'], 'entries': missing, 'allEntriesDeleted': not (set(old_entries) & current_entry_ids)})
    result['deletedEntries'] = deleted
    previous_unassigned = {e if isinstance(e, str) else e.get('node') for e in data.get('unassigned', {}).get('entries', [])}
    result['entryReviewIds'] = [r['node'] for r in result['unassignedEntries'] if r['isNew'] or r['node'] not in previous_unassigned]
    changed_files = [name for name in sorted(set(before) | set(after)) if before.get(name, {}).get('apiSha256') != after.get(name, {}).get('apiSha256') or [(m.get('className'),m.get('methodName'),m.get('parameterTypes'),m.get('sha256')) for m in before.get(name, {}).get('methods',[])] != [(m.get('className'),m.get('methodName'),m.get('parameterTypes'),m.get('sha256')) for m in after.get(name, {}).get('methods',[])]]
    changed_methods = sorted(k for k in old_fp.keys() | new_fp.keys() if old_fp.get(k) != new_fp.get(k))
    changed_files = sorted(set(changed_files) | {n.get('evidence',{}).get('file') for n in old_index['nodes']+index['nodes'] if n['id'] in changed_methods and n.get('evidence',{}).get('file')})
    result['sourceChanged'] = old_fp != new_fp or bool(changed_files)
    result['sourceChangeFacts'] = {'changedFiles': changed_files[:64], 'changedMethods': changed_methods[:256], 'changedMethodCount': sum(old_fp.get(k) != new_fp.get(k) for k in old_fp.keys() | new_fp.keys()), 'basis': 'AST content + source type-use/API + mapper XML digest; no configuration values'}
    result['newEntryCount'] = len(result['entryReviewIds'])
    summary['newEntries'] = result['newEntryCount']
    summary['deletedEntries'] = sum(len(r['entries']) for r in deleted)
    result['pendingFeatureIds'] = pending_ids
    result['batchParentReviews'] = True
    result['exceptions'] = [item for item in result['exceptions'] if by_id[item['id']]['needsReview']]
    (directory / 'feature-impact.json').write_text(json.dumps(result, ensure_ascii=False) + '\n')
    (directory / 'feature-projection.json').write_text(json.dumps(projected, ensure_ascii=False) + '\n')
    return projected, status, result
