#!/usr/bin/env python3
"""Staged deterministic code, accepted-tree reuse and strict draft verification.

Accepted AI files/locks are immutable inputs. Only WorkspaceEngine commits
pointers; a rejected candidate never becomes the accepted-tree fallback.
"""
import json
import sys
import hashlib
from pathlib import Path

import ai_bridge as ai
from generate_plugin import add_project_paths
from stage_events import stage, measure, StageWriteError
from diagnostics import diagnostic_marker, DiagnosticArgumentParser
from partial_features import pending_status


def verify(args):
    generate = ai.authorized(args)[0]
    original = generate.derive
    directory = ai.authorized(args)[4].parent
    def measured_derive(*a, **kw):
        stage(directory, 'evidence', 'done')
        # Only the source-independent pure derived graph is memoized. The caller
        # STILL validates every index edge, source file and evidence range.
        key = ai.digest({'args': a, 'kwargs': kw, 'algorithm': hashlib.sha256(Path(generate.__file__).read_bytes()).hexdigest()})
        cached = directory / ('coverage-derived-' + key + '.json')
        result = None
        try:
            if not cached.is_symlink() and cached.stat().st_nlink == 1:
                value = ai.json_file(cached, 64 * 1024 * 1024)
                if value.get('key') == key and value.get('digest') == ai.digest(value.get('derived')):
                    result = value['derived']
        except (OSError, ValueError):
            pass
        with measure(directory, 'coverage'):
            if result is None:
                result = original(*a, **kw)
                ai.atomic_json(cached, {'key': key, 'digest': ai.digest(result), 'derived': result})
        stage(directory, 'evidence', 'running')
        return result
    generate.derive = measured_derive
    try:
        result = _verify(args)
        stage(directory, 'evidence', 'done' if result.get('ok') else 'failed')
        return result
    except BaseException:
        stage(directory, 'evidence', 'failed')
        raise
    finally:
        generate.derive = original


