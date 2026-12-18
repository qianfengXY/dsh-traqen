"""Conservative source-only incremental engine and byte-for-byte shadow oracle.

The cache skips unaffected *symbol/body analysis*, not fresh whole-project AST/type
registration. All entry, data, coverage, evidence and rendering passes stay global.
No corpus build, test, script, model client, profile or UI dependency exists here.
"""
from __future__ import annotations
import contextlib
import errno
import hashlib
import io
import json
import os
from pathlib import Path
import re
import subprocess
import tarfile
import time
import uuid

VERSION = 't61-engine-v1'
JAVA = re.compile(r'(?:[^/]+/)*src/(?:main|test)/java/.+\.java\Z')
BUILD = re.compile(r'(?:^|/)(?:pom\.xml|[^/]*\.gradle(?:\.kts)?|settings\.gradle(?:\.kts)?|gradle\.properties|lombok\.config|module-info\.java|\.gitattributes|\.mvn/.*|gradle/.*|mvnw(?:\.cmd)?|gradlew(?:\.bat)?|build\.xml|[^/]*\.jar)$')
ROOT = Path(__file__).resolve().parents[1]


@contextlib.contextmanager
def exclusive_file_lock(path):
    """Serialize only this cache lock; importing facts must work without fcntl."""
    path = Path(path)
    if path.is_symlink():
        raise ValueError('Linked cache lock forbidden')
    with path.open('a+b') as handle:
        if os.name == 'nt':
            import msvcrt
            # Windows byte-range locks require one real byte at offset zero.
            if handle.seek(0, os.SEEK_END) == 0:
                handle.write(b'\0')
                handle.flush()
            handle.seek(0)
            while True:
                try:
                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                    break
                except OSError as error:
                    if error.errno not in (errno.EACCES, errno.EAGAIN, errno.EDEADLK):
                        raise
                    time.sleep(0.05)
            try:
                yield
            finally:
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle, fcntl.LOCK_EX)
            try:
                yield
            finally:
                fcntl.flock(handle, fcntl.LOCK_UN)


def digest(value):
    return hashlib.sha256(value if isinstance(value, bytes) else json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':')).encode()).hexdigest()


def atomic_json(path, value):
    path = Path(path)
    temp = path.with_name('.' + path.name + '-' + uuid.uuid4().hex)
    temp.write_text(json.dumps(value, ensure_ascii=False, separators=(',', ':')) + '\n')
    temp.replace(path)


def citations(value):
    result = set()
    if isinstance(value, dict):
        if isinstance(value.get('file'), str) and 'startLine' in value:
            result.add(value['file'])
        for child in value.values():
            result.update(citations(child))
    elif isinstance(value, list):
        for child in value:
            result.update(citations(child))
    return result


def impact_names(facts):
    """Conservative Lombok/bean API names, including currently unresolved callers."""
    names = set(facts.get('declaredNames', []))
    for qualified in list(names):
        name = qualified.rsplit('.', 1)[-1]
        if name and name[0].islower():
            cap = name[0].upper() + name[1:]
            names.update(('get' + cap, 'set' + cap, 'is' + cap))
            if name.startswith('is') and len(name) > 2 and name[2].isupper():
                names.add('set' + name[2:])
    if set(facts.get('usedNames', [])) & {'Builder', 'SuperBuilder'}:
        names.update(('builder', 'build', 'toBuilder'))
    return names


