#!/usr/bin/env python3
"""Stream committed Java from a trusted Git context; never run repository filters."""
import argparse
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import tarfile
import tempfile

JAVA = re.compile(r'(?:^|/)src/(main|test)/java/.+\.java$')
GIT_OPTIONS = ['-c', 'core.fsmonitor=false', '-c', 'core.hooksPath=' + os.devnull]
# Sized for repositories beyond ten million lines (hundreds of thousands of Java files).
MAX_MEMBERS = 2_000_000
MAX_TOTAL_BYTES = 16 * 1024 * 1024 * 1024
MAX_LISTING_BYTES = 1024 * 1024 * 1024


def repository_options(repo):
    # Explicit per-command trust of the actual Git root, never a global wildcard.
    selected = Path(repo).resolve()
    trusted = selected
    for parent in (selected, *selected.parents):
        marker = parent / '.git'
        if marker.is_symlink():
            raise ValueError('Git metadata links unsupported')
        if marker.exists():
            trusted = parent
            break
    return [*GIT_OPTIONS, '-c', 'safe.directory=' + trusted.as_posix()]


class RepositoryContextError(ValueError):
    """The selected directory cannot be proven inside the reported Git root."""


class ExternalObjectStoreError(ValueError):
    """Git alternates are explicitly unsupported, not a generic export failure."""


def repository_prefix(root, project):
    """Return actual directory-entry spelling, proven by filesystem identity.

    resolve() need not normalize case on APFS. Pure path comparisons (including
    WindowsPath's case-insensitive equality) cannot prove filesystem identity.
    Never casefold: distinct directories on case-sensitive volumes must stay so.
    """
    ancestor = next((parent for parent in (project, *project.parents)
                     if os.path.samefile(parent, root)), None)
    if ancestor is None:
        raise RepositoryContextError('project is outside Git root')
    current = root
    parts = []
    requested = ancestor
    for component in project.relative_to(ancestor).parts:
        requested = requested / component
        # Read actual entry names rather than trusting the user's path spelling.
        # Skip symlinks: resolve already selected a physical project directory.
        with os.scandir(current) as entries:
            actual = next((entry.name for entry in entries
                           if not entry.is_symlink() and entry.is_dir(follow_symlinks=False)
                           and os.path.samefile(current / entry.name, requested)), None)
        if actual is None:
            raise RepositoryContextError('project directory identity unavailable')
        parts.append(actual)
        current = current / actual
    if not os.path.samefile(current, project):
        raise RepositoryContextError('project directory identity changed')
    return '/'.join(parts) + '/' if parts else ''


def repository_context(project):
    project = Path(project).resolve(strict=True)
    result = subprocess.run(['git', *repository_options(project), '-C', str(project), 'rev-parse', '--show-toplevel'],
                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=git_environment(), check=True, timeout=30)
    root = Path(result.stdout.decode('utf8').rstrip('\r\n')).resolve(strict=True)
    return root, repository_prefix(root, project)


def git_environment():
    env = {key: value for key, value in os.environ.items() if not key.upper().startswith('GIT_')}
    env.update(GIT_CONFIG_NOSYSTEM='1', GIT_CONFIG_SYSTEM=os.devnull, GIT_CONFIG_GLOBAL=os.devnull,
               GIT_TERMINAL_PROMPT='0', GIT_NO_LAZY_FETCH='1', GIT_ALLOW_PROTOCOL='',
               GIT_NO_REPLACE_OBJECTS='1', GIT_OPTIONAL_LOCKS='0')
    return env


def archive_parts(name, windows=None):
    """Reject paths that could escape or alias the Java-only snapshot on Windows."""
    windows = os.name == 'nt' if windows is None else windows
    parts = PurePosixPath(name).parts
    if not parts or '..' in parts or PurePosixPath(name).is_absolute() or '\\' in name or ':' in name:
        raise ValueError('unsafe archive path')
    if windows:
        for part in parts:
            stem = part.split('.')[0].upper()
            if (part.endswith((' ', '.')) or re.search(r'[<>"|?*\x00-\x1f]', part)
                    or stem in {'CON', 'PRN', 'AUX', 'NUL'} or re.fullmatch(r'(?:COM|LPT)[1-9]', stem)):
                raise ValueError('unsupported Windows archive filename')
    return parts


