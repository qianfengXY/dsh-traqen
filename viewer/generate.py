#!/usr/bin/env python3
"""Deterministic, standard-library-only index view. Never analyze source text.

Source input is limited to files named by validated evidence objects. Optional
--doc-root supplies title metadata via the document parser, not source analysis.
Source texts are opaque UTF-8 strings; graph and reverse views use index edges.
"""
import argparse
from collections import defaultdict
import heapq
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import sys
import tempfile

if __package__:
    from .ui import (TEMPLATE, T10_TEMPLATE, WORKBENCH_TEMPLATE, WORKBENCH_T10_TEMPLATE,
                     LINKED_TEMPLATE, LINKED_T10_TEMPLATE)
    from .workbench import derive_workbench
    from .configuration import validate_configuration, derive_configuration
    from .packing import pack, UNPACK_JS
    from .top_bar import top_bar_metadata
    from .linked_ui import plugin_history_template
else:
    from ui import (TEMPLATE, T10_TEMPLATE, WORKBENCH_TEMPLATE, WORKBENCH_T10_TEMPLATE,
                    LINKED_TEMPLATE, LINKED_T10_TEMPLATE)
    from workbench import derive_workbench
    from configuration import validate_configuration, derive_configuration
    from packing import pack, UNPACK_JS
    from top_bar import top_bar_metadata
    from linked_ui import plugin_history_template

KINDS = frozenset(('handled_by', 'calls', 'implemented_by', 'accesses', 'registers'))
TEST_VERSIONS = frozenset(('0.6', '0.7', '0.8', '0.9', '0.10', '0.10.1', '0.11.0'))
LEVELS = ('certain', 'ambiguous', 'unresolved')
RANK = {name: i for i, name in enumerate(LEVELS)}
WORKSPACE = Path(__file__).resolve().parents[1]
# Worktrees share read-only corpus/toolchain inputs with their enclosing workspace;
# output and temporary files must still remain in this worktree.
INPUT_WORKSPACE = WORKSPACE.parent.parent if WORKSPACE.parent.name == '.worktrees' else WORKSPACE
RULE_KINDS = frozenset(('path_rule', 'job_rule'))


def groups():
    return {name: [] for name in LEVELS}


def evidences(value):
    """Visit *all* evidence shapes, including declarations, basis and evidences."""
    if isinstance(value, dict):
        if {'file', 'startLine', 'endLine'} <= value.keys():
            yield value
        for child in value.values():
            yield from evidences(child)
    elif isinstance(value, list):
        for child in value:
            yield from evidences(child)


def safe_name(name):
    """Validate an opaque root-relative pathname without reading it."""
    if (not isinstance(name, str) or not name or '\\' in name or
            name.startswith('/') or re.match(r'^[A-Za-z]:', name) or
            any(p in ('', '.', '..') for p in name.split('/'))):
        raise ValueError('Unsafe evidence path: ' + str(name))
    return name


def source_path(root, name):
    """Reject traversal, absolute paths and every symlink component before reads."""
    safe_name(name)
    if os.name == 'nt' and root.is_absolute():
        if __package__:
            from .winpaths import io_path
        else:
            from winpaths import io_path
        root = io_path(root)
    path = root
    for component in PurePosixPath(name).parts:
        path = path / component
        if path.is_symlink():
            raise ValueError('Symlink evidence path: ' + name)
    if not path.is_file():
        raise ValueError('Evidence is not a regular file: ' + name)
    return path


def test_roots(index):
    """Accept only explicitly recorded, normalized src/test/java directories."""
    roots = index['source'].get('testRoots', [])
    if ('testRoots' in index['source'] and index['schemaVersion'] not in TEST_VERSIONS) or not isinstance(roots, list):
        raise ValueError('testRoots requires schemaVersion 0.6, 0.7, 0.8, 0.9 or 0.10 and an array')
    for root in roots:
        safe_name(root)
        if (not re.fullmatch(r'(?:.*/)?src/test/java(?:/.*)?', root) or ':' in root or
                any(part in {'target', '.git', 'classes'} for part in root.split('/'))):
            raise ValueError('testRoots must name normalized directories within src/test/java')
    if roots != sorted(set(roots)):
        raise ValueError('testRoots must be sorted and unique')
    return roots


def is_test_file(name):
    return '/src/test/java/' in '/' + name


def check_test_evidence(ev, roots):
    check_evidence(ev)
    if (not ev['file'].endswith('.java') or
            any(part in {'target', '.git', 'classes'} for part in ev['file'].split('/')) or
            not any(ev['file'].startswith(root + '/') for root in roots)):
        raise ValueError('Test evidence must be Java inside explicit source.testRoots: ' + ev['file'])


