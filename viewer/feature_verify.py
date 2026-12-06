"""T26 deterministic, read-only feature verification (stdlib only).

verify_features(data, index, repo_root, workspace_root) returns JSON-compatible
status; it never writes, executes corpus code, imports corpus modules, or reads
code from the working tree. Code is read with git show at index.source.commit.
Java signature-only evidence is expanded lexically, not trusted as a body range.
This verifies structure/provenance/scope, NOT the semantic truth of natural prose.
"""
from bisect import bisect_right
from collections import Counter, defaultdict, deque
from pathlib import Path
import os
import re
import subprocess


ID_RE = re.compile(r'f_[a-z0-9]{8}\Z')
ROLES = {'entry': 'entrypoint', 'method': 'symbol'}
FLOW = frozenset(('handled_by', 'calls', 'implemented_by', 'registers'))
EXPECTED_ENTRIES = 65


def _integer(value):
    return isinstance(value, int) and not isinstance(value, bool)


def _covered_range(name, start, end, ranges):
    """Require every cited line to belong to the allowed union (not overlap)."""
    cursor = start
    for item in sorted((r for r in ranges if r.get('file') == name and
                        _integer(r.get('startLine')) and _integer(r.get('endLine'))),
                       key=lambda r: (r['startLine'], r['endLine'])):
        if item['endLine'] < cursor:
            continue
        if item['startLine'] > cursor:
            return False
        cursor = max(cursor, item['endLine'] + 1)
        if cursor > end:
            return True
    return False


def _name(value):
    if (not isinstance(value, str) or not value or '\\' in value or ':' in value
            or value.startswith('/') or any(p in ('', '.', '..') for p in value.split('/'))):
        raise ValueError('unsafe relative evidence path')
    return value


def _method(node):
    # Synthetic operation facts describe a call site, not a source declaration.
    # Only real method symbols may extend implementation/evidence scope.
    return node.get('kind') == 'symbol' and node.get('symbolKind', 'method') == 'method'


def _binding_valid(binding, nodes):
    if not isinstance(binding, dict):
        return False
    target, role = binding.get('node'), binding.get('role')
    if not isinstance(target, str) or not isinstance(role, str) or role not in ROLES:
        return False
    node = nodes.get(target, {})
    return node.get('kind') == ROLES[role] and (role != 'method' or _method(node))


def collect_feature_bindings(data, feature_id, include_descendants=True):
    """Return copied, deduplicated own/descendant bindings; tolerate cycles."""
    if not isinstance(feature_id, str):
        return []
    features = data.get('features', []) if isinstance(data, dict) else []
    features = [f for f in features if isinstance(f, dict)] if isinstance(features, list) else []
    by_id = {f.get('id'): f for f in features if isinstance(f.get('id'), str)}
    children = defaultdict(list)
    for f in features:
        if isinstance(f.get('parent'), str) and isinstance(f.get('id'), str):
            children[f['parent']].append(f['id'])
    seen, queue, bindings = set(), deque([feature_id]), set()
    while queue:
        fid = queue.popleft()
        if fid in seen:
            continue
        seen.add(fid)
        value = by_id.get(fid, {}).get('bindings', [])
        for item in value if isinstance(value, list) else []:
            if isinstance(item, dict) and isinstance(item.get('node'), str) and isinstance(item.get('role'), str):
                bindings.add((item['node'], item['role']))
        if include_descendants:
            queue.extend(sorted(children[fid]))
    return [{'node': node, 'role': role} for node, role in sorted(bindings)]


