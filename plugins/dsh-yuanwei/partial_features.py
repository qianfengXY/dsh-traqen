"""Presentation of verified patches while untouched content is still pending."""
from copy import deepcopy


def pending_status(data, verified, remaining, impact):
    if verified.get('errors') or verified.get('summary', {}).get('pending', 0):
        raise ValueError('Partial presentation requires successful strict verification')
    result = deepcopy(verified)
    definitions = {f['id']: f for f in data['features']}
    pending = set(remaining)
    if not pending <= definitions.keys():
        raise ValueError('Unknown remaining feature')
    children = {fid: [] for fid in definitions}
    for f in definitions.values():
        if f.get('parent') in children:
            children[f['parent']].append(f['id'])
    source_rows = {f['id']: f for f in impact.get('features', [])}
    rows = {}
    def visit(fid):
        child = [visit(c) for c in children[fid]]
        descendants = [r for r in child if r['status'] == 'pending']
        own = fid in pending
        original = source_rows.get(fid, {})
        rows[fid] = {'id': fid, 'status': 'pending' if own or descendants else 'verified',
                     'ownPending': own, 'descendantPending': bool(descendants),
                     'changedMethods': original.get('changedMethods', []) if own else [],
                     'reasons': (original.get('reasons') or ['此功能说明尚未更新；已保留原说明']) if own else []}
        rows[fid]['reasons'] += ['下级功能待更新：' + definitions[r['id']]['title'] for r in descendants]
        return rows[fid]
    for fid, f in definitions.items():
        if f.get('parent') not in definitions:
            visit(fid)
    result['features'] = [rows[f['id']] for f in data['features']]
    summary = result['summary']
    summary.update(total=len(rows), verified=sum(r['status'] == 'verified' for r in rows.values()),
                   pending=sum(r['status'] == 'pending' for r in rows.values()),
                   ownPending=len(pending), descendantPending=sum(r['descendantPending'] for r in rows.values()))
    levels = {}
    def depth(fid):
        parent = definitions[fid].get('parent')
        return 1 + depth(parent) if parent in definitions else 1
    for fid, row in rows.items():
        level = levels.setdefault(str(depth(fid)), {'total': 0, 'verified': 0, 'pending': 0, 'ownPending': 0, 'descendantPending': 0})
        level['total'] += 1
        level[row['status']] += 1
        level['ownPending'] += int(row['ownPending'])
        level['descendantPending'] += int(row['descendantPending'])
    summary['levels'] = levels
    result['verificationMode'] = 'source-content-reuse'
    result['errors'] = []
    return result