def extract(command, env, commit, patterns, out, *, windows=None, project_prefix=''):
    windows = os.name == 'nt' if windows is None else windows
    if os.name == 'nt':
        from runtime.viewer.winpaths import io_path
        out = io_path(out)
    process = subprocess.Popen([*command, 'archive', '--format=tar', commit, '--', *patterns],
                               stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=env)
    try:
        total = 0
        seen = set()
        with tarfile.open(fileobj=process.stdout, mode='r|') as archive:
            for count, member in enumerate(archive):
                parts = archive_parts(member.name, windows)
                if count > MAX_MEMBERS or member.size > 64 * 1024 * 1024:
                    raise ValueError('snapshot size limit')
                if not parts or '..' in parts or PurePosixPath(member.name).is_absolute():
                    raise ValueError('unsafe archive path')
                if not member.isfile() or '.git' in parts:
                    continue
                if not JAVA.search(member.name) or (project_prefix and not member.name.startswith(project_prefix)):
                    raise ValueError('non-project Java archive member')
                total += member.size
                if total > MAX_TOTAL_BYTES:
                    raise ValueError('snapshot size limit')
                key = '/'.join(parts).casefold() if windows else '/'.join(parts)
                if key in seen:
                    raise ValueError('archive filename collision')
                seen.add(key)
                target = out.joinpath(*parts)
                target.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                with archive.extractfile(member) as source, target.open('xb') as dest:
                    shutil.copyfileobj(source, dest)
                target.chmod(0o444)
        code = process.wait(timeout=30)
        if code:
            raise subprocess.CalledProcessError(code, 'git archive')
    finally:
        process.stdout.close()
        if process.poll() is None:
            process.kill()
        process.wait()


