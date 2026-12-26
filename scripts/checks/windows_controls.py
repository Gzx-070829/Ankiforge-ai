"""Win32 test primitives for one private launch. No global input, screen or clipboard API."""
from __future__ import annotations

import ctypes as ct
from ctypes import wintypes as w
from pathlib import Path
import struct
import time
import zlib

kernel = ct.WinDLL("kernel32", use_last_error=True)
user = ct.WinDLL("user32", use_last_error=True)
gdi = ct.WinDLL("gdi32", use_last_error=True)
callback = ct.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)


def api(dll, name, result, *args):
    f = getattr(dll, name)
    f.argtypes, f.restype = args, result
    return f


snapshot = api(kernel, "CreateToolhelp32Snapshot", w.HANDLE, w.DWORD, w.DWORD)
close = api(kernel, "CloseHandle", w.BOOL, w.HANDLE)
alive = api(kernel, "WaitForSingleObject", w.DWORD, w.HANDLE, w.DWORD)
exit_code = api(kernel, "GetExitCodeProcess", w.BOOL, w.HANDLE, ct.POINTER(w.DWORD))
pid_of = api(user, "GetWindowThreadProcessId", w.DWORD, w.HWND, ct.POINTER(w.DWORD))
visible = api(user, "IsWindowVisible", w.BOOL, w.HWND)
enum = api(user, "EnumWindows", w.BOOL, callback, w.LPARAM)
caption = api(user, "GetWindowTextW", ct.c_int, w.HWND, w.LPWSTR, ct.c_int)
kind = api(user, "GetClassNameW", ct.c_int, w.HWND, w.LPWSTR, ct.c_int)
owner = api(user, "GetWindow", w.HWND, w.HWND, w.UINT)
item = api(user, "GetDlgItem", w.HWND, w.HWND, ct.c_int)
post = api(user, "PostMessageW", w.BOOL, w.HWND, w.UINT, w.WPARAM, w.LPARAM)
send = api(user, "SendMessageW", ct.c_ssize_t, w.HWND, w.UINT, w.WPARAM, w.LPARAM)
rect = api(user, "GetClientRect", w.BOOL, w.HWND, ct.POINTER(w.RECT))
dpi = api(user, "SetProcessDpiAwarenessContext", w.BOOL, ct.c_void_p)
WAITING = 258


def wait(fn, step, timeout=42):
    until = time.monotonic() + timeout
    while time.monotonic() < until:
        val = fn()
        if val:
            return val
        time.sleep(.11)
    raise TimeoutError(step)


class Proc(ct.Structure):
    _fields_ = [("size", w.DWORD), ("usage", w.DWORD), ("pid", w.DWORD), ("heap", ct.c_size_t),
                ("module", w.DWORD), ("threads", w.DWORD), ("parent", w.DWORD), ("pri", w.LONG),
                ("flags", w.DWORD), ("exe", w.WCHAR * w.MAX_PATH)]


def children(pid):
    first = api(kernel, "Process32FirstW", w.BOOL, w.HANDLE, ct.POINTER(Proc))
    more = api(kernel, "Process32NextW", w.BOOL, w.HANDLE, ct.POINTER(Proc))
    snap = snapshot(2, 0)
    if snap == ct.c_void_p(-1).value:
        raise ct.WinError()
    result = set()
    try:
        row = Proc()
        row.size = ct.sizeof(Proc)
        found = first(snap, ct.byref(row))
        while found:
            if row.parent == pid and row.exe.lower() == "python.exe":
                result.add(row.pid)
            found = more(snap, ct.byref(row))
    finally:
        close(snap)
    return result


def process(pid, executable, *, can_interrupt=False):
    opened = api(kernel, "OpenProcess", w.HANDLE, w.DWORD, w.BOOL, w.DWORD)
    name = api(kernel, "QueryFullProcessImageNameW", w.BOOL, w.HANDLE, w.DWORD, w.LPWSTR, ct.POINTER(w.DWORD))
    handle = opened(0x101000 | int(can_interrupt), False, pid)
    if not handle:
        raise ct.WinError()
    size = w.DWORD(32768)
    value = ct.create_unicode_buffer(size.value)
    assert name(handle, 0, value, ct.byref(size)) and Path(value.value).resolve() == executable.resolve()
    assert alive(handle, 0) == WAITING
    return handle


