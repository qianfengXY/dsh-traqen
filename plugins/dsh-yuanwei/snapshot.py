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


def repository_context(project):
    project = Path(project).resolve(strict=True)
    result = subprocess.run(['git', *repository_options(project), '-C', str(project), 'rev-parse', '--show-toplevel'],
                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=git_environment(), check=True, timeout=30)
    root = Path(result.stdout.decode('utf8').rstrip('\r\n')).resolve(strict=True)
    relative = project.relative_to(root).as_posix()
    return root, '' if relative == '.' else relative + '/'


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
    process = subprocess.Popen([*command, 'archive', '--format=tar', commit, '--', *patterns],
                               stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=env)
    try:
        total = 0
        seen = set()
        with tarfile.open(fileobj=process.stdout, mode='r|') as archive:
            for count, member in enumerate(archive):
                parts = archive_parts(member.name, windows)
                if count > 200000 or member.size > 64 * 1024 * 1024:
                    raise ValueError('snapshot size limit')
                if not parts or '..' in parts or PurePosixPath(member.name).is_absolute():
                    raise ValueError('unsafe archive path')
                if not member.isfile() or '.git' in parts:
                    continue
                if not JAVA.search(member.name) or (project_prefix and not member.name.startswith(project_prefix)):
                    raise ValueError('non-project Java archive member')
                total += member.size
                if total > 1024 * 1024 * 1024:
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
        if process.wait(timeout=30):
            raise ValueError('archive failed')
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
        listing = names.stdout.read(16 * 1024 * 1024 + 1)
        if len(listing) > 16 * 1024 * 1024:
            raise ValueError('path listing limit')
        if names.wait(timeout=30):
            raise ValueError('path listing failed')
    finally:
        names.stdout.close()
        if names.poll() is None:
            names.kill()
        names.wait()
    kinds = set()
    for name in listing.decode('utf8', errors='strict').split('\0'):
        match = JAVA.search(name)
        if match and '.git' not in PurePosixPath(name).parts and (not project_prefix or name.startswith(project_prefix)):
            kinds.add(match.group(1))
    if not kinds:
        raise ValueError('no standard Java sources')
    location = subprocess.run([*source, 'rev-parse', '--path-format=absolute', '--git-path', 'objects'],
                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, check=True, timeout=30, env=env)
    objects = Path(location.stdout.decode('utf8').rstrip('\r\n')).resolve(strict=True)
    if not objects.is_dir() or any(os.path.lexists(objects / 'info' / name) for name in ('alternates', 'http-alternates')):
        raise ValueError('alternate object stores unsupported in plugin v1')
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
    for base, dirs, _files in os.walk(out, topdown=False):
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


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--repo', required=True)
    parser.add_argument('--commit', required=True)
    parser.add_argument('--out', required=True)
    args = parser.parse_args()
    try:
        snapshot(args.repo, args.commit, args.out)
    except Exception:
        raise SystemExit('快照导出失败；不支持外部对象库；未输出源码、配置或 Git 错误内容')
