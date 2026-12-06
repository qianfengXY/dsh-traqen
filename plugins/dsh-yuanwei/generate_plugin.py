#!/usr/bin/env python3
"""Zero-dependency bootstrap for the private, authorized-cache viewer generator."""
import importlib
import json
from pathlib import Path
import sys
import types


def load_runtime():
    """Load only the prepared product package (or this checkout in development)."""
    plugin = Path(__file__).resolve().parent
    runtime = plugin / 'runtime'
    # An installed bundle must use its own prepared runtime, never an unrelated
    # checkout or an ambient PYTHONPATH viewer package. Incomplete runtime fails.
    package_root = runtime if runtime.exists() else plugin.parent.parent
    if not (package_root / 'viewer' / 'plugin.py').is_file():
        raise ValueError('Plugin viewer runtime is unavailable; prepare the bundled runtime first.')
    package = types.ModuleType('_yuanwei_viewer')
    package.__path__ = [str(package_root / 'viewer')]
    sys.modules[package.__name__] = package
    return package


def add_project_paths(payload, source_root, cache_root):
    """Host-owned display metadata, never source index or billable model input."""
    source, cache = Path(source_root), Path(cache_root)
    if not source.is_absolute() or not cache.is_absolute():
        raise ValueError('Project display paths must be absolute')
    payload.setdefault('topBar', {})['projectPaths'] = {
        'sourceRoot': str(source.resolve()), 'cacheRoot': str(cache.resolve())}
    return payload


def main():
    try:
        load_runtime()
        module = importlib.import_module('_yuanwei_viewer.plugin')
        # Consume only the host metadata flag; the prepared viewer still owns
        # argument validation, cache authorization and atomic HTML publication.
        parser = module._Parser(add_help=False)
        parser.add_argument('--source-root')
        display, viewer_args = parser.parse_known_args()
        parser = module._Parser(add_help=False)
        for flag in ('index', 'repo-root', 'out', 'cache-root'):
            parser.add_argument('--' + flag)
        args, _ = parser.parse_known_args(viewer_args)
        original_payload = module.make_plugin_payload

        def make_payload(index, snapshot):
            source_root = display.source_root
            if source_root is None:
                provenance = module._inside(Path(snapshot).parent / 'snapshot-source.json', Path(args.cache_root))
                proof = json.loads(provenance.read_text(encoding='utf-8'))
                if proof.get('version') != 1 or proof.get('commit') != index['source']['commit']:
                    raise ValueError('Snapshot source provenance is unavailable')
                source_root = proof['root']
            return add_project_paths(original_payload(index, snapshot), source_root, args.cache_root)

        # Scoped adaptation preserves the viewer's private-cache writer instead
        # of duplicating it or mutating the shared viewer/runtime implementation.
        module.make_plugin_payload = make_payload
        try:
            result = module.main(viewer_args)
        finally:
            module.make_plugin_payload = original_payload
        if result == 0 and args.cache_root and (Path(args.cache_root) / 'ai-last-good.json').exists():
            from ai_bridge import refresh_saved
            # An invalid saved AI artifact cannot break the deterministic graph.
            # Its absence is preferable to presenting unchecked new claims.
            try:
                refresh_saved(args.index, args.repo_root, args.out, args.cache_root)
            except Exception:
                print('Saved AI document check unavailable; deterministic graph retained.', file=sys.stderr)
        return result
    except Exception:
        print('Plugin viewer generation failed; no input contents are logged.', file=sys.stderr)
        return 2


if __name__ == '__main__':
    raise SystemExit(main())
