"""Offline CLI + official MCP stdio journeys, using the real service and a fixture collection."""
import asyncio
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from scripts.check_mcp_env import require_sdk
from unittest.mock import patch

from ankiforge_ai.agent import feedback, review
from ankiforge_ai.agent.service import Problem, Service
from ankiforge_ai.agent.transport import Bridge
from tests.agent.test_agent_service import Target, submission
from tests.agent.test_review_feedback import Target as ExistingNotes
from tests.agent.test_learning_projects import material

SCRIPT = Path(__file__).resolve().parents[2] / "skills/ankiforge/scripts/forge.py"
PICKUP = dict(op="capabilities", pickup=True)


class AgentJourney(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.link = Path(root.name) / "接手" / "link.json"
        self.calls = []
        self.service = Service(Path(root.name) / "fixture.db", Target(), "live")
        self.service.target.capabilities = lambda: dict(deck_id=1, model_id=2)
        self.bridge = Bridge(self.link, self.dispatch)
        self.bridge.start()
        self.addCleanup(self.bridge.close)

    def dispatch(self, req):
        self.calls.append(req)
        try:
            return Service.public(self.service.request(req, wire=True), req)
        except Problem as exc:
            return {"error": str(exc)}

    def cli(self, req):
        proc = subprocess.run([sys.executable, "-B", str(SCRIPT), "--link", str(self.link)],
                              input=json.dumps(req).encode(), capture_output=True, timeout=10)
        result = json.loads(proc.stdout)
        self.assertEqual(proc.returncode, int("error" in result), proc.stderr)
        return result

    def project(self, action, **kw):
        return self.service.request(dict(op="project", id="lesson_021", session="live",
                                         action=action, **kw), origin="desktop")

    def test_code_only_never_appears_in_status_and_old_codes_cannot_reopen(self):
        self.project("create", document=material())
        sent = self.project("share", version=1)["handoff"]
        self.assertEqual(self.project("status")["handoff"], sent)
        self.assertEqual(self.cli(PICKUP)["error"], "handoff_unavailable")
        lookup = dict(PICKUP, code=sent["code"])
        self.assertNotIn("不应披露", str(self.cli(lookup)))
        rpc = dict(op="project", action="status", session="live", id=sent["id"])
        self.assertNotIn("handoff", self.cli(rpc))
        misdirected = dict(rpc, action="selection", handoff_code=sent["code"], version=2)
        self.assertIn("error", self.cli(misdirected))
        self.project("revoke", version=2)
        self.project("share", version=3, discover=True)
        self.assertIn("error", self.cli(lookup))
        self.assertIn("error", self.cli(dict(rpc, handoff_code=sent["code"])))
        with patch("time.time", return_value=3500000000):
            self.assertEqual(self.dispatch(dict(op="capabilities"))["handoffs"], [])
        self.service.session = "again"
        self.assertIn("error", self.cli(PICKUP))

    def test_same_kind_requires_a_choice_and_never_matches_by_title_or_agent_creation(self):
        self.project("create", document=material(), title="只读最新一项")
        a = self.project("share", version=1, discover=True)["handoff"]
        other = dict(op="project", id="second_021", session="live")
        self.service.request(dict(other, action="create", document=material(), title=a["code"]), origin="desktop")
        b = self.service.request(dict(other, action="share", version=1, discover=True), origin="desktop")["handoff"]
        self.dispatch(dict(other, action="create", id="self_issued", source="隐藏材料", title="只读最新一项"))
        self.calls.clear()
        choices = self.cli(dict(PICKUP, kind="project"))
        self.assertEqual(choices["error"], "choose_handoff")
        self.assertEqual({c["code"] for c in choices["choices"]}, {a["code"], b["code"]})
        self.assertEqual(self.calls, [dict(op="capabilities")])
        self.assertNotIn("只读最新一项", str(self.cli(dict(op="capabilities"))))
        self.assertEqual(self.cli(dict(PICKUP, code=a["code"]))["handoff"]["id"], a["id"])
        self.assertIn("error", self.cli(dict(PICKUP, kind="selection", code=a["code"])))
        self.service.target.identity = "another"
        self.assertIn("error", self.cli(dict(PICKUP, code=a["code"])))

    @unittest.skipUnless(importlib.util.find_spec("mcp"), "Use the separate MCP environment")
    def test_sdk_choices_then_one_edit_preserves_other_rows_and_reads_back(self):
        require_sdk()
        from scripts.check_mcp_client import check
        self.project("create", document=material())
        ticket = self.project("share", version=1, discover=True)["handoff"]
        req = submission()
        req["items"][0]["extra"] = "手写助记"
        req["items"].append(dict(id="two", front="另一题", back="备份", quote="备份用于恢复。", locator="讲义"))
        initial = self.service.request(req)
        pending = self.service.issue_batch(initial, ["one"], "trial", "改第一题", discover=True,
                                           issues={"one": dict(reason="能猜对", detail="限定条件")})
        choices, project, edit, invalid = asyncio.run(check(self.link, [
            PICKUP, dict(PICKUP, code=ticket["code"]), dict(PICKUP, kind="selection"),
            dict(op="status", session="live", id=req["id"], wait_seconds=5)]))
        self.assertEqual(choices["error"], "choose_handoff")
        self.assertEqual(set(choices["choices"][0]), {"kind", "expires_at", "code"})
        self.assertEqual(self.calls[:2], [dict(op="capabilities"), dict(op="capabilities", code=ticket["code"])])
        self.assertEqual(len(project["handoff"]["data"]["reading"]), 2)
        self.assertNotIn("不应披露", str(project))
        edit = edit["handoff"]["data"]
        self.assertEqual(edit["selected"][0]["trial_issue"]["reason"], "能猜对")
        self.assertNotIn("另一题", str(edit))
        self.assertEqual(invalid["error"], "invalid_request")
        self.assertEqual([q.get("handoff_code") for q in self.calls],
                         [None, None, ticket["code"], ticket["code"], None, pending["handoff"]["code"]])
        query = dict(id=req["id"], session="live")
        status = self.cli(dict(query, op="status"))
        self.assertNotIn("handoff", status)
        self.assertNotIn("限定条件", str(status))
        changed = self.cli(dict(query, op="revise", version=edit["version"], selection=edit["selection"],
                                changes=[dict(id="one", front="缓存丢失后，能否再次获取？")]))
        self.assertEqual(changed["items"][0]["extra"], "手写助记")
        self.assertNotIn("另一题", str(changed))
        self.assertEqual([r["id"] for r in changed["items"]], ["one"])
        self.assertEqual(changed["total_items"], 2)
        self.assertEqual(self.cli(dict(query, op="status"))["items"][1], status["items"][1])
        self.assertIn("error", self.cli(dict(PICKUP, kind="selection")))
        self.assertFalse(self.service.target.notes)
        # Technical confirmation on the fixture only; no client operation can approve.
        self.service.commit(self.service.request(dict(query, op="status")))
        receipt = self.cli(dict(query, op="status", version=changed["version"], wait_seconds=5))
        self.assertEqual(receipt["state"], "done")
        self.assertNotIn("front", receipt["items"][0])

    def test_review_prepares_without_answers_and_stops_when_revoked(self):
        req = submission()
        req["items"][0]["back"] = "可重新获取，无须通过备份恢复。"
        task = self.service.request(req)
        grant = review.Handoff(task, "live", discover=True)
        self.service._review_grant = grant
        data = self.cli(PICKUP)["handoff"]["data"]
        self.assertEqual(data["phase"], "prepare")
        self.assertNotIn("重新获取", str(data))
        self.assertNotIn("back", data["questions"][0])
        self.assertIn("缓存可以重取", data["questions"][0]["evidence"][0]["quote"])
        self.assertNotIn("include_source", self.calls[-1])
        grant.revoke()
        self.assertIn("error", self.cli(PICKUP))

    def test_feedback_is_deck_scoped_and_revocable_even_after_pickup(self):
        self.service = Service(self.service.path, ExistingNotes(), "live", 7)
        self.service.target.capabilities = lambda: dict(deck_id=7, model_id=9)
        ident = feedback.issue(self.service, [1], "题意不清", discover=True)["id"]
        self.assertEqual(self.cli(PICKUP)["handoff"]["data"]["selected"][0]["front"], "Q1")
        self.service.feedback_epoch = 1
        self.assertIn("error", self.cli(PICKUP))
        self.service.feedback_epoch = 0
        feedback.revoke(self.service, ident)
        self.assertIn("error", self.cli(PICKUP))
        self.assertIn("error", self.cli(dict(op="project", action="feedback", session="live", id=ident)))
