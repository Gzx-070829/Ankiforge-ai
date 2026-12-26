"""A current wire status is not a renderable or approvable review."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock

from ankiforge_ai.agent.service import Problem, Service
from tests.agent.test_agent_service import Target, submission


class WireStatus(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.target = target = Target()
        target.preview = Mock(wraps=target.preview)
        target.status_faces = Mock(return_value=[dict(ord=0, direction="forward")])
        self.service = Service(Path(tmp.name) / "status.sqlite3", target, "live")
        self.submit = submission()
        self.status = dict(op="status", id=self.submit["id"], session="live")

    def wire(self, **params):
        return self.service.request(dict(self.status, **params), wire=True)

    def test_only_remote_status_elides_faces_and_commit_observes_fresh_duplicates(self):
        approved = self.service.request(self.submit)
        self.target.preview.reset_mock()
        slim = self.wire()
        self.target.preview.assert_not_called()
        self.target.status_faces.assert_called_once()
        self.assertNotIn("snapshot", slim)
        self.assertNotIn("faces", slim["items"][0])
        self.assertEqual(Service.public(slim), Service.public(approved))
        with self.assertRaises(Problem):
            self.service.commit(slim)
        opened = self.wire(op="open")
        self.assertEqual(approved["snapshot"], opened["snapshot"])
        self.assertTrue(opened["items"][0]["faces"])
        self.target.duplicates = {self.submit["items"][0]["front"]}
        self.assertTrue(self.wire()["items"][0]["duplicate"])
        with self.assertRaisesRegex(Problem, "变化"):
            self.service.commit(approved)
        self.assertFalse(self.target.notes)

    def test_stale_signature_and_receipt_observation_do_not_come_from_cache(self):
        first = self.service.request(self.submit)
        self.target.signature = "v2"
        missing = self.wire()
        self.assertNotIn("snapshot", missing)
        self.assertEqual(missing["state"], "unavailable")
        self.assertEqual(Service.public(missing), Service.public(self.service.request(self.status)))
        with self.assertRaises(Problem):
            self.service.commit(first)
        self.target.signature = "v1"
        done, _ = self.service.commit(first)
        self.assertEqual(Service.public(self.wire()), Service.public(done))
        self.target.notes.clear()
        after = self.wire()
        self.assertEqual(after["items"][0]["current"]["state"], "removed")
        self.assertEqual(after["search"], "")
        self.assertEqual(after["counts"]["created"], 1)

    def test_reopened_draft_and_budget_remain_exact_even_with_review_record(self):
        self.submit["preferences"] = {"budget": 1}
        self.submit["items"].append(dict(self.submit["items"][0], id="second", front="缓存丢失如何恢复？"))
        self.service.request(self.submit)
        review = dict(self.status, op="review", version=1)
        comparison = self.service.request(dict(review, action="compare", method="same_session", answers=[
            dict(id="one", independent_answer="重取", image_seen=False, text_access="full")]))
        saved = self.service.request(dict(review, action="record", comparison=comparison["comparison"],
            reports=[dict(id="one", decision="keep", category="correct", reason="同义", evidence="原文第2行")]))
        self.assertEqual(saved["preview_cards"], 2)
        self.assertIn("budget_notice", saved)
        self.assertEqual(Service.public(saved), Service.public(self.wire()))
        self.assertEqual(saved["snapshot"], self.service.request(self.status)["snapshot"])
        self.assertEqual(len(self.target.notes), 0)
