#!/usr/bin/env python3
"""Create a portable prebuilt plugin archive without install scripts or network."""
import hashlib
import os
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tarfile
import tempfile
import stat

EXCLUDED = {'test', 'tests', '__pycache__', 'sandbox', '.git', 'results', 'node_modules', 'dist'}

def stage_package(package, stage, manifest):
    """Copy only declared package inputs; never race against Python bytecode caches."""
    for name in ['package.json', *manifest['files']]:
        relative = Path(name)
        assert not relative.is_absolute() and '..' not in relative.parts
        source = package / relative
        assert not source.is_symlink()
        if not source.exists():
            continue
        assert source.resolve().is_relative_to(package.resolve())
        paths = source.rglob('*') if source.is_dir() else [source]
        for path in paths:
            assert not path.is_symlink()
            rel = path.relative_to(package)
            if any(part in EXCLUDED for part in rel.parts) or path.suffix in {'.pyc', '.pyo'} or path.name == '.DS_Store':
                continue
            if path.is_file():
                target = stage / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(path, target)

ROOT = Path(__file__).resolve().parents[1]

def main():
    package = ROOT / 'plugins' / 'dsh-yuanwei'
    for readme in (ROOT / 'README.md', package / 'README.md'):
        subprocess.run([sys.executable, '-B', 'bin/render-release-readme.py',
                        '--check', str(readme)], check=True, cwd=ROOT)
    manifest = json.loads((package / 'package.json').read_text())
    runtime = package / 'runtime'
    built = json.loads((runtime / 'manifest.json').read_text())
    assert hashlib.sha256((runtime / 'traqen-java.jar').read_bytes()).hexdigest() == built['jarSha256']
    for name in ['LICENSE', 'README.md', 'THIRD_PARTY_NOTICES.md', 'third_party_licenses/Apache-2.0.txt', 'runtime/viewer/plugin.py']:
        assert (package / name).is_file(), 'Run npm run build first'
    dist = ROOT / 'dist'
    dist.mkdir(exist_ok=True)
    npm = shutil.which('npm')
    if not npm:
        raise SystemExit('npm is required on PATH')
    work = ROOT / '.toolchain'
    work.mkdir(exist_ok=True)
    assert not work.is_symlink() and work.resolve().parent == ROOT
    with tempfile.TemporaryDirectory(prefix='pack-', dir=work) as directory:
        stage = Path(directory).resolve()
        assert stage.parent == work.resolve() and stage.name.startswith('pack-')
        stage_package(package, stage, manifest)
        result = subprocess.run([npm, 'pack', str(stage), '--ignore-scripts', '--json', '--pack-destination', str(dist)], cwd=ROOT, check=True, capture_output=True, text=True)
    data = json.loads(result.stdout)[0]
    source = (dist / data['filename']).resolve()
    target = (dist / ('dsh-traqen-' + manifest['version'] + '.tgz')).resolve()
    assert source.parent == dist.resolve() and target.parent == dist.resolve()
    assert source.name == 'dsh-yuanwei-' + manifest['version'] + '.tgz'
    if source != target:
        source.replace(target)
    with tarfile.open(target, 'r:gz') as archive:
        names = archive.getnames()
        assert all(not n.startswith('/') and '..' not in Path(n).parts for n in names)
        assert all(not any(p in {'test', 'tests', '__pycache__', 'sandbox', '.git', 'results'} for p in Path(n).parts) for n in names)
        # Validate exactly one bounded regular archive README, never tar.extract.
        readmes = [m for m in archive.getmembers() if m.name == 'package/README.md']
        if not (len(readmes) == 1 and readmes[0].isreg() and not readmes[0].issparse() and 0 < readmes[0].size <= 64 * 1024):
            raise ValueError('Packed README must be one bounded regular file')
        with archive.extractfile(readmes[0]) as readme_stream:
            readme_bytes = readme_stream.read(64 * 1024 + 1)
        if len(readme_bytes) != readmes[0].size:
            raise ValueError('Packed README length differs')
        if len([m for m in archive.getmembers() if m.name.rstrip('/').casefold() == 'package/readme.md']) != 1:
            raise ValueError('Packed README alias/duplicate')
        check_root = ROOT / '.toolchain'
        if not (check_root.resolve() == check_root and check_root.is_dir() and not check_root.is_symlink()):
            raise ValueError('Packed README check root is not canonical')
        with tempfile.TemporaryDirectory(prefix='t87-pack-readme-', dir=check_root) as unique_dir:
            own_dir = Path(unique_dir)
            if own_dir.resolve() != own_dir or own_dir.parent != check_root or own_dir.is_symlink():
                raise ValueError('Packed README temporary directory is not canonical')
            check_readme = own_dir / 'README.md'
            if check_readme.resolve().parent != own_dir or check_readme.is_symlink():
                raise ValueError('Packed README check path is linked')
            fd = os.open(check_readme, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            with os.fdopen(fd, 'wb') as readme_file:
                readme_file.write(readme_bytes)
            if not stat.S_ISREG(check_readme.lstat().st_mode) or check_readme.read_bytes() != readme_bytes:
                raise ValueError('Packed README exclusive file differs')
            subprocess.run([sys.executable, '-B', 'bin/render-release-readme.py',
                            '--check', str(check_readme)], check=True, cwd=ROOT)
        for suffix in ['runtime/traqen-java.jar', 'LICENSE', 'THIRD_PARTY_NOTICES.md']:
            assert 'package/' + suffix in names
    digest = hashlib.sha256(target.read_bytes()).hexdigest()
    (dist / (target.name + '.sha256')).write_text(digest + '  ' + target.name + '\n')
    print(json.dumps({'archive': target.name, 'sha256': digest, 'files': len(names), 'bytes': target.stat().st_size}, indent=2))

if __name__ == '__main__':
    main()
