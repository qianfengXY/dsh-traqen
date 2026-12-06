"""T40 deterministic provenance checks over frozen data, never corpus execution.

These checks establish reference existence, not the truth of natural-language
claims. They are additive: they never alter feature verification or graph facts.
"""
from bisect import bisect_right
from copy import deepcopy
from pathlib import Path
import re


_PATH = r'/[^\s`\"\'<>\[\](),;，。；：！？]+'
_API = re.compile(r'(?<![A-Za-z])(?P<verb>GET|POST|PUT|DELETE|PATCH)[ \t]+(?P<path>' + _PATH + r')')
_BARE_API = re.compile(r'(?<![\w/.:])/(?:admin-api|app-api)/[^\s`\"\'<>\[\](),;，。；：！？]+')
_METHOD = re.compile(r'(?<![\w$./])((?:[a-zA-Z_$][\w$]*\.)*[A-Z][\w$]*)#([a-zA-Z_$][\w$]*)(?![\w$])')
_TABLE = re.compile(r'(?<![\w$./-])[a-z]+(?:_[a-z0-9]+)+(?![\w$./-])')
_CLASS = re.compile(r'(?<![\w$./#])[A-Z][A-Za-z0-9]*(?:Controller|ServiceImpl|Service|Mapper|DO|Job|Convert|Client)(?![\w$./#])')
_INLINE = re.compile(r'(?<!`)(`+)(?!`)([^\n]*?)(?<!`)\1(?!`)')
_FENCE = re.compile(r'(?m)^[ \t]{0,3}(`{3,}|~{3,})[^\n]*\n')
_HTML_CODE = re.compile(r'<(code|pre)\b[^>]*>(.*?)</\1\s*>', re.I | re.S)
_SCALARS = frozenset(('void', 'boolean', 'byte', 'short', 'int', 'long', 'float', 'double', 'char',
                      'Boolean', 'Byte', 'Short', 'Integer', 'Long', 'Float', 'Double', 'Character',
                      'String', 'BigDecimal', 'BigInteger', 'Object', 'Date', 'LocalDate', 'LocalDateTime'))
# Explicit text formats, not every decodable file: metadata and executable/config
# files are not reference materials even when they happen to contain UTF-8.
_MATERIAL_SUFFIXES = frozenset(('.md', '.markdown', '.mdown', '.txt', '.rst', '.adoc', '.asciidoc',
                                '.html', '.htm', '.csv', '.tsv', '.sql', '.log'))
_CONFIG_SUFFIXES = frozenset(('.yaml', '.yml', '.properties', '.toml', '.ini', '.cfg', '.conf',
                              '.json', '.json5', '.jsonl', '.xml', '.env', '.lock'))