def feature_scope(data, index, feature_id, include_descendants=True):
    """Pure graph scope. Tables/configs are BOUND only, not reverse accessors.

    nodes = valid own/descendant bindings plus forward reachable method symbols.
    Flow includes handled_by/calls/implemented_by/registers, valid endpoints only,
    all certainty levels, never mocked edges, accesses, tests or summary edges.
    """
    raw_nodes = index.get('nodes', [])
    nodes = {n['id']: n for n in raw_nodes if isinstance(n, dict) and isinstance(n.get('id'), str)}
    bindings = [b for b in collect_feature_bindings(data, feature_id, include_descendants)
                if _binding_valid(b, nodes)]
    adjacency = defaultdict(set)
    for edge in index.get('edges', []):
        if (not isinstance(edge, dict) or edge.get('mocked')
                or not isinstance(edge.get('kind'), str) or edge['kind'] not in FLOW):
            continue
        source, target = edge.get('from'), edge.get('to')
        if not isinstance(source, str) or not isinstance(target, str):
            continue
        a, b = nodes.get(source, {}), nodes.get(target, {})
        if (_method(b) and ((edge['kind'] == 'handled_by' and a.get('kind') == 'entrypoint')
                           or (edge['kind'] != 'handled_by' and _method(a)))):
            adjacency[source].add(target)
    seen = {b['node'] for b in bindings}
    queue = deque(sorted(seen))
    while queue:
        for target in sorted(adjacency[queue.popleft()]):
            if target not in seen:
                seen.add(target)
                queue.append(target)
    return {'bindings': bindings, 'nodes': sorted(seen),
            'methods': sorted(n for n in seen if _method(nodes[n])),
            'tables': sorted(b['node'] for b in bindings if b['role'] == 'table'),
            'configs': sorted(b['node'] for b in bindings if b['role'] == 'config')}


def _mask_java(text):
    """Blank comments, chars, strings and text blocks, preserving offsets/lines."""
    # Unicode escapes are translated before Java lexical analysis. Fail closed
    # rather than pretending raw escaped braces/comments are ordinary characters.
    if re.search(r'\\u+[0-9a-fA-F]{4}', text):
        raise ValueError('Java Unicode escapes require a full Java parser')
    chars, i, size = list(text), 0, len(text)
    def blank(start, end):
        for pos in range(start, end):
            if chars[pos] not in '\r\n':
                chars[pos] = ' '
    while i < size:
        start = i
        if text.startswith('//', i):
            end = text.find('\n', i + 2)
            i = size if end < 0 else end
        elif text.startswith('/*', i):
            end = text.find('*/', i + 2)
            if end < 0:
                raise ValueError('unclosed Java block comment')
            i = end + 2
        elif text.startswith('"""', i):
            i += 3
            while i < size:
                if text.startswith('"""', i):
                    i += 3
                    break
                i += 2 if text[i] == '\\' else 1
            else:
                raise ValueError('unclosed Java text block')
        elif text[i] in ('"', "'"):
            quote, i = text[i], i + 1
            while i < size:
                if text[i] == quote:
                    i += 1
                    break
                if text[i] in '\r\n':
                    raise ValueError('unclosed Java string/character literal')
                i += 2 if text[i] == '\\' else 1
            else:
                raise ValueError('unclosed Java string/character literal')
        else:
            i += 1
            continue
        blank(start, min(i, size))
    return ''.join(chars)


