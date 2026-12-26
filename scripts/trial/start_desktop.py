"""Short-lived bootstrap and detached console-free owner for the Windows kit."""
from __future__ import annotations

import contextlib
import ctypes
import hashlib
import importlib
import io
import os
from pathlib import Path
import subprocess
import sys

RUN = Path(__file__).resolve().parent
PRODUCTS = {"lab": "open_workbench", "lesson": "open_sample_lesson", "overnight": "open_saved_course"}


def verify(expected):
    # Include every launch module, even those needed only after opening a course.
    h = hashlib.sha256()
    for f in sorted((f for f in RUN.rglob("*") if f.is_file() and f.suffix.lower() in
                     (".py", ".pyc", ".pyd", ".pyw", ".png", ".dll")),
                    key=lambda f: f.relative_to(RUN).as_posix()):
        h.update(f.relative_to(RUN).as_posix().encode() + b"\0" + hashlib.sha256(f.read_bytes()).digest())
    if h.hexdigest() != expected:
        raise ValueError("启动文件缺少或有改动。请重新解压 0.26.1 完整压缩包。")


def opening():
    """Small native status while the isolated child imports Anki. No input or activation."""
    import threading
    import multiprocessing
    done = multiprocessing.get_context("spawn").Event()

    def show():
        from ctypes import wintypes as wt
        user, gdi = ctypes.WinDLL("user32"), ctypes.WinDLL("gdi32")
        user.CreateWindowExW.restype = gdi.CreateFontW.restype = gdi.CreateRoundRectRgn.restype = wt.HANDLE
        hwnd, font = None, None
        try:
            user.SetThreadDpiAwarenessContext(ctypes.c_void_p(-4))
            scale = user.GetDpiForSystem() / 96
            area = wt.RECT()
            if not user.SystemParametersInfoW(48, 0, ctypes.byref(area), 0):
                return
            w, h = round(324 * scale), round(76 * scale)
            x, y = (area.left + area.right - w) // 2, (area.top + area.bottom - h) // 2
            title = "AnkiForge AI   ·   正在打开工作台…"
            hwnd = wt.HWND(user.CreateWindowExW(0x08000080, "STATIC", title, 0x80000281,
                                                x, y, w, h, None, None, None, None))
            if not hwnd:
                return
            font = wt.HANDLE(gdi.CreateFontW(-round(17 * scale), 0, 0, 0, 500, 0, 0, 0,
                                              1, 0, 0, 5, 0, "Microsoft YaHei UI"))
            if font:
                user.SendMessageW(hwnd, 0x30, font, 0)
            edge = round(23 * scale)
            mask = wt.HANDLE(gdi.CreateRoundRectRgn(0, 0, w+1, h+1, edge, edge))
            if mask and not user.SetWindowRgn(hwnd, mask, 0):
                gdi.DeleteObject(mask)
            user.ShowWindow(hwnd, 4)
            user.UpdateWindow(hwnd)
            msg = wt.MSG()
            while not done.wait(.035):
                while user.PeekMessageW(ctypes.byref(msg), None, 0, 0, 1):
                    user.DispatchMessageW(ctypes.byref(msg))
        finally:
            if hwnd:
                user.DestroyWindow(hwnd)
            if font:
                gdi.DeleteObject(font)

    threading.Thread(target=show, daemon=True, name="opening").start()
    return done


def main():
    if (os.name != "nt" or not sys.flags.isolated or not sys.dont_write_bytecode or
            len(sys.argv) != 6 or sys.argv[2] not in PRODUCTS or not __debug__):
        return 2
    _, action, mode, expected, addon, skills = sys.argv
    verify(expected)
    if action == "open":
        # Return the terminal immediately. A private process continues to hold the
        # exclusive lock until Anki has finished closing all its database handles.
        owner = subprocess.Popen(
            [sys.executable, "-I", "-B", "-X", "utf8", str(RUN / "start_desktop.py"),
             "desktop", mode, expected, addon, skills],
            cwd=RUN, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=subprocess.CREATE_NO_WINDOW,
        )
        if not sys.stdout.isatty():
            print("AnkiForge PID", owner.pid, flush=True)
        return 0
    if action != "desktop":
        return 2
    sys.path.insert(0, str(RUN))
    starter = importlib.import_module(PRODUCTS[mode])
    sys.argv[:] = [starter.__file__, "--interactive",
                   "--package", str(RUN.parent / "ankiforge_ai.ankiaddon"),
                   "--skills", str(RUN.parent / "ankiforge-skills.zip"),
                   "--addon-sha", addon, "--skills-sha", skills]
    errors = io.StringIO()
    with contextlib.redirect_stderr(errors):
        result = starter.main()
    if result:
        raise RuntimeError(errors.getvalue().strip()[-850:] or
                           "未能打开独立工作台。请先正常退出其他 Anki，再试一次。")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception as exc:
        message = str(exc) or "请重新解压完整体验包。"
        if sys.argv[1:2] == ["open"]:
            print(message, file=sys.stderr)
        else:
            ctypes.windll.user32.MessageBoxW(None, message, "AnkiForge AI  ·  启动未完成", 0x10 | 0x10000)
        sys.exit(1)
