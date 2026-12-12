"""Bounded compact artifacts. Validation never expands the complete graph."""
import json
import math
import re

if __package__:
    from .packing import FORMAT, COMPACT_FORMAT, _base36 as base36
else:
    from packing import FORMAT, COMPACT_FORMAT, _base36 as base36

MAX_ARTIFACT_BYTES = 256 * 1024 * 1024
MAX_POOL_BYTES = 64 * 1024 * 1024
MAX_POOL_ITEMS = 2_000_000
MAX_NODES = 32_000_000
MAX_DEPTH = 128
MAX_EXPANDED_BYTES = 1024 * 1024 * 1024


def validate(value, *, max_nodes=MAX_NODES, max_depth=MAX_DEPTH,
             max_pool_bytes=MAX_POOL_BYTES, max_pool_items=MAX_POOL_ITEMS,
             max_expanded_bytes=MAX_EXPANDED_BYTES):
    """Reject noncanonical refs, unsupported types and expansion bombs, in place."""
    if (type(value) is not dict or set(value) != {'format', 'strings', 'data'} or
            value['format'] not in (FORMAT, COMPACT_FORMAT)):
        raise ValueError('Invalid packed artifact format')
    pool = value['strings']
    if type(pool) is not list or len(pool) > max_pool_items:
        raise ValueError('Invalid packed string pool')
    sizes, total, previous = [], 0, None
    for text in pool:
        if type(text) is not str or (previous is not None and text <= previous):
            raise ValueError('Noncanonical packed string pool')
        size = len(text.encode('utf-8'))
        total += size
        if total > max_pool_bytes:
            raise ValueError('Packed string pool budget exceeded')
        # Account for JSON escape expansion as well as UTF-8 bytes.
        sizes.append(len(json.dumps(text, ensure_ascii=False).encode('utf-8')) - 2)
        previous = text
    radix = 36 if value['format'] == COMPACT_FORMAT else 10
    pattern = re.compile(r'(?:0|[1-9a-z][0-9a-z]*)\Z' if radix == 36 else r'(?:0|[1-9][0-9]*)\Z')

    def reference(text):
        if type(text) is not str or len(text) > 8 or not pattern.fullmatch(text):
            raise ValueError('Invalid packed reference')
        number = int(text, radix)
        if number >= len(pool):
            raise ValueError('Packed reference out of range')
        return number

    nodes = expanded = 0

    def visit(item, depth):
        nonlocal nodes, expanded
        nodes += 1
        if nodes > max_nodes or depth > max_depth:
            raise ValueError('Packed structure budget exceeded')
        kind = type(item)
        expanded += 3  # delimiters plus a conservative comma allowance
        if kind is str:
            expanded += sizes[reference(item)]
        elif kind is dict:
            for key, child in item.items():
                expanded += sizes[reference(key)] + 4
                visit(child, depth + 1)
        elif kind is list:
            for child in item:
                visit(child, depth + 1)
        elif item is None or kind is bool:
            expanded += 5
        elif kind is int:
            if abs(item) > 2 ** 53 - 1:
                raise ValueError('Packed integer exceeds JavaScript safe range')
            expanded += 24
        elif kind is float and math.isfinite(item):
            if item.is_integer() and abs(item) > 2 ** 53 - 1:
                raise ValueError('Packed number exceeds JavaScript safe range')
            expanded += 24
        else:
            raise ValueError('Invalid packed JSON type')
        if expanded > max_expanded_bytes:
            raise ValueError('Packed expansion budget exceeded')

    visit(value['data'], 0)
    return value


class View:
    """Read encoded fields without materializing unrelated graph subtrees."""
    def __init__(self, artifact):
        self.artifact = artifact
        self.pool = artifact['strings']
        self.radix = 36 if artifact['format'] == COMPACT_FORMAT else 10

    def key(self, name):
        from bisect import bisect_left
        i = bisect_left(self.pool, name)
        if i == len(self.pool) or self.pool[i] != name:
            return None
        return base36(i) if self.radix == 36 else str(i)

    def get(self, obj, name, default=None):
        return obj.get(self.key(name), default) if isinstance(obj, dict) else default

    def has(self, obj, name):
        return isinstance(obj, dict) and self.key(name) in obj

    def decode(self, item, *, budget=100_000, byte_budget=1024 * 1024):
        remaining = budget
        remaining_bytes = byte_budget
        def walk(part):
            nonlocal remaining, remaining_bytes
            remaining -= 1
            if remaining < 0:
                raise ValueError('Packed metadata budget exceeded')
            if isinstance(part, str):
                text = self.pool[int(part, self.radix)]
                remaining_bytes -= len(text.encode('utf-8'))
                if remaining_bytes < 0:
                    raise ValueError('Packed metadata byte budget exceeded')
                return text
            if isinstance(part, list):
                return [walk(child) for child in part]
            if isinstance(part, dict):
                return {walk(key): walk(child) for key, child in part.items()}
            return part
        return walk(item)


def render_facts(artifact):
    view = View(artifact)
    root = artifact['data']
    if not isinstance(root, dict):
        raise ValueError('Packed payload must be an object')
    index = view.get(root, 'index')
    if not isinstance(index, dict):
        raise ValueError('Packed payload index must be an object')
    facts = {key: view.decode(view.get(root, key)) for key in ('privacy', 'topBar', 'evidenceCheck')}
    facts['index'] = {key: view.decode(view.get(index, key, {}))
                      for key in ('source', 'analyzer', 'schemaVersion')}
    # These fields are the entire shell contract. docStatus can be large, so
    # inspect its encoded bindings instead of decoding its material bodies.
    status = view.get(root, 'docStatus')
    t10 = view.has(view.get(status, 'summary'), 'needs_rebaseline')
    if status is not None and not t10:
        t10 = any(view.has(binding, 'baseline') or view.has(binding, 'requiredBaselineCommit') or
                  view.has(view.get(binding, 'confirmed'), 'analyzer')
                  for section in (view.get(status, 'sections') or [])
                  for binding in view.get(section, 'bindings', []))
    facts['privacy'] = facts['privacy'] or {}
    return facts, view.has(root, 'workbench'), t10


def json_chunks(value, *, escape_html=False):
    encoder = json.JSONEncoder(ensure_ascii=False, allow_nan=False, separators=(',', ':'), sort_keys=True)
    for token in encoder.iterencode(value):
        for start in range(0, len(token), 16384):
            chunk = token[start:start + 16384]
            if escape_html:
                for char, escaped in (('&', '\\u0026'), ('<', '\\u003c'), ('>', '\\u003e'),
                                      ('\u2028', '\\u2028'), ('\u2029', '\\u2029')):
                    chunk = chunk.replace(char, escaped)
            yield chunk
