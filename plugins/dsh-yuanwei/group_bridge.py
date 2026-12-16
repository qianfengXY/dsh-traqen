#!/usr/bin/env python3
"""Local deterministic group verifier/composer. No network or model client."""
from diagnostics import DiagnosticArgumentParser, diagnostic_marker
import json
import sys
import time

import ai_bridge as ai
import feature_groups as groups


def main():
    p = DiagnosticArgumentParser()
    p.add_argument('command', choices=('verify', 'compose', 'verify-tree', 'verify-batch'))
    for flag in ('index', 'snapshot', 'out', 'cache-root', 'input', 'repo', 'result'):
        p.add_argument('--' + flag, required=True)
    for flag in ('group', 'response', 'aggregation'):
        p.add_argument('--' + flag)
    p.add_argument('--expected-commit', required=True)
    try:
        args = p.parse_args()
        _generate, plugin, index_path, _snapshot, out, cache = ai.authorized(args)
        input_path = plugin._inside(args.input, cache)
        if input_path.parent != index_path.parent:
            raise ValueError('Fixed group input directory mismatch')
        inputs = ai.json_file(input_path)
        # Host authorized index path pins the commit independently of the receipt.
        from owned_inputs import read_input_index
        index = read_input_index(inputs, directory=index_path.parent, cache_root=cache, source_commit=args.expected_commit)
        inputs['index'] = index
        result_path = plugin._inside(args.result, cache)
        if result_path.parent != out.parent:
            raise ValueError('Group result must be staged')
        if args.command == 'verify-batch':
            known = {g['id']: g for g in inputs['groupPlan']['groups']}
            items = ai.json_file(plugin._inside(args.response, cache), 64 * 1024 * 1024)
            result = {}
            for item in items:
                group = ai.json_file(plugin._inside(item['groupFile'], cache), 256 * 1024)
                if group.get('id') not in known or group.get('contentHash') != known[group['id']]['contentHash']:
                    raise ValueError('Unknown cached group')
                started = time.perf_counter()
                result[group['id']] = groups.validate_group(item['response'], group, inputs, args.repo)
                result[group['id']]['verificationElapsedMs'] = round((time.perf_counter() - started) * 1000, 3)
            ai.atomic_json(result_path, result)
        elif args.command == 'verify-tree':
            candidate = ai.json_file(plugin._inside(args.response, cache), 2 * 1024 * 1024)
            status, rejected = ai.draft_status(candidate, index, args.repo, inputs, out.parent)
            result = {'ok': rejected is None, 'issues': rejected.get('issues', []) if rejected else []}
        elif args.command == 'verify':
            group = ai.json_file(plugin._inside(args.group, cache), 256 * 1024)
            known = {g['id']: g for g in inputs['groupPlan']['groups']}
            if group.get('id') not in known or group.get('contentHash') != known[group['id']]['contentHash']:
                raise ValueError('Unknown group')
            response = ai.json_file(plugin._inside(args.response, cache), 2 * 1024 * 1024)
            result = groups.validate_group(response, group, inputs, args.repo)
        else:
            result_items = ai.json_file(result_path)
            aggregation = ai.json_file(plugin._inside(args.aggregation, cache), 2 * 1024 * 1024)
            data, aggregation_ok = groups.compose(result_items, aggregation, inputs)
            ai.atomic_json(out.parent / 'ai-features.json', data)
            result = {'ok': True, 'aggregationValid': aggregation_ok, 'features': len(data['features']), 'unassigned': len(data['unassigned']['entries'])}
        if args.command in ('verify', 'verify-tree'):
            ai.atomic_json(result_path, result)
        print(json.dumps({'ok': True, 'groups': len(result)} if args.command == 'verify-batch' else result if args.command == 'compose' else {k: v for k, v in result.items() if k not in ('features', 'anchors', 'unassigned')}, ensure_ascii=False))
        return 0
    except Exception as error:
        print(diagnostic_marker(error, 'AI_PREPARE', location=True), file=sys.stderr)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