def validate_graph(index, *, plugin_safe=False):
    if index.get('schemaVersion') not in ('0.2', '0.3', '0.4', '0.5', '0.6', '0.7', '0.8', '0.9', '0.10', '0.10.1', '0.11.0'):
        raise ValueError('Expected schemaVersion 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 0.10, 0.10.1 or 0.11.0')
    for key in ('source', 'analyzer', 'nodes', 'edges', 'diagnostics'):
        if key not in index:
            raise ValueError('Missing index field: ' + key)
    roots = test_roots(index)
    nodes = {node['id']: node for node in index['nodes']}
    if len(nodes) != len(index['nodes']):
        raise ValueError('Duplicate node ID')
    for node in nodes.values():
        if node['kind'] not in ('entrypoint', 'symbol', 'data_operation', 'table', 'rule', 'test', 'config'):
            raise ValueError('Unknown node kind: ' + node['kind'])
        if node['kind'] == 'data_operation' and index['schemaVersion'] not in ('0.10', '0.10.1', '0.11.0'):
            raise ValueError('data_operation requires schemaVersion 0.10')
        if 'dataOperation' in node and index['schemaVersion'] not in ('0.10', '0.10.1', '0.11.0'):
            raise ValueError('dataOperation requires schemaVersion 0.10')
        diagnostic_only = node.get('diagnosticOnly') is True
        plugin_test_symbol = (plugin_safe and node['kind'] == 'symbol' and
                              is_test_file(node['evidence']['file']))
        if 'diagnosticOnly' in node or 'sourceSet' in node:
            if (index['schemaVersion'] != '0.11.0' or node['kind'] != 'symbol' or
                    not diagnostic_only or node.get('sourceSet') != 'test' or
                    not isinstance(node.get('unresolvedCalls'), list) or not node['unresolvedCalls']):
                raise ValueError('Invalid diagnostic-only test symbol metadata')
            check_test_evidence(node['evidence'], roots)
        if node['kind'] == 'test':
            if (index['schemaVersion'] not in TEST_VERSIONS or set(node) - ({'unresolvedCalls'} if index['schemaVersion'] == '0.11.0' else set()) != {
                    'id', 'kind', 'className', 'methodName', 'evidence'} or
                    any(not isinstance(node.get(key), str) or not node[key] for key in ('className', 'methodName')) or
                    node['id'] != 'test:' + node['className'] + '#' + node['methodName']):
                raise ValueError('Invalid schema 0.6/0.7 test node')
            check_test_evidence(node['evidence'], roots)
        elif node['kind'] == 'symbol' and is_test_file(node['evidence']['file']) and not diagnostic_only:
            if not plugin_test_symbol:
                raise ValueError('Production symbol must not be test source')
            # --all-methods records ordinary test helpers as symbols. Accept
            # those only through the plugin opt-in, within explicit testRoots;
            # never relabel them as diagnostic-only or fabricate unresolved calls.
            check_test_evidence(node['evidence'], roots)
        if 'unresolvedCalls' in node:
            if (index['schemaVersion'] != '0.11.0' or node['kind'] not in ('symbol', 'test') or
                    not isinstance(node['unresolvedCalls'], list)):
                raise ValueError('unresolvedCalls requires schema 0.11.0 method/test node')
            for call in node['unresolvedCalls']:
                required = {'expression', 'evidence', 'reason', 'category', 'filled'}
                if (not isinstance(call, dict) or not required <= call.keys() or
                        call.keys() - required - {'edgeIds'} or
                        any(not isinstance(call[key], str) for key in ('expression', 'reason')) or
                        call['category'] not in ('library', 'wrapper', 'generated', 'framework', 'accessor', 'query_condition', 'unknown') or
                        type(call['filled']) is not bool or
                        ('edgeIds' in call and (not isinstance(call['edgeIds'], list) or
                         any(not isinstance(edge_id, str) for edge_id in call['edgeIds'])))):
                    raise ValueError('Invalid schema 0.11.0 unresolved call')
                check_evidence(call['evidence'])
                if node['kind'] == 'test' or diagnostic_only or plugin_test_symbol:
                    check_test_evidence(call['evidence'], roots)
                elif is_test_file(call['evidence']['file']):
                    raise ValueError('Production unresolved call must not be test source')
    edge_keys = set()
    for edge in index['edges']:
        if edge['from'] not in nodes or edge['to'] not in nodes:
            raise ValueError('Dangling edge reference')
        if any(nodes[edge[end]].get('diagnosticOnly') is True for end in ('from', 'to')):
            raise ValueError('Diagnostic-only test symbol must not have graph edges')
        if edge['certainty'] not in RANK:
            raise ValueError('Unknown edge certainty')
        kind = edge['kind']
        if kind not in KINDS | RULE_KINDS | {'exercises', 'reads_config'}:
            raise ValueError('Unknown edge kind: ' + kind)
        if kind == 'job_rule' and index['schemaVersion'] not in ('0.5', '0.6', '0.7', '0.8', '0.9', '0.10', '0.10.1', '0.11.0'):
            raise ValueError('job_rule requires schemaVersion 0.5, 0.6, 0.7, 0.8, 0.9 or 0.10')
        if kind == 'exercises':
            required = {'from', 'to', 'kind', 'origin', 'certainty', 'evidence', 'mocked'}
            if (index['schemaVersion'] not in TEST_VERSIONS or not required <= edge.keys() or
                    edge.keys() - required - {'evidences'} or edge['origin'] != 'derived' or
                    type(edge['mocked']) is not bool):
                raise ValueError('Invalid schema 0.6/0.7 exercises edge')
            if 'evidences' in edge and (not isinstance(edge['evidences'], list) or not edge['evidences']):
                raise ValueError('Invalid exercises evidences')
            for ev in [edge['evidence'], *edge.get('evidences', [])]:
                check_test_evidence(ev, roots)
        elif 'mocked' in edge:
            raise ValueError('mocked is only valid on exercises edges')
        if kind == 'registers':
            required = {'from', 'to', 'kind', 'origin', 'certainty', 'evidence'}
            if (index['schemaVersion'] not in ('0.7', '0.8', '0.9', '0.10', '0.10.1', '0.11.0') or not required <= edge.keys() or
                    edge.keys() - required - {'evidences', 'trigger', 'rule'} or
                    edge['origin'] != 'derived' or edge['certainty'] != 'certain'):
                raise ValueError('Invalid schema 0.7 registers edge')
            if 'evidences' in edge:
                refs = edge['evidences']
                if (not isinstance(refs, list) or len(refs) < 2 or
                        len({json.dumps(ev, sort_keys=True) for ev in refs}) != len(refs)):
                    raise ValueError('Invalid registers evidences')
            for ev in [edge['evidence'], *edge.get('evidences', [])]:
                check_evidence(ev)
                if is_test_file(ev['file']):
                    if not plugin_safe:
                        raise ValueError('Registers evidence must not be test source')
                    check_test_evidence(ev, roots)
            if ('trigger' in edge) != ('rule' in edge):
                raise ValueError('registers trigger and rule must be paired')
            if 'trigger' in edge:
                rule = nodes.get(edge['rule']) if isinstance(edge['rule'], str) else None
                if (not isinstance(edge['trigger'], str) or
                        not re.fullmatch(r'[a-z][a-z0-9_]*', edge['trigger']) or
                        rule is None or not re.fullmatch(r'rule:[^\s]+', edge['rule']) or
                        rule['kind'] != 'rule' or rule.get('valid') is not True):
                    raise ValueError('Invalid registers trigger or valid rule reference')
        elif 'trigger' in edge or 'rule' in edge:
            raise ValueError('trigger and rule are only valid on registers edges')
        if 'async' in edge and (index['schemaVersion'] not in ('0.5', '0.6', '0.7', '0.8', '0.9', '0.10', '0.10.1', '0.11.0') or kind != 'calls' or
                                edge['async'] is not True):
            raise ValueError('Invalid async call boundary')
        expected = {'handled_by': ('entrypoint', 'symbol'),
                    'calls': ('symbol', 'symbol'),
                    'implemented_by': ('symbol', 'symbol'),
                    'registers': ('symbol', 'symbol'),
                    'accesses': ('symbol', 'table'),
                    'path_rule': ('entrypoint', 'rule'),
                    'job_rule': ('entrypoint', 'rule'),
                    'exercises': ('test', 'symbol'),
                     'reads_config': ('symbol', 'config')}[kind]
        actual = (nodes[edge['from']]['kind'], nodes[edge['to']]['kind'])
        if index['schemaVersion'] in ('0.10', '0.10.1', '0.11.0') and kind in ('calls', 'accesses'):
            actual = tuple('symbol' if part == 'data_operation' else part for part in actual)
        if actual != expected:
            raise ValueError('Invalid edge endpoint kinds')
        key = (edge['from'], edge['to'], kind, edge['mocked']) if kind == 'exercises' else (edge['from'], edge['to'], kind)
        if key in edge_keys:
            raise ValueError('Duplicate edge key')
        edge_keys.add(key)
        if kind == 'accesses':
            if edge.get('operation') not in ('read', 'write', 'unknown'):
                raise ValueError('Invalid access operation')
            if any(op not in ('read', 'write', 'unknown') for op in edge.get('operations', [])):
                raise ValueError('Invalid aggregated access operation')
        if 'resolution' in edge or 'candidates' in edge:
            candidates = edge.get('candidates')
            if (index['schemaVersion'] not in ('0.3', '0.4', '0.5', '0.6', '0.7', '0.8', '0.9', '0.10', '0.10.1', '0.11.0') or kind != 'accesses' or
                    edge.get('resolution') != 'overload_independent' or
                    not isinstance(candidates, list) or not candidates or
                    any(not isinstance(c, str) or not c for c in candidates) or
                    candidates != sorted(set(candidates))):
                raise ValueError('Invalid overload-independent access proof')
    validate_configuration(index, nodes, check_evidence, safe_name, is_test_file,
                           plugin_safe=plugin_safe,
                           check_test_location=lambda ev: check_test_evidence(ev, roots))
    return nodes


