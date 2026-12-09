#!/usr/bin/env python3
"""Build only this plugin's own analyzer and prepared runtime."""
import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]

def main():
    subprocess.run([sys.executable, '-B', 'bin/render-release-readme.py',
                    '--check', 'README.md'], check=True, cwd=ROOT)
    java_home = os.environ.get('JAVA_HOME')
    java = str(Path(java_home.strip('"')) / 'bin' / ('java.exe' if os.name == 'nt' else 'java')) if java_home else 'java'
    subprocess.run([java, '-version'], check=True, cwd=ROOT)
    mvn = shutil.which('mvn')
    if not mvn:
        raise SystemExit('Maven 3.9+ is required on PATH')
    temp = ROOT / 'analyzer-java' / 'target' / 'tmp'
    temp.mkdir(parents=True, exist_ok=True)
    # Synthetic analyzer tests allocate their temporary repos under this ignored root.
    (ROOT / '.toolchain' / 'tmp').mkdir(parents=True, exist_ok=True)
    subprocess.run([mvn, '-B', '-f', 'analyzer-java/pom.xml',
                    '-DargLine=-Djava.io.tmpdir="' + temp.as_posix() + '" -Djunit.jupiter.tempdir.basedir="' + temp.as_posix() + '"',
                    'package'], check=True, cwd=ROOT)
    subprocess.run([sys.executable, 'bin/build-progress-client.py', '--check'], check=True, cwd=ROOT)
    subprocess.run([sys.executable, 'plugins/dsh-yuanwei/prepare-runtime.py'], check=True, cwd=ROOT)
    package = ROOT / 'plugins' / 'dsh-yuanwei'
    for name in ['LICENSE', 'README.md', 'THIRD_PARTY_NOTICES.md']:
        shutil.copyfile(ROOT / name, package / name)
    subprocess.run([sys.executable, '-B', 'bin/render-release-readme.py',
                    '--check', str(package / 'README.md')], check=True, cwd=ROOT)
    source = ROOT / 'third_party_licenses'
    for file in source.rglob('*'):
        if file.is_file() and not file.is_symlink():
            target = package / 'third_party_licenses' / file.relative_to(source)
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(file, target)

if __name__ == '__main__':
    main()
