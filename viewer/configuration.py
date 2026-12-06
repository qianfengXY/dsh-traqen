"""0.8 configuration contract and generator-only reachability projections.

Configuration definitions are location metadata, never embeddable source files.
"""
import re
from collections import defaultdict
import heapq


LEVELS = ('certain', 'ambiguous', 'unresolved')
RANK = {name: rank for rank, name in enumerate(LEVELS)}
FLOW = frozenset(('handled_by', 'calls', 'implemented_by', 'registers'))


def derive_configuration(index, functions):
    """Project config reads over explicit flow, never tests/rules/table edges.

    A function starts at its explicit entries and T13 method members (including
    direct bound methods/table accessors). This configuration-only traversal does
    not change T13 membership, table operations, sharing, or test associations.
    Weakest edge wins along a path; strongest path wins per method/key. Reader
    certainty remains independent even when another reader certifies the key.
    """
    nodes = {node['id']: node for node in index['nodes']}
    adjacency, reads = defaultdict(list), defaultdict(list)
    for edge in index['edges']:
        if edge['kind'] in FLOW:
            adjacency[edge['from']].append(edge)
        elif edge['kind'] == 'reads_config':
            reads[edge['from']].append(edge)

    def project(seeds):
        best = dict(seeds)
        queue = [(rank, nid) for nid, rank in best.items()]
        heapq.heapify(queue)
        while queue:
            rank, nid = heapq.heappop(queue)
            if best[nid] != rank:
                continue
            for edge in adjacency.get(nid, ()):
                target, level = edge['to'], max(rank, RANK[edge['certainty']])
                if level < best.get(target, 3):
                    best[target] = level
                    heapq.heappush(queue, (level, target))
        keys = defaultdict(dict)
        for method, rank in sorted(best.items()):
            for edge in reads.get(method, ()):
                level = max(rank, RANK[edge['certainty']])
                reader = keys[edge['to']].setdefault(method, {'rank': level, 'locations': set()})
                reader['rank'] = min(reader['rank'], level)
                for ev in edge.get('evidences', [edge['evidence']]):
                    reader['locations'].add((ev['file'], ev['startLine'], ev['endLine']))
        return [{'id': key, 'certainty': LEVELS[min(reader['rank'] for reader in readers.values())],
                 'readers': [{'id': method, 'certainty': LEVELS[reader['rank']],
                              'evidences': [{'file': file, 'startLine': start, 'endLine': end}
                                            for file, start, end in sorted(reader['locations'])]}
                             for method, reader in sorted(readers.items())]}
                for key, readers in sorted(keys.items())]

    entries = {nid: project({nid: 0}) for nid, node in sorted(nodes.items()) if node['kind'] == 'entrypoint'}
    by_function = {fid: project({**{nid: RANK[level] for nid, level in function['methodReach'].items()},
                                **{nid: 0 for nid in function['entries']}})
                   for fid, function in sorted(functions.items())}
    reverse = {nid: {'methods': sorted({edge['from'] for edge in index['edges']
                                       if edge['kind'] == 'reads_config' and edge['to'] == nid}),
                     'entries': [], 'functions': []}
               for nid, node in sorted(nodes.items()) if node['kind'] == 'config'}
    for category, records in (('entries', entries), ('functions', by_function)):
        for owner, keys in records.items():
            for key in keys:
                reverse[key['id']][category].append({'id': owner, 'certainty': key['certainty']})
    return {'entries': entries, 'functions': by_function, 'reverse': reverse}


def validate_configuration(index, nodes, check_evidence, safe_name, is_test_file, *,
                           plugin_safe=False, check_test_location=None):
    """Reject value-bearing metadata and invalid configuration endpoints early."""
    version = index['schemaVersion']
    files = index['source'].get('configFiles', [])
    if not isinstance(files, list) or (files and version not in ('0.8', '0.9', '0.10', '0.10.1', '0.11.0')):
        raise ValueError('configFiles requires schema 0.8 or 0.9 and an array')
    for file in files:
        safe_name(file)
        if not file.endswith(('.yaml', '.yml', '.properties')):
            raise ValueError('Unsupported explicit configuration file')
    if len(files) != len(set(files)):
        raise ValueError('configFiles must be unique')

    def locations(items, *, definition=False):
        if not isinstance(items, list):
            raise ValueError('Configuration locations must be arrays')
        keys = []
        for ev in items:
            check_evidence(ev)
            if set(ev) != {'file', 'startLine', 'endLine'}:
                raise ValueError('Configuration evidence contains extra fields')
            if definition:
                if ev['file'] not in files:
                    raise ValueError('Configuration definition outside explicit configFiles')
            elif not ev['file'].endswith('.java'):
                raise ValueError('Configuration declaration/read must be production Java')
            elif is_test_file(ev['file']):
                if not plugin_safe or check_test_location is None:
                    raise ValueError('Configuration declaration/read must be production Java')
                # Plugin --all-methods includes test helpers reading config keys.
                # The caller must enforce the same explicit testRoots boundary.
                check_test_location(ev)
            keys.append((ev['file'], ev['startLine'], ev['endLine']))
        if len(keys) != len(set(keys)):
            raise ValueError('Configuration locations must be unique')

    for node in nodes.values():
        if node['kind'] != 'config':
            continue
        required = {'id', 'kind', 'key', 'dynamic', 'definedIn', 'declarations'}
        if (version not in ('0.8', '0.9', '0.10', '0.10.1', '0.11.0') or not required <= node.keys() or node.keys() - required - ({'hasDefault', 'defaultValue'} if version in ('0.10.1', '0.11.0') else {'hasDefault'}) or
                not isinstance(node['key'], str) or not re.fullmatch(r'[^\s]+', node['key']) or
                node['id'] != 'config:' + node['key'] or type(node['dynamic']) is not bool or
                ('hasDefault' in node and node['hasDefault'] is not True)):
            raise ValueError('Invalid schema 0.8/0.9 configuration node')
        locations(node['definedIn'], definition=True)
        locations(node['declarations'])
        if 'defaultValue' in node:
            default = node['defaultValue']
            if (not isinstance(default, dict) or 'expr' not in default or
                    default.keys() - {'expr', 'value', 'evidence'} or
                    not isinstance(default['expr'], str) or
                    ('value' in default and not (default['value'] is None or
                     type(default['value']) in (str, int, float, bool)))):
                raise ValueError('Invalid configuration defaultValue')
            if 'evidence' in default:
                locations([default['evidence']])
    for edge in index['edges']:
        if edge['kind'] != 'reads_config':
            continue
        required = {'from', 'to', 'kind', 'origin', 'certainty', 'evidence'}
        if (version not in ('0.8', '0.9', '0.10', '0.10.1', '0.11.0') or not required <= edge.keys() or edge.keys() - required - {'evidences'} or
                edge['origin'] != 'derived' or edge['certainty'] != 'certain'):
            raise ValueError('Invalid schema 0.8/0.9 reads_config edge')
        locations([edge['evidence']])
        if 'evidences' in edge:
            locations(edge['evidences'])
            if len(edge['evidences']) < 2 or edge['evidence'] not in edge['evidences']:
                raise ValueError('Invalid aggregated configuration evidence')
