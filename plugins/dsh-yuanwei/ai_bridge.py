#!/usr/bin/env python3
"""T56 host-only committed-document input and verified feature rendering.

No model client, checkout code execution, config loader or corpus default lives
here. All exported artifacts stay inside the explicit private cache root.
"""
import hashlib
import importlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

from generate_plugin import add_project_paths, load_runtime
from snapshot import git_environment, repository_options, repository_context
from stage_events import StageWriteError
from diagnostics import diagnostic_marker, DiagnosticArgumentParser
from code_index import read_owned_code_index
from owned_inputs import read_input_index, index_reference, input_digest

MAX_INDEX = 64 * 1024 * 1024
# An accepted tree for a multi-million-line project is tens of MiB; 2 MiB silently discarded it.
MAX_FEATURES = 64 * 1024 * 1024
MAX_DOCUMENT = 256 * 1024
MAX_DOCUMENTS = 2 * 1024 * 1024
PROMPT_VERSION = 'yuanwei-features-v1'


def encoded(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':')) + '\n').encode('utf-8')


def _json_chunks(value):
    # iterencode avoids a whole-document string/bytes copy; a single string
    # value can still produce a large chunk. Keep UTF-8 strict and LF separate.
    encoder = json.JSONEncoder(ensure_ascii=False, sort_keys=True, separators=(',', ':'))
    for chunk in encoder.iterencode(value):
        yield chunk.encode('utf-8')
    yield b'\n'


def digest(value):
    hasher = hashlib.sha256()
    for chunk in _json_chunks(value):
        hasher.update(chunk)
    return hasher.hexdigest()


def json_file(path, limit=MAX_INDEX):
    with Path(path).open('rb') as stream:
        raw = stream.read(limit + 1)
    if len(raw) > limit:
        raise ValueError('input size limit')
    return json.loads(raw.decode('utf-8'))


def input_artifact(inputs):
    """Serialize the original receipt, never its in-memory hydrated graph."""
    return {k: v for k, v in inputs.items() if not (k == 'index' and inputs.get('indexRef'))}


def atomic_json(path, value):
    path = Path(path)
    fd, temporary = tempfile.mkstemp(prefix='.ai-', dir=path.parent)
    try:
        with os.fdopen(fd, 'wb') as stream:
            for chunk in _json_chunks(value):
                stream.write(chunk)
        os.replace(temporary, path)
    finally:
        if os.path.lexists(temporary):
            os.unlink(temporary)


def document_name(name):
    if (not isinstance(name, str) or not name or '\\' in name or ':' in name or name.startswith('/')
            or any(part.startswith('.') or not part for part in name.split('/'))):
        return False
    lower = name.lower()
    return bool((len(name.split('/')) == 1 and re.fullmatch(r'readme(?:[._-][a-z0-9_-]+)*\.(?:md|adoc)', lower))
                or (name.startswith('docs/') and lower.endswith(('.md', '.adoc'))))


def safe_document(text):
    """Defence in depth: hide config examples/secrets without changing line IDs.

    Documentation remains untrusted model DATA. This is not a general secret
    detector: only the committed README/docs allowlist is ever opened.
    """
    output, fence, private = [], None, False
    secret = re.compile(r'(?i)(?:api[_-]?key|access[_-]?(?:key|token)|secret|password|passwd|authorization|bearer|private[_-]?key)["\x27`]?\s*[=:]|(?:https?://)[^\s/]+:[^\s/]+@|\b(?:sk-[A-Za-z0-9_-]{12,}|gh[pousr]_[A-Za-z0-9_]{16,})')
    for line in text.splitlines(keepends=True):
        marker = re.match(r'^\s*(`{3,}|~{3,}|----\s*$|\.\.\.\.\s*$)', line)
        hide = private or bool(fence) or bool(secret.search(line)) or line.startswith(('    ', '\t'))
        if '-----BEGIN ' in line:
            private, hide = True, True
        if marker:
            token = marker[1].strip()
            if fence and token[0] == fence[0] and len(token) >= len(fence):
                fence = None
            elif not fence:
                fence = token
            hide = True
        if '-----END ' in line:
            private, hide = False, True
        ending = '\r\n' if line.endswith('\r\n') else '\n' if line.endswith('\n') else '\r' if line.endswith('\r') else ''
        output.append('[配置示例或敏感内容已隐藏]' + ending if hide else line)
    return ''.join(output)


def runtime():
    viewer = load_runtime()
    # docbinding's existing imports resolve only to this explicitly loaded
    # product runtime, never an ambient PYTHONPATH package.
    sys.modules['viewer'] = viewer
    generate = importlib.import_module('_yuanwei_viewer.generate')
    sys.modules['viewer.generate'] = generate
    return generate, importlib.import_module('_yuanwei_viewer.plugin')


def strict_source():
    from _yuanwei_viewer.feature_verify import CommitSource
    class StrictCommitSource(CommitSource):
        def __init__(self, repo_root, commit):
            self.git_root, prefix = repository_context(repo_root)
            super().__init__(repo_root, commit)
            if prefix:
                self.tree = {name:meta for name,meta in self.tree.items() if name.startswith(prefix)}

        def _git(self, *args):
            process = subprocess.Popen(['git', *repository_options(self.git_root), '-C', str(self.git_root), *args],
                                       stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                                       env=git_environment())
            try:
                raw = process.stdout.read(16 * 1024 * 1024 + 1)
                if len(raw) > 16 * 1024 * 1024:
                    raise ValueError('committed input size limit')
                if process.wait(timeout=30):
                    raise ValueError('cannot read committed input')
                return raw
            finally:
                process.stdout.close()
                if process.poll() is None:
                    process.kill()
                process.wait()
    return StrictCommitSource


def authorized(args):
    generate, plugin = runtime()
    index, snapshot, out, cache = plugin.authorized_paths(args.index, args.snapshot, args.out, args.cache_root)
    return generate, plugin, index, snapshot, out, cache


def model_graph(index):
    """Small second allowlist for model input, not the full viewer projection.

    Large diagnostic/unresolved-call arrays and duplicated evidence are local
    verifier/viewer metadata. They must not multiply billable context.
    """
    from collections import Counter
    node_fields = ('id', 'kind', 'protocol', 'httpMethod', 'path', 'pathResolved', 'certainty',
                   'className', 'symbolKind', 'methodName', 'paramTypes', 'paramTypesResolved',
                   'name', 'key', 'sourceSet', 'diagnosticOnly', 'evidence', 'declaredIn')
    edge_fields = ('from', 'to', 'kind', 'certainty', 'mocked', 'async', 'operation', 'operations')
    nodes = []
    for node in index['nodes']:
        item = {key: node[key] for key in node_fields if key in node}
        if node.get('unresolvedCalls'):
            item['unresolvedCallCount'] = len(node['unresolvedCalls'])
        nodes.append(item)
    return {'schemaVersion': index['schemaVersion'],
            'source': {key: index['source'][key] for key in ('commit', 'scanRoots', 'testRoots') if key in index['source']},
            'analyzer': index['analyzer'], 'nodes': nodes,
            'edges': [{key: edge[key] for key in edge_fields if key in edge} for edge in index['edges']],
            'diagnosticSummary': dict(sorted(Counter(d.get('code', 'unknown') for d in index['diagnostics']).items()))}


