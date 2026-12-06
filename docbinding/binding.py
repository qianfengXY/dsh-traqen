#!/usr/bin/env python3
"""Deterministic Markdown bindings. Graph facts only come from the supplied index.
Java text is normalized only by the JavaParser bridge, never with regex in Python.
"""
import argparse
from collections import Counter, defaultdict
import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile

WORKSPACE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(WORKSPACE))
from viewer.generate import atomic_write, source_path, validate_graph, workspace_path

VERSION = '0.4'
ALGORITHM = 'javaparser-3.26.3-no-comments-v1'
STATES = ('invalid', 'broken', 'needs_rebaseline', 'stale', 'unconfirmed', 'fresh', 'unbound')
MARKER = re.compile(r'<!-- traqen: (?:id="([^"\n]+)"|bind (entry|table|method)="([^"\n]+)") -->')
TITLE_MARKER = re.compile(r'<!-- traqen: title="([^"\n]+)" -->')
TITLE_CANDIDATE = re.compile(r'<!--\s*traqen:\s*title\b')
HEADING = re.compile(r'^ {0,3}(#{1,6})(?:[ \t]+(.*?))?[ \t]*$')
FENCE = re.compile(r'^ {0,3}(`{3,}|~{3,})(.*)$')


def encoded(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + '\n').encode('utf-8')


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True,
                                     separators=(',', ':')).encode('utf-8')).hexdigest()


def diagnostic(code, message, file, line):
    return {'code': code, 'message': message,
            'evidence': {'file': file, 'startLine': line, 'endLine': line}}


