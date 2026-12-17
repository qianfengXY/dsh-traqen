"""Separate local presentation from the conservative model-input projection.

Configuration values/defaults stay hidden; non-Java files are never opened.
The default projection remains transport-safe for ai_bridge's existing contract.
Only the local generator explicitly opts into readable diagnostics/source.
"""
import re
from bisect import bisect_right
from itertools import islice


HIDDEN = '插件版暂不展示'
CONFIG_KEY = re.compile(r'[A-Za-z0-9_][A-Za-z0-9_.\-]*(?:\[[0-9]+\][A-Za-z0-9_.\-]*)*')


def _pick(record, fields):
    return {key: record[key] for key in fields if key in record}


def _evidence(record):
    return {key: record[key] for key in ('file', 'startLine', 'endLine')}


def _locations(record, result):
    for key in ('evidence', 'declaredIn'):
        if key in record:
            result[key] = _evidence(record[key])
    for key in ('declarations', 'definedIn', 'evidences'):
        if key in record:
            result[key] = [_evidence(ev) for ev in record[key]]
    return result


def _operation(record):
    result = _locations(record, _pick(record, (
        'verb', 'operation', 'table', 'entity', 'conditionsComplete', 'style')))
    for key in ('conditions', 'set', 'orderBy'):
        if key in record:
            result[key] = []
            for item in record[key]:
                row = _pick(item, ('column', 'field', 'op', 'optional', 'entity', 'direction'))
                if 'param' in item:
                    row['param'] = HIDDEN
                result[key].append(row)
    for key in ('sql', 'limit'):
        if key in record:
            result[key] = HIDDEN
    if 'sqlSource' in record:
        result['sqlSource'] = _locations(record['sqlSource'], _pick(record['sqlSource'], ('kind',)))
    if 'unresolved' in record:
        result['unresolved'] = [HIDDEN] if record['unresolved'] else []
    return result


def _transport_index(index):
    """Copy an allowlisted metadata projection, without traversing defaultValue.

    In particular, a diagnostic/expression/SQL/API annotation cannot bypass source
    redaction through the index. Unknown extension fields are not copied. Remote
    repository URLs are not copied either: they can contain userinfo credentials.
    """
    source = _pick(index['source'], ('commit', 'scanRoots', 'sourceRoots', 'testRoots', 'configFiles'))
    source['repo'] = '本地仓库'
    if 'lombokConfigs' in index['source']:
        source['lombokConfigs'] = [_pick(item, ('file', 'sha256')) for item in index['source']['lombokConfigs']]
    result = {'schemaVersion': index['schemaVersion'], 'source': source,
              'analyzer': _pick(index['analyzer'], ('name', 'version')),
              'nodes': [], 'edges': [], 'diagnostics': []}
    # Unresolved HTTP IDs can themselves contain raw annotation expressions and
    # defaults. Give those nodes opaque, deterministic identities everywhere.
    remap = {}
    for ordinal, node in enumerate(index['nodes']):
        if node['kind'] == 'entrypoint' and node.get('protocol') == 'http' and not node.get('pathResolved'):
            remap[node['id']] = 'http:' + node.get('httpMethod', 'UNRESOLVED') + ' ?{hidden-' + str(ordinal) + '}'
    for node in index['nodes']:
        item = _locations(node, _pick(node, (
            'id', 'kind', 'protocol', 'httpMethod', 'path', 'pathResolved', 'declaredPath', 'pathOrigin',
            'certainty', 'className', 'beanName', 'symbolKind', 'methodName', 'paramTypes',
            'paramTypesResolved', 'diagnosticOnly', 'sourceSet', 'name', 'valid', 'key',
            'dynamic', 'hasDefault', 'owner', 'declared', 'provider', 'adapter')))
        item['id'] = remap.get(node['id'], node['id'])
        if node['kind'] == 'config' and not CONFIG_KEY.fullmatch(node['key']):
            raise ValueError('Unsupported plugin configuration key')
        if node['id'] in remap:
            item['path'] = HIDDEN
            if 'declaredPath' in item:
                item['declaredPath'] = HIDDEN
        if node.get('protocol') == 'job':
            item.update(schedule=None, scheduleExplanation=HIDDEN)
        if 'description' in node:
            item['description'] = HIDDEN
        if 'basis' in node:
            item['basis'] = [{**_evidence(ev), 'snippet': HIDDEN} for ev in node['basis']]
        if 'interfaceHashes' in node:
            hashes = node['interfaceHashes']
            if not isinstance(hashes, list) or not hashes or not all(
                    isinstance(h, str) and re.fullmatch('[0-9a-f]{64}', h) for h in hashes):
                raise ValueError('Invalid interface fingerprint')
            item['interfaceHashes'] = list(hashes)
        if 'dataOperation' in node:
            item['dataOperation'] = _operation(node['dataOperation'])
        if 'unresolvedCalls' in node:
            item['unresolvedCalls'] = [{**_locations(call, _pick(call, ('category', 'filled', 'edgeIds'))),
                                        'expression': HIDDEN, 'reason': HIDDEN}
                                       for call in node['unresolvedCalls']]
        result['nodes'].append(item)
    for edge in index['edges']:
        item = _locations(edge, _pick(edge, (
            'from', 'to', 'kind', 'origin', 'certainty', 'mocked', 'async', 'trigger', 'rule',
            'operation', 'operations', 'resolution', 'candidates')))
        for key in ('from', 'to'):
            item[key] = remap.get(item[key], item[key])
        result['edges'].append(item)
    for diagnostic in index['diagnostics']:
        item = _locations(diagnostic, _pick(diagnostic, ('code', 'category', 'sourceMethod', 'filled', 'edgeIds')))
        item['message'] = HIDDEN
        for key in ('expression', 'reason'):
            if key in diagnostic:
                item[key] = HIDDEN
        result['diagnostics'].append(item)
    return result


