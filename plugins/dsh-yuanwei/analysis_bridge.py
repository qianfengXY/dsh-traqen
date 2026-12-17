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
    generate, _plugin, _index, _snapshot, out, cache = ai.authorized(args)
    original = generate.derive
    directory = out.parent
    def measured_derive(*a, **kw):
        stage(directory, 'evidence', 'done')
        # Only the source-independent pure derived graph is memoized. The caller
        # STILL validates every index edge, source file and evidence range.
        key = ai.digest({'args': a, 'kwargs': kw, 'algorithm': hashlib.sha256(Path(generate.__file__).read_bytes()).hexdigest()})
        cached = directory / ('coverage-derived-v2-' + key + '.json')
        result = None
        try:
            if not cached.is_symlink() and cached.stat().st_nlink == 1:
                from _yuanwei_viewer.packing import unpack, COMPACT_FORMAT
                value = read_artifact(cached, cache)
                if (not isinstance(value, dict) or set(value) != {'key', 'digest', 'derived'} or
                        not isinstance(value['derived'], dict) or value['derived'].get('format') != COMPACT_FORMAT):
                    raise ValueError('Invalid coverage cache')
                expected_key, expected_digest = value.get('key'), value.get('digest')
                derived = unpack(value['derived'])
                value = None  # Release packed containers before hashing the decoded result.
                if expected_key == key and expected_digest == ai.digest(derived):
                    result = derived
        except (OSError, ValueError):
            pass
        finally:
            value = derived = None  # Invalid caches must not overlap the fresh computation.
        with measure(directory, 'coverage'):
            if result is None:
                result = original(*a, **kw)
                from _yuanwei_viewer.packing import pack
                from _yuanwei_viewer.packed_artifact import json_chunks
                write_artifact(cached, cache, json_chunks(
                    {'key': key, 'digest': ai.digest(result), 'derived': pack(result, compact=True)}))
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
    raw_index = ai.read_owned_code_index(index_path, cache)
    index = plugin_index(raw_index)
    generate.validate_graph(index, plugin_safe=True)
    # Only local presentation receives the original index; verification and the
    # unchanged billable prepare/modelInput path use the conservative projection.
    payload=add_project_paths(plugin.make_plugin_payload(raw_index,snapshot),args.repo,cache)
    # The local presentation has its own projection. Do not retain the decoded
    # raw graph through feature verification and whole-payload serialization.
    del raw_index
    directory = out.parent
    mode = getattr(args, 'mode', 'auto')
    features = directory / 'ai-features.json'
    manual = mode in ('draft','partial-update') or (mode == 'auto' and features.exists())
    data = inputs = lock = status = baseline = None
    impact = None
    if manual:
        features = plugin._inside(features, cache)
        inputs_path = plugin._inside(directory / 'ai-input.json', cache)
        try:
            data = ai.json_file(features, ai.MAX_FEATURES)
            inputs = ai.json_file(inputs_path)
            inputs['index'] = ai.read_input_index(inputs, directory=directory, cache_root=cache,
                                                 source_commit=args.expected_commit)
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
                data, status, impact = project(data, inputs, original_status, index, snapshot, directory, cache, previous,
                                             trusted_repo=args.repo, trusted_commit=getattr(args, 'expected_commit', None),
                                             trusted_previous_commit=getattr(args, 'previous_commit', None))
    if data is not None:
        docs, titles, _text = ai.doc_status(data, index, snapshot, directory, previous=lock, materials=inputs['documents'],
                                         trusted_repo=args.repo, trusted_commit=getattr(args, 'expected_commit', None),
                                         cache_root=cache, index_path=index_path)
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
    from _yuanwei_viewer.packing import pack
    from _yuanwei_viewer.packed_artifact import validate, json_chunks
    source_commit = index['source']['commit']
    sidebar = {key: payload.get('workbench', {}).get(key)
               for key in ('unassignedEntries', 'unassignedEntryCount')}
    # Verification is complete: avoid retaining the separate conservative graph
    # and hydrated inputs while constructing/serializing the presentation form.
    del index, inputs, lock, baseline
    packed = pack(payload, compact=True)
    del payload
    validate(packed)
    write_artifact(plugin._inside(directory / 'analysis-payload.json', cache), cache, json_chunks(packed))
    del packed
    if status is None:
        status = {'errors': [], 'features': [], 'summary': {'total': 0, 'verified': 0, 'pending': 0}}
    report = ai.verification_report(status, data, source_commit, ok=True, has_ai=data is not None)
    # The published sidebar and progress/history consume this exact collection,
    # not the separate incremental queue that authorizes billable entry review.
    report.update(sidebar)
    if impact is not None:
        report.update(pendingFeatures=[f for f in status['features'] if f['status'] == 'pending'],
                      pendingFeatureIds=impact['pendingFeatureIds'], newEntryCount=impact.get('newEntryCount',0), sourceChanged=impact.get('sourceChanged',False))
    return report


ARTIFACT_BUDGET = 256 * 1024 * 1024
VIEW_RECEIPT_NAME = 'view-artifact.json'