def reachability(start, adjacency):
    """Minimax path: best[v] = min_paths max_edge certainty rank.

    Cycles terminate because a node is relaxed only when its rank improves.
    An unresolved diagnostic never becomes an edge. Both rule kinds are excluded.
    """
    best = {start: 0}
    pending = [(0, start)]
    while pending:
        level, node = heapq.heappop(pending)
        if best[node] != level:
            continue
        for edge in adjacency.get(node, ()):
            rank = max(level, RANK[edge['certainty']])
            target = edge['to']
            if rank < best.get(target, 3):
                best[target] = rank
                heapq.heappush(pending, (rank, target))
    return best


def overlaps(left, right):
    return (left['file'] == right['file'] and
            left['startLine'] <= right['endLine'] and
            right['startLine'] <= left['endLine'])


def derive(index, *, plugin_safe=False):
    """Compute navigation metadata from explicit graph/evidence only, not code."""
    nodes = validate_graph(index, plugin_safe=plugin_safe)
    adjacency = defaultdict(list)
    rules_by_from = defaultdict(set)
    for edge in index['edges']:
        if edge['kind'] in KINDS:
            adjacency[edge['from']].append(edge)
        elif edge['kind'] in RULE_KINDS:
            rules_by_from[edge['from']].add(edge['to'])
    for edges in adjacency.values():
        edges.sort(key=lambda e: (e['to'], e['kind']))
    # Location association is not an inferred call relation. Include diagnostics
    # overlapping a node's evidence or an edge originating at that node.
    locations = {key: list(evidences(node)) for key, node in nodes.items()}
    for edge in index['edges']:
        locations[edge['from']].extend(evidences(edge))
    diagnostics_by_file = defaultdict(list)
    for i, diag in enumerate(index['diagnostics']):
        diagnostics_by_file[diag['evidence']['file']].append((i, diag['evidence']))
    diagnostics_by_node = {
        key: sorted({i for ev in locations[key]
                     for i, diagnostic in diagnostics_by_file.get(ev['file'], ())
                     if overlaps(diagnostic, ev)})
        for key in sorted(nodes)
    }
    reverse = {key: groups() for key in sorted(nodes)}
    table_entries = {key: {op: groups() for op in ('read', 'write', 'unknown')}
                     for key in sorted(nodes) if nodes[key]['kind'] == 'table'}
    entries = {}
    for key in sorted(nodes):
        if nodes[key]['kind'] != 'entrypoint':
            continue
        best = reachability(key, adjacency)
        reach = groups()
        for target, rank in sorted(best.items()):
            if target == key:
                continue
            reach[LEVELS[rank]].append(target)
            reverse[target][LEVELS[rank]].append(key)
        methods = sorted(n for n in best if nodes[n]['kind'] in ('symbol', 'data_operation'))
        # Classify each operation using the path to *that access edge*, not
        # the table's overall best route (a certain read cannot certify write).
        operation_ranks_by_table = defaultdict(dict)
        for source, rank in best.items():
            for edge in adjacency.get(source, ()):
                if edge['kind'] != 'accesses':
                    continue
                operation_ranks = operation_ranks_by_table[edge['to']]
                access_rank = max(rank, RANK[edge['certainty']])
                for op in edge.get('operations') or [edge['operation']]:
                    operation_ranks[op] = min(operation_ranks.get(op, 3), access_rank)
        tables = []
        for target in sorted(n for n in best if nodes[n]['kind'] == 'table'):
            operation_ranks = operation_ranks_by_table[target]
            operation_reach = {op: LEVELS[rank] for op, rank in sorted(operation_ranks.items())}
            tables.append({'id': target, 'reach': LEVELS[best[target]],
                           'operations': sorted(operation_reach), 'operationReach': operation_reach})
            for op, level in operation_reach.items():
                table_entries[target][op][level].append(key)
        related = set(diagnostics_by_node[key])
        for method in methods:
            related.update(diagnostics_by_node[method])
        for target in rules_by_from.get(key, ()):
            related.update(diagnostics_by_node[target])
        entries[key] = {'reach': reach, 'methods': methods, 'tables': tables,
                        'diagnostics': sorted(related)}
    files = {ev['file']: {'methods': [], 'entries': groups()} for ev in evidences(index)}
    for key in sorted(nodes):
        node = nodes[key]
        if node['kind'] == 'symbol' and not node.get('diagnosticOnly'):
            files[node['evidence']['file']]['methods'].append(key)
    for file in sorted(files):
        best_entries = {}
        for method in files[file]['methods']:
            for rank, level in enumerate(LEVELS):
                for entry in reverse[method][level]:
                    best_entries[entry] = min(best_entries.get(entry, 3), rank)
        for entry, rank in sorted(best_entries.items()):
            files[file]['entries'][LEVELS[rank]].append(entry)
    result = {'entries': entries, 'reverse': reverse,
              'files': dict(sorted(files.items())), 'tableEntries': table_entries,
              'diagnosticsByNode': diagnostics_by_node}
    if index['schemaVersion'] in TEST_VERSIONS:
        # exercises is intentionally absent from adjacency/reverse/operationReach.
        # It links tests to first production targets, never creates entry reachability.
        tests = {key: {'targets': {'real': [], 'mocked': []},
                       'entries': {'direct': [], 'downstream': []}}
                 for key in sorted(nodes) if nodes[key]['kind'] == 'test'}
        method_tests = {key: {'real': [], 'mocked': []}
                        for key in sorted(nodes) if nodes[key]['kind'] in ('symbol', 'data_operation') and not nodes[key].get('diagnosticOnly')}
        exercise_ranks = {}
        for edge in sorted(index['edges'], key=lambda e: (e['from'], e['to'], e['kind'], e.get('mocked', False))):
            if edge['kind'] == 'exercises':
                category = 'mocked' if edge['mocked'] else 'real'
                tests[edge['from']]['targets'][category].append(edge['to'])
                method_tests[edge['to']][category].append(edge['from'])
                if not edge['mocked']:
                    exercise_ranks[edge['from'], edge['to']] = RANK[edge['certainty']]
        for key, data in entries.items():
            handlers = {edge['to'] for edge in adjacency.get(key, []) if edge['kind'] == 'handled_by'}
            reachable = set(data['methods'])
            entry_ranks = {target: RANK[level] for level, targets in data['reach'].items() for target in targets}
            data['tests'] = {'direct': [], 'downstream': []}
            for test, record in tests.items():
                targets = set(record['targets']['real']) & reachable
                for category, subset in (('direct', targets & handlers), ('downstream', targets - handlers)):
                    if subset:
                        # A certain production path cannot upgrade ambiguous test
                        # dispatch (or vice versa). Overall is the best matched target.
                        target_ranks = {target: max(entry_ranks[target], exercise_ranks[test, target])
                                        for target in sorted(subset)}
                        association = {'targets': sorted(subset), 'certainty': LEVELS[min(target_ranks.values())],
                                       'targetReach': {target: LEVELS[rank] for target, rank in target_ranks.items()}}
                        data['tests'][category].append({'id': test, **association})
                        record['entries'][category].append({'id': key, **association})
        for data in files.values():
            data['tests'] = []
        for key in tests:
            files[nodes[key]['evidence']['file']]['tests'].append(key)
        result.update(tests=tests, methodTests=method_tests)
    return result