def parse_documents(root):
    """ATX/setext sections; metadata belongs only to its nearest heading.

    Fenced and indented code is inert. H2 body stops before the first H3; H3
    body extends through H4+ headings. Bindings are never inherited. H3 alone
    receives parentId for the nearest H2, bounded by the next H1/H2. Other
    levels retain their existing body/schema contract, including H2 without H3.
    documentTitle/documentTitleSource are presentation metadata, never lock keys
    or fingerprint input. Title markers are validated even in headingless files.
    """
    root = Path(root)
    sections, global_diagnostics = [], []
    for path in sorted(root.rglob('*.md')):
        if '.traqen' in path.relative_to(root).parts:
            continue
        name = path.relative_to(root).as_posix()
        path = source_path(root, name)
        lines = path.read_bytes().decode('utf-8').splitlines()
        current, fence, prefix, counts = None, None, False, Counter()
        document_title, h1_title, title_seen = None, None, False
        document_prefix, first_h2, heading_seen = True, False, False
        for i, line in enumerate(lines):
            number = i + 1
            fm = FENCE.fullmatch(line)
            if fence:
                if re.fullmatch(r' {0,3}' + re.escape(fence[0]) + '{' + str(fence[1]) + r',}[ \t]*', line):
                    fence = None
                continue
            if fm:
                fence = (fm[1][0], len(fm[1]))
                prefix, document_prefix = False, False
                continue
            if line.startswith(('    ', '\t')):
                prefix = False
                if line.strip():
                    document_prefix = False
                continue
            if (i and re.fullmatch(r' {0,3}(=+|-+)[ \t]*', line) and
                    current and current['startLine'] == i):
                continue
            if 'traqen:' in line and TITLE_CANDIDATE.search(line):
                match = TITLE_MARKER.fullmatch(line)
                valid_title = (match is not None and match[1] == match[1].strip() and
                               bool(match[1].strip()) and
                               not any(ord(c) < 32 or 127 <= ord(c) <= 159 for c in match[1]) and
                               '<!--' not in match[1] and '-->' not in match[1])
                if title_seen:
                    global_diagnostics.append(diagnostic('DUPLICATE_TITLE_MARKER',
                        'More than one document title marker', name, number))
                title_seen = True
                if not valid_title:
                    global_diagnostics.append(diagnostic('INVALID_TITLE_MARKER',
                        'Expected an exact traqen title comment with a nonblank, unpadded title', name, number))
                if not document_prefix or first_h2:
                    global_diagnostics.append(diagnostic('TITLE_MARKER_POSITION',
                        'Document title must be in the opening metadata prefix before the first H2', name, number))
                if valid_title and document_prefix and not first_h2 and document_title is None:
                    document_title = match[1]
                continue
            hm = HEADING.fullmatch(line)
            setext = (not hm and i + 1 < len(lines) and line.strip() and
                      re.fullmatch(r' {0,3}(=+|-+)[ \t]*', lines[i + 1]))
            if hm or setext:
                if hm:
                    level = len(hm[1])
                    title = re.sub(r'[ \t]+#+[ \t]*$', '', hm[2] or '').strip()
                else:
                    level, title = (1 if lines[i + 1].lstrip().startswith('=') else 2), line.strip()
                if level == 1 and h1_title is None and title:
                    h1_title = title
                document_prefix = document_prefix and level == 1 and not heading_seen
                first_h2 = first_h2 or level == 2
                heading_seen = True
                slug = re.sub(r'[^\w\- ]', '', title.lower(), flags=re.UNICODE).strip().replace(' ', '-') or 'section'
                counts[slug] += 1
                anchor = slug + (f'-{counts[slug]}' if counts[slug] > 1 else '')
                current = {'id': name + '#' + anchor, 'explicitId': False, 'file': name,
                           'title': title, 'level': level, 'startLine': number,
                           'endLine': len(lines), 'bindings': [], 'diagnostics': []}
                sections.append(current)
                prefix = True
                continue
            if 'traqen:' in line:
                match = MARKER.fullmatch(line)
                if not current:
                    global_diagnostics.append(diagnostic('ORPHAN_MARKER', 'Marker has no section', name, number))
                elif not match or not prefix:
                    current['diagnostics'].append(diagnostic('INVALID_MARKER',
                        'Expected an exact traqen comment in the heading metadata prefix', name, number))
                elif match[1] is not None:
                    if current['explicitId']:
                        current['diagnostics'].append(diagnostic('DUPLICATE_ID_MARKER', 'More than one id marker', name, number))
                    else:
                        current['id'], current['explicitId'] = match[1], True
                else:
                    binding = {'kind': match[2], 'target': match[3]}
                    if binding in current['bindings']:
                        current['diagnostics'].append(diagnostic('DUPLICATE_BINDING', 'Repeated binding', name, number))
                    else:
                        current['bindings'].append(binding)
            elif line.strip():
                prefix, document_prefix = False, False
        own = [s for s in sections if s['file'] == name]
        resolved_title = document_title or h1_title or path.name
        title_source = 'marker' if document_title is not None else 'h1' if h1_title else 'filename'
        parent_h2 = None
        for j, section in enumerate(own):
            if section['level'] <= 2:
                parent_h2 = section if section['level'] == 2 else None
            elif section['level'] == 3 and parent_h2 is not None:
                # Resolve after parsing so an explicit parent id is already final.
                section['parentId'] = parent_h2['id']
            section['documentTitle'] = resolved_title
            section['documentTitleSource'] = title_source
            boundary_level = 3 if section['level'] == 2 else section['level']
            section['endLine'] = next((s['startLine'] - 1 for s in own[j + 1:]
                                       if s['level'] <= boundary_level), len(lines))
            section['body'] = '\n'.join(lines[section['startLine']:section['endLine']])
            section['bindings'].sort(key=binding_key)
    ids = Counter(s['id'] for s in sections)
    for section in sections:
        if ids[section['id']] > 1:
            section['diagnostics'].append(diagnostic('DUPLICATE_SECTION_ID',
                'Section id is not unique in doc-root: ' + section['id'], section['file'], section['startLine']))
        if not section['explicitId']:
            section['diagnostics'].append(diagnostic('IMPLICIT_SECTION_ID',
                'Prefer an explicit stable id marker', section['file'], section['startLine']))
    return sections, global_diagnostics


def binding_key(binding):
    return binding['kind'] + ':' + binding['target']


def invalid(section):
    return any(d['code'] != 'IMPLICIT_SECTION_ID' for d in section['diagnostics'])