def read_artifact(path, cache):
    """Owned, bounded UTF-8 read; reject duplicate keys before validating refs."""
    from code_index import _text
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError('Duplicate artifact key')
            result[key] = value
        return result
    return json.loads(_text(path, cache, ARTIFACT_BUDGET), object_pairs_hook=pairs,
                      parse_constant=lambda _: (_ for _ in ()).throw(ValueError('Invalid JSON number')))


def write_artifact(path, cache, chunks, *, budget=ARTIFACT_BUDGET, before_publish=None):
    """Stream into a private sibling; check identity and budget before replace."""
    import os
    import tempfile
    from atomic_io import replace_atomic
    from code_index import _owned, _recheck, _stamp, _check, _path, _directory_stamp
    path, cache = _path(path), _path(cache)
    if not path.is_relative_to(cache) or path == cache:
        raise ValueError('Artifact outside cache')
    # _owned validates all parent components using a temporary regular file;
    # validate existing destination too, including hard links/reparse points.
    previous = _owned(path, cache) if path.exists() or path.is_symlink() else None
    # Check directories before creating the sibling (also when destination absent).
    boundary = cache
    _check(boundary.lstat(), directory=True)
    for component in path.parent.relative_to(cache).parts:
        boundary /= component
        _check(boundary.lstat(), directory=True)
    parent_stamp = _directory_stamp(path.parent.lstat())
    fd, name = tempfile.mkstemp(prefix='.packed-', suffix='.tmp', dir=path.parent)
    temporary = Path(name)
    identity = os.fstat(fd)
    total, digest = 0, hashlib.sha256()
    try:
        with os.fdopen(fd, 'wb') as stream:
            for text in chunks:
                # Template fragments may be larger than JSON tokens.
                for start in range(0, len(text), 16384):
                    chunk = text[start:start + 16384].encode('utf-8')
                    total += len(chunk)
                    if total > budget:
                        raise ValueError('Artifact size budget exceeded')
                    stream.write(chunk)
                    digest.update(chunk)
            stream.flush()
            os.fsync(stream.fileno())
        _, written, chain = _owned(temporary, cache)
        if (written.st_dev, written.st_ino) != (identity.st_dev, identity.st_ino) or written.st_size != total:
            raise ValueError('Artifact identity changed')
        if before_publish is not None:
            before_publish()
        _recheck(chain)
        if _directory_stamp(path.parent.lstat()) != parent_stamp:
            raise ValueError('Artifact parent changed')
        if previous is not None:
            _recheck(previous[2])
        elif path.exists() or path.is_symlink():
            raise ValueError('Artifact destination changed')
        replace_atomic(temporary, path)
        published = _owned(path, cache)[1]
        if _stamp(published) != _stamp(written):
            # Rename may update ctime on some platforms; compare stable facts.
            if (published.st_dev, published.st_ino, published.st_size) != (written.st_dev, written.st_ino, total):
                raise ValueError('Published artifact changed')
        return {'version': 1, 'format': 'packed-v2', 'bytes': total, 'sha256': digest.hexdigest()}
    finally:
        # Never unlink through a replaced parent or a substituted temporary.
        try:
            current = temporary.lstat()
            if (_directory_stamp(path.parent.lstat()) == parent_stamp and
                    (current.st_dev, current.st_ino) == (identity.st_dev, identity.st_ino)):
                temporary.unlink()
        except FileNotFoundError:
            pass


def render(args):
    generate, plugin, index, snapshot, out, cache = ai.authorized(args)
    payload = read_artifact(plugin._inside(out.parent / 'analysis-payload.json', cache), cache)
    from _yuanwei_viewer.packing import COMPACT_FORMAT
    from stage_events import measure
    with measure(out.parent,'page'):
        if isinstance(payload, dict) and any(key in payload for key in ('format', 'strings', 'data')):
            if payload.get('format') != COMPACT_FORMAT:
                raise ValueError('Unknown analysis payload format')
            receipt = write_artifact(out, cache, generate.iter_render_packed(payload, linked=True),
                                     before_publish=lambda: plugin.authorized_paths(index, snapshot, out, cache))
            # A failed receipt write fails the render stage; the host must verify
            # bytes/hash before granting its separate packed HTML budget.
            write_artifact(out.parent / VIEW_RECEIPT_NAME, cache,
                           [json.dumps(receipt, sort_keys=True, separators=(',', ':'))], budget=4096)
        else:
            ai.write_html(plugin,index,snapshot,out,cache,generate.render(payload,linked=True))
    return {'ok': True, 'htmlBytes': out.stat().st_size}


VERIFICATION_REPORT_BUDGET = 2 * 1024 * 1024
VERIFICATION_REPORT_NAME = 'verification-report.json'


class VerificationReportError(ValueError):
    """Transport failure, never a feature-verification rejection."""


