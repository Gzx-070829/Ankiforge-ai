import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch

from scripts.compat import mac_environment as apple


class AppleChecks(unittest.TestCase):
    def test_darwin_states_are_independent(self):
        def run(cmd, **opts):
            self.assertTrue(Path(cmd[0]).is_absolute() or cmd[0].startswith("/"))
            if cmd[0] == "/usr/bin/pgrep":
                return subprocess.CompletedProcess(cmd, 0, b"123")
            if cmd[0] == "/usr/sbin/sysctl":
                return subprocess.CompletedProcess(cmd, 0, b"1")
            if cmd[0] == "/usr/bin/sw_vers":
                return subprocess.CompletedProcess(cmd, 0, b"14.7")
            return subprocess.CompletedProcess(cmd, 1, b"SECRET/path/")

        with patch.object(apple.platform, "system", return_value="Darwin"), \
                patch.object(apple.platform, "machine", return_value="arm64"), \
                patch.object(apple.subprocess, "run", side_effect=run), \
                patch.object(apple, "connection", return_value="unverified"):
            report = apple.collect(Path("/Volumes/中文 外置 Cafe\u0301/SECRET/link.json"))
        self.assertEqual(report["anki_process"], "detected")
        self.assertEqual(report["macos"], "14.7")
        self.assertEqual(report["arm64_capable"], "yes")
        self.assertEqual(report["connection"], "unverified")
        self.assertEqual(report["registered_client"], "unverified")
        self.assertEqual(report["cli"], "failed")
        self.assertNotIn("SECRET", json.dumps(report))

    def test_missing_corrupt_and_untrusted_links(self):
        with tempfile.TemporaryDirectory() as folder:
            link = Path(folder) / "Application Support" / "中文 Cafe\u0301" / "link.json"
            self.assertEqual(apple.connection(link), "missing")
            link.parent.mkdir(parents=True)
            link.write_bytes(b"{secret")
            self.assertEqual(apple.connection(link), "unverified")
            with patch.object(apple.subprocess, "run", side_effect=PermissionError("SECRET")):
                self.assertNotIn("SECRET", json.dumps(apple.collect(link)))

    def test_cli_with_empty_path_and_no_link(self):
        with tempfile.TemporaryDirectory() as folder:
            link = Path(folder) / "中文 Cafe\u0301 SECRET" / "link.json"
            with patch.dict("os.environ", PATH=""):
                data = subprocess.check_output([sys.executable, "-I", "-B", str(Path(apple.__file__).resolve()),
                                                "--link", str(link)], cwd=folder, timeout=40)
            report = json.loads(data)
            self.assertEqual(report["cli"], "ready")
            self.assertEqual(report["connection"], "missing")
            self.assertNotIn("SECRET", str(data))
            self.assertFalse(link.exists())

    def test_shell(self):
        script = Path(apple.__file__).with_name("mac_environment.command").read_bytes()
        self.assertTrue(script.startswith(b"#!/bin/sh\n"))
        self.assertNotIn(b"\r", script)
        self.assertNotIn(b"which ", script)

    def test_authenticated_probe_has_no_learning_operation(self):
        with tempfile.TemporaryDirectory() as folder:
            scripts = Path(folder) / "外置 空格 Cafe\u0301"
            scripts.mkdir()
            link = scripts / "connection.json"
            link.write_bytes(b"SECRET")
            (scripts / "forge.py").write_text(
                "def exchange(path, body):\n"
                "    assert path.read_bytes() == b'SECRET' and body == b'{}'\n"
                "    return {'error': 'invalid_request'}\n", encoding="utf-8")
            with patch.object(apple, "SCRIPTS", scripts):
                self.assertEqual(apple.connection(link), "authenticated")
                (scripts / "forge.py").write_text("raise RuntimeError('SECRET')", encoding="utf-8")
                self.assertEqual(apple.connection(link), "unverified")
            self.assertEqual(link.read_bytes(), b"SECRET")