def canonical_sources(repo, files):
    """The only Java source parser in this feature is JavaParser 3.26.3."""
    scratch = workspace_path(WORKSPACE / '.toolchain' / 'docbinding')
    scratch.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='normalize-', dir=scratch) as temporary:
        staging = workspace_path(temporary)
        inputs, output = staging / 'files.json', staging / 'hashes.json'
        inputs.write_bytes(encoded(sorted(set(files))))
        run = subprocess.run([str(WORKSPACE / 'bin/traqen-java'), 'fingerprints',
                              '--repo-root', str(repo), '--files-file', str(inputs),
                              '--out', str(output)], cwd=WORKSPACE, capture_output=True, text=True)
        if run.returncode:
            raise ValueError('JavaParser normalization failed: ' + run.stderr.strip())
        result = json.loads(output.read_bytes().decode('utf-8'))
        return {f['file']: f for f in result['files']}


class Fingerprints:
    def __init__(self, index, repo, canonical=None):
        self.nodes = validate_graph(index)
        self.index = index
        self.repo = Path(repo)
        self.roots = index['source']['scanRoots']
        if not self.roots:
            raise ValueError('scanRoots must not be empty')
        for root in self.roots:
            if (not isinstance(root, str) or root.startswith('/') or '\\' in root or
                    any(p in ('', '.', '..') for p in root.split('/'))):
                raise ValueError('Unsafe scanRoot')
        self.adjacency = defaultdict(list)
        self.accesses = defaultdict(list)
        for edge in index['edges']:
            if edge['kind'] == 'accesses':
                self.accesses[edge['from']].append(edge)
            elif (edge['kind'] in ('handled_by', 'calls', 'implemented_by', 'registers') and
                  edge['certainty'] in ('certain', 'ambiguous')):
                self.adjacency[edge['from']].append(edge)
        self.files = sorted({n['evidence']['file'] for n in self.nodes.values()
                             if n['kind'] in ('symbol', 'table')})
        for file in self.files:
            if not file.endswith('.java') or '/src/main/java/' not in '/' + file:
                raise ValueError('Only src/main/java Java sources are readable: ' + file)
            source_path(self.repo, file)
        self.canonical = canonical if canonical is not None else canonical_sources(self.repo, self.files)
        self.cache = {}

    def method(self, node, with_hash=True):
        ev = node['evidence']
        result = {'id': node['id'], 'evidence': ev}
        if with_hash:
            matches = [m for m in self.canonical[ev['file']]['methods']
                       if m['startLine'] == ev['startLine'] and m['endLine'] == ev['endLine']
                       and m['className'] == node['className'] and m['methodName'] == node['methodName']]
            if len(matches) > 1:
                # AST-erased parameter spellings disambiguate same-line overloads.
                # A unique exact/qualified suffix match is required; never choose by order.
                params = node.get('paramTypes', [])
                matches = [m for m in matches if len(m.get('parameterTypes', [])) == len(params)
                           and all(raw == resolved or resolved.endswith('.' + raw)
                                   for raw, resolved in zip(m.get('parameterTypes', []), params))]
            if len(matches) != 1:
                raise ValueError('Index/source method mismatch: ' + node['id'] + ' at ' + str(ev))
            result['sha256'] = matches[0]['sha256']
        return result

    def entity(self, node):
        ev = node['evidence']
        matches = [t for t in self.canonical[ev['file']]['types']
                   if t['startLine'] <= ev['startLine'] and t['endLine'] >= ev['endLine']]
        if not matches:
            raise ValueError('Index/source entity mismatch: ' + node['id'])
        entity = min(matches, key=lambda t: t['endLine'] - t['startLine'])
        return {'id': entity['className'], 'sha256': entity['sha256'],
                'evidence': {'file': ev['file'], 'startLine': entity['startLine'], 'endLine': entity['endLine']}}

    def get(self, binding):
        key = binding_key(binding)
        if key in self.cache:
            return self.cache[key]
        kind, target = binding['kind'], binding['target']
        node = self.nodes.get('table:' + target if kind == 'table' else target)
        expected = {'entry': 'entrypoint', 'table': 'table', 'method': 'symbol'}[kind]
        if node is None or node['kind'] != expected or (kind == 'entry' and node.get('protocol') not in ('http', 'job')):
            self.cache[key] = None
            return None
        if kind == 'entry' and node.get('protocol') == 'job':
            handlers = [self.nodes.get(e['to'], {}) for e in self.adjacency.get(node['id'], [])
                        if e.get('kind') == 'handled_by' and e.get('certainty') == 'certain']
            if (node.get('certainty') != 'certain' or len(handlers) != 1
                    or handlers[0].get('className') != node.get('handlerType', node.get('className'))
                    or not handlers[0].get('evidence', {}).get('file')):
                self.cache[key] = None
                return None
        result = {'algorithm': ALGORITHM, 'methods': [], 'tables': [], 'entities': []}
        if kind == 'method':
            result['methods'] = [self.method(node)]
        elif kind == 'table':
            result['tables'] = [{'id': node['id'], 'name': node['name'], 'operations': []}]
            result['entities'] = [self.entity(node)]
            direct = defaultdict(set)
            for source, edges in self.accesses.items():
                for edge in edges:
                    if edge['to'] == node['id']:
                        direct[source].update(edge.get('operations') or [edge['operation']])
            for source, ops in sorted(direct.items()):
                method = self.method(self.nodes[source], with_hash=False)
                method['operations'] = sorted(ops)
                result['methods'].append(method)
                result['tables'][0]['operations'] = sorted(set(result['tables'][0]['operations']) | ops)
        else:
            # Both source-evidenced HTTP and scheduled-job entrypoints follow
            # the same indexed downstream methods; never infer runtime schedules.
            result['entry'] = ({k: node[k] for k in ('httpMethod', 'path', 'pathResolved')}
                               if node.get('protocol') == 'http' else
                               {'protocol': 'job', 'beanName': node.get('beanName', node.get('name')),
                                 'className': node.get('className', node.get('handlerType')),
                                 'certainty': node.get('certainty')})
            reached, pending = set(), [node['id']]
            tables = defaultdict(set)
            while pending:
                source = pending.pop()
                if source in reached:
                    continue
                reached.add(source)
                for edge in self.adjacency.get(source, []):
                    if edge['kind'] in ('handled_by', 'calls', 'implemented_by', 'registers'):
                        pending.append(edge['to'])
                for edge in self.accesses.get(source, []):
                    tables[edge['to']].update(edge.get('operations') or [edge['operation']])
            for source in sorted(reached):
                method = self.nodes[source]
                if method['kind'] == 'symbol' and any(method['evidence']['file'].startswith(r + '/') for r in self.roots):
                    result['methods'].append(self.method(method))
            result['tables'] = [{'id': t, 'name': self.nodes[t]['name'], 'operations': sorted(ops)}
                                for t, ops in sorted(tables.items())]
        result['sha256'] = digest(semantic(result))
        self.cache[key] = result
        return result


