"""A retired personal method version must not describe a newly edited rule."""
from pathlib import Path
import tempfile
import unittest

from ankiforge_ai.agent.service import Problem, Service
from tests.agent.test_agent_service import submission
from tests.agent.test_course_guidance import Classroom


class PersonalRevision(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "methods.sqlite"
        self.s = Service(self.path, Classroom(), "live")
        self.course = self.s.learning_library(
            "save", course=None, name="数学", enabled=True, options={})["id"]
        self.s.learning_library("bind", course=self.course, deck_id=1, enabled=True, share=True)
        self.first = self.rule("先举例")
        self.second = self.rule("写出定义", self.first)
        self.task = self.s.request(dict(submission(), use=self.prep()["use"]), wire=True)

    def rule(self, instructions, previous=None):
        opts = dict(previous=previous["id"], version=previous["version"]) if previous else {}
        return self.s.learning_library(
            "remember", lifetime="course", course=self.course, method="concept", name="例题",
            scope="课程", instructions=instructions, exceptions="无", **opts)

    def prep(self):
        return self.s.request(dict(op="capabilities", prepare=dict(deck_id=1, method="concept")),
                              wire=True)["guidance"]

    def retire(self):
        self.s.learning_library("assign", course=self.course, id=self.first["id"],
                                version=self.first["version"], enabled=True)
        self.s.learning_library("remove", id=self.second["id"], version=self.second["version"])

    def test_reedit_after_restart_has_distinct_receipt(self):
        self.retire()
        self.s = Service(self.path, Classroom(), "reopened")
        self.rule("不用定义，只写公式", self.first)
        report = self.s.teaching(self.task)
        self.assertEqual(report["original"][0]["version"], "1.0.1")
        self.assertEqual(report["current"][0]["version"], "1.0.2")
        self.assertTrue(report["changed"])

    def test_skip_for_removed_rule_does_not_skip_replacement(self):
        self.s.teaching(self.task, skip=[self.second["id"]])
        self.assertFalse(self.prep()["active"])
        self.retire()
        self.rule("不用定义，只写公式", self.first)
        self.assertIn("不用定义，只写公式", str(self.prep()["methods"]))

    def test_remove_last_version_leaves_no_counter(self):
        self.retire()
        self.s.learning_library("remove", id=self.first["id"], version=self.first["version"])
        self.assertFalse(self.prep()["active"])
        with self.s._transaction() as db:
            if db.execute("SELECT 1 FROM sqlite_master WHERE name='removed_rule_revision'").fetchone():
                self.assertFalse(db.execute("SELECT 1 FROM removed_rule_revision").fetchone())

    def test_restore_two_retirements_and_change_course(self):
        import sqlite3
        self.retire()
        third = self.rule("第三种说明", self.first)
        self.assertEqual(third["version"], "1.0.2")
        self.s.learning_library("remove", id=third["id"], version=third["version"])
        with self.assertRaisesRegex(Problem, "找不到"):
            self.s.learning_library("remove", id=third["id"], version=third["version"])
        backup = self.path.with_name("recovered.sqlite")
        from contextlib import closing
        with closing(sqlite3.connect(self.path)) as src, closing(sqlite3.connect(backup)) as dst:
            src.backup(dst)
        self.s = Service(backup, Classroom(), "after-restore")
        with self.s._transaction() as db:
            retired, = db.execute("SELECT revision FROM removed_rule_revision").fetchall()
            self.assertEqual(retired[0], 2)
            self.assertNotIn("第三种说明", str(list(db.execute("SELECT * FROM learning_methods"))))
        fourth = self.rule("新一道", self.first)
        self.assertEqual(fourth["version"], "1.0.3")
        self.assertEqual(self.s.teaching(self.task)["original"][0]["version"], "1.0.1")
        other = self.s.learning_library("save", course=None, name="信号", enabled=True, options={})["id"]
        self.s.learning_library("bind", course=other, deck_id=2, share=True, enabled=True)
        second = self.s.request(dict(op="capabilities", prepare=dict(deck_id=2, method="concept")), wire=True)
        self.assertNotIn("新一道", str(second))
        self.assertIn("新一道", str(self.prep()))

    def test_deleted_skip_does_not_apply_to_a_different_import(self):
        key = dict(id=self.second["id"], version=self.second["version"])
        exported = self.s.learning_library("export", **key)
        self.s.teaching(self.task, skip=[key["id"]])
        self.retire()
        self.s.learning_library("import", text=exported.replace("写出定义", "导入另一段"))
        self.s.learning_library("assign", course=self.course, enabled=True, **key)
        self.assertIn("导入另一段", str(self.prep()["methods"]))
        self.assertTrue(self.s.teaching(self.task)["changed"])