def _verify(args):
    generate, plugin, index_path, snapshot, out, cache = ai.authorized(args)
    from _yuanwei_viewer.plugin_privacy import plugin_index
    from _yuanwei_viewer.workbench import derive_workbench
    from _yuanwei_viewer.provenance import build_provenance

    directory = out.parent
    stage(directory,'evidence','running')
    raw_index = ai.json_file(index_path)
    index = plugin_index(raw_index)
    generate.validate_graph(index, plugin_safe=True)
    # Only local presentation receives the original index; verification and the
    # unchanged billable prepare/modelInput path use the conservative projection.
    payload=add_project_paths(plugin.make_plugin_payload(raw_index,snapshot),args.repo,cache)
    directory = out.parent
    mode = getattr(args, 'mode', 'auto')
    features = directory / 'ai-features.json'
    manual = mode in ('draft','partial-update') or (mode == 'auto' and features.exists())
    data = inputs = lock = status = None
    impact = None
    if manual:
        features = plugin._inside(features, cache)
        inputs_path = plugin._inside(directory / 'ai-input.json', cache)
        try:
            data = ai.json_file(features, 2 * 1024 * 1024)
            inputs = ai.json_file(inputs_path)
        except (OSError, ValueError, UnicodeError):
            status = {'errors': ['Malformed or missing draft JSON/input artifact'], 'features': [],
                      'summary': {'total': 0, 'verified': 0, 'pending': 0}}
            return ai.rejected_report(directory, index, status, data)
        status, rejection = ai.draft_status(data, index, args.repo, inputs, directory)
        if rejection is not None:
            return rejection
        if mode=='partial-update':
            impact=ai.json_file(plugin._inside(directory/'feature-impact.json',cache))
            remaining=data.get('generation',{}).get('pendingFeatureIds')
            if data.get('generation',{}).get('partialUpdate') is not True or not isinstance(remaining,list):
                raise ValueError('Missing pending update provenance')
            status=pending_status(data,status,remaining,impact)
    elif mode != 'code':
        # Explicit reuse must never inspect a failed staged ai-features.json.
        baseline = ai.accepted_features(plugin, cache, directory, index, args.repo, include_directory=True)
        if baseline is not None:
            data, inputs, lock, original_status, previous = baseline
            if inputs['sourceCommit'] == index['source']['commit']:
                status = ai.reused_status(data, inputs, original_status, index, args.repo)
            else:
                from feature_reuse import project
                data, status, impact = project(data, inputs, original_status, index, snapshot, directory, cache, previous)
    if data is not None:
        docs, titles, _text = ai.doc_status(data, index, snapshot, directory, previous=lock, materials=inputs['documents'])
        if impact is not None:
            by_id = {f['id']: f for f in status['features']}
            from collections import Counter
            for section in docs['sections']:
                if section.get('id') in by_id:
                    row = by_id[section['id']]
                    section['status'] = 'fresh' if row['status'] == 'verified' else 'stale'
                    section['incrementalReasons'] = row['reasons']
            counts = Counter(section['status'] for section in docs['sections'])
            docs['summary'] = {key: counts[key] for key in docs['summary']}
        same_commit = inputs['sourceCommit'] == index['source']['commit']
        payload.update(featureData=data, featureStatus=status, featureMaterials=dict(inputs['documents']),
                       docStatus=docs, sourceVersions={}, ai={**data.get('generation', {}),
                       **({'stale': not same_commit, 'currentCommit': index['source']['commit']} if not manual else {})})
        payload['workbench'] = derive_workbench(index, payload['derived'], docs, document_titles=titles,
                                               feature_data=data, feature_status=status)
        ai.link_documents(payload, docs)
        payload['provenance'] = build_provenance(index, data, payload['sources'], payload['featureMaterials'])
        ai.atomic_json(plugin._inside(directory / 'ai-feature-status.json', cache), status)
    ai.atomic_json(plugin._inside(directory / 'analysis-payload.json', cache), payload)
    if status is None:
        status = {'errors': [], 'features': [], 'summary': {'total': 0, 'verified': 0, 'pending': 0}}
    report = ai.verification_report(status, data, index['source']['commit'], ok=True, has_ai=data is not None)
    # The published sidebar and progress/history consume this exact collection,
    # not the separate incremental queue that authorizes billable entry review.
    workbench = payload.get('workbench', {})
    report.update(unassignedEntries=workbench.get('unassignedEntries'),
                  unassignedEntryCount=workbench.get('unassignedEntryCount'))
    if impact is not None:
        report.update(pendingFeatures=[f for f in status['features'] if f['status'] == 'pending'],
                      pendingFeatureIds=impact['pendingFeatureIds'], newEntryCount=impact.get('newEntryCount',0), sourceChanged=impact.get('sourceChanged',False))
    return report


def render(args):
    generate, plugin, index, snapshot, out, cache = ai.authorized(args)
    payload = ai.json_file(plugin._inside(out.parent / 'analysis-payload.json', cache), 256 * 1024 * 1024)
    from stage_events import measure
    with measure(out.parent,'page'):
        ai.write_html(plugin,index,snapshot,out,cache,generate.render(payload,linked=True))
    return {'ok': True, 'htmlBytes': out.stat().st_size}


def main():
    parser = DiagnosticArgumentParser()
    parser.add_argument('command', choices=('verify', 'render'))
    parser.add_argument('--mode', choices=('auto', 'code', 'reuse', 'draft','partial-update'), default='auto')
    for flag in ('index', 'snapshot', 'out', 'cache-root', 'repo'):
        parser.add_argument('--' + flag, required=True)
    phase = 'CODE_VERIFY'
    try:
        args = parser.parse_args()
        phase = 'CODE_VERIFY' if args.command == 'verify' else 'CODE_RENDER'
        print(json.dumps(verify(args) if args.command == 'verify' else render(args), ensure_ascii=False))
        return 0
    except Exception as error:
        print(diagnostic_marker(error, 'STAGE_WRITE' if isinstance(error, StageWriteError) else phase), file=sys.stderr)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