DOC_STATES = ('invalid', 'broken', 'needs_rebaseline', 'stale', 'unconfirmed', 'fresh', 'unbound')


def fingerprint_digest(value):
    semantic = {key: ([{k: v for k, v in item.items() if k != 'evidence'} for item in field]
                      if isinstance(field, list) else field)
                for key, field in value.items() if key != 'sha256'}
    return hashlib.sha256(json.dumps(semantic, ensure_ascii=False, sort_keys=True,
                                     separators=(',', ':')).encode('utf-8')).hexdigest()


def empty_fingerprint(algorithm):
    value = {'algorithm': algorithm, 'methods': [], 'tables': [], 'entities': []}
    return dict(value, sha256=fingerprint_digest(value))


def uses_t10(status):
    return status is not None and ('needs_rebaseline' in status['summary'] or
           any({'baseline', 'requiredBaselineCommit'} & binding.keys() or
               'analyzer' in (binding.get('confirmed') or {})
               for section in status['sections'] for binding in section['bindings']))


def check_evidence(ev, sources=None, java=False):
    if (not isinstance(ev, dict) or set(ev) != {'file', 'startLine', 'endLine'} or
            type(ev['startLine']) is not int or type(ev['endLine']) is not int or
            ev['startLine'] < 1 or ev['endLine'] < ev['startLine']):
        raise ValueError('Invalid document evidence')
    safe_name(ev['file'])
    if java and (not ev['file'].endswith('.java') or '/src/main/java/' not in '/' + ev['file']):
        raise ValueError('Document code evidence must be src/main/java Java')
    if sources is not None and (ev['file'] not in sources or
                               ev['endLine'] > len(sources[ev['file']].splitlines())):
        raise ValueError('Document evidence outside embedded source: ' + ev['file'])


