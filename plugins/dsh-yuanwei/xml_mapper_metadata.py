#!/usr/bin/env python3
"""Read bounded Mapper *metadata* from committed blobs, never export XML or SQL.

Public API: collect_metadata(repo, commit, *, limits=None) returns the v1 dict;
write_metadata(repo, commit, out, *, limits=None) exclusively creates its output.
POSIX permissions are 0600. On Windows, chmod is not a DACL guarantee: the caller
must supply an ACL-protected parent and independently secure/verify the new file.
Only ASCII Java namespace/statement identifiers and UTF-8/ASCII XML are supported.
Non-mapper XML stops at its first element. No DTD, entity, filter, generator,
checkout, working-tree source file, or repository program is ever evaluated.
"""
import argparse
from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys
import threading
from xml.parsers import expat

from snapshot import JAVA, git_environment, repository_context, repository_options


_REASONS = frozenset({
    'invalid_arguments', 'invalid_commit', 'invalid_repository', 'unsafe_path',
    'unsupported_object_store', 'unsupported_blob', 'git_failure', 'limit_exceeded',
    'invalid_xml', 'invalid_mapper', 'entity_forbidden', 'unsupported_doctype',
    'unsupported_encoding', 'unsafe_output', 'output_exists', 'output_failure',
    'internal_failure',
})
_IDENTIFIER = re.compile(r'[A-Za-z_$][A-Za-z0-9_$]*\Z')
_NAMESPACE = re.compile(r'[A-Za-z_$][A-Za-z0-9_$]*(?:\.[A-Za-z_$][A-Za-z0-9_$]*)*\Z')
_HEX40 = re.compile(r'[0-9a-f]{40}\Z')
_KINDS = frozenset({'select', 'insert', 'update', 'delete'})
_DOCTYPE_PUBLIC = '-//mybatis.org//DTD Mapper 3.0//EN'
_DOCTYPE_SYSTEM = frozenset({
    'http://mybatis.org/dtd/mybatis-3-mapper.dtd',
    'https://mybatis.org/dtd/mybatis-3-mapper.dtd',
})


class MetadataError(ValueError):
    """A safe, fixed category; never includes source data, a path, or Git stderr."""

    def __init__(self, reason):
        self.reason = reason if reason in _REASONS else 'internal_failure'
        super().__init__(self.reason)


@dataclass(frozen=True)
class Limits:
    max_tree_bytes: int = 16 * 1024 * 1024
    max_tree_entries: int = 200000
    max_path_bytes: int = 4096
    max_java_files: int = 100000
    max_java_blob_bytes: int = 64 * 1024 * 1024
    max_total_java_bytes: int = 1024 * 1024 * 1024
    max_xml_files: int = 20000
    max_xml_bytes: int = 2 * 1024 * 1024
    max_total_xml_bytes: int = 64 * 1024 * 1024
    max_mapper_files: int = 10000
    max_depth: int = 64
    max_elements: int = 100000
    max_statements_per_mapper: int = 20000
    max_statements: int = 100000
    max_namespace_chars: int = 512
    max_identifier_chars: int = 256
    max_database_id_chars: int = 256
    max_output_bytes: int = 2 * 1024 * 1024
    git_timeout_seconds: int = 30


def _limits(value):
    defaults = Limits()
    value = defaults if value is None else value
    # Test/API callers may tighten limits, never lift the protocol's hard caps.
    if type(value) is not Limits or any(
        not isinstance(item, int) or isinstance(item, bool) or item <= 0 or item > getattr(defaults, name)
        for name, item in vars(value).items()
    ):
        raise MetadataError('invalid_arguments')
    return value


def _no_symlinks(path, reason):
    # Check lexical components before resolve: resolving first would hide links.
    candidate = Path(path)
    if not candidate.is_absolute():
        candidate = Path.cwd() / candidate
    current = Path(candidate.anchor)
    for component in candidate.parts[1:]:
        current /= component
        if current.is_symlink():
            raise MetadataError(reason)
    return candidate


def _inside(path, directory):
    try:
        path.relative_to(directory)
        return True
    except ValueError:
        return False