def plan(old, new, checkpoint=None, threshold=.4):
    """Pure invalidation planner. No ancestry assumptions or git diff dependence."""
    changed = {f for f in old.keys() | new.keys() if old.get(f, {}).get('blob') != new.get(f, {}).get('blob')}
    changed_names, inherited_types, unsafe_accessor_api = set(), set(), False
    for name in changed:
        a, b = old.get(name, {}), new.get(name, {})
        if not a or not b or a.get('apiSha256') != b.get('apiSha256') or a.get('importsSha256') != b.get('importsSha256'):
            changed_names.update(impact_names(a)); changed_names.update(impact_names(b))
            if set(a.get('usedNames', [])) & {'Accessors'} or set(b.get('usedNames', [])) & {'Accessors'}:
                unsafe_accessor_api = True
            inherited_types.update(a.get('types', [])); inherited_types.update(b.get('types', []))
            inherited_types.update(x.rsplit('.', 1)[-1] for x in list(inherited_types))
    # Parent/interface API changes act as API changes in descendants, transitively.
    while True:
        previous = set(inherited_types)
        for facts in [*old.values(), *new.values()]:
            if set(facts.get('parents', [])) & inherited_types:
                inherited_types.update(facts.get('types', []))
                inherited_types.update(x.rsplit('.', 1)[-1] for x in facts.get('types', []))
                changed_names.update(impact_names(facts))
        if previous == inherited_types:
            break
    changed_names.update(inherited_types)
    affected = set(changed)
    for name, facts in new.items():
        if set(facts.get('usedNames', [])) & changed_names or set(facts.get('types', [])) & inherited_types:
            affected.add(name)
        if not facts.get('supported') or not facts.get('cacheable', False):
            affected.add(name)
    # A raw fact with several source owners cannot be half restored. Recompute
    # every owner when a citation changes; never retain deleted-source evidence.
    groups = []
    if checkpoint:
        for stage in ('production', 'tests'):
            for kind in ('nodes', 'edges', 'diagnostics'):
                for record in checkpoint.get(stage, {}).get(kind, []):
                    refs = citations(record)
                    if refs - new.keys():
                        affected.update(refs & new.keys())
                    if len(refs) > 1:
                        groups.append(refs)
    while True:
        previous = set(affected)
        for group in groups:
            if group & affected:
                affected.update(group)
        if previous == affected:
            break
    current = affected & new.keys()
    return {'changed': sorted(changed), 'affected': sorted(current), 'deleted': sorted(old.keys() - new.keys()),
            'reused': sorted(new.keys() - current), 'changedNames': sorted(changed_names),
            'fullReason': 'unsupported-accessor-api-change' if unsafe_accessor_api else ('scope-over-40-percent' if new and len(current) / len(new) > threshold else None)}


def whole_graph(index, snapshot):
    """Always rebuild coverage, verify evidence, then render (without publication)."""
    from viewer.generate import make_payload, render
    payload = make_payload(index, snapshot, plugin_safe=True)
    html = render(payload, linked=True)
    return {'coverageAndEvidence': 'recomputed-whole-graph', 'renderedHtmlSha256': digest(html.encode()),
            'renderedHtmlBytes': len(html.encode()), 'published': False}