def validate_doc_status(status, index, sources):
    """Validate checker facts, never infer bindings or add graph relationships.

    Current IDs/locations must belong to this index. Historical IDs may have
    disappeared and are only associated with their confirmation commit.
    """
    nodes = {n['id']: n for n in index['nodes']}
    # T9 status is reused verbatim: the test input extension cannot affect document
    # bindings/fingerprints. Every production source field (especially commit)
    # must still match; no other compatibility relaxation is permitted.
    def document_source(value):
        return {key: item for key, item in value.items() if key != 'testRoots'} if index['schemaVersion'] in TEST_VERSIONS else value

    if (not isinstance(status, dict) or set(status) != {'schemaVersion', 'source', 'algorithm',
            'sections', 'diagnostics', 'summary', 'undocumentedEntries'} or
            status['schemaVersion'] != '0.4' or not isinstance(status['source'], dict) or
            document_source(status['source']) != document_source(index['source']) or
            not re.fullmatch('[0-9a-f]{40}', str(status['source'].get('commit', ''))) or
            not isinstance(status['algorithm'], str) or not status['algorithm'] or
            not isinstance(status['sections'], list) or not isinstance(status['diagnostics'], list)):
        raise ValueError('Document status must match the index source (including commit) and schema 0.4')

    def diagnostics(items):
        if not isinstance(items, list):
            raise ValueError('Invalid document diagnostics')
        for diag in items:
            if (not isinstance(diag, dict) or set(diag) != {'code', 'message', 'evidence'} or
                    not isinstance(diag['code'], str) or not isinstance(diag['message'], str)):
                raise ValueError('Invalid document diagnostic')
            check_evidence(diag['evidence'])  # Markdown metadata; never read as code.

    def fingerprint(value, current=False):
        required = {'algorithm', 'methods', 'entities', 'tables', 'sha256'}
        if (not isinstance(value, dict) or not required <= value.keys() or
                value.keys() - required - {'entry'} or not isinstance(value['algorithm'], str) or
                not re.fullmatch('[0-9a-f]{64}', str(value['sha256']))):
            raise ValueError('Invalid document fingerprint')
        if 'entry' in value:
            entry = value['entry']
            if (not isinstance(entry, dict) or set(entry) != {'httpMethod', 'path', 'pathResolved'} or
                    not isinstance(entry['httpMethod'], str) or not isinstance(entry['path'], str) or
                    type(entry['pathResolved']) is not bool):
                raise ValueError('Invalid fingerprint entry')
        for field in ('methods', 'entities', 'tables'):
            items = value[field]
            if not isinstance(items, list):
                raise ValueError('Invalid fingerprint items')
            ids = set()
            for item in items:
                if (not isinstance(item, dict) or not isinstance(item.get('id'), str) or
                        not item['id'] or item['id'] in ids):
                    raise ValueError('Invalid or repeated fingerprint ID')
                ids.add(item['id'])
                required_item = {'id', 'name', 'operations'} if field == 'tables' else {'id', 'evidence'}
                allowed = required_item if field == 'tables' else required_item | {'sha256', 'operations'}
                if not required_item <= item.keys() or item.keys() - allowed:
                    raise ValueError('Invalid fingerprint item fields')
                if 'sha256' in item and not re.fullmatch('[0-9a-f]{64}', str(item['sha256'])):
                    raise ValueError('Invalid fingerprint hash')
                if 'operations' in item and (not isinstance(item['operations'], list) or
                        any(op not in ('read', 'write', 'unknown') for op in item['operations']) or
                        item['operations'] != sorted(set(item['operations']))):
                    raise ValueError('Invalid fingerprint operations')
                if field == 'tables' and not isinstance(item['name'], str):
                    raise ValueError('Invalid fingerprint table name')
                if field != 'tables':
                    check_evidence(item['evidence'], sources if current else None, java=True)
                if current and field in ('methods', 'tables'):
                    node = nodes.get(item['id'])
                    if node is None or node['kind'] != ('symbol' if field == 'methods' else 'table'):
                        raise ValueError('Document fingerprint ID absent from index: ' + item['id'])
                    if field == 'methods' and item['evidence'] != node['evidence']:
                        raise ValueError('Current document method evidence differs from index')
                    if field == 'tables' and item['name'] != node['name']:
                        raise ValueError('Current document table name differs from index')

    def identity(record):
        analyzer = record.get('analyzer')
        if (not isinstance(analyzer, dict) or set(analyzer) != {'name', 'version'} or
                any(not isinstance(analyzer[key], str) or not analyzer[key].strip()
                    for key in ('name', 'version')) or
                not isinstance(record.get('schemaVersion'), str) or not record['schemaVersion'].strip()):
            raise ValueError('Invalid document analyzer/schema identity')

    def changes(items, before, after):
        if not isinstance(items, list):
            raise ValueError('Invalid document changes')
        for change in items:
            if not isinstance(change, dict) or not isinstance(change.get('kind'), str):
                raise ValueError('Invalid document change')
            kind = change['kind']
            special = kind in ('entry_changed', 'algorithm_changed')
            if not special and not re.fullmatch('(method|entity|table)_(added|removed|changed)', kind):
                raise ValueError('Unknown document change kind')
            action = kind.rsplit('_', 1)[1]
            sides = ['after'] if action == 'added' else ['before'] if action == 'removed' else ['before', 'after']
            fields = {'kind', *sides}
            operation_fields = {'operationsAdded', 'operationsRemoved'}
            if (not fields <= change.keys() or change.keys() - fields - operation_fields or
                    (operation_fields & change.keys() and (special or action != 'changed'))):
                raise ValueError('Invalid document change fields')
            for side in sides:
                fp = after if side == 'after' else before
                field = {'method': 'methods', 'entity': 'entities', 'table': 'tables'}.get(kind.split('_')[0])
                belongs = (fp is not None and
                           (change[side] == fp.get('entry' if kind == 'entry_changed' else 'algorithm')
                            if special else change[side] in fp[field]))
                if not belongs:
                    raise ValueError('Document change does not belong to its fingerprint version')
            if not special and action == 'changed' and change['before']['id'] != change['after']['id']:
                raise ValueError('Document change pairs different IDs')
            for name in operation_fields:
                if name in change and (not isinstance(change[name], list) or
                        any(op not in ('read', 'write', 'unknown') for op in change[name]) or
                        change[name] != sorted(set(change[name]))):
                    raise ValueError('Invalid changed operations')
            if operation_fields & change.keys():
                added = sorted(set(change['after'].get('operations', [])) - set(change['before'].get('operations', [])))
                removed = sorted(set(change['before'].get('operations', [])) - set(change['after'].get('operations', [])))
                if change.get('operationsAdded') != added or change.get('operationsRemoved') != removed:
                    raise ValueError('Changed operations differ from fingerprint versions')

    diagnostics(status['diagnostics'])
    counts = {state: 0 for state in DOC_STATES}
    covered = set()
    for section in status['sections']:
        required = {'id', 'explicitId', 'file', 'title', 'level', 'startLine', 'endLine',
                    'body', 'bindings', 'diagnostics', 'status'}
        title_fields = {'documentTitle', 'documentTitleSource'}
        if (not isinstance(section, dict) or not required <= section.keys() or
                section.keys() - required - title_fields - {'parentId'} or
                ('parentId' in section and (section.get('level') != 3 or
                    not isinstance(section['parentId'], str) or not section['parentId'])) or
                (bool(section.keys() & title_fields) and not title_fields <= section.keys()) or
                ('documentTitle' in section and (not isinstance(section['documentTitle'], str) or
                    not section['documentTitle'].strip() or '\n' in section['documentTitle'] or
                    '\r' in section['documentTitle'] or section['documentTitleSource'] not in ('marker', 'h1', 'filename'))) or
                any(not isinstance(section[key], str) for key in ('id', 'file', 'title', 'body')) or
                type(section['explicitId']) is not bool or type(section['level']) is not int or
                not 1 <= section['level'] <= 6 or section['status'] not in DOC_STATES or
                not isinstance(section['bindings'], list)):
            raise ValueError('Invalid document section')
        check_evidence({key: section[key] for key in ('file', 'startLine', 'endLine')})
        diagnostics(section['diagnostics'])
        invalid = any(d['code'] != 'IMPLICIT_SECTION_ID' for d in section['diagnostics'])
        states, binding_ids = [], set()
        for binding in section['bindings']:
            required_binding = {'kind', 'target', 'status', 'current', 'changes'}
            if (not isinstance(binding, dict) or not required_binding <= binding.keys() or
                    binding.keys() - required_binding - {'confirmed', 'baseline', 'analyzerScopeChanges',
                                                          'requiredBaselineCommit', 'message'} or
                    binding['kind'] not in ('entry', 'method', 'table') or
                    not isinstance(binding['target'], str) or not binding['target'] or
                    binding['status'] not in ('broken', 'needs_rebaseline', 'stale', 'unconfirmed', 'fresh') or
                    not isinstance(binding['changes'], list)):
                raise ValueError('Invalid document binding')
            key = (binding['kind'], binding['target'])
            if key in binding_ids:
                raise ValueError('Repeated document binding')
            binding_ids.add(key)
            target = nodes.get('table:' + binding['target'] if binding['kind'] == 'table' else binding['target'])
            # T7 document entry bindings remain HTTP-only; job support adds graph
            # entrypoints, not a new document-binding protocol.
            if binding['kind'] == 'entry' and target is not None and target.get('protocol') == 'job':
                target = None
            expected = {'entry': 'entrypoint', 'method': 'symbol', 'table': 'table'}[binding['kind']]
            if (target is not None and target['kind'] != expected) or ((target is None) != (binding['status'] == 'broken')):
                raise ValueError('Document binding target/status differs from index')
            current = binding['current']
            if binding['status'] == 'broken':
                if current is not None:
                    raise ValueError('Broken binding has a current fingerprint')
            else:
                fingerprint(current, current=True)
                if current['algorithm'] != status['algorithm']:
                    raise ValueError('Current fingerprint algorithm differs from status')
                if binding['kind'] == 'entry' and current.get('entry') != {
                        k: target[k] for k in ('httpMethod', 'path', 'pathResolved')}:
                    raise ValueError('Document entry fingerprint differs from index')
                if binding['kind'] == 'method' and [m['id'] for m in current['methods']] != [target['id']]:
                    raise ValueError('Document method fingerprint differs from target')
                if binding['kind'] == 'table' and [t['id'] for t in current['tables']] != [target['id']]:
                    raise ValueError('Document table fingerprint differs from target')
            confirmed = binding.get('confirmed')
            if confirmed is not None:
                required_confirmation = {'by', 'commit', 'fingerprint'}
                if (not isinstance(confirmed, dict) or not required_confirmation <= confirmed.keys() or
                        confirmed.keys() - required_confirmation - {'analyzer', 'schemaVersion'} or
                        not isinstance(confirmed['by'], str) or not confirmed['by'].strip() or
                        not re.fullmatch('[0-9a-f]{40}', str(confirmed['commit']))):
                    raise ValueError('Invalid document confirmation')
                if 'analyzer' in confirmed or 'schemaVersion' in confirmed:
                    identity(confirmed)  # Optional as a pair; old records stay unknown.
                fingerprint(confirmed['fingerprint'])
            if binding['status'] in ('stale', 'fresh', 'needs_rebaseline') and confirmed is None:
                raise ValueError('Confirmed binding lacks confirmation')
            if binding['status'] == 'unconfirmed' and confirmed is not None:
                raise ValueError('Unconfirmed binding has confirmation')
            if (binding['status'] == 'stale') != bool(binding['changes']):
                raise ValueError('Document changes do not match binding status')
            before = confirmed['fingerprint'] if confirmed else None
            has_baseline = 'baseline' in binding
            if has_baseline != ('analyzerScopeChanges' in binding):
                raise ValueError('Baseline and analyzer scope changes must be paired')
            if has_baseline:
                baseline = binding['baseline']
                if (confirmed is None or binding['status'] not in ('fresh', 'stale') or
                        not isinstance(baseline, dict) or
                        set(baseline) != {'commit', 'analyzer', 'schemaVersion', 'fingerprint'} or
                        baseline['commit'] != confirmed['commit']):
                    raise ValueError('Invalid document baseline')
                identity(baseline)
                if (baseline['analyzer'] != index['analyzer'] or
                        confirmed.get('analyzer') == index['analyzer']):
                    raise ValueError('Document baseline analyzer differs from current upgrade')
                if baseline['fingerprint'] is not None:
                    fingerprint(baseline['fingerprint'])
                    if (baseline['fingerprint']['algorithm'] != status['algorithm'] or
                            baseline['fingerprint']['sha256'] != fingerprint_digest(baseline['fingerprint'])):
                        raise ValueError('Invalid document baseline fingerprint digest/algorithm')
                before = baseline['fingerprint'] or empty_fingerprint(status['algorithm'])
                changes(binding['analyzerScopeChanges'], confirmed['fingerprint'], before)
            needs = binding['status'] == 'needs_rebaseline'
            if needs:
                if (has_baseline or binding.get('requiredBaselineCommit') != confirmed['commit'] or
                        confirmed.get('analyzer') == index['analyzer'] or
                        not isinstance(binding.get('message'), str) or
                        '--baseline-index ' + confirmed['commit'] + '=<index>' not in binding['message']):
                    raise ValueError('Invalid needs_rebaseline instruction')
            elif {'requiredBaselineCommit', 'message'} & binding.keys():
                raise ValueError('Baseline instruction requires needs_rebaseline')
            changes(binding['changes'], before, current)
            states.append(binding['status'])
            if not invalid and binding['kind'] == 'entry' and current is not None:
                covered.add(binding['target'])
        expected_state = 'invalid' if invalid else min(states, key=DOC_STATES.index) if states else 'unbound'
        if section['status'] != expected_state:
            raise ValueError('Document section status differs from binding statuses')
        counts[section['status']] += 1
    entries = {n['id'] for n in nodes.values()
               if n['kind'] == 'entrypoint' and n.get('protocol') != 'job'}
    summary = status['summary']
    # Historical 0.4 results omit the newly introduced zero count. Never mutate
    # their payload or guess missing confirmation identity metadata.
    if (not isinstance(summary, dict) or
            set(summary) not in (set(DOC_STATES), set(DOC_STATES) - {'needs_rebaseline'}) or
            any(type(value) is not int for value in summary.values()) or
            dict(summary, needs_rebaseline=summary.get('needs_rebaseline', 0)) != counts or
            status['undocumentedEntries'] != sorted(entries - covered)):
        raise ValueError('Document summary/undocumented entry IDs differ from explicit bindings')
    if uses_t10(status):
        for section in status['sections']:
            for binding in section['bindings']:
                if (binding['status'] in ('fresh', 'stale') and 'baseline' not in binding and
                        binding['confirmed'].get('analyzer') != index['analyzer']):
                    raise ValueError('Analyzer upgrade requires a baseline or needs_rebaseline')
    return status