def semantic(fingerprint):
    """Locations are explanatory metadata, never part of a semantic comparison."""
    if (not isinstance(fingerprint, dict) or
            any(not isinstance(fingerprint.get(key), list) or
                any(not isinstance(item, dict) for item in fingerprint[key])
                for key in ('methods', 'tables', 'entities'))):
        raise ValueError('Invalid fingerprint structure')
    return {k: ([{p: v for p, v in item.items() if p != 'evidence'} for item in value]
                if isinstance(value, list) else value)
            for k, value in fingerprint.items() if k != 'sha256'}


def changes(before, after):
    result = []
    if before['algorithm'] != after['algorithm']:
        result.append({'kind': 'algorithm_changed', 'before': before['algorithm'], 'after': after['algorithm']})
    if before.get('entry') != after.get('entry'):
        result.append({'kind': 'entry_changed', 'before': before.get('entry'), 'after': after.get('entry')})
    for field, noun in (('methods', 'method'), ('entities', 'entity'), ('tables', 'table')):
        old, new = ({x['id']: x for x in v.get(field, [])} for v in (before, after))
        for key in sorted(old.keys() | new.keys()):
            if key not in old:
                result.append({'kind': noun + '_added', 'after': new[key]})
            elif key not in new:
                result.append({'kind': noun + '_removed', 'before': old[key]})
            else:
                a, b = ({k: v for k, v in x.items() if k != 'evidence'} for x in (old[key], new[key]))
                if a != b:
                    change = {'kind': noun + '_changed', 'before': old[key], 'after': new[key]}
                    if 'operations' in a or 'operations' in b:
                        change['operationsAdded'] = sorted(set(b.get('operations', [])) - set(a.get('operations', [])))
                        change['operationsRemoved'] = sorted(set(a.get('operations', [])) - set(b.get('operations', [])))
                    result.append(change)
    return result