def encode_model_graph(graph):
    """Lossless transport; IDs are original strings or explicit prefix+suffix."""
    files = sorted({node[key]['file'] for node in graph['nodes'] for key in ('evidence', 'declaredIn') if key in node})
    classes = sorted({node['className'] for node in graph['nodes'] if 'className' in node})
    ids = [node['id'] for node in graph['nodes']]
    from collections import Counter
    prefix_counts = Counter(value.rsplit('#', 1)[0] + '#' for value in ids if '#' in value)
    prefixes = sorted(prefix for prefix, count in prefix_counts.items() if count > 1)
    node_order = ('id', 'kind', 'evidence', 'className', 'methodName', 'paramTypes', 'symbolKind',
                  'paramTypesResolved', 'unresolvedCallCount', 'protocol', 'httpMethod', 'path',
                  'pathResolved', 'certainty', 'declaredIn', 'name', 'key', 'sourceSet', 'diagnosticOnly')
    edge_order = ('from', 'to', 'kind', 'certainty', 'mocked', 'async', 'operation', 'operations')
    node_fields = [key for key in node_order if any(key in row for row in graph['nodes'])]
    edge_fields = [key for key in edge_order if any(key in row for row in graph['edges'])]
    def row(item, fields, edge=False):
        cells = []
        for key in fields:
            value = item.get(key)
            if key not in item:
                value = None  # null cell means absent, not an invented graph fact
            elif value is None:
                value = {'literalNull': True}
            elif key == 'id' and '#' in value and value.rsplit('#', 1)[0] + '#' in prefixes:
                prefix = value.rsplit('#', 1)[0] + '#'
                value = [prefixes.index(prefix), value[len(prefix):]]
            elif key in ('evidence', 'declaredIn'):
                value = [files.index(value['file']), value['startLine'], value['endLine']]
            elif key == 'className':
                value = classes.index(value)
            elif edge and key in ('from', 'to'):
                value = ids.index(value)
            cells.append(value)
        while cells and cells[-1] is None:
            cells.pop()
        return cells
    output = {**graph, 'encoding': 'yuanwei-columnar-v1', 'files': files, 'classNames': classes, 'idPrefixes': prefixes,
              'nodeFields': node_fields, 'edgeFields': edge_fields,
              'nodes': [row(item, node_fields) for item in graph['nodes']],
              'edges': [row(item, edge_fields, True) for item in graph['edges']]}
    if decode_model_graph(output) != graph:
        raise ValueError('model graph transport is not lossless')
    return output


def decode_model_graph(graph):
    if graph.get('encoding') != 'yuanwei-columnar-v1':
        raise ValueError('unknown model graph encoding')
    files, classes, prefixes = graph['files'], graph['classNames'], graph['idPrefixes']
    def identity(value):
        return prefixes[value[0]] + value[1] if isinstance(value, list) else value
    ids = [identity(row[graph['nodeFields'].index('id')]) for row in graph['nodes']]
    def row(cells, fields, edge=False):
        output = {}
        for key, cell in zip(fields, cells):
            if cell is None:
                continue
            if isinstance(cell, dict) and cell == {'literalNull': True}:
                cell = None
            elif key == 'id':
                cell = identity(cell)
            elif key in ('evidence', 'declaredIn'):
                cell = {'file': files[cell[0]], 'startLine': cell[1], 'endLine': cell[2]}
            elif key == 'className':
                cell = classes[cell]
            elif edge and key in ('from', 'to'):
                cell = ids[cell]
            output[key] = cell
        return output
    output = {key: value for key, value in graph.items() if key not in
              ('encoding', 'files', 'classNames', 'idPrefixes', 'nodeFields', 'edgeFields', 'nodes', 'edges')}
    output['nodes'] = [row(item, graph['nodeFields']) for item in graph['nodes']]
    output['edges'] = [row(item, graph['edgeFields'], True) for item in graph['edges']]
    return output


def binding_evidence(index):
    """Readable exact citation anchors, never inferred or widened code ranges."""
    methods = {node['id']: node for node in index['nodes']
               if node['kind'] == 'symbol' and node.get('symbolKind') == 'method'
               and node.get('sourceSet') != 'test'
               and node.get('evidence', {}).get('file', '').endswith('.java')
               and '/src/main/java/' in '/' + node.get('evidence', {}).get('file', '')}
    result = [{'node': node['id'], 'evidence': dict(node['evidence'])} for node in methods.values()]
    for entry in index['nodes']:
        if entry['kind'] != 'entrypoint' or entry.get('sourceSet') == 'test':
            continue
        declared = entry.get('declaredIn') or {}
        targets = {edge['to'] for edge in index['edges']
                   if edge['from'] == entry['id'] and edge['kind'] == 'handled_by'
                   and not edge.get('mocked') and edge['to'] in methods}
        matches = [methods[target]['evidence'] for target in targets
                   if methods[target]['evidence']['file'] == declared.get('file')
                   and methods[target]['evidence']['startLine'] <= declared.get('startLine', -1)
                   <= declared.get('endLine', -1) <= methods[target]['evidence']['endLine']]
        if not matches and entry.get('protocol') == 'job' and len(targets) == 1:
            # A job declaration can cite its component class; its certain single
            # handled_by method is the exact implementation citation anchor.
            matches = [methods[next(iter(targets))]['evidence']]
        if len(matches) == 1:
            result.append({'node': entry['id'], 'evidence': dict(matches[0])})
    return sorted(result, key=lambda item: item['node'])


def prepare_receipt(value):
    """Host summary only; the complete group plan stays in the input artifact.

    In particular, stdout must not grow with group count or entry/key lengths:
    the Host reads groupPlan from disk and caps bridge stdout at 64 KiB.
    Keep the existing document metadata and provenance fields unchanged.
    """
    documents = value['documents']
    return {'files': 1 + len(documents), 'documentFiles': sorted(documents),
            'sourceBytes': sum(len(chunk) for chunk in _json_chunks(value['modelInput'])), 'sourceCommit': value['sourceCommit'],
            'inputDigest': value['inputDigest'], 'skippedDocuments': value['skippedDocuments']}


def prepare(args):
    generate, plugin, index_path, snapshot, out, cache = authorized(args)
    target = plugin._inside(args.input, cache)
    if target.parent != out.parent or target == index_path:
        raise ValueError('invalid input artifact destination')
    from _yuanwei_viewer.plugin_privacy import plugin_index
    from owned_inputs import RawIndex
    raw = RawIndex(index_path, cache)
    index = plugin_index(raw.index)
    generate.validate_graph(index, plugin_safe=True)
    expected_commit = getattr(args, 'expected_commit', None)
    if not isinstance(expected_commit, str) or not re.fullmatch(r'[0-9a-f]{40}', expected_commit) or index['source']['commit'] != expected_commit:
        raise ValueError('Host-pinned prepare commit required')
    source = strict_source()(args.repo, expected_commit)
    from snapshot import repository_context
    from fingerprint_bundle import load_bundle
    git_root, _prefix = repository_context(args.repo)
    verified_fingerprints, verified_facts = load_bundle(
        directory=target.parent, index_path=index_path, snapshot=snapshot, cache_root=cache,
        trusted_repo=args.repo, trusted_git_root=git_root, trusted_commit=expected_commit, raw_index=raw)
    del raw
    documents, skipped, total = {}, [], 0
    for name, kind in sorted(source.tree.items()):
        if not document_name(name):
            continue
        if kind not in (('100644', 'blob'), ('100755', 'blob')):
            skipped.append({'file': name, 'reason': 'not-regular-blob'})
            continue
        # cat-file size is metadata only; do not read an oversized text blob.
        size = int(source._git('cat-file', '-s', source.commit + ':' + name).strip())
        if size > MAX_DOCUMENT or len(documents) >= 64 or total + size > MAX_DOCUMENTS:
            skipped.append({'file': name, 'reason': 'document-size-limit'})
            continue
        try:
            text = source.read(name)
        except UnicodeError:
            skipped.append({'file': name, 'reason': 'not-utf8'})
            continue
        if any(ord(c) < 32 and c not in '\t\r\n\f' for c in text):
            skipped.append({'file': name, 'reason': 'not-text'})
            continue
        documents[name] = safe_document(text)
        total += size
    value = {'schemaVersion': '0.1', 'promptVersion': PROMPT_VERSION,
             'sourceCommit': source.commit, 'index': index, 'documents': documents,
             'skippedDocuments': skipped,
             'privacy': {'index': 'plugin_index allowlist', 'configurationValues': 'not-read',
                         'javaText': 'not-sent', 'documents': 'committed-README/docs-only; examples-redacted'}}
    value['modelInput'] = {'sourceCommit': source.commit, 'promptVersion': PROMPT_VERSION,
                           'index': encode_model_graph(model_graph(index)), 'documents': documents,
                           'bindingEvidence': binding_evidence(index), 'privacy': value['privacy']}
    from feature_groups import plan
    value['groupPlan'] = plan(value, snapshot, target.parent, cache,
                              verified_fingerprints=verified_fingerprints, verified_facts=verified_facts)
    from scope_signatures import model_source_facts
    value['sourceAudit'] = model_source_facts(index, snapshot, verified_facts)
    value['schemaVersion'] = '0.2'
    value['indexRef'] = index_reference(index_path, cache, expected_commit)
    del value['index']
    value['inputDigest'] = input_digest(value)
    atomic_json(target, value)
    return prepare_receipt(value)