def pid_at(hwnd):
    pid = w.DWORD()
    assert pid_of(hwnd, ct.byref(pid))
    return pid.value


def own_windows(ids):
    found = {}
    @callback
    def collect(hwnd, _):
        pid = w.DWORD()
        if pid_of(hwnd, ct.byref(pid)) and pid.value in ids and visible(hwnd):
            name, cls = ct.create_unicode_buffer(512), ct.create_unicode_buffer(160)
            caption(hwnd, name, len(name))
            kind(hwnd, cls, len(cls))
            found[hwnd] = pid.value, name.value, cls.value, owner(hwnd, 4)
        return True
    if ids:
        assert enum(collect, 0)
    return found


def message(hwnd, pid):
    assert pid_at(hwnd) == pid
    block = ct.create_unicode_buffer(8192)
    label = item(hwnd, 65535)
    assert label and pid_at(label) == pid
    send(label, 13, len(block), ct.addressof(block))
    return block.value


def size(hwnd):
    box = w.RECT()
    assert rect(hwnd, ct.byref(box))
    return box.right, box.bottom


def fit(hwnd, width=1325, height=925):
    pos = api(user, "SetWindowPos", w.BOOL, w.HWND, w.HWND, ct.c_int, ct.c_int, ct.c_int, ct.c_int, w.UINT)
    client = size(hwnd)
    if client != (width, height):
        box = w.RECT()
        assert user.GetWindowRect(hwnd, ct.byref(box))
        assert pos(hwnd, None, 0, 0, box.right-box.left+width-client[0],
                   box.bottom-box.top+height-client[1], 0x16)
        wait(lambda: size(hwnd)==(width,height), "logical size", timeout=6)
        time.sleep(.56)


def png(hwnd, path):
    """Print only the supplied child's own client (no desktop capture, even if occluded)."""
    a, b = size(hwnd)
    assert 50 <= a <= 4200 and 30 <= b <= 3200
    dc = api(gdi, "CreateCompatibleDC", w.HDC, w.HDC)(None)
    info = struct.pack("<IiiHHIIIIII", 40, a, -b, 1, 32, 0, 0, 0, 0, 0, 0)
    address = ct.c_void_p()
    bmp = api(gdi, "CreateDIBSection", w.HANDLE, w.HDC, ct.c_char_p, w.UINT, ct.POINTER(ct.c_void_p),
              w.HANDLE, w.DWORD)(dc, info, 0, ct.byref(address), None, 0)
    choose = api(gdi, "SelectObject", w.HANDLE, w.HDC, w.HANDLE)
    original = choose(dc, bmp)
    try:
        assert api(user, "PrintWindow", w.BOOL, w.HWND, w.HDC, w.UINT)(hwnd, dc, 3)
        bgra = ct.string_at(address, 4*a*b)
    finally:
        choose(dc, original)
        api(gdi, "DeleteObject", w.BOOL, w.HANDLE)(bmp)
        api(gdi, "DeleteDC", w.BOOL, w.HDC)(dc)
    rgb = bytearray(3*a*b)
    rgb[::3], rgb[1::3], rgb[2::3] = bgra[2::4], bgra[1::4], bgra[::4]
    def part(t, binary):
        return struct.pack(">I",len(binary)) + t + binary + struct.pack(">I",zlib.crc32(t+binary))
    rows = b"".join(b"\0"+rgb[i:i+3*a] for i in range(0,len(rgb),3*a))
    path.write_bytes(b"\x89PNG\r\n\x1a\n"+part(b"IHDR",struct.pack(">IIBBBBB",a,b,8,2,0,0,0))+
                     part(b"IDAT",zlib.compress(rows))+part(b"IEND",b""))
    return a,b
