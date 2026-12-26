"""Offline launcher boundary tests. No Anki, real profiles or external processes."""
from __future__ import annotations

import hashlib
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, patch
from zipfile import ZipFile

from scripts.compat import project_replay as demo


def sample():
    data = dict(schema=1, projects={}, feedback=dict(
        front="如何取件？", back="出示凭据。", extra="记住取件时间", source="工作室",
        quote="预约后次日凭单取件。", reason="条件遗漏", replacement={"back": "次日凭单取件。"}))
    for key in ("chapter", "engineering", "recognition", "expression", "chart"):
        pid = "project_" + key
        data["projects"][key] = [
            dict(op="project", action="create", id=pid, source="示例"),
            dict(op="project", action="draft", id=pid, batch="batch_" + key, items=[])]
    return data


class Boundary(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.path = self.folder / "input.json"

    def load(self, data):
        self.path.write_text(json.dumps(data), encoding="utf8")
        return demo.load_sample(self.path)

    def test_explicit_mode_no_profile_or_external_link_input(self):
        args = ["--addon-sha", "1"*64, "--skills-sha", "2"*64, "--sample", str(self.path),
                "--package", "a", "--skills", "b"]
        from contextlib import redirect_stderr
        from io import StringIO
        with redirect_stderr(StringIO()):
            for invalid in ([], ["--check"], ["--interactive", "--check"], ["--interactive", "--link", "file"],
                            ["--interactive", "--profile", "my_profile"]):
                with self.subTest(invalid=invalid), self.assertRaises(SystemExit):
                    demo.parse_args(args + invalid)
        self.assertTrue(demo.parse_args(args + ["--interactive"]).interactive)

    def test_requires_both_digests_and_committed_020(self):
        skills, addon = self.folder / "skills.zip", self.folder / "release.ankiaddon"
        with ZipFile(skills, "w") as z:
            for member in ("ankiforge/scripts/forge.py",
                           "ankiforge/scripts/forge_mcp.py", "ankiforge/references/projects.md"):
                z.writestr(member, "test")
            for suffix in ("", "-concept", "-formula", "-language", "-visual"):
                z.writestr("ankiforge" + suffix + '/SKILL.md', '---\nmetadata:\n  version: "1.3.0"\n---\n')
        for state, version in (("development", "0.20.0"), ("committed", "0.19.0"), ("committed", "0.20.0")):
            with ZipFile(addon, "w") as z:
                z.writestr("manifest.json", json.dumps(dict(package="ankiforge_ai", version=version,
                                                           human_version=version)))
                z.writestr("build_info.json", json.dumps(dict(state=state, commit="d"*40, runtime_sha256="b"*64)))
            args = Mock(package=addon, skills=skills, addon_sha=hashlib.sha256(addon.read_bytes()).hexdigest(),
                        skills_sha=hashlib.sha256(skills.read_bytes()).hexdigest())
            if version == "0.20.0" and state == "committed":
                self.assertEqual(demo.verify_bundle(args)["commit"], "d"*40)
                for field in ("addon_sha", "skills_sha"):
                    prior = getattr(args, field)
                    setattr(args, field, "e"*64)
                    with self.assertRaises(ValueError):
                        demo.verify_bundle(args)
                    setattr(args, field, prior)
            else:
                with self.assertRaises(ValueError):
                    demo.verify_bundle(args)
        with ZipFile(skills, "w") as z:
            for member in ("ankiforge/scripts/forge.py", "ankiforge/scripts/forge_mcp.py",
                           "ankiforge/references/projects.md"):
                z.writestr(member, "test")
            for suffix in ("", "-concept", "-formula", "-language", "-visual"):
                z.writestr("ankiforge" + suffix + '/SKILL.md', '---\nmetadata:\n  version: "1.2.0"\n---\n')
        args.skills_sha = hashlib.sha256(skills.read_bytes()).hexdigest()
        with self.assertRaisesRegex(ValueError, "1.3.0"):
            demo.verify_bundle(args)

    def test_cannot_prepare_an_existing_directory(self):
        self.path.write_text("prior work", encoding="utf-8")
        with self.assertRaises(RuntimeError):
            demo.prepare(self.folder, self.folder, Mock(), {}, {})
        self.assertEqual(self.path.read_text(), "prior work")

    def test_disposable_root_outlives_anki_file_handles_on_success_and_failure(self):
        # A Windows process can own the crash log and preferences until exit.
        # Cleanup must happen afterwards, without following a user-supplied path.
        prior = self.folder / "prefs21.db"
        prior.write_bytes(b"keep")
        for code in (0, 1):
            with self.subTest(exit_code=code):
                worker = Mock(exitcode=code)
                ctx = Mock()
                ctx.Process.return_value = worker
                opened = []

                def start():
                    root = ctx.Process.call_args.kwargs["args"][-1]
                    self.assertTrue(root.is_dir())
                    self.assertNotEqual(root, self.folder)
                    opened.append((root / "prefs21.db").open("wb"))

                def join():
                    self.assertTrue(Path(opened[0].name).exists())
                    opened[0].close()

                worker.start.side_effect = start
                worker.join.side_effect = join
                with patch("multiprocessing.get_context", return_value=ctx):
                    self.assertEqual(demo.with_temporary_profile(Mock(), {}), code)
                self.assertFalse(Path(opened[0].name).parent.exists())
                self.assertEqual(prior.read_bytes(), b"keep")

    def test_reject_commands_and_paths_before_loading_plugin(self):
        for changes in (dict(file="private.md"), dict(image_file="../chart.png"),
                        dict(op="submit"), dict(action="clean"), dict(action="share"),
                        dict(session="wrong"), dict(version=1), dict(deck_id=1),
                        dict(model_id=1), dict(document={})):
            data = sample()
            data["projects"]["chart"][0].update(changes)
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.load(data)
        data = sample()
        data["feedback"]["replacement"]["front"] = "不允许扩大范围"
        with self.assertRaises(ValueError):
            self.load(data)
        data = sample()
        data["projects"]["chapter"].append(dict(op="revise", id="batch_chart", changes=[]))
        with self.assertRaises(ValueError):
            self.load(data)

    def test_closed_loopback_only(self):
        demo.local_only("socket.connect", (None, ("127.0.0.1", 80)))
        for event, data in (("socket.bind", (None, ("0.0.0.0", 80))),
                            ("socket.connect", (None, ("192.0.2.1", 80))),
                            ("socket.getaddrinfo", ("example.org",))):
            with self.assertRaises(PermissionError):
                demo.local_only(event, data)

    def test_only_one_plain_extra_in_chapter(self):
        valid = dict(op="edit_extra", id="batch_chapter", item="card_1", extra="我手动加的助记")
        data = sample()
        chapter = data["projects"]["chapter"]
        chapter.append(valid)
        self.assertEqual(self.load(data)["projects"]["chapter"][-1], valid)
        for changes in (dict(id="batch_chart"), dict(extra=""), dict(extra="x"*601), dict(script="input"),
                        dict(action="approve"), dict(front="题面不许改"), dict(item="*/file")):
            chapter[-1] = dict(valid, **changes)
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                self.load(data)
        chapter[-1] = valid
        chapter.append(valid)
        with self.assertRaises(ValueError):
            self.load(data)
        chapter.pop()
        data["projects"]["chart"].append(dict(valid, id="batch_chart"))
        with self.assertRaises(ValueError):
            self.load(data)

    def test_revisions_use_live_task_version_not_project_version(self):
        data = sample()
        events = data["projects"]["chapter"]
        events += [dict(op="project", action="append", id="project_chapter", source="新篇"),
                   dict(op="revise", id="batch_chapter", changes=[dict(id="note", extra="手改")])]
        events = self.load(data)["projects"]["chapter"]
        calls = []

        def respond(req, **options):
            calls.append(req.copy())
            if req["op"] == "project" and req["action"] == "status":
                return dict(version=8, id="project_chapter")
            if req["op"] == "status":
                return dict(version=3)
            return dict(version=1, id=req["id"])
        service = Mock(session="temporary", request=respond)
        demo.replay_project(service, events, 81, 94)
        draft, = [e for e in calls if e.get("action") == "draft"]
        self.assertEqual((draft["deck_id"], draft["model_id"], draft["version"]), (81, 94, 8))
        update, = [e for e in calls if e["op"] == "revise"]
        self.assertEqual((update["id"], update["version"]), ("batch_chapter", 3))
        self.assertTrue(all(e["session"] == "temporary" for e in calls))
        self.assertTrue(all("version" not in e for e in events))