def binding_module():
    import types
    plugin = Path(__file__).resolve().parent
    base = plugin / 'runtime' if (plugin / 'runtime').exists() else plugin.parent.parent
    if not (base / 'docbinding' / 'binding.py').is_file():
        raise ValueError('docbinding runtime unavailable')
    package = types.ModuleType('_yuanwei_docbinding')
    package.__path__ = [str(base / 'docbinding')]
    sys.modules[package.__name__] = package
    return importlib.import_module('_yuanwei_docbinding.binding')


def java_command():
    plugin = Path(__file__).resolve().parent
    local = plugin.parent.parent / '.toolchain/jdk/Contents/Home/bin/java'
    home = Path(os.environ['JAVA_HOME']) / 'bin/java' if os.environ.get('JAVA_HOME') else None
    return str(home if home and home.is_file() else local if local.is_file() else 'java')


def fingerprints(binding, index, snapshot, directory, *, trusted_repo=None,
                 trusted_commit=None, cache_root=None, index_path=None):
    """Consume verified v4 JavaParser method hashes without launching a parser.

    FileFacts uses SourceFingerprints.collect for its method records, so these
    are the exact docbinding canonical hashes, not enriched method/cache hashes.
    Full type hashes are not retained by FileFacts. AI bindings are entry/method
    only; callers must reject direct entity/table bindings rather than invent
    hashes from schemaSha256, source text, or the enriched fingerprints map.
    """
    from fingerprint_bundle import load_bundle
    from snapshot import repository_context
    if (trusted_repo is None or cache_root is None or index_path is None or
            not isinstance(trusted_commit, str) or not re.fullmatch(r'[0-9a-f]{40}', trusted_commit) or
            index.get('source', {}).get('commit') != trusted_commit):
        raise ValueError('Host-pinned docbinding bundle identity required')
    git_root, _prefix = repository_context(trusted_repo)
    _fingerprints, facts = load_bundle(
        directory=directory, index_path=index_path, snapshot=snapshot, cache_root=cache_root,
        trusted_repo=trusted_repo, trusted_git_root=git_root, trusted_commit=trusted_commit)
    # The viewer graph legitimately includes test symbols. Docbinding reads all
    # symbol/table evidence in its input, not just --files-file; pass the matching
    # production subgraph without changing the accepted feature/index artifacts.
    def production(node):
        location = node.get('evidence') or node.get('declaredIn') or {}
        return (node['kind'] in ('entrypoint', 'symbol', 'table') and node.get('sourceSet') != 'test'
                and location.get('file', '').endswith('.java')
                and '/src/main/java/' in '/' + location.get('file', ''))
    nodes = [node for node in index['nodes'] if production(node)]
    node_ids = {node['id'] for node in nodes}
    binding_index = {**index, 'nodes': nodes,
                     'edges': [edge for edge in index['edges']
                               if edge['from'] in node_ids and edge['to'] in node_ids]}
    files = sorted({node['evidence']['file'] for node in nodes if node['kind'] in ('symbol', 'table')})
    canonical = {}
    for name in files:
        row = facts.get(name)
        if not isinstance(row, dict) or row.get('supported') is not True or not isinstance(row.get('methods'), list):
            raise ValueError('Verified docbinding method facts unavailable')
        methods = []
        for method in row['methods']:
            if (not isinstance(method, dict) or
                    any(not isinstance(method.get(key), str) or not method[key] for key in ('className', 'methodName')) or
                    any(type(method.get(key)) is not int or method[key] < 1 for key in ('startLine', 'endLine')) or
                    method['endLine'] < method['startLine'] or
                    not isinstance(method.get('parameterTypes'), list) or
                    any(not isinstance(value, str) for value in method['parameterTypes']) or
                    not isinstance(method.get('sha256'), str) or not re.fullmatch(r'[0-9a-f]{64}', method['sha256'])):
                raise ValueError('Verified docbinding method facts invalid')
            methods.append({key: method[key] for key in ('className', 'methodName', 'startLine', 'endLine', 'parameterTypes', 'sha256')})
        canonical[name] = {'file': name, 'methods': methods, 'types': []}
    return binding.Fingerprints(binding_index, snapshot, canonical=canonical)


def document_text(data):
    def prose(value):
        # Generated prose must not become heading/binding metadata. Keep it a
        # readable quoted body, not executable document-control syntax.
        return '\n'.join('> ' + line.replace('traqen:', 'traqen&#58;')
                         for line in value.splitlines())
    rows = ['# AI 功能说明（待人工语义审阅）', '',
            '程序仅核对结构、引用存在与绑定范围，不判定业务描述真伪。', '']
    by_id = {f['id']: f for f in data['features']}
    for feature in data['features']:
        depth, parent = 1, feature['parent']
        while parent is not None:
            depth += 1
            parent = by_id[parent]['parent']
        title = feature['title'].replace('\r', ' ').replace('\n', ' ').replace('<!--', '')
        rows += ['#' * min(depth + 1, 6) + ' ' + title,
                 '<!-- traqen: id="' + feature['id'] + '" -->']
        for item in feature['bindings']:
            rows.append('<!-- traqen: bind ' + item['role'] + '="' + item['node'] + '" -->')
        rows += ['', prose(feature['summary']), '']
        for statement in feature['statements']:
            rows.append(prose(statement['text']))
            for evidence in statement['evidence']:
                rows.append(prose('依据：' + evidence['file'] + ':' + str(evidence['startLine']) + '-' + str(evidence['endLine'])))
            rows.append('')
    return '\n'.join(rows) + '\n'


def doc_status(data, index, snapshot, directory, *, previous=None, materials=None,
               trusted_repo=None, trusted_commit=None, cache_root=None, index_path=None):
    # The feature verifier permits only entry/method bindings. Full entity AST
    # hashes are absent from legacy v4 facts: fail closed, never substitute one.
    if any(item.get('role') not in ('entry', 'method')
           for feature in data['features'] for item in feature['bindings']):
        raise ValueError('Unsupported AI docbinding role')
    binding = binding_module()
    fp = fingerprints(binding, index, snapshot, directory, trusted_repo=trusted_repo,
                      trusted_commit=trusted_commit, cache_root=cache_root, index_path=index_path)
    documents = directory / 'ai-documents'
    documents.mkdir(mode=0o700, exist_ok=True)
    text = document_text(data)
    (documents / 'ai-features.md').write_text(text, encoding='utf-8')
    for name, content in sorted((materials or {}).items()):
        if not document_name(name):
            raise ValueError('invalid reference document path')
        target = documents / name
        if target == documents / 'ai-features.md':
            raise ValueError('reference document name collision')
        target.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
        # Repository text is reference material, never trusted binding metadata.
        target.write_text(content.replace('traqen:', 'traqen&#58;'), encoding='utf-8')
    sections, diagnostics = binding.parse_documents(documents)
    lock = previous or {'schemaVersion': binding.VERSION, 'sections': {}}
    if previous is None:
        lock = binding.confirm(index, sections, diagnostics, lock, fp, by='AI structural baseline; semantics unreviewed', all_sections=True)
    status = binding.check(index, sections, diagnostics, lock, fp)
    titles = {s['file']: {k: s[k] for k in ('documentTitle', 'documentTitleSource')} for s in sections}
    atomic_json(directory / 'ai-doc-lock.json', lock)
    atomic_json(directory / 'ai-doc-status.json', status)
    return status, titles, text


