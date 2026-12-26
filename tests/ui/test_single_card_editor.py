"""Hand-authored drafts remain local, reversible and tied to the chosen deck."""
import tempfile
import unittest
from pathlib import Path

from ankiforge_ai.agent import workbench
from ankiforge_ai.agent.service import Service
from tests.agent.test_agent_service import Target


class OneCard(unittest.TestCase):
    def make(self, **extra):
        args = dict(source="采样率为 200 Hz，采样间隔为 1/200 秒，即 5 ms。", front="相邻采样点相隔多久？",
                    back="5 ms", deck=1, model=2, lang="zh")
        return workbench.one_card(**(args | extra))

    def test_preview_does_not_commit_and_retry_opens_same_draft(self):
        with tempfile.TemporaryDirectory() as td:
            target = Target()
            s = Service(Path(td)/"one.sqlite", target, "here")
            data = self.make()
            ident = workbench.local_task_id(data)
            a = dict(op="submit", session="here", id=ident, **data)
            view = s.local_batch(a, "workbench")
            again = s.local_batch(a, "workbench")
            self.assertEqual(view["id"], again["id"])
            self.assertEqual(view["state"], "draft")
            self.assertTrue(view["items"][0]["selected"])
            self.assertEqual(view["items"][0]["back"], "5 ms")
            self.assertFalse(target.notes)
            self.assertNotEqual(ident, workbench.local_task_id(self.make(deck=99)))

    def test_uncited_long_passage_is_not_claimed_as_a_quote(self):
        item, = self.make(source="一段普通材料。" * 120)["items"]
        self.assertFalse(item["selected"])
        self.assertEqual(item["evidence"][0]["kind"], "uncertain")

    def test_original_without_material_has_explicit_authorship(self):
        r = self.make(source="")
        self.assertEqual(r["source"], "5 ms")
        self.assertIn("本人", r["items"][0]["evidence"][0]["locator"])
        with self.assertRaises(ValueError):
            self.make(back=" ")
