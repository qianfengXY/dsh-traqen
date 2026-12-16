#!/usr/bin/env python3
"""Versioned, local-only pending projection. Never render or publish a graph."""
import sys
from diagnostics import DiagnosticArgumentParser, diagnostic_marker
import json
from pathlib import Path
import ai_bridge as ai


def main():
    p = DiagnosticArgumentParser()
    for name in ('index', 'snapshot', 'out', 'cache-root', 'repo', 'version', 'expected-commit', 'previous-commit'):
        p.add_argument('--' + name, required=True)
    a = p.parse_args()
    _, plugin, index_file, snapshot, out, cache = ai.authorized(a)
    from _yuanwei_viewer.plugin_privacy import plugin_index
    from _yuanwei_viewer.feature_projection import feature_entry_assignment
    index = plugin_index(ai.read_owned_code_index(index_file, cache))
    from feature_reuse import BUNDLE_ERROR
    try:
        import re
        if any(not re.fullmatch(r'[0-9a-f]{40}', commit) for commit in (a.expected_commit, a.previous_commit)):
            raise ValueError(BUNDLE_ERROR)
        source = ai.strict_source()(a.repo, a.expected_commit)
        if source.commit != a.expected_commit or index['source']['commit'] != source.commit:
            raise ValueError(BUNDLE_ERROR)
    except Exception:
        raise ValueError(BUNDLE_ERROR) from None
    baseline = ai.accepted_features(plugin, cache, out.parent, index, a.repo, include_directory=True)
    if baseline is None:
        raise ValueError('No accepted tree for projection')
    data, inputs, lock, original, previous = baseline
    if inputs.get('sourceCommit') != a.previous_commit or data.get('source', {}).get('indexCommit') != a.previous_commit:
        raise ValueError(BUNDLE_ERROR)
    if inputs['sourceCommit'] == index['source']['commit']:
        # Same-source current analysis: no legacy pending list can authorize work.
        projected = data
        status = ai.reused_status(data, inputs, original, index, a.repo)
        impact = {'pendingFeatureIds': [], 'entryReviewIds': [], 'newEntryCount': 0,
                  'sourceChanged': False, 'features': [], 'unassignedEntries': []}
    else:
        from feature_reuse import project
        projected, status, impact = project(data, inputs, original, index, snapshot, out.parent, cache, previous,
                                            trusted_repo=a.repo, trusted_commit=source.commit,
                                            trusted_previous_commit=a.previous_commit)
    # Preserve already-verified partial prose; only recompute its remaining marks.
    latest_file = plugin._inside(index_file.parent / 'published-projection.json', cache)
    if latest_file.exists():
        latest = ai.json_file(latest_file, 2 * 1024 * 1024)
        generation = latest.get('generation', {})
        updated = set(generation.get('updatedFeatureIds', []))
        if updated and generation.get('sourceCommit') == index['source']['commit']:
            latest_inputs = ai.json_file(plugin._inside(out.parent / 'published-input.json', cache))
            # A copied reference is valid only for the exact same raw index bytes.
            # Never retarget/re-sign a baseline receipt to a different commit.
            latest_inputs['index'] = ai.read_input_index(latest_inputs, directory=index_file.parent,
                                                        cache_root=cache, source_commit=a.expected_commit)
            checked, rejection = ai.draft_status(latest, index, a.repo, latest_inputs, out.parent)
            if rejection is not None or checked.get('errors'):
                raise ValueError('Partial published prose must verify before projection reuse')
            projected = latest
            definitions = {f['id']: f for f in projected['features']}
            own = set(impact['pendingFeatureIds']) - updated
            own |= {fid for fid in generation.get('pendingFeatureIds', []) if fid in definitions and any(f.get('parent') == fid for f in projected['features'])}
            rows = {r['id']: r for r in status['features']}
            done = {}
            def row(fid):
                if fid in done:
                    return done[fid]
                children = [row(f['id']) for f in projected['features'] if f.get('parent') == fid]
                inherited = any(c['status'] == 'pending' for c in children)
                value = {**rows.get(fid, {'id': fid, 'reasons': [], 'changedMethods': []}), 'ownPending': fid in own, 'descendantPending': inherited, 'status': 'pending' if fid in own or inherited else 'verified'}
                done[fid] = value
                return value
            status['features'] = [row(fid) for fid in definitions]
            status['summary'].update(total=len(done), ownPending=len(own), descendantPending=sum(r['descendantPending'] for r in done.values()), pending=sum(r['status'] == 'pending' for r in done.values()), verified=sum(r['status'] == 'verified' for r in done.values()))
            impact['pendingFeatureIds'] = sorted(own)
            assigned = {b['node'] for f in projected['features'] for b in f.get('bindings', []) if b.get('role') == 'entry'}
            impact['entryReviewIds'] = [eid for eid in impact['entryReviewIds'] if eid not in assigned]
            impact['newEntryCount'] = len(impact['entryReviewIds'])
    # Count after selecting verified partial prose: the original accepted tree
    # and the incremental review queue may no longer match the displayed tree.
    assignment = feature_entry_assignment(index, projected)
    impact['projectionVersion'] = a.version
    impact['batchParentReviews'] = True
    ai.atomic_json(out.parent / 'feature-projection.json', projected)
    ai.atomic_json(out.parent / 'feature-impact.json', impact)
    ai.atomic_json(out.parent / 'projection-status.json', status)
    print(json.dumps({'version': a.version, 'summary': status['summary'],
                      'pendingFeatures': [f for f in status['features'] if f['status'] == 'pending'],
                      'newEntryCount': impact['newEntryCount'], 'sourceChanged': impact['sourceChanged'],
                      'unassignedEntries': assignment['unassignedEntries'],
                      'unassignedEntryCount': assignment['unassignedEntryCount']}))


if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        print(diagnostic_marker(error, 'AI_PREPARE', location=True), file=sys.stderr)
        raise SystemExit(2)
