"""Authorized-cache-only entry point for the T52 transitional plugin iframe.

No server, Git, subprocess, model client, default feature tree, document loader,
or configuration parser is invoked. The caller supplies a fixed snapshot and
its matching index in a host-owned, private cache directory.
"""
import argparse
import json
import os
from pathlib import Path
import sys
import tempfile

from .generate import make_payload, render


class PluginInputError(ValueError):
    """A deliberately non-value-bearing public error."""


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        # argparse's default error echoes arbitrary argument contents.
        raise PluginInputError('Invalid generator arguments; use --help for the CLI contract')


def _absolute(path):
    value = Path(path)
    if '..' in value.parts:
        raise PluginInputError('Parent traversal is not allowed')
    value = value.absolute()
    for part in (value, *value.parents):
        if part.is_symlink():
            raise PluginInputError('Symlinks are not allowed in generator paths')
    return value


def _inside(path, cache):
    value = _absolute(path)
    if value == cache or not value.is_relative_to(cache):
        raise PluginInputError('Generator paths must be inside the authorized cache root')
    return value


def authorized_paths(index, repo_root, output, cache_root):
    """Validate every CLI path before reading the index or creating output."""
    cache = _absolute(cache_root)
    if not cache.is_dir():
        raise PluginInputError('Authorized cache root must be an existing directory')
    index = _inside(index, cache)
    repo = _inside(repo_root, cache)
    out = _inside(output, cache)
    if not index.is_file() or not repo.is_dir():
        raise PluginInputError('Index and snapshot inputs must exist')
    if out.suffix.lower() != '.html' or out.is_relative_to(repo) or out == index:
        raise PluginInputError('Output must be an HTML file outside the snapshot and distinct from the index')
    if out.exists() and (not out.is_file() or out.samefile(index)):
        raise PluginInputError('Output must not replace a directory or input alias')
    return index, repo, out, cache


def make_plugin_payload(index, repo_root):
    """Reuse the 8317 derivation/render contract with an explicit privacy policy."""
    return make_payload(index, repo_root, plugin_safe=True)


def generate_plugin(index_path, repo_root, output_path, cache_root):
    """Generate one private HTML artifact; errors never include input contents."""
    index_path, repo, output, cache = authorized_paths(index_path, repo_root, output_path, cache_root)
    try:
        index = json.loads(index_path.read_bytes().decode('utf-8'))
        payload = make_plugin_payload(index, repo)
        html = render(payload, linked=True)
    except Exception:
        # Decoder, validator and filesystem exceptions may contain source text,
        # raw defaults, remote userinfo or paths. Never propagate their details.
        raise PluginInputError('Invalid index or snapshot; no artifact was generated') from None
    temporary = None
    try:
        # pathlib's parents=True uses default permissions for intermediate
        # parents. Create each new cache directory privately instead.
        parent = cache
        for component in output.parent.relative_to(cache).parts:
            parent = parent / component
            _absolute(parent)
            parent.mkdir(exist_ok=True, mode=0o700)
        authorized_paths(index_path, repo, output, cache)
        fd, name = tempfile.mkstemp(prefix='.plugin-view-', suffix='.html', dir=output.parent)
        temporary = Path(name)
        if temporary.parent != output.parent or not temporary.is_relative_to(cache):
            raise PluginInputError('Invalid temporary artifact path')
        with os.fdopen(fd, 'w', encoding='utf-8', newline='') as stream:
            stream.write(html)
        # Revalidate both destinations immediately before the atomic replacement.
        authorized_paths(index_path, repo, output, cache)
        if _absolute(temporary).parent != output.parent:
            raise PluginInputError('Invalid temporary artifact path')
        os.replace(temporary, output)
        temporary = None
    except Exception:
        raise PluginInputError('Cannot write the authorized HTML artifact') from None
    finally:
        if temporary is not None:
            try:
                candidate = _absolute(temporary)
                if candidate.parent == output.parent and candidate.is_relative_to(cache):
                    candidate.unlink(missing_ok=True)
            except (OSError, PluginInputError):
                pass  # Do not follow a changed parent or leak cleanup paths.
    return {'sourceFiles': len(payload['sources']), 'htmlBytes': len(html.encode('utf-8'))}


def main(argv=None):
    parser = _Parser(description='Generate a privacy-restricted 按图寻源 plugin viewer inside an authorized cache')
    parser.add_argument('--index', required=True, type=Path, help='Host-generated index JSON inside the cache')
    parser.add_argument('--repo-root', required=True, type=Path, help='Fixed, read-only repository snapshot inside the cache')
    parser.add_argument('--out', required=True, type=Path, help='HTML output inside the cache and outside the snapshot')
    parser.add_argument('--cache-root', required=True, type=Path, help='Explicit authorized cache root (no symlinks)')
    try:
        args = parser.parse_args(argv)
        result = generate_plugin(args.index, args.repo_root, args.out, args.cache_root)
    except Exception:
        print('Plugin viewer generation failed; check the authorized paths, index and snapshot. No input contents are logged.', file=sys.stderr)
        return 2
    print('Generated private plugin viewer; source files: ' + str(result['sourceFiles']) + '; HTML bytes: ' + str(result['htmlBytes']))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
