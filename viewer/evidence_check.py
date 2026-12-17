"""T46d fail-closed, read-only verification of every indexed code-edge citation.

verify_evidence(index, repo_root, *, index_sha256=None) always reads pinned source
blobs. Reports are outputs, never authority. No corpus import/build/test executes.
"""
import argparse
from collections import defaultdict
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import re
import sys

from viewer.feature_verify import CommitSource, JavaRanges, _mask_java, _name

CHECKER_VERSION = '1.0.1'
TYPES = frozenset(('calls', 'accesses', 'handled_by', 'implemented_by',
                   'reads_config', 'exercises', 'registers', 'path_rule', 'job_rule'))
MAX_REPORT_BYTES = 2_000_000


def _json(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode('utf-8')


def _sha(value):
    return hashlib.sha256(value).hexdigest()


def _word(text, name):
    return bool(name and re.search(r'(?<![\w$])' + re.escape(name) + r'(?![\w$])', text))


def _without_comments(text):
    # Preserve string literals (keys/SQL/annotations), but never accept comments
    # as binding evidence. Java lexing validity is still checked by _mask_java.
    pattern = r'"""[\s\S]*?"""|"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'|//[^\n]*|/\*[\s\S]*?\*/'
    return re.sub(pattern, lambda m: ''.join('\n' if c == '\n' else ' ' for c in m.group()) if m.group().startswith(('//', '/*')) else m.group(), text)


def _method_name(node):
    name = node.get('methodName', node.get('name', ''))
    if name in ('<init>', '<constructor>'):
        return node.get('className', node.get('owner', '')).rsplit('.', 1)[-1].rsplit('$', 1)[-1]
    return name


def _refs(edge):
    refs = [edge.get('evidence')]
    if 'evidences' in edge:
        if not isinstance(edge['evidences'], list) or not edge['evidences']:
            raise ValueError('evidences must be a nonempty array when present')
        refs.extend(edge['evidences'])
    return refs


class EvidenceSource(CommitSource):
    def __init__(self, repo_root, commit):
        super().__init__(repo_root, commit)
        self.slices = {}
        self.lexers = {}
        self.verified_files = set()
        self.method_bounds = {}
        self.class_ranges = {}
        self.class_shapes = {}

    def read(self, name):
        text = super().read(name)
        if name not in self.verified_files:
            path = self.root / name
            current = self.root
            for part in name.split('/'):
                current /= part
                if current.is_symlink():
                    raise ValueError('working source path contains a symlink: ' + name)
            if not path.is_file() or path.read_bytes() != text.encode('utf-8'):
                raise ValueError('working source differs from indexed commit: ' + name)
            self.verified_files.add(name)
        return text

    def citation(self, ref):
        if not isinstance(ref, dict):
            raise ValueError('missing or malformed evidence reference')
        name = _name(ref.get('file'))
        start, end = ref.get('startLine'), ref.get('endLine')
        if (type(start) is not int or type(end) is not int or start < 1 or end < start):
            raise ValueError('evidence line range must be positive inclusive integers')
        text = self.read(name)
        lines = text.splitlines()
        if end > len(lines):
            raise ValueError('evidence line range extends beyond pinned source')
        return '\n'.join(lines[start - 1:end])

    def parser(self, name):
        if name not in self.lexers:
            self.lexers[name] = JavaRanges(self.read(name))
        return self.lexers[name]

    def declarations(self, name):
        """Member declarations, not invocations or annotation argument calls."""
        if name in self.slices:
            return self.slices[name]
        p = self.parser(name)
        class_bodies = {opening for _, opening, _, _ in p.classes}
        result = []
        for i, (token, _, _) in enumerate(p.tokens[:-1]):
            if not re.fullmatch(r'[\w$]+', token) or p.tokens[i + 1][0] != '(':
                continue
            parent = p.parent[i]
            if parent not in class_bodies or p.pdepth[i] != p.pdepth[parent]:
                continue
            header = p._header(i)
            if i <= header or p.tokens[i - 1][0] in ('.', '@', 'new', 'return', 'throw'):
                continue
            if any(t in ('=', 'return', 'throw', 'new', '->') and p.pdepth[k] == p.pdepth[i]
                   for k, (t, _, _) in enumerate(p.tokens[header:i], header)):
                continue
            end = p.pairs[i + 1] + 1
            while end < len(p.tokens) and not (p.pdepth[end] == p.pdepth[i]
                                              and p.tokens[end][0] in ('{', ';', '=', '}')):
                end += 1
            if end >= len(p.tokens) or p.tokens[end][0] not in ('{', ';'):
                continue
            owner = next(c[3] for c in p.classes if c[1] == parent)
            result.append({'name': token, 'line': p.line(i), 'header': p.line(header),
                           'end': p.line(p.pairs[end] if p.tokens[end][0] == '{' else end),
                           'owner': owner, 'nameToken': i,
                           'bodyToken': end if p.tokens[end][0] == '{' else None})
        self.slices[name] = result
        return result

    def range(self, node):
        if node.get('id') in self.method_bounds:
            return self.method_bounds[node['id']]
        # feature_verify treats test nodes as entities; evidence checking must
        # resolve the exact test method, never accept another test in its class.
        method_node = {**node, 'kind': 'symbol', 'symbolKind': 'method'} if node.get('kind') == 'test' else node
        bounds = super().range(method_node)
        if '$anonymous$' in node.get('className', ''):
            named, anonymous = node['className'].split('$anonymous$', 1)
            enclosing = anonymous.split('$', 1)[0]
            start, end = self.class_range(bounds['file'], named)
            outers = [d for d in self.declarations(bounds['file'])
                      if d['name'] == enclosing and d['owner'] == named.rsplit('.', 1)[-1]
                      and start <= d['header'] < bounds['startLine'] < bounds['endLine'] <= d['end'] <= end]
            p = self.parser(bounds['file'])
            callbacks = []
            for i, (token, _, _) in enumerate(p.tokens):
                if token != _method_name(node) or p.line(i) < bounds['startLine'] or p.line(i) > bounds['endLine']:
                    continue
                parent = p.parent[i]
                if parent is None or not parent or p.tokens[parent - 1][0] != ')':
                    continue
                opening = p._opening(parent - 1)
                if opening is None or opening < 2 or p.tokens[opening - 2][0] != 'new':
                    continue
                if p.line(p._header(i)) == bounds['startLine'] and p.line(p.pairs[parent]) >= bounds['endLine']:
                    callbacks.append(i)
            if len(outers) != 1 or len(callbacks) != 1:
                raise ValueError('anonymous callback is not bound to its exact enclosing class/method')
        elif node.get('className'):
            _, class_body, _, _ = self.class_tokens(bounds['file'], node['className'])
            p = self.parser(bounds['file'])
            candidates = [d for d in self.declarations(bounds['file'])
                          if d['name'] == _method_name(node)
                          and p.parent[d['nameToken']] == class_body
                          and d['header'] == bounds['startLine'] and d['end'] == bounds['endLine']]
            if len(candidates) != 1:
                raise ValueError('indexed source method belongs to a different class')
        self.method_bounds[node['id']] = bounds
        return bounds

    def in_method(self, node, ref):
        bounds = self.range(node)
        if (ref['file'] != bounds['file'] or ref['startLine'] < bounds['startLine']
                or ref['endLine'] > bounds['endLine']):
            raise ValueError('citation is not inside its indexed source method')

    def class_range(self, file, qualified):
        if (file, qualified) in self.class_ranges:
            return self.class_ranges[(file, qualified)]
        p = self.parser(file)
        package = re.search(r'\bpackage\s+([\w.]+)\s*;', _mask_java(self.read(file)))
        package = package.group(1) if package else ''
        candidates = []
        for start, opening, close, name in p.classes:
            owners = [c for c in p.classes if c[1] < opening < c[2]]
            owners.sort(key=lambda c: c[1])
            actual = '.'.join([c[3] for c in owners] + [name])
            if qualified.replace('$', '.') == (package + '.' if package else '') + actual:
                candidates.append((p.line(start), p.line(close)))
                self.class_shapes[(file, qualified)] = (start, opening, close, name)
        if len(candidates) != 1:
            raise ValueError('expected class is not uniquely declared in cited source')
        self.class_ranges[(file, qualified)] = candidates[0]
        return candidates[0]

    def class_tokens(self, file, qualified):
        self.class_range(file, qualified)
        return self.class_shapes[(file, qualified)]

    def class_header(self, file, qualified):
        start, opening, _, _ = self.class_tokens(file, qualified)
        p = self.parser(file)
        return self.read(file)[p.tokens[start][1]:p.tokens[opening][1]]

    def class_text(self, file, qualified):
        a, b = self.class_range(file, qualified)
        return '\n'.join(self.read(file).splitlines()[a - 1:b])


def _entity_table(source, node, table):
    entity = node.get('dataOperation', {}).get('entity')
    if not isinstance(entity, str) or not entity:
        raise ValueError('data operation has no entity binding')
    table_ref = table.get('evidence')
    annotation = _without_comments(source.citation(table_ref))
    text = _without_comments(source.class_header(table_ref['file'], entity))
    start, opening, _, _ = source.class_tokens(table_ref['file'], entity)
    p = source.parser(table_ref['file'])
    pattern = r'@TableName\s*\(\s*(?:value\s*=\s*)?["\']' + re.escape(table.get('name', '')) + r'["\']'
    if (not re.search(pattern, annotation) or not re.search(pattern, text)
            or not (p.line(start) <= table_ref['startLine'] <= table_ref['endLine'] <= p.line(opening))):
        raise ValueError('target table is not declared by the bound entity own @TableName header')
    return entity.rsplit('.', 1)[-1].rsplit('$', 1)[-1]


def _simple_root(p, index, *, allow_super=False):
    """Full-file token context: bare root or this.root, never a dotted suffix."""
    if index and p.tokens[index - 1][0] == '.':
        allowed = ('this', 'super') if allow_super else ('this',)
        if index < 2 or p.tokens[index - 2][0] not in allowed:
            return None
        if index >= 3 and p.tokens[index - 3][0] == '.':
            return None
        return p.tokens[index - 2][0]
    if index and p.tokens[index - 1][0] in ('@', ':'):
        return None
    return 'bare'


def _bound_field_use(source, caller, ref, name, declaration_line):
    p = source.parser(ref['file'])
    for i, (token, _, _) in enumerate(p.tokens):
        if token != name or not (ref['startLine'] <= p.line(i) <= ref['endLine']):
            continue
        root = _simple_root(p, i)
        if root is None or (i + 1 < len(p.tokens) and p.tokens[i + 1][0] == '('):
            continue
        binding = _receiver_binding(source, caller, ref, name, fields_only=root == 'this')
        if binding and binding['field'] and binding['line'] == declaration_line:
            return True
    return False


def _receiver_binding(source, caller, ref, receiver, *, fields_only=False):
    """Resolve a simple field/local/parameter in the cited method's lexical scope."""
    file = ref['file']
    p = source.parser(file)
    bounds = source.range(caller)
    method_lines = (bounds['startLine'], bounds['endLine'])
    _, class_body, _, _ = source.class_tokens(file, caller.get('className', ''))
    candidates = []
    for i, (token, _, _) in enumerate(p.tokens[1:-1], 1):
        if token != receiver or p.line(i) > ref['startLine']:
            continue
        before, after = p.tokens[i - 1][0], p.tokens[i + 1][0]
        if not re.fullmatch(r'[\w$]+', before) or before in ('return', 'throw', 'new') or after not in (';', '=', ',', ')'):
            continue
        parent = p.parent[i]
        is_field = parent == class_body and p.pdepth[i] == p.pdepth[class_body]
        in_method = method_lines[0] <= p.line(i) <= method_lines[1]
        scope_live = parent is not None and parent in p.pairs and p.line(p.pairs[parent]) >= ref['endLine']
        if is_field:
            candidates.append((0, p.line(i), before))
        elif in_method and scope_live and not fields_only:
            candidates.append((1, p.line(i), before))
    if not candidates:
        return None
    local, line, type_name = max(candidates)
    return {'type': type_name, 'line': line, 'field': not local}


def _receiver_type(source, caller, ref, receiver):
    return (_receiver_binding(source, caller, ref, receiver) or {}).get('type')


def _type_resolves(text, simple, qualified):
    """Single-type imports take precedence over a same-package candidate."""
    masked = _mask_java(text)
    imports = {m.group(1) for m in re.finditer(r'\bimport\s+(?!static\b)([\w.$]+)\s*;', masked)
               if m.group(1).rsplit('.', 1)[-1].rsplit('$', 1)[-1] == simple}
    normalized = qualified.replace('$', '.')
    if imports:
        return len(imports) == 1 and next(iter(imports)).replace('$', '.') == normalized
    package = re.search(r'\bpackage\s+([\w.]+)\s*;', masked)
    expected = ((package.group(1) + '.') if package else '') + simple
    return expected == normalized


def _property_path(source, file, qualified, parts, declaration_line):
    p = source.parser(file)
    current = qualified
    for position, part in enumerate(parts):
        field_name = re.sub(r'[-_]([a-z])', lambda m: m.group(1).upper(), part)
        _, body, _, _ = source.class_tokens(file, current)
        found = [(p.tokens[i - 1][0], p.line(i)) for i, (token, _, _) in enumerate(p.tokens)
                 if i and i + 1 < len(p.tokens) and token == field_name
                 and p.parent[i] == body and p.pdepth[i] == p.pdepth[body]
                 and p.tokens[i + 1][0] in (';', '=')]
        if len(found) != 1:
            return False
        type_name, line = found[0]
        if position == len(parts) - 1:
            return line == declaration_line
        current = qualified + '$' + type_name
    return False


def _getter_roots(source, ref, chain):
    p = source.parser(ref['file'])
    masked = _mask_java(source.read(ref['file']))
    for i, (token, _, end) in enumerate(p.tokens):
        if not (ref['startLine'] <= p.line(i) <= ref['endLine']) or not re.fullmatch(r'[\w$]+', token):
            continue
        root = _simple_root(p, i)
        if root is None:
            continue
        match = re.match(r'\s*\.\s*' + chain, masked[end:])
        if match and masked.count('\n', 0, end + match.end()) + 1 <= ref['endLine']:
            yield token, root


def _getter_config(source, target, text, caller, ref):
    key = target.get('key', '')
    for decl in target.get('declarations', []):
        fragment = _without_comments(source.citation(decl))
        if '@Value' in fragment:
            # An annotation-only index anchor binds only the immediately following
            # field, never an arbitrary matching field elsewhere in the file.
            lines = source.read(decl['file']).splitlines()
            fragment = _without_comments('\n'.join(lines[decl['startLine'] - 1:decl['endLine'] + 3]))
        # @Value field injection is checked as an exact placeholder + actual field.
        for m in re.finditer(r'@Value\s*\(\s*"\$\{([^}:]+)(?::[^}]*)?\}"\s*\)\s*(?:private|protected|public)?\s*[\w<>.?]+\s+(\w+)', fragment, re.S):
            field_line = decl['startLine'] + fragment[:m.start(2)].count('\n')
            if (m.group(1) == key and caller.get('evidence', {}).get('file') == decl['file']
                    and _bound_field_use(source, caller, ref, m.group(2), field_line)):
                return True
        field = re.search(r'\b(?:private|protected|public)\s+(?:final\s+)?[\w<>.?]+\s+(\w+)\s*(?:=|;)', _mask_java(fragment))
        if not field:
            continue
        declaration_line = decl['startLine'] + fragment[:field.start(1)].count('\n')
        field = field.group(1)
        full = _without_comments(source.read(decl['file']))
        prefix = re.search(r'@ConfigurationProperties\s*\(\s*(?:prefix\s*=\s*)?"([\w.-]+)"', full)
        if not prefix:
            continue
        tail = key.removeprefix(prefix.group(1) + '.')
        if tail == key:
            continue
        parts = tail.split('.')
        camel = lambda value: re.sub(r'[-_]([a-z])', lambda m: m.group(1).upper(), value)
        if camel(parts[-1]) != field:
            continue
        getters = ['get' + camel(part)[0].upper() + camel(part)[1:] for part in parts]
        if len(parts) > 1:
            # Nested key must follow the exact root property, not an unrelated prefix getter.
            root_field = camel(parts[0])
            if not re.search(r'\b' + re.escape(root_field) + r'\s*(?:=|;)', _mask_java(full)):
                continue
        chain = r'\s*\.\s*'.join(re.escape(g) + r'\s*\(\s*\)' for g in getters)
        for receiver, root in _getter_roots(source, ref, chain):
            properties = re.search(r'@ConfigurationProperties\b[\s\S]*?\bclass\s+(\w+)', full)
            if not properties:
                continue
            property_class = properties.group(1)
            caller_file = caller.get('evidence', {}).get('file')
            if not caller_file:
                continue
            caller_source = _mask_java(source.read(caller_file))
            binding = _receiver_binding(source, caller, ref, receiver, fields_only=root == 'this')
            if binding and binding['type'] == property_class:
                # Simple type names must resolve to this exact properties class.
                pkg = re.search(r'\bpackage\s+([\w.]+)\s*;', _mask_java(full))
                qualified = (pkg.group(1) + '.' if pkg else '') + property_class
                if (_type_resolves(caller_source, property_class, qualified)
                        and _property_path(source, decl['file'], qualified, parts, declaration_line)):
                    return True
    return False


def _local_wrapper(source, node, ref, entity, code):
    """Follow a cited CRUD argument to its typed local, in this method only.

    Never accept an entity mention elsewhere in the file or another method. A
    reassignment after the typed initializer makes this small proof fail closed.
    """
    bounds = source.range(node)
    prior = '\n'.join(source.read(ref['file']).splitlines()[bounds['startLine'] - 1:ref['startLine'] - 1])
    prior = _mask_java(prior)
    pattern = (r'\b(?:LambdaQueryWrapperX?|LambdaUpdateWrapper|QueryWrapperX?)\s*<\s*'
               + re.escape(entity) + r'\s*>\s+(\w+)\s*=\s*new\s+'
               r'(?:LambdaQueryWrapperX?|LambdaUpdateWrapper|QueryWrapperX?)\s*<\s*(?:'
               + re.escape(entity) + r')?\s*>\s*\(')
    for match in re.finditer(pattern, prior):
        variable = match.group(1)
        rest = prior[match.end():]
        if (re.search(r'\b' + re.escape(variable) + r'\s*=(?!=)', rest)
                or re.search(r'\b[\w<>.?]+\s+' + re.escape(variable) + r'\s*(?:=|;)', rest)):
            continue
        declaration_line = bounds['startLine'] + prior[:match.start()].count('\n')
        p = source.parser(ref['file'])
        scopes = [p.parent[i] for i, (token, _, _) in enumerate(p.tokens)
                  if token == variable and p.line(i) == declaration_line]
        if not any(scope in p.pairs and p.line(p.pairs[scope]) >= ref['endLine'] for scope in scopes):
            continue
        if re.search(r'\b(?:select\w*|update\w*|delete\w*|insert)\s*\(\s*'
                     r'(?:(?:null|\w+)\s*,\s*)*' + re.escape(variable) + r'\s*[,)]', code):
            return True
    return False


def _callback_argument(p, arrow):
    containers = [opening for opening, close in p.pairs.items()
                  if p.tokens[opening][0] == '(' and opening < arrow < close
                  and p.parent[opening] == p.parent[arrow]]
    if not containers:
        return False
    opening = max(containers)
    if p.tokens[arrow - 1][0] == ')':
        parameter_start = p._opening(arrow - 1)
    elif re.fullmatch(r'[\w$]+', p.tokens[arrow - 1][0]):
        parameter_start = arrow - 1
    else:
        return False
    if parameter_start is None or parameter_start <= opening:
        return False
    preceding = parameter_start - 1
    if (preceding != opening and not (p.tokens[preceding][0] == ','
            and p.parent[preceding] == p.parent[arrow]
            and p.pdepth[preceding] == p.pdepth[arrow])):
        return False
    name = opening - 1
    if name < 0 or not re.fullmatch(r'[\w$]+', p.tokens[name][0]):
        return False
    if p.tokens[name][0] in ('if', 'for', 'while', 'switch', 'synchronized', 'catch', 'try'):
        return False
    root = name
    while root >= 2 and p.tokens[root - 1][0] == '.' and re.fullmatch(r'[\w$]+', p.tokens[root - 2][0]):
        root -= 2
    return not root or p.tokens[root - 1][0] != 'new'


def _lambda_regions(p, body):
    if not hasattr(p, '_evidence_lambda_regions'):
        p._evidence_lambda_regions = {}
    if body in p._evidence_lambda_regions:
        return p._evidence_lambda_regions[body]
    regions = []
    for arrow in range(body + 1, p.pairs[body]):
        if p.tokens[arrow][0] != '->':
            continue
        if p.tokens[arrow + 1][0] == '{':
            end = p.pairs[arrow + 1]
        else:
            end = p.pairs[body]
            for j in range(arrow + 1, end):
                if (p.parent[j] == p.parent[arrow] and p.pdepth[j] <= p.pdepth[arrow]
                        and p.tokens[j][0] in (',', ';', ')', '}')):
                    end = j
                    break
        regions.append((arrow, end, _callback_argument(p, arrow)))
    p._evidence_lambda_regions[body] = regions
    return regions


def _direct_helper_calls(source, node, bounds, name):
    p = source.parser(bounds['file'])
    declarations = source.declarations(bounds['file'])
    owners = [d for d in declarations if d['name'] == node.get('methodName')
              and d['header'] == bounds['startLine'] and d['end'] == bounds['endLine']]
    if len(owners) != 1 or owners[0]['bodyToken'] is None:
        return []
    body = owners[0]['bodyToken']
    declaration_tokens = {d['nameToken'] for d in declarations}
    lambdas = _lambda_regions(p, body)
    class_bodies = {c[1] for c in p.classes}
    roots = []
    for i in range(body + 1, p.pairs[body]):
        if (p.tokens[i][0] != name or p.tokens[i + 1][0] != '('
                or i in declaration_tokens):
            continue
        if any(arrow < i < end and not argument for arrow, end, argument in lambdas):
            continue
        root = _simple_root(p, i, allow_super=True)
        if root is None:
            continue
        scope, nested_class = p.parent[i], False
        while scope is not None and scope != body:
            if scope in class_bodies:
                nested_class = True
                break
            if scope and p.tokens[scope - 1][0] == '->' and not _callback_argument(p, scope - 1):
                nested_class = True
                break
            if scope and p.tokens[scope - 1][0] == ')':
                opening = p._opening(scope - 1)
                # Only control-flow blocks can keep execution in this method.
                # Constructor/anonymous and nested-method bodies are deferred,
                # regardless of qualified/generic syntax before their parens.
                controls = ('if', 'for', 'while', 'switch', 'synchronized', 'catch', 'try')
                if opening is None or not opening or p.tokens[opening - 1][0] not in controls:
                    nested_class = True
                    break
            scope = p.parent[scope]
        if scope == body and not nested_class:
            roots.append(root)
    return roots


def _exercise_context(source, node, ref):
    try:
        source.in_method(node, ref)
        return
    except ValueError:
        pass
    # Test exercises may expand a directly invoked inherited helper. Prove the
    # helper declaration, exact extends binding, and invocation independently.
    helpers = [d for d in source.declarations(ref['file'])
               if d['header'] <= ref['startLine'] <= ref['endLine'] <= d['end']]
    if len(helpers) != 1:
        raise ValueError('exercise citation is neither inside source test nor one proven helper')
    helper = helpers[0]
    bounds = source.range(node)
    test_file = source.read(bounds['file'])
    test_class = source.class_header(bounds['file'], node.get('className', ''))
    helper_file = source.read(ref['file'])
    package = re.search(r'\bpackage\s+([\w.]+)\s*;', _mask_java(helper_file))
    qualified = (package.group(1) + '.' if package else '') + helper['owner']
    source.class_text(ref['file'], qualified)
    same_class = node.get('className') == qualified
    inherited = re.search(r'\bextends\s+([\w.$]+)', _mask_java(test_class))
    base = inherited.group(1) if inherited else None
    resolved = (base == qualified or (base == helper['owner']
                and _type_resolves(test_file, helper['owner'], qualified)))
    if not same_class and not resolved:
        raise ValueError('exercise helper is not in source test class or proven superclass')
    calls = _direct_helper_calls(source, node, bounds, helper['name'])
    if not same_class:
        header = '\n'.join(helper_file.splitlines()[helper['header'] - 1:helper['line']])
        overrides = [d for d in source.declarations(bounds['file'])
                     if d['name'] == helper['name'] and d['owner'] == node['className'].rsplit('.', 1)[-1]]
        if _word(_mask_java(header), 'private') or (overrides and 'super' not in calls):
            raise ValueError('cited inherited helper is private or shadowed by source class')
    if not calls:
        raise ValueError('source test has no direct lexical invocation of the cited helper')


def _interface_proof(source, edge, entry, handler, ref):
    proof = edge['interfaceMappings']
    if not isinstance(proof, list) or not proof or ref not in entry.get('declarations', []):
        raise ValueError('missing implementation or interface declaration')
    for item in proof:
        location = item['evidence']
        text = _mask_java(_without_comments(source.citation(location)))
        if location not in entry['declarations']:
            raise ValueError('interface citation not bound to entry')
        file = location['file']
        start, body, _, _ = source.class_tokens(file, item['owner'])
        parser = source.parser(file)
        declarations = [i for i in range(start, body - 1) if parser.tokens[i][0] == 'interface'
                        and parser.tokens[i + 1][0] == item['owner'].split('.')[-1]]
        if len(declarations) != 1:
            raise ValueError('mapping owner is not an interface')
        scope = item['scope']
        annotation = {'type': 'RequestMapping', 'method': '(?:Get|Post|Put|Delete|Patch|Request)Mapping',
                      'parameter': '(?:RequestBody|RequestHeader|PathVariable|RequestParam)'}[scope]
        if not re.search(r'@(?:org\.springframework\.web\.bind\.annotation\.)?' + annotation + r'\b', text):
            raise ValueError('interface annotation missing')
        if scope == 'type':
            if not parser.line(start) <= location['startLine'] <= location['endLine'] <= parser.line(declarations[0]):
                raise ValueError('annotation outside interface header')
        elif not any(d['name'] == _method_name(handler) and parser.parent[d['nameToken']] == body
                     and d['header'] <= location['startLine'] <= location['endLine'] <= d['end']
                     and (scope == 'parameter' or location['endLine'] <= d['line'])
                     for d in source.declarations(file)):
            raise ValueError('annotation outside matching interface method')


def _check_reference(source, edge, a, b, ref):
    raw = _without_comments(source.citation(ref))
    code = _mask_java(raw)
    kind = edge['kind']
    method = lambda node: node.get('kind') == 'data_operation' or (node.get('kind') == 'symbol' and node.get('symbolKind', 'method') == 'method')
    valid = {
        'calls': method(a) and method(b),
        'accesses': method(a) and b.get('kind') == 'table',
        'handled_by': a.get('kind') == 'entrypoint' and method(b),
        'implemented_by': method(a) and method(b),
        'reads_config': method(a) and b.get('kind') == 'config',
        'exercises': a.get('kind') == 'test' and method(b),
        'registers': method(a) and (method(b) or b.get('symbolKind') in ('class', 'interface')),
        'path_rule': a.get('kind') == 'entrypoint' and b.get('kind') == 'rule',
        'job_rule': a.get('kind') == 'entrypoint' and b.get('kind') == 'rule',
    }
    if not valid.get(kind):
        raise ValueError('edge endpoint kinds do not match evidence rule: ' + kind)
    if kind in ('calls', 'reads_config', 'registers'):
        source.in_method(a, ref)
    if kind == 'exercises':
        _exercise_context(source, a, ref)
    if kind in ('calls', 'exercises'):
        name = _method_name(b)
        if not _word(code, name):
            raise ValueError('cited range does not contain target method token: ' + str(name))
    elif kind == 'accesses':
        if b.get('kind') != 'table':
            raise ValueError('accesses target must be a table')
        entity = _entity_table(source, a, b)
        if a.get('kind') == 'data_operation':
            if not _word(code, _method_name(a)):
                raise ValueError('data-operation citation lacks its called method name')
        else:
            source.in_method(a, ref)
            sql_table = bool(re.search(r'\b(?:from|join|update|into)\s+[`"\[]?' + re.escape(b['name']) + r'(?![\w$])', raw, re.I))
            if not _word(code, entity) and not sql_table and not _local_wrapper(source, a, ref, entity, code):
                raise ValueError('Mapper citation lacks bound entity, SQL table, or proven typed local CRUD argument')
    elif kind in ('handled_by', 'implemented_by'):
        declarations = source.declarations(ref['file'])
        if kind == 'handled_by':
            candidates = [d for d in declarations if ref['startLine'] <= d['line'] < ref['startLine'] + 20]
        else:
            candidates = [d for d in declarations if ref['startLine'] <= d['line'] <= ref['endLine']]
        candidates.sort(key=lambda d: d['line'])
        if not candidates or candidates[0]['name'] != _method_name(b):
            raise ValueError('first method declaration does not match target within allowed range')
        _, class_body, _, _ = source.class_tokens(ref['file'], b.get('className', ''))
        if source.parser(ref['file']).parent[candidates[0]['nameToken']] != class_body:
            raise ValueError('method declaration belongs to a different fully qualified target class')
        target_ref = b.get('evidence', {})
        if target_ref.get('file') != ref['file'] or not (target_ref.get('startLine', 0) <= candidates[0]['line'] <= target_ref.get('endLine', 0)):
            raise ValueError('method declaration does not belong to indexed target source range')
        if kind == 'handled_by' and 'interfaceMappings' in edge:
            _interface_proof(source, edge, a, b, ref)
        if kind == 'implemented_by' and _method_name(a) != _method_name(b):
            raise ValueError('interface and implementation method names differ')
    elif kind == 'reads_config':
        if b.get('kind') != 'config':
            raise ValueError('reads_config target must be config')
        if not _word(raw, b.get('key')) and not _getter_config(source, b, raw, a, ref):
            raise ValueError('citation lacks config key or proven bound property getter/field')
    elif kind == 'registers':
        callback = b.get('callbackType')
        if not callback and b.get('symbolKind') in ('class', 'interface'):
            callback = b.get('className', '').rsplit('.', 1)[-1]
        if not _word(code, _method_name(b)) and not _word(code, callback):
            raise ValueError('citation lacks registered target method or callback type')
    elif kind in ('path_rule', 'job_rule'):
        # These are code-backed framework-rule edges too; validate every basis,
        # and tie the citation to the source entry rather than trusting valid:true.
        if a.get('kind') != 'entrypoint' or b.get('kind') != 'rule':
            raise ValueError('framework rule edge has invalid endpoints')
        declarations = a.get('declarations', [])
        if ref not in declarations and ref != a.get('declaredIn'):
            raise ValueError('framework citation does not bind the source entry declaration')
        if kind == 'path_rule' and not re.search(r'@(?:Get|Post|Put|Delete|Patch|Request)Mapping\b', code):
            raise ValueError('path_rule citation lacks request mapping annotation')
        if kind == 'job_rule' and not re.search(r'@(?:Component|Service)\b', code):
            raise ValueError('job_rule citation lacks component annotation')
        basis = b.get('basis')
        if not isinstance(basis, list) or not basis:
            raise ValueError('framework rule has no source basis')
        for item in basis:
            fragment = source.citation(item)
            snippet = item.get('snippet')
            if not isinstance(snippet, str) or not snippet or snippet not in fragment:
                raise ValueError('framework rule source basis snippet mismatch')
    else:
        raise ValueError('unsupported code edge type: ' + str(kind))


def verify_evidence(index, repo_root, *, index_sha256=None):
    """Return a fresh JSON report for ALL edges and ALL evidence/evidences refs.

    index_sha256 optionally identifies the raw index bytes; index.contentSha256
    is always independently computed from the in-memory value actually checked.
    No existing report, flag, or per-edge validity declaration is trusted.
    """
    failures, errors, counts = [], [], defaultdict(lambda: {'total': 0, 'passed': 0, 'failed': 0, 'references': 0})
    source = None
    if not isinstance(index, dict):
        index = {}
        errors.append('index must be an object')
    nodes = {}
    raw_nodes = index.get('nodes', [])
    if not isinstance(raw_nodes, list):
        raw_nodes = []
        errors.append('nodes must be an array')
    for node in raw_nodes:
        if not isinstance(node, dict) or not isinstance(node.get('id'), str) or node['id'] in nodes:
            errors.append('invalid or duplicate node id')
        else:
            nodes[node['id']] = node
    edges = index.get('edges')
    if not isinstance(edges, list) or not edges:
        errors.append('edges must be a nonempty array')
        edges = edges if isinstance(edges, list) else []
    source_metadata = index.get('source')
    analyzer_metadata = index.get('analyzer', {})
    if not isinstance(source_metadata, dict):
        source_metadata = {}
        errors.append('source must be an object')
    if not isinstance(analyzer_metadata, dict):
        analyzer_metadata = {}
        errors.append('analyzer must be an object')
    try:
        source = EvidenceSource(repo_root, source_metadata.get('commit'))
    except (ValueError, OSError) as exc:
        errors.append(str(exc))
    supporting = {'total': 0, 'passed': 0, 'failed': 0}
    for node in raw_nodes:
        if not isinstance(node, dict):
            continue
        for key in ('evidence', 'declaredIn', 'declarations'):
            if key not in node:
                continue
            refs = node[key] if key == 'declarations' else [node[key]]
            if not isinstance(refs, list):
                refs = [None]
            for ref in refs:
                supporting['total'] += 1
                try:
                    if source is None:
                        raise ValueError('indexed source unavailable')
                    source.citation(ref)
                    supporting['passed'] += 1
                except (ValueError, OSError, TypeError, KeyError) as exc:
                    supporting['failed'] += 1
                    errors.append('node ' + str(node.get('id')) + ' ' + key + ': ' + str(exc))
    for pos, edge in enumerate(edges):
        e = edge if isinstance(edge, dict) else {}
        kind = e.get('kind') if isinstance(e.get('kind'), str) else '<invalid>'
        row = counts[kind]
        row['total'] += 1
        problems = []
        refs = []
        try:
            refs = _refs(e)
        except ValueError as exc:
            refs = [e.get('evidence')]
            problems.append({'evidence': e.get('evidence'), 'reason': str(exc)})
        row['references'] += len(refs)
        for ref in refs:
            try:
                if source is None:
                    raise ValueError('indexed source unavailable')
                if kind not in TYPES:
                    raise ValueError('unsupported code edge type: ' + kind)
                if e.get('from') not in nodes or e.get('to') not in nodes:
                    raise ValueError('edge endpoint is absent from index')
                _check_reference(source, e, nodes[e['from']], nodes[e['to']], ref)
            except (ValueError, OSError, TypeError, KeyError, AttributeError, IndexError) as exc:
                problems.append({'evidence': ref, 'reason': str(exc)})
        if problems:
            row['failed'] += 1
            failures.append({'edgeIndex': pos, 'edgeId': e.get('id', 'sha256:' + _sha(_json(e))),
                             'type': kind, 'from': e.get('from'), 'to': e.get('to'),
                             'evidence': e.get('evidence'), 'code': 'evidence_mismatch',
                             'reasons': problems})
        else:
            row['passed'] += 1
    totals = {key: sum(v[key] for v in counts.values()) for key in ('total', 'passed', 'failed', 'references')}
    totals['byType'] = dict(sorted(counts.items()))
    totals['supportingReferences'] = supporting
    for group, kinds in (('code', TYPES - {'path_rule', 'job_rule'}), ('rule', {'path_rule', 'job_rule'})):
        totals[group] = {key: sum(v[key] for kind, v in counts.items() if kind in kinds)
                         for key in ('total', 'passed', 'failed', 'references')}
    access_kinds = defaultdict(lambda: {'total': 0, 'passed': 0, 'failed': 0})
    failed_positions = {f['edgeIndex'] for f in failures}
    for pos, edge in enumerate(edges):
        if isinstance(edge, dict) and edge.get('kind') == 'accesses':
            node = nodes.get(edge.get('from'), {}) if isinstance(edge.get('from'), str) else {}
            group = 'data_operation' if node.get('kind') == 'data_operation' else 'mapper_method'
            access_kinds[group]['total'] += 1
            access_kinds[group]['failed' if pos in failed_positions else 'passed'] += 1
    totals['accessesByKind'] = dict(access_kinds)
    files = [{'file': name, 'sha256': _sha(text.encode('utf-8'))} for name, text in sorted(source.files.items())] if source else []
    if source:
        for name in list(source.files):
            source.verified_files.discard(name)
            try:
                source.read(name)
            except (ValueError, OSError) as exc:
                errors.append(str(exc))
    report = {'schemaVersion': 1, 'checkerVersion': CHECKER_VERSION,
              'checkedAt': datetime.now(timezone.utc).isoformat(timespec='seconds'),
              'index': {'schemaVersion': index.get('schemaVersion'),
                        'analyzerVersion': analyzer_metadata.get('version'),
                        'sha256': index_sha256 or _sha(_json(index)), 'contentSha256': _sha(_json(index))},
              'source': {'commit': source.commit if source else source_metadata.get('commit'),
                         'sha256': _sha(_json(files)), 'fileCount': len(files), 'files': files},
              'counts': totals, 'failures': failures, 'errors': errors,
              'passed': not failures and not errors}
    if len(_json(report)) > MAX_REPORT_BYTES:
        raise ValueError('evidence report exceeds 2 MB; refusing truncation')
    return report


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--index', required=True)
    parser.add_argument('--repo-root', required=True)
    parser.add_argument('--out', default='build/evidence-check.json')
    args = parser.parse_args(argv)
    workspace = Path(__file__).resolve().parents[1]
    output = Path(args.out)
    output = output if output.is_absolute() else workspace / output
    if not output.resolve().is_relative_to(workspace) or any(p.is_symlink() for p in [output, *output.parents] if p.is_relative_to(workspace)):
        parser.error('report output must be a non-symlink path inside workspace')
    index_path = Path(args.index)
    index_path = index_path if index_path.is_absolute() else workspace / index_path
    repo_path = Path(args.repo_root)
    repo_path = repo_path if repo_path.is_absolute() else workspace / repo_path
    raw = index_path.read_bytes()
    report = verify_evidence(json.loads(raw), repo_path, index_sha256=_sha(raw))
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_bytes(_json(report) + b'\n')
    print(json.dumps({'passed': report['passed'], 'counts': report['counts'], 'report': str(output)}, ensure_ascii=False))
    return 0 if report['passed'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
