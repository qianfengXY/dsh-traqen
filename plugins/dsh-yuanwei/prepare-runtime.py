#!/usr/bin/env python3
"""Prepare ignored runtime assets before local install or npm pack (no network)."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil


def prepare(jar=None):
    package = Path(__file__).resolve().parent
    repo = package.parent.parent
    jar = Path(jar).resolve() if jar else repo / 'analyzer-java/target/traqen-analyzer-java-0.11.1.jar'
    if not jar.is_file() or jar.stat().st_size < 1000000:
        raise SystemExit('先执行 npm run build（需要含依赖的 JAR）')
    runtime = package / 'runtime'
    runtime.mkdir(exist_ok=True)
    # Site deployment/history tools are not plugin entry points or runtime dependencies.
    site_only = {'deployment.py', 'local_server.py', 'feature_build.py', 'progress_page.py'}
    viewer_runtime = runtime / 'viewer'
    if runtime.is_symlink() or viewer_runtime.is_symlink():
        raise SystemExit('Runtime directories must not be symlinks')
    for name in site_only:
        stale = viewer_runtime / name
        if stale.exists() or stale.is_symlink():
            expected = viewer_runtime.resolve() / name
            if stale.is_symlink() or stale.resolve() != expected:
                raise SystemExit('Unexpected stale runtime path')
            stale.unlink()  # Exact owned filename, resolved and checked above.
    # Copies only product-owned viewer code/assets, never results or corpus data.
    for source in (repo / 'viewer').rglob('*'):
        if source.name in site_only:
            continue
        if not source.is_file() or source.is_symlink() or '__pycache__' in source.parts:
            continue
        if source.suffix not in {'.py', '.js', '.css', '.svg'}:
            continue
        target = runtime / 'viewer' / source.relative_to(repo / 'viewer')
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(source, target)
    # T56 reuses the product document parser/checker, not a corpus-specific copy.
    binding = repo / 'docbinding' / 'binding.py'
    if not binding.is_file() or binding.is_symlink():
        raise SystemExit('Missing product docbinding runtime')
    (runtime / 'docbinding').mkdir(exist_ok=True)
    shutil.copyfile(binding, runtime / 'docbinding' / 'binding.py')
    # T61 source-only engine and pure classifier; no tests, results, corpus or model client.
    (runtime / 'incremental').mkdir(exist_ok=True)
    for name in ('__init__.py', 'engine.py', 'features.py'):
        shutil.copyfile(repo / 'incremental' / name, runtime / 'incremental' / name)
    (runtime / 'contract').mkdir(exist_ok=True)
    shutil.copyfile(repo / 'contract/traqen-index.schema.json', runtime / 'contract/traqen-index.schema.json')
    target = runtime / 'traqen-java.jar'
    shutil.copyfile(jar, target)
    manifest = {'analyzerVersion': '0.11.1', 'jarSha256': hashlib.sha256(target.read_bytes()).hexdigest(), 'viewer': '1.23.2', 'mode': 'plugin-safe; no config values'}
    (runtime / 'manifest.json').write_text(json.dumps(manifest, indent=2) + '\n')
    print(json.dumps(manifest))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--jar')
    prepare(parser.parse_args().jar)
