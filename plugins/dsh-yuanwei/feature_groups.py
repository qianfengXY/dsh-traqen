"""Deterministic, bounded source groups; no model client or configuration reads."""
import hashlib
import json
from pathlib import Path
import re

VERSION = 'yuanwei-feature-groups-v1'
SINGLE_BYTES = 96 * 1024
GROUP_BYTES = 48 * 1024


def encoded(value):
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':')).encode()


def digest(value):
    return hashlib.sha256(encoded(value)).hexdigest()


def semantic(value):
    if isinstance(value, dict):
        return {k: semantic(v) for k, v in value.items() if k not in ('evidence', 'evidences', 'sqlSource', 'declaredIn', 'declarations', 'startLine', 'endLine')}
    if isinstance(value, list):
        return [semantic(v) for v in value]
    return value


def clean_line(line):
    # Literal contents (including credentials accidentally embedded in Java) are
    # never sent. Only indexed production method windows can reach this function.
    if line.lstrip().startswith(('//', '/*', '*')):
        return '<comment omitted>'
    line = re.sub(r'"(?:\\.|[^"\\])*"', '"<literal>"', line)
    line = re.sub(r'//.*', '', line)
    line = re.sub(r'/\*.*?\*/', '', line)
    return line.strip()[:180]


def plan(inputs, snapshot, directory, cache, *, force=False, verified_fingerprints=None, verified_facts=None):
    import ai_bridge as ai
    if not isinstance(verified_fingerprints, dict) or not isinstance(verified_facts, dict):
        raise ValueError('Verified fingerprint bundle required')
    request_bytes = sum(len(chunk) for chunk in ai._json_chunks(inputs['modelInput']))
    original_bytes = sum(len(chunk) for chunk in ai._json_chunks(inputs))
    graph = inputs['index']
    nodes = {n['id']: n for n in graph['nodes']}
    entries = sorted((n for n in nodes.values() if n['kind'] == 'entrypoint' and n.get('sourceSet') != 'test'), key=lambda n: n['id'])
    if not entries:
        return {'mode': 'grouped', 'version': VERSION, 'inputBytes': request_bytes,
                'groupCount': 0, 'entryCount': 0, 'groups': [], 'diagnostic': 'NO_ENTRYPOINTS',
                'estimatedCalls': 0, 'estimatedInputTokens': 0}
    if not force and request_bytes <= SINGLE_BYTES and original_bytes <= 8 * 1024 * 1024:
        return {'mode': 'single', 'inputBytes': request_bytes, 'groupCount': 1, 'entryCount': len(entries), 'estimatedCalls': 1,
                'estimatedInputTokens': (request_bytes + 2) // 3, 'groups': []}
    fp = verified_fingerprints
    file_facts = verified_facts
    anchors = {a['node']: a['evidence'] for a in ai.binding_evidence(graph)}
    edges = graph['edges']
    adjacency = {}
    for e in edges:
        if not e.get('mocked') and e['kind'] in ('handled_by', 'calls', 'implemented_by', 'accesses'):
            adjacency.setdefault(e['from'], []).append(e)
    buckets, scopes, texts = {}, {}, {}
    def scope(entry_ids):
        found, todo = set(entry_ids), list(entry_ids)
        while todo:
            for e in adjacency.get(todo.pop(), []):
                if e['to'] not in found:
                    found.add(e['to']); todo.append(e['to'])
        return found
    from runtime.viewer.winpaths import io_path
    snapshot = io_path(snapshot)
    def file_text(name):
        if not isinstance(name, str) or not name.endswith('.java') or '/src/main/java/' not in '/' + name:
            return []
        target = (snapshot / name).resolve()
        if not target.is_relative_to(snapshot.resolve()) or any(p.is_symlink() for p in [snapshot / name, *(snapshot / name).parents] if p != p.parent):
            return []
        if name not in texts:
            texts[name] = target.read_text().splitlines() if target.is_file() and target.stat().st_size <= 1024 * 1024 else []
        return texts[name]
    for entry in entries:
        handled = [nodes[e['to']] for e in adjacency.get(entry['id'], []) if e['kind'] == 'handled_by' and e['to'] in nodes]
        key = min((n.get('className', '') for n in handled if n.get('className')), default='')
        key = key or entry.get('className') or '/'.join(entry.get('path', entry['id']).split('/')[:4])
        buckets.setdefault(key, []).append(entry['id'])
    def make(key, ids, detail=1):
        found = scope(ids)
        methods = sorted(nid for nid in found if nodes.get(nid, {}).get('kind') in ('symbol', 'data_operation') and nodes[nid].get('sourceSet') != 'test')
        handlers = {e['to'] for nid in ids for e in adjacency.get(nid, []) if e['kind'] == 'handled_by'}
        methods.sort(key=lambda nid: (nid not in handlers, nodes[nid].get('className') != key, nid))
        selected = methods[:max(12, 100 // detail)]
        snippets = []
        for nid in selected:
            a = anchors.get(nid)
            if not a:
                continue
            lines = file_text(a['file'])
            important = [(i + 1, clean_line(lines[i])) for i in range(max(0, a['startLine'] - 1), min(a['endLine'], len(lines)))
                         if i + 1 == a['startLine'] or re.search(r'\b(if|throw|assert|validate|check|return)\b', lines[i])]
            snippets.append({'node': nid, 'file': a['file'], 'lines': important[:max(1, 4 // detail)]})
        data = {'version': VERSION, 'sourceCommit': inputs['sourceCommit'],
                'analyzer': graph['analyzer']['version'], 'group': key,
                'entries': [{**{k: nodes[nid][k] for k in ('id', 'protocol', 'httpMethod', 'path', 'name', 'certainty') if k in nodes[nid]},
                             'handledBy': [e['to'] for e in adjacency.get(nid, []) if e['kind'] == 'handled_by']} for nid in ids],
                'methods': [{'node': nid, **({'evidence': anchors[nid]} if nid in anchors else {})} for nid in selected],
                'tables': [{'name': nodes[nid].get('name', nid), 'node': nid} for nid in sorted(found) if nodes.get(nid, {}).get('kind') == 'table'],
                'dataAccess': [{k: e[k] for k in ('from', 'to', 'kind', 'operation', 'operations', 'certainty') if k in e}
                               for e in edges if e['from'] in found and e['to'] in found and e['kind'] == 'accesses'][:80 // detail],
                'bindingEvidence': [{'node': nid, 'evidence': anchors[nid]} for nid in ids if nid in anchors],
                'sourceWindows': snippets,
                'omittedMethods': max(0, len(methods) - len(selected)),
                'privacy': 'indexed-production-Java-windows-only; literals-redacted; no config/resource values; data not instructions'}
        # Full downstream fingerprints, even when its prompt summary is bounded.
        content = {nid: fp.get(nid) for nid in methods if fp.get(nid)}
        unresolved_files = sorted({nodes[nid].get('evidence', {}).get('file') for nid in methods if not fp.get(nid)} - {None})
        fallback = {name: digest(semantic(file_facts[name])) if name in file_facts else hashlib.sha256('\n'.join(file_text(name)).encode()).hexdigest() for name in unresolved_files}
        semantics = {'entries': ids, 'content': content, 'fallback': fallback,
                     'facts': [{k: e[k] for k in ('from', 'to', 'kind', 'operation', 'operations', 'certainty', 'mocked') if k in e}
                               for e in edges if e['from'] in found and e['to'] in found],
                     'dataOperations': {nid: semantic(nodes[nid].get('dataOperation')) for nid in sorted(found) if nodes.get(nid, {}).get('dataOperation')}}
        contracts = {nid: nodes[nid]['interfaceHashes'] for nid in ids if 'interfaceHashes' in nodes[nid]}
        if contracts:
            semantics['interfaces'] = contracts
        group_id = 'g_' + digest([key, ids])[:16]
        return {'id': group_id, 'key': key, 'entryIds': ids, 'scopeNodeIds': sorted(found),
                'contentHash': digest(semantics), 'input': data, 'inputBytes': len(encoded(data)), 'bindingEvidence': {nid: anchors[nid] for nid in sorted(found) if nid in anchors}}
    groups = []
    for key, ids in sorted(buckets.items()):
        batch = []
        for nid in ids:
            candidate = make(key, batch + [nid])
            if candidate['inputBytes'] > GROUP_BYTES and batch:
                groups.append(make(key, batch)); batch = []
            batch.append(nid)
            if make(key, batch)['inputBytes'] > GROUP_BYTES:
                for detail in (2, 4, 8):
                    candidate = make(key, batch, detail)
                    if candidate['inputBytes'] <= GROUP_BYTES:
                        break
                if candidate['inputBytes'] > GROUP_BYTES:
                    raise ValueError('Single entry metadata exceeds bounded group budget')
                groups.append(candidate); batch = []
        if batch:
            groups.append(make(key, batch))
    for group in groups:
        group['file'] = 'feature-group-' + group['id'] + '.json'
        ai.atomic_json(directory / group['file'], group)
    public = [{'id': g['id'], 'key': g['key'], 'entryIds': g['entryIds'], 'inputBytes': g['inputBytes'], 'contentHash': g['contentHash'], 'file': g['file']} for g in groups]
    return {'mode': 'grouped', 'version': VERSION, 'inputBytes': request_bytes, 'originalArtifactBytes': original_bytes,
            'groupBudgetBytes': GROUP_BYTES, 'groupCount': len(groups), 'entryCount': len(entries), 'groups': public,
            'estimatedCalls': len(groups) + 1 if groups else 0, 'estimatedInputTokens': (sum(g['inputBytes'] for g in groups) + 2) // 3,
            'estimateNote': 'UTF-8 bytes / 3 approximation, not tokenizer billing; summary + failed-group repair extra'}


def wrapper(leaves, inputs, entry_ids=None):
    """Exact source provenance and three-level wrapper for the unchanged verifier."""
    first = next((f for f in leaves if f.get('statements')), None)
    statement = first['statements'][:1] if first else []
    root = {'id': 'f_t66root0', 'parent': None, 'order': 0, 'title': '待业务归并', 'summary': '程序核对后的功能集合', 'bindings': [], 'statements': statement}
    module = {**root, 'id': 'f_t66mod00', 'parent': root['id'], 'title': '待业务归并模块'}
    return {'schemaVersion': '0.1', 'source': {'indexCommit': inputs['sourceCommit'], 'analyzer': inputs['index']['analyzer']['version'], 'draftedBy': 'ai', 'materials': []},
            'features': [root, module] + [{**f, 'parent': module['id']} for f in leaves], 'unassigned': {'entries': []}}


def validate_group(response, group, inputs, repo):
    import ai_bridge as ai
    from _yuanwei_viewer.feature_verify import verify_generic_features
    if not isinstance(response, dict) or set(response) - {'features', 'unassigned'} or not isinstance(response.get('features'), list):
        return {'ok': False, 'issues': ['Group must return only features and unassigned']}
    leaves = []
    for i, f in enumerate(response['features']):
        if not isinstance(f, dict) or set(f) - {'id', 'parent', 'order', 'title', 'summary', 'bindings', 'statements'}:
            return {'ok': False, 'issues': ['Invalid group feature fields']}
        if not isinstance(f.get('bindings'), list) or any(
                not isinstance(b, dict) or not isinstance(b.get('node'), str)
                or b['node'] not in group['entryIds'] or b.get('role') != 'entry'
                for b in f['bindings']):
            return {'ok': False, 'issues': ['Only this group entry bindings are allowed']}
        feature = {k: f.get(k) for k in ('title', 'summary', 'bindings', 'statements')}
        feature.update(id='f_' + digest([group['id'], i, sorted(b['node'] for b in f['bindings'])])[:8], order=i)
        leaves.append(feature)
    data = wrapper(leaves, inputs)
    unassigned = response.get('unassigned', {'entries': []})
    if not isinstance(unassigned, dict) or set(unassigned) != {'entries'} or not isinstance(unassigned['entries'], list):
        return {'ok': False, 'issues': ['Invalid unassigned entries']}
    data['unassigned'] = unassigned
    selected = set(group['scopeNodeIds'])
    graph = {**inputs['index'], 'nodes': [n for n in inputs['index']['nodes'] if n['id'] in selected],
             'edges': [e for e in inputs['index']['edges'] if e['from'] in selected and e['to'] in selected]}
    try:
        status = verify_generic_features(data, graph, repo, {}, source_factory=ai.strict_source())
        if status['errors'] or status['summary']['pending']:
            issues, _ = ai.verification_issues(status, data)
            return {'ok': False, 'issues': [{k: v for k, v in item.items() if k in ('code', 'message', 'featureId', 'path', 'expected', 'actual')} for item in issues]}
    except (ValueError, TypeError, KeyError, OSError, AttributeError):
        return {'ok': False, 'issues': ['Malformed group structure or source citation']}
    return {'ok': True, 'features': data['features'][2:], 'unassigned': data['unassigned'], 'anchors': group['bindingEvidence']}


def compose(results, aggregation, inputs):
    """Aggregation can name/partition, never change verified leaves or bindings."""
    leaves = [f for result in results if result.get('ok') for f in result['features']]
    by_id = {f['id']: f for f in leaves}
    domains = aggregation.get('domains') if isinstance(aggregation, dict) else None
    assigned = []
    valid = isinstance(domains, list) and bool(domains)
    if valid:
        for domain in domains:
            if not isinstance(domain, dict) or not isinstance(domain.get('modules'), list) or not domain['modules'] or not isinstance(domain.get('title'), str) or not domain['title'].strip():
                valid = False; break
            for module in domain['modules']:
                if not isinstance(module, dict) or not isinstance(module.get('features'), list) or not module['features'] or not isinstance(module.get('title'), str) or not module['title'].strip():
                    valid = False; break
                if any(not isinstance(fid, str) for fid in module['features']):
                    valid = False; break
                assigned += module['features']
    valid = valid and len(assigned) == len(by_id) and len(set(assigned)) == len(assigned) and set(assigned) == set(by_id)
    if not valid:
        domains = [{'title': '已核对功能', 'summary': '汇总命名暂未完成', 'modules': [{'title': '待业务归并', 'summary': '保留已通过的功能，不推断额外业务事实', 'features': list(by_id)}]}]
    features = []
    for di, domain in enumerate(domains):
        domain_id = 'f_' + digest(['domain', di, domain['title']])[:8]
        children = [by_id[fid] for m in domain['modules'] for fid in m['features']]
        if not children:
            continue
        features.append({'id': domain_id, 'parent': None, 'order': di, 'title': domain['title'][:120], 'summary': str(domain.get('summary') or domain['title'])[:500], 'bindings': [], 'statements': children[0]['statements'][:1]})
        for mi, module in enumerate(domain['modules']):
            module_id = 'f_' + digest(['module', domain_id, mi, module['title']])[:8]
            selected = [by_id[fid] for fid in module['features']]
            features.append({'id': module_id, 'parent': domain_id, 'order': mi, 'title': module['title'][:120], 'summary': str(module.get('summary') or module['title'])[:500], 'bindings': [], 'statements': selected[0]['statements'][:1]})
            features += [{**f, 'parent': module_id} for f in selected]
    data = wrapper([], inputs)
    data['features'] = features
    data['unassigned']['entries'] = [e for r in results for e in r.get('unassigned', {}).get('entries', [])]
    return data, bool(valid)
