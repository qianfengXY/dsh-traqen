"""T23 business hierarchy and chain confidence. No I/O or display ordinals.

Ancestry is document structure, not a new call edge. Own confidence uses the
complete T16 implementation, before child associations are unioned into parents.
"""
from collections import defaultdict
from copy import deepcopy
from pathlib import PurePosixPath

if __package__:
    from .implementation import derive_implementations
else:
    from implementation import derive_implementations

LEVELS = ('certain', 'ambiguous', 'unresolved')


def key(section):
    return section['file'] + '#' + str(section['startLine']) + ':' + section['id']


def children_by_parent(sections):
    """Use explicit parser ancestry; never carry a parent across a document/H1."""
    result = defaultdict(list)
    parents = {(s['file'], s['id']): s for s in sections if s['level'] == 2}
    for section in sections:
        if section['level'] == 3:
            parent = parents.get((section['file'], section.get('parentId')))
            if parent is not None:
                result[key(parent)].append(section)
    for children in result.values():
        children.sort(key=lambda child: (child['startLine'], child['id']))
    return result


def aggregate_functions(functions, sections):
    """Union own/child facts, retaining independent document states and IDs."""
    children = children_by_parent(sections)
    by_key = {key(section): section for section in sections}
    for section in sections:
        if section['level'] != 2 or key(section) not in children:
            continue
        fid = 'function:' + key(section)
        members = [functions[identifier] for identifier in
                   [fid, *['function:' + key(child) for child in children[key(section)]]]
                   if identifier in functions]
        if not members:
            continue
        result = {'id': fid, 'title': section['title'], 'file': section['file'],
                  'sectionKey': key(section), 'status': section['status'],
                  'entries': [], 'directBindings': [], 'methods': [], 'methodReach': {},
                  'tables': [], 'tests': []}
        bindings, tables, tests, entries = {}, {}, {}, set()
        for member in members:
            entries.update(member['entries'])
            for binding in member['directBindings']:
                inherited = deepcopy(binding)
                if member['id'] != fid:
                    origin = by_key[member['sectionKey']]
                    marker = next((b for b in origin['bindings'] if b['kind'] == binding['kind'] and
                        ('table:' + b['target'] if b['kind'] == 'table' and not b['target'].startswith('table:')
                         else b['target']) == binding['target']), {})
                    inherited['evidence'] = deepcopy(marker.get('evidence') or
                        {field: origin[field] for field in ('file', 'startLine', 'endLine')})
                # Own bindings take precedence; inherited-only roots cite the child,
                # never the parent's body (which explicitly excludes the H3 body).
                bindings.setdefault((binding['kind'], binding['target']), inherited)
            for mid, level in member['methodReach'].items():
                previous = result['methodReach'].get(mid, 'unresolved')
                result['methodReach'][mid] = min(previous, level, key=LEVELS.index)
            for table in member['tables']:
                dest = tables.setdefault(table['id'], {'id': table['id'], 'reach': table['reach'], 'operationReach': {}})
                dest['reach'] = min(dest['reach'], table['reach'], key=LEVELS.index)
                for op, level in table['operationReach'].items():
                    dest['operationReach'][op] = min(dest['operationReach'].get(op, 'unresolved'), level, key=LEVELS.index)
            for test in member['tests']:
                dest = tests.setdefault(test['id'], {})
                for target, level in test['targetReach'].items():
                    dest[target] = min(dest.get(target, 'unresolved'), level, key=LEVELS.index)
        result['entries'] = sorted(entries)
        result['directBindings'] = [bindings[b] for b in sorted(bindings)]
        result['methodReach'] = dict(sorted(result['methodReach'].items()))
        result['methods'] = sorted(result['methodReach'])
        for tid, table in sorted(tables.items()):
            table['operationReach'] = dict(sorted(table['operationReach'].items()))
            table.update(operations=sorted(table['operationReach']), write='write' in table['operationReach'], read='read' in table['operationReach'])
            if not table['operations']:
                table['bindingOnly'] = True
            result['tables'].append(table)
        result['tests'] = [{'id': tid, 'targets': sorted(targets),
                            'certainty': min(targets.values(), key=LEVELS.index),
                            'targetReach': dict(sorted(targets.items()))}
                           for tid, targets in sorted(tests.items())]
        functions[fid] = result


def document_names(sections):
    files = defaultdict(list)
    for section in sections:
        files[section['file']].append(section)
    result = {}
    for file, chapters in sorted(files.items()):
        chapters.sort(key=lambda s: (s['startLine'], s['id']))
        result[file] = next((s['documentTitle'] for s in chapters if s.get('documentTitle')),
                            next((s['title'] for s in chapters if s['level'] == 1), PurePosixPath(file).name))
    return result


def business_tree(sections, functions, own_functions, graph, names):
    """Compute dots once; browser may only display these three-valued facts."""
    implementations = derive_implementations(graph, own_functions)
    own = {}
    for section in sections:
        skey, fid = key(section), 'function:' + key(section)
        code = any(b.get('status') not in ('broken', 'invalid') and
                   any(d['kind'] == b['kind'] and d['target'] ==
                       ('table:' + b['target'] if b['kind'] == 'table' and not b['target'].startswith('table:') else b['target'])
                       for d in own_functions.get(fid, {}).get('directBindings', []))
                   for b in section['bindings'])
        refs = implementations.get(fid, {}).get('edgeIndexes', [])
        own[skey] = ('gray' if not code else 'green' if section['status'] == 'fresh' and
                     all(graph['edges'][i]['certainty'] == 'certain' for i in refs) else 'orange')
    children = children_by_parent(sections)

    def item(section):
        skey, fid = key(section), 'function:' + key(section)
        nested = [item(child) for child in sorted(children.get(skey, []), key=lambda s: (s['startLine'], s['id']))]
        colors = [own[skey], *[child['chainStatus'] for child in nested]]
        color = colors[0] if len(set(colors)) == 1 else 'orange'
        record = {'id': fid if fid in functions else 'section:' + skey,
                  'type': 'function' if fid in functions else 'section',
                  'label': section['title'], 'file': section['file'], 'sectionKey': skey,
                  'status': section['status'], 'chainStatus': color, 'children': nested}
        if fid in functions:
            record['functionId'] = fid
        return record

    # T22b ordered bound documents by path, then emitted all unbound notes last.
    # Retain that partition without flattening T23's unbound documents/H2/H3.
    # Explicit bindings count even when broken/invalid, including on an H3.
    bound_files = {section['file'] for section in sections if section['bindings']}
    tree = []
    for file, title in sorted(names.items(), key=lambda pair: (pair[0] not in bound_files, pair[0])):
        chapters = sorted([s for s in sections if s['file'] == file and s['level'] == 2],
                          key=lambda s: (s['startLine'], s['id']))
        if chapters:
            tree.append({'id': 'document:' + file, 'type': 'document', 'label': title,
                         'file': file, 'children': [item(s) for s in chapters]})
    return tree
