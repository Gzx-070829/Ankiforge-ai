"""02 only. All writes go to synthetic profiles in temporary SQLite files."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from ankiforge_ai.agent.collection import Problem
from ankiforge_ai.agent.service import Service
from scripts.trial import course_questions as night
from tests.agent.test_course_guidance import Classroom


class LocalLesson(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "synthetic.sqlite"
        self.open("test")
        self.meta = dict(course=night.init(self.s, 1), deck=1, model=2)
        self.extra = next(p for p in self.library("state")["packages"] if p["id"] == "forge.formula")
        self.key = dict(id=self.extra["id"], version=self.extra["version"])
        self.a = self.choose("course", "miss", "提醒甲")["after"]
        self.old = night.create(self.s, self.meta)

    def open(self, session):
        self.s = Service(self.path, Classroom(), session)
        self.library = self.s.learning_library

    def choose(self, mode, style="", reminder="", **options):
        return night.choose(self.s, self.meta, night.summary(self.s, self.meta),
                            mode, style, reminder, **options)

    def original(self):
        current = self.s.request(dict(op="open", session=self.s.session, id=self.old["id"]))
        for field in ("version", "origin_rules", "items"):
            self.assertEqual(current[field], self.old[field])
        self.assertFalse(self.s.target.notes)

    def conflict(self, origin):
        self.assertRaises(Problem, night.create, self.s, self.meta)
        rows = night.conflicts(self.s, self.meta)
        self.assertEqual({r["name"] for r in rows}, {"找出零贡献", self.extra["name"]})
        self.assertEqual(len(rows), 2)
        item = next(r for r in rows if r["id"] == self.key["id"])
        self.assertEqual(item["origin"], origin)
        self.assertEqual(item["instructions"], self.extra["instructions"])
        return item

    def test_course_and_global_scopes_undo_restart_and_stale_review(self):
        course = self.meta["course"]
        other = self.library("save", course=None, name="别的课", enabled=True, options={})["id"]
        link = self.library("assign", course=other, enabled=True, **self.key)
        self.library("enable", enabled=True, **self.key)
        global_entry = self.conflict("global")
        self.library("assign", course=course, enabled=True, **self.key)
        self.assertRaises(Problem, night.pause_conflict, self.s, self.meta, global_entry)
        for origin in ("course", "global"):
            checked = self.conflict(origin)
            self.assertRaises(Problem, night.pause_conflict, self.s, self.meta, dict(checked, title="另一个"))
            receipt = night.pause_conflict(self.s, self.meta, checked)
            self.assertEqual(night.conflicts(self.s, self.meta), [])
            self.assertIn("提醒甲", night.create(self.s, self.meta)["items"][0]["front"])
            state = self.library("state")
            self.assertIn(link, state["assignments"])
            self.assertTrue(next(p for p in state["packages"] if p["id"] == self.key["id"])["enabled"])
            night.undo(self.s, self.meta, receipt)
            self.assertRaises(Problem, night.undo, self.s, self.meta, receipt)
            self.conflict(origin)
            if origin == "course":
                self.library("unassign", course=course, id=self.key["id"])
        night.pause_conflict(self.s, self.meta, self.conflict("global"))
        self.open("reopened")
        self.assertIn("提醒甲", night.create(self.s, self.meta)["items"][0]["front"])
        self.original()

    def test_pausing_a_valid_method_does_not_hide_the_actual_incompatibility(self):
        self.library("assign", course=self.meta["course"], enabled=True, **self.key)
        valid = next(r for r in night.conflicts(self.s, self.meta) if r["name"] == "找出零贡献")
        first = night.pause_conflict(self.s, self.meta, valid)
        self.open("return")
        remaining = night.conflicts(self.s, self.meta)
        self.assertEqual([r["id"] for r in remaining], [self.key["id"]])
        self.assertRaises(Problem, night.undo, self.s, self.meta, first)
        night.pause_conflict(self.s, self.meta, remaining[0])
        self.assertTrue(night.summary(self.s, self.meta)["paused"])
        self.assertFalse(night.create(self.s, self.meta)["origin_rules"]["active"])
        self.choose("resume")
        self.assertIn("提醒甲", night.create(self.s, self.meta)["items"][0]["front"])
        self.original()

    def test_replacement_reviews_a_global_rule_independently_of_the_deleted_course(self):
        self.library("enable", enabled=True, **self.key)
        prior = self.conflict("global")
        night.pause_conflict(self.s, self.meta, prior)
        self.library("delete", course=self.meta["course"])
        replacement = night.init(self.s, 1)
        for attempt in range(2):
            receipt = night.recover(self.s, self.meta, night.recovery(self.s, self.meta))
            routed = receipt["meta"]
            self.assertEqual(routed["course"], replacement)
            self.assertFalse(night.previous(self.s, replacement))
            self.assertRaises(Problem, night.create, self.s, routed)
            row, = night.conflicts(self.s, routed)
            self.assertEqual((row["origin"], row["id"], row["course"]), ("global", self.key["id"], replacement))
            self.assertRaises(Problem, night.pause_conflict, self.s, routed, prior)
            if attempt == 0:
                night.undo(self.s, routed, receipt)
        night.pause_conflict(self.s, routed, row)
        self.open("replacement")
        draft = night.create(self.s, night.routed(self.s, self.meta))
        self.assertFalse(draft["origin_rules"]["active"])
        self.assertNotIn("提醒甲", draft["items"][0]["front"])
        self.assertTrue(next(p for p in self.library("state")["packages"] if p["id"] == self.key["id"])["enabled"])
        self.original()

    def test_removed_course_same_name_needs_explicit_current_binding_and_can_undo(self):
        self.library("delete", course=self.meta["course"])
        self.assertEqual(night.repeat(self.s, self.meta)["items"], self.old["items"])
        new = night.init(self.s, 1)
        self.assertNotEqual(new, self.meta["course"])
        self.assertRaises(Problem, night.create, self.s, self.meta)
        shown = night.recovery(self.s, self.meta)
        self.assertEqual(shown["course"], new)
        self.library("bind", course=new, deck_id=1, enabled=True, share=False)
        self.assertRaises(Problem, night.recover, self.s, self.meta, shown)
        shown = night.recovery(self.s, self.meta)
        self.assertRaises(Problem, night.recover, self.s, self.meta, dict(shown, course="another"))
        receipt = night.recover(self.s, self.meta, shown)
        routed = night.routed(self.s, self.meta)
        self.assertEqual(routed["course"], new)
        active = night.summary(self.s, routed)
        self.assertRaises(Problem, night.undo, self.s, routed, dict(receipt, previous="wrong"))
        night.undo(self.s, routed, receipt)
        self.assertRaises(Problem, night.create, self.s, routed, active)
        self.assertEqual(night.routed(self.s, self.meta)["course"], self.meta["course"])
        self.assertRaises(Problem, night.create, self.s, self.meta)
        night.recover(self.s, self.meta, night.recovery(self.s, self.meta))
        self.assertRaises(Problem, night.undo, self.s, routed, receipt)
        self.assertRaises(Problem, night.create, self.s, night.routed(self.s, self.meta), active)
        self.open("return")
        routed = night.routed(self.s, self.meta)
        self.assertEqual(routed["course"], new)
        self.assertFalse(night.create(self.s, routed)["origin_rules"]["active"])
        self.assertRaises(Problem, night.prepare, self.s, routed, self.old, adopt=False)
        self.assertFalse(self.library("state")["bindings"][0]["share"])
        self.original()

    def test_recover_without_any_bound_course_is_atomic_and_not_name_based(self):
        self.library("delete", course=self.meta["course"])
        other = self.library("save", course=None, name=night.COURSE, enabled=True, options={})
        before = self.library("state")
        shown = night.recovery(self.s, self.meta)
        self.assertFalse(shown["course"])
        with patch("ankiforge_ai.agent.personal.bind", side_effect=Problem("write failed")):
            self.assertRaises(Problem, night.recover, self.s, self.meta, shown)
        self.assertEqual(before, self.library("state"))
        night.recover(self.s, self.meta, shown)
        routed = night.routed(self.s, self.meta)
        self.assertNotIn(routed["course"], [other["id"], self.meta["course"]])
        self.assertIn(other, self.library("state")["profiles"])
        self.assertFalse(night.create(self.s, routed)["origin_rules"]["active"])
        self.original()

    def test_paused_default_stays_paused_until_explicitly_enabled(self):
        self.choose("pause")
        before = night.summary(self.s, self.meta)["rule"]
        a = self.choose("course", "pair", "提醒乙")
        self.assertTrue(a["after"]["paused"])
        night.undo(self.s, self.meta, a)
        self.assertEqual(before, night.summary(self.s, self.meta)["rule"])
        once = self.choose("once", "pair", "提醒乙")
        shown = night.prepare(self.s, self.meta, once, adopt=True)
        saved = night.choose(self.s, self.meta, shown, "course", "pair", "提醒乙")
        self.assertTrue(saved["after"]["paused"])
        self.assertFalse(night.create(self.s, self.meta)["origin_rules"]["active"])
        self.assertTrue(self.choose("course", "pair", "提醒乙", activate=True)["after"]["enabled"])
        self.original()

    def test_expired_trial_replaced_after_approval_and_retry(self):
        self.choose("pause")
        b = self.choose("once", "pair", "提醒乙")
        shown = night.prepare(self.s, self.meta, b, adopt=True)
        self.assertRaises(Problem, night.choose, self.s, self.meta, shown, "course", "pair", "提醒乙", activate=None)
        with patch("ankiforge_ai.agent.personal.time.time", return_value=10**12):
            self.assertRaises(Problem, night.choose, self.s, self.meta, shown, "course", "pair", "提醒乙")
        c = self.choose("once", "miss", "提醒丙")
        self.assertRaises(Problem, night.choose, self.s, self.meta, shown, "course", "pair", "提醒乙")
        self.assertTrue(self.s.local_edits(c)["trial_applied"])
        shown = night.prepare(self.s, self.meta, c, adopt=True)
        before = night.summary(self.s, self.meta)
        with patch("ankiforge_ai.agent.personal.cancel_trial", side_effect=Problem("disk full")):
            self.assertRaises(Problem, night.choose, self.s, self.meta, shown, "course", "miss", "提醒丙", activate=False)
        self.assertEqual(night.summary(self.s, self.meta), before)
        receipt = night.choose(self.s, self.meta, shown, "course", "miss", "提醒丙", activate=False)
        self.assertTrue(receipt["after"]["paused"])
        self.assertFalse(night.create(self.s, self.meta)["origin_rules"]["active"])
        self.choose("resume")
        self.assertIn("提醒丙", night.create(self.s, self.meta)["items"][0]["front"])
        self.original()
        self.assertIn("提醒乙", self.s.request(dict(op="open", session=self.s.session, id=b["id"]))["items"][0]["front"])

    def test_no_default_trial_cancellation_does_not_install_or_replace_a_method(self):
        self.library("unassign", course=self.meta["course"], id=self.a["rule"]["id"])
        trial = self.choose("once", "pair", "提醒乙")
        self.assertFalse(night.summary(self.s, self.meta)["rule"])
        shown = night.prepare(self.s, self.meta, trial, adopt=True)
        self.s.teaching(trial, cancel_trial=True)
        self.assertRaises(Problem, night.choose, self.s, self.meta, shown, "course", "pair", "提醒乙")
        self.assertFalse(night.create(self.s, self.meta)["origin_rules"]["active"])
        self.assertFalse(night.summary(self.s, self.meta)["rule"])
        self.original()

    def test_manual_edit_does_not_become_a_method_or_rewrite_the_trial(self):
        self.choose("pause")
        b = self.choose("once", "pair", "提醒乙")
        shown = night.prepare(self.s, self.meta, b, adopt=True)
        def revise(view, text):
            return self.s.request(dict(op="revise", id=view["id"], session=self.s.session, version=view["version"],
                                       changes=[dict(id="signal", front=text)]), origin="editor")
        edited = revise(b, "我的手改保留在哪里？")
        self.assertRaises(Problem, night.choose, self.s, self.meta, shown, "course", "pair", "提醒乙")
        self.assertRaises(Problem, night.prepare, self.s, self.meta, edited, adopt=True)
        panel = night.prepare(self.s, self.meta, edited, adopt=False)
        self.assertFalse(panel["source"]["adopt"])
        self.assertNotIn("我的手改", str(panel))
        changed = revise(edited, "我的第二次手改保留在哪里？")
        self.assertRaises(Problem, night.choose, self.s, self.meta, panel, "course", "pair", "提醒丙")
        new = night.prepare(self.s, self.meta, changed, adopt=False)
        receipt = night.choose(self.s, self.meta, new, "course", "pair", "提醒丙", activate=True)
        self.assertTrue(receipt["after"]["enabled"])
        self.assertNotIn("我的第二次手改", str(receipt["after"]))
        self.open("fresh")
        current = self.s.request(dict(op="open", session=self.s.session, id=b["id"]))
        self.assertEqual(current["version"], changed["version"])
        self.assertEqual(current["items"], changed["items"])
        self.assertIn("提醒丙", night.create(self.s, self.meta)["items"][0]["front"])
        self.original()

    def test_unsupported_personal_method_with_same_title_and_extra_line_is_not_interpreted(self):
        self.library("remember", course=self.meta["course"], lifetime="course", method="formula", scope=night.TOPIC,
                     name=night.PROMPTS["pair"][0], instructions=night.PROMPTS["pair"][1] + "\n另一句",
                     exceptions=night.CONDITION, direction="application", topic=night.TOPIC)
        self.assertRaises(Problem, night.summary, self.s, self.meta)
        unsupported = next(row for row in night.conflicts(self.s, self.meta) if not row["supported"])
        self.assertEqual(unsupported["name"], night.PROMPTS["pair"][0])
        night.pause_conflict(self.s, self.meta, unsupported)
        self.assertEqual(night.summary(self.s, self.meta)["rule"], self.a["rule"])
        self.original()

    def test_only_effective_methods_count_with_filters_and_skips(self):
        from ankiforge_ai.agent import personal
        cid = self.meta["course"]
        self.library("assign", course=cid, enabled=True, topic="其他主题", **self.key)
        self.assertEqual(night.summary(self.s, self.meta)["reminder"], "提醒甲")
        self.assertFalse(night.conflicts(self.s, self.meta))
        extra = self.library("remember", course=cid, lifetime="course", method="formula", scope=night.TOPIC,
                            name=night.PROMPTS["pair"][0], instructions=night.PROMPTS["pair"][1],
                            exceptions=night.CONDITION, direction="application", topic=night.TOPIC)
        self.assertEqual(len(night.conflicts(self.s, self.meta)), 2)
        with self.s._guarded() as db:
            personal.skip_next(db, self.s.target.identity, self.s.session, 1, cid, "formula",
                               [[extra["id"], extra["version"]]])
        self.assertFalse(night.conflicts(self.s, self.meta))
        self.assertIn("提醒甲", night.create(self.s, self.meta)["items"][0]["front"])
        self.assertEqual(len(night.conflicts(self.s, self.meta)), 2)
        self.original()

    def test_renamed_deck_rejects_stale_publication_and_exclusion(self):
        self.library("enable", enabled=True, **self.key)
        seen = self.conflict("global")
        with patch.object(self.s.target, "capabilities", return_value=dict(
                deck_id=1, model_id=2, decks=[dict(id=1, name="已改名的牌组")])):
            self.assertRaises(Problem, night.pause_conflict, self.s, self.meta, seen)
            repaired = night.pause_conflict(self.s, self.meta, self.conflict("global"))
            shown = night.summary(self.s, self.meta)
        self.assertRaises(Problem, night.undo, self.s, self.meta, repaired)
        self.assertRaises(Problem, night.choose, self.s, self.meta, shown, "course", "pair", "提醒乙")
        self.assertRaises(Problem, night.create, self.s, self.meta, shown)
        self.original()

    def test_old_instructions_stay_exact_and_new_wording_allows_index_zero(self):
        self.assertEqual(night.unpack("先按输入下标递增列出配对和各项乘积，再给总和。题末自问 / 提醒乙"), ("pair", "提醒乙"))
        self.assertIsNone(night.unpack("先按输入下标递增列出配对和各项乘积，再给总和。额外要求"))
        for seed, t, pairs, total in (
                ("bad274d99f0af098", 0, [(0, 0)], -6),
                ("4083ad86b97cf82a", 1, [(0, 1), (1, 0)], -8),
                ("a7e9c623a704c9ee", 1, [], -12)):
            n, x, h = night.data(seed)
            truth = {(i, j): a*b for i, a in x.items() for j, b in h.items() if i+j == t and a*b}
            self.assertTrue(set(pairs) <= truth.keys())
            self.assertEqual(total, sum(truth.values()))
            for style in ("base", "miss", "pair"):
                row = night.sample(f"night_{style}_{seed}", variant=0 if n != t else None)
                self.assertIn("列出乘积不为零的下标对（x 在前）", row["front"])
                proof = row["back"].splitlines()[1]
                self.assertTrue(proof.startswith(" ".join(rf"\(({i}, {j})\to {v}\)" for (i, j), v in truth.items())))
                if seed == "a7e9c623a704c9ee":
                    self.assertIn(r"\[4-16=-12\]", proof)
