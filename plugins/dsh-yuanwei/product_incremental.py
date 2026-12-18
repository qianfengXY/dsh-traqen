#!/usr/bin/env python3
"""Trusted private-cache adapter. No model, corpus execution or publication."""
import argparse
from diagnostics import DiagnosticArgumentParser, diagnostic_marker
import json
import os
from pathlib import Path
import re
import shutil
import stat
import sys
import tempfile
import fingerprint_bundle as bundle
from runtime.viewer.winpaths import io_path
from owned_inputs import RawIndex, index_summary, hash_owned
from java_failure import run_owned_java, save_receipt

PACKAGE = Path(__file__).resolve().parent
RUNTIME = PACKAGE / 'runtime'
sys.path.insert(0, str(RUNTIME))
sys.path.insert(0, str(RUNTIME / 'product'))
from incremental.engine import Engine, VERSION, digest, method_fingerprints, JAVA


def heap_limit(value):
    if not re.fullmatch(r'[1-9][0-9]{0,2}g', value):
        raise argparse.ArgumentTypeError('Positive bounded GiB heap required')
    return value


def java_run(java, arguments, cache, heap='2g'):
    if not isinstance(heap, str) or not re.fullmatch(r'[1-9][0-9]{0,2}g', heap):
        raise ValueError('Unsupported heap limit')
    home, temporary = cache / 'jvm-home', cache / 'jvm-tmp'
    home.mkdir(exist_ok=True); temporary.mkdir(exist_ok=True)
    # Windows JVM startup needs this OS directory even with an explicit executable.
    # Preserve the minimal allowlist; never inherit model/provider configuration.
    env = {k: os.environ[k] for k in ('PATH', 'HOME', 'TMPDIR', 'SYSTEMROOT') if k in os.environ}
    source = Path(arguments[arguments.index('--repo-root')+1]) if '--repo-root' in arguments else None
    if source:
        source = io_path(source)
    count = sum(1 for file in source.rglob('*.java') if not file.is_symlink() and JAVA.fullmatch(file.relative_to(source).as_posix())) if source else 0
    timeout = min(6 * 3600, max(180, 60 + count))  # follows the file count; 30 minutes capped ~1,700 files
    try:
        result = run_owned_java([java, '-Xmx' + heap, '-Duser.home=' + str(home), '-Djava.io.tmpdir=' + str(temporary),
                                 '-Dtraqen.workspace=' + str(cache), '-jar', str(RUNTIME / 'traqen-java.jar'), *arguments],
                                env=env, timeout=timeout)
    except Exception:
        result = {'status': 'failed', 'returncode': None, 'diagnostic': None}
    if result['status'] == 'ok':
        return None
    if not (result['status'] == 'failed' and type(result.get('returncode')) is int and result['returncode'] > 0):
        raise RuntimeError('Java execution failed') from None
    try:
        # cache is the caller-owned private boundary. Resolve aliases only ABOVE
        # it (e.g. macOS /var); reject links/reparse points at every owned level.
        def directory_info(path):
            info = path.lstat()
            if not stat.S_ISDIR(info.st_mode) or stat.S_ISLNK(info.st_mode) or getattr(info, 'st_file_attributes', 0) & 0x400:
                raise ValueError('Unsafe diagnostic directory')
        boundary = Path(os.path.abspath(cache))
        directory_info(boundary)
        resolved = boundary.resolve(strict=True)
        if '--out' in arguments:
            if arguments.count('--out') != 1:
                raise ValueError('Ambiguous output')
            output = Path(os.path.abspath(arguments[arguments.index('--out') + 1]))
            destination = output.parent
        else:
            destination = boundary
        try:
            relative = destination.relative_to(boundary)
        except ValueError:
            relative = destination.relative_to(resolved)
        destination = resolved
        for part in relative.parts:
            destination = destination / part
            directory_info(destination)
        directory_info(destination)
        diagnostic = result.get('diagnostic') if result['status'] == 'failed' and type(result.get('returncode')) is int and result['returncode'] != 0 else None
        save_receipt(destination, diagnostic)
    except Exception:
        # Validation/write failure must not replace the original Java failure.
        pass
    raise RuntimeError('Java execution failed') from None