def document_source_versions(status, sources, repo_root, source_map):
    """Read confirmed and baseline Java evidence only; never analyze Java text."""
    current = status['source']['commit']
    roots = {}
    root_commits = {Path(repo_root).resolve(): current}
    if source_map is not None:
        if not isinstance(source_map, dict):
            raise ValueError('source-map must be a commit-to-repo-root JSON object')
        for commit, value in source_map.items():
            if not re.fullmatch('[0-9a-f]{40}', str(commit)) or not isinstance(value, (str, Path)):
                raise ValueError('Invalid source-map commit/root')
            root = workspace_path(value, read_only=True).resolve(strict=True)
            if not root.is_dir() or (commit == current and root != Path(repo_root).resolve()):
                raise ValueError('Conflicting current commit source-map root')
            if root in root_commits and root_commits[root] != commit:
                raise ValueError('Conflicting source-map commits for the same repository root')
            root_commits[root] = commit
            roots[commit] = root
    by_commit = defaultdict(list)
    for section in status['sections']:
        for binding in section['bindings']:
            for name in ('confirmed', 'baseline'):
                record = binding.get(name)
                if record and record['fingerprint'] is not None:
                    for field in ('methods', 'entities'):
                        by_commit[record['commit']].extend(item['evidence'] for item in record['fingerprint'][field])
    versions = {}
    for commit, refs in sorted(by_commit.items()):
        if commit == current:
            for ev in refs:
                check_evidence(ev, sources, java=True)
        elif commit in roots:
            texts = {name: source_path(roots[commit], name).read_bytes().decode('utf-8')
                     for name in sorted({ev['file'] for ev in refs})}
            for ev in refs:
                check_evidence(ev, texts, java=True)
            versions[commit] = texts
    return versions


def config_definition_files(index):
    """T45 source allowlist comes only from explicit config definedIn evidence."""
    return {ev['file'] for node in index.get('nodes', []) if node.get('kind') == 'config'
            for ev in node.get('definedIn', [])}


def embed_config_sources(index, repo_root, sources):
    """Read original UTF-8 bytes, without scanning or executing the repository."""
    for file in sorted(config_definition_files(index)):
        sources[file] = source_path(Path(repo_root).resolve(strict=True), file).read_bytes().decode('utf-8')
    for node in index.get('nodes', []):
        if node.get('kind') == 'config':
            for ev in node.get('definedIn', []):
                if ev['endLine'] > len(sources[ev['file']].splitlines()):
                    raise ValueError('Invalid evidence range: ' + ev['file'])


