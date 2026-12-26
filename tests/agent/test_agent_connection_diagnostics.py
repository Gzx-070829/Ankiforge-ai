"""First-run checks with temporary links only. No client registration or Anki."""

import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from scripts.check_mcp_env import require_sdk

from ankiforge_ai.agent.transport import Bridge


SCRIPT = Path(__file__).resolve().parents[2] / "skills/ankiforge/scripts/forge.py"
SDK = unittest.skipUnless(importlib.util.find_spec("mcp"), "Run with the optional MCP SDK")


class FirstRunTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.link = self.root / "连接 测试" / "link.json"
        self.calls = []

    def start(self, reply):
        def dispatch(req):
            self.calls.append(req)
            return reply

        bridge = Bridge(self.link, dispatch)
        bridge.start()
        self.addCleanup(bridge.close)

    def cli(self, *args, request=None, expected=0, override=""):
        proc = subprocess.run(
            [sys.executable, "-B", str(SCRIPT), "--link", str(self.link), *args],
            input=json.dumps(request).encode() if request else b"", capture_output=True,
            timeout=30, cwd=self.root, env=dict(os.environ, FORGE_MCP_PYTHON=override),
        )
        self.assertEqual(proc.returncode, expected, proc.stderr)
        self.assertNotIn(b"PRIVATE", proc.stdout + proc.stderr)
        if "--config" not in args:
            self.assertEqual(proc.stderr, b"")
        return proc

    def test_missing_sdk_does_not_hide_a_working_cli_or_request_provider_keys(self):
        self.start(dict(session="PRIVATE", decks=["PRIVATE"], operations=["review"],
                        build=dict(version="0.19.0", commit=None)))
        missing = ["--mcp-python", str(self.root / "PRIVATE")]
        report = json.loads(self.cli("doctor", "--mcp", *missing, expected=1).stdout)
        self.assertTrue(report["connected"])
        self.assertFalse(report["mcp_ready"])
        self.assertTrue(report["review_available"])
        self.assertIn("CLI", report["mcp_hint"])
        self.assertIn("无需", report["agent"])
        refused = self.cli("--config", "codex", *missing, expected=1)
        self.assertFalse(refused.stdout)
        self.assertIn(b"--mcp-python", refused.stderr)
        self.assertEqual(self.calls, [{"op": "capabilities"}])

    def test_diagnostics_never_print_server_error_details(self):
        reply = {"error": "connection_failed", "hint": "PRIVATE"}
        self.start(reply)
        self.assertIn("校验", json.loads(self.cli("doctor", expected=1).stdout)["hint"])
        reply.clear()
        reply.update(session="PRIVATE", build=dict(version="PRIVATE", commit="PRIVATE"))
        self.assertEqual(json.loads(self.cli("doctor").stdout), dict(connected=True, version=None, commit=None))

    def test_review_is_forwarded_but_approval_is_still_rejected(self):
        self.start({"phase": "prepare"})
        req = dict(op="review", id="first_01", session="fake", version=1, action="prepare")
        self.assertEqual(json.loads(self.cli(request=req).stdout)["phase"], "prepare")
        self.cli(request=dict(req, op="approve"), expected=1)
        self.assertEqual(self.calls, [req])

    @SDK
    def test_usable_sdk_and_disconnected_anki_are_independent(self):
        require_sdk()
        (self.root / "mcp.py").write_text("raise RuntimeError('PRIVATE')", encoding="utf-8")
        data = json.loads(self.cli("doctor", "--mcp", expected=1, override=str(self.root / "stale")).stdout)
        self.assertFalse(data["connected"])
        self.assertTrue(data["mcp_ready"])
        self.assertIn("启用", data["hint"])
        self.assertNotIn(str(self.root), str(data))
        self.assertFalse(self.link.exists())
        self.start(dict(session="PRIVATE", operations=["submit"]))
        legacy = json.loads(self.cli("doctor", "--mcp").stdout)
        self.assertTrue(legacy["connected"] and legacy["mcp_ready"])
        self.assertFalse(legacy["review_available"])

    @SDK
    def test_local_config_only_no_registered_client_no_image_grant_by_default(self):
        require_sdk()
        self.start(dict(session="PRIVATE"))
        images = self.root / "图片 'A'"
        images.mkdir()
        files = set(self.root.rglob("*"))
        before = self.link.read_bytes()
        config = self.cli("--config", "json", override=sys.executable)
        server = json.loads(config.stdout)["mcpServers"]["ankiforge"]
        self.assertEqual(server["command"], sys.executable)
        self.assertEqual(server["args"], [str(SCRIPT.with_name("forge_mcp.py")), "--link", str(self.link)])
        codex = self.cli("--config", "codex", "--images", str(images))
        self.assertTrue(codex.stdout.startswith(b"codex mcp add ankiforge -- "))
        self.assertIn(b"--images", codex.stdout)
        if os.name == "nt":
            self.assertIn(b"''A''", codex.stdout)
        self.assertFalse(json.loads(before)["token"].encode() in config.stdout + codex.stdout)
        self.assertFalse(self.calls)
        self.assertEqual(before, self.link.read_bytes())
        self.assertEqual(files, set(self.root.rglob("*")))

    def test_missing_image_folder_must_not_silently_change_scope(self):
        failure = self.cli("--config", "json", "--images", str(self.root / "PRIVATE"), expected=1)
        self.assertFalse(failure.stdout)
        self.assertIn(b"--images", failure.stderr)
