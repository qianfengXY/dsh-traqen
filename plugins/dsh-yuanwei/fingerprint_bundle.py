"""Read-only v4 fingerprint bundle integrity; stdlib only, no launcher/import hooks.

Callers MUST establish strict_source/repository_context and private-cache ownership
before calling, and supply their independently trusted repo, Git root and commit.
Neither a manifest nor snapshot-source.json is a trust source. This is an integrity
check, not authentication against an attacker able to rewrite the entire cache.
Serialize cache writers externally: checks detect ordinary replacement races but
are not a filesystem sandbox against concurrent hostile directory replacement.

compute_identity hashes the RAW on-disk index (never a model-safe projection).
make_manifest returns a dict for the caller to atomically publish LAST, after facts
and fingerprints. load_bundle recomputes identity and returns only fingerprints
and the facts 'files' mapping; no index, proof or source bytes enter its result.
All three functions are read-only; BundleValidationError means reject/recompute.
The caller, not this module, chooses whether launching an analyzer is permitted.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import stat
from code_index import _same_open, _stamp
from owned_inputs import RawIndex, hash_owned
from snapshot import repository_prefix
from runtime.viewer.winpaths import io_path

PACKAGE = Path(__file__).resolve().parent
VERSION = 4
ALGORITHM = 'SourceFingerprints-type-scope-v3'
# Kept identical to incremental.engine without importing analyzer-adjacent code.
JAVA = re.compile(r'(?:[^/]+/)*src/(?:main|test)/java/.+\.java\Z')
IDENTITY_KEYS = frozenset({
    'version', 'algorithm', 'scopeImplementation', 'jarSha256', 'indexSha256',
    'sourceCommit', 'sourceRulesSha256', 'snapshotSha256', 'snapshotSourceSha256',
    'sourceIdentity',
})


class BundleValidationError(ValueError):
    """Fixed diagnostic deliberately excludes source, configuration and paths."""


def _reject():
    raise BundleValidationError('Fingerprint bundle rejected')


def _digest(value):
    # incremental.engine.digest: canonical JSON, no trailing newline; bytes raw.
    data = value if isinstance(value, bytes) else json.dumps(
        value, sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode()
    return hashlib.sha256(data).hexdigest()


def _json(data):
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                _reject()
            result[key] = value
        return result
    return json.loads(data, object_pairs_hook=pairs,
                      parse_constant=lambda _value: _reject())


def _linked(info):
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, 'st_file_attributes', 0) & 0x400)  # Windows reparse point


def _boundary(value):
    raw = Path(os.path.abspath(value))
    info = raw.lstat()
    if _linked(info) or not stat.S_ISDIR(info.st_mode) or (hasattr(os, 'getuid') and info.st_uid != os.getuid()):
        _reject()
    # Resolve only ABOVE the owned boundary; /var -> /private/var is legitimate.
    return raw, raw.resolve(strict=True)


def _owned(value, boundary, *, directory=False):
    raw, resolved = _boundary(boundary)
    path = Path(os.path.abspath(value))
    try:
        relative = path.relative_to(raw)
    except ValueError:
        relative = path.relative_to(resolved)
    current = resolved
    parts = relative.parts
    for position, part in enumerate(parts):
        current = current / part
        info = io_path(current).lstat()
        if _linked(info) or (hasattr(os, 'getuid') and info.st_uid != os.getuid()):
            _reject()
        if position < len(parts) - 1 and not stat.S_ISDIR(info.st_mode):
            _reject()
    info = io_path(current).lstat()
    if directory:
        if not stat.S_ISDIR(info.st_mode):
            _reject()
    elif not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        _reject()
    return current


def _read(value, boundary, limit=64 * 1024 * 1024):
    path = _owned(value, boundary)
    before = path.lstat()
    if before.st_size > limit:
        _reject()
    fd = os.open(path, os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0) |
                 getattr(os, 'O_BINARY', 0) | getattr(os, 'O_NONBLOCK', 0))
    with os.fdopen(fd, 'rb') as stream:
        opened = os.fstat(stream.fileno())
        if _linked(opened) or not _same_open(before, opened):
            _reject()
        data = stream.read(limit + 1)
        if len(data) > limit:
            _reject()
        if _stamp(os.fstat(stream.fileno())) != _stamp(opened):
            _reject()
    if _stamp(path.lstat()) != _stamp(before):
        _reject()
    return data


def _source_identity(repo, git_root, commit):
    if not isinstance(commit, str) or not re.fullmatch('[0-9a-f]{40}', commit):
        _reject()
    root = Path(repo).resolve(strict=True)
    git = Path(git_root).resolve(strict=True)
    if not root.is_dir() or not git.is_dir():
        _reject()
    # Same filesystem-only identity proof as the snapshot producer; never infer
    # trust from artifact paths or casefold distinct directories. Keep the Host's
    # resolved root spelling, which snapshot-source.json records independently.
    subdir = repository_prefix(git, root).removesuffix('/')
    return {'root': str(root), 'gitRoot': str(git),
            'projectSubdir': subdir, 'commit': commit}


def _snapshot(snapshot, cache_root, source):
    root = _owned(snapshot, cache_root, directory=True)
    rows = []
    def failed(_error):
        _reject()
    for base, dirs, files in os.walk(io_path(root), followlinks=False, onerror=failed):
        base = root / Path(base).relative_to(io_path(root))
        for name in dirs:
            _owned(Path(base) / name, cache_root, directory=True)
        for name in files:
            path = _owned(Path(base) / name, cache_root)
            relative = path.relative_to(root).as_posix()
            # Inspect metadata for all entries, but NEVER read configuration bytes.
            if not JAVA.fullmatch(relative):
                continue
            if '.git' in Path(relative).parts or '\\' in relative or ':' in relative:
                _reject()
            prefix = source['projectSubdir']
            if prefix and not relative.startswith(prefix + '/'):
                _reject()
            rows.append([relative, hash_owned(path, cache_root, 64 * 1024 * 1024)])
    if not rows:
        _reject()
    return _digest(sorted(rows))


def _identity(*, index_path, snapshot, cache_root, trusted_repo,
              trusted_git_root, trusted_commit, package_root, raw_index=None):
    source = _source_identity(trusted_repo, trusted_git_root, trusted_commit)
    token = raw_index if type(raw_index) is RawIndex else RawIndex(index_path, cache_root)
    index, index_sha256 = token.validate(index_path, cache_root)
    if not isinstance(index, dict) or not isinstance(index.get('source'), dict):
        _reject()
    if index['source'].get('commit') != trusted_commit:
        _reject()
    snapshot = _owned(snapshot, cache_root, directory=True)
    # Raw index and its snapshot/proof are one source build, even when derived
    # previous-/baseline- artifacts are published into another build directory.
    if _owned(index_path, cache_root).parent != snapshot.parent:
        _reject()
    proof_bytes = _read(snapshot.parent / 'snapshot-source.json', cache_root)
    proof = _json(proof_bytes)
    if not isinstance(proof, dict) or type(proof.get('version')) is not int or proof['version'] != 1:
        _reject()
    # snapshot.py omits gitRoot/projectSubdir for a repository-root project.
    expected = {'version': 1, 'root': source['root'], 'commit': trusted_commit}
    if source['projectSubdir']:
        expected.update(gitRoot=source['gitRoot'], projectSubdir=source['projectSubdir'])
    else:
        if 'gitRoot' in proof:
            expected['gitRoot'] = source['gitRoot']
        if 'projectSubdir' in proof:
            expected['projectSubdir'] = ''
    if proof != expected:
        _reject()
    package = Path(package_root)
    return {
        'version': VERSION, 'algorithm': ALGORITHM,
        'scopeImplementation': _digest(_read(package / 'scope_signatures.py', package)),
        'jarSha256': hash_owned(package / 'runtime/traqen-java.jar', package),
        'indexSha256': index_sha256, 'sourceCommit': trusted_commit,
        'sourceRulesSha256': _digest(_read(package / 'source-rules.json', package)),
        'snapshotSha256': _snapshot(snapshot, cache_root, source),
        'snapshotSourceSha256': _digest(proof_bytes), 'sourceIdentity': source,
    }


def compute_identity(*, index_path, snapshot, cache_root, trusted_repo,
                     trusted_git_root, trusted_commit, package_root=PACKAGE, raw_index=None):
    """Compute local-only identity from explicit trusted inputs; never run Git."""
    try:
        return _identity(index_path=index_path, snapshot=snapshot, cache_root=cache_root,
                         trusted_repo=trusted_repo, trusted_git_root=trusted_git_root,
                         trusted_commit=trusted_commit, package_root=package_root, raw_index=raw_index)
    except (OSError, ValueError, TypeError, KeyError, RecursionError) as cause:
        raise BundleValidationError('Fingerprint bundle rejected') from cause


def _check_identity(identity):
    if not isinstance(identity, dict) or set(identity) != IDENTITY_KEYS:
        _reject()
    if type(identity['version']) is not int or identity['version'] != VERSION or identity['algorithm'] != ALGORITHM:
        _reject()
    for key in IDENTITY_KEYS - {'version', 'algorithm', 'sourceIdentity', 'sourceCommit'}:
        if not isinstance(identity[key], str) or not re.fullmatch('[0-9a-f]{64}', identity[key]):
            _reject()
    source = identity['sourceIdentity']
    if not isinstance(source, dict) or set(source) != {'root', 'gitRoot', 'projectSubdir', 'commit'}:
        _reject()
    if source != _source_identity(source['root'], source['gitRoot'], identity['sourceCommit']):
        _reject()


def _artifacts(directory, cache_root, prefix):
    if not isinstance(prefix, str) or (prefix and not re.fullmatch('[a-zA-Z0-9_-]+', prefix)):
        _reject()
    directory = _owned(directory, cache_root, directory=True)
    return (directory / (prefix + 'fingerprints-manifest.json'),
            directory / (prefix + 'fingerprints.json'),
            directory / (prefix + 'file-facts.json'))


def _payloads(output_bytes, facts_bytes):
    output, facts = _json(output_bytes), _json(facts_bytes)
    if not isinstance(output, dict) or any(
            not isinstance(value, str) or not re.fullmatch('[0-9a-f]{64}', value)
            for value in output.values()):
        _reject()
    if not isinstance(facts, dict) or not isinstance(facts.get('files'), dict):
        _reject()
    for path, value in facts['files'].items():
        if (not JAVA.fullmatch(path) or '..' in path.split('/') or '.git' in path.split('/')
                or '\\' in path or ':' in path or not isinstance(value, dict)):
            _reject()
    return output, facts['files']


def make_manifest(identity, *, directory, cache_root, prefix=''):
    """Seal freshly computed identity and existing artifact bytes; does not write.

    Pass ONLY compute_identity's result, not an old manifest's identity. Publish
    this returned manifest atomically last while holding the caller's cache lock.
    """
    try:
        _check_identity(identity)
        _manifest, output, facts = _artifacts(directory, cache_root, prefix)
        output_bytes, facts_bytes = _read(output, cache_root), _read(facts, cache_root)
        _payloads(output_bytes, facts_bytes)
        return {**identity, 'outputSha256': _digest(output_bytes),
                'fileFactsSha256': _digest(facts_bytes)}
    except (OSError, ValueError, TypeError, KeyError, RecursionError) as cause:
        raise BundleValidationError('Fingerprint bundle rejected') from cause


def rederive_016(*, directory, index_path, snapshot, cache_root, trusted_repo,
                 trusted_git_root, trusted_commit, package_root=PACKAGE):
    """Recompute, never authorize a stale bundle or write an accepted build.

    T127 changed only model_source_facts path spelling. Pin BOTH implementations;
    require the exact old receipt, then reproduce every fingerprint with current
    rules and the pinned Git commit. All other upgrades require normal rebuild.
    """
    from incremental.engine import method_fingerprints
    from scope_signatures import enrich_fingerprints, mapper_sql_signatures, referenced_config_signatures
    raw = RawIndex(index_path, cache_root)
    args = dict(index_path=index_path, snapshot=snapshot, cache_root=cache_root,
                trusted_repo=trusted_repo, trusted_git_root=trusted_git_root,
                trusted_commit=trusted_commit, package_root=package_root, raw_index=raw)
    identity = compute_identity(**args)
    if identity['scopeImplementation'] != 'f3f3ababc7ca808d4cc274a9f6b5d6f5a31bced93fb6afab7d7b606411eec099':
        _reject()
    manifest, output, facts = _artifacts(directory, cache_root, '')
    saved = _json(_read(manifest, cache_root))
    output_bytes, facts_bytes = _read(output, cache_root), _read(facts, cache_root)
    expected = dict(identity, scopeImplementation='94b671fbb9ade5358d5d038cdc1a34f7cd33bd00ead86ab7f860646f9ca4e133',
                    outputSha256=_digest(output_bytes), fileFactsSha256=_digest(facts_bytes))
    if not isinstance(saved, dict) or type(saved.get('version')) is not int or saved != expected:
        _reject()
    prior, files = _payloads(output_bytes, facts_bytes)
    index = raw.index
    current = enrich_fingerprints(index, files, method_fingerprints(index, files),
                                  mapper_sql_signatures(trusted_repo, trusted_commit),
                                  referenced_config_signatures(trusted_repo, trusted_commit, index))
    if current != prior or compute_identity(**args) != identity:
        _reject()
    return current, files


def load_bundle(*, directory, index_path, snapshot, cache_root, trusted_repo,
                trusted_git_root, trusted_commit, prefix='', package_root=PACKAGE, raw_index=None):
    """Validate v4 from scratch, then return (fingerprints, file_facts_mapping).

    Missing/stale/unsafe/malformed bundles raise BundleValidationError. No writes,
    recovery, analyzer launch, repository traversal or user configuration reads.
    """
    try:
        manifest, output, facts = _artifacts(directory, cache_root, prefix)
        saved = _json(_read(manifest, cache_root))
        if not isinstance(saved, dict) or set(saved) != IDENTITY_KEYS | {'outputSha256', 'fileFactsSha256'}:
            _reject()
        if type(saved['version']) is not int or saved['version'] != VERSION or saved['algorithm'] != ALGORITHM:
            _reject()
        expected = _identity(index_path=index_path, snapshot=snapshot, cache_root=cache_root,
                             trusted_repo=trusted_repo, trusted_git_root=trusted_git_root,
                             trusted_commit=trusted_commit, package_root=package_root, raw_index=raw_index)
        output_bytes, facts_bytes = _read(output, cache_root), _read(facts, cache_root)
        expected.update(outputSha256=_digest(output_bytes), fileFactsSha256=_digest(facts_bytes))
        if saved != expected:
            _reject()
        return _payloads(output_bytes, facts_bytes)
    except (OSError, ValueError, TypeError, KeyError, RecursionError) as cause:
        raise BundleValidationError('Fingerprint bundle rejected') from cause
