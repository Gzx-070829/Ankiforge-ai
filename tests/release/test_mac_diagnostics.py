"""Package and interpreter checks only. No GUI, Apple hardware or user profile."""
from hashlib import sha256
import json
import os
from pathlib import Path
from shutil import copyfile
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch
from zipfile import ZipFile

from scripts.release import mac_diagnostics as apple
from scripts.build_ankiaddon import _runtime_digest, _write_archive


ROOT = Path(__file__).resolve().parents[2]


class MacDiagnostics(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory(prefix="mac-rc1-")
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.folder = self.root / "素材 与 课程 Cafe\u0301" / "Mac"
        self.folder.mkdir(parents=True)
        self.diagnostic = self.folder / "mac_diagnostics.py"
        self.command = self.folder / "自检.command"
        copyfile(ROOT / "scripts/release/mac_diagnostics.py", self.diagnostic)
        copyfile(ROOT / "scripts/release/mac_check.command", self.command)
        copyfile(ROOT / "docs/trial/mac.txt", self.folder / "先读这个.txt")
        self.addon = self.folder / apple.ADDON
        self.skills = self.folder / apple.SKILLS
        names = ("manifest.json", "__init__.py", "ui/write_one.py", "ui/studio_home.py", "agent/card_faces/pocket_8.py")
        _write_archive(self.addon, [(ROOT / "ankiforge_ai" / name, name) for name in names])
        with ZipFile(self.addon, "a") as archive:
            self.runtime = _runtime_digest(archive)
            archive.writestr("build_info.json", json.dumps({"runtime_sha256": self.runtime}))
        files = list((ROOT / "skills").glob("ankiforge*/SKILL.md")) + [ROOT / "skills/ankiforge/scripts/forge.py"]
        _write_archive(self.skills, [(p, p.relative_to(ROOT / "skills").as_posix()) for p in files])

    def test_independent_interpreter_from_other_directory(self):
        before = {p: sha256(p.read_bytes()).hexdigest() for p in self.folder.iterdir()}
        self.assertEqual(len(before), 5)
        proc = subprocess.run([sys.executable, "-I", "-B", "-S", "-X", "utf8", str(self.diagnostic)],
                              cwd=self.root, env=dict(os.environ, PATH="", HOME=str(self.root), USERPROFILE=str(self.root)),
                              timeout=30, capture_output=True)
        self.assertEqual(proc.returncode, 0, proc.stdout)
        self.assertEqual(proc.stderr, b"")
        self.assertNotIn("素材", proc.stdout.decode("utf8"))
        result = json.loads(proc.stdout)
        self.assertEqual(result["runtime_sha256"], self.runtime)
        self.assertEqual((result["addon"], result["skills"]), ("0.26.1", "1.9.0"))
        self.assertTrue(result["cli_help"])
        self.assertFalse(result["desktop_tested"] or result["anki_started"])
        self.assertEqual(before, {p: sha256(p.read_bytes()).hexdigest() for p in self.folder.iterdir()})
        self.assertFalse((self.root / ".ankiforge").exists())

    def test_mac_platform_gate_is_not_a_desktop_claim(self):
        for platform, arch, fails in (("Darwin", "arm64", False), ("Darwin", "x86_64", False),
                                      ("Darwin", "unknown", True), ("Windows", "AMD64", True)):
            with self.subTest(platform=platform, arch=arch), patch.object(apple.platform, "system", return_value=platform), \
                    patch.object(apple.platform, "machine", return_value=arch), patch.object(apple, "_help", return_value=True):
                result = apple.check(self.folder, mac=True)
                self.assertEqual(result["failed"], ["mac"] if fails else [])
                self.assertEqual(result["exit_code"], 4 if fails else 0)
                self.assertFalse(result["desktop_tested"])

    def test_missing_optional_tools_and_broken_plugin_are_separate(self):
        self.skills.rename(self.folder / "missing.zip")
        report = apple.check(self.folder)
        self.assertEqual(report["failed"], ["skills", "cli"])
        self.assertEqual(report["addon"], apple.VERSION)
        with ZipFile(self.addon, "a") as archive:
            archive.writestr("modified.txt", "SECRET")
        report = apple.check(self.folder)
        self.assertIn("addon", report["failed"])
        self.assertNotIn("SECRET", str(report))

    def test_never_execute_an_unverified_client(self):
        original = apple._members(self.skills)
        for key, value in (("ankiforge/scripts/forge.py", b"raise RuntimeError('SECRET')"),
                           ("ankiforge/SKILL.md", original["ankiforge/SKILL.md"].replace(b"1.9.0", b"1.8.4")),
                           ("../outside", b"unused")):
            with self.subTest(name=key), patch.object(apple.subprocess, "run", side_effect=AssertionError) as run:
                with ZipFile(self.skills, "w") as archive:
                    for path, content in {**original, key: value}.items():
                        archive.writestr(path, content)
                self.assertEqual(apple.check(self.folder)["failed"], ["skills", "cli"])
                run.assert_not_called()

    def test_command_is_lf_and_has_no_implicit_installer_or_link(self):
        data = self.command.read_bytes()
        self.assertTrue(data.startswith(b"#!/bin/sh\n"))
        self.assertNotIn(b"\r", data)
        self.assertIn(b'"$base/mac_diagnostics.py" --mac --human', data)
        self.assertIn(b"/opt/homebrew/bin/python3", data)
        for text in (b"/usr/bin/python3", b"curl ", b"sudo ", b"pip ", b"link.json", b"xattr ", b"open -a"):
            self.assertNotIn(text, data)