def analyzer_identity(index):
    """Only explicit index provenance identifies an analyzer; never infer from hashes."""
    analyzer = index.get('analyzer')
    if (not isinstance(analyzer, dict) or set(analyzer) != {'name', 'version'} or
            any(not isinstance(value, str) or not value.strip() for value in analyzer.values()) or
            not isinstance(index.get('schemaVersion'), str) or not index['schemaVersion'].strip()):
        raise ValueError('Index requires analyzer name/version and schemaVersion')
    return analyzer


def empty_fingerprint():
    value = {'algorithm': ALGORITHM, 'methods': [], 'entities': [], 'tables': []}
    return dict(value, sha256=digest(value))


def validate_baseline(index, commit, baseline):
    if not re.fullmatch('[0-9a-f]{40}', str(commit)) or baseline['source']['commit'] != commit:
        raise ValueError('Baseline source.commit does not match requested commit: ' + str(commit))
    if analyzer_identity(baseline) != analyzer_identity(index):
        raise ValueError('Baseline analyzer does not match current analyzer: ' + commit)
    # Different scan/classpath-source scopes are not an analyzer upgrade baseline.
    for field in ('repo', 'scanRoots', 'sourceRoots'):
        before, after = baseline['source'].get(field), index['source'].get(field)
        if field.endswith('Roots'):
            before, after = sorted(before or []), sorted(after or [])
        if before != after:
            raise ValueError('Baseline source scope differs from current index: ' + field)


def load_baselines(index, repo, specifications, source_map):
    """Explicit commit/root mapping only; never read old evidence from current code."""
    current = index['source']['commit']
    roots, root_commits = {current: repo}, {repo.resolve(): current}
    if source_map is not None:
        if not isinstance(source_map, dict):
            raise ValueError('source-map must be a commit-to-repo-root JSON object')
        for commit, value in source_map.items():
            if not re.fullmatch('[0-9a-f]{40}', str(commit)) or not isinstance(value, str):
                raise ValueError('Invalid source-map commit/root')
            root = workspace_path(value).resolve(strict=True)
            if not root.is_dir() or (commit == current and root != repo.resolve()):
                raise ValueError('Conflicting current commit source-map root')
            if root in root_commits and root_commits[root] != commit:
                raise ValueError('Conflicting source-map commits for the same repository root')
            roots[commit], root_commits[root] = root, commit
    indices, paths = {}, []
    for specification in specifications:
        commit, separator, filename = specification.partition('=')
        if not separator or not filename or not re.fullmatch('[0-9a-f]{40}', commit):
            raise ValueError('--baseline-index requires <complete commit>=<index file>')
        if commit in indices:
            raise ValueError('Repeated baseline commit: ' + commit)
        path = workspace_path(filename)
        baseline = json.loads(path.read_bytes().decode('utf-8'))
        validate_baseline(index, commit, baseline)
        validate_graph(baseline)
        if commit not in roots:
            raise ValueError('Baseline requires --source-map repository for commit: ' + commit)
        indices[commit] = baseline
        paths.append(path)
    return ({commit: Fingerprints(value, roots[commit]) for commit, value in indices.items()},
            paths, list(roots.values()))


