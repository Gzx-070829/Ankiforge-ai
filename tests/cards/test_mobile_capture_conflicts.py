"""Local phone-note imports only. All collections and materials are synthetic."""
import json
from pathlib import Path
import sqlite3
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from ankiforge_ai.agent import projects
from ankiforge_ai.agent.mobile_capture import parse_capture, read_capture, selection_snapshot
from ankiforge_ai.agent.collection import Problem
from ankiforge_ai.agent.service import Service
from tests.agent.test_course_guidance import Classroom


def sample(text="x < y 且 z > 0", **kw):
    data = dict(format="ankiforge.capture.1", subject="条件", goal="区分两个条件", text=text)
    return parse_capture(json.dumps({**data, **kw}).encode())


class CaptureConflicts(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "learning.sqlite"
        self.s = Service(self.path, Classroom(), "local")
        self.a = self.course("A", 2)
        self.b = self.course("B", 7)
        self.f = sample()

    def course(self, name, budget, key=None, enabled=True):
        return self.s.learning_library("save", course=key, name=name, enabled=enabled,
                                       options=dict(budget=budget))["id"]

    def local(self, p, action, **kwargs):
        req = dict(op="project", session=self.s.session, id=p["id"], action=action, **kwargs)
        if action not in ("create", "status"):
            req["version"] = p["version"]
        return self.s.request(req, origin="desktop")

    def create(self, name, course=None):
        return self.local({"id": name}, "create", source="同名的任务", goal="原目标", title="条件",
                          course=course or self.b)

    def shown(self, p, name="B"):
        return selection_snapshot(self.s.target.identity, self.f, p["course"], name, project=p)

    def test_copy_intent_and_lost_reply(self):
        initial, _ = self.s.import_capture(self.f, course=self.a)
        self.assertEqual(initial["budget"], 2)
        active = self.local(initial, "share")
        with self.assertRaisesRegex(Problem, "其他课程"):
            self.s.import_capture(self.f, course=self.b)
        ref = "a" * 32
        result, added = self.s.import_capture(self.f, course=self.b, copy_ref=ref)
        self.assertTrue(added)
        self.assertEqual((result["budget"], result["shared"]), (7, False))
        self.s = Service(self.path, Classroom(), "local")
        again, added = self.s.import_capture(self.f, course=self.b, copy_ref=ref)
        self.assertFalse(added)
        self.assertEqual(result["id"], again["id"])
        with self.assertRaises(Problem):
            self.s.import_capture(sample("新材料"), course=self.b, copy_ref=ref)
        with self.assertRaises(Problem):
            self.s.import_capture(self.f, course=self.a, copy_ref=ref)
        different, added = self.s.import_capture(self.f, course=self.b, copy_ref="b"*32)
        self.assertTrue(added)
        self.assertNotEqual(different["id"], result["id"])
        self.local(result, "clean")
        with self.assertRaisesRegex(Problem, "已清理"):
            self.s.import_capture(self.f, course=self.b, copy_ref=ref)
        self.assertEqual(len(self.s.workspace()["projects"]), 2)
        self.assertEqual(self.local(active, "status")["handoff"], active["handoff"])

    def test_desktop_lost_reply_survives_process_identity_and_stale_window(self):
        library = self.s.target.identity
        def save(ref):
            shown = selection_snapshot(library, self.f, self.b, "B", copy_ref=ref)
            return self.s.import_capture(self.f, course=self.b, copy_ref=ref, shown=shown)
        first, new = save("1" * 32)
        self.assertTrue(new)
        self.s = Service(self.path, Classroom(), "reopened")
        pending, = self.s.workspace()["unconfirmed_copies"]
        self.assertNotIn("x < y", repr(pending))
        with self.assertRaisesRegex(Problem, "尚未确认"):
            save("2" * 32)
        same, new = save(pending[2])
        self.assertFalse(new)
        self.assertEqual(first["id"], same["id"])
        self.s.capture_received(library, pending[2])
        other, new = save("2" * 32)
        self.assertTrue(new)
        self.s.capture_received(library, pending[2])
        self.assertEqual(self.s.workspace()["unconfirmed_copies"][0][2], "2" * 32)
        self.local(other, "clean")
        self.assertNotIn("unconfirmed_copies", self.s.workspace())

    def test_explicit_append_uses_only_selected_task_and_exact_replay(self):
        old = self.local(self.create("project1"), "share")
        other = self.local(self.create("project2"), "share")
        dest = old["id"], old["version"]
        shown = self.shown(old)
        for changed in (dict(shown, library="other"), self.shown(other),
                        self.shown(dict(old, shared=False)), self.shown(dict(old, goal="不同目标"))):
            with self.assertRaises(Problem):
                self.s.import_capture(self.f, destination=dest, shown=changed)
        self.assertEqual(self.local(old, "status")["handoff"], old["handoff"])
        saved, added = self.s.import_capture(self.f, destination=dest, shown=shown)
        self.assertTrue(added)
        self.assertEqual((saved["id"], saved["goal"], saved["shared"]), (old["id"], "原目标", False))
        self.assertEqual(len(saved["materials"]), 2)
        self.s = Service(self.path, Classroom(), "local")
        replay, added = self.s.import_capture(self.f, destination=dest, shown=shown)
        self.assertFalse(added)
        self.assertEqual(saved["version"], replay["version"])
        with self.assertRaises(Problem):
            self.s.import_capture(sample("新材料"), destination=dest)
        shared = self.local(saved, "share")
        with self.assertRaises(Problem):
            self.s.import_capture(self.f, destination=dest, shown=shown)
        for fields in (self.f, sample(goal="另一个目标"), sample(subject="同文异名")):
            same, added = self.s.import_capture(fields, destination=(old["id"], shared["version"]))
            self.assertFalse(added)
            self.assertEqual(same["handoff"], shared["handoff"])
        self.assertEqual(self.local(other, "status")["handoff"], other["handoff"])

    def test_pause_disabled_missing_changed_and_unbound(self):
        unbound, fresh = self.s.import_capture(self.f)
        self.assertTrue(fresh)
        self.assertEqual(unbound["course"], "")
        paused = self.local(unbound, "pause")
        for dest in (None, (paused["id"], paused["version"])):
            with self.assertRaisesRegex(Problem, "暂停"):
                self.s.import_capture(self.f, destination=dest)
        old = self.create("project1")
        shown = self.shown(old)
        dest = old["id"], old["version"]
        self.course("B2", 7, self.b)
        with self.assertRaisesRegex(Problem, "课程"):
            self.s.import_capture(self.f, destination=dest, shown=shown)
        self.course("B2", 7, self.b, False)
        for dest in (None, dest):
            with self.assertRaisesRegex(Problem, "课程"):
                self.s.import_capture(sample("新文"), course=self.b, destination=dest)
        with self.assertRaisesRegex(Problem, "课程"):
            self.s.import_capture(sample("新文"), course="missing")
        self.assertEqual(len(self.local(old, "status")["materials"]), 1)

    def test_malformed_and_wire_fail_closed(self):
        for bad in (None, {}, dict(self.f, source="\udfff"), dict(self.f, id="new"), dict(self.f, share=True)):
            with self.assertRaises(Problem):
                self.s.import_capture(bad)
        for dest in (False, (), ("p", True), ["test", 0], ["test", 1, 1], "x", ("../", 3)):
            with self.assertRaises(Problem):
                self.s.import_capture(self.f, destination=dest)
        for extra in ("course", "copy_ref", "shown", "destination", "share", "approved", "language", "image"):
            with self.assertRaises(Problem):
                sample(**{extra: "123"})
        for op in ("capture", "import_capture"):
            with self.assertRaises(Problem):
                self.s.request(dict(op=op, session=self.s.session, fields=self.f), wire=True)
        self.assertFalse(self.s.workspace()["projects"])

    def test_rollback_keeps_original_grant_and_no_material(self):
        p = self.local(self.create("previous"), "share")
        save = projects.save

        def interrupt(db, body):
            save(db, body)
            if "_phone_append" in body:
                raise OSError("injected failure")

        with patch.object(projects, "save", interrupt), self.assertRaises(OSError):
            self.s.import_capture(self.f, destination=(p["id"], p["version"]))
        self.assertEqual(self.local(p, "status")["handoff"], p["handoff"])
        with sqlite3.connect(self.path) as db:
            self.assertEqual(db.execute("SELECT COUNT(*) FROM material").fetchone()[0], 1)
        db.close()

    def test_encoded_resources_and_file_origin(self):
        for bad in ("<画像>", "<a title='<'>", "# heading", "~~~markdown", "&lt;img src=x&gt;",
                    "%253Cimg%253E", "%2568ttps%253A%252F%252Fexample.invalid",
                    "![图](x.png)", "[链接](hidden)", "[sound :x]", "[anki:add]", "[$]a[/$]", "www.x.invalid",
                    "＜svg", r"\\files\file", "C:\\folder\\data", "mailto:test@example.invalid", "<img src=x"):
            for name in ("text", "subject", "goal"):
                with self.subTest(value=bad, name=name), self.assertRaises(Problem):
                    sample(**{name: bad + " x < y 且 z > 0"})
        for text in ("x < y 且 z > 0", "条件 x < 0 或 y > 2", "x < y and z > -2.2", "10% < 20%"):
            self.assertEqual(sample(text)["source"], text)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "sample.json"
            path.write_text(json.dumps(dict(format="ankiforge.capture.1", subject="A", goal="B", text="C")))
            # A synthetic link count exercises the check even on filesystems
            # and CI sandboxes that do not permit creating actual hard links.
            lstat = Path.lstat
            info = SimpleNamespace(st_mode=path.stat().st_mode, st_nlink=2)
            def linked(file):
                return info if file == path else lstat(file)

            with patch.object(Path, "lstat", linked), self.assertRaises(Problem):
                read_capture(path)