def _atomic_json(path, value, cache):
    # Caller owns the cache lock. Never follow an existing output link.
    bundle._owned(path.parent, cache, directory=True)
    if path.exists() or path.is_symlink():
        bundle._owned(path, cache)
    fd, temporary = tempfile.mkstemp(prefix='.' + path.name + '-', dir=path.parent)
    temporary = Path(temporary)
    try:
        with os.fdopen(fd, 'w', encoding='utf8') as stream:
            stream.write(json.dumps(value, ensure_ascii=False, separators=(',', ':')) + '\n')
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def fingerprints(index, snapshot, directory, cache, java, prefix='', *, force=False, heap='2g',
                 trusted_repo=None, trusted_git_root=None, trusted_commit=None, index_path=None, raw_index=None,
                 include_facts=False):
    """Produce v4 only from independently Host-trusted inputs; caller holds cache lock.

    index is the raw parsed index, not a model-safe projection. A stale/v3 bundle
    invokes fresh file-facts; only load_bundle may authorize a cache hit.
    """
    if any(value is None for value in (trusted_repo, trusted_git_root, trusted_commit, index_path)):
        raise bundle.BundleValidationError('Fingerprint bundle rejected')
    snapshot, directory, cache = Path(snapshot), Path(directory), Path(cache)
    inputs = dict(index_path=index_path, snapshot=snapshot, cache_root=cache,
                  trusted_repo=trusted_repo, trusted_git_root=trusted_git_root,
                  trusted_commit=trusted_commit, package_root=PACKAGE, raw_index=raw_index)
    if raw_index is None:
        try:
            raw_index = RawIndex(index_path, cache)
        except (OSError, ValueError, TypeError, RecursionError):
            raise bundle.BundleValidationError('Fingerprint bundle rejected') from None
        inputs['raw_index'] = raw_index
    if index != raw_index.index:
        raise bundle.BundleValidationError('Fingerprint bundle rejected')
    identity = bundle.compute_identity(**inputs)
    manifest, output, facts = bundle._artifacts(directory, cache, prefix)
    request = directory / (prefix + 'fact-files.json')
    for path in (manifest, output, facts, request):
        if path.exists() or path.is_symlink():
            bundle._owned(path, cache)
    if not force:
        try:
            validated = bundle.load_bundle(directory=directory, prefix=prefix, **inputs)
            return validated if include_facts else validated[0]
        except bundle.BundleValidationError:
            pass
    tree = io_path(snapshot)
    files = sorted(p.relative_to(tree).as_posix() for p in tree.rglob('*.java')
                   if not p.is_symlink() and JAVA.fullmatch(p.relative_to(tree).as_posix()))
    _atomic_json(request, files, cache)
    # Fresh destination: failed Java must never accidentally reuse old facts.
    fd, temporary = tempfile.mkstemp(prefix='.' + prefix + 'file-facts-', suffix='.json', dir=directory)
    os.close(fd)
    temporary = Path(temporary)
    try:
        java_run(java, ['file-facts', '--repo-root', str(snapshot), '--files-file', str(request),
                        '--out', str(temporary)], cache, heap)
        source_facts = bundle._json(bundle._read(temporary, cache))['files']
        from scope_signatures import enrich_fingerprints, mapper_sql_signatures, referenced_config_signatures
        sql = mapper_sql_signatures(trusted_repo, trusted_commit)
        config = referenced_config_signatures(trusted_repo, trusted_commit, index)
        result = enrich_fingerprints(index, source_facts, method_fingerprints(index, source_facts), sql, config)
        _atomic_json(output, result, cache)
        os.replace(temporary, facts)
        # Detect changes during Java/signature work; never seal a mixed generation.
        final_identity = bundle.compute_identity(**inputs)
        if identity != final_identity:
            raise bundle.BundleValidationError('Fingerprint bundle rejected')
        sealed = bundle.make_manifest(final_identity, directory=directory, cache_root=cache, prefix=prefix)
        _atomic_json(manifest, sealed, cache)  # publication point, always last
        return bundle.load_bundle(directory=directory, prefix=prefix, **inputs) if include_facts else result
    finally:
        temporary.unlink(missing_ok=True)


class PluginEngine(Engine):
    def __init__(self, repository, cache, java, progress=None, heap='2g'):
        from snapshot import repository_context
        self.project = Path(repository).resolve(strict=True)
        git_root, self.project_prefix = repository_context(self.project)
        self.progress = progress
        self.java = java
        self.heap = heap
        super().__init__(git_root, cache / 'experimental-engine', cache_base=cache, shadow=True)
        rules_file = Path(__file__).parent / 'source-rules.json'
        configured = json.loads(rules_file.read_text())
        if any(isinstance(configured.get(key), list) and configured[key] for key in ('rules', 'jobRules')):
            self.options += ['--rules', str(rules_file)]

    def tree(self, commit):
        commit, files = super().tree(commit)
        return commit, {name:meta for name,meta in files.items() if not self.project_prefix or name.startswith(self.project_prefix)}

    def key(self):
        return digest({'engine': VERSION, 'host': 't84-java-only-project-scope-v1', 'projectSubdir':self.project_prefix, 'jar': digest((RUNTIME / 'traqen-java.jar').read_bytes()),
                       'contract': digest((RUNTIME / 'contract/traqen-index.schema.json').read_bytes()), 'options': self.options,
                       'xmlMetadata': digest((PACKAGE / 'xml_mapper_metadata.py').read_bytes()),
                       'sourceRules': digest((Path(__file__).parent / 'source-rules.json').read_bytes()) if '--rules' in self.options else None})

    def _snapshot(self, commit, target):
        # Retain the plugin's Java-only, trusted-bare export boundary. Never
        # import resource/configuration blobs into an experimental snapshot.
        from snapshot import snapshot
        snapshot(self.project, commit, target)

    def _run(self, arguments):
        if arguments and arguments[0] == 'index':
            from xml_mapper_metadata import write_metadata
            commit = arguments[arguments.index('--archive-commit') + 1]
            metadata = Path(arguments[arguments.index('--out') + 1]).parent / 'project-metadata.json'
            write_metadata(self.project, commit, metadata)
            arguments = [*arguments, '--project-metadata', str(metadata)]
            if self.progress:
                arguments = [*arguments, '--progress-out', str(self.progress)]
        java_run(self.java, arguments, self.cache.parent, self.heap)


