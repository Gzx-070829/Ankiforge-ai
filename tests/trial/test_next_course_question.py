"""Persistent local rules over real service transactions, without Qt or a user database."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from ankiforge_ai.agent import personal
from ankiforge_ai.agent.collection import duplicate_key, Problem
from ankiforge_ai.agent.service import Service
from scripts.trial import course_questions as lesson
from tests.agent.test_course_guidance import Classroom


class NextQuestion(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.path = Path(root.name) / "temporary.sqlite"
        self.s = Service(self.path, Classroom(), "first")
        self.meta = dict(course=lesson.init(self.s, 1), deck=1, model=2)
        self.earlier = lesson.create(self.s, self.meta)
        self.saved = lesson.choose(self.s, self.meta, self.live(), "course", "miss", "先检查下标")
        self.default = self.live()
        self.a = lesson.create(self.s, self.meta)

    def live(self):
        return lesson.summary(self.s, self.meta)

    def once(self, seen, hint="先配对"):
        return lesson.choose(self.s, self.meta, seen, "once", "pair", hint,
                             key="night_pair_0000000000000051")

    def test_one_render_one_receipt_and_retry(self):
        before = self.s.recent()
        with patch.object(self.s.target, "preview", side_effect=Problem("render cancelled")):
            self.assertRaises(Problem, self.once, self.default)
        with patch.object(self.s.target, "existing", side_effect=lambda rows: {duplicate_key(r) for r in rows}):
            self.assertRaises(Problem, self.once, self.default)
        with patch.object(self.s.target, "preview", side_effect=self.revoke):
            self.assertRaises(Problem, self.once, self.default)
        self.s.still_current = lambda: True
        self.assertEqual(before, self.s.recent())
        self.assertEqual(self.live(), self.default)
        b = self.once(self.default)
        self.assertEqual(len(before) + 1, len(self.s.recent()))
        self.assertEqual(self.once(self.default)["origin_rules"], b["origin_rules"])
        self.assertRaises(Problem, self.once, self.default, "换一句")
        self.assertEqual(len(before) + 1, len(self.s.recent()))
        self.assertEqual(["once"], [p["scope"] for p in b["origin_rules"]["active"]])
        self.assertNotIn("先检查下标", b["items"][0]["front"])
        self.assertEqual(self.live(), self.default)
        self.assertEqual(lesson.create(self.s, self.meta)["origin_rules"], self.a["origin_rules"])
        self.assertRaises(Problem, self.s.request, {"op": "submit"}, local_trial={}, wire=True)
        status = dict(op="status", session=self.s.session, id=b["id"])
        self.assertNotIn("origin_rules", json.dumps(self.s.public(self.s.request(status, wire=True), status)))
        self.assertIsNone(self.s.allowed_deck)

    def revoke(self, row):
        self.s.still_current = lambda: False
        return Classroom().preview(row)

    def test_no_retroactive_edit_after_rebinding_and_new_session(self):
        cid = self.meta["course"]
        other = self.s.learning_library("save", course=None, name="另一门课", enabled=True,
                                        options=dict(method="formula"))["id"]
        def bind(course, share):
            self.s.learning_library("bind", deck_id=1, course=course, enabled=True, share=share)
        bind(cid, False)
        self.assertRaises(Problem, self.once, self.default)
        self.assertEqual("access", self.s.workspace(headline=True)["next_study"]["status"])
        bind(other, True)
        self.assertRaises(Problem, self.once, self.default)
        fresh = lesson.create(self.s, dict(self.meta, course=other))
        self.assertFalse(fresh["origin_rules"]["active"])
        self.assertNotIn("先检查下标", fresh["items"][0]["front"])
        bind(cid, True)
        self.assertRaises(Problem, self.once, self.default)
        self.assertRaises(Problem, lesson.undo, self.s, self.meta, self.saved)
        self.s = Service(self.path, Classroom(), "returned")
        self.assertEqual(self.default["rule"], self.live()["rule"])
        self.assertIn("先检查下标", lesson.create(self.s, self.meta)["items"][0]["front"])
        for old in (self.earlier, self.a, fresh):
            now = self.s.request(dict(op="open", id=old["id"], session=self.s.session))
            self.assertEqual(now["origin_rules"], old["origin_rules"])
            self.assertEqual(now["items"][0]["front"], old["items"][0]["front"])

    def test_skip_is_not_spent_on_a_failed_request_or_on_another_course(self):
        # This assertion also covers the *assistant* headline. Sharing is no
        # longer implicit in a newly created offline lesson.
        self.s.learning_library("bind", course=self.meta["course"], deck_id=1, enabled=True, share=True)
        self.default = self.live()
        rule = self.default["rule"]
        with self.s._guarded() as db:
            personal.skip_next(db, self.s.target.identity, self.s.session, 1, self.meta["course"],
                               "formula", [[rule["id"], rule["version"]]])
        self.assertRaises(Problem, self.once, self.default)
        shown = self.live()
        self.assertTrue(shown["skipped"] and not shown["enabled"])
        self.assertEqual("skip", self.s.workspace(headline=True)["next_study"]["status"])
        self.assertFalse(lesson.create(self.s, self.meta, shown)["origin_rules"]["active"])
        self.assertTrue(self.live()["enabled"])
        changed = lesson.choose(self.s, self.meta, self.live(), "course", "pair", "再算")
        self.assertRaises(Problem, lesson.undo, self.s, self.meta, self.saved)
        lesson.undo(self.s, self.meta, changed)
        self.assertEqual(self.default["rule"], self.live()["rule"])
