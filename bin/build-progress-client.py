#!/usr/bin/env python3
"""Embed the ONE shared view source; --check prevents a divergent plugin fork."""
import argparse
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
START = '// BEGIN GENERATED T76 SHARED VIEW\n'
END = '// END GENERATED T76 SHARED VIEW\n'

def build(check=False):
    source = (ROOT / 'viewer/analysis_progress.js').read_text()
    target = ROOT / 'plugins/dsh-yuanwei/client.js'
    current = target.read_text()
    body = current.split(END, 1)[1] if current.startswith(START) and END in current else current
    expected = START + source + END + body
    if check:
        if current != expected:
            raise SystemExit('Shared progress view differs: run bin/build-progress-client.py')
    else:
        target.write_text(expected)

if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true')
    build(parser.parse_args().check)