def _integer(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _safe_name(name):
    return (isinstance(name, str) and bool(name) and not name.startswith('/')
            and '\\' not in name and ':' not in name
            and all(part not in ('', '.', '..') for part in name.split('/')))


def load_materials(workspace_root):
    """Load all eligible UTF-8 materials losslessly; reject symlink traversal.

    Hidden paths (including .traqen), configurations, locks and binary files are
    excluded. Unknown text extensions are admitted only when extensionless;
    arbitrary source code is deliberately not reclassified as documentation.
    """
    root = Path(workspace_root).resolve()
    base = root / 'docs-corpus'
    result = {}
    if not base.exists():
        return result
    if base.is_symlink():
        raise ValueError('Material root must not be a symlink')
    for path in sorted(base.rglob('*')):
        relative = path.relative_to(base)
        if any(part.startswith('.') for part in relative.parts):
            continue
        if path.is_symlink() or any(parent.is_symlink() for parent in path.parents if parent != root):
            raise ValueError('Material path contains a symlink: ' + path.relative_to(root).as_posix())
        if not path.is_file():
            continue
        suffix = path.suffix.lower()
        if suffix in _CONFIG_SUFFIXES or (suffix and suffix not in _MATERIAL_SUFFIXES):
            continue
        if path.name.lower() in ('dockerfile', 'makefile', 'license.lock'):
            continue
        raw = path.read_bytes()
        try:
            text = raw.decode('utf-8')
        except UnicodeError:
            continue
        if any(ord(c) < 32 and c not in '\t\r\n\f' for c in text):
            continue
        result[path.relative_to(root).as_posix()] = text
    return result


def _code_ranges(text):
    """Yield offsets in Markdown inline/fenced code or HTML code/pre elements."""
    fences = []
    cursor = 0
    while True:
        opening = _FENCE.search(text, cursor)
        if not opening:
            break
        marker = opening[1]
        closing = re.search(r'(?m)^[ \t]{0,3}' + re.escape(marker[0]) + r'{' + str(len(marker)) + r',}[ \t]*\r?$', text[opening.end():])
        end = opening.end() + closing.start() if closing else len(text)
        fences.append((opening.start(), opening.end() + closing.end() if closing else len(text)))
        yield opening.end(), end, marker[0] == '`'
        cursor = fences[-1][1]
    for match in _INLINE.finditer(text):
        if not any(start <= match.start() < end for start, end in fences):
            yield match.start(2), match.end(2), True
    for match in _HTML_CODE.finditer(text):
        yield match.start(2), match.end(2), False


class ReferenceIndex:
    """Small immutable lookup view of index API/method/table/class identities."""
    def __init__(self, index):
        self.nodes = {node['id']: node for node in index.get('nodes', [])}
        self.apis, self.paths, self.methods, self.classes, self.tables = set(), set(), set(), set(), set()
        self.class_symbols = []
        for node in self.nodes.values():
            kind = node.get('kind')
            if kind == 'entrypoint' and node.get('protocol') == 'http':
                pair = (node.get('httpMethod'), node.get('path'))
                self.apis.add(pair)
                self.paths.add(pair[1])
            if kind == 'table' and isinstance(node.get('name'), str):
                self.tables.add(node['name'])
            if kind != 'symbol':
                continue
            class_name = node.get('className', '')
            if class_name:
                self.classes.update((class_name, class_name.rsplit('.', 1)[-1]))
            if node.get('symbolKind', 'method') == 'method':
                method = node.get('methodName')
                if class_name and method:
                    self.methods.update(((class_name, method), (class_name.rsplit('.', 1)[-1], method)))
            elif node.get('symbolKind') in ('class', 'interface', 'enum', 'record'):
                self.class_symbols.append(node)
        self.table_prefixes = {name.split('_', 1)[0] + '_' for name in self.tables if '_' in name}


def check_material(text, index):
    """Extract four fixed reference families, merge repeated lines, check index.

    A method-qualified API span suppresses its own path-only duplicate. Markdown
    punctuation is not part of a URL; query/fragment text is not an endpoint path.
    Class existence includes owning className on indexed method symbols.
    """
    lookup = index if isinstance(index, ReferenceIndex) else ReferenceIndex(index)
    newlines = [m.start() for m in re.finditer('\n', text)]
    references = {}
    def add(kind, reference, position, exists):
        key = kind, reference
        row = references.setdefault(key, {'kind': kind, 'reference': reference, 'lines': set(), 'exists': exists})
        row['lines'].add(bisect_right(newlines, position) + 1)
    spans = []
    for match in _API.finditer(text):
        path = match['path'].split('?', 1)[0].split('#', 1)[0].rstrip('.')
        spans.append((match.start('path'), match.end('path')))
        add('api', match['verb'] + ' ' + path, match.start(), (match['verb'], path) in lookup.apis)
    for match in _BARE_API.finditer(text):
        if any(start <= match.start() < end for start, end in spans):
            continue
        path = match[0].split('?', 1)[0].split('#', 1)[0].rstrip('.')
        add('api', path, match.start(), path in lookup.paths)
    for match in _METHOD.finditer(text):
        add('method', match[1] + '#' + match[2], match.start(), (match[1], match[2]) in lookup.methods)
    for start, end, backticks in _code_ranges(text):
        for match in _TABLE.finditer(text, start, end):
            if any(match[0].startswith(prefix) for prefix in lookup.table_prefixes):
                add('table', match[0], match.start(), match[0] in lookup.tables)
        if backticks:
            for match in _CLASS.finditer(text, start, end):
                add('class', match[0], match.start(), match[0] in lookup.classes)
    rows = [dict(row, lines=sorted(row['lines'])) for row in references.values()]
    rows.sort(key=lambda row: (row['lines'][0], row['kind'], row['reference']))
    issues = [deepcopy(row) for row in rows if not row['exists']]
    return {'state': 'diff' if issues else 'ok' if rows else 'na',
            'count': len(issues), 'references': rows, 'issues': issues}


def check_features(data, index, sources, source_reader=None):
    """Check only own code locations and own entry/method bindings, not scope.

    source_reader may be CommitSource.read; the read-only frozen sources mapping
    takes priority. Every failing evidence/binding is one issue, without parent
    roll-up or influence from legacy verified/pending status.
    """
    nodes = index.nodes if isinstance(index, ReferenceIndex) else {n['id']: n for n in index.get('nodes', [])}
    texts = dict(sources)
    result = {}
    for feature in data.get('features', []):
        issues, checked = [], 0
        for number, statement in enumerate(feature.get('statements', []), 1):
            for evidence in statement.get('evidence', []):
                if evidence.get('type') != 'code':
                    continue
                checked += 1
                name = evidence.get('file')
                start, end = evidence.get('startLine'), evidence.get('endLine')
                reason = None
                if not _safe_name(name) or not name.endswith('.java'):
                    reason = 'invalid_code_file'
                elif not _integer(start) or not _integer(end) or start < 1 or end < start:
                    reason = 'invalid_line_range'
                else:
                    if name not in texts and source_reader:
                        try:
                            texts[name] = source_reader(name)
                        except (OSError, ValueError):
                            pass
                    if name not in texts:
                        reason = 'code_file_absent'
                    elif end > len(texts[name].splitlines()):
                        reason = 'line_range_out_of_bounds'
                if reason:
                    issues.append({'text': statement.get('text', ''), 'evidence': deepcopy(evidence),
                                   'reason': reason, 'statementIndex': number})
        for binding in feature.get('bindings', []):
            role = binding.get('role')
            if role not in ('entry', 'method'):
                continue
            checked += 1
            node = nodes.get(binding.get('node'), {})
            valid = (node.get('kind') == 'entrypoint' if role == 'entry' else
                     node.get('kind') == 'symbol' and node.get('symbolKind', 'method') == 'method')
            if not valid:
                issues.append({'text': feature.get('summary', feature.get('title', '')),
                               'evidence': {'type': 'binding', 'node': binding.get('node'), 'role': role},
                               'binding': deepcopy(binding), 'reason': 'binding_absent_or_wrong_kind'})
        result[feature['id']] = {'state': 'diff' if issues else 'ok' if checked else 'na',
                                 'count': len(issues), 'issues': issues}
    return result


def _evidence(value):
    return (isinstance(value, dict) and _safe_name(value.get('file'))
            and value['file'].endswith('.java') and _integer(value.get('startLine'))
            and _integer(value.get('endLine')) and 1 <= value['startLine'] <= value['endLine'])


def _aggregate(evidences, file=None):
    rows = [ev for ev in evidences if _evidence(ev) and (file is None or ev['file'] == file)]
    if not rows:
        return None
    file = file or rows[0]['file']
    rows = [ev for ev in rows if ev['file'] == file]
    return {'file': file, 'startLine': min(ev['startLine'] for ev in rows),
            'endLine': max(ev['endLine'] for ev in rows)}


def _java_code(text):
    """Mask Java comments/literals while preserving offsets and line numbers.

    This is a display-anchor lexical pass, not an analyzer or semantic parser.
    It deliberately ignores comment/string examples of declaration syntax.
    """
    masked = list(text)
    cursor, size = 0, len(text)
    while cursor < size:
        start = cursor
        if text.startswith('//', cursor):
            end = text.find('\n', cursor + 2)
            cursor = size if end < 0 else end
        elif text.startswith('/*', cursor):
            end = text.find('*/', cursor + 2)
            cursor = size if end < 0 else end + 2
        elif text.startswith('"""', cursor):
            cursor += 3
            while cursor < size:
                if text[cursor] == '\\':
                    cursor += 2
                elif text.startswith('"""', cursor):
                    cursor += 3
                    break
                else:
                    cursor += 1
        elif text[cursor] in ('"', "'"):
            quote = text[cursor]
            cursor += 1
            while cursor < size:
                char = text[cursor]
                cursor += 1
                if char == '\\':
                    cursor += 1
                elif char == quote:
                    break
        else:
            cursor += 1
            continue
        for offset in range(start, min(cursor, size)):
            if text[offset] not in '\r\n':
                masked[offset] = ' '
    return ''.join(masked)


def _type_declarations(text, simple):
    """Find declaration headers, from keyword line through its opening brace.

    Only complete headers count. Parentheses/brackets in record components or
    type-use annotations may contain braces; those are not the declaration body.
    Multiple same-name declarations remain ambiguous and are never guessed.
    """
    source = _java_code(text)
    pattern = re.compile(r'(?<![\w$.])(?P<kind>class|interface|enum|record)\s+'
                         + re.escape(simple) + r'(?![\w$])')
    result = []
    for match in pattern.finditer(source):
        parentheses = brackets = 0
        for offset in range(match.end(), len(source)):
            char = source[offset]
            if char == '(':
                parentheses += 1
            elif char == ')':
                parentheses -= 1
            elif char == '[':
                brackets += 1
            elif char == ']':
                brackets -= 1
            elif not parentheses and not brackets:
                if char == '{':
                    result.append({'startLine': source.count('\n', 0, match.start()) + 1,
                                   'endLine': source.count('\n', 0, offset) + 1,
                                   'kind': match['kind']})
                    break
                if char in ';}':
                    break
            if parentheses < 0 or brackets < 0:
                break
    return result


def api_provenance(index, sources=None):
    """Resolve display anchors over the index and optionally pinned Java text.

    Class symbols win. Index 0.9 type evidence can describe fields, not a class
    declaration: without sources it only discovers source files for embedding.
    With sources, require a unique lexical declaration header in that same file;
    absent/ambiguous declarations fall back explicitly to handler evidence.
    """
    lookup = index if isinstance(index, ReferenceIndex) else ReferenceIndex(index)
    handlers = {}
    raw = index if isinstance(index, dict) else {}
    for edge in raw.get('edges', []):
        if edge.get('kind') == 'handled_by':
            target = lookup.nodes.get(edge.get('to'), {})
            if _evidence(target.get('evidence')):
                handlers.setdefault(edge.get('from'), target['evidence'])
    result, declarations = {}, {}
    for node in lookup.nodes.values():
        if node.get('kind') != 'entrypoint' or node.get('protocol') != 'http' or not isinstance(node.get('apiDoc'), dict):
            continue
        doc = node['apiDoc']
        evidences = doc.get('evidence', [])
        evidences = evidences if isinstance(evidences, list) else [evidences]
        handler = handlers.get(node['id']) or node.get('declaredIn')
        controller = handler.get('file') if _evidence(handler) else None
        top = _aggregate(evidences, controller) or _aggregate([handler]) or _aggregate(evidences)
        resolution = {'top': {'mode': 'handler_evidence'}, 'description': {'mode': 'handler_evidence'}}
        def locate(type_name):
            if not isinstance(type_name, str) or not type_name.strip():
                return deepcopy(top), {'mode': 'handler_fallback', 'type': type_name, 'reason': 'type_absent_or_scalar'}
            name = type_name.strip()
            simple = name.rsplit('.', 1)[-1]
            if simple in _SCALARS:
                return deepcopy(top), {'mode': 'handler_fallback', 'type': name, 'reason': 'type_absent_or_scalar'}
            classes = [n for n in lookup.class_symbols if n.get('className') == name]
            if not classes and '.' not in name:
                classes = [n for n in lookup.class_symbols if n.get('className', '').rsplit('.', 1)[-1] == name]
            classes = [n for n in classes if _evidence(n.get('evidence'))]
            if len(classes) == 1:
                return _aggregate([classes[0]['evidence']]), {'mode': 'class_symbol', 'type': name, 'node': classes[0]['id']}
            type_rows = [ev for ev in evidences if _evidence(ev) and Path(ev['file']).name == simple + '.java']
            files = sorted({ev['file'] for ev in type_rows})
            reason = 'no_class_symbols_in_0.9' if not lookup.class_symbols else 'class_symbol_absent_or_ambiguous'
            if len(files) == 1:
                file = files[0]
                if sources is None:
                    return _aggregate(type_rows), {'mode': 'type_evidence', 'type': name,
                                                   'reason': reason, 'declaration': False}
                text = sources.get(file)
                failure = 'type_source_absent'
                if isinstance(text, str):
                    key = file, simple
                    if key not in declarations:
                        declarations[key] = _type_declarations(text, simple)
                    headers = declarations[key]
                    if len(headers) == 1:
                        header = headers[0]
                        return {'file': file, 'startLine': header['startLine'], 'endLine': header['endLine']}, {
                            'mode': 'type_source_declaration', 'type': name, 'reason': reason,
                            'declarationKind': header['kind']}
                    failure = ('type_source_declaration_ambiguous' if headers
                               else 'type_source_declaration_absent')
                return deepcopy(top), {'mode': 'handler_fallback', 'type': name,
                                       'reason': failure, 'classReason': reason, 'candidateFile': file}
            return deepcopy(top), {'mode': 'handler_fallback', 'type': name,
                                  'reason': 'type_evidence_ambiguous' if files else 'type_not_indexed',
                                  'classReason': reason}
        types = list(dict.fromkeys(p['sourceType'] for p in doc.get('parameters', [])
                                   if isinstance(p.get('sourceType'), str) and p['sourceType']))
        candidates = []
        parameter_ev = deepcopy(top)
        parameter_meta = {'mode': 'handler_fallback', 'reason': 'type_absent_or_scalar'}
        selected = False
        for name in types:
            ev, meta = locate(name)
            candidates.append(dict(meta, evidence=ev))
            if len(candidates) == 1:
                parameter_ev, parameter_meta = ev, meta
            if not selected and meta['mode'] != 'handler_fallback':
                parameter_ev, parameter_meta, selected = ev, meta, True
        resolution['parameters'] = dict(parameter_meta, types=types, candidates=candidates)
        value = {'top': top, 'description': deepcopy(top), 'parameters': parameter_ev,
                 'requestBody': None, 'response': None, 'resolution': resolution}
        for section, key in (('requestBody', 'type'), ('response', 'dataType')):
            if isinstance(doc.get(section), dict):
                value[section], resolution[section] = locate(doc[section].get(key))
            else:
                resolution[section] = {'mode': 'absent', 'reason': 'section_absent'}
        result[node['id']] = value
    return result


def build_provenance(index, feature_data, sources, materials, source_reader=None):
    """Return the complete additive payload.provenance object."""
    lookup = ReferenceIndex(index)
    return {'materials': {file: check_material(text, lookup) for file, text in sorted(materials.items())},
            'features': check_features(feature_data, lookup, sources, source_reader),
            'apis': api_provenance(index, sources)}