def make_payload(index, repo_root, doc_status=None, source_map=None, *, workbench=True, document_titles=None,
                 feature_data=None, feature_status=None, plugin_safe=False):
    if plugin_safe:
        if any(value is not None for value in (doc_status, source_map, document_titles, feature_data, feature_status)):
            raise ValueError('Plugin generation does not load document or feature inputs')
        if __package__:
            from .plugin_privacy import plugin_index, redact_java_configurations, configuration_source_locations
        else:
            from plugin_privacy import plugin_index, redact_java_configurations, configuration_source_locations
        # Project before the general validator can traverse value-bearing
        # defaultValue/API/diagnostic extensions. Only metadata is consumed.
        config_locations = configuration_source_locations(index)
        raw_plugin_index = index
        index = plugin_index(index, local_display=True)
    validate_graph(index, plugin_safe=plugin_safe)
    root = Path(repo_root).resolve(strict=True)
    if not root.is_dir():
        raise ValueError('repo-root is not a directory')
    refs = list(evidences(index))
    roots = test_roots(index)
    for ev in refs:
        # Apply the test boundary to *every* nested evidence, including diagnostics
        # and rule metadata, before opening any source file. Never scan testRoots.
        safe_name(ev['file'])
        if is_test_file(ev['file']):
            check_test_evidence(ev, roots)
        start, end = ev['startLine'], ev['endLine']
        if (not isinstance(ev['file'], str) or type(start) is not int or
                type(end) is not int or start < 1 or end < start):
            raise ValueError('Invalid evidence: ' + repr(ev))
    config_aware = index['schemaVersion'] in ('0.8', '0.9', '0.10', '0.10.1', '0.11.0')
    # T45: embed exactly the configuration files cited by config definedIn.
    # Unrelated configuration diagnostics still cannot expand the file set.
    # All original UTF-8 text (including values/line endings) is preserved.
    definitions = config_definition_files(index)
    if plugin_safe:
        # Configuration/XML text can contain credentials outside indexed ranges.
        # Do not open those files at all, not even to count or validate lines.
        refs = [ev for ev in refs if ev['file'].endswith('.java')]
    elif config_aware:
        refs = [ev for ev in refs if ev['file'].endswith('.java') or
                ev['file'] in definitions or
                (index['schemaVersion'] in ('0.10', '0.10.1', '0.11.0') and ev['file'].endswith('.xml'))]
    paths = {name: source_path(root, name) for name in sorted({ev['file'] for ev in refs})}
    sources = {name: path.read_bytes().decode('utf-8') for name, path in paths.items()}
    if plugin_safe:
        sources, config_locations = redact_java_configurations(sources, config_locations, with_locations=True)
        # Default-definition metadata shares the same local configuration boundary
        # as its source, without changing the conservative AI projection contract.
        index = plugin_index(raw_plugin_index, local_display=True, configuration_locations=config_locations)
    for ev in refs:
        if ev['endLine'] > len(sources[ev['file']].splitlines()):
            raise ValueError('Invalid evidence range: ' + ev['file'])
    payload = {'index': index, 'sources': sources, 'derived': derive(index, plugin_safe=plugin_safe)}
    if plugin_safe:
        payload['privacy'] = {'mode': 'plugin', 'notice': '插件版暂不展示',
                              'configuration': 'keys-and-locations-only',
                              'java': 'local-source-configuration-defaults-hidden', 'nonJava': 'not-read'}
    if doc_status is not None:
        payload['docStatus'] = validate_doc_status(doc_status, index, sources)
        payload['sourceVersions'] = document_source_versions(doc_status, sources, root, source_map)
    elif source_map is not None:
        raise ValueError('source-map requires doc-status')
    if document_titles is not None:
        files = {section['file'] for section in (doc_status or {}).get('sections', [])}
        if (not isinstance(document_titles, dict) or any(
                file not in files or not isinstance(value, dict) or
                set(value) != {'documentTitle', 'documentTitleSource'} or
                not isinstance(value['documentTitle'], str) or not value['documentTitle'].strip() or
                any(char in value['documentTitle'] for char in '\r\n') or
                value['documentTitleSource'] not in ('marker', 'h1', 'filename')
                for file, value in document_titles.items())):
            raise ValueError('Invalid document title metadata')
    if feature_data is None and feature_status is not None:
        raise ValueError('feature-status requires feature-data')
    if feature_data is not None:
        if feature_status is None:
            if __package__:
                from .feature_verify import verify_features
            else:
                from feature_verify import verify_features
            feature_status = verify_features(feature_data, index, root, WORKSPACE)
        # Feature evidence adds explicitly cited material/Java text only;
        # config definedIn files are already embedded above, including values.
        # Invalid/pending evidence remains a labelled unavailable link.
        materials = {}
        for feature in feature_data.get('features', []):
            for statement in feature.get('statements', []):
                for evidence in statement.get('evidence', []):
                    name = evidence.get('file', '')
                    try:
                        safe_name(name)
                        if evidence.get('type') == 'code' and name.endswith('.java') and name not in sources:
                            sources[name] = source_path(root, name).read_bytes().decode('utf-8')
                        elif evidence.get('type') == 'material' and name not in materials:
                            materials[name] = source_path(WORKSPACE, name).read_bytes().decode('utf-8')
                    except (OSError, UnicodeError, ValueError):
                        pass  # The verifier supplies the concrete pending reason.
        payload['featureMaterials'] = dict(sorted(materials.items()))
    if workbench:
        payload['workbench'] = derive_workbench(index, payload['derived'], doc_status,
                                               document_titles=document_titles,
                                               feature_data=feature_data, feature_status=feature_status)
        if config_aware:
            payload['configs'] = derive_configuration(index, payload['workbench']['functions'])
    return payload


def _render_template(payload, *, linked, packed, workbench, t10):
    """Shared shell selection; payload here may contain metadata only."""
    if workbench:
        base, t10_template = ((LINKED_TEMPLATE, LINKED_T10_TEMPLATE) if linked else
                              (WORKBENCH_TEMPLATE, WORKBENCH_T10_TEMPLATE))
        template = t10_template if t10 else base
    else:
        template = T10_TEMPLATE if t10 else TEMPLATE
    if linked and payload.get('privacy', {}).get('mode') == 'plugin':
        template = plugin_history_template(template)
    if packed:
        source = "payload = JSON.parse($('#traqen-data').textContent);"
        if template.count(source) != 1:
            raise ValueError('Expected exactly one payload loader')
        template = template.replace('  let payload;', UNPACK_JS + '  let payload;').replace(
            source, "payload = unpackPayload(JSON.parse($('#traqen-data').textContent));")
    if template.count('@@PAYLOAD@@') != 1:
        raise ValueError('Expected exactly one payload placeholder')
    if '@@TOP_BAR@@' in template:
        top_bar = json.dumps(top_bar_metadata(payload), ensure_ascii=True, sort_keys=True,
                             separators=(',', ':')).replace('&', '\\u0026').replace('<', '\\u003c').replace('>', '\\u003e')
        template = template.replace('@@TOP_BAR@@', top_bar)
    return template