def _git_bytes(source, env, arguments, limit, timeout):
    process = None
    timer = None
    try:
        process = subprocess.Popen([*source, *arguments], stdin=subprocess.DEVNULL,
                                   stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=env)
        timer = threading.Timer(timeout, process.kill)
        timer.daemon = True
        timer.start()
        data = process.stdout.read(limit + 1)
        if len(data) > limit:
            raise MetadataError('limit_exceeded')
        if process.wait(timeout=timeout):
            raise MetadataError('git_failure')
        return data
    except MetadataError:
        raise
    except Exception:
        raise MetadataError('git_failure') from None
    finally:
        if timer is not None:
            timer.cancel()
        if process is not None:
            if process.poll() is None:
                process.kill()
            process.wait()
            process.stdout.close()


class _Blobs:
    """One raw cat-file process: no --filters, --textconv, archive, or checkout."""

    def __init__(self, source, env, timeout):
        self.process = subprocess.Popen([*source, 'cat-file', '--batch'],
                                        stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                        stderr=subprocess.DEVNULL, env=env)
        self.timeout = timeout

    def read(self, oid, maximum):
        process = self.process
        timer = threading.Timer(self.timeout, process.kill)
        timer.daemon = True
        timer.start()
        try:
            process.stdin.write(oid.encode('ascii') + b'\n')
            process.stdin.flush()
            header = process.stdout.readline(160)
            pieces = header.rstrip(b'\n').split(b' ')
            if len(pieces) != 3 or pieces[0] != oid.encode('ascii') or pieces[1] != b'blob':
                raise MetadataError('git_failure')
            if not pieces[2].isdigit() or len(pieces[2]) > 12:
                raise MetadataError('git_failure')
            size = int(pieces[2])
            if size > maximum:
                raise MetadataError('limit_exceeded')
            data = process.stdout.read(size)
            if len(data) != size or process.stdout.read(1) != b'\n':
                raise MetadataError('git_failure')
            return data
        except MetadataError:
            raise
        except Exception:
            raise MetadataError('git_failure') from None
        finally:
            timer.cancel()

    def close(self):
        process = self.process
        # A failed/timed-out read must retain its original fixed error category.
        try:
            process.stdin.close()
        except OSError:
            pass
        if process.poll() is None:
            process.kill()
        process.wait()
        process.stdout.close()


class _NonMapper(Exception):
    pass