def link_documents(payload, docs):
    from _yuanwei_viewer.workbench import section_key
    sections = {s['id']: s for s in docs['sections']}
    workbench = payload['workbench']
    for fid, function in workbench['functions'].items():
        section = sections.get(fid)
        if section:
            details = {'file': section['file'], 'sectionKey': section_key(section),
                       'documentStatus': section['status']}
            function.update(details)
            if fid in workbench['graph']['nodes']:
                workbench['graph']['nodes'][fid].update(details, documentFile=section['file'])


def verification_issues(status, data, limit=64):
    """Project verifier-owned prefixes to Chinese, non-value-bearing details.

    Indices are zero-based, including featureIndex for malformed/duplicate IDs.
    Never echo model prose, titles, node IDs, paths or private exception tails.
    Apart from strict feature IDs, only evidence line values may be returned;
    they must be positive bounded integers, never booleans or numeric strings.
    """
    rules = (
        ('Malformed or missing draft JSON', 'DRAFT_JSON', '功能草稿或固定输入不是可读取的合法 JSON。', '/'),
        ('Malformed feature schema', 'DRAFT_SCHEMA', '功能字段类型或提交输入无法核对。', '/features'),
        ('功能数据必须是对象', 'DRAFT_SCHEMA', '功能数据不是 JSON 对象。', '/'),
        ('source.indexCommit', 'SOURCE_COMMIT', '功能树的提交标识与当前索引不一致。', '/source/indexCommit'),
        ('source.analyzer', 'SOURCE_ANALYZER', '功能树的分析器版本与当前索引不一致。', '/source/analyzer'),
        ('source.draftedBy', 'SOURCE_AUTHOR', '功能树未声明由 AI 起草。', '/source/draftedBy'),
        ('功能 schemaVersion', 'SCHEMA_VERSION', '功能数据格式版本不符合要求。', '/schemaVersion'),
        ('source.materials', 'MATERIALS_SCHEMA', '参考材料清单不是数组。', '/source/materials'),
        ('参考材料', 'MATERIAL_ALLOWLIST', '参考材料不在本次提交文档白名单中。', '/source/materials'),
        ('功能树必须包含第 3 层', 'TREE_DEPTH', '功能树缺少第 3 层功能。', '/features'),
        ('第 1/2 层不能是叶子', 'TREE_LEAF_DEPTH', '领域或模块下缺少子功能。', None),
        ('功能层级超过', 'TREE_DEPTH', '功能层级超过 3 层。', 'parent'),
        ('子功能待处理', 'CHILD_PENDING', '下级功能有待处理项，本项随之待处理；无需重写正常兄弟功能。', None),
        ('parent 存在环', 'PARENT_CYCLE', '功能父子关系形成了循环。', 'parent'),
        ('parent', 'PARENT_INVALID', '父功能标识缺失、无效或不唯一。', 'parent'),
        ('id 重复', 'FEATURE_ID_DUPLICATE', '功能标识重复。', 'id'),
        ('id 必须', 'FEATURE_ID_INVALID', '功能标识格式无效。', 'id'),
        ('order 必须', 'FEATURE_ORDER', '功能排序值不是整数。', 'order'),
        ('title 不能为空', 'FEATURE_TITLE', '功能标题不是非空文本。', 'title'),
        ('summary 不能为空', 'FEATURE_SUMMARY', '功能摘要不是非空文本。', 'summary'),
        ('接口未覆盖', 'ENTRY_UNCOVERED', '存在尚未绑定或明确标为未归属的索引接口。', '/unassigned/entries'),
        ('接口重复归属', 'ENTRY_DUPLICATE', '同一索引接口被重复归属。', 'bindings'),
        ('未归属项', 'UNASSIGNED_ENTRY', '未归属项不是当前索引中的接口。', '/unassigned/entries'),
        ('unassigned.entries', 'UNASSIGNED_SCHEMA', '未归属接口清单不是数组。', '/unassigned/entries'),
        ('功能树禁止直接绑定 table/config', 'BINDING_ROLE', '绑定直接指向表或配置，不是允许的接口或方法。', 'bindings'),
        ('绑定节点不存在', 'BINDING_NODE_MISSING', '绑定目标不在当前固定索引中。', 'bindings'),
        ('绑定角色与节点类型', 'BINDING_KIND', '绑定角色与目标节点类型不匹配。', 'bindings'),
        ('功能不能直接绑定测试或非生产方法', 'BINDING_PRODUCTION', '绑定方法属于测试或非生产代码。', 'bindings'),
        ('第 2 层功能', 'MODULE_BINDING', '模块及其下级功能都没有绑定。', 'bindings'),
        ('binding', 'BINDING_SCHEMA', '绑定不是要求的对象或数组结构。', 'bindings'),
        ('无法确定完整实现范围', 'IMPLEMENTATION_SCOPE', '无法从索引锚点安全确定完整实现范围。', 'bindings'),
        ('第 3 层功能至少需要一条合法 code 依据', 'CODE_EVIDENCE_REQUIRED', '第 3 层功能缺少绑定实现范围内的合法代码依据。', 'statements'),
        ('generic code evidence', 'CODE_EVIDENCE_ALLOWLIST', '代码依据不是索引中的生产 Java 文件。', 'statements'),
        ('依据不在功能范围内', 'EVIDENCE_SCOPE', '代码依据未完整落在该功能的绑定实现范围内。', 'statements'),
        ('依据行号越界', 'EVIDENCE_BOUNDS', '依据行号超出了本次提交代码或材料的行数。', 'statements'),
        ('依据行号', 'EVIDENCE_LINES', '依据行号不是有效正整数区间。', 'statements'),
        ('依据 type', 'EVIDENCE_TYPE', '依据类型不是 code 或 material。', 'statements'),
        ('material evidence', 'MATERIAL_EVIDENCE_ALLOWLIST', '材料依据未引用本次提交已声明的白名单文档。', 'statements'),
        ('至少需要一条依据', 'EVIDENCE_REQUIRED', '陈述缺少依据。', 'statements'),
        ('text 不能为空', 'STATEMENT_TEXT', '陈述正文不是非空文本。', 'statements'),
        ('statements', 'STATEMENTS_SCHEMA', '功能陈述清单不是数组。', 'statements'),
        ('每个功能必须至少有一条带依据的 statement', 'STATEMENTS_REQUIRED', '功能缺少带依据的陈述；摘要不能代替依据。', 'statements'),
        ('依据必须是对象', 'EVIDENCE_SCHEMA', '依据项不是 JSON 对象。', 'statements'),
        ('必须是对象', 'STATEMENT_SCHEMA', '陈述项不是 JSON 对象。', 'statements'),
        ('index source.commit must be', 'SOURCE_COMMIT', '索引提交标识不是合法 Git 提交标识。', '/source/indexCommit'),
        ('cannot resolve indexed source commit', 'COMMITTED_SOURCE', '无法安全定位索引对应的提交。', '/source/indexCommit'),
        ('cannot read indexed Git source', 'COMMITTED_SOURCE', '无法安全读取索引对应的提交代码。', '/source/indexCommit'),
        ('cannot read committed input', 'COMMITTED_SOURCE', '无法安全读取固定提交输入。', '/source/indexCommit'),
        ('committed input size limit', 'COMMITTED_SOURCE_LIMIT', '固定提交输入超过读取上限。', '/source/indexCommit'),
        ('features', 'FEATURES_SCHEMA', '功能清单不是非空对象数组。', '/features'),
        ('unsafe relative evidence path', 'EVIDENCE_PATH', '依据路径不是允许的相对路径。', 'statements'),
        ('code file', 'COMMITTED_SOURCE', '依据文件不是索引提交中可读取的普通代码文件。', 'statements'),
    )
    facts = {
        'DRAFT_JSON': ('可读取的合法 JSON', '缺失、不可读或 JSON 格式错误'),
        'DRAFT_SCHEMA': ('符合功能 JSON 结构的字段及可核对的提交输入', '结构或输入未通过核对'),
        'SOURCE_COMMIT': ('与当前固定索引一致的合法提交标识', '提交标识不一致或无效'),
        'SOURCE_ANALYZER': ('与当前索引一致的分析器版本', '分析器版本不一致'),
        'SOURCE_AUTHOR': ('draftedBy 为 ai', '未声明 ai'),
        'SCHEMA_VERSION': ('schemaVersion 为 0.1', '格式版本不符合要求'),
        'MATERIALS_SCHEMA': ('参考材料数组', '不是数组'),
        'MATERIAL_ALLOWLIST': ('仅声明本次提交文档白名单内的材料', '存在白名单外或不可用材料'),
        'TREE_DEPTH': ('领域 / 模块 / 功能，共 3 层', '缺少第 3 层或超过 3 层'),
        'TREE_LEAF_DEPTH': ('第 1、2 层有子项，叶子位于第 3 层', '第 1 或第 2 层成了叶子'),
        'CHILD_PENDING': ('下级功能全部通过结构核对', '至少一个下级功能仍待处理'),
        'PARENT_CYCLE': ('无环的父子关系', '父子关系存在环'),
        'PARENT_INVALID': ('parent 为 null 或唯一存在的父功能标识', '父功能缺失、无效或不唯一'),
        'FEATURE_ID_DUPLICATE': ('唯一功能标识', '功能标识重复'),
        'FEATURE_ID_INVALID': ('f_ 后接 8 位小写字母或数字', '标识格式不符合要求（原值已隐藏）'),
        'FEATURE_ORDER': ('整数，不能是布尔值', '不是合法整数'),
        'FEATURE_TITLE': ('非空标题文本', '标题为空或类型错误'),
        'FEATURE_SUMMARY': ('非空摘要文本', '摘要为空或类型错误'),
        'ENTRY_UNCOVERED': ('每个接口恰好绑定一次或明确标为未归属', '存在未覆盖接口'),
        'ENTRY_DUPLICATE': ('每个接口仅归属一次', '同一接口出现多次归属'),
        'UNASSIGNED_ENTRY': ('当前索引中的接口节点', '存在非当前索引接口项'),
        'UNASSIGNED_SCHEMA': ('未归属接口数组', '不是数组'),
        'BINDING_ROLE': ('只绑定生产接口或方法', '直接绑定了表或配置'),
        'BINDING_NODE_MISSING': ('绑定目标存在于当前固定索引', '当前索引中无此节点（原值已隐藏）'),
        'BINDING_KIND': ('entry 对应接口，method 对应方法', '绑定角色与节点类型不一致'),
        'BINDING_PRODUCTION': ('索引中的生产 Java 方法', '测试方法或非生产方法'),
        'MODULE_BINDING': ('模块自身或下级至少有一个绑定', '模块及下级均无绑定'),
        'BINDING_SCHEMA': ('bindings 为数组，每项为含 node、role 的对象', '绑定结构不符合要求'),
        'IMPLEMENTATION_SCOPE': ('索引锚点可唯一解析为完整实现范围', '完整实现范围无法安全确定；未猜测或扩大范围'),
        'CODE_EVIDENCE_REQUIRED': ('至少一条完整位于绑定实现范围内的代码依据', '没有通过范围核对的代码依据；材料依据不能替代'),
        'CODE_EVIDENCE_ALLOWLIST': ('索引内 src/main/java 下的生产 Java 文件', '文件不在允许的生产 Java 范围内（路径已隐藏）'),
        'EVIDENCE_SCOPE': ('引用完整位于该功能绑定及前向调用的实现范围内', '引用超出或跨越了允许的实现范围'),
        'EVIDENCE_BOUNDS': ('引用行号不超过本次提交文件总行数', '引用行号超出文件总行数'),
        'EVIDENCE_LINES': ('起止均为正整数，且起始行不大于结束行', '行号类型、正数要求或先后顺序不符合要求'),
        'EVIDENCE_TYPE': ('type 为 code 或 material', '依据类型不支持（原值已隐藏）'),
        'MATERIAL_EVIDENCE_ALLOWLIST': ('已声明且在固定提交白名单内的文档', '材料未声明或不在白名单中（路径已隐藏）'),
        'EVIDENCE_REQUIRED': ('至少一条依据的非空数组', '依据缺失、为空或不是数组'),
        'STATEMENT_TEXT': ('非空陈述正文', '正文为空或类型错误'),
        'STATEMENTS_SCHEMA': ('陈述数组', '不是数组'),
        'STATEMENTS_REQUIRED': ('至少一条带依据的陈述', '陈述数组为空'),
        'EVIDENCE_SCHEMA': ('依据为 JSON 对象', '依据不是对象'),
        'STATEMENT_SCHEMA': ('陈述为 JSON 对象', '陈述不是对象'),
        'COMMITTED_SOURCE': ('可读取、可定位的固定提交普通源文件', '固定提交来源或文件无法安全读取'),
        'COMMITTED_SOURCE_LIMIT': ('固定提交输入不超过读取上限', '输入超过读取上限'),
        'FEATURES_SCHEMA': ('至少一个功能对象组成的数组', '功能清单缺失、为空或类型错误'),
        'EVIDENCE_PATH': ('不含绝对路径、反斜杠或空段的安全相对路径', '依据路径不符合要求（路径已隐藏）'),
    }
    features = data.get('features', []) if isinstance(data, dict) else []
    features = features if isinstance(features, list) else []
    issues, seen = [], set()

    def integer(value):
        return isinstance(value, int) and not isinstance(value, bool)

    def line_range(evidence):
        start, end = evidence.get('startLine'), evidence.get('endLine')
        # The committed reader is capped at 16 MiB. Larger candidate numbers
        # cannot be useful line anchors and must not become a value channel.
        if integer(start) and integer(end) and 1 <= start <= end <= 16 * 1024 * 1024:
            return {'startLine': start, 'endLine': end}
        return None

    def shape(value):
        if value is None:
            return 'null 或未提供'
        if isinstance(value, bool):
            return '布尔值'
        if isinstance(value, dict):
            return '对象'
        if isinstance(value, list):
            return '数组'
        if isinstance(value, str):
            return '文本'
        return '整数' if integer(value) else '其他数值或类型'

    def binding_positions(feature, code, category):
        bindings = feature.get('bindings')
        if not isinstance(bindings, list):
            return []
        matches = []
        for number, binding in enumerate(bindings):
            if code == 'BINDING_SCHEMA' and category == 'binding 必须是对象' and not isinstance(binding, dict):
                matches.append(number)
                continue
            if not isinstance(binding, dict):
                continue
            node, role = binding.get('node'), binding.get('role')
            # Compare complete verifier message forms, not substring node IDs.
            # The private values only locate a field; none enters the output.
            forms = {
                'BINDING_NODE_MISSING': '绑定节点不存在: ' + str(node),
                'BINDING_ROLE': '功能树禁止直接绑定 table/config；请经接口或方法的代码链推导: ' + str(node),
                'BINDING_KIND': '绑定角色与节点类型不一致: ' + str(node) + ' / ' + str(role),
                'BINDING_PRODUCTION': '功能不能直接绑定测试或非生产方法: ' + str(node),
                'ENTRY_DUPLICATE': '接口重复归属: ' + str(node),
            }
            eligible = ((code == 'BINDING_ROLE' and role in ('table', 'config'))
                        or (code in ('BINDING_NODE_MISSING', 'BINDING_KIND') and role not in ('table', 'config'))
                        or (code == 'BINDING_PRODUCTION' and role == 'method')
                        or (code == 'ENTRY_DUPLICATE' and role == 'entry'))
            if eligible and category == forms[code]:
                matches.append(number)
        return matches

    def evidence_positions(statement, code, category):
        evidences = statement.get('evidence') if isinstance(statement, dict) else None
        if not isinstance(evidences, list):
            return []
        matches = []
        for number, evidence in enumerate(evidences):
            if code == 'EVIDENCE_SCHEMA' and not isinstance(evidence, dict):
                matches.append(number)
                continue
            if not isinstance(evidence, dict):
                continue
            kind, name = evidence.get('type'), evidence.get('file')
            start, end = evidence.get('startLine'), evidence.get('endLine')
            valid_lines = integer(start) and integer(end) and start >= 1 and end >= start
            if code == 'EVIDENCE_TYPE' and kind not in ('code', 'material'):
                matches.append(number)
            elif code == 'EVIDENCE_LINES' and kind in ('code', 'material') and not valid_lines:
                matches.append(number)
            elif code == 'EVIDENCE_SCOPE' and kind == 'code' and isinstance(name, str) and valid_lines and category == (
                    '依据不在功能范围内: ' + name + ':' + str(start) + '-' + str(end)):
                matches.append(number)
            elif code == 'EVIDENCE_BOUNDS' and kind in ('code', 'material') and isinstance(name, str) and valid_lines and category == '依据行号越界: ' + name:
                matches.append(number)
            elif code == 'EVIDENCE_PATH' and kind in ('code', 'material') and valid_lines and (
                    not isinstance(name, str) or not name or '\\' in name or ':' in name or name.startswith('/')
                    or any(part in ('', '.', '..') for part in name.split('/'))):
                matches.append(number)
            elif code == 'CODE_EVIDENCE_ALLOWLIST' and kind == 'code' and valid_lines:
                matches.append(number)
            elif code == 'MATERIAL_EVIDENCE_ALLOWLIST' and kind == 'material' and valid_lines:
                matches.append(number)
            elif code == 'COMMITTED_SOURCE' and kind == 'code' and valid_lines and isinstance(name, str) and category in (
                    'code file is absent/non-regular in indexed commit: ' + name,
                    'code file is not UTF-8: ' + name):
                matches.append(number)
        # These reasons carry a pathname but not the failed evidence ordinal or
        # precise bound. With multiple candidates, do not blame a good citation.
        if code in ('EVIDENCE_BOUNDS', 'CODE_EVIDENCE_ALLOWLIST', 'MATERIAL_EVIDENCE_ALLOWLIST') and len(matches) != 1:
            return []
        return matches

    def add(reason, row=None):
        if not isinstance(reason, str):
            reason = ''
        base = '/features/' + str(row) if row is not None else ''
        code, message, field = 'SCHEMA_OR_PROVENANCE', '结构、固定提交来源或引用关系未能通过核对。', None
        # Bound the numeric conversion even for malformed synthetic status data.
        statement_match = re.match(r'陈述 ([1-9][0-9]{0,5}): ', reason)
        # Match only the verifier-owned prefix. Arbitrary node/path values at
        # the end of a private reason must not choose a different repair field.
        category = reason[statement_match.end():] if statement_match else reason
        for token, candidate_code, candidate_message, candidate_field in rules:
            if category.startswith(token):
                code, message, field = candidate_code, candidate_message, candidate_field
                break
        path = field if field and field.startswith('/') else base + ('/' + field if field else '')
        feature = features[row] if row is not None and row < len(features) else {}
        feature = feature if isinstance(feature, dict) else {}
        positions, statement, evidence_matches, binding_matches = {}, None, [], []
        if row is not None:
            positions['featureIndex'] = row
            statements = feature.get('statements')
            number = int(statement_match[1]) - 1 if statement_match else None
            if number is not None and isinstance(statements, list) and number < len(statements):
                positions['statementIndex'] = number
                statement = statements[number]
                path = base + '/statements/' + str(number)
                evidence_matches = evidence_positions(statement, code, category)
            if field == 'bindings':
                binding_matches = binding_positions(feature, code, category)
        fid = feature.get('id')
        fid = fid if isinstance(fid, str) and re.fullmatch(r'f_[a-z0-9]{8}', fid) else None
        expected, actual = facts.get(code, ('结构、来源及该功能列出的代码依据一致', '该位置未通过结构、来源或引用核对；请查看对应功能及代码依据'))
        if code == 'TREE_DEPTH':
            actual = '缺少第 3 层功能' if category.startswith('功能树必须包含第 3 层') else '功能层级超过 3 层'
        # Keep legacy machine paths at the statement level; evidenceIndex adds
        # a more precise UI location without changing targeted-repair paths.
        variants = ([{'bindingIndex': n} for n in binding_matches]
                    or [{'evidenceIndex': n} for n in evidence_matches] or [{}])
        for variant in variants:
            detail = {**positions, **variant}
            issue_path = path + ('/' + str(variant['bindingIndex']) if 'bindingIndex' in variant else '')
            issue = {'featureId': fid, 'code': code, 'message': message, 'path': issue_path or '/',
                     **detail, 'expected': expected, 'actual': actual}
            labels = ['第 ' + str(row + 1) + ' 项功能'] if row is not None else ['功能树整体']
            for key, label in (('bindingIndex', '条绑定'), ('statementIndex', '条陈述'), ('evidenceIndex', '条依据')):
                if key in detail:
                    labels.append('第 ' + str(detail[key] + 1) + ' ' + label)
            issue['location'] = ' / '.join(labels)
            if 'evidenceIndex' in variant and isinstance(statement, dict):
                evidence = statement['evidence'][variant['evidenceIndex']]
                if isinstance(evidence, dict):
                    cited_range = line_range(evidence)
                    if cited_range and code in ('EVIDENCE_SCOPE', 'EVIDENCE_BOUNDS'):
                        issue['actualRange'] = cited_range
                        issue['actual'] = ('引用第 ' + str(cited_range['startLine']) + '–' + str(cited_range['endLine'])
                                           + ' 行；' + actual)
                    elif code == 'EVIDENCE_LINES':
                        issue['actual'] = ('起始行类型：' + shape(evidence.get('startLine'))
                                           + '；结束行类型：' + shape(evidence.get('endLine')) + '；' + actual)
                elif code == 'EVIDENCE_SCHEMA':
                    issue['actual'] = '依据实际类型：' + shape(evidence)
            if 'bindingIndex' in variant and code == 'BINDING_SCHEMA':
                issue['actual'] = '绑定实际类型：' + shape(feature['bindings'][variant['bindingIndex']])
            key = (fid, code, issue['path'], detail.get('evidenceIndex'))
            if key not in seen:
                seen.add(key)
                issues.append(issue)

    errors = status.get('errors', [])
    errors = errors if isinstance(errors, list) else []
    for reason in errors:
        add(reason)
    rows = status.get('features', [])
    for row, item in enumerate(rows if isinstance(rows, list) else []):
        if not isinstance(item, dict):
            continue
        reasons = item.get('reasons', [])
        for reason in reasons if isinstance(reasons, list) else []:
            # Global errors are repeated on every row by the verifier. Return
            # them once with featureId null, not a misleading whole-tree repair.
            if reason not in errors or (isinstance(reason, str) and reason.startswith('接口重复归属')):
                add(reason, row)
    return issues[:limit], len(issues)