def _masked(text):
    # Do not normalize CRLF or line counts: evidence remains snapshot-relative.
    return '/* ' + HIDDEN + ' */' + ''.join(re.findall(r'\r\n|\r|\n', text))


def redact_java_source(text):
    """Hide every comment, string, text block, character, number and boolean.

    This is presentation redaction, not Java analysis and not a secret detector.
    Java Unicode preprocessing is deliberately not emulated: any Unicode escape
    withholds the entire file, so escaped delimiters cannot defeat this lexer.
    """
    if re.search(r'\\u+[0-9a-fA-F]{4}', text):
        return _masked(text)
    out, i, length = [], 0, len(text)
    while i < length:
        start, char = i, text[i]
        if text.startswith('//', i):
            i += 2
            while i < length and text[i] not in '\r\n':
                i += 1
        elif text.startswith('/*', i):
            end = text.find('*/', i + 2)
            i = length if end < 0 else end + 2
        elif char in '\"\'':
            delimiter = '\"\"\"' if text.startswith('\"\"\"', i) else char
            i += len(delimiter)
            while i < length:
                if text[i] == '\\':
                    i = min(length, i + 2)
                elif text.startswith(delimiter, i):
                    i += len(delimiter)
                    break
                else:
                    i += 1
        elif char.isdigit() or (char == '.' and i + 1 < length and text[i + 1].isdigit()):
            i += 1
            while i < length and (text[i].isalnum() or text[i] in '._' or
                                  (text[i] in '+-' and text[i - 1] in 'eEpP')):
                i += 1
        elif char.isalpha() or char in '_$':
            i += 1
            while i < length and (text[i].isalnum() or text[i] in '_$'):
                i += 1
            token = text[start:i]
            out.append(_masked(token) if token in ('true', 'false', 'null') else token)
            continue
        else:
            out.append(char)
            i += 1
            continue
        out.append(_masked(text[start:i]))
    return ''.join(out)


