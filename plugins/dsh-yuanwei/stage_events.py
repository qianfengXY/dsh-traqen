"""Atomic, ordered metadata events; no second coverage/evidence implementation."""
import json
import os
import time
import uuid
from contextlib import contextmanager
from pathlib import Path
import sys

from atomic_io import replace_atomic


class StageWriteError(OSError):
    """Numeric I/O classification only; public diagnostics never expose cause text."""
    def __init__(self, cause):
        number = cause.errno if type(cause.errno) is int else None
        super().__init__(number, 'Stage metadata transaction failed')
        code = getattr(cause, 'winerror', None)
        self.winerror = code if type(code) is int else None


_SESSION = uuid.uuid4().hex


def stage(directory, name, state):
    target = Path(directory) / 'stage-events.json'
    try:
        if target.is_symlink():
            raise ValueError('Linked stage metadata is not permitted')
        value = json.loads(target.read_text(encoding='utf-8'))
    except FileNotFoundError:
        value = {'version': 1, 'stages': [], 'events': []}
    except OSError as error:
        raise StageWriteError(error) from error
    if (not isinstance(value, dict) or value.get('version') != 1
            or not isinstance(value.get('stages'), list) or not isinstance(value.get('events'), list)):
        raise ValueError('Invalid stage metadata')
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
    created = False
    try:
        with temporary.open('x', encoding='utf-8') as stream:
            created = True
            stream.write(json.dumps(value))
        temporary.chmod(0o600)
        # The viewer polls this file. Windows may deny replacement while its
        # short-lived read handle is open, even with delete sharing enabled.
        replace_atomic(temporary, target)
    except OSError as error:
        raise StageWriteError(error) from error
    finally:
        active_error = sys.exc_info()[0] is not None
        if created:
            try:
                temporary.unlink()
            except FileNotFoundError:
                pass
            except OSError as error:
                if not active_error:
                    raise StageWriteError(error) from error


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