def verification_report(status, data, source_commit, *, ok=False, has_ai=False):
    if status.get('verificationMode') == 'source-content-reuse':
        # Content drift is an expected incremental status, NOT a schema/provenance failure.
        # Only genuinely unresolved bindings/fingerprints need a verification issue.
        definitions = {f['id']: f for f in (data or {}).get('features', [])}
        issues = []
        for row in status.get('features', []):
            if not row.get('needsReview'):
                continue
            feature = definitions.get(row['id'], {})
            citations = [e for s in feature.get('statements', []) for e in s.get('evidence', []) if e.get('type') == 'code']
            location = '；'.join(f"{e['file']}:{e['startLine']}–{e.get('endLine', e['startLine'])}" for e in citations)
            issues.append({'featureId': row['id'], 'code': 'CONTENT_BASELINE_UNAVAILABLE',
                           'message': '该功能的绑定或内容指纹无法对应，请核对列出的代码依据。',
                           'location': location or feature.get('title', row['id']), 'path': '/',
                           'expected': '固定源提交与当前提交的方法内容可对应', 'actual': '内容或绑定无法对应'})
        count = len(issues)
    else:
        issues, count = verification_issues(status, data)
    summary = dict(status.get('summary', {}))
    if not summary.get('pending', 0):
        summary.update(ownPending=0, descendantPending=0)
    return {'ok': ok, 'hasAI': has_ai, 'sourceCommit': source_commit,
            **({} if ok else {'code': 'FEATURE_VERIFICATION_FAILED'}),
            'issues': issues, 'issueCount': count, 'issuesTruncated': count > len(issues),
            'errorCount': len(status.get('errors', [])), 'pendingCount': summary.get('pending', 0),
            'summary': {key: summary[key] for key in ('total', 'verified', 'pending', 'levels', 'ownPending', 'descendantPending') if key in summary}}


