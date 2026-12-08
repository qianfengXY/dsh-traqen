"""Owned-cache Windows DACL operations using stdlib ctypes, never profiles or values.
Invoked with Python isolated mode. Output is one fixed marker, never paths/SIDs/data.
"""
import ctypes as C
from ctypes import wintypes as W
import json
import os
import struct
import sys


def apply_request(request):
    if os.name != 'nt' or sys.version_info < (3, 10):
        raise ValueError('Windows Python 3.10+ required')
    kernel = C.WinDLL('kernel32', use_last_error=True)
    api = C.WinDLL('advapi32', use_last_error=True)
    void = C.c_void_p
    kernel.GetCurrentProcess.restype = W.HANDLE
    kernel.CloseHandle.argtypes = [W.HANDLE]
    kernel.LocalFree.argtypes = [void]
    kernel.LocalFree.restype = void
    kernel.GetFileAttributesW.argtypes = [W.LPCWSTR]
    kernel.GetFileAttributesW.restype = W.DWORD
    api.OpenProcessToken.argtypes = [W.HANDLE, W.DWORD, C.POINTER(W.HANDLE)]
    api.GetTokenInformation.argtypes = [W.HANDLE, C.c_int, void, W.DWORD, C.POINTER(W.DWORD)]
    api.GetLengthSid.argtypes = [void]
    api.GetLengthSid.restype = W.DWORD
    api.IsValidSid.argtypes = [void]
    api.ConvertStringSidToSidW.argtypes = [W.LPCWSTR, C.POINTER(void)]
    api.GetNamedSecurityInfoW.argtypes = [W.LPCWSTR, C.c_int, W.DWORD, C.POINTER(void), C.POINTER(void), C.POINTER(void), C.POINTER(void), C.POINTER(void)]
    api.GetNamedSecurityInfoW.restype = W.DWORD
    api.SetNamedSecurityInfoW.argtypes = [W.LPWSTR, C.c_int, W.DWORD, void, void, void, void]
    api.SetNamedSecurityInfoW.restype = W.DWORD
    api.GetSecurityDescriptorControl.argtypes = [void, C.POINTER(W.WORD), C.POINTER(W.DWORD)]
    api.GetAce.argtypes = [void, W.DWORD, C.POINTER(void)]

    def sid_bytes(pointer):
        if not pointer or not api.IsValidSid(pointer):
            raise ValueError('Invalid SID')
        size = api.GetLengthSid(pointer)
        if not 8 <= size <= 68:
            raise ValueError('Invalid SID length')
        return C.string_at(pointer, size)

    token = W.HANDLE()
    if not api.OpenProcessToken(kernel.GetCurrentProcess(), 0x0008, C.byref(token)):
        raise ValueError('Token query unavailable')
    try:
        required = W.DWORD()
        api.GetTokenInformation(token, 1, None, 0, C.byref(required))
        if not 8 <= required.value <= 65536:
            raise ValueError('Invalid token size')
        data = C.create_string_buffer(required.value)
        if not api.GetTokenInformation(token, 1, data, required, C.byref(required)):
            raise ValueError('Token query failed')
        current = sid_bytes(C.cast(data, C.POINTER(void))[0])
    finally:
        kernel.CloseHandle(token)
    allowed = [current]
    for label in ['S-1-5-18', 'S-1-5-32-544']:
        pointer = void()
        if not api.ConvertStringSidToSidW(label, C.byref(pointer)):
            raise ValueError('Required SID unavailable')
        try:
            value = sid_bytes(pointer)
            if value not in allowed:
                allowed.append(value)
        finally:
            kernel.LocalFree(pointer)

    path, action = request.get('path'), request.get('action')
    if not isinstance(path, str) or '\0' in path or not os.path.isabs(path) or len(path) > 32000:
        raise ValueError('Invalid absolute cache path')
    if not path.startswith('\\\\?\\'):
        path = ('\\\\?\\UNC\\' + path[2:]) if path.startswith('\\\\') else ('\\\\?\\' + path)
    attributes = kernel.GetFileAttributesW(path)
    if attributes == 0xffffffff or attributes & 0x400:
        raise ValueError('Missing or reparse cache')
    directory = bool(attributes & 0x10)
    if action not in {'protect-directory', 'verify-file'} or directory != (action == 'protect-directory'):
        raise ValueError('Invalid cache operation')

    def inspect():
        owner, dacl, descriptor = void(), void(), void()
        status = api.GetNamedSecurityInfoW(path, 1, 0x00000005, C.byref(owner), None, C.byref(dacl), None, C.byref(descriptor))
        try:
            if status or not dacl or sid_bytes(owner) not in allowed:
                raise ValueError('Unknown cache owner or DACL')
            control, revision = W.WORD(), W.DWORD()
            if not api.GetSecurityDescriptorControl(descriptor, C.byref(control), C.byref(revision)):
                raise ValueError('DACL control unavailable')
            return dacl, descriptor, control.value
        except BaseException:
            if descriptor:
                kernel.LocalFree(descriptor)
            raise

    dacl, descriptor, control = inspect()
    kernel.LocalFree(descriptor)
    if directory:
        aces = [struct.pack('<BBHI', 0, 3, 8 + len(sid), 0x001f01ff) + sid for sid in allowed]
        raw = struct.pack('<BBHHH', 2, 0, 8 + sum(map(len, aces)), len(aces), 0) + b''.join(aces)
        acl = C.create_string_buffer(raw)
        # Replace the DACL atomically; never reset to a broadly inherited policy.
        if api.SetNamedSecurityInfoW(path, 1, 0x80000004, None, None, acl, None):
            raise ValueError('DACL protection failed')
    dacl, descriptor, control = inspect()
    try:
        if directory and not control & 0x1000:
            raise ValueError('Unprotected directory')
        revision, _, size, count, _ = struct.unpack('<BBHHH', C.string_at(dacl, 8))
        if revision not in {2, 4} or not 8 <= size <= 65535 or not 1 <= count <= 64:
            raise ValueError('Invalid DACL')
        full = False
        for index in range(count):
            ace = void()
            if not api.GetAce(dacl, index, C.byref(ace)):
                raise ValueError('DACL enumeration failed')
            kind, flags, length, mask = struct.unpack('<BBHI', C.string_at(ace, 8))
            if kind != 0 or flags & 0x08 or length < 16:
                raise ValueError('Unexpected access rule')
            sid = sid_bytes(ace.value + 8)
            if 8 + len(sid) > length or sid not in allowed:
                raise ValueError('Nonprivate access rule')
            if sid == current and mask & 0x001f01ff == 0x001f01ff:
                full = True
        if not full:
            raise ValueError('Missing current-user control')
    finally:
        kernel.LocalFree(descriptor)


if __name__ == '__main__':
    try:
        apply_request(json.loads(sys.stdin.buffer.read().decode('utf-8')))
        sys.stdout.write('private-cache-ok\n')
    except Exception:
        sys.stderr.write('Private cache ACL rejected\n')
        raise SystemExit(1)