class JavaRanges:
    """Small fail-closed Java declaration/body scanner, never a code evaluator."""
    def __init__(self, text):
        masked = _mask_java(text)
        self.lines = [-1] + [m.start() for m in re.finditer('\n', text)]
        self.tokens = [(m.group(), m.start(), m.end()) for m in
                       re.finditer(r'[\w$]+|->|[^\s]', masked, re.UNICODE)]
        self.pairs, self.parent, self.pdepth = {}, {}, {}
        stack, braces, parens = [], [], 0
        for i, (token, _, _) in enumerate(self.tokens):
            self.parent[i] = braces[-1] if braces else None
            self.pdepth[i] = parens
            if token in ('(', '{', '['):
                stack.append((token, i))
                if token == '{':
                    braces.append(i)
                elif token == '(':
                    parens += 1
            elif token in (')', '}', ']'):
                if not stack or stack[-1][0] != {')': '(', '}': '{', ']': '['}[token]:
                    raise ValueError('unbalanced Java delimiters')
                _, opening = stack.pop()
                self.pairs[opening] = i
                if token == '}':
                    braces.pop()
                elif token == ')':
                    parens -= 1
        if stack:
            raise ValueError('unbalanced Java delimiters')
        self.classes = self._classes()

    def line(self, token_index):
        return bisect_right(self.lines, self.tokens[token_index][1])

    def _header(self, name_index):
        parent = self.parent[name_index]
        base = self.pdepth[parent] if parent is not None else 0
        i = name_index - 1
        while i >= 0:
            token = self.tokens[i][0]
            if i == parent:
                return i + 1
            if self.pdepth[i] == base and token == ';' and self.parent[i] == parent:
                return i + 1
            # A closing sibling block is a member/method boundary, unlike an
            # annotation array nested in parentheses.
            if token == '}' and self.pdepth[i] == base:
                opening = self._opening(i)
                if opening is not None and self.parent[opening] == parent:
                    return i + 1
            i -= 1
        return 0

    def _opening(self, close):
        if not hasattr(self, '_reverse'):
            self._reverse = {v: k for k, v in self.pairs.items()}
        return self._reverse.get(close)

    def _classes(self):
        result = []
        for i, (token, _, _) in enumerate(self.tokens):
            if token not in ('class', 'interface', 'enum', 'record') or i + 1 >= len(self.tokens):
                continue
            if i and self.tokens[i - 1][0] == '.':
                continue
            if not re.fullmatch(r'[\w$]+', self.tokens[i + 1][0]):
                continue
            j = i + 2
            while j < len(self.tokens):
                if self.tokens[j][0] == ';':
                    break
                if self.tokens[j][0] == '{' and self.pdepth[j] == self.pdepth[i]:
                    result.append((self._header(i), j, self.pairs[j], self.tokens[i + 1][0]))
                    break
                j += 1
        return result

    def method(self, name, anchor):
        candidates = []
        for i, (token, _, _) in enumerate(self.tokens[:-1]):
            if token != name or self.tokens[i + 1][0] != '(':
                continue
            parent = self.parent[i]
            if parent is None or self.pdepth[i] != self.pdepth[parent]:
                continue
            header = self._header(i)
            prefix = self.tokens[header:i]
            if not prefix or self.tokens[i - 1][0] == '.':
                continue
            base = self.pdepth[i]
            if any(t in ('=', 'return', 'throw', 'new', '->') and self.pdepth[k] == base
                   for k, (t, _, _) in enumerate(self.tokens[header:i], header)):
                continue
            end = self.pairs[i + 1] + 1
            while end < len(self.tokens):
                t = self.tokens[end][0]
                if self.pdepth[end] == base and t in ('{', ';', '=', '}'):
                    break
                end += 1
            if end >= len(self.tokens) or self.tokens[end][0] not in ('{', ';'):
                continue
            close = self.pairs[end] if self.tokens[end][0] == '{' else end
            start_line, end_line = self.line(header), self.line(close)
            if start_line <= anchor <= end_line:
                candidates.append((start_line, end_line))
        candidates = sorted(set(candidates))
        if len(candidates) != 1:
            raise ValueError('method declaration cannot be uniquely resolved from indexed anchor')
        return candidates[0]

    def entity(self, anchor):
        candidates = [(self.line(start), self.line(end)) for start, _, end, _ in self.classes
                      if self.line(start) <= anchor <= self.line(end)]
        if not candidates:
            raise ValueError('entity class cannot be resolved from indexed anchor')
        return min(candidates, key=lambda r: (r[1] - r[0], -r[0]))


