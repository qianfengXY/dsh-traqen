"""Atomic, ordered metadata events; no second coverage/evidence implementation."""
import json
import os
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

_SESSION = uuid.uuid4().hex


def stage(directory, name, state):
    target = Path(directory) / 'stage-events.json'
    try:
        value = json.loads(target.read_text())
    except (OSError, ValueError):
        value = {'version': 1, 'stages': [], 'events': []}
    now = time.time_ns() // 1000
    row = next((r for r in value['stages'] if r['id'] == name), None)
    if row is None:
        row = {'id': name}
        value['stages'].append(row)
    if state == 'running' and (row.get('state') != 'running' or row.get('session') != _SESSION):
        row.update(startedAt=now // 1000, invocationId=uuid.uuid4().hex, session=_SESSION)
        row.pop('finishedAt', None)
    row.update(state=state, sequence=now)
    if state != 'running':
        row['finishedAt'] = now // 1000
    value['events'] = (value.get('events', []) + [dict(row)])[-512:]
    value['updatedAt'] = now // 1000
    temporary = target.with_name(target.name + '.' + uuid.uuid4().hex + '.tmp')
    temporary.write_text(json.dumps(value), encoding='utf-8')
    temporary.chmod(0o600)
    os.replace(temporary, target)


@contextmanager
def measure(directory, name):
    stage(directory, name, 'running')
    try:
        yield
    except BaseException:
        stage(directory, name, 'failed')
        raise
    else:
        stage(directory, name, 'done')