def rejected_report(directory, index, status, data):
    # Detailed reasons remain private cache evidence; only the safe projection
    # can be returned through host progress or used by a targeted model repair.
    atomic_json(directory / 'ai-rejected-status.json', status)
    return verification_report(status, data, index['source']['commit'])


def matches_input_digest(inputs):
    if not isinstance(inputs, dict):
        return False
    artifact = {key: value for key, value in inputs.items()
                if key != 'inputDigest' and not (key == 'index' and inputs.get('indexRef'))}
    try:
        expected = input_digest(artifact) if inputs.get('schemaVersion') == '0.2' else digest(artifact)
        return inputs.get('inputDigest') == expected
    except (ValueError, TypeError, OverflowError, RecursionError):
        return False


def draft_status(data, index, repo, inputs, directory):
    """Strict new-candidate verification; input mismatch never reaches source IO."""
    from _yuanwei_viewer.feature_verify import verify_generic_features
    code = None
    if (not isinstance(inputs, dict) or inputs.get('sourceCommit') != index['source']['commit']
            or inputs.get('index') != index):
        code = 'AI_INPUT_MISMATCH'
    elif not matches_input_digest(inputs):
        code = 'AI_INPUT_DIGEST'
    if code:
        status = {'errors': ['AI input no longer matches fixed index' if code == 'AI_INPUT_MISMATCH' else 'AI input digest mismatch'],
                  'features': [], 'summary': {'total': 0, 'verified': 0, 'pending': 0}}
        report = rejected_report(directory, index, status, data)
        report['issues'] = [{'featureId': None, 'code': code,
                             'message': '固定索引输入已变化或摘要校验失败；请重新准备授权输入后再核对草稿。',
                             'path': '/', 'location': '功能树整体',
                             'expected': '草稿使用当前固定索引且输入摘要完整一致',
                             'actual': '输入与固定索引不一致' if code == 'AI_INPUT_MISMATCH' else '输入摘要校验失败'}]
        report['issueCount'] = 1
        return None, report
    try:
        status = verify_generic_features(data, index, repo, inputs['documents'], source_factory=strict_source())
    except (ValueError, TypeError, KeyError, AttributeError, OSError):
        # Malformed JSON values can fail before the legacy verifier produces a
        # status. Do not leak parser/model values and do not accept the draft.
        status = {'errors': ['Malformed feature schema or committed input'], 'features': [],
                  'summary': {'total': 0, 'verified': 0, 'pending': 0}}
    if status['errors'] or status['summary']['pending']:
        return None, rejected_report(directory, index, status, data)
    return status, None