def read_lock(root):
    path = Path(root) / '.traqen/bindings.lock.json'
    workspace_path(path)
    if not path.exists():
        return {'schemaVersion': VERSION, 'sections': {}}
    lock = json.loads(path.read_bytes().decode('utf-8'))
    if (not isinstance(lock, dict) or set(lock) != {'schemaVersion', 'sections'} or
            lock.get('schemaVersion') != VERSION or not isinstance(lock.get('sections'), dict)):
        raise ValueError('Invalid bindings lock schema')
    for section in lock['sections'].values():
        if not isinstance(section, dict) or set(section) != {'bindings'} or not isinstance(section.get('bindings'), dict):
            raise ValueError('Invalid lock section')
        for record in section['bindings'].values():
            if (not isinstance(record, dict) or not {'by', 'commit', 'fingerprint'} <= record.keys() or
                    record.keys() - {'by', 'commit', 'fingerprint', 'analyzer', 'schemaVersion'} or
                    ('analyzer' in record) != ('schemaVersion' in record) or
                    not isinstance(record.get('by'), str) or not record['by'].strip() or
                    not isinstance(record.get('commit'), str) or not re.fullmatch('[0-9a-f]{40}', record['commit']) or
                    not isinstance(record.get('fingerprint'), dict) or
                    record['fingerprint'].get('sha256') != digest(semantic(record['fingerprint']))):
                raise ValueError('Invalid confirmation record')
            if 'analyzer' in record:
                analyzer_identity(record)
    return lock


def check(index, sections, diagnostics, lock, fingerprints, baselines=None):
    analyzer = analyzer_identity(index)
    baselines = baselines or {}
    for commit, baseline in baselines.items():
        validate_baseline(index, commit, baseline.index)
    output = []
    covered = set()
    for section in sections:
        # File titles are presentation metadata, not part of the stable status contract.
        item = {key: value for key, value in section.items()
                if key not in ('documentTitle', 'documentTitleSource')}
        item['bindings'] = []
        states = []
        for binding in section['bindings']:
            current = fingerprints.get(binding)
            previous = lock['sections'].get(section['id'], {}).get('bindings', {}).get(binding_key(binding))
            status = 'broken' if current is None else 'unconfirmed'
            detail = dict(binding, current=current, changes=[])
            if previous:
                detail['confirmed'] = previous
                if current is not None:
                    before = previous['fingerprint']
                    if previous.get('analyzer') != analyzer:
                        commit = previous['commit']
                        if commit not in baselines:
                            status = 'needs_rebaseline'
                            detail['requiredBaselineCommit'] = commit
                            detail['message'] = ('需要确认提交 ' + commit + ' 的当前分析器基线；提供 '
                                                 '--baseline-index ' + commit + '=<index> 与 --source-map')
                            before = None
                        else:
                            baseline = baselines[commit]
                            value = baseline.get(binding)
                            detail['baseline'] = {'commit': commit, 'analyzer': baseline.index['analyzer'],
                                                  'schemaVersion': baseline.index['schemaVersion'],
                                                  'fingerprint': value}
                            before = value if value is not None else empty_fingerprint()
                            detail['analyzerScopeChanges'] = changes(previous['fingerprint'], before)
                    if before is not None:
                        detail['changes'] = changes(before, current)
                        status = 'stale' if detail['changes'] else 'fresh'
            detail['status'] = status
            item['bindings'].append(detail)
            states.append(status)
            if not invalid(section) and binding['kind'] == 'entry' and current is not None:
                covered.add(binding['target'])
        item['status'] = ('invalid' if invalid(section) else
                          min(states, key=STATES.index) if states else 'unbound')
        output.append(item)
    # The independent 0.4 document contract still covers HTTP entries only.
    entries = sorted(n['id'] for n in index['nodes'] if n['kind'] == 'entrypoint' and n.get('protocol') == 'http')
    counts = Counter(s['status'] for s in output)
    return {'schemaVersion': VERSION, 'source': index['source'], 'algorithm': ALGORITHM,
            'sections': output, 'diagnostics': diagnostics,
            'summary': {s: counts[s] for s in STATES},
            'undocumentedEntries': [e for e in entries if e not in covered]}