class CommitSource:
    """Read regular blobs from exactly the indexed commit, never worktree files."""
    def __init__(self, repo_root, commit):
        self.root = Path(repo_root).resolve()
        self.files, self.parsers, self.ranges = {}, {}, {}
        if not isinstance(commit, str) or not re.fullmatch(r'[0-9a-fA-F]{7,40}', commit):
            raise ValueError('index source.commit must be a hexadecimal Git commit')
        self.commit = self._git('rev-parse', '--verify', commit + '^{commit}').decode().strip()
        if not re.fullmatch(r'[0-9a-f]{40}', self.commit):
            raise ValueError('cannot resolve indexed source commit')
        self.tree = {}
        for entry in self._git('ls-tree', '-rz', '--full-tree', self.commit).split(b'\0'):
            if not entry:
                continue
            metadata, path = entry.split(b'\t', 1)
            mode, kind, _ = metadata.decode('ascii').split()
            self.tree[path.decode('utf-8')] = (mode, kind)

    def _git(self, *args):
        env = dict(os.environ, GIT_OPTIONAL_LOCKS='0', GIT_TERMINAL_PROMPT='0')
        try:
            process = subprocess.run(['git', '-C', str(self.root), *args],
                                     stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                     check=False, env=env, timeout=30)
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise ValueError('cannot read indexed Git source: ' + type(exc).__name__) from exc
        if process.returncode:
            # Never echo source/config contents or arbitrary Git stderr.
            raise ValueError('cannot read indexed Git source (git exit %d)' % process.returncode)
        return process.stdout

    def read(self, name):
        _name(name)
        if self.tree.get(name) not in (('100644', 'blob'), ('100755', 'blob')):
            raise ValueError('code file is absent/non-regular in indexed commit: ' + name)
        if name not in self.files:
            try:
                self.files[name] = self._git('show', self.commit + ':' + name).decode('utf-8')
            except UnicodeError as exc:
                raise ValueError('code file is not UTF-8: ' + name) from exc
        return self.files[name]

    def range(self, node):
        # Never reinterpret an inherited operation's call-site anchor as a whole
        # entity range if a caller passes a fact directly instead of a symbol.
        if node.get('kind') == 'data_operation':
            raise ValueError('data-operation call-site fact is not a source declaration: ' + node['id'])
        if node['id'] in self.ranges:
            return self.ranges[node['id']]
        evidence = node.get('evidence', {})
        if not isinstance(evidence, dict):
            raise ValueError('indexed node has no source evidence: ' + node['id'])
        name, start, end = evidence.get('file'), evidence.get('startLine'), evidence.get('endLine')
        if not _integer(start) or not _integer(end) or start < 1 or end < start:
            raise ValueError('indexed node has invalid source anchor: ' + node['id'])
        text = self.read(name)
        if end > len(text.splitlines()):
            raise ValueError('indexed node anchor is outside source: ' + node['id'])
        if name not in self.parsers:
            self.parsers[name] = JavaRanges(text)
        parser = self.parsers[name]
        bounds = parser.method(node.get('methodName', ''), start) if _method(node) else parser.entity(start)
        if end > bounds[1]:
            raise ValueError('indexed evidence extends beyond parsed declaration: ' + node['id'])
        result = {'file': name, 'startLine': bounds[0], 'endLine': bounds[1], 'node': node['id']}
        self.ranges[node['id']] = result
        return result


def _material(workspace_root, name):
    _name(name)
    if not name.startswith('docs-corpus/'):
        raise ValueError('material must be relative to workspace docs-corpus: ' + name)
    root, path = Path(workspace_root).resolve(), Path(workspace_root).resolve()
    for part in name.split('/'):
        path = path / part
        if path.is_symlink():
            raise ValueError('material path contains a symlink: ' + name)
    if not path.is_file() or not path.resolve().is_relative_to(root):
        raise ValueError('material file does not exist: ' + name)
    try:
        return path.read_text(encoding='utf-8')
    except UnicodeError as exc:
        raise ValueError('material file is not UTF-8: ' + name) from exc


def verify_features(data, index, repo_root, workspace_root):
    """Legacy fixed-entry contract; plugin callers use verify_generic_features."""
    return _verify_features(data, index, repo_root, workspace_root)


