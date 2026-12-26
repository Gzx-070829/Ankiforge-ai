"""Only an explicit, current selection can be handed to an Agent for revision."""
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from ankiforge_ai.agent import feedback
from ankiforge_ai.agent.collection import Problem, digest, fields
from ankiforge_ai.agent.service import Service
from ankiforge_ai.agent.templates import Plan


class Target:
    identity = "library"
    plan = Plan("basic", ("front", "back", "extra", "source"))
    model = {"id": 9, "css": ""}

    def __init__(self):
        self.col = self
        self.db = self
        self.notes = {}
        for nid, did in [(1, 7), (2, 7), (3, 8)]:
            card = SimpleNamespace(id=10+nid, did=did, odid=0, ord=0)
            self.notes[nid] = SimpleNamespace(
                id=nid, guid=str(nid), mid=9, tags=["private-tag"], cards=lambda c=card: [c],
                fields=[f"Q{nid}", f"A{nid}", "手写<br>备注", "出处" if nid == 1 else ""])

    def inspect(self, did, mid):
        assert (did, mid) == (7, 9)
        return "练习", "问答", "layout"

    def scalar(self, _, nid, did):
        return nid in self.notes and self.notes[nid].cards()[0].did == did

    def get_note(self, nid):
        return self.notes[nid]


class Feedback(unittest.TestCase):
    def setUp(self):
        root = TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.target = Target()
        self.allowed = 7
        self.service = Service(Path(root.name) / "feedback.sqlite", self.target, "live", lambda: self.allowed)
        self.ticket = feedback.issue(self.service, [1, 2], "题意不清", "保留笔记")
        self.query = dict(op="project", action="feedback", session="live", id=self.ticket["id"])

    def test_selected_only_with_coverage_and_without_private_metadata(self):
        result = feedback.read(self.service, self.query)
        first, second = result["selected"]
        self.assertEqual(first["extra"], "手写\n备注")
        self.assertEqual(first["evidence"][0]["quote"], "出处")
        self.assertEqual(second["source_state"], "missing")
        self.assertNotIn("private-tag", str(result))
        self.assertNotIn("Q3", str(result))
        with self.assertRaises(Problem):
            feedback.read(self.service, dict(self.query, note_id=3))
        for ids in ([], [3], [1, 1], [False], [1, 3], list(range(1, 12))):
            with self.subTest(ids=ids), self.assertRaises(Problem):
                feedback.issue(self.service, ids, "题意不清")

    def test_scope_expiry_change_and_profile_are_rechecked(self):
        for key, value in (("session", "other"), ("id", "unknown_000")):
            with self.assertRaises(Problem):
                feedback.read(self.service, dict(self.query, **{key: value}))
        with patch("ankiforge_ai.agent.feedback.time.time", return_value=self.ticket["expires_at"] + 1):
            with self.assertRaises(Problem):
                feedback.read(self.service, self.query)
        self.allowed = None
        with self.assertRaises(Problem):
            feedback.read(self.service, self.query)
        self.allowed = 7
        self.service.feedback_epoch = 2
        with self.assertRaises(Problem):
            feedback.read(self.service, self.query)
        self.service.feedback_epoch = 0
        self.target.identity = "other"
        with self.assertRaises(Problem):
            feedback.read(self.service, self.query)
        self.target.identity = "library"
        self.target.notes[1].fields[2] = "写入后改过"
        with self.assertRaises(Problem):
            feedback.read(self.service, self.query)

    def test_generated_study_note_preserves_a_single_handwritten_mnemonic(self):
        self.target.plan = Plan("basic", ("front", "back", "extra", "source"), study=True)
        item = dict(note_id=1, schema=3, front="提问", back="原答案", extra="旧备注",
                    evidence=[dict(kind="quote", locator="原创", quote="原文")])
        note = self.target.notes[1]
        note.fields = list(fields(item, plan=self.target.plan))
        item["receipt"] = dict(model_id=9, guid=note.guid, layout=["basic", *self.target.plan.roles],
                               fields=digest(note.fields))
        with self.service._transaction() as db:
            self.service._store(db, dict(id="previous", collection="library", items=[item]))
        note.fields[2] = '<div class="af-extra">用户的<br>助记</div>'
        grant = feedback.issue(self.service, [1], "条件遗漏")
        view = feedback.read(self.service, dict(self.query, id=grant["id"]))
        self.assertEqual(view["selected"][0]["extra"], "用户的\n助记")
        self.assertEqual(view["selected"][0]["evidence"][0]["quote"], "原文")
        note.fields[2] = '<div class="af-extra"><img src="hidden"></div>'
        with self.assertRaises(Problem):
            feedback.issue(self.service, [1], "条件遗漏")
        note.fields[2] = "可以保留"
        note.fields[3] = "其他来源"
        with self.assertRaises(Problem):
            feedback.issue(self.service, [1], "条件遗漏")

    def test_only_minimal_in_place_subset_and_transactional_replay(self):
        first = feedback.read(self.service, self.query)["selected"][0]
        row = dict(id="one", note_id=1, revision=first["revision"], front="更清楚的题目")
        request = dict(op="submit", id="feedback_draft", session="live", deck_id=7, model_id=9,
                       feedback=self.ticket["id"], items=[row])
        changes = (dict(deck_id=8), dict(model_id=10), dict(source="other"), dict(items=[]),
                   dict(items=[row, row]), dict(items=[dict(id="new", front="?", back="!")]))
        for change in changes:
            with self.assertRaises(Problem), self.service._transaction() as db:
                feedback.validate(self.service, db, dict(request, **change))
        for change in (dict(note_id=3), dict(revision="old"), dict(reverse=True), dict(evidence=[])):
            with self.assertRaises(Problem), self.service._transaction() as db:
                feedback.validate(self.service, db, dict(request, items=[dict(row, **change)]))
        with self.assertRaises(RuntimeError), self.service._transaction() as db:
            feedback.validate(self.service, db, request)
            raise RuntimeError("abort submit")
        with self.service._transaction() as db:
            summary = feedback.validate(self.service, db, request)
            self.assertEqual(summary, dict(reason="题意不清", note="保留笔记", count=1))
        with self.assertRaises(Problem), self.service._transaction() as db:
            feedback.validate(self.service, db, request)
        feedback.validate_revision(dict(changes=[dict(id="one", selected=False)]))
        with self.assertRaises(Problem):
            feedback.validate_revision(dict(changes=[dict(id="one", image="raw")]))
