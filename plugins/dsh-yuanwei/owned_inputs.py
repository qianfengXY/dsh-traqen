"""Fixed owned raw-index references and low-copy integrity helpers."""
import hashlib
import json
import os
from pathlib import Path
import re
from code_index import (_owned, _same_open, _stamp, _recheck, _check, read_owned_code_index,
                        CODE_INDEX_BUDGET, _read_attested_code_index)


def hash_owned(path, cache, budget=CODE_INDEX_BUDGET):
    target, before, chain = _owned(path, cache)
    if before.st_size > budget:
        raise ValueError('Owned input size limit')
    fd = os.open(target, os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0) | getattr(os, 'O_BINARY', 0) | getattr(os, 'O_NONBLOCK', 0))
    try:
        opened = os.fstat(fd)
        _check(opened, directory=False)
        if not _same_open(before, opened):
            raise ValueError('Owned input changed')
        h, total = hashlib.sha256(), 0
        while True:
            chunk = os.read(fd, min(65536, budget + 1 - total))
            if not chunk:
                break
            total += len(chunk)
            if total > budget:
                raise ValueError('Owned input size limit')
            h.update(chunk)
        if _stamp(os.fstat(fd)) != _stamp(opened):
            raise ValueError('Owned input changed')
        _recheck(chain)
        return h.hexdigest()
    finally:
        os.close(fd)


def canonical_digest(value):
    h = hashlib.sha256()
    for chunk in json.JSONEncoder(sort_keys=True, ensure_ascii=False, separators=(',', ':')).iterencode(value):
        h.update(chunk.encode('utf8'))
    return h.hexdigest()


class RawIndex:
    """Trusted in-process read token; never deserialize this from a receipt."""
    __slots__ = ('path', 'cache', 'sha256', 'index')

    def __setattr__(self, name, value=None):
        raise TypeError('Raw index token is read-only')

    __delattr__ = __setattr__

    def __init__(self, path, cache):
        if hasattr(self, 'index'):
            raise TypeError('Raw index token is read-only')
        index, sha256 = _read_attested_code_index(path, cache)
        for name, value in (('path', Path(path)), ('cache', Path(cache)),
                            ('sha256', sha256), ('index', index)):
            object.__setattr__(self, name, value)

    def validate(self, path, cache):
        if (Path(path) != self.path or Path(cache) != self.cache
                or hash_owned(path, cache) != self.sha256):
            raise ValueError('Owned index changed')
        return self.index, self.sha256


def index_reference(path, cache, commit):
    if Path(path).name != 'index.json':
        raise ValueError('Fixed index required')
    return {'version': 1, 'kind': 'owned-raw-index', 'file': 'index.json',
            'sha256': hash_owned(path, cache), 'sourceCommit': commit}


def input_digest(inputs):
    """Portable model-input boundary only; other internal digests allow floats.

    Python must reject float lexemes before writing: JSON.parse cannot distinguish
    1.0 from 1. Never normalize them or change the existing digest algorithm.
    """
    from ai_bridge import digest

    def check(value):
        if value is None or type(value) in (str, bool):
            return
        if type(value) is int:
            if abs(value) <= 2 ** 53 - 1:
                return
        elif isinstance(value, dict):
            if all(type(key) is str for key in value):
                for item in value.values():
                    check(item)
                return
        elif isinstance(value, list):
            for item in value:
                check(item)
            return
        raise ValueError('Nonportable model input value')

    value = {key: item for key, item in inputs.items() if key != 'inputDigest'}
    check(value)
    return digest(value)


def read_input_index(inputs, *, directory, cache_root, source_commit):
    from ai_bridge import _json_chunks
    from _yuanwei_viewer.plugin_privacy import plugin_index
    if (not re.fullmatch(r'[0-9a-f]{40}', source_commit or '')
            or inputs.get('sourceCommit') != source_commit
            or inputs.get('inputDigest') != input_digest(inputs)):
        raise ValueError('Fixed input mismatch')
    ref = inputs.get('indexRef')
    if inputs.get('schemaVersion') == '0.2':
        if (not isinstance(ref, dict) or set(ref) != {'version', 'kind', 'file', 'sha256', 'sourceCommit'}
                or type(ref['version']) is not int or ref['version'] != 1
                or ref['kind'] != 'owned-raw-index' or ref['file'] != 'index.json'
                or ref['sourceCommit'] != source_commit or 'index' in inputs
                or not re.fullmatch(r'[0-9a-f]{64}', ref['sha256'] or '')):
            raise ValueError('Fixed index reference rejected')
        path = Path(directory) / 'index.json'
        raw = RawIndex(path, cache_root)
        if raw.sha256 != ref['sha256'] or raw.index.get('source', {}).get('commit') != source_commit:
            raise ValueError('Fixed index reference mismatch')
        return plugin_index(raw.index)
    # Only genuinely small old fixtures; no receipt-specified paths.
    if inputs.get('schemaVersion') != '0.1' or ref is not None or sum(map(len, _json_chunks(inputs))) > 1024 * 1024:
        raise ValueError('Legacy input rejected')
    index = plugin_index(read_owned_code_index(Path(directory) / 'index.json', cache_root))
    if inputs.get('index') != index or index.get('source', {}).get('commit') != source_commit:
        raise ValueError('Legacy input mismatch')
    return index


def index_summary(index, commit):
    if (not isinstance(commit, str) or not re.fullmatch(r'[0-9a-f]{40}', commit)
            or index.get('source', {}).get('commit') != commit
            or not isinstance(index.get('analyzer', {}).get('version'), str)
            or len(index['analyzer']['version']) > 256):
        raise ValueError('Host-pinned index required')
    counts = {}
    for row in index.get('diagnostics', []):
        code = row.get('code')
        if code in ('XML_SQL_NOT_PARSED', 'CONTROLLER_PARENT_UNRESOLVED'):
            counts[code] = counts.get(code, 0) + 1
    return {'version': 1, 'sourceCommit': commit, 'nodeCount': len(index['nodes']),
            'edgeCount': len(index['edges']), 'analyzerVersion': index['analyzer']['version'],
            'projectBoundaryWarnings': [{'code': code, 'count': count} for code, count in sorted(counts.items()) if 1 <= count <= 200000]}