def confirm(index, sections, diagnostics, lock, fingerprints, by, section_id=None, all_sections=False):
    analyzer = analyzer_identity(index)
    if not by.strip():
        raise ValueError('Confirmation requires a nonblank --by')
    selected = sections if all_sections else [s for s in sections if s['id'] == section_id]
    if not selected:
        raise ValueError('Unknown or empty section selection')
    if diagnostics or any(invalid(s) for s in selected):
        raise ValueError('Cannot confirm invalid sections or document markers')
    result = json.loads(json.dumps(lock))
    for section in selected:
        records = {}
        for binding in section['bindings']:
            value = fingerprints.get(binding)
            if value is None:
                raise ValueError('Cannot confirm broken binding: ' + binding_key(binding))
            records[binding_key(binding)] = {'commit': index['source']['commit'], 'by': by,
                                             'analyzer': dict(analyzer), 'schemaVersion': index['schemaVersion'],
                                             'fingerprint': value}
        if records:
            result['sections'][section['id']] = {'bindings': records}
        else:
            result['sections'].pop(section['id'], None)
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest='command', required=True)
    for command in ('check', 'confirm'):
        p = sub.add_parser(command)
        p.add_argument('--index', required=True, type=Path)
        p.add_argument('--doc-root', required=True, type=Path)
        p.add_argument('--repo-root', required=True, type=Path)
        if command == 'check':
            p.add_argument('--out', type=Path)
            p.add_argument('--baseline-index', action='append', default=[], metavar='COMMIT=FILE')
            p.add_argument('--source-map', type=Path, help='JSON object: baseline commit -> workspace repo root')
        else:
            selection = p.add_mutually_exclusive_group(required=True)
            selection.add_argument('--section')
            selection.add_argument('--all', action='store_true')
            p.add_argument('--by', required=True)
    args = parser.parse_args(argv)
    try:
        index_path, docs, repo = (workspace_path(p) for p in (args.index, args.doc_root, args.repo_root))
        if not docs.is_dir() or not repo.is_dir():
            raise ValueError('doc-root and repo-root must be directories')
        lock_path = workspace_path(docs / '.traqen/bindings.lock.json')
        if args.command == 'confirm' and lock_path.resolve().is_relative_to(WORKSPACE / 'corpus'):
            raise ValueError('Corpus is read-only')
        if args.command == 'confirm' and args.all and lock_path.exists():
            raise ValueError('--all is initialization only; lock already exists')
        if args.command == 'check' and args.out:
            out = workspace_path(args.out)
            if (out.suffix != '.json' or out.resolve() == index_path.resolve() or
                    out.resolve().is_relative_to(WORKSPACE / 'corpus') or
                    out.resolve().is_relative_to(repo.resolve()) or out.resolve().is_relative_to(docs.resolve())):
                raise ValueError('Check output must be JSON outside repo-root/doc-root and must not replace input')
        index = json.loads(index_path.read_bytes().decode('utf-8'))
        analyzer_identity(index)
        baselines = {}
        if args.command == 'check':
            map_path = workspace_path(args.source_map) if args.source_map else None
            source_map = json.loads(map_path.read_bytes().decode('utf-8')) if map_path else None
            baselines, baseline_paths, source_roots = load_baselines(index, repo, args.baseline_index, source_map)
            if args.out and (any(out.resolve() == p.resolve() for p in baseline_paths + ([map_path] if map_path else [])) or
                             any(out.resolve().is_relative_to(root.resolve()) for root in source_roots)):
                raise ValueError('Check output must not replace baseline/source-map inputs or historical source repositories')
        sections, diagnostics = parse_documents(docs)
        lock = read_lock(docs)
        fingerprints = Fingerprints(index, repo)
        if args.command == 'confirm':
            value = confirm(index, sections, diagnostics, lock, fingerprints, args.by,
                            args.section, args.all)
            atomic_write(lock_path, encoded(value))
            print('Confirmed ' + str(len(value['sections'])) + ' section(s)')
            return 0
        result = check(index, sections, diagnostics, lock, fingerprints, baselines)
        output = encoded(result)
        if args.out:
            atomic_write(out, output)
        else:
            sys.stdout.buffer.write(output)
        return 1 if diagnostics or any(result['summary'][s] for s in ('needs_rebaseline', 'stale', 'broken', 'invalid')) else 0
    except (OSError, UnicodeError, ValueError, KeyError, TypeError) as error:
        parser.exit(2, 'traqen-docs: ' + str(error) + '\n')


if __name__ == '__main__':
    sys.exit(main())