def mapper_metadata(blob, *, limits=None):
    """Return namespace/statements only, or None for a non-mapper root.

    Character data (including SQL and decoded standard XML escapes) is discarded
    immediately. Custom/internal/parameter/external entities are never expanded.
    Errors are fixed MetadataError categories; no parser messages are exposed.
    """
    limits = _limits(limits)
    if not isinstance(blob, bytes):
        raise MetadataError('invalid_arguments')
    if len(blob) > limits.max_xml_bytes:
        raise MetadataError('limit_exceeded')
    # Expat auto-detects UTF-16/32 even without an encoding declaration. Those
    # formats are explicitly unsupported rather than bypassing byte boundaries.
    if b'\x00' in blob[:4] or blob.startswith((b'\xff\xfe', b'\xfe\xff')):
        raise MetadataError('unsupported_encoding')
    parser = expat.ParserCreate()
    parser.buffer_text = False
    parser.SetParamEntityParsing(expat.XML_PARAM_ENTITY_PARSING_NEVER)
    depth = 0
    elements = 0
    namespace = None
    statements = []
    # databaseId is only an ephemeral duplicate key, never exported metadata.
    statement_keys = set()
    doctype_ok = True

    def xml_declaration(_version, encoding, _standalone):
        if encoding and encoding.lower().replace('-', '') not in {'utf8', 'ascii', 'usascii'}:
            raise MetadataError('unsupported_encoding')

    def doctype(name, system, public, internal):
        nonlocal doctype_ok
        doctype_ok = (name == 'mapper' and not internal and system in _DOCTYPE_SYSTEM
                      and public in {None, _DOCTYPE_PUBLIC})

    def entity(*_arguments):
        raise MetadataError('entity_forbidden')

    def start(name, attributes):
        nonlocal depth, elements, namespace
        depth += 1
        elements += 1
        if depth == 1:
            if name != 'mapper':
                if name.rsplit(':', 1)[-1] == 'mapper':
                    raise MetadataError('invalid_mapper')
                raise _NonMapper()
            if not doctype_ok:
                raise MetadataError('unsupported_doctype')
            if 'xmlns' in attributes or any(key.startswith('xmlns:') for key in attributes):
                raise MetadataError('invalid_mapper')
            namespace = attributes.get('namespace', '')
            if len(namespace) > limits.max_namespace_chars or not _NAMESPACE.fullmatch(namespace):
                raise MetadataError('invalid_mapper')
        if depth > limits.max_depth or elements > limits.max_elements:
            raise MetadataError('limit_exceeded')
        if depth == 2 and name in _KINDS:
            identifier = attributes.get('id', '')
            database_id = attributes.get('databaseId')
            if database_id is not None and len(database_id) > limits.max_database_id_chars:
                raise MetadataError('limit_exceeded')
            key = (identifier, database_id)
            if (len(identifier) > limits.max_identifier_chars
                    or not _IDENTIFIER.fullmatch(identifier) or key in statement_keys):
                raise MetadataError('invalid_mapper')
            if len(statements) >= limits.max_statements_per_mapper:
                raise MetadataError('limit_exceeded')
            statement_keys.add(key)
            # Count every legal tag, including distinct databaseId variants. The
            # exact databaseId comparison value is deliberately omitted here.
            statements.append({'id': identifier, 'kind': name})

    def end(_name):
        nonlocal depth
        depth -= 1

    parser.XmlDeclHandler = xml_declaration
    parser.StartDoctypeDeclHandler = doctype
    parser.EntityDeclHandler = entity
    parser.UnparsedEntityDeclHandler = entity
    parser.ExternalEntityRefHandler = entity
    parser.SkippedEntityHandler = entity
    parser.StartElementHandler = start
    parser.EndElementHandler = end
    parser.CharacterDataHandler = lambda _text: None
    try:
        parser.Parse(blob, True)
    except _NonMapper:
        return None
    except MetadataError:
        raise
    except (expat.ExpatError, UnicodeError, ValueError):
        raise MetadataError('invalid_xml') from None
    if namespace is None:
        raise MetadataError('invalid_xml')
    return {'namespace': namespace, 'statements': sorted(statements, key=lambda item: (item['id'], item['kind']))}


def _context(repo, commit, limits):
    if not isinstance(commit, str) or not _HEX40.fullmatch(commit):
        raise MetadataError('invalid_commit')
    try:
        project = _no_symlinks(repo, 'unsafe_path').resolve(strict=True)
        if not project.is_dir():
            raise MetadataError('invalid_repository')
        root, prefix = repository_context(project)
        _no_symlinks(root, 'unsafe_path')
        env = git_environment()
        source = ['git', *repository_options(root), '-C', str(root)]
    except MetadataError:
        raise
    except Exception:
        raise MetadataError('invalid_repository') from None
    raw_objects = _git_bytes(source, env, ['rev-parse', '--path-format=absolute', '--git-path', 'objects'],
                             16 * 1024, limits.git_timeout_seconds)
    try:
        objects = _no_symlinks(Path(raw_objects.decode('utf8').rstrip('\r\n')),
                               'unsupported_object_store').resolve(strict=True)
        if (not objects.is_dir() or (objects / 'info').is_symlink() or (objects / 'pack').is_symlink()
                or any(os.path.lexists(objects / 'info' / name) for name in ('alternates', 'http-alternates'))):
            raise MetadataError('unsupported_object_store')
    except MetadataError:
        raise
    except Exception:
        raise MetadataError('unsupported_object_store') from None
    if _git_bytes(source, env, ['rev-parse', '--show-object-format'], 32,
                  limits.git_timeout_seconds) != b'sha1\n':
        raise MetadataError('unsupported_object_store')
    if _git_bytes(source, env, ['cat-file', '-t', commit], 32, limits.git_timeout_seconds) != b'commit\n':
        raise MetadataError('invalid_commit')
    return root, prefix, source, env, objects.parent


