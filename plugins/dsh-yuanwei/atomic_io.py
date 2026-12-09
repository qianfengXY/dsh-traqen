"""Bounded Windows sharing-conflict retries for an already prepared atomic file.

The caller owns path authorization, private permissions, temporary-file creation
and cleanup. This helper never changes permissions or replaces atomic rename
with an in-place write, deletion or copy.
"""
import os
import time


IS_WINDOWS = os.name == 'nt'
MAX_ATTEMPTS = 6
INITIAL_DELAY_SECONDS = 0.010
_RETRY_WINERRORS = frozenset((5, 32, 33))


def replace_atomic(source, target):
    """Replace once, retrying only specific Windows PermissionError failures.

    Six attempts permit five sleeps of 10, 20, 40, 80 and 160 milliseconds
    (310 milliseconds total). Exhaustion re-raises the final original exception;
    other errors and interruptions propagate immediately. No file is removed or
    modified except by a successful os.replace().
    """
    for attempt in range(MAX_ATTEMPTS):
        try:
            return os.replace(source, target)
        except PermissionError as error:
            if (not IS_WINDOWS or getattr(error, 'winerror', None) not in _RETRY_WINERRORS
                    or attempt + 1 == MAX_ATTEMPTS):
                raise
            time.sleep(INITIAL_DELAY_SECONDS * (2 ** attempt))
