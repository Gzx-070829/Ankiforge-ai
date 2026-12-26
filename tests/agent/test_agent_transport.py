"""Loopback only. No Anki, real home link or external provider."""

import importlib.util
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

from ankiforge_ai.agent import transport


SCRIPT = Path(__file__).resolve().parents[2] / "skills" / "ankiforge" / "scripts" / "forge.py"


class AgentTransportTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.link = Path(temp.name) / "test" / "link.json"
        self.calls = []

    def start(self, dispatch=None):
        def echo(req):
            self.calls.append(req)
            return {"session": "fake", "request": req}

        bridge = transport.Bridge(self.link, dispatch or echo)
        bridge.start()
        self.addCleanup(bridge.close)
        return bridge

    def client(self, body=None, expected=0):
        cmd = [sys.executable, str(SCRIPT), "--link", str(self.link)]
        if body is None:
            cmd.append("capabilities")
        result = subprocess.run(
            cmd, input=body or b"", capture_output=True, timeout=20,
            env=dict(os.environ, ALL_PROXY="http://127.0.0.1:1"),
        )
        self.assertEqual(result.stderr, b"")
        self.assertEqual(result.returncode, expected)
        return json.loads(result.stdout)

    def test_script_round_trip_and_replacement_link(self):
        old = self.start()
        if os.name != "nt":
            self.assertEqual(self.link.stat().st_mode & 0o077, 0)
        first = self.link.read_bytes()
        self.assertEqual(self.client()["request"], {"op": "capabilities"})
        current = self.start()
        self.assertNotEqual(first, self.link.read_bytes())
        old.close()
        data = {"op": "submit", "session": "fake", "source": "原文😀"}
        self.assertEqual(self.client(json.dumps(data).encode())["request"], data)
        current.close()
        self.assertFalse(self.link.exists())
        self.assertEqual(self.client(expected=1)["error"], "connection_failed")

    def test_wrong_token_and_foreign_url_never_dispatch(self):
        self.start()
        obj = json.loads(self.link.read_bytes())
        obj["token"] = "f0" * 32
        for link in (obj, dict(obj, url="http://example.invalid")):
            self.link.write_text(json.dumps(link))
            self.assertEqual(self.client(expected=1)["error"], "connection_failed")
        self.assertFalse(self.calls)

    def test_diagnostics_avoid_user_content_and_explain_access_errors(self):
        def doctor():
            result = subprocess.run([sys.executable, str(SCRIPT), "--link", str(self.link), "doctor"],
                                    capture_output=True, timeout=15)
            self.assertFalse(result.stderr)
            return result.returncode, json.loads(result.stdout)

        code, data = doctor()
        self.assertNotEqual(code, 0)
        self.assertIn("工具 → AnkiForge AI · 草稿与 Agent → 连接与权限 → 开启本机连接", data["hint"])
        self.assertIn("--link", data["hint"])
        self.start(lambda request: dict(session="private", decks=["private"], profile=dict(focus="private"),
                                        build=dict(version="0.18.0", commit=None)))
        self.assertEqual(doctor(), (0, dict(connected=True, version="0.18.0", commit=None)))
        spec = importlib.util.spec_from_file_location("doctor_test", SCRIPT)
        forge = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(forge)
        for err, word in ((PermissionError, "系统用户"), (TimeoutError, "超时"),
                          (ConnectionRefusedError, "已失效")):
            response = forge.connection_failure(err("private"))
            self.assertIn(word, response["hint"])
            self.assertNotIn("private", str(response))

    def test_reject_invalid_input_and_no_approval_entrypoint(self):
        self.start()
        for data in (b"secret-material", b"[]", b'{"op":"approve"}', b"x" * (transport._LIMIT + 1)):
            self.assertEqual(self.client(data, expected=1), {"error": "invalid_request"})
        self.assertFalse(self.calls)

    def test_dispatch_exception_redacted(self):
        def fail(_):
            raise RuntimeError("source/credential must not be logged")

        self.start(fail)
        self.assertEqual(self.client(expected=1), {"error": "dispatch_failed"})

    def test_rate_limit(self):
        self.start()
        with patch.object(transport, "_RATE", 1):
            self.client()
            self.assertEqual(self.client(expected=1)["error"], "connection_failed")
        self.assertEqual(len(self.calls), 1)

    def test_server_rejects_unsigned_oversize_and_timed_out_requests(self):
        self.start()
        port = json.loads(self.link.read_bytes())["port"]
        with patch.object(transport._Handler, "timeout", 0.2):
            for packet in (b"", (transport._LIMIT + 1).to_bytes(4, "big"),
                           (2).to_bytes(4, "big") + b"x" * 32 + b"{}"):
                with socket.create_connection(("127.0.0.1", port), timeout=2) as sock:
                    with sock.makefile("rb") as stream:
                        sock.sendall(b"x" * 32)
                        self.assertEqual(len(stream.read(64)), 64)
                        sock.sendall(packet)
                        self.assertEqual(stream.read(1), b"")
        self.assertFalse(self.calls)

    def test_no_material_sent_to_unauthenticated_listener(self):
        spec = importlib.util.spec_from_file_location("forge", SCRIPT)
        forge = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(forge)
        with socket.socket() as listener:
            listener.bind(("127.0.0.1", 0))
            listener.listen(1)
            self.link.parent.mkdir()
            self.link.touch(mode=0o600)
            self.link.write_text(json.dumps({"port": listener.getsockname()[1], "token": "12" * 32}))
            sent = []

            def impersonate():
                with listener.accept()[0] as conn:
                    conn.settimeout(2)
                    sent.append(conn.makefile("rb").read(32))
                    conn.sendall(b"x" * 64)
                    sent.append(conn.recv(1024))

            server = threading.Thread(target=impersonate, daemon=True)
            server.start()
            with self.assertRaises(ValueError):
                forge.exchange(self.link, b"PRIVATE MATERIAL")
            server.join(3)
            self.assertEqual([len(block) for block in sent], [32, 0])

    def test_close_does_not_wait_on_dispatch(self):
        started, release = threading.Event(), threading.Event()

        def blocking(req):
            started.set()
            release.wait(5)
            return {"op": req["op"]}

        bridge = self.start(blocking)
        proc = subprocess.Popen(
            [sys.executable, str(SCRIPT), "--link", str(self.link), "capabilities"],
            stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        )
        try:
            self.assertTrue(started.wait(3))
            closer = threading.Thread(target=bridge.close, daemon=True)
            closer.start()
            closer.join(2)
            self.assertFalse(closer.is_alive())
            self.assertFalse(self.link.exists())
        finally:
            release.set()
            proc.communicate(timeout=5)