def _selected_entries(source, env, commit, prefix, limits):
    listing = _git_bytes(source, env, ['ls-tree', '-r', '--full-tree', '-z', '--long', '--abbrev=40', commit],
                         limits.max_tree_bytes, limits.git_timeout_seconds)
    entries = []
    records = listing.split(b'\0')
    if len(records) - 1 > limits.max_tree_entries or records[-1] != b'':
        raise MetadataError('limit_exceeded')
    for record in records[:-1]:
        try:
            header, raw_path = record.split(b'\t', 1)
            mode, kind, oid, raw_size = header.split()
            path = raw_path.decode('utf8', errors='strict')
        except (ValueError, UnicodeError):
            raise MetadataError('unsafe_path') from None
        if prefix and not path.startswith(prefix):
            continue
        is_java = JAVA.search(path) is not None
        is_xml = path.lower().endswith('.xml')
        if not is_java and not is_xml:
            continue
        parts = PurePosixPath(path).parts
        if (len(raw_path) > limits.max_path_bytes or not parts or path != '/'.join(parts)
                or any(part in {'.', '..', '.git'} for part in parts)
                or PurePosixPath(path).is_absolute() or '\\' in path or ':' in path
                or any(ord(char) < 32 or ord(char) == 127 for char in path)):
            raise MetadataError('unsafe_path')
        if kind != b'blob' or mode not in {b'100644', b'100755'}:
            if is_xml:
                raise MetadataError('unsupported_blob')
            continue  # Java snapshot.extract also skips non-regular committed files.
        if not re.fullmatch(b'[0-9a-f]{40}', oid) or not raw_size.isdigit():
            raise MetadataError('git_failure')
        entries.append((path, oid.decode('ascii'), int(raw_size), is_java))
    # UTF-8 unsigned byte order is also the Java consumer's explicit comparator.
    return sorted(entries, key=lambda entry: entry[0].encode('utf8'))


def _encode(metadata, limits):
    data = json.dumps(metadata, ensure_ascii=True, separators=(',', ':'), allow_nan=False).encode('ascii') + b'\n'
    if len(data) > limits.max_output_bytes:
        raise MetadataError('limit_exceeded')
    return data


def _collect(root, prefix, source, env, commit, limits):
    entries = _selected_entries(source, env, commit, prefix, limits)
    java_entries = [entry for entry in entries if entry[3]]
    xml_entries = [entry for entry in entries if not entry[3]]
    if len(java_entries) > limits.max_java_files or len(xml_entries) > limits.max_xml_files:
        raise MetadataError('limit_exceeded')
    if (sum(entry[2] for entry in java_entries) > limits.max_total_java_bytes
            or sum(entry[2] for entry in xml_entries) > limits.max_total_xml_bytes):
        raise MetadataError('limit_exceeded')
    manifest = hashlib.sha256()
    mappers = []
    statement_count = 0
    reader = None
    try:
        reader = _Blobs(source, env, limits.git_timeout_seconds)
        for path, oid, size, is_java in entries:
            maximum = limits.max_java_blob_bytes if is_java else limits.max_xml_bytes
            if size > maximum:
                raise MetadataError('limit_exceeded')
            blob = reader.read(oid, maximum)
            if len(blob) != size:
                raise MetadataError('git_failure')
            digest = hashlib.sha256(blob).hexdigest()
            if is_java:
                manifest.update(path.encode('utf8') + b'\0' + digest.encode('ascii') + b'\n')
            else:
                mapper = mapper_metadata(blob, limits=limits)
                if mapper is not None:
                    if len(mappers) >= limits.max_mapper_files:
                        raise MetadataError('limit_exceeded')
                    statement_count += len(mapper['statements'])
                    if statement_count > limits.max_statements:
                        raise MetadataError('limit_exceeded')
                    mappers.append({'file': path, 'sha256': digest, **mapper})
            del blob
    except MetadataError:
        raise
    except Exception:
        raise MetadataError('git_failure') from None
    finally:
        if reader is not None:
            reader.close()
    metadata = {'version': 1, 'sourceCommit': commit, 'javaManifestSha256': manifest.hexdigest(),
                'mapperFileCount': len(mappers), 'statementCount': statement_count, 'mappers': mappers}
    _encode(metadata, limits)
    return metadata


