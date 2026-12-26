"""Checked continuations in disposable SQLite workspaces. No GUI or clipboard."""
import asyncio
import importlib.util
import sqlite3
import time
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from ankiforge_ai.agent import home_preview
from ankiforge_ai.agent.collection import Target
from ankiforge_ai.agent.service import Problem, Service
from skills.ankiforge.scripts import forge
from tests.agent import test_course_resume_permissions as baseline
from tests.agent.test_agent_service import submission


class Continuation(unittest.TestCase):
    def setUp(self):
        self.x = baseline.Continue()
        self.addCleanup(self.x.doCleanups)
        self.x.setUp()

    def prepare(self):
        self.args = self.x.checked_target()
        return dict(submission(), id="reply_rc1", session=self.x.s.session,
                    use=self.x.prepare(**self.args)["use"])

    def rejected(self, req):
        before = self.x.s.recent()
        notes = self.x.room.notes.copy()
        with self.assertRaises(Problem):
            self.x.prepare(**self.args)
        with self.assertRaisesRegex(Problem, "核对|接续|授权"):
            self.x.s.request(req, wire=True)
        self.assertEqual(self.x.s.recent(), before)
        self.assertEqual(self.x.room.notes, notes)

    def test_switch_and_return_require_new_check(self):
        old = self.prepare()
        self.x.room.selected = 2
        self.assertEqual(self.x.next()["status"], "deck")
        self.rejected(old)
        self.x.room.selected = 1
        self.rejected(old)
        self.assertNotEqual(old["use"], self.prepare()["use"])

    def test_filtered_deck_does_not_authorize_the_fallback_ordinary_deck(self):
        x = self.x
        old = self.prepare()
        # capabilities still offers its normal fallback deck for ordinary work.
        decks = SimpleNamespace(current=lambda: {"id": 9}, get=lambda did: {"dyn": did == 9},
                                all_names_and_ids=lambda: [SimpleNamespace(id=1, name=x.room.name),
                                                           SimpleNamespace(id=9, name="筛选")])
        target = Target.__new__(Target)
        target.col = SimpleNamespace(decks=decks)
        x.room.active_deck_id = target.active_deck_id
        x.room.deck_choices = target.deck_choices
        x.room.capabilities = target.deck_choices
        self.assertEqual(x.prepare()["deck_id"], 1)
        self.rejected(old)
        self.assertEqual(x.next()["status"], "deck")

    def test_rename(self):
        old = self.prepare()
        self.x.room.name = "改名后的甲牌组"
        self.rejected(old)
        self.x.room.name = "甲牌组"
        self.rejected(old)
        self.assertNotEqual(old["use"], self.prepare()["use"])

    def test_newer_draft_cleanup_cannot_resurrect_reply(self):
        old = self.prepare()
        other = self.x.s.request(dict(submission(), id="different_01"))
        self.rejected(old)
        self.x.s.clean(self.x.s.cancel(other))
        self.rejected(old)
        self.assertNotEqual(old["use"], self.prepare()["use"])

    def test_unfinished_again(self):
        old = self.prepare()
        self.x.checkpoint(0)
        self.rejected(old)
        self.x.checkpoint(1)
        self.rejected(old)

    def test_revoke_switch_course_method_change_and_restart(self):
        x = self.x
        old = self.prepare()
        x.bind(x.a, share=False)
        self.rejected(old)
        self.assertFalse(x.prepare(deck_id=1)["methods"])
        x.bind(x.a)
        self.rejected(old)
        old = self.prepare()
        x.bind(x.b)
        self.rejected(old)
        x.bind(x.a)
        old = self.prepare()
        x.s.learning_library("remember", course=x.a, lifetime="course", method="concept", name="新版",
                             instructions="保留条件", scope="概念", exceptions="无")
        self.rejected(old)
        old = self.prepare()
        x.s = Service(x.path, x.room, "reconnected")
        self.rejected(dict(old, session=x.s.session))
        self.assertFalse(x.room.notes)

    def test_done_is_fresh_after_write_and_reopen(self):
        x = self.x
        old = self.prepare()
        done = x.s.commit(x.task)[0]
        self.assertEqual(done["state"], "done")
        self.rejected(old)
        data = x.s.workspace(headline=True)
        pair = (False, x.task["id"])
        self.assertFalse(data["opening"])
        self.assertEqual(data["next_study"]["pair"], pair)
        self.assertEqual(data["priority_pair"], pair)
        self.assertFalse(home_preview.completed(data["resume"][pair]))
        self.assertTrue(home_preview.can_continue(data["resume"][pair]))
        written = self.prepare()
        self.assertNotEqual(written["use"], old["use"])
        x.s = Service(x.path, x.room, "reopened")
        self.rejected(dict(written, session=x.s.session))
        fresh = self.prepare()
        self.assertEqual(x.s.request(fresh, wire=True)["state"], "draft")
        self.assertEqual(x.s.request(dict(op="status", session=x.s.session, id=done["id"]))["state"], "done")
        self.assertEqual(len(x.room.notes), 1)
        self.assertIsNone(x.s.allowed_deck)

    def test_done_without_rule_still_requires_the_exact_shared_course(self):
        x = self.x
        x.s.commit(x.task)
        rule = x.prepare(deck_id=1)["active"][0]
        x.s.learning_library("unassign", course=x.a, id=rule["id"])
        target = x.next()
        self.assertEqual(target["status"], "ordinary")
        self.args = dict(deck_id=1, course_check=target["course_check"])
        checked = x.prepare(**self.args)
        self.assertFalse(checked["active"])
        req = dict(submission(), use=checked["use"])
        x.bind(x.a, share=False)
        self.assertNotIn("course_check", x.next())
        self.rejected(req)
        x.bind(x.b)
        self.assertNotIn("course_check", x.next())
        self.rejected(req)

    def test_home_distinguishes_receipt_from_original_after_native_undo(self):
        x = self.x
        x.s.commit(x.task)
        with x.s._transaction() as db:
            db.execute("UPDATE tasks SET body=json_set(body,'$.items[0].receipt.guid','first') WHERE id=?",
                       (x.task["id"],))
        notes = sqlite3.connect(":memory:")
        self.addCleanup(notes.close)
        notes.execute("create table notes(id integer primary key, guid text)")
        notes.execute("insert into notes values (101,'first')")
        target = Target.__new__(Target)
        target.col = SimpleNamespace(db=SimpleNamespace(all=lambda sql, *a: notes.execute(sql, a).fetchall()))
        x.room.receipt_presence = target.receipt_presence
        self.assertNotIn("receipt_presence", x.s.workspace())
        def home():
            return x.s.workspace(headline=True)["receipt_presence"]
        self.assertEqual(home(), "present")
        notes.execute("delete from notes")
        self.assertEqual(home(), "missing")
        notes.execute("insert into notes values (101,'replacement')")
        self.assertEqual(home(), "missing")
        self.assertEqual(target.receipt_presence([(101, "replacement"), (102, "other")]), "partial")
        # A historical receipt remains terminal. It never grants another write.
        self.assertEqual(x.s.recent()[0][1], "done")
        with self.assertRaises(Problem):
            x.s.commit(x.task)
        self.assertIn("course_check", x.next())
        notes.execute("drop table notes")
        self.assertEqual(home(), "unknown")

    def test_pending_result_then_unfinished_draft_take_precedence_without_touching_either(self):
        x = self.x
        a = x.task["id"]
        pending = x.s.request(dict(submission(), id="pending_001"))
        other = x.s.request(dict(submission(), id="ordinary_001"))
        x.checkpoint(1)
        data = x.s.workspace(headline=True)
        self.assertEqual(data["priority_pair"], (False, other["id"]))
        self.assertNotIn("course_check", data["next_study"])
        with x.s._transaction() as db:
            db.execute("UPDATE tasks SET body=json_set(body,'$.state','uncertain') WHERE id=?", (pending["id"],))
        data = x.s.workspace(headline=True)
        self.assertEqual(data["priority_pair"], (False, pending["id"]))
        self.assertFalse(data["next_study"])
        self.assertFalse(data["opening"])
        self.assertTrue(home_preview.completed(data["resume"][False, a]))
        self.assertEqual(data["resume"][False, other["id"]]["state"], "draft")
        self.assertFalse(x.room.notes)

    def test_checked_prepare_does_not_pick_up_independent_material_or_old_topic(self):
        x = self.x
        prior = x.prepare(deck_id=1, topic="上次私有主题", direction="recognition")
        x.task = x.s.request(dict(submission(), id="prior_private", use=prior["use"], goal="上次私有目标"))
        x.checkpoint(1)
        p = dict(op="project", id="private_plan", session=x.s.session)
        created = x.s.request(dict(p, action="create", source="另一份材料", course=x.a), origin="desktop")
        shared = x.s.request(dict(p, action="share", version=created["version"], discover=True), origin="desktop")
        ordinary = x.s.request(dict(op="capabilities"), wire=True)
        self.assertIn(shared["handoff"]["code"], str(ordinary))
        params = x.checked_target()
        checked = x.s.request(dict(op="capabilities", prepare=dict(params, topic="本次主题")), wire=True)
        self.assertNotIn("handoffs", checked)
        for secret in ("另一份材料", "private_plan", "课2", "上次私有主题", "上次私有目标",
                       "recognition", shared["handoff"]["code"], x.task["id"],
                       x.task["items"][0]["front"], params["course_check"]):
            self.assertNotIn(secret, str(checked))
        req = dict(submission(), use=checked["guidance"]["use"])
        self.assertRaises(Problem, x.s.request, dict(req, use=dict(req["use"], topic="换主题")), wire=True)
        reply = x.s.request(req, wire=True)
        self.assertNotIn("project", reply)
        self.assertIn(shared["handoff"]["code"], str(x.s.request(dict(op="capabilities"), wire=True)))
        self.assertFalse(x.room.notes)

    def test_checked_use_and_exact_receipt_do_not_transfer_to_regular_task(self):
        x = self.x
        req = self.prepare()
        regular = x.prepare(deck_id=1, method="concept")["use"]
        self.assertNotEqual(regular, req["use"])
        self.assertRegex(req["use"]["stamp"], "^[a-f0-9]{64}$")
        x.s.request(dict(req, id="other_01", use=regular), wire=True)
        self.assertFalse(any("continued_from" in r for r in x.s.workspace()["resume"].values()))
        self.rejected(req)
        x.room.selected = 2
        self.assertEqual(x.s.request(dict(req, id="other_02", use=regular), wire=True)["deck_id"], 1)
        self.assertFalse(x.room.notes)

    def test_failed_render_can_retry_but_success_cannot_duplicate(self):
        x = self.x
        req = self.prepare()
        with patch.object(x.room, "preview", side_effect=Problem("预览失败")):
            self.assertRaises(Problem, x.s.request, req, wire=True)
        self.assertEqual(len(x.s.recent()), 1)
        self.assertEqual(self.prepare()["use"], req["use"])
        draft = x.s.request(req, wire=True)
        resume = x.s.workspace()["resume"]
        self.assertEqual(resume[False, draft["id"]]["continued_from"], self.args["course_check"])
        self.assertNotIn(self.args["course_check"], str(Service.public(draft)))
        self.assertRaises(Problem, x.s.request, dict(req, id="extra_001"), wire=True)
        self.assertRaises(Problem, x.s.request, dict(req, goal="换内容"), wire=True)
        x.room.selected = 2
        x.bind(x.a, share=False)
        x.s = Service(x.path, x.room, "again")
        replay = x.s.request(dict(req, session=x.s.session, compact=True, defer_open=True), wire=True)
        self.assertEqual(replay["items"], draft["items"])
        self.assertEqual(len(x.s.recent()), 2)
        self.assertFalse(x.room.notes)

    def test_switch_during_render_rolls_back(self):
        req = self.prepare()
        room = self.x.room
        preview = room.preview

        def changed(item):
            room.selected = 2
            return preview(item)

        with patch.object(room, "preview", side_effect=changed):
            self.assertRaises(Problem, self.x.s.request, req, wire=True)
        self.assertEqual(len(self.x.s.recent()), 1)
        self.assertFalse(room.notes)
        room.selected = 1
        self.rejected(req)

    def test_one_off_expiry_while_rendering_rolls_back(self):
        x = self.x
        x.s.learning_library("remember", course=x.a, lifetime="once", deck_id=1, method="concept",
                             name="附加问法", instructions="再问判断依据", scope="课堂", exceptions="无")
        req = self.prepare()
        preview = x.room.preview
        now = time.time()
        with patch("ankiforge_ai.agent.personal.time.time", return_value=now) as clock:
            def expire(item):
                clock.return_value = now + 601
                return preview(item)

            with patch.object(x.room, "preview", side_effect=expire):
                self.assertRaises(Problem, x.s.request, req, wire=True)
        self.assertEqual(len(x.s.recent()), 1)
        self.assertFalse(x.room.notes)
        self.rejected(req)
        self.assertEqual(x.next()["status"], "once")

    def test_cli_and_mcp_shortcut_reject_legacy_unchecked_use_without_fallback(self):
        req = self.prepare()
        query = dict(op="capabilities", prepare=self.args)
        live = self.x.s.request(query, wire=True)
        with patch.object(forge, "_send", return_value=live):
            self.assertEqual(forge.invoke(None, query)["guidance"]["use"], req["use"])
        for reply in ({"session": "old"}, {"guidance": self.x.prepare(deck_id=1)},
                      {"error": "请求字段不符"}):
            with patch.object(forge, "_send", return_value=reply) as send:
                result = forge.invoke(None, query)
                send.assert_called_once_with(None, query)
                self.assertIn("error", result)
                self.assertNotIn("guidance", result)

    @unittest.skipUnless(importlib.util.find_spec("mcp"), "Use the separate MCP environment")
    def test_mcp_checked_prepare_stale_submit_and_replay(self):
        from ankiforge_ai.agent.transport import Bridge
        from scripts.check_mcp_client import check
        from scripts.check_mcp_env import require_sdk

        require_sdk()
        x = self.x

        def send(req):
            try:
                return Service.public(x.s.request(req, wire=True), req)
            except Problem as exc:
                return {"error": str(exc)}

        link = x.path.parent / "临时连接" / "link.json"
        bridge = Bridge(link, send)
        bridge.start()
        self.addCleanup(bridge.close)
        query = dict(op="capabilities", prepare=x.checked_target())
        result = asyncio.run(check(link, query))
        req = dict(submission(), use=result["guidance"]["use"])
        x.room.selected = 2
        self.assertIn("error", asyncio.run(check(link, req)))
        x.room.selected = 1
        query.update(prepare=x.checked_target())
        req.update(use=asyncio.run(check(link, query))["guidance"]["use"])
        first, again = asyncio.run(check(link, [req, req]))
        self.assertEqual(first["state"], "draft")
        self.assertEqual(first, again)
        self.assertFalse(x.room.notes)