def verify_generic_features(data, index, repo_root, materials, *, source_factory=None):
    """T56 arbitrary-project entry, using the same schema/provenance/scope checks.

    ``materials`` is a host-owned mapping of committed README/docs paths to text,
    not a directory to scan. No model-selected material path is opened. Optional
    source_factory lets a host enforce its stricter fixed-commit Git environment.
    Natural-language truth is deliberately NOT certified by this verifier.
    """
    if not isinstance(materials, dict) or any(
            not isinstance(name, str) or not isinstance(text, str)
            for name, text in materials.items()):
        raise ValueError('generic materials must be a committed text mapping')
    for name in materials:
        _name(name)
        lower = name.lower()
        if any(part.startswith('.') for part in name.split('/')):
            raise ValueError('hidden documentation paths are not allowed')
        if not ((len(name.split('/')) == 1 and re.fullmatch(r'readme(?:[._-][a-z0-9_-]+)*\.(?:md|adoc)', lower))
                or (name.startswith('docs/') and lower.endswith(('.md', '.adoc')))):
            raise ValueError('generic material must be README or docs Markdown/AsciiDoc')
    return _verify_features(data, index, repo_root, None,
                            _generic={'materials': materials, 'source_factory': source_factory or CommitSource})


def _verify_features(data, index, repo_root, workspace_root, *, _generic=None):
    """Return deterministic status dict; no writes or input mutations.

    Global source/schema/index/coverage errors invalidate all features. Local
    defects invalidate affected feature rows and every ancestor (including L2).
    Duplicate IDs retain one status row per input row, never silently overwrite.
    Natural-language meaning and summary entailment remain human/AI review.
    """
    errors, global_errors, local = [], [], defaultdict(list)
    def global_error(reason):
        if reason not in errors:
            errors.append(reason)
        if reason not in global_errors:
            global_errors.append(reason)
    def reason(row, value):
        if value not in local[row]:
            local[row].append(value)
    if not isinstance(data, dict):
        data = {}
        global_error('功能数据必须是对象')
    if not isinstance(index, dict):
        index = {}
        global_error('索引必须是对象')
    raw_features = data.get('features')
    if not isinstance(raw_features, list):
        raw_features = []
        global_error('features 必须是数组')
    features = [f if isinstance(f, dict) else {} for f in raw_features]
    if not features:
        global_error('features 不能为空')
    raw_nodes = index.get('nodes', [])
    if not isinstance(raw_nodes, list):
        raw_nodes = []
        global_error('索引 nodes 必须是数组')
    nodes = {}
    for node in raw_nodes:
        if not isinstance(node, dict) or not isinstance(node.get('id'), str):
            global_error('索引包含无效节点')
        elif node['id'] in nodes:
            global_error('索引节点 id 重复: ' + node['id'])
        else:
            nodes[node['id']] = node
    edges = index.get('edges', [])
    if not isinstance(edges, list):
        edges = []
        global_error('索引 edges 必须是数组')
    for edge in edges:
        if (not isinstance(edge, dict) or not isinstance(edge.get('from'), str)
                or not isinstance(edge.get('to'), str) or not isinstance(edge.get('kind'), str)):
            global_error('索引包含无效边')
        elif edge['from'] not in nodes or edge['to'] not in nodes:
            global_error('索引边端点不存在')
    clean_index = {'nodes': list(nodes.values()), 'edges': [e for e in edges if isinstance(e, dict)]}
    source = index.get('source') if isinstance(index.get('source'), dict) else {}
    declared = data.get('source') if isinstance(data.get('source'), dict) else {}
    commit = source.get('commit')
    if data.get('schemaVersion') != '0.1':
        global_error('功能 schemaVersion 必须是 0.1')
    if not commit or declared.get('indexCommit') != commit:
        global_error('source.indexCommit 与索引 source.commit 不一致')
    analyzer = index.get('analyzer', {})
    version = analyzer.get('version') if isinstance(analyzer, dict) else None
    if declared.get('analyzer') != version or not version:
        global_error('source.analyzer 与索引 analyzer.version 不一致')
    if declared.get('draftedBy') != 'ai':
        global_error('source.draftedBy 必须是 ai')
    materials = declared.get('materials')
    if not isinstance(materials, list):
        global_error('source.materials 必须是数组')
        materials = []
    material_cache = {}
    for name in materials:
        try:
            if not isinstance(name, str):
                raise ValueError('material pathname must be a string')
            if _generic is not None:
                if name not in _generic['materials']:
                    raise ValueError('material is not in the committed input allowlist')
                material_cache[name] = _generic['materials'][name]
            else:
                material_cache[name] = _material(workspace_root, name)
        except (ValueError, OSError) as exc:
            global_error('参考材料无效: ' + str(exc))
    snapshot = None
    try:
        factory = _generic['source_factory'] if _generic is not None else CommitSource
        snapshot = factory(repo_root, commit)
    except (ValueError, OSError) as exc:
        global_error(str(exc))

    rows = defaultdict(list)
    for row, feature in enumerate(features):
        fid = feature.get('id')
        if not isinstance(fid, str) or not ID_RE.fullmatch(fid):
            reason(row, 'id 必须是 f_ 加 8 位小写字母数字')
        if isinstance(fid, str):
            rows[fid].append(row)
        if not _integer(feature.get('order')):
            reason(row, 'order 必须是整数（不能是布尔值）')
        for field in ('title', 'summary'):
            if not isinstance(feature.get(field), str) or not feature[field].strip():
                reason(row, field + ' 不能为空')
        if 'parent' not in feature:
            reason(row, 'parent 必须显式为 null 或父 id')
        if not isinstance(feature.get('bindings'), list):
            reason(row, 'bindings 必须是数组')
        if not isinstance(feature.get('statements'), list):
            reason(row, 'statements 必须是数组')
        elif _generic is not None and not feature['statements']:
            reason(row, '每个功能必须至少有一条带依据的 statement；summary 不能代替依据')
    for fid, positions in rows.items():
        if len(positions) > 1:
            for row in positions:
                reason(row, 'id 重复: ' + fid)
    depths = {}
    for row, feature in enumerate(features):
        parent, seen, depth = feature.get('parent'), {row}, 1
        while parent is not None:
            if not isinstance(parent, str) or parent not in rows:
                reason(row, 'parent 不存在或类型无效')
                break
            if len(rows[parent]) != 1:
                reason(row, 'parent id 不唯一: ' + parent)
                break
            other = rows[parent][0]
            if other in seen:
                reason(row, 'parent 存在环')
                break
            seen.add(other)
            depth += 1
            parent = features[other].get('parent')
        depths[row] = depth
        if depth > 3:
            reason(row, '功能层级超过 3 层')

    if _generic is not None:
        if 3 not in depths.values():
            global_error('功能树必须包含第 3 层功能（领域 / 模块 / 功能）')
        parents = {feature.get('parent') for feature in features if isinstance(feature.get('parent'), str)}
        for row, feature in enumerate(features):
            if depths[row] < 3 and (not isinstance(feature.get('id'), str) or feature['id'] not in parents):
                reason(row, '第 1/2 层不能是叶子；叶子功能必须位于第 3 层')

    entries = {nid for nid, n in nodes.items() if n.get('kind') == 'entrypoint'}
    protocols = Counter(nodes[n].get('protocol') for n in entries
                        if isinstance(nodes[n].get('protocol'), str))
    if _generic is None and (len(entries) != EXPECTED_ENTRIES or protocols['http'] != 60 or protocols['job'] != 5):
        global_error('索引接口必须是 65 个（60 HTTP + 5 定时任务），实际 %d' % len(entries))
    owners = defaultdict(list)
    for row, feature in enumerate(features):
        bindings = feature.get('bindings', [])
        for binding in bindings if isinstance(bindings, list) else []:
            if not isinstance(binding, dict):
                reason(row, 'binding 必须是对象')
                continue
            target, role = binding.get('node'), binding.get('role')
            if role in ('table', 'config'):
                reason(row, '功能树禁止直接绑定 table/config；请经接口或方法的代码链推导: ' + str(target))
                continue
            if not isinstance(target, str) or target not in nodes:
                reason(row, '绑定节点不存在: ' + str(target))
            elif not _binding_valid(binding, nodes):
                reason(row, '绑定角色与节点类型不一致: ' + target + ' / ' + str(role))
            elif _generic is not None and role == 'method' and (
                    nodes[target].get('sourceSet') == 'test' or
                    '/src/main/java/' not in '/' + nodes[target].get('evidence', {}).get('file', '')):
                reason(row, '功能不能直接绑定测试或非生产方法: ' + target)
            if role == 'entry' and isinstance(target, str) and target in entries:
                owners[target].append(row)
        if depths[row] == 2 and not collect_feature_bindings(data, feature.get('id')):
            reason(row, '第 2 层功能（含子功能）至少需要一个绑定')
    unassigned = data.get('unassigned')
    unassigned_entries = unassigned.get('entries') if isinstance(unassigned, dict) else None
    if not isinstance(unassigned_entries, list):
        global_error('unassigned.entries 必须是数组')
        unassigned_entries = []
    unassigned_ids = []
    for item in unassigned_entries:
        # Object form allows a human-readable reason without hiding the node ID.
        target = item.get('node', item.get('id')) if isinstance(item, dict) else item
        if not isinstance(target, str) or target not in entries:
            global_error('未归属项不是索引接口: ' + str(target))
        else:
            unassigned_ids.append(target)
    unassigned_counts = Counter(unassigned_ids)
    duplicate_entries = []
    for entry in sorted(entries):
        count = len(owners.get(entry, [])) + unassigned_counts[entry]
        if count == 0:
            global_error('接口未覆盖: ' + entry)
        elif count > 1:
            duplicate_entries.append(entry)
            message = '接口重复归属: ' + entry
            if message not in errors:
                errors.append(message)
            for row in owners.get(entry, []):
                reason(row, message)
            if not owners.get(entry):
                global_error(message)

    scope_cache = {}
    def ranges(row):
        if row in scope_cache:
            return scope_cache[row]
        result = []
        if snapshot:
            scope = feature_scope(data, clean_index, features[row].get('id'))
            for nid in sorted(set(scope['methods'] + scope['tables'])):
                try:
                    if _generic is not None and (not nodes[nid].get('evidence', {}).get('file', '').endswith('.java') or
                            '/src/main/java/' not in '/' + nodes[nid].get('evidence', {}).get('file', '')):
                        raise ValueError('generic scope requires indexed production Java')
                    result.append(snapshot.range(nodes[nid]))
                except (ValueError, OSError) as exc:
                    reason(row, '无法确定完整实现范围: ' + nid + ': ' + str(exc))
            # Config bindings are structurally valid but do not grant source
            # scope. Only forward methods and bound table entity classes do.
        scope_cache[row] = result
        return result

    for row, feature in enumerate(features):
        statements = feature.get('statements', [])
        has_code_evidence = False
        for number, statement in enumerate(statements if isinstance(statements, list) else [], 1):
            prefix = '陈述 %d: ' % number
            if not isinstance(statement, dict):
                reason(row, prefix + '必须是对象')
                continue
            if not isinstance(statement.get('text'), str) or not statement['text'].strip():
                reason(row, prefix + 'text 不能为空')
            evidences = statement.get('evidence')
            if not isinstance(evidences, list) or not evidences:
                reason(row, prefix + '至少需要一条依据')
                continue
            for evidence in evidences:
                if not isinstance(evidence, dict):
                    reason(row, prefix + '依据必须是对象')
                    continue
                kind, name = evidence.get('type'), evidence.get('file')
                start, end = evidence.get('startLine'), evidence.get('endLine')
                if kind not in ('code', 'material'):
                    reason(row, prefix + '依据 type 必须为 code 或 material')
                    continue
                if not _integer(start) or not _integer(end) or start < 1 or end < start:
                    reason(row, prefix + '依据行号必须为有效正整数范围')
                    continue
                try:
                    _name(name)
                    if kind == 'code':
                        if _generic is not None and (not name.endswith('.java') or
                                '/src/main/java/' not in '/' + name or
                                name not in {n.get('evidence', {}).get('file') for n in nodes.values()
                                             if n.get('kind') in ('symbol', 'table')}):
                            raise ValueError('generic code evidence must be indexed production Java; other files are never read')
                        if not snapshot:
                            continue
                        text = snapshot.read(name)
                    else:
                        if _generic is not None:
                            if name not in materials or name not in _generic['materials']:
                                raise ValueError('material evidence is not declared in the committed input allowlist')
                            text = _generic['materials'][name]
                        else:
                            if name not in material_cache:
                                material_cache[name] = _material(workspace_root, name)
                            text = material_cache[name]
                    if end > len(text.splitlines()):
                        reason(row, prefix + '依据行号越界: ' + name)
                        continue
                    if kind == 'code':
                        allowed = ranges(row)
                        covered = (_covered_range(name, start, end, allowed) if _generic is not None else
                                   any(r.get('file') == name and _integer(r.get('startLine')) and _integer(r.get('endLine'))
                                       and start <= r['endLine'] and end >= r['startLine'] for r in allowed))
                        if not covered:
                            reason(row, prefix + '依据不在功能范围内: ' + name + ':' + str(start) + '-' + str(end))
                        else:
                            has_code_evidence = True
                except (ValueError, OSError) as exc:
                    reason(row, prefix + str(exc))
        if _generic is not None and depths[row] == 3 and not has_code_evidence:
            reason(row, '第 3 层功能至少需要一条合法 code 依据；README/docs 仅可作为背景')
    # Apply global failures BEFORE the fixed-point parent roll-up, including
    # parents of locally invalid children and ambiguous/duplicate parent IDs.
    for row in range(len(features)):
        for message in global_errors:
            reason(row, message)
    changed = True
    while changed:
        changed = False
        for row, feature in enumerate(features):
            parent = feature.get('parent')
            if local[row] and isinstance(parent, str):
                for other in rows.get(parent, []):
                    message = '子功能待处理: ' + str(feature.get('id'))
                    if message not in local[other]:
                        reason(other, message)
                        changed = True
    records = [{'id': f.get('id'), 'status': 'pending' if local[i] else 'verified',
                'reasons': list(local[i])} for i, f in enumerate(features)]
    levels = {}
    for depth in (1, 2, 3):
        members = [r for i, r in enumerate(records) if depths[i] == depth]
        verified = sum(r['status'] == 'verified' for r in members)
        levels[str(depth)] = {'total': len(members), 'verified': verified, 'pending': len(members) - verified}
    verified = sum(r['status'] == 'verified' for r in records)
    return {'schemaVersion': '0.1',
            'source': {'indexCommit': commit, 'resolvedCommit': snapshot.commit if snapshot else None,
                       'analyzer': version, 'codeRead': 'git show index.source.commit:path'},
            'features': records, 'errors': errors,
            'summary': {'total': len(records), 'verified': verified, 'pending': len(records) - verified,
                        'levels': levels,
                        'entries': {'expected': EXPECTED_ENTRIES if _generic is None else len(entries), 'total': len(entries),
                                    'http': protocols['http'], 'jobs': protocols['job'],
                                    'bound': len(set(owners) & entries),
                                    'unassigned': len(set(unassigned_ids)),
                                    'uncovered': sorted(entries - set(owners) - set(unassigned_ids)),
                                    'duplicates': duplicate_entries}},
            'limitations': ['程序核对结构、来源与范围，不判定自然语言陈述的业务真伪或 summary 是否蕴含于 statements。',
                            'Java 范围采用只读词法解析；Unicode 转义或不能唯一定位的声明保守判为待处理。']}