def iter_render_packed(artifact, *, linked=False):
    """Independent packed-render: validate, inspect metadata, stream unchanged data.

    No full unpack, derive, source reads, or second pack is performed.
    """
    if __package__:
        from .packed_artifact import validate, render_facts, json_chunks
    else:
        from packed_artifact import validate, render_facts, json_chunks
    validate(artifact)
    facts, workbench, t10 = render_facts(artifact)
    template = _render_template(facts, linked=linked, packed=True, workbench=workbench, t10=t10)
    before, after = template.split('@@PAYLOAD@@')
    yield before
    yield from json_chunks(artifact, escape_html=True)
    yield after.rstrip('\n') + '\n'


def render_packed(artifact, *, linked=False):
    """String convenience API; staged transport uses iter_render_packed instead."""
    return ''.join(iter_render_packed(artifact, linked=linked))


def render(payload, *, linked=False):
    """Render raw historical inputs compatibly; linked navigation stays opt-in."""
    if __package__:
        from .packed_artifact import json_chunks
    else:
        from packed_artifact import json_chunks
    packed = 'workbench' in payload and payload['index']['schemaVersion'] in ('0.8', '0.9', '0.10', '0.10.1', '0.11.0')
    template = _render_template(payload, linked=linked, packed=packed,
                                workbench='workbench' in payload, t10=uses_t10(payload.get('docStatus')))
    data = ''.join(json_chunks(pack(payload, compact=True) if packed else payload, escape_html=True))
    return template.replace('@@PAYLOAD@@', data).rstrip('\n') + '\n'


def workspace_path(value, *, read_only=False):
    boundary = INPUT_WORKSPACE if read_only else WORKSPACE
    path = Path(value).absolute()
    if not path.resolve().is_relative_to(boundary):
        raise ValueError('CLI paths must stay inside the workspace')
    for part in (path, *path.parents):
        if part == boundary.parent:
            break
        if part.is_symlink():
            raise ValueError('CLI paths must not contain symlinks')
    return path


def atomic_write(out, output):
    """Replace a verified workspace pathname, never overwrite a linked inode."""
    out = workspace_path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(prefix='.traqen-view-', suffix='.tmp', dir=out.parent)
    temporary = Path(name)
    # Both replace/unlink targets are checked absolute workspace paths.
    if temporary.resolve().parent != out.parent.resolve():
        os.close(fd)
        raise ValueError('Unexpected temporary output path')
    try:
        with os.fdopen(fd, 'wb') as stream:
            stream.write(output)
        workspace_path(out)
        os.replace(temporary, out)
    finally:
        if temporary.exists():
            workspace_path(temporary)
            temporary.unlink()


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--index', required=True, type=Path)
    parser.add_argument('--repo-root', required=True, type=Path)
    parser.add_argument('--out', required=True, type=Path)
    parser.add_argument('--doc-status', type=Path, help='traqen-docs check JSON for the same index source')
    parser.add_argument('--feature-data', type=Path, help='T26 explicit feature JSON')
    parser.add_argument('--feature-status', type=Path, help='T26 deterministic verification JSON')
    parser.add_argument('--source-map', type=Path, help='JSON object: confirmed commit -> workspace repo root')
    parser.add_argument('--doc-root', type=Path, help='Read document title metadata without altering doc-status')
    args = parser.parse_args(argv)
    try:
        index_path = workspace_path(args.index, read_only=True)
        repo = workspace_path(args.repo_root, read_only=True)
        out = workspace_path(args.out)
        if out.resolve().is_relative_to(WORKSPACE / 'corpus'):
            raise ValueError('Output must not write into the read-only corpus')
        if out.suffix != '.html' or out.resolve().is_relative_to(repo.resolve()) or out.resolve() == index_path.resolve():
            raise ValueError('Output must be an HTML file outside the source repository')
        index = json.loads(index_path.read_bytes().decode('utf-8'))
        status = json.loads(workspace_path(args.doc_status).read_bytes().decode('utf-8')) if args.doc_status else None
        source_map = json.loads(workspace_path(args.source_map).read_bytes().decode('utf-8')) if args.source_map else None
        document_titles = None
        if args.doc_root:
            if status is None:
                raise ValueError('doc-root requires doc-status')
            document_root = workspace_path(args.doc_root, read_only=True)
            if out.resolve().is_relative_to(document_root.resolve()):
                raise ValueError('Output must be outside the document root')
            if str(WORKSPACE) not in sys.path:
                sys.path.insert(0, str(WORKSPACE))
            from docbinding.binding import parse_documents
            sections, diagnostics = parse_documents(document_root)
            if diagnostics:
                raise ValueError('Invalid document title metadata or bindings in doc-root')
            document_titles = {section['file']: {key: section[key] for key in
                               ('documentTitle', 'documentTitleSource')} for section in sections}
        feature_data = json.loads(workspace_path(args.feature_data, read_only=True).read_bytes().decode('utf-8')) if args.feature_data else None
        # The production pay index defaults to T26. An unrelated historical index
        # must not silently inherit pay feature IDs; explicit API inputs stay optional.
        default_features = WORKSPACE / 'knowledge/pay.features.json'
        if feature_data is None and default_features.is_file():
            candidate = json.loads(workspace_path(default_features, read_only=True).read_bytes().decode('utf-8'))
            if candidate.get('source', {}).get('indexCommit') == index.get('source', {}).get('commit'):
                feature_data = candidate
        feature_status = json.loads(workspace_path(args.feature_status, read_only=True).read_bytes().decode('utf-8')) if args.feature_status else None
        payload = make_payload(index, repo, status, source_map, document_titles=document_titles,
                               feature_data=feature_data, feature_status=feature_status)
        if source_map and any(out.resolve().is_relative_to(workspace_path(root).resolve()) for root in source_map.values()):
            raise ValueError('Output must be outside every source-map repository')
        if any(out.resolve() == workspace_path(path).resolve() for path in
               (args.doc_status, args.source_map, args.feature_data, args.feature_status,
                default_features if feature_data is not None else None) if path):
            raise ValueError('Output must not replace document status or source-map inputs')
        output = render(payload, linked=feature_data is not None).encode('utf-8')
        atomic_write(out, output)
        print(f"Embedded {len(payload['sources'])} source files; {len(output)} HTML bytes")
    except (OSError, UnicodeError, ValueError, KeyError, TypeError) as error:
        parser.exit(2, 'traqen-view: ' + str(error) + '\n')
    return 0


if __name__ == '__main__':
    sys.exit(main())