def hide_configuration_defaults(text):
    """Keep placeholder keys, withhold their defaults (including nested ones)."""
    out, cursor = [], 0
    while True:
        start = text.find('${', cursor)
        if start < 0:
            out.append(text[cursor:])
            return ''.join(out)
        out.append(text[cursor:start])
        depth, end, colon = 1, start + 2, None
        while end < len(text) and depth:
            char = text[end]
            if char == '{': depth += 1
            elif char == '}': depth -= 1
            elif char == ':' and depth == 1 and colon is None: colon = end
            end += 1
        body_end = end - 1 if depth == 0 else end
        if colon is None:
            out.append('${' + hide_configuration_defaults(text[start + 2:body_end]) + ('}' if depth == 0 else ''))
        else:
            out.append(text[start:colon + 1] + HIDDEN + ''.join(re.findall(r'\r\n|\r|\n', text[colon + 1:body_end])) + ('}' if depth == 0 else ''))
        cursor = end


def _configuration_overlap(record, locations):
    refs = []
    if all(key in record for key in ('file', 'startLine', 'endLine')):
        refs.append(record)
    refs.extend(record[key] for key in ('evidence', 'declaredIn') if isinstance(record.get(key), dict))
    for key in ('declarations', 'definedIn', 'evidences'):
        refs.extend(record.get(key, []))
    return any(ev['startLine'] <= config['endLine'] and config['startLine'] <= ev['endLine']
               for ev in refs for config in locations.get(ev['file'], ()))


def _local_text(value, *, locations=None, configuration=False):
    if isinstance(value, str):
        return hide_configuration_defaults(_configuration_fragment(value, assignments=configuration, unstructured=configuration))
    if isinstance(value, list):
        return [_local_text(item, locations=locations, configuration=configuration) for item in value]
    if isinstance(value, dict):
        configuration = configuration or _configuration_overlap(value, locations or {})
        text_fields = {'expression', 'message', 'reason', 'snippet', 'description', 'sql', 'param', 'limit', 'unresolved'}
        return {key: _local_text(item, locations=locations, configuration=configuration and key in text_fields)
                for key, item in value.items() if key not in ('defaultValue', 'value', 'expr')}
    return value


def plugin_index(index, *, local_display=False, configuration_locations=None):
    """Default remains the AI bridge contract; readable output is local opt-in."""
    result = _transport_index(index)
    if not local_display:
        return result
    locations = configuration_locations if configuration_locations is not None else configuration_source_locations(index)
    ids = {}
    for original, item in zip(index['nodes'], result['nodes']):
        # Annotation defaults must never become identities or model input.
        if '${' not in original['id']:
            ids[item['id']] = original['id']
            item['id'] = original['id']
        for key in ('path', 'declaredPath', 'description'):
            if key in original and (key == 'description' or '${' not in original['id'] or '${' in original[key]):
                item[key] = _local_text(original[key], configuration=key == 'description' and _configuration_overlap(original, locations))
        if 'basis' in original:
            item['basis'] = [{**_evidence(ev), 'snippet': _local_text(ev.get('snippet', ''),
                configuration=_configuration_overlap(ev, locations))} for ev in original['basis']]
        if 'unresolvedCalls' in original:
            item['unresolvedCalls'] = [_local_text(_locations(call, _pick(call, (
                'expression', 'reason', 'category', 'filled', 'edgeIds'))), locations=locations) for call in original['unresolvedCalls']]
        if 'dataOperation' in original:
            operation = original['dataOperation']
            local_operation = item['dataOperation']
            for key in ('sql', 'limit', 'unresolved'):
                if key in operation:
                    local_operation[key] = _local_text(operation[key], locations=locations,
                        configuration=_configuration_overlap(operation, locations))
            for key in ('conditions', 'set', 'orderBy'):
                for source, target in zip(operation.get(key, []), local_operation.get(key, [])):
                    if 'param' in source:
                        target['param'] = _local_text(source['param'], locations=locations,
                            configuration=_configuration_overlap(operation, locations))
    for edge in result['edges']:
        for key in ('from', 'to'):
            edge[key] = ids.get(edge[key], edge[key])
    for original, item in zip(index['diagnostics'], result['diagnostics']):
        for key in ('message', 'expression', 'reason'):
            if key in original:
                item[key] = _local_text(original[key], configuration=_configuration_overlap(original, locations))
    return result