def collect_metadata(repo, commit, *, limits=None):
    """Read only the selected project prefix at the exact lowercase 40-hex commit."""
    limits = _limits(limits)
    root, prefix, source, env, _git_directory = _context(repo, commit, limits)
    return _collect(root, prefix, source, env, commit, limits)


def _output_path(out, root, git_directory):
    try:
        path = _no_symlinks(out, 'unsafe_output')
        parent = path.parent.resolve(strict=True)
        path = parent / path.name
        if (_inside(path, root) or _inside(path, git_directory)
                or not parent.is_dir() or path.name in {'', '.', '..'}):
            raise MetadataError('unsafe_output')
        if os.path.lexists(path):
            raise MetadataError('output_exists')
        return path
    except MetadataError:
        raise
    except Exception:
        raise MetadataError('unsafe_output') from None


def _private_mode(fd, target):
    fchmod = getattr(os, 'fchmod', None)
    if callable(fchmod):
        fchmod(fd, 0o600)
        return
    # Windows has no fchmod. Keep exclusive creation and all path guards, and
    # verify that the path still names our just-created descriptor before/after
    # chmod. This mode request is NOT an ACL: Windows callers must separately
    # enforce a protected parent, private DACL and no hardlinks before consuming.
    opened = os.fstat(fd)
    expected = (opened.st_dev, opened.st_ino)
    _no_symlinks(target, 'unsafe_output')
    current = os.stat(target, follow_symlinks=False)
    if (current.st_dev, current.st_ino) != expected:
        raise MetadataError('unsafe_output')
    if os.chmod in os.supports_follow_symlinks:
        os.chmod(target, 0o600, follow_symlinks=False)
    else:
        os.chmod(target, 0o600)
    _no_symlinks(target, 'unsafe_output')
    current = os.stat(target, follow_symlinks=False)
    if (current.st_dev, current.st_ino) != expected:
        raise MetadataError('unsafe_output')


def write_metadata(repo, commit, out, *, limits=None):
    """Create exclusive JSON outside the source tree; Windows ACLs are caller-owned."""
    limits = _limits(limits)
    root, prefix, source, env, git_directory = _context(repo, commit, limits)
    target = _output_path(out, root, git_directory)
    metadata = _collect(root, prefix, source, env, commit, limits)
    payload = _encode(metadata, limits)
    # Recheck after parsing, before opening. O_EXCL also rejects dangling links.
    target = _output_path(target, root, git_directory)
    fd = None
    try:
        flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL | getattr(os, 'O_NOFOLLOW', 0)
        fd = os.open(target, flags, 0o600)
        _private_mode(fd, target)
        with os.fdopen(fd, 'wb') as stream:
            fd = None
            stream.write(payload)
        return metadata
    except FileExistsError:
        raise MetadataError('output_exists') from None
    except MetadataError:
        raise
    except Exception:
        raise MetadataError('output_failure') from None
    finally:
        if fd is not None:
            os.close(fd)


class _Parser(argparse.ArgumentParser):
    def error(self, _message):
        raise MetadataError('invalid_arguments')


def main(argv=None):
    parser = _Parser(description='Export committed Mapper identifiers/counts only; never XML or SQL.')
    parser.add_argument('--repo', required=True)
    parser.add_argument('--commit', required=True)
    parser.add_argument('--out', required=True)
    try:
        args = parser.parse_args(argv)
        write_metadata(args.repo, args.commit, args.out)
        return 0
    except MetadataError as error:
        print('xml-metadata: ' + error.reason, file=sys.stderr)
        return 1
    except Exception:
        print('xml-metadata: internal_failure', file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
