"""A user's marked rows are the only writable scope for a batch request."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from ankiforge_ai.agent.service import Service, Problem
from tests.agent.test_agent_service import Target, submission


def report(key, **kwargs):
    return dict(dict(id=key, decision="keep", category="correct", text_access="full",
                     image_seen=False, reason="目标与出处一致，未发现条件遗漏。"), **kwargs)


class Interactive(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.s = Service(Path(tmp.name) / "desk.db", Target(), "live")
        self.req = submission()
        self.req["items"].append(dict(id="two", front="哪种副本用于恢复？", back="备份",
                                      quote="备份用于恢复。", locator="讲义", extra="手写助记"))
        self.req["items"][0]["extra"] = "不要动我的解释"
        self.key = self.req["id"]

    def call(self, op="status", **kw):
        return self.s.request(dict(op=op, session="live", id=self.key, **kw), wire=True)

    def test_expired_scope_can_be_replaced_from_open_preview_but_old_instruction_cannot_read_it(self):
        initial = self.s.request(self.req)
        sent = self.s.issue_batch(initial, ["two"], "condition", "补充必要条件")
        with patch("time.time", return_value=2500000000):
            replacement = self.s.issue_batch(sent, ["one"], "shorten", "缩短回答")
        self.assertGreater(replacement["version"], sent["version"])
        # An accidentally pasted older prompt cannot fetch the later request.
        for options in ({}, {"version": sent["version"]}, {"version": True},
                        {"version": str(replacement["version"])}):
            with self.subTest(options=options), self.assertRaises(Problem):
                self.call("project", action="selection", **options)
        current = self.call("project", action="selection", version=replacement["version"])
        self.assertEqual([r["id"] for r in current["selected"]], ["one"])
        self.assertEqual(replacement["waiting_edit"]["positions"], [1])
        with self.assertRaises(Problem):
            self.s.commit(sent)
        self.assertEqual(initial["items"], replacement["items"])

    def test_selection_single_use_minimal_changes_and_human_override(self):
        task = self.s.request(self.req)
        shown = self.s.issue_batch(task, ["one"], "shorten", "精简表述")
        self.assertEqual(shown["waiting_edit"]["count"], 1)
        self.assertNotIn("_batch_request", str(shown))
        with self.assertRaises(Problem):
            self.s.commit(task)
        handoff = self.call("project", action="selection", version=shown["version"])
        with self.assertRaises(Problem):
            self.call("review", action="quick", version=shown["version"], checks=[report("two")])
        self.assertEqual([x["id"] for x in handoff["selected"]], ["one"])
        self.assertNotIn("手写助记", str(handoff))
        self.assertNotIn(handoff["selection"], str(Service.public(shown)))
        request = dict(version=shown["version"], selection=handoff["selection"])
        for patch_row in (dict(id="two", back="错"), dict(id="one", extra="错"),
                          dict(id="one", selected=False), dict(id="one", evidence=[])):
            with self.subTest(patch_row=patch_row), self.assertRaises(Problem):
                self.call("revise", **request, changes=[patch_row])
        changes = [dict(id="one", back="可重取。")]
        with self.assertRaises(Problem):
            self.call("revise", version=shown["version"], changes=changes)
        updated = self.call("revise", **request, changes=changes)
        self.assertNotIn("waiting_edit", updated)
        self.assertEqual(updated["items"][1], task["items"][1])
        self.assertEqual(updated["items"][0]["extra"], task["items"][0]["extra"])
        with self.assertRaises(Problem):
            self.call("revise", version=updated["version"], selection=request["selection"], changes=changes)
        latest = self.s.issue_batch(updated, ["two"], "condition", "核对条件")
        result = self.s.request(dict(op="revise", session="live", id=self.key, version=latest["version"],
                                     changes=[dict(id="one", back="我自己编辑。")]), origin="editor")
        self.assertNotIn("waiting_edit", result)
        with self.assertRaises(Problem):
            self.call("project", action="selection", version=latest["version"])

    def test_withdraw_a_request_locally_and_reject_late_model_patch(self):
        original = self.s.request(self.req)
        pending = self.s.issue_batch(original, ["one", "two"], "shorten", "保留单位")
        reply = self.call("project", action="selection", version=pending["version"])
        with self.assertRaises(Problem):
            self.call("project", action="withdraw", version=pending["version"])
        with self.assertRaises(Problem):
            self.s.withdraw_batch(original)
        after = self.s.withdraw_batch(pending)
        self.assertEqual(after["state"], "draft")
        self.assertNotIn("waiting_edit", after)
        self.assertEqual(after["items"], original["items"])
        self.assertGreater(after["version"], pending["version"])
        with self.assertRaises(Problem):
            self.s.commit(pending)
        for v in (reply["version"], after["version"]):
            with self.assertRaises(Problem):
                self.call("revise", version=v, selection=reply["selection"],
                          changes=[dict(id="two", back="迟到的修改")])
        self.assertEqual(self.call()["items"][1]["extra"], "手写助记")

    def test_expiry_and_reconnect_invalidate_only_the_request(self):
        issued = self.s.issue_batch(self.s.request(self.req), ["one", "two"], "beginner", "降低负担")
        result = self.call("project", action="selection", version=issued["version"])
        with patch("time.time", return_value=2500000000):
            with self.assertRaises(Problem):
                self.call("project", action="selection", version=issued["version"])
            with self.assertRaises(Problem):
                self.call("revise", selection=result["selection"], version=issued["version"],
                          changes=[dict(id="one", back="错")])
        new = Service(self.s.path, self.s.target, "new")
        with self.assertRaises(Problem):
            new.request(dict(op="project", action="selection", id=self.key, session="new", version=issued["version"]))
        self.assertNotIn("waiting_edit", new.request(dict(op="open", id=self.key, session="new")))

    def test_checked_and_unchecked_are_distinct_partial_record_and_invalidation(self):
        first = self.s.request(self.req)
        self.assertNotIn("check", first["items"][0])
        req = dict(action="quick", version=1, checks=[report("one"), report("two", text_access="none")])
        checked = self.call("review", **req)
        self.assertEqual(checked["version"], self.call("review", **req)["version"])
        x, y = checked["items"]
        self.assertEqual(x["check"]["method"], "same_session")
        self.assertEqual(x["review"]["state"], "unreviewed")
        self.assertEqual(y["check"]["decision"], "uncertain")
        self.assertTrue(y["check"]["uncovered"])
        changed = self.call("revise", version=checked["version"], changes=[
            dict(id="one", selected=False), dict(id="two", back="经过核对的备份。")])
        self.assertEqual(changed["items"][0]["check"], x["check"])
        self.assertNotIn("check", changed["items"][1])
        self.assertEqual(changed["items"][1]["review"]["state"], "stale")
        with self.assertRaises(Problem):
            self.call("review", version=changed["version"], action="quick",
                      checks=[report("two", image_seen=True)])

    def test_automatic_repair_is_once_and_only_for_a_substantive_issue(self):
        fix = report("two", decision="revise", category="condition", reason="遗漏恢复对象")
        simple = report("one", decision="optional", category="optional", reason="可换成主动句")
        first = self.s.request(dict(self.req, checks=[fix, simple]))
        with self.assertRaises(Problem):
            self.call("revise", version=first["version"], review_fix=True,
                      changes=[dict(id="one", back="重取即可")])
        next_view = self.call("revise", version=first["version"], review_fix=True,
                              changes=[dict(id="two", back="备份，用于恢复数据。")])
        checked = self.call("review", version=next_view["version"], action="quick", checks=[fix])
        with self.assertRaises(Problem):
            self.call("revise", version=checked["version"], review_fix=True, changes=[dict(id="two", back="备份")])

    def test_compact_projection_keeps_problems_receipts_and_never_authorizes(self):
        posted = self.s.request(dict(self.req, compact=True))
        self.assertEqual(self.s.request(self.req)["snapshot"], posted["snapshot"])
        req = dict(compact=True, only=["one"])
        full = self.call(**req)
        compact = self.s.public(full, req)
        self.assertEqual(compact["preview_cards"], 2)
        self.assertEqual([i["id"] for i in compact["items"]], ["one"])
        self.assertNotIn("front", compact["items"][0])
        self.assertEqual(compact["problems"], full["problems"])
        self.assertNotIn("snapshot", compact)
        self.assertLess(len(json.dumps(compact)), len(json.dumps(self.s.public(full))))
        with self.assertRaises(Problem):
            self.s.commit(compact)
        written, _ = self.s.commit(posted)
        self.assertEqual(self.s.public(written, req)["items"][0]["card_ids"], [201])
        with self.assertRaises(Problem):
            self.call(only=["not_a_card"])
        with self.assertRaises(Problem):
            self.call(compact=1)

    def test_check_discloses_partial_access_and_reattaches_only_to_current_content(self):
        first = self.s.request(dict(self.req, checks=[report("one", text_access="excerpt")]))
        from ankiforge_ai.ui.review_summary import _light
        self.assertIn("摘录", _light(first["items"][0]["check"]))
        result = self.call("revise", version=1, changes=[dict(id="one", back="可重新取得")])
        again = self.call("review", action="quick", version=result["version"], checks=[report("one")])
        self.assertIn("check", again["items"][0])
        self.assertNotEqual("stale", again["items"][0]["review"]["state"])
        self.assertTrue(again["items"][0]["review"]["changes"])
        self.assertEqual(again["items"][0]["review"]["reasons"], [])