def configuration_source_locations(index):
    """Read positions only, never expr/value; these do not authorize file reads."""
    locations = {}
    config_files = set(index['source'].get('configFiles', []))
    for node in index['nodes']:
        if node['kind'] != 'config': continue
        refs = list(node.get('declarations', [])) + list(node.get('definedIn', []))
        config_files.update(ev['file'] for ev in node.get('definedIn', []) if not ev['file'].endswith('.java'))
        default = node.get('defaultValue')
        if isinstance(default, dict) and isinstance(default.get('evidence'), dict):
            refs.append(default['evidence'])
        for ev in refs:
            locations.setdefault(ev['file'], []).append(ev)
    for path in config_files:
        # Resource contents are never read; their diagnostic strings cannot be a
        # back door for values elsewhere in the same configuration file either.
        locations.setdefault(path, []).append({'file': path, 'startLine': 1, 'endLine': 2 ** 63 - 1})
    return locations


def _java_unicode_input(text):
    """Decode eligible Java Unicode escapes once, retaining original offsets."""
    decoded, offsets, i, backslashes, translated = [], [], 0, 0, False
    while i < len(text):
        start, char = i, text[i]
        eligible = translated or backslashes % 2 == 0
        escape = re.match(r'\\u+([0-9a-fA-F]{4})', text[i:]) if char == '\\' and eligible else None
        if escape:
            char = chr(int(escape[1], 16))
            i += len(escape[0])
        else:
            i += 1
        decoded.append(char)
        offsets.append((start, i))
        backslashes = backslashes + 1 if char == '\\' else 0
        translated = escape is not None
    return ''.join(decoded), offsets


def _java_tokens(text):
    """Token positions for masking, after Java's Unicode preprocessing."""
    offsets = None
    if re.search(r'\\u+[0-9a-fA-F]{4}', text):
        text, offsets = _java_unicode_input(text)
    tokens, i = [], 0
    token_pattern = re.compile(r'[\w$]+|::|==|!=|<=|>=|=>|.')
    while i < len(text):
        start = i
        if text[i].isspace():
            i += 1
            continue
        if text.startswith('//', i):
            while i < len(text) and text[i] not in '\r\n':
                i += 1
            continue
        if text.startswith('/*', i):
            end = text.find('*/', i + 2)
            i = len(text) if end < 0 else end + 2
            continue
        if text[i] in '\"\'':
            delimiter = '\"\"\"' if text.startswith('\"\"\"', i) else text[i]
            i += len(delimiter)
            while i < len(text):
                if text[i] == '\\':
                    i = min(len(text), i + 2)
                elif text.startswith(delimiter, i):
                    i += len(delimiter)
                    break
                else:
                    i += 1
        else:
            token = token_pattern.match(text, i)
            i = token.end()
        a, b = (offsets[start][0], offsets[i - 1][1]) if offsets else (start, i)
        tokens.append((a, b, text[start:i]))
    return tokens


def _configuration_spans(fragment, *, assignments=True):
    tokens = _java_tokens(fragment)
    spans, parens = [], 0
    for ordinal, (start, end, token) in enumerate(tokens):
        if token == '(':
            parens += 1
        elif token == ')':
            parens = max(0, parens - 1)
        elif assignments and token == '=' and parens == 0:
            depth, stop = 0, len(fragment)
            for a, b, value in islice(tokens, ordinal + 1, None):
                if depth == 0 and value in (';', ','):
                    stop = a
                    break
                if value in ('(', '{', '['): depth += 1
                elif value in (')', '}', ']'): depth -= 1
            spans.append((end, stop))
        elif token == 'getProperty' and ordinal + 1 < len(tokens) and tokens[ordinal + 1][2] == '(':
            # Preserve method declarations/signatures. Calls may be unresolved or
            # use a dynamic key; they still must not expose a config default.
            previous = tokens[ordinal - 1][2] if ordinal else ''
            if (previous and re.fullmatch(r'[\w$]+', previous) and previous not in ('return', 'yield', 'throw')) or previous == ']':
                continue
            depth, commas, closing = 0, [], None
            for a, b, value in islice(tokens, ordinal + 2, None):
                if value == ')' and depth == 0:
                    closing = a
                    break
                if value == ',' and depth == 0: commas.append(b)
                elif value in ('(', '{', '['): depth += 1
                elif value in (')', '}', ']'): depth -= 1
            if closing is not None and commas:
                default_start = commas[-1]
                default = fragment[default_start:closing].strip()
                if len(commas) > 1 or not default.endswith('.class'):
                    spans.append((default_start, closing))
    return spans


