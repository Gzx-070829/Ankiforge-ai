"""One authenticated JSON exchange per loopback connection. No Qt or collection work here."""

import collections
import contextlib
import hmac
import json
import os
from pathlib import Path
import secrets
import socketserver
import tempfile
import threading
import time

_LIMIT = 8 * 1024 * 1024
_RATE = 60
_LINK_LOCK = threading.Lock()


def _protect_windows(path):
    # Protected DACL: only OWNER RIGHTS, no inherited entries. Apply before writing.
    import ctypes
    from ctypes import wintypes

    api = ctypes.WinDLL("advapi32", use_last_error=True)
    convert = api.ConvertStringSecurityDescriptorToSecurityDescriptorW
    convert.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, ctypes.POINTER(ctypes.c_void_p), ctypes.c_void_p]
    apply = api.SetFileSecurityW
    apply.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, ctypes.c_void_p]
    descriptor = ctypes.c_void_p()
    if not convert("D:P(A;;FA;;;OW)", 1, ctypes.byref(descriptor), None):
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        if not apply(str(path), 0x80000004, descriptor):
            raise ctypes.WinError(ctypes.get_last_error())
    finally:
        ctypes.windll.kernel32.LocalFree(descriptor)


@contextlib.contextmanager
def _link_guard(path):
    # Serialize compare-and-remove with publication by another Anki instance.
    with _LINK_LOCK, path.with_suffix(".json.lock").open("a+b") as lock:
        if os.name == "nt":
            import msvcrt
            lock.seek(0)
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield  # Closing the handle releases the lock, even on process exit.


def _publish(path, content):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with _link_guard(path):
        fd, name = tempfile.mkstemp(dir=path.parent)
        try:
            with os.fdopen(fd, "wb") as out:
                if os.name == "nt":
                    _protect_windows(name)
                out.write(content)
            os.replace(name, path)
        finally:
            Path(name).unlink(missing_ok=True)


class _Server(socketserver.ThreadingTCPServer):
    daemon_threads = True
    block_on_close = False

    def __init__(self, dispatch):
        self.dispatch = dispatch
        self.token = secrets.token_bytes(32)
        self.closed = threading.Event()
        self.slots = threading.BoundedSemaphore(8)
        self.arrivals = collections.deque()
        super().__init__(("127.0.0.1", 0), _Handler)

    def verify_request(self, request, client_address):
        now = time.monotonic()
        while self.arrivals and self.arrivals[0] <= now - 10:
            self.arrivals.popleft()
        if self.closed.is_set() or len(self.arrivals) >= _RATE or not self.slots.acquire(False):
            return False
        self.arrivals.append(now)
        return True

    def process_request_thread(self, request, client_address):
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.slots.release()

    def handle_error(self, request, client_address):
        # Never log wire data or exception values.
        pass


class _Handler(socketserver.StreamRequestHandler):
    timeout = 5

    def handle(self):
        # A fresh nonce on each side prevents replay and authenticates a reused
        # port before the client transmits private material.
        key = self.server.token
        challenge = self.rfile.read(32)
        if len(challenge) != 32:
            return
        nonce = secrets.token_bytes(32)
        context = challenge + nonce
        self.wfile.write(nonce + hmac.digest(key, b"server" + context, "sha256"))
        size = int.from_bytes(self.rfile.read(4), "big")
        if not 0 < size <= _LIMIT:
            return
        signature = self.rfile.read(32)
        body = self.rfile.read(size)
        if len(body) != size or not hmac.compare_digest(
            signature, hmac.digest(key, b"request" + context + body, "sha256")
        ):
            return
        if self.server.closed.is_set():
            return
        try:
            request = json.loads(body.decode("utf-8"))
            if not isinstance(request, dict) or request.get("op") not in (
                "capabilities", "submit", "revise", "status", "open", "search", "review", "project"
            ):
                raise ValueError
        except (ValueError, RecursionError):
            response = {"error": "invalid_request"}
        else:
            try:
                response = self.server.dispatch(request)
            except Exception:
                response = {"error": "dispatch_failed"}
        data = json.dumps(response, ensure_ascii=False, allow_nan=False).encode("utf-8")
        if len(data) > _LIMIT:
            data = b'{"error":"response_too_large"}'
        mac = hmac.digest(key, b"reply" + context + data, "sha256")
        self.wfile.write(len(data).to_bytes(4, "big") + mac + data)


class Bridge:
    """Start and close from the owning thread. Do not wait on dispatch during shutdown."""

    def __init__(self, path: Path, dispatch):
        self.path = path
        self.dispatch = dispatch
        self._server = None

    def start(self):
        if self._server is not None:
            return
        server = _Server(self.dispatch)
        self._link = json.dumps({"port": server.server_address[1], "token": server.token.hex()}).encode()
        try:
            _publish(self.path, self._link)
            threading.Thread(target=server.serve_forever, args=(0.05,), daemon=True).start()
        except Exception:
            server.server_close()
            self._remove_link()
            raise
        self._server = server

    def _remove_link(self):
        try:
            with _link_guard(self.path):
                if not self.path.is_symlink() and self.path.stat().st_size == len(self._link):
                    if hmac.compare_digest(self.path.read_bytes(), self._link):
                        self.path.unlink()
        except OSError:
            # File missing, locked or replaced. The socket is closed regardless.
            pass

    def close(self):
        server, self._server = self._server, None
        if server is None:
            return
        server.closed.set()
        server.shutdown()
        server.server_close()
        self._remove_link()
