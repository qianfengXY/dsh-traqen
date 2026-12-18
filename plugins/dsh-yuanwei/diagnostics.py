"""Fixed-enum, ASCII diagnostics; never serialize exceptions or their context.

Public interface: diagnostic_marker(error, phase) -> str. Print the returned
single line to the existing private bridge stderr channel; do not append the
exception, traceback, arguments, source, environment or configuration.
"""
import argparse
import errno
import json
import subprocess
from pathlib import Path
from code_index import CodeIndexLimitError, CodeIndexIdentityError


class DiagnosticArgumentParser(argparse.ArgumentParser):
    """Bridge argument errors use the same value-free protocol, not raw usage."""
    def error(self, _message):
        raise ValueError('Invalid bridge arguments')


MARKER_PREFIX = 'YUANWEI_DIAGNOSTIC_V1:'
PHASES = frozenset(('CODE_VERIFY', 'CODE_RENDER', 'AI_PREPARE', 'AI_RENDER',
                    'SNAPSHOT', 'FILE_FACTS', 'STAGE_WRITE', 'INTERNAL'))
CODES = frozenset(('CACHE_ACCESS_DENIED', 'CACHE_SHARING_BUSY', 'ARTIFACT_MISSING',
                   'STORAGE_FULL', 'INPUT_INVALID', 'ENCODING_FAILED',
                   'SUBPROCESS_TIMEOUT', 'SUBPROCESS_FAILED', 'IO_FAILED',
                   'INTERNAL_FAILURE', 'CODE_INDEX_TOO_LARGE', 'CODE_INDEX_IDENTITY', 'NO_ENTRYPOINTS'))

_WINERROR_CODES = {5: 'CACHE_ACCESS_DENIED', 32: 'CACHE_SHARING_BUSY',
                   33: 'CACHE_SHARING_BUSY', 2: 'ARTIFACT_MISSING',
                   3: 'ARTIFACT_MISSING', 39: 'STORAGE_FULL', 112: 'STORAGE_FULL',
                   87: 'INPUT_INVALID', 1113: 'ENCODING_FAILED'}
_ERRNO_CODES = {errno.EACCES: 'CACHE_ACCESS_DENIED', errno.EPERM: 'CACHE_ACCESS_DENIED',
                errno.ENOENT: 'ARTIFACT_MISSING', errno.ENOTDIR: 'ARTIFACT_MISSING',
                errno.ENOSPC: 'STORAGE_FULL', errno.EINVAL: 'INPUT_INVALID',
                errno.EILSEQ: 'ENCODING_FAILED'}
if hasattr(errno, 'EDQUOT'):
    _ERRNO_CODES[errno.EDQUOT] = 'STORAGE_FULL'


def _number(error, attribute):
    # Only numeric OS fields influence the result. A hostile/custom field must
    # neither escape into the protocol nor break reporting of the first error.
    try:
        value = getattr(error, attribute, None)
    except Exception:
        return None
    return value if type(value) is int else None


def _code(error):
    if isinstance(error, CodeIndexIdentityError):
        return 'CODE_INDEX_IDENTITY'
    if isinstance(error, CodeIndexLimitError):
        return 'CODE_INDEX_TOO_LARGE'
    if isinstance(error, subprocess.TimeoutExpired):
        return 'SUBPROCESS_TIMEOUT'
    if isinstance(error, subprocess.CalledProcessError):
        return 'SUBPROCESS_FAILED'
    if isinstance(error, UnicodeError):
        return 'ENCODING_FAILED'
    if isinstance(error, OSError):
        code = _WINERROR_CODES.get(_number(error, 'winerror'))
        if code is not None:
            return code
        code = _ERRNO_CODES.get(_number(error, 'errno'))
        if code is not None:
            return code
        if isinstance(error, PermissionError):
            return 'CACHE_ACCESS_DENIED'
        if isinstance(error, (FileNotFoundError, NotADirectoryError)):
            return 'ARTIFACT_MISSING'
        return 'IO_FAILED'
    if isinstance(error, (ValueError, TypeError)):
        return 'INPUT_INVALID'
    return 'INTERNAL_FAILURE'


_MODULES = {str(Path(__file__).with_name(name + '.py')): name for name in
            'product_incremental group_bridge pending_projection code_index owned_inputs fingerprint_bundle ai_bridge analysis_bridge feature_groups feature_reuse snapshot'.split()}
_TYPES = frozenset('CodeIndexIdentityError CodeIndexLimitError CodeIndexError ValueError TypeError KeyError RuntimeError PermissionError FileNotFoundError OSError TimeoutExpired CalledProcessError JSONDecodeError UnicodeDecodeError OverflowError RecursionError BundleValidationError'.split())


def _frame(error):
    frame = {}
    tb = BaseException.__traceback__.__get__(error)
    while tb is not None:
        module = _MODULES.get(tb.tb_frame.f_code.co_filename)
        if module and 0 < tb.tb_lineno <= 99999:
            name = type(error).__name__
            frame = {'kind': name if name in _TYPES else 'Exception',
                     'module': module, 'line': tb.tb_lineno}
        tb = tb.tb_next
    return frame


def diagnostic_marker(error, phase, *, location=False):
    """Return one canonical ASCII marker containing fixed fields and an optional owned frame.

    WinError 5 means access denied, not necessarily a transient sharing conflict.
    Unknown phases and failures deliberately map to fixed INTERNAL values.
    """
    safe_phase = phase if type(phase) is str and phase in PHASES else 'INTERNAL'
    value = {'version': 1, 'phase': safe_phase, 'code': _code(error)}
    if location or isinstance(error, CodeIndexIdentityError):
        # Preserve the outer classification; only export whitelisted frame fields.
        for _ in range(4):
            value.update(_frame(error))
            error = BaseException.__cause__.__get__(error)
            if error is None:
                break
    return MARKER_PREFIX + json.dumps(value, ensure_ascii=True, separators=(',', ':'))