def _configuration_fragment(fragment, *, assignments=True, unstructured=False):
    # Known configuration expressions with no trustworthy value boundary are
    # withheld locally, not guessed public. Normal diagnostic text is untouched.
    if assignments and re.search(r'\\u+[0-9a-fA-F]{4}', fragment):
        return _masked(fragment)
    spans = _configuration_spans(fragment, assignments=assignments)
    if unstructured and not spans and '${' not in fragment and HIDDEN not in fragment:
        return _masked(fragment)
    # Prefer outer expression spans over nested lookup spans.
    out, cursor = [], 0
    for start, end in sorted(spans, key=lambda span: (span[0], -span[1])):
        if start < cursor: continue
        out.extend((fragment[cursor:start], ' ' + _masked(fragment[start:end])))
        cursor = end
    out.append(fragment[cursor:])
    return ''.join(out)


def redact_java_configuration(text, locations=()):
    """Local source keeps ordinary Java; only indexed config defaults are hidden.

    Configuration declarations/default constants are already analyzer facts. No
    source inference adds graph facts and no configuration file is opened.
    """
    lines = text.splitlines(keepends=True)
    covered = set()
    for ev in locations:
        covered.update(range(ev['startLine'] - 1, ev['endLine']))
    # Apply contiguous ranges once, retaining exact original newline sequences.
    start = 0
    while start < len(lines):
        if start not in covered:
            start += 1
            continue
        end = start + 1
        while end < len(lines) and end in covered: end += 1
        fragment = ''.join(lines[start:end])
        # Field/constant initializers, not unrelated Java literals/comments.
        fragment = _configuration_fragment(fragment)
        lines[start:end] = [fragment] + [''] * (end - start - 1)
        start = end
    return hide_configuration_defaults(_configuration_fragment(''.join(lines), assignments=False))


def _configuration_definitions(text):
    """Conservative named value regions, never a graph/symbol-resolution fact."""
    tokens = _java_tokens(text)
    values = [token[2] for token in tokens]
    pairs, stack = {}, []
    for i, value in enumerate(values):
        if value in ('(', '{', '['):
            stack.append(i)
        elif value in (')', '}', ']') and stack:
            opening = stack.pop()
            if values[opening] == {')': '(', '}': '{', ']': '['}[value]:
                pairs[opening] = i
    definitions = {}
    identifier = re.compile(r'[A-Za-z_$][\w$]*\Z')
    controls = {'if', 'for', 'while', 'switch', 'catch', 'synchronized', 'try'}
    for i, (start, end, value) in enumerate(tokens):
        if value == '=' and i and identifier.fullmatch(values[i - 1]):
            depth, stop = 0, len(text)
            for a, b, token in islice(tokens, i + 1, None):
                if depth == 0 and token in (';', ',', ')', '}'):
                    stop = a
                    break
                if token in ('(', '{', '['): depth += 1
                elif token in (')', '}', ']'): depth -= 1
            definitions.setdefault(('field', values[i - 1]), []).append((end, stop))
        elif value == '(' and i and identifier.fullmatch(values[i - 1]) and i in pairs:
            name, closing = values[i - 1], pairs[i]
            if name in controls or (i > 1 and values[i - 2] in ('.', 'new')):
                continue
            body = closing + 1
            if body < len(values) and values[body] == 'throws':
                while body < len(values) and values[body] not in ('{', ';', '='):
                    body += 1
            if body < len(values) and values[body] == '{':
                stop = tokens[pairs[body]][0] if body in pairs else len(text)
                definitions.setdefault(('method', name), []).append((tokens[body][1], stop))
    return definitions