def accepted_features(plugin, cache, directory, index, repo, *, include_directory=False):
    """Load only the immutable accepted pointer, never a staged candidate."""
    pointer_path = plugin._inside(cache / 'ai-last-good.json', cache)
    if not pointer_path.exists():
        return None
    pointer = json_file(pointer_path, 2 * 1024 * 1024)
    # Rebinding a workspace must not borrow a different root's AI tree.
    if pointer.get('root') != repo:
        return None
    proof = json_file(plugin._inside(directory / 'snapshot-source.json', cache), 65536)
    if (pointer.get('version') != 1 or proof.get('version') != 1 or proof.get('root') != repo
            or proof.get('commit') != index['source']['commit']):
        raise ValueError('accepted feature source mismatch')
    if not re.fullmatch(r'build-[a-zA-Z0-9-]+', pointer.get('buildId', '')):
        raise ValueError('invalid accepted feature pointer')
    previous = plugin._inside(cache / pointer['buildId'], cache)
    if previous == directory:
        raise ValueError('accepted feature baseline is immutable; use a new staging build')
    data = json_file(plugin._inside(previous / 'ai-features.json', cache), MAX_FEATURES)
    inputs = json_file(plugin._inside(previous / 'ai-input.json', cache))
    inputs['index'] = read_input_index(inputs, directory=previous, cache_root=cache, source_commit=pointer['sourceCommit'])
    lock = json_file(plugin._inside(previous / 'ai-doc-lock.json', cache))
    original = json_file(plugin._inside(previous / 'ai-feature-status.json', cache))
    if (pointer.get('sourceCommit') != data['source']['indexCommit']
            or inputs['sourceCommit'] != pointer['sourceCommit']
            or inputs['index']['source']['commit'] != pointer['sourceCommit']
            or original['source']['indexCommit'] != pointer['sourceCommit']
            or not matches_input_digest(inputs)
            or original['summary']['pending'] or original['errors']):
        raise ValueError('accepted feature provenance mismatch')
    return (data, inputs, lock, original, previous) if include_directory else (data, inputs, lock, original)


def reused_status(data, inputs, original, index, repo):
    """Reverify same-commit bindings/ranges even when only the index changed."""
    from _yuanwei_viewer.feature_verify import verify_generic_features
    if inputs['sourceCommit'] == index['source']['commit']:
        return verify_generic_features(data, index, repo, inputs['documents'], source_factory=strict_source())
    return {**original,
            'features': [{'id': item['id'], 'status': 'pending',
                          'reasons': ['source.indexCommit 与索引 source.commit 不一致；旧提交功能树保留待更新']} for item in data['features']],
            'summary': {**original['summary'], 'verified': 0, 'pending': len(data['features']),
                        'levels': {level: {**values, 'verified': 0, 'pending': values['total']}
                                   for level, values in original['summary']['levels'].items()}}}


def render(args):
    generate, plugin, index_path, snapshot, out, cache = authorized(args)
    from _yuanwei_viewer.plugin_privacy import plugin_index
    from _yuanwei_viewer.workbench import derive_workbench
    from _yuanwei_viewer.provenance import build_provenance
    input_path = plugin._inside(args.input, cache)
    features_path = plugin._inside(args.features, cache)
    raw_index = read_owned_code_index(index_path, cache)
    index = plugin_index(raw_index)
    data = None
    try:
        inputs = json_file(input_path)
        if input_path.parent != index_path.parent:
            raise ValueError('Fixed input directory mismatch')
        inputs['index'] = read_input_index(inputs, directory=index_path.parent, cache_root=cache, source_commit=getattr(args, 'expected_commit', None))
        data = json_file(features_path, MAX_FEATURES)
    except (OSError, ValueError, UnicodeError):
        status = {'errors': ['Malformed or missing draft JSON/input artifact'], 'features': [],
                  'summary': {'total': 0, 'verified': 0, 'pending': 0}}
        return rejected_report(out.parent, index, status, data)
    status, rejection = draft_status(data, index, args.repo, inputs, out.parent)
    if rejection is not None:
        # Retain the legacy category surface, now with precise safe repair IDs.
        categories = set()
        for issue in rejection['issues']:
            code = issue['code']
            if code.startswith('TREE_'):
                categories.add('TREE_DEPTH')
            elif code.startswith('CODE_EVIDENCE'):
                categories.add('CODE_EVIDENCE')
            elif code.startswith(('BINDING', 'ENTRY_', 'MODULE_')):
                categories.add('BINDING')
            elif code.startswith('EVIDENCE_'):
                categories.add('EVIDENCE_SCOPE')
        rejection['categories'] = sorted(categories or {'SCHEMA_OR_PROVENANCE'})
        return rejection
    # Local presentation is separate from the unchanged AI verification input.
    payload = add_project_paths(plugin.make_plugin_payload(raw_index, snapshot), args.repo, cache)
    docs, titles, text = doc_status(data, index, snapshot, out.parent, materials=inputs['documents'],
                                   trusted_repo=args.repo, trusted_commit=args.expected_commit,
                                   cache_root=cache, index_path=index_path)
    payload['featureData'], payload['featureStatus'] = data, status
    payload['featureMaterials'] = dict(inputs['documents'])
    payload['docStatus'] = docs
    payload['sourceVersions'] = {}
    payload['ai'] = data.get('generation', {})
    payload['workbench'] = derive_workbench(index, payload['derived'], docs, document_titles=titles,
                                          feature_data=data, feature_status=status)
    link_documents(payload, docs)
    payload['provenance'] = build_provenance(index, data, payload['sources'], payload['featureMaterials'])
    atomic_json(out.parent / 'ai-feature-status.json', status)
    write_html(plugin, index_path, snapshot, out, cache, generate.render(payload, linked=True))
    return {'sourceCommit': index['source']['commit'], 'features': status['summary'],
            'documents': docs['summary'], 'htmlBytes': out.stat().st_size}