class Engine:
    """Private per-workspace cache, opt-in shadow mode (default on).

    Source repository is read only. cache_root must be inside this checkout's
    workspace and outside both the source repository and corpus/sandbox roots.
    A failed/mismatching shadow adopts full bytes and latches incremental off.
    """
    def __init__(self, repository, cache_root, *, options=None, shadow=True, downstream=None, candidate_transform=None, cache_base=None):
        self.repository = Path(repository).resolve(strict=True)
        self.cache = Path(cache_root).absolute()
        # Only a trusted host adapter may supply its private cache boundary. CLI defaults stay unchanged.
        base = Path(cache_base).absolute() if cache_base is not None else ROOT / '.toolchain'
        if '..' in base.parts or '..' in self.cache.parts or not self.cache.is_relative_to(base) or self.cache.is_relative_to(self.repository):
            raise ValueError('Cache must be under this workspace .toolchain, outside source repository')
        current = Path(base.anchor)
        for part in self.cache.parts[1:]:
            current /= part
            if current.is_symlink():
                raise ValueError('Cache symlinks forbidden')
        if any(self.cache.is_relative_to(ROOT / name) for name in ('corpus', 'sandbox')):
            raise ValueError('Cache may not write corpus or sandbox')
        self.cache.mkdir(parents=True, exist_ok=True, mode=0o700)
        self.options = list(options or ['--discover-roots', '--all-methods', '--no-config-values', '--framework-inference'])
        flags = {'--discover-roots', '--all-methods', '--no-config-values', '--framework-inference'}
        values = {'--scan-root', '--source-root', '--test-root', '--config-file', '--classpath-file', '--rules'}
        i = 0
        while i < len(self.options):
            option = self.options[i]
            if option in flags:
                i += 1
            elif option in values and i + 1 < len(self.options) and not self.options[i + 1].startswith('--'):
                i += 2
            else:
                raise ValueError('Unsupported engine analysis option')
        if '--all-methods' not in self.options or '--no-config-values' not in self.options:
            raise ValueError('Incremental engine requires all-methods and no-config-values')
        self.shadow = shadow
        self.downstream = downstream or whole_graph
        self.candidate_transform = candidate_transform  # deterministic fault injection for oracle tests only
        self.env = {k: value for k, value in os.environ.items() if k.upper() in {'PATH', 'HOME', 'TMPDIR', 'SYSTEMROOT', 'WINDIR', 'TEMP', 'TMP', 'USERPROFILE', 'LOCALAPPDATA', 'PATHEXT', 'JAVA_HOME'}}
        self.env.update(GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_SYSTEM=os.devnull, GIT_CONFIG_NOSYSTEM='1', GIT_TERMINAL_PROMPT='0', GIT_OPTIONAL_LOCKS='0', PYTHONDONTWRITEBYTECODE='1')

    def git(self, *args):
        return subprocess.check_output(['git', '-C', str(self.repository), '-c', 'core.hooksPath=' + os.devnull, '-c', 'core.fsmonitor=false', '-c', 'safe.directory=' + self.repository.as_posix(), *args], env=self.env, stderr=subprocess.DEVNULL)

    def tree(self, commit):
        # Resolve once; all subsequent reads are pinned to this immutable object.
        commit = self.git('rev-parse', '--verify', '--end-of-options', commit + '^{commit}').decode().strip()
        if not re.fullmatch(r'[0-9a-f]{40}|[0-9a-f]{64}', commit):
            raise ValueError('Invalid commit')
        result = {}
        for record in self.git('ls-tree', '-r', '-z', '--full-tree', commit).split(b'\0'):
            if not record:
                continue
            header, path = record.split(b'\t', 1)
            mode, kind, blob = header.decode().split()
            name = path.decode('utf-8')
            if any(p in ('', '.', '..') for p in name.split('/')) or name.startswith('/') or '\\' in name:
                raise ValueError('Unsafe tree path')
            if kind == 'blob':
                result[name] = {'blob': blob, 'mode': mode}
        return commit, result

    def key(self):
        jar = ROOT / 'analyzer-java/target/traqen-analyzer-java-0.11.1.jar'
        inputs = {'engine': VERSION, 'jar': digest(jar.read_bytes()),
                  'contract': digest((ROOT / 'contract/traqen-index.schema.json').read_bytes()), 'options': self.options}
        for i, option in enumerate(self.options[:-1]):
            if option in ('--rules', '--classpath-file'):
                path = Path(self.options[i + 1]).resolve(strict=True)
                inputs[str(path)] = digest(path.read_bytes())
                if option == '--classpath-file':
                    for line in re.split(r'(?:' + re.escape(os.pathsep) + r'|\r?\n)', path.read_text().strip()):
                        if line.strip():
                            dependency = Path(line.strip()).resolve(strict=True)
                            inputs[str(dependency)] = digest(dependency.read_bytes())
        return digest(inputs)

    def _facts(self, snapshot, files, directory):
        if not files:
            return {}
        request, output = directory / 'fact-files.json', directory / 'facts.json'
        atomic_json(request, sorted(files))
        self._run(['file-facts', '--repo-root', str(snapshot), '--files-file', str(request), '--out', str(output)])
        return json.loads(output.read_bytes())['files']

    def _snapshot(self, commit, snapshot):
        snapshot.mkdir()
        with tarfile.open(fileobj=io.BytesIO(self.git('archive', '--format=tar', commit))) as archive:
            archive.extractall(snapshot, filter='data')

    def _run(self, arguments):
        subprocess.run([str(ROOT / 'bin/traqen-java'), *arguments], cwd=ROOT, env=self.env,
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True)

    def _analyze(self, snapshot, commit, directory, previous=None, reused=()):
        directory.mkdir()
        output, raw = directory / 'index.json', directory / 'checkpoint.json'
        args = ['index', '--repo-root', str(snapshot), *self.options, '--archive-commit', commit,
                '--out', str(output), '--checkpoint-out', str(raw), '--timing-out', str(directory / 'timings.json')]
        if previous and reused:
            selected = directory / 'reuse-files.json'; atomic_json(selected, list(reused))
            args += ['--reuse-checkpoint', str(previous), '--reuse-files', str(selected)]
        start = time.perf_counter()
        self._run(args)
        return output, raw, (time.perf_counter() - start) * 1000

    def run(self, revision='HEAD', *, full=False, ignore_small=False):
        with exclusive_file_lock(self.cache / 'engine.lock'):
            return self._locked(revision, full=full, ignore_small=ignore_small)

    def _locked(self, revision, *, full, ignore_small):
        start = time.perf_counter()
        commit, tree = self.tree(revision)
        key, previous, checkpoint, reason = self.key(), None, None, None
        pointer = self.cache / 'state.json'
        try:
            if pointer.exists():
                if pointer.is_symlink() or pointer.stat().st_size > 64 * 1024 * 1024:
                    raise ValueError('Invalid state file')
                previous = json.loads(pointer.read_bytes())
                checksum = previous.pop('stateSha256')
                if digest(previous) != checksum or previous.get('version') != 1:
                    raise ValueError('Invalid state checksum')
                raw = self.cache / previous['checkpoint']
                if raw.is_symlink() or not raw.resolve().is_relative_to(self.cache) or digest(raw.read_bytes()) != previous['checkpointSha256']:
                    raise ValueError('Cache checksum mismatch')
                checkpoint = json.loads(raw.read_bytes())
                old_index = self.cache / previous['index']
                if old_index.is_symlink() or not old_index.resolve().is_relative_to(self.cache) or digest(old_index.read_bytes()) != previous['indexSha256']:
                    raise ValueError('Cache index checksum mismatch')
                if checkpoint.get('version') != 1 or not isinstance(previous['facts'], dict) or not all(isinstance(f, dict) and isinstance(f.get('blob'), str) for f in previous['facts'].values()):
                    raise ValueError('Cache shape invalid')
        except (OSError, ValueError, KeyError, TypeError):
            previous, checkpoint, reason = None, None, 'cache-corrupt'
        if full:
            reason = 'requested-full'
        elif not previous:
            reason = reason or 'no-baseline'
        elif previous.get('key') != key:
            reason = 'cache-key-changed'
        elif previous.get('disabled'):
            reason = 'shadow-disabled'
        elif not ignore_small and previous.get('fullWallMs', 0) < 10_000:
            reason = 'small-project-full'
        if previous:
            old_tree = previous.get('tree', {})
            if any(BUILD.search(f) and old_tree.get(f) != tree.get(f) for f in old_tree.keys() | tree.keys()):
                reason = 'build-or-root-input-changed'
        directory = self.cache / ('run-' + uuid.uuid4().hex)
        directory.mkdir(); snapshot = directory / 'snapshot'; self._snapshot(commit, snapshot)
        roots = [self.options[i + 1].rstrip('/') for i, option in enumerate(self.options[:-1]) if option in ('--scan-root', '--source-root', '--test-root')]
        def authorized(name):
            return JAVA.fullmatch(name) and ('--discover-roots' in self.options or not roots or any(name.startswith(root + '/') for root in roots))
        source_tree = snapshot
        if os.name == 'nt':
            from viewer.winpaths import io_path
            source_tree = io_path(snapshot)
        java = {name: entry for name, entry in tree.items() if authorized(name) and (source_tree / name).is_file()}
        if any(authorized(name) and name not in java for name in tree):
            reason = 'archive-filtered-source'
        transformed = False
        for name, entry in java.items():
            content = (source_tree / name).read_bytes()
            git_hash = hashlib.sha1(b'blob ' + str(len(content)).encode() + b'\0' + content).hexdigest()
            if len(entry['blob']) != 40 or git_hash != entry['blob']:
                transformed = True
        if transformed:
            reason = 'archive-transformed-source'
        old_facts = previous['facts'] if previous and previous.get('key') == key and not full and not transformed else {}
        facts = {f: old_facts[f] for f, entry in java.items() if old_facts.get(f, {}).get('blob') == entry['blob']}
        missing_facts = java.keys() - facts.keys()
        try:
            facts.update(self._facts(snapshot, missing_facts, directory))
        except (subprocess.CalledProcessError, OSError, ValueError, KeyError):
            reason = 'file-summary-exception'
            facts.update({f: {'supported': False, 'cacheable': False, 'reason': reason} for f in missing_facts})
        for f in facts:
            facts[f] = {**facts[f], 'blob': java[f]['blob']}
        scope = plan(old_facts, facts, checkpoint)
        if not reason:
            reason = scope['fullReason']
        # Root discovery changes, unsupported syntax, and export-ignored Java files
        # are explicit full fallbacks rather than trusting incomplete declarations.
        root_of = lambda f: re.match(r'^(.*?src/(?:main|test)/java)/', f)[1]
        old_roots = sorted({root_of(f) for f in (previous or {}).get('facts', {})})
        new_roots = sorted({root_of(f) for f in facts})
        if previous and old_roots != new_roots:
            reason = 'source-roots-changed'
        if any(not f.get('supported') for f in facts.values()) and reason != 'file-summary-exception':
            reason = 'unsupported-parse-summary'
        mode = 'full' if reason else 'incremental'
        reused = scope['reused'] if mode == 'incremental' else []
        try:
            output, raw, candidate_ms = self._analyze(snapshot, commit, directory / 'candidate', self.cache / previous['checkpoint'] if reused else None, reused)
        except (subprocess.CalledProcessError, OSError, ValueError):
            if mode == 'full':
                raise
            mode, reason, reused = 'full', 'incremental-exception', []
            output, raw, candidate_ms = self._analyze(snapshot, commit, directory / 'fallback')
        shadow = {'enabled': self.shadow, 'checked': False, 'equal': None}
        oracle_ms, disabled = None, bool(previous and previous.get('disabled')) and not full
        if mode == 'incremental' and self.shadow:
            if self.candidate_transform:
                self.candidate_transform(output)
            oracle, oracle_raw, oracle_ms = self._analyze(snapshot, commit, directory / 'oracle')
            a, b = output.read_bytes(), oracle.read_bytes()
            shadow.update(checked=True, equal=a == b, candidateSha256=digest(a), fullSha256=digest(b))
            if a != b:
                output, raw, disabled, reason = oracle, oracle_raw, True, 'shadow-mismatch-adopted-full'
                shadow['firstDifferingByte'] = next((i for i, pair in enumerate(zip(a, b)) if pair[0] != pair[1]), min(len(a), len(b)))
                mode = 'full-fallback'
        index = json.loads(output.read_bytes())
        downstream_start = time.perf_counter()
        try:
            downstream_result = self.downstream(index, snapshot)
        except Exception:
            if mode != 'incremental':
                raise
            # Nothing is committed to the cache pointer until the complete global
            # verifier/render pass succeeds. Never publish an unverified candidate.
            output, raw, candidate_ms = self._analyze(snapshot, commit, directory / 'downstream-fallback')
            index = json.loads(output.read_bytes())
            downstream_result = self.downstream(index, snapshot)
            mode, reason, reused = 'full', 'downstream-exception', []
        downstream_ms = (time.perf_counter() - downstream_start) * 1000
        state = {'version': 1, 'key': key, 'commit': commit, 'tree': tree, 'facts': facts,
                 'checkpoint': str(raw.relative_to(self.cache)), 'checkpointSha256': digest(raw.read_bytes()),
                 'index': str(output.relative_to(self.cache)), 'indexSha256': digest(output.read_bytes()),
                 'disabled': disabled, 'fullWallMs': candidate_ms if mode == 'full' else (previous or {}).get('fullWallMs', candidate_ms)}
        state['stateSha256'] = digest(state)
        atomic_json(pointer, state)
        result = {'commit': commit, 'mode': mode, 'reason': reason, 'javaFiles': len(facts),
                  'changedFiles': len(scope['changed']), 'reanalyzedFiles': len(facts) - len(reused),
                  'reusedFiles': len(reused), 'astRegisteredFiles': len(facts), 'scope': scope,
                  'candidateMs': candidate_ms, 'oracleMs': oracle_ms, 'downstreamMs': downstream_ms,
                  'totalMs': (time.perf_counter() - start) * 1000, 'shadow': shadow,
                  'indexSha256': state['indexSha256'], 'indexPath': str(output), 'snapshotPath': str(snapshot),
                  'fingerprints': method_fingerprints(index, facts), 'downstream': downstream_result}
        atomic_json(directory / 'result.json', result)
        return result


def method_fingerprints(index, facts):
    """Join source-only fingerprints to graph symbols without using line numbers as identity."""
    methods = {}
    for file, info in facts.items():
        for method in info.get('methods', []):
            methods.setdefault((method['className'], method['methodName']), []).append(method)
    result = {}
    for node in index.get('nodes', []):
        if node.get('kind') != 'symbol':
            continue
        candidates = methods.get((node.get('className'), node.get('methodName')), [])
        params = node.get('paramTypes', [])
        candidates = [m for m in candidates if len(m['parameterTypes']) == len(params) and all(
            a == b or a.rsplit('.', 1)[-1] == b.rsplit('.', 1)[-1] for a, b in zip(m['parameterTypes'], params))]
        if len(candidates) == 1:
            result[node['id']] = candidates[0]['sha256']
    return result