def snapshot(repo, commit, out):
    if len(commit) != 40 or any(c not in '0123456789abcdef' for c in commit):
        raise ValueError('invalid commit')
    project = Path(repo).resolve(strict=True)
    repo, project_prefix = repository_context(project)
    env = git_environment()
    source = ['git', *repository_options(repo), '-C', str(repo)]
    # Read names only before export; metadata commands never invoke checkout filters.
    names = subprocess.Popen([*source, 'ls-tree', '-r', '--name-only', '-z', commit],
                             stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=env)
    try:
        # Stream NUL-separated names: only the two source-kind flags are kept, never the listing.
        kinds = set()
        pending = b''
        seen_bytes = 0
        selected_names = 0
        max_record = 64 * 1024

        def consider(raw):
            nonlocal selected_names
            if len(raw) > max_record:
                raise ValueError('path record limit')
            name = raw.decode('utf8', errors='strict')
            if name and (not project_prefix or name.startswith(project_prefix)):
                selected_names += 1
                if selected_names > MAX_MEMBERS:
                    raise ValueError('path member limit')
                match = JAVA.search(name)
                if match and '.git' not in PurePosixPath(name).parts:
                    kinds.add(match.group(1))

        while True:
            block = names.stdout.read(64 * 1024)
            if not block:
                break
            seen_bytes += len(block)
            if seen_bytes > MAX_LISTING_BYTES:
                raise ValueError('path listing limit')
            parts = (pending + block).split(b'\0')
            pending = parts.pop()
            if len(pending) > max_record:
                raise ValueError('path record limit')
            for raw in parts:
                consider(raw)
        if pending:
            raise ValueError('unterminated path record')
        code = names.wait(timeout=30)
        if code:
            raise subprocess.CalledProcessError(code, 'git ls-tree')
    finally:
        names.stdout.close()
        if names.poll() is None:
            names.kill()
        names.wait()
    if not kinds:
        raise ValueError('no standard Java sources')
    location = subprocess.run([*source, 'rev-parse', '--path-format=absolute', '--git-path', 'objects'],
                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, check=True, timeout=30, env=env)
    objects = Path(location.stdout.decode('utf8').rstrip('\r\n')).resolve(strict=True)
    if not objects.is_dir():
        raise RepositoryContextError('Git object directory unavailable')
    if any(os.path.lexists(objects / 'info' / name) for name in ('alternates', 'http-alternates')):
        raise ExternalObjectStoreError('alternate object stores unsupported in plugin v1')
    out = Path(out).resolve()
    out.mkdir(mode=0o700, parents=False, exist_ok=False)
    patterns = [f':(glob){project_prefix}**/src/{kind}/java/**/*.java' for kind in sorted(kinds)]
    # archive can execute filter.* from the source repo! Use a fresh, plugin-owned
    # bare context and borrow only its object store, never its config or attributes.
    with tempfile.TemporaryDirectory(prefix='.archive-git-', dir=out.parent) as temporary:
        trusted = Path(temporary).resolve(strict=True)
        if trusted.parent != out.parent.resolve() or not trusted.name.startswith('.archive-git-'):
            raise ValueError('unsafe temporary Git directory')
        command = ['git', *GIT_OPTIONS, '--git-dir', str(trusted)]
        subprocess.run([*command, 'init', '--bare', '--template=', '--object-format=sha1'],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True, timeout=30, env=env)
        (trusted / 'info').mkdir(exist_ok=True)
        (trusted / 'info' / 'attributes').write_text('* -filter -export-subst -export-ignore -ident -text -eol -working-tree-encoding\n')
        archive_env = {**env, 'GIT_OBJECT_DIRECTORY': str(objects), 'GIT_ALTERNATE_OBJECT_DIRECTORIES': ''}
        try:
            extract(command, archive_env, commit, patterns, out, project_prefix=project_prefix)
        finally:
            # Verify the exact plugin-owned target before TemporaryDirectory cleanup.
            if trusted.resolve(strict=True) != trusted or trusted.parent != out.parent.resolve():
                raise ValueError('temporary Git directory changed')
    tree = out
    if os.name == 'nt':
        from runtime.viewer.winpaths import io_path
        tree = io_path(out)
    for base, dirs, _files in os.walk(tree, topdown=False):
        for name in dirs:
            Path(base, name).chmod(0o555)
    out.chmod(0o555)
    # Host-owned provenance is outside the source snapshot and is never model
    # input. A workspace cache can be rebound to another root at the same commit.
    # Without this independent root proof, restoring old AI documents is unsafe.
    fd, temporary = tempfile.mkstemp(prefix='.snapshot-source-', dir=out.parent)
    try:
        with os.fdopen(fd, 'w', encoding='utf-8') as stream:
            proof = {'version': 1, 'root': str(project), 'commit': commit}
            if project_prefix:
                proof.update(gitRoot=str(repo), projectSubdir=project_prefix.rstrip('/'))
            json.dump(proof, stream)
        os.replace(temporary, out.parent / 'snapshot-source.json')
    finally:
        if os.path.lexists(temporary):
            os.unlink(temporary)


def failure_message(error):
    """Fixed classification only: never stringify paths, configuration or stderr."""
    if isinstance(error, ExternalObjectStoreError):
        reason = '不支持外部对象库'
    elif isinstance(error, RepositoryContextError):
        reason = 'Git 工程目录身份校验失败'
    elif isinstance(error, subprocess.TimeoutExpired):
        reason = 'Git 操作超时'
    elif isinstance(error, subprocess.CalledProcessError):
        reason = 'Git 操作失败'
    elif isinstance(error, OSError):
        reason = '文件系统访问失败'
    elif isinstance(error, UnicodeError):
        reason = 'Git 元数据编码无效'
    elif isinstance(error, tarfile.TarError):
        reason = 'Git 归档读取失败'
    elif isinstance(error, ValueError):
        reason = '快照输入或安全校验失败'
    else:
        reason = '内部处理失败'
    return '快照导出失败；' + reason + '；未输出源码、配置或 Git 错误内容'


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--repo', required=True)
    parser.add_argument('--commit', required=True)
    parser.add_argument('--out', required=True)
    args = parser.parse_args()
    try:
        snapshot(args.repo, args.commit, args.out)
    except Exception as error:
        raise SystemExit(failure_message(error)) from None