def publish_verification_report(args, report):
    """Publish a complete bounded report; only the CLI uses this transport.

    The cache is already authorized (including its Windows DACL) by verify().
    As with code_index, writers must be serialized by the caller. Aliases above
    the cache are allowed, but no link/reparse component inside it is accepted.
    """
    import os
    import tempfile
    from atomic_io import replace_atomic
    from code_index import _path, _check, _directory_stamp, _stamp, _recheck, _same_open

    temporary = None
    temporary_identity = None
    fd = None
    try:
        raw = _path(args.cache_root)
        info = raw.lstat()
        _check(info, directory=True)
        boundary = raw.resolve(strict=True)
        if _directory_stamp(boundary.lstat()) != _directory_stamp(info):
            raise ValueError()
        directory = _path(args.out).parent
        try:
            relative = directory.relative_to(raw)
        except ValueError:
            relative = directory.relative_to(boundary)
        if not relative.parts:
            raise ValueError()
        chain = [(raw, _directory_stamp(info), True),
                 (boundary, _directory_stamp(info), True)]
        directory = boundary
        for part in relative.parts:
            directory /= part
            info = directory.lstat()
            _check(info, directory=True)
            chain.append((directory, _directory_stamp(info), True))
        target = directory / VERIFICATION_REPORT_NAME
        previous = None
        try:
            previous = target.lstat()
            _check(previous, directory=False)
        except FileNotFoundError:
            pass
        # iterencode avoids materializing a second full JSON string. Split even
        # a single large JSON token before encoding, enforcing encoded bytes.
        chunks, total = [], 0
        encoder = json.JSONEncoder(ensure_ascii=False, allow_nan=False, separators=(',', ':'))
        for token in encoder.iterencode(report):
            for start in range(0, len(token), 16384):
                chunk = token[start:start + 16384].encode('utf-8')
                total += len(chunk)
                if total > VERIFICATION_REPORT_BUDGET:
                    raise ValueError()
                chunks.append(chunk)
        digest = hashlib.sha256()
        fd, name = tempfile.mkstemp(prefix='.verification-report-', suffix='.tmp', dir=directory)
        temporary = Path(name)
        temporary_identity = os.fstat(fd)
        stream = os.fdopen(fd, 'wb')
        fd = None  # The stream owns the descriptor from here onward.
        with stream:
            for chunk in chunks:
                stream.write(chunk)
                digest.update(chunk)
            stream.flush()
            os.fsync(stream.fileno())
            written = os.fstat(stream.fileno())
            _check(written, directory=False)
            # Windows path/handle ctime can differ. Compare across APIs once,
            # then recheck both full stamps independently (including ctime).
            named = temporary.lstat()
            _check(named, directory=False)
            if written.st_size != total or not _same_open(named, written):
                raise ValueError()
            _recheck(chain)
            try:
                current = target.lstat()
            except FileNotFoundError:
                current = None
            if (current is None) != (previous is None) or (
                    current is not None and _stamp(current) != _stamp(previous)):
                raise ValueError()
            if _stamp(temporary.lstat()) != _stamp(named) or _stamp(os.fstat(stream.fileno())) != _stamp(written):
                raise ValueError()
        replace_atomic(temporary, target)
        temporary = None
        _recheck(chain)
        published = target.lstat()
        _check(published, directory=False)
        if (published.st_dev, published.st_ino, published.st_size) != (
                written.st_dev, written.st_ino, total):
            raise ValueError()
        return {'kind': 'yuanwei-verification-report', 'version': 1,
                'bytes': total, 'sha256': digest.hexdigest()}
    except Exception:
        raise VerificationReportError('Verification report rejected') from None
    finally:
        if fd is not None:
            try:
                os.close(fd)
            except OSError:
                pass
        if temporary is not None and temporary_identity is not None:
            try:
                current = temporary.lstat()
                if (current.st_dev, current.st_ino) == (temporary_identity.st_dev, temporary_identity.st_ino):
                    temporary.unlink()
            except OSError:
                pass


def main():
    parser = DiagnosticArgumentParser()
    parser.add_argument('command', choices=('verify', 'render'))
    parser.add_argument('--mode', choices=('auto', 'code', 'reuse', 'draft','partial-update'), default='auto')
    parser.add_argument('--expected-commit')
    parser.add_argument('--previous-commit')
    for flag in ('index', 'snapshot', 'out', 'cache-root', 'repo'):
        parser.add_argument('--' + flag, required=True)
    phase = 'CODE_VERIFY'
    try:
        args = parser.parse_args()
        phase = 'CODE_VERIFY' if args.command == 'verify' else 'CODE_RENDER'
        result = publish_verification_report(args, verify(args)) if args.command == 'verify' else render(args)
        print(json.dumps(result, ensure_ascii=False))
        return 0
    except Exception as error:
        # Keep transport exceptions opaque to callers, but locate the actual
        # rejection rather than the common VerificationReportError wrapper.
        cause = error.__context__ if isinstance(error, VerificationReportError) else None
        print(diagnostic_marker(cause or error, 'STAGE_WRITE' if isinstance(error, StageWriteError) else phase,
                                location=phase == 'CODE_VERIFY'), file=sys.stderr)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
