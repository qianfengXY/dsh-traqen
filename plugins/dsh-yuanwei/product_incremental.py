#!/usr/bin/env python3
"""Trusted private-cache adapter. No model, corpus execution or publication."""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

PACKAGE = Path(__file__).resolve().parent
RUNTIME = PACKAGE / 'runtime'
sys.path.insert(0, str(RUNTIME))
sys.path.insert(0, str(RUNTIME / 'product'))
from incremental.engine import Engine, VERSION, digest, method_fingerprints, JAVA


def java_run(java, arguments, cache):
    home, temporary = cache / 'jvm-home', cache / 'jvm-tmp'
    home.mkdir(exist_ok=True); temporary.mkdir(exist_ok=True)
    # Windows JVM startup needs this OS directory even with an explicit executable.
    # Preserve the minimal allowlist; never inherit model/provider configuration.
    env = {k: os.environ[k] for k in ('PATH', 'HOME', 'TMPDIR', 'SYSTEMROOT') if k in os.environ}
    source = Path(arguments[arguments.index('--repo-root')+1]) if '--repo-root' in arguments else None
    count = sum(1 for file in source.rglob('*.java') if not file.is_symlink() and JAVA.fullmatch(file.relative_to(source).as_posix())) if source else 0
    timeout = min(1800,max(180,60+count))
    subprocess.run([java, '-Duser.home=' + str(home), '-Djava.io.tmpdir=' + str(temporary),
                    '-Dtraqen.workspace=' + str(cache), '-jar', str(RUNTIME / 'traqen-java.jar'), *arguments],
                   env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, check=True, timeout=timeout)


def fingerprints(index, snapshot, directory, cache, java, prefix='', *, force=False):
    output = directory / (prefix + 'fingerprints.json')
    manifest = directory / (prefix + 'fingerprints-manifest.json')
    identity = {'version': 3, 'algorithm': 'SourceFingerprints-type-scope-v3', 'scopeImplementation': digest((PACKAGE / 'scope_signatures.py').read_bytes()),
                'jarSha256': digest((RUNTIME / 'traqen-java.jar').read_bytes()),
                'indexSha256': digest(index), 'sourceCommit': index['source']['commit']}
    if not force and output.is_file() and manifest.is_file():
        try:
            saved = json.loads(manifest.read_bytes())
            if saved == {**identity, 'outputSha256': digest(output.read_bytes())}:
                return json.loads(output.read_bytes())
        except (ValueError, OSError):
            pass
    files = sorted(p.relative_to(snapshot).as_posix() for p in snapshot.rglob('*.java')
                   if not p.is_symlink() and JAVA.fullmatch(p.relative_to(snapshot).as_posix()))
    request, facts = directory / (prefix + 'fact-files.json'), directory / (prefix + 'file-facts.json')
    request.write_text(json.dumps(files))
    java_run(java, ['file-facts', '--repo-root', str(snapshot), '--files-file', str(request), '--out', str(facts)], cache)
    source_facts = json.loads(facts.read_bytes())['files']
    from scope_signatures import enrich_fingerprints, mapper_sql_signatures, referenced_config_signatures
    proof_file = snapshot.parent / 'snapshot-source.json'
    proof = json.loads(proof_file.read_bytes()) if proof_file.is_file() else {}
    sql = mapper_sql_signatures(proof['root'], index['source']['commit']) if proof.get('root') and proof.get('commit') == index['source']['commit'] else {}
    config = referenced_config_signatures(proof['root'],index['source']['commit'],index) if proof.get('root') and proof.get('commit') == index['source']['commit'] else {}
    result = enrich_fingerprints(index, source_facts, method_fingerprints(index, source_facts), sql, config)
    output.write_text(json.dumps(result, ensure_ascii=False, separators=(',', ':')) + '\n')
    manifest.write_text(json.dumps({**identity, 'outputSha256': digest(output.read_bytes())}) + '\n')
    return result


class PluginEngine(Engine):
    def __init__(self, repository, cache, java, progress=None):
        from snapshot import repository_context
        self.project = Path(repository).resolve(strict=True)
        git_root, self.project_prefix = repository_context(self.project)
        self.progress = progress
        self.java = java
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
        java_run(self.java, arguments, self.cache.parent)


def main():
    p = argparse.ArgumentParser()
    p.add_argument('command', choices=('facts', 'experimental'))
    for flag in ('repo', 'commit', 'directory', 'cache', 'java'):
        p.add_argument('--' + flag, required=True)
    p.add_argument('--previous-build')
    args = p.parse_args()
    cache = Path(args.cache).resolve(strict=True)
    directory = Path(args.directory).resolve(strict=True)
    if not directory.is_relative_to(cache) or directory == cache or any(p.is_symlink() for p in [directory, *directory.parents]):
        raise ValueError('Private build required')
    if not re.fullmatch(r'[0-9a-f]{40}', args.commit):
        raise ValueError('Pinned commit required')
    computation = None
    if args.command == 'experimental':
        result = PluginEngine(args.repo,cache,args.java,directory/'analyzer-progress.json').run(args.commit)
        source = Path(result['indexPath'])
        shutil.copyfile(source, directory / 'index.json')
        shutil.copytree(Path(result['snapshotPath']), directory / 'snapshot')
        shutil.copyfile(Path(result['snapshotPath']).parent / 'snapshot-source.json', directory / 'snapshot-source.json')
        computation = {'path': 'experimental-shadow', 'engineMode': result['mode'], 'reason': result['reason'],
                       'shadow': result['shadow'], 'elapsedMs': result['totalMs'],
                       'reusedFiles': result['reusedFiles'], 'allAstFiles': result['javaFiles']}
    index = json.loads((directory / 'index.json').read_bytes())
    fingerprints(index, directory / 'snapshot', directory, cache, args.java)
    delta=None
    if args.previous_build:
        if not re.fullmatch(r'build-[a-zA-Z0-9-]+',args.previous_build): raise ValueError('Invalid previous build')
        previous=cache/args.previous_build
        if previous.is_symlink(): raise ValueError('Previous build links forbidden')
        if (previous/'index.json').is_file() and (previous/'snapshot').is_dir():
            old=json.loads((previous/'index.json').read_bytes())
            if old['source']['commit']==args.commit:
                delta={'changedJavaFiles':0,'affectedMethods':0,'methodBasis':'current AST content fingerprints'}
            else:
                fingerprints(old,previous/'snapshot',directory,cache,args.java,'previous-',force=True)
                before=json.loads((directory/'previous-file-facts.json').read_bytes())['files'];after=json.loads((directory/'file-facts.json').read_bytes())['files']
                def methods(files):
                    return {(m['className'],m['methodName'],json.dumps(m['parameterTypes'])):m['sha256'] for f in files.values() for m in f.get('methods',[])}
                a,b=methods(before),methods(after)
                changed=sum(1 for f in set(before)|set(after) if not (previous/'snapshot'/f).is_file() or not (directory/'snapshot'/f).is_file() or digest((previous/'snapshot'/f).read_bytes())!=digest((directory/'snapshot'/f).read_bytes()))
                known=all(f.get('supported') for f in [*before.values(),*after.values()])
                delta={'changedJavaFiles':changed,'affectedMethods':sum(a.get(k)!=b.get(k) for k in set(a)|set(b)) if known else None,'methodBasis':'current AST content fingerprints','methodCountKnown':known}
    print(json.dumps({'ok':True,'computation':computation,'incremental':delta}))


if __name__ == '__main__':
    try:
        main()
    except Exception:
        print('Private source computation failed; no source/configuration contents logged.', file=sys.stderr)
        raise SystemExit(2)
