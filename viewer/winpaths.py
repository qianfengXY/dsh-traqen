"""Win32 IO spelling only. Never persist it as a cache or source identity."""
import os
from pathlib import Path, PureWindowsPath


def extended(path):
    """Only ordinary absolute drive/UNC paths; never normalize away a link or '..'."""
    value = PureWindowsPath(path)
    drive = value.drive
    unc = drive.startswith('\\\\')
    if (not value.is_absolute() or drive.startswith(('\\\\?\\', '\\\\.\\'))
            or not (unc or (len(drive) == 2 and drive[0].isascii() and drive[0].isalpha()))):
        raise ValueError('Expected ordinary absolute path')
    parts = (*drive[2:].split('\\'), *value.parts[1:]) if unc else value.parts[1:]
    if any(not part or part.endswith((' ', '.')) or ':' in part or '\x00' in part for part in parts):
        raise ValueError('Ambiguous Windows component')
    return PureWindowsPath('\\\\?\\UNC\\' + str(value)[2:] if unc else '\\\\?\\' + str(value))


def io_path(path):
    return Path(extended(path)) if os.name == 'nt' else path
