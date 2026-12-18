"""Local code-graph JSON reader; stdlib only, no source/configuration execution.

The caller supplies an already authorized private cache (including Windows DACL
policy). This module checks containment, links and file identity, not provenance.
Only aliases ABOVE the cache boundary (such as macOS /var) are resolved. Writers
must be serialized by the caller: identity checks detect ordinary races, not a
hostile filesystem that can swap directories out and back between checks.

The fixed 256 MiB limit bounds input bytes, NOT RSS. UTF-8 is decoded in chunks;
JSON parsing still materializes a complete string and object graph. No complete
raw-byte copy is retained alongside that string and the parsed graph.
"""
from __future__ import annotations

import codecs
import io
import hashlib
from copy import deepcopy
import json
import os
from pathlib import Path, PosixPath, WindowsPath
import stat

CODE_INDEX_BUDGET = 256 * 1024 * 1024
_READ_CHUNK = 64 * 1024


class CodeIndexError(ValueError):
    """Non-value-bearing rejection of an unsafe or invalid local code index."""


class CodeIndexIdentityError(CodeIndexError):
    """A path or descriptor changed during index access."""


class CodeIndexLimitError(CodeIndexError):
    """The input exceeds the fixed code-index byte budget."""


def _reject():
    raise CodeIndexError('Code index rejected')


def _limit():
    raise CodeIndexLimitError('Code index size limit exceeded')


def _path(value):
    # Never call arbitrary __fspath__, properties or other caller-defined getters.
    if type(value) not in (str, PosixPath, WindowsPath):
        _reject()
    path = Path(value)
    if '..' in path.parts:
        _reject()
    return Path(os.path.abspath(path))


def _linked(info):
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, 'st_file_attributes', 0) & 0x400)


_WINDOWS = os.name == 'nt'


def _same_open(before, opened):
    # Windows path and handle APIs can report different meanings of ctime.
    # Only cross this boundary once; retain BOTH full stamps for rechecks.
    return _stamp(before, opening=True) == _stamp(opened, opening=True)


def _stamp(info, *, opening=False):
    return (info.st_dev, info.st_ino, info.st_mode, info.st_nlink,
            info.st_size, info.st_mtime_ns, None if opening and _WINDOWS else info.st_ctime_ns,
            getattr(info, 'st_uid', None),
            getattr(info, 'st_file_attributes', 0))


def _directory_stamp(info):
    # Other workers may add/remove siblings while this immutable index is read.
    # Directory size/timestamps/link count describe contents, not its identity.
    return (info.st_dev, info.st_ino, info.st_mode,
            getattr(info, 'st_uid', None),
            getattr(info, 'st_file_attributes', 0))


def _check(info, *, directory):
    if _linked(info):
        _reject()
    if directory:
        if not stat.S_ISDIR(info.st_mode):
            _reject()
    elif not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
        _reject()
    if hasattr(os, 'getuid') and info.st_uid != os.getuid():
        _reject()


def _owned(path, cache):
    raw = _path(cache)
    boundary_info = raw.lstat()
    _check(boundary_info, directory=True)
    # Do not resolve the candidate: that would erase evidence of in-cache links.
    boundary = raw.resolve(strict=True)
    if _directory_stamp(boundary.lstat()) != _directory_stamp(boundary_info):
        _reject()
    candidate = _path(path)
    try:
        relative = candidate.relative_to(raw)
    except ValueError:
        relative = candidate.relative_to(boundary)
    if not relative.parts:
        _reject()
    chain = [(raw, _directory_stamp(boundary_info), True),
             (boundary, _directory_stamp(boundary_info), True)]
    current = boundary
    if os.name == 'nt' and len(str(boundary / relative).encode('utf-16-le')) >= 496:
        from runtime.viewer.winpaths import io_path
        current = io_path(boundary)
    for position, part in enumerate(relative.parts):
        current = current / part
        info = current.lstat()
        directory = position < len(relative.parts) - 1
        _check(info, directory=directory)
        stamp = _directory_stamp(info) if directory else _stamp(info)
        chain.append((current, stamp, directory))
    return current, info, chain


def _recheck(chain):
    for path, identity, directory in chain:
        info = path.lstat()
        stamp = _directory_stamp(info) if directory else _stamp(info)
        if stamp != identity:
            raise CodeIndexIdentityError('Code index rejected') from None


