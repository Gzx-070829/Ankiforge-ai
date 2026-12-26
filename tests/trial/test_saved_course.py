"""A local lesson may remember an explicit choice without becoming a shared course."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from ankiforge_ai.agent.collection import Problem
from ankiforge_ai.agent.service import Service
from scripts.trial import course_questions as n
from tests.agent.test_course_guidance import Classroom


class LocalCourse(TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.db = Path(folder.name) / "journal.sqlite"
        self.restart("one")
        self.meta = dict(course=n.init(self.s, 1), deck=1, model=2)

    def restart(self, session):
        self.s = Service(self.db, Classroom(), session)

    def apply(self, action, style="", note="", *, shown=None, **kwargs):
        return n.choose(self.s, self.meta, shown or n.summary(self.s, self.meta), action, style, note, **kwargs)

    def trial(self):
        return self.apply("once", "pair", "提醒乙")

    def first(self):
        return self.apply("course", "miss", "提醒甲")

    def rule(self):
        return n.previous(self.s, self.meta["course"])

    def test_turning_off_sharing_only_redacts_the_assistant(self):
        self.first()
        cid = self.meta["course"]
        self.s.learning_library("bind", course=cid, deck_id=1, enabled=True, share=False)
        try:
            draft = n.create(self.s, self.meta)
        except Problem as e:
            self.fail(f"local question blocked by the share switch: {e}")
        self.assertIn("提醒甲", draft["items"][0]["front"])
        prep = dict(op="capabilities", prepare=dict(deck_id=1, method="formula", direction="application", topic="离散卷积"))
        data = self.s.public(self.s.request(prep, wire=True), prep)["guidance"]
        self.assertFalse(data["course_applied"])
        self.assertFalse(data["methods"])
        self.assertNotIn("提醒甲", str(data))
        self.assertRaises(Problem, self.s.request, dict(op="submit"), wire=True, local_course=cid)
        self.assertRaises(Problem, self.s.request, dict(op="capabilities", prepare=dict(local_course=cid)), wire=True)
        self.assertFalse(self.s.learning_library("state")["bindings"][0]["share"])

    def test_promotion_uses_one_lineage_and_never_repairs_a_draft(self):
        self.first()
        a = self.rule()
        old = n.create(self.s, self.meta)
        b = self.trial()
        self.assertEqual(a, self.rule())
        self.assertFalse(self.s.learning_library("state")["bindings"][0]["share"])
        panel = n.prepare(self.s, self.meta, b, adopt=True)
        self.assertEqual(("pair","提醒乙"), (panel["source"]["style"], panel["source"]["reminder"]))
        receipt = self.apply("course", "pair", "提醒乙", shown=panel)
        self.assertEqual(a["id"], self.rule()["id"])
        self.assertNotEqual(a["version"], self.rule()["version"])
        self.assertFalse(self.s.local_edits(b).get("trial_applied"))
        self.assertRaises(Problem, self.apply, "course", "pair", "提醒乙", shown=panel)
        self.assertIn("提醒乙", n.create(self.s, self.meta)["items"][0]["front"])
        n.undo(self.s, self.meta, receipt)
        self.assertEqual(a, self.rule())
        self.assertFalse(self.s.local_edits(b).get("trial_applied"))
        self.apply("course", "pair", "提醒丙")
        self.assertNotEqual(receipt["after"]["rule"]["version"], self.rule()["version"])
        self.restart("two")
        self.assertIn("提醒丙", n.create(self.s, self.meta)["items"][0]["front"])
        for original in (old,b):
            current = self.s.request(dict(op="open", session=self.s.session, id=original["id"]))
            for k in ("version", "origin_rules", "items"):
                self.assertEqual(original[k], current[k], k)

    def test_expiry_concurrent_change_and_failed_save_are_not_adoptions(self):
        self.first()
        self.apply("pause")
        b = self.trial()
        a = self.rule()
        self.assertFalse(a["enabled"])
        panel = n.prepare(self.s, self.meta, b, adopt=True)
        def promote():
            return self.apply("course", "pair", "提醒乙", shown=panel)
        with patch("ankiforge_ai.agent.personal.time.time", return_value=10**12):
            self.assertRaises(Problem, promote)
        with patch("ankiforge_ai.agent.personal.cancel_trial", side_effect=Problem("journal unavailable")):
            self.assertRaises(Problem, promote)
        self.assertTrue(self.s.local_edits(b)["trial_applied"])
        self.assertEqual(a, self.rule())
        self.apply("resume")
        self.assertRaises(Problem, promote)
        self.assertEqual("提醒甲", self.rule()["reminder"])
        self.assertRaises(Problem, n.prepare, self.s, self.meta, dict(b, version=b["version"] + 1), adopt=True)
        other = self.s.learning_library("save", course=None, name="另一门课", enabled=True, options=dict(method="formula"))
        self.s.learning_library("bind", course=other["id"], deck_id=1, enabled=True, share=False)
        self.assertRaises(Problem, promote)
        self.assertRaises(Problem, n.prepare, self.s, self.meta, b, adopt=True)

    def test_an_unsupported_generic_edit_cannot_append_an_unusable_method(self):
        self.first()
        b = self.trial()
        data = self.s.teaching(b, item="signal", adopt=True)
        r = data["tried"]
        choice = dict(lifetime="course", course=self.meta["course"], instructions="另一个自定义方法",
                      **{k:r[k] for k in ("scope","direction","topic","exceptions")})
        with self.assertRaises(Problem):
            self.s.teaching(b, item="signal", adopt=True, save=choice)
        self.assertIn("提醒甲", n.create(self.s, self.meta)["items"][0]["front"])
        self.assertTrue(self.s.local_edits(b)["trial_applied"])

    def test_only_the_reviewed_link_can_be_paused_for_repair(self):
        self.first()
        cid = self.meta["course"]
        def add(message):
            return self.s.learning_library("remember",course=cid, lifetime="course", method="formula",
                         scope="离散卷积", name="离散卷积 · 应用", instructions=message,
                         exceptions="只在离散线性卷积中使用。", direction="application", topic="离散卷积")
        extra = add("提醒乙")
        self.assertRaises(Problem, n.create, self.s, self.meta)
        def entry(key):
            return next(row for row in n.conflicts(self.s, self.meta) if row["id"] == key)
        shown = entry(extra["id"])
        other = add("同名但内容不同")
        self.assertRaises(Problem, n.pause_conflict, self.s, self.meta, shown)
        self.assertEqual(3, len(n.conflicts(self.s, self.meta)))
        self.assertRaises(Problem, n.pause_conflict, self.s, self.meta, dict(entry(extra["id"]), instructions="篡改"))
        first = n.pause_conflict(self.s, self.meta, entry(extra["id"]))
        self.assertEqual({other["id"], self.rule()["id"]}, {x["id"] for x in n.conflicts(self.s, self.meta)})
        second = n.pause_conflict(self.s, self.meta, entry(other["id"]))
        self.assertIn("提醒甲", n.create(self.s, self.meta)["items"][0]["front"])
        self.assertRaises(Problem, n.undo, self.s, self.meta, first)
        n.undo(self.s, self.meta, second)
        self.assertRaises(Problem, n.create, self.s, self.meta)
        self.assertIn(other["id"], {x["id"] for x in n.conflicts(self.s, self.meta)})
        self.assertEqual(3, len([x for x in self.s.learning_library("state")["packages"] if x.get("personal")]))

    def test_paused_adoption_can_save_without_turning_it_on(self):
        self.first()
        self.apply("pause")
        b = self.trial()
        panel = n.prepare(self.s, self.meta, b, adopt=True)
        self.apply("course", "pair", "提醒乙", shown=panel, activate=False)
        self.restart("again")
        self.assertFalse(self.rule()["enabled"])
        self.assertFalse(n.create(self.s, self.meta)["origin_rules"]["active"])
        self.apply("resume")
        self.assertIn("提醒乙", n.create(self.s, self.meta)["items"][0]["front"])