def _configuration_references(expression):
    """Names alone intentionally fan out to every plausible local definition.

    Wildcard imports, shadowing, nested classes and overloads cannot make an
    actual default public merely because this display masker cannot resolve it.
    """
    values = [token[2] for token in _java_tokens(expression)]
    keywords = {'true', 'false', 'null', 'this', 'super', 'new', 'return', 'throw',
                'if', 'else', 'for', 'while', 'switch', 'case', 'break', 'continue',
                'try', 'catch', 'finally', 'instanceof', 'class', 'final', 'static',
                'public', 'private', 'protected', 'void', 'int', 'long', 'boolean',
                'short', 'byte', 'char', 'double', 'float', 'var'}
    result = set()
    for i, value in enumerate(values):
        if value in keywords or not re.fullmatch(r'[A-Za-z_$][\w$]*', value):
            continue
        called = i + 1 < len(values) and values[i + 1] == '('
        method_reference = i > 0 and values[i - 1] == '::'
        result.add(('method' if called or method_reference else 'field', value))
    return result


def _placeholder_default_references(text):
    # A default can be a Java constant concatenated between placeholder string
    # tokens, e.g. @Value("${key:" + Defaults.VALUE + "}").
    tokens = _java_tokens(text)
    result = set()
    for i, (start, end, value) in enumerate(tokens):
        if not value.startswith('"') or '${' not in value or ':' not in value:
            continue
        stop = end
        for a, b, part in islice(tokens, i, None):
            stop = b
            if '}' in part:
                break
        result.update(_configuration_references(text[start:stop]))
    return result


def _mask_configuration_regions(text, spans, *, explanation=False):
    # Merge ranges first: a method body may contain another referenced value.
    merged = []
    for start, end in sorted(set(spans)):
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(end, merged[-1][1]))
        else:
            merged.append((start, end))
    for start, end in reversed(merged):
        masked = _masked(text[start:end])
        if explanation:
            masked = masked.replace(HIDDEN, HIDDEN + '：配置默认值关联定义（保守遮蔽）', 1)
        text = text[:start] + ' ' + masked + text[end:]
    return text


def redact_java_configurations(sources, locations, *, with_locations=False):
    """Mask config expressions and all plausible named default definitions.

    Only already-authorized Java text participates. Ambiguous/nested/wildcard
    references mask matching-name value regions rather than guessing identity
    or exposing a possible default. Computed defaults mask matching method
    bodies, retaining signatures and exact original newline sequences. The walk
    visits each finite definition once; unrelated literals/comments stay intact.
    """
    definitions, pending = {}, set()
    for path, text in sources.items():
        for name, spans in _configuration_definitions(text).items():
            definitions.setdefault(name, []).extend((path, start, end) for start, end in spans)
        for start, end in _configuration_spans(text, assignments=False):
            pending.update(_configuration_references(text[start:end]))
        pending.update(_placeholder_default_references(text))
    for path, refs in locations.items():
        if path not in sources:
            continue
        lines = sources[path].splitlines(keepends=True)
        for ev in refs:
            fragment = ''.join(lines[ev['startLine'] - 1:ev['endLine']])
            for start, end in _configuration_spans(fragment):
                pending.update(_configuration_references(fragment[start:end]))
    visited, extra = set(), {}
    while pending:
        name = pending.pop()
        if name in visited:
            continue
        visited.add(name)
        for path, start, end in definitions.get(name, []):
            extra.setdefault(path, []).append((start, end))
            pending.update(_configuration_references(sources[path][start:end]) - visited)
    result = {}
    all_locations = {path: list(refs) for path, refs in locations.items()}
    for path, text in sources.items():
        line_ends = [match.end() for match in re.finditer(r'\r\n|\r|\n', text)]
        for start, end in extra.get(path, []):
            all_locations.setdefault(path, []).append({'file': path,
                'startLine': bisect_right(line_ends, start) + 1,
                'endLine': bisect_right(line_ends, max(start, end - 1)) + 1})
        text = _mask_configuration_regions(text, extra.get(path, []), explanation=True)
        result[path] = redact_java_configuration(text, locations.get(path, ()))
    return (result, all_locations) if with_locations else result
