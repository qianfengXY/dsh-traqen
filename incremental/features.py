"""Pure affected-feature classification. Never regenerates a tree or calls a model."""
from __future__ import annotations
from copy import deepcopy
from viewer.feature_verify import feature_scope

FLOW = frozenset(('handled_by', 'calls', 'implemented_by', 'registers'))


def _semantic(value):
    # Source coordinates and diagnostic wording are provenance, not method content.
    if isinstance(value, dict):
        return {k: _semantic(v) for k, v in value.items() if k not in
                ('evidence', 'evidences', 'declaredIn', 'declarations', 'unresolvedCalls', 'apiDoc', 'documentation')}
    if isinstance(value, list):
        return [_semantic(v) for v in value]
    return value


def _signature(graph, scope, fingerprints):
    nodes = {n['id']: n for n in graph.get('nodes', [])}
    selected = set(scope['nodes'])
    edges, targets, missing = [], set(), []
    for edge in graph.get('edges', []):
        if edge.get('from') not in selected or edge.get('mocked'):
            continue
        if edge.get('kind') in FLOW or edge.get('kind') in ('accesses', 'reads_config', 'uses_config'):
            edges.append(_semantic(edge))
            targets.add(edge['to'])
    facts = {}
    for identity in sorted(selected | targets):
        node = nodes.get(identity)
        if not node:
            continue
        if node.get('kind') == 'symbol':
            if identity not in fingerprints:
                missing.append(identity)
            facts[identity] = {'contentSha256': fingerprints.get(identity),
                               'dataOperation': _semantic(node.get('dataOperation'))}
        else:
            facts[identity] = _semantic(node)
    import json
    return {'nodes': facts, 'edges': sorted(edges, key=lambda e: json.dumps(e, sort_keys=True))}, missing


def affected_features(old_graph, new_graph, bindings, old_fingerprints, new_fingerprints, *, include_descendants=True):
    """Return statuses + refreshed ranges without modifying any input.

    Fingerprints are SourceFingerprints AST content hashes (comments/ranges removed),
    joined by stable method identity, never by a line-number equality shortcut.
    Missing/ambiguous fingerprints fail closed to the explicit exception list.
    """
    data = bindings if isinstance(bindings, dict) else {'features': bindings}
    features, exceptions, bound_entries = [], [], set()
    new_nodes = {n['id']: n for n in new_graph.get('nodes', [])}
    for feature in sorted(data.get('features', []), key=lambda f: f['id']):
        identity = feature['id']
        old_scope = feature_scope(data, old_graph, identity, include_descendants=include_descendants)
        new_scope = feature_scope(data, new_graph, identity, include_descendants=include_descendants)
        old, missing_old = _signature(old_graph, old_scope, old_fingerprints)
        new, missing_new = _signature(new_graph, new_scope, new_fingerprints)
        bound_entries.update(b['node'] for b in new_scope['bindings'] if b['role'] == 'entry')
        missing = sorted(set(missing_old + missing_new))
        if missing or not old_scope['bindings']:
            status = '需要你看'
            reasons = ['missing-content-fingerprint'] if missing else ['missing-baseline-binding']
            exceptions.append({'id': identity, 'reasons': reasons, 'methods': missing})
        else:
            status = '与代码一致' if old == new else '待更新'
            reasons = [] if old == new else ['source-content-or-scope-changed']
        changed_methods = sorted(method for method in set(old_scope['methods']) | set(new_scope['methods'])
                                 if old_fingerprints.get(method) != new_fingerprints.get(method))
        features.append({'id': identity, 'status': status, 'reasons': reasons, 'changedMethods': changed_methods,
                         'methods': new_scope['methods'],
                         'refreshedEvidence': {node: deepcopy(new_nodes[node]['evidence']) for node in new_scope['nodes']
                                               if node in new_nodes and 'evidence' in new_nodes[node]},
                         'refreshedDeclarations': {node: {key: deepcopy(new_nodes[node][key])
                                                               for key in ('declaredIn', 'declarations') if key in new_nodes[node]}
                                                   for node in new_scope['nodes'] if node in new_nodes and
                                                   any(key in new_nodes[node] for key in ('declaredIn', 'declarations'))}})
    old_entries = {n['id'] for n in old_graph.get('nodes', []) if n.get('kind') == 'entrypoint'}
    unassigned = [{'node': node['id'], 'status': '未归属', 'isNew': node['id'] not in old_entries}
                  for node in sorted(new_nodes.values(), key=lambda n: n['id'])
                  if node.get('kind') == 'entrypoint' and node['id'] not in bound_entries]
    return {'features': features, 'unassignedEntries': unassigned, 'exceptions': exceptions,
            'updateFeatureIds': [f['id'] for f in features if f['status'] == '待更新']}