def main(*, cli=False):
    p = DiagnosticArgumentParser() if cli else argparse.ArgumentParser()
    p.add_argument('command', choices=('facts', 'experimental'))
    for flag in ('repo', 'commit', 'directory', 'cache', 'java'):
        p.add_argument('--' + flag, required=True)
    p.add_argument('--previous-build')
    p.add_argument('--previous-commit')
    p.add_argument('--java-heap', type=heap_limit, default='2g')
    args = p.parse_args()
    if bool(args.previous_build) != bool(args.previous_commit):
        p.error('--previous-build and --previous-commit must be supplied together')
    if args.previous_commit and not re.fullmatch(r'[0-9a-f]{40}', args.previous_commit):
        p.error('Pinned previous commit required')
    from snapshot import repository_context
    trusted_repo = Path(args.repo).resolve(strict=True)
    trusted_git_root, _ = repository_context(trusted_repo)
    cache = Path(args.cache).resolve(strict=True)
    directory = Path(args.directory).resolve(strict=True)
    if not directory.is_relative_to(cache) or directory == cache or any(p.is_symlink() for p in [directory, *directory.parents]):
        raise ValueError('Private build required')
    if not re.fullmatch(r'[0-9a-f]{40}', args.commit):
        raise ValueError('Pinned commit required')
    computation = None
    if args.command == 'experimental':
        result = PluginEngine(args.repo,cache,args.java,directory/'analyzer-progress.json',heap=args.java_heap).run(args.commit)
        source = Path(result['indexPath'])
        shutil.copyfile(source, directory / 'index.json')
        shutil.copytree(io_path(Path(result['snapshotPath'])), io_path(directory / 'snapshot'))
        shutil.copyfile(Path(result['snapshotPath']).parent / 'snapshot-source.json', directory / 'snapshot-source.json')
        computation = {'path': 'experimental-shadow', 'engineMode': result['mode'], 'reason': result['reason'],
                       'shadow': result['shadow'], 'elapsedMs': result['totalMs'],
                       'reusedFiles': result['reusedFiles'], 'allAstFiles': result['javaFiles']}
    raw = RawIndex(directory / 'index.json', cache)
    index = raw.index
    _atomic_json(directory / 'index-summary.json', index_summary(index, args.commit), cache)
    _, after = fingerprints(index, directory / 'snapshot', directory, cache, args.java, heap=args.java_heap,
                            trusted_repo=trusted_repo, trusted_git_root=trusted_git_root,
                            trusted_commit=args.commit, index_path=directory / 'index.json', raw_index=raw,
                            include_facts=True)
    del index, raw
    delta=None
    if args.previous_build:
        if not re.fullmatch(r'build-[a-zA-Z0-9-]+',args.previous_build): raise ValueError('Invalid previous build')
        previous=cache/args.previous_build
        if previous.is_symlink(): raise ValueError('Previous build links forbidden')
        if not (previous/'index.json').is_file() or not (previous/'snapshot').is_dir():
            raise ValueError('Previous source required')
        raw_old = RawIndex(previous/'index.json', cache)
        old = raw_old.index
        _, before = fingerprints(old, previous/'snapshot', directory, cache, args.java, 'previous-',
                                 heap=args.java_heap, trusted_repo=trusted_repo, trusted_git_root=trusted_git_root,
                                 trusted_commit=args.previous_commit, index_path=previous/'index.json', raw_index=raw_old,
                                 include_facts=True)
        del old, raw_old
        if args.previous_commit == args.commit:
            delta={'changedJavaFiles':0,'affectedMethods':0,'methodBasis':'current AST content fingerprints'}
        else:
            # Both mappings came from the bounded, validated bundle while their
            # raw index tokens were alive; do not reparse either graph for delta.
            def methods(files):
                return {(m['className'],m['methodName'],json.dumps(m['parameterTypes'])):m['sha256'] for f in files.values() for m in f.get('methods',[])}
            a,b=methods(before),methods(after)
            changed=sum(1 for f in set(before)|set(after) if not io_path(previous/'snapshot'/f).is_file() or not io_path(directory/'snapshot'/f).is_file() or hash_owned(previous/'snapshot'/f, cache)!=hash_owned(directory/'snapshot'/f, cache))
            known=all(f.get('supported') for f in [*before.values(),*after.values()])
            delta={'changedJavaFiles':changed,'affectedMethods':sum(a.get(k)!=b.get(k) for k in set(a)|set(b)) if known else None,'methodBasis':'current AST content fingerprints','methodCountKnown':known}
    print(json.dumps({'ok':True,'computation':computation,'incremental':delta}))


if __name__ == '__main__':
    try:
        main(cli=True)
    except Exception as error:
        print(diagnostic_marker(error, 'FILE_FACTS', location=True), file=sys.stderr)
        raise SystemExit(2)