def _text(path, cache, budget, *, raw_hash=None):
    target, before, chain = _owned(path, cache)
    if before.st_size > budget:
        _limit()  # No open/read/allocation proportional to the oversized file.
    flags = (os.O_RDONLY | getattr(os, 'O_NOFOLLOW', 0) |
             getattr(os, 'O_BINARY', 0) | getattr(os, 'O_NONBLOCK', 0))
    fd = os.open(target, flags)
    try:
        opened = os.fstat(fd)
        _check(opened, directory=False)
        if not _same_open(before, opened):
            raise CodeIndexIdentityError('Code index rejected') from None
        _recheck(chain)
        decoder = codecs.getincrementaldecoder('utf-8')('strict')
        total = 0
        with io.StringIO() as text:
            while True:
                chunk = os.read(fd, min(_READ_CHUNK, budget + 1 - total))
                if not chunk:
                    break
                total += len(chunk)
                if total > budget:
                    _limit()
                if raw_hash is not None:
                    raw_hash.update(chunk)
                text.write(decoder.decode(chunk, final=False))
            text.write(decoder.decode(b'', final=True))
            if _stamp(os.fstat(fd)) != _stamp(opened):
                raise CodeIndexIdentityError('Code index rejected') from None
            _recheck(chain)
            return text.getvalue()
    finally:
        os.close(fd)


def _immutable(*_args, **_kwargs):
    raise TypeError('Attested code index is read-only')


class _ReadOnlyDict(dict):
    __slots__ = ()
    __setitem__ = __delitem__ = clear = pop = popitem = setdefault = update = __ior__ = _immutable
    __init__ = _immutable

    def __deepcopy__(self, memo):
        result = {}
        memo[id(self)] = result
        result.update((key, deepcopy(value, memo)) for key, value in self.items())
        return result


class _ReadOnlyList(list):
    __slots__ = ()
    __setitem__ = __delitem__ = append = extend = insert = pop = remove = clear = reverse = sort = __iadd__ = __imul__ = _immutable
    __init__ = _immutable

    def __deepcopy__(self, memo):
        result = []
        memo[id(self)] = result
        result.extend(deepcopy(value, memo) for value in self)
        return result


def _freeze_arrays(value):
    # Object hooks have already frozen child dicts. Only unfinished list
    # containers need shallow reference conversion, never a clone of the graph.
    # A root array temporarily needs one additional array of child references.
    if type(value) is list:
        result = list.__new__(_ReadOnlyList)
        list.extend(result, (_freeze_arrays(child) for child in value))
        return result
    return value


def _attested_decode(text):
    # Private in-process graph, not a security boundary against deliberate calls
    # to dict.__setitem__/list.append or object.__setattr__. Ordinary mutations
    # are blocked at every depth; deepcopy yields mutable privacy data.
    # Keep the C JSON scanner: freezing objects bottom-up avoids reparsing or
    # recursively copying a completed graph, including its large child dicts.
    def pairs(items):
        result = dict.__new__(_ReadOnlyDict)
        for key, value in items:
            if key in result:
                _reject()
            dict.__setitem__(result, key, _freeze_arrays(value))
        return result

    decoder = json.JSONDecoder(object_pairs_hook=pairs, parse_constant=lambda _: _reject())
    return _freeze_arrays(decoder.decode(text))


def _read_attested_code_index(path, cache):
    """Internal single-read raw SHA + immutable parse; public reader unchanged."""
    try:
        raw_hash = hashlib.sha256()
        text = _text(path, cache, CODE_INDEX_BUDGET, raw_hash=raw_hash)
        return _attested_decode(text), raw_hash.hexdigest()
    except CodeIndexIdentityError:
        raise
    except CodeIndexLimitError:
        raise CodeIndexLimitError('Code index size limit exceeded') from None
    except (OSError, ValueError, TypeError, RecursionError, OverflowError):
        raise CodeIndexError('Code index rejected') from None


def _read_owned_code_index(path, cache, budget):
    """Internal small-budget test seam; not a public caller configuration."""
    try:
        if type(budget) is not int or budget < 0:
            _reject()
        text = _text(path, cache, budget)
        # No object hooks, custom constructors, imports or evaluation of payloads.
        def pairs(items):
            result = {}
            for key, value in items:
                if key in result:
                    _reject()
                result[key] = value
            return result
        return json.loads(text, object_pairs_hook=pairs, parse_constant=lambda _value: _reject())
    except CodeIndexIdentityError:
        raise
    except CodeIndexLimitError:
        raise CodeIndexLimitError('Code index size limit exceeded') from None
    except (OSError, ValueError, TypeError, RecursionError, OverflowError):
        raise CodeIndexError('Code index rejected') from None


def read_owned_code_index(path, cache):
    """Read authorized cache JSON with a fixed 256 MiB input-byte ceiling.

    This is exclusively for local code graphs. Other JSON readers retain their
    existing budgets. No public budget override or environment setting exists.
    """
    return _read_owned_code_index(path, cache, CODE_INDEX_BUDGET)
