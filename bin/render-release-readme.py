#!/usr/bin/env python3
"""Render/check the public README without exporting, building or packaging anything.

T85 introduces this tracked source; it is NOT a recovered historical generator.
The template is the audited public scaffold, with the MyBatis scope corrected.
T79 prepare_export.py/adapt_export.py did not generate a README; the later
full-export host wrapper reused the previous release's README. Future reviewed
exports must consume this renderer, not that stale scaffold. No external host,
release directory, task results, license artifacts or caches are needed here.

Examples (use a newly created staging directory, not the live release):
  python3 bin/render-release-readme.py --output <stage>/README.md
  python3 bin/render-release-readme.py --check <stage>/README.md
  python3 bin/render-release-readme.py --check <built-plugin>/README.md

--output creates exactly one new file and never overwrites an existing path.
--stdout supports an export driver's in-memory output map. --check is read-only,
checks the capability contract and requires exact current-source bytes. Run it
again after the public build copies the root README into the plugin package.
"""

import argparse
import json
from pathlib import Path
import re
from string import Template
import sys

ROOT = Path(__file__).resolve().parents[1]
TEMPLATE = Path('docs/release/README.md.in')
MANIFEST = Path('plugins/dsh-yuanwei/package.json')
MYBATIS_SUPPORT = ('支持 MyBatis-Plus（BaseMapper / IService / ServiceImpl / @TableName）'
                   '与 @Select 等 Java 注解 SQL')
XML_LIMITATION = '纯 XML Mapper 的 SQL 暂不解析，表关系会缺失'


def plain_markdown(text):
    """Ignore emphasis/code delimiters and prose line wrapping for the contract."""
    return re.sub(r'\s+', ' ', text.replace('`', '').replace('*', '')).strip()


def validate_readme(text):
    """Fail closed on unqualified MyBatis coverage or missing supported scope."""
    prose = plain_markdown(text)
    if re.search(r'覆盖[^。.!?！？；;]*MyBatis', prose, re.IGNORECASE):
        raise ValueError('README must not claim unqualified 覆盖…MyBatis')
    if XML_LIMITATION not in prose:
        raise ValueError('README must include: ' + XML_LIMITATION)
    if MYBATIS_SUPPORT not in prose:
        raise ValueError('README must state the MyBatis-Plus and annotation-SQL support scope')


def render_readme(source_root=ROOT):
    """Return UTF-8 Markdown from only the tracked template and plugin manifest."""
    source_root = Path(source_root)
    manifest = json.loads((source_root / MANIFEST).read_text(encoding='utf-8'))
    values = {'VERSION': manifest['version'],
              'DSH_RANGE': manifest['engines']['dsh'],
              'NODE_RANGE': manifest['engines']['node']}
    if not all(isinstance(value, str) and value and '\n' not in value and '\r' not in value
               for value in values.values()):
        raise ValueError('README manifest substitutions must be nonempty single-line strings')
    template = (source_root / TEMPLATE).read_text(encoding='utf-8')
    text = Template(template).substitute(values)
    validate_readme(text)
    return text


def check_readme(path, expected):
    """Validate an exported/built README without modifying it."""
    actual = Path(path).read_bytes()
    validate_readme(actual.decode('utf-8'))
    if actual != expected.encode('utf-8'):
        raise ValueError('README differs from the current tracked export source')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument('--output', type=Path, help='create a new README; never overwrite')
    action.add_argument('--check', type=Path, help='check an existing exported/package README')
    action.add_argument('--stdout', action='store_true', help='render UTF-8 Markdown to stdout')
    args = parser.parse_args(argv)
    try:
        expected = render_readme()
        if args.check is not None:
            check_readme(args.check, expected)
            print('README check passed')
        elif args.output is not None:
            # Exclusive creation also rejects existing files and symlinks. Parent
            # directories must already exist: this is not a general export driver.
            with args.output.open('x', encoding='utf-8', newline='\n') as output:
                output.write(expected)
            print('README rendered')
        else:
            sys.stdout.buffer.write(expected.encode('utf-8'))
    except (OSError, UnicodeError, ValueError, KeyError, TypeError) as error:
        sys.stderr.buffer.write(('README export failed: ' + str(error) + '\n').encode('utf-8'))
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
