"""Deck comparisons do not infer mastery or authorize a write."""
from copy import deepcopy
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from ankiforge_ai.agent import incremental
from ankiforge_ai.agent.collection import Problem
from ankiforge_ai.agent.existing import search


class IncrementalTests(unittest.TestCase):
    def setUp(self):
        self.s = SimpleNamespace(target=object(), allowed_deck=1)
        self.item = dict(id="q", front="甲是什么？", back="乙", reverse=False, selected=True)
        self.old = dict(self.item, extra="只属于我的助记")
        self.match = dict(id="q", revision="a" * 64, note_id=23, decision="covered", reason="目标一致。")
        self.task = dict(items=[self.item], kind="basic")

    def attach(self, *rows):
        with patch.object(incremental.existing, "load", return_value=self.old):
            incremental.attach(self.s, None, dict(matches=list(rows)), [self.item])

    def test_same_keyword_does_not_cover_goal(self):
        self.item["front"] = "怎样应用甲？"
        self.attach(self.match)
        self.assertFalse(self.item["selected"])
        self.assertEqual(self.item["match"]["decision"], "pending")
        self.assertNotIn("助记", str(self.item["match"]))

    def test_same_front_different_answer(self):
        for change in (dict(back="丙"), dict(png="picture"), dict(reverse=True), dict(extra="还有补充")):
            with self.subTest(change=change):
                self.assertFalse(incremental.same_question(dict(self.item, **change), self.old))

    def test_exact_skip_is_reconsidered_when_source_changes(self):
        self.attach(self.match)
        self.assertFalse(self.item["selected"])
        self.assertTrue(self.item["match"]["exact"])
        with patch.object(incremental.existing, "_read", side_effect=Problem("changed")):
            incremental.check_match(self.s, self.item)
        self.assertEqual(self.item["match"]["decision"], "pending")
        self.assertTrue(self.item["match"]["stale"])

    def test_desktop_decision_does_not_accept_wire_or_batch_override(self):
        self.attach(dict(self.match, decision="pending"))
        patch_row = dict(id="q", old_card="new")
        req = dict(changes=[patch_row])
        with self.assertRaises(Problem):
            incremental.prepare_revision(self.s, None, self.task, req, local=False)
        with self.assertRaises(Problem):
            incremental.prepare_revision(self.s, None, self.task, dict(changes=[patch_row]*2), local=True)
        incremental.prepare_revision(self.s, None, self.task, req, local=True)
        self.assertEqual(req["changes"], [dict(id="q", selected=True)])
        self.assertEqual(self.item["match"]["decision"], "new")

    def test_modified_candidate_loses_exact_claim(self):
        self.attach(self.match)
        req = dict(changes=[dict(id="q", front="怎样应用甲？")])
        incremental.prepare_revision(self.s, None, self.task, req, local=False)
        self.assertFalse(self.item["match"]["exact"])
        self.assertEqual(self.item["match"]["decision"], "pending")

    def test_new_goal_needs_new_coverage_decision(self):
        self.attach(self.match)
        req = dict(changes=[], goal="这次练习应用条件")
        incremental.prepare_revision(self.s, None, self.task, req, local=False)
        self.assertEqual(self.item["match"]["decision"], "pending")
        self.assertFalse(self.item["selected"])

    def test_bad_match_never_converts_candidate_to_edit(self):
        for raw in (dict(decision="update"), dict(id="missing"), dict(note_id=True),
                    dict(reason=""), dict(revision=None), dict(decision="approve")):
            with self.subTest(raw=raw), self.assertRaises(Problem):
                self.attach(dict(self.match, **raw))
        with self.assertRaises(Problem):
            self.attach(self.match, deepcopy(self.match))
        with self.assertRaises(Problem):
            self.attach(*([self.match] * 11))

    def test_scope_check_precedes_any_collection_access(self):
        for view in ("summary", "detail"):
            with self.assertRaisesRegex(Problem, "允许"):
                search(None, dict(deck_id=2, query="甲", view=view), 1)


if __name__ == "__main__":
    unittest.main()