def refresh_saved(index_path, snapshot, out, cache, *, trusted_repo=None, trusted_commit=None):
    """No model call or reconfirmation: compare an accepted baseline to new code.

    A new source commit never silently inherits a verified AI feature status.
    The immutable accepted document lock remains the sole baseline for check().
    """
    generate, plugin = runtime()
    index_path, snapshot, out, cache = plugin.authorized_paths(index_path, snapshot, out, cache)
    pointer = plugin._inside(cache / 'ai-last-good.json', cache)
    if not pointer.exists():
        return None
    # snapshot.py records the real authorized repository root independently of
    # index.source.root (which names only a cache snapshot). No proof => no AI.
    provenance = plugin._inside(snapshot.parent / 'snapshot-source.json', cache)
    try:
        current_source = json_file(provenance, 65536)
    except (OSError, ValueError):
        return None
    if current_source.get('version') != 1 or not isinstance(current_source.get('root'), str):
        return None
    from _yuanwei_viewer.plugin_privacy import plugin_index
    from _yuanwei_viewer.workbench import derive_workbench
    from _yuanwei_viewer.provenance import build_provenance
    raw_index = read_owned_code_index(index_path, cache)
    index = plugin_index(raw_index)
    if current_source.get('commit') != index['source']['commit']:
        return None
    baseline = accepted_features(plugin, cache, snapshot.parent, index, current_source['root'])
    if baseline is None:
        return None
    data, inputs, lock, original_status = baseline
    payload = add_project_paths(plugin.make_plugin_payload(raw_index, snapshot), current_source['root'], cache)
    same = inputs['sourceCommit'] == index['source']['commit']
    status = reused_status(data, inputs, original_status, index, current_source['root'])
    docs, titles, text = doc_status(data, index, snapshot, out.parent, previous=lock, materials=inputs['documents'],
                                   trusted_repo=trusted_repo, trusted_commit=trusted_commit,
                                   cache_root=cache, index_path=index_path)
    payload.update(featureData=data, featureStatus=status, featureMaterials=inputs['documents'],
                   docStatus=docs, sourceVersions={},
                   ai={**data.get('generation', {}), 'stale': not same, 'currentCommit': index['source']['commit']})
    payload['workbench'] = derive_workbench(index, payload['derived'], docs, document_titles=titles,
                                          feature_data=data, feature_status=status)
    link_documents(payload, docs)
    payload['provenance'] = build_provenance(index, data, payload['sources'], payload['featureMaterials'])
    atomic_json(out.parent / 'ai-feature-status.json', status)
    write_html(plugin, index_path, snapshot, out, cache, generate.render(payload, linked=True))
    return {'stale': not same, 'documents': docs['summary']}


LEGACY_HTML_BUDGET = 64 * 1024 * 1024


def write_html(plugin, index, snapshot, out, cache, html):
    """Publish bounded legacy HTML, then retire an owned packed receipt.

    This is NOT a two-file transaction. Use only serialized, unpublished build
    output: a reader in the replace/unlink interval rejects the mismatched proof.
    All failures before HTML replacement preserve the old HTML and receipt.
    A post-replace failure retains the receipt and the Host stays fail-closed.
    """
    from atomic_io import replace_atomic
    from code_index import _owned, _recheck, _stamp, _path, _directory_stamp

    plugin.authorized_paths(index, snapshot, out, cache)
    out, cache = _path(out), _path(cache)
    receipt = out.parent / 'view-artifact.json'
    if (not out.is_relative_to(cache) or out == cache or
            receipt.parent != out.parent or not receipt.is_relative_to(cache)):
        raise ValueError('Legacy HTML path rejected')
    previous = _owned(out, cache) if os.path.lexists(out) else None
    proof = _owned(receipt, cache) if os.path.lexists(receipt) else None
    parent_identity = _directory_stamp(out.parent.lstat())
    fd, name = tempfile.mkstemp(prefix='.ai-view-', suffix='.html', dir=out.parent)
    temporary = Path(name)
    identity = os.fstat(fd)
    try:
        total = 0
        with os.fdopen(fd, 'wb') as stream:
            for start in range(0, len(html), 16384):
                chunk = html[start:start + 16384].encode('utf-8')
                total += len(chunk)
                if total > LEGACY_HTML_BUDGET:
                    raise ValueError('Legacy HTML size budget exceeded')
                stream.write(chunk)
            stream.flush()
            os.fsync(stream.fileno())
        _, written, chain = _owned(temporary, cache)
        if ((written.st_dev, written.st_ino) != (identity.st_dev, identity.st_ino) or
                written.st_size != total):
            raise ValueError('Legacy HTML temporary changed')
        plugin.authorized_paths(index, snapshot, out, cache)
        _recheck(chain)
        if _directory_stamp(out.parent.lstat()) != parent_identity:
            raise ValueError('Legacy HTML parent changed')
        if previous is not None:
            _recheck(previous[2])
        elif os.path.lexists(out):
            raise ValueError('Legacy HTML destination changed')
        if proof is not None:
            _recheck(proof[2])
        elif os.path.lexists(receipt):
            raise ValueError('Legacy HTML receipt appeared')
        replace_atomic(temporary, out)
        published = _owned(out, cache)[1]
        if (published.st_dev, published.st_ino, published.st_size) != (written.st_dev, written.st_ino, total):
            raise ValueError('Legacy HTML publication changed')
        if proof is not None:
            # Fixed absolute owned sibling only; never remove an alias, symlink,
            # hard link, or a replacement receipt created by another writer.
            _recheck(proof[2])
            target, current, current_chain = _owned(receipt, cache)
            if target != proof[0] or _stamp(current) != _stamp(proof[1]):
                raise ValueError('Legacy HTML receipt changed')
            _recheck(current_chain)
            target.unlink()
        elif os.path.lexists(receipt):
            raise ValueError('Legacy HTML receipt appeared')
    finally:
        try:
            current = temporary.lstat()
            if (_directory_stamp(out.parent.lstat()) == parent_identity and
                    (current.st_dev, current.st_ino) == (identity.st_dev, identity.st_ino)):
                temporary.unlink()
        except FileNotFoundError:
            pass


def main(argv=None):
    parser = DiagnosticArgumentParser()
    parser.add_argument('command', choices=('prepare', 'render'))
    for flag in ('index', 'snapshot', 'out', 'cache-root', 'input', 'repo'):
        parser.add_argument('--' + flag, required=True)
    parser.add_argument('--features')
    parser.add_argument('--expected-commit')
    parser.add_argument('--previous-commit')
    phase = 'AI_PREPARE'
    try:
        args = parser.parse_args(argv)
        phase = 'AI_PREPARE' if args.command == 'prepare' else 'AI_RENDER'
        result = prepare(args) if args.command == 'prepare' else render(args)
        print(json.dumps(result, ensure_ascii=False))
        return 0
    except Exception as error:
        print(diagnostic_marker(error, 'STAGE_WRITE' if isinstance(error, StageWriteError) else phase), file=sys.stderr)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
