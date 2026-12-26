"""Local-only settings and method exchange, independent of Qt or a host LLM."""
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from ankiforge_ai.agent.collection import Problem
from ankiforge_ai.agent import learning_library as lib
from ankiforge_ai.agent.study_plan import suggest


class LearningLibraryTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "local.db"
        self.open()

    def open(self):
        self.db = sqlite3.connect(self.path)
        self.addCleanup(self.db.close)
        lib.schema(self.db)

    def action(self, action="state", **data):
        with self.db:
            return lib.local(self.db, "A", action, **data)

    def profile(self, course, name, options, enabled=True):
        return self.action("save", course=course, name=name, options=options, enabled=enabled)

    def test_layering_reopen_disable_clear_and_no_leak(self):
        self.profile("", "通用偏好", dict(preferences=dict(direction="expression", detail="short"),
                                     notes="保留时间条件", method="language", budget=5))
        team = self.profile(None, "对话练习", dict(preferences=dict(known="招呼", detail="detailed"),
                                              goal="听懂邀请", budget=4))["id"]
        self.db.close()
        self.open()
        self.assertEqual(lib.catalog(self.db, "A"), [dict(id=team, name="对话练习", enabled=True)])
        self.assertEqual(lib.catalog(self.db, "B"), [])
        with self.assertRaises(Problem):
            lib.resolve(self.db, "B", team, {}, {})
        defaults = dict(preferences=dict(level="beginner", budget=3), method="concept")
        options = lib.resolve(self.db, "A", team, defaults, dict(preferences=dict(direction="recognition"), budget=2))
        self.assertEqual(options, dict(goal="听懂邀请", budget=2, method="language", notes="保留时间条件", exclude="",
                                       preferences=dict(level="beginner", known="招呼", detail="detailed", direction="recognition")))
        self.assertEqual(defaults["preferences"]["budget"], 3)
        self.assertEqual(lib.resolve(self.db, "A", "", defaults, {})["preferences"]["direction"], "expression")
        self.assertEqual(lib.resolve(self.db, "B", "", defaults, {})["budget"], 3)
        self.profile(team, "对话练习", {"goal": "课程私密内容"}, False)
        self.assertNotIn("课程私密内容", str(lib.resolve(self.db, "A", team, {}, {})))
        self.action("delete", course=team)
        self.action("delete", course="")
        self.assertEqual(lib.resolve(self.db, "A", "", {}, {}), lib.resolve(self.db, "B", "", {}, {}))

    def test_same_content_changes_plan_without_erasing_conditions(self):
        self.profile("", "通用偏好", dict(method="language", preferences=dict(direction="recognition")))
        c = self.profile(None, "表达", dict(preferences=dict(direction="expression", known="问候语")))["id"]
        sections = [dict(id=str(i), selected=True, chars=10, title=t, has_image=False)
                    for i, t in enumerate(("问候语", "邀请须在周五前回复"))]
        def plan(course):
            return suggest(dict(sections=sections, **lib.resolve(self.db, "A", course, {}, {})))
        self.assertIn("语境理解", plan("")[1]["practice"])
        revised = plan(c)
        self.assertEqual(revised[0]["role"], "skip")
        self.assertIn("情境表达", revised[1]["practice"])
        self.assertEqual(revised[1]["title"], sections[1]["title"])

    def package(self, **updates):
        pack = json.loads(self.action("export", id="forge.concept", version=lib.VERSION))
        pack.update(id="my.concepts", name="按前提辨析", version="1.0.0")
        pack.update(updates)
        return json.dumps(pack, ensure_ascii=False)

    def test_method_install_version_delta_and_isolation(self):
        payload = self.package()
        self.action("import", text=payload)
        self.assertEqual(lib.methods(self.db, "A", "concept", {}), [])
        def enable(version, enabled=True):
            self.action("enable", id="my.concepts", version=version, enabled=enabled)
        enable("1.0.0")
        self.db.close()
        self.open()
        row, = lib.methods(self.db, "A", "concept", {})
        self.assertEqual(row["version"], "1.0.0")
        self.assertIn(json.loads(payload)["instructions"], row["instructions"])
        self.assertEqual(lib.methods(self.db, "A", "language", {}), [])
        self.assertEqual(lib.methods(self.db, "B", "concept", {}), [])
        known = {"my.concepts": "1.0.0"}
        self.assertEqual(lib.methods(self.db, "A", "concept", known), [])
        self.action("import", text=self.package(version="1.1.0", instructions="先检查反例。"))
        self.assertEqual(lib.methods(self.db, "A", "concept", known), [])
        enable("1.1.0")
        new, = lib.methods(self.db, "A", "concept", known)
        self.assertIn("先检查反例", new["instructions"])
        self.assertEqual(json.loads(self.action("export", id="my.concepts", version="1.0.0")), json.loads(payload))
        enable("1.1.0", False)
        self.assertEqual(lib.methods(self.db, "A", "concept", {}), [])
        self.action("remove", id="my.concepts", version="1.1.0")
        with self.assertRaises(Problem):
            self.action("export", id="my.concepts", version="1.1.0")

    def test_invalid_imports_cannot_overwrite_or_self_enable(self):
        self.action("import", text=self.package())
        for text in (self.package(enabled=True), self.package(script="cmd"),
                     self.package(version="2"), self.package(id="../foo"), self.package(id="forge.concept"),
                     self.package(method="general"), self.package(name="<b>Method</b>"), self.package(),
                     self.package(instructions="x"*1500), '{"schema":1,'+self.package()[1:], '[]', 'x'*65537):
            with self.assertRaises(Problem):
                self.action("import", text=text)
        self.assertEqual(lib.methods(self.db, "A", "concept", {}), [])
        self.assertEqual(len(self.action()["packages"]), 5)

    def test_profile_validation_and_feedback_are_explicit(self):
        before = self.action()
        for invalid in ({"budget": True}, {"budget": 61}, {"method": "x"},
                        {"preferences": {"level": "maybe"}}, {"source": "private"}, {"goal": "x"*301}):
            with self.assertRaises(Problem):
                self.profile(None, "错误", invalid)
        self.assertEqual(before, self.action())
        suggestion = lib.with_feedback({"notes": "按原单位"}, "保留条件")
        self.assertIn("按原单位", suggestion["notes"])
        self.assertIn("保留条件", suggestion["notes"])
        self.assertEqual(before, self.action())
