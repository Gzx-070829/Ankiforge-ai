"""The host supplies evidence and judgements. It never supplies approval."""
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
import sqlite3
import unittest
from types import SimpleNamespace

from ankiforge_ai.agent.service import Problem, Service
from tests.agent.test_agent_recovery import _pixel
from tests.agent.test_agent_service import Target, submission


class ReviewFlow(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.file = Path(tmp.name) / "tasks.sqlite3"
        self.target = Target()
        self.s = Service(self.file, self.target, "live")
        self.req = submission()
        self.req["items"][0]["back"] = "无须处理"
        self.base = dict(session="live", id=self.req["id"])
        self.action = dict(self.base, op="review", version=1)
        self.answer = dict(id="one", independent_answer="可以重新获取", text_access="full", image_seen=False)
        self.report = dict(id="one", decision="revise", category="fact",
                           reason="缓存可重新获取，当前答复没有给出恢复办法。",
                           evidence="课堂笔记第 2 行，缓存可以重取。", suggestion="改成可以重取。")
        self.keep = dict(id="one", decision="keep", category="correct",
                         reason="重新获取与重取表达相同。", evidence="第 2 行缓存可以重取。")

    def compare(self, version=1, **answer):
        return self.s.request(dict(self.action, version=version, action="compare",
                                  method="same_session", answers=[dict(self.answer, **answer)]))

    def request_record(self, version=1, report=None, **answer):
        compared = self.compare(version, **answer)
        return dict(self.action, version=version, action="record", comparison=compared["comparison"],
                    reports=[report or self.report])

    def status(self):
        return self.s.request(dict(self.base, op="status"))

    def test_answer_first_then_record_repair_and_recheck(self):
        first = self.s.request(dict(self.req, defer_open=True))
        p = self.s.request(dict(self.action, action="prepare"))
        self.assertNotIn("无须处理", str(p))
        self.assertEqual(p["questions"][0]["front"], "缓存丢失怎么办？")
        self.assertEqual(p["goal"], self.req["goal"])
        self.assertNotIn(self.req["source"], str(p))
        compared = self.compare()
        self.assertEqual(compared["candidates"][0]["back"], "无须处理")
        self.assertEqual(first["snapshot"], self.status()["snapshot"])
        self.assertNotIn(self.answer["independent_answer"], str(Service.public(self.status())))
        record = dict(self.action, action="record", comparison=compared["comparison"], reports=[self.report])
        second = self.s.request(record)
        self.assertEqual(second["version"], 2)
        self.assertEqual(self.s.request(record)["version"], 2)
        self.assertEqual(second["state"], "draft")
        audit = second["items"][0]["review"]["record"]
        self.assertEqual(audit["decision"], "revise")
        self.assertEqual(audit["independent_answer"], self.answer["independent_answer"])
        self.assertEqual(audit["method"], "same_session")
        self.assertTrue(audit["time"])
        self.assertEqual(audit["materials"], [second["items"][0]["evidence"][0]["version"]])
        self.assertEqual(len(audit["binding"]), 64)
        self.assertEqual(second["items"][0]["back"], "无须处理")
        self.assertFalse(self.target.notes)
        with self.assertRaises(Problem):
            self.s.commit(first)
        repaired = self.s.request(dict(self.base, op="revise", version=2, review_fix=True,
                                       changes=[dict(id="one", back="重取")]))
        self.assertEqual(repaired["items"][0]["review"]["state"], "stale")
        self.assertNotIn("record", repaired["items"][0]["review"])
        self.assertNotIn(audit["reason"], str(Service.public(repaired)))
        self.assertIn("复核", str(repaired["items"][0]["review"]["reasons"]))
        reviewed = self.s.request(self.request_record(3, self.keep))
        result = reviewed["items"][0]["review"]
        self.assertEqual(result["state"], "recorded")
        self.assertEqual(result["record"]["decision"], "keep")
        self.assertNotEqual(audit["binding"], result["record"]["binding"])
        self.assertNotIn("复核", reviewed["items"][0]["answer_html"])
        self.assertFalse(self.target.notes)
        done, _ = self.s.commit(reviewed)
        self.assertEqual(done["counts"]["created"], 1)
        self.assertEqual(self.status()["items"][0]["review"], result)
        with self.assertRaises(Problem):
            self.compare(4)
        self.s.clean(done)
        with closing(sqlite3.connect(self.file)) as db:
            self.assertIsNone(db.execute("SELECT body FROM tasks").fetchone()[0])

    def test_text_label_and_selection_are_cosmetic_but_swapping_document_conditions_invalidates(self):
        self.req["items"][0]["back"] = "重取"
        self.s.request(self.req)
        v2 = self.s.request(self.request_record(report=self.keep))
        record = v2["items"][0]["review"]["record"]
        v3 = self.s.request(dict(self.base, op="revise", version=2,
                                 changes=[dict(id="one", locator="查阅用标题", selected=False)]))
        self.assertEqual(v3["items"][0]["review"]["record"], record)
        changed = self.s.request(dict(self.base, op="revise", version=3,
                                      source="需要密码。缓存可以重取。",
                                      changes=[dict(id="one", quote="缓存可以重取。", selected=True)]))
        self.assertNotIn("record", changed["items"][0]["review"])
        self.assertIn("材料", str(changed["items"][0]["review"]["reasons"]))
        self.assertEqual(changed["items"][0]["review"]["invalidated"], record["time"])

    def test_stale_attempt_and_fabricated_approval_never_modify_a_record(self):
        self.s.request(self.req)
        record = self.request_record()
        for bad in (dict(record, approved=True), dict(record, verified=True),
                    dict(record, reports=[dict(self.report, verified=True)]),
                    dict(record, comparison="wrong"), dict(record, version=True),
                    dict(record, reports=[dict(self.report, reason="")]),
                    dict(record, reports=[dict(self.report, suggestion="")]),
                    dict(record, reports=[dict(self.report, decision="keep")]),
                    dict(record, reports=[dict(self.report, id="other")]),
                    dict(record, reports=[self.report, self.report])):
            with self.subTest(fields=tuple(bad)), self.assertRaises(Problem):
                self.s.request(bad)
        self.assertEqual(self.status()["version"], 1)
        self.s.request(dict(self.base, op="revise", version=1, changes=[dict(id="one", extra="人工编辑")]))
        with self.assertRaises(Problem):
            self.s.request(record)
        self.assertEqual(self.status()["items"][0]["extra"], "人工编辑")
        self.assertFalse(self.target.notes)

    def test_missing_original_is_an_explicit_coverage_gap_and_not_a_green_verdict(self):
        self.req["items"][0]["png"] = _pixel(bytes([0, 200, 0]))
        self.s.request(self.req)
        verdict = self.s.request(self.request_record(report=self.keep, text_access="excerpt"))
        record = verdict["items"][0]["review"]["record"]
        self.assertEqual(record["decision"], "uncertain")
        self.assertIn("原图", record["uncovered"])
        self.assertIn("全文", record["uncovered"])
        self.assertEqual(len(record["image_version"]), 64)
        self.assertNotIn(self.req["items"][0]["png"], str(Service.public(verdict)))

    def test_review_fix_is_one_batch_only_and_does_not_lock_human_edits(self):
        self.s.request(self.req)
        self.s.request(self.request_record())
        revise = dict(self.base, op="revise", version=2, review_fix=True, changes=[dict(id="one", back="待修")])
        self.s.request(revise)
        self.s.request(self.request_record(3))
        with self.assertRaisesRegex(Problem, "上限"):
            self.s.request(dict(revise, version=4))
        edited = self.s.request(dict(self.base, op="revise", version=4,
                                     changes=[dict(id="one", back="可以重取")]), origin="editor")
        self.assertEqual(edited["items"][0]["back"], "可以重取")

    def test_no_material_does_not_license_a_factual_repair(self):
        self.req["items"] = [dict(id="one", front="什么颜色？", back="红色", png=_pixel(bytes([200, 0, 0])),
                                  evidence=[dict(kind="image", locator="标记")])]
        self.s.request(self.req)
        v2 = self.s.request(self.request_record(report=dict(self.report, reason="看不到图",
                                        evidence="缺图", suggestion="改成绿色"), text_access="none"))
        self.assertEqual(v2["items"][0]["review"]["record"]["decision"], "uncertain")
        with self.assertRaises(Problem):
            self.s.request(dict(self.base, op="revise", version=2, review_fix=True,
                                changes=[dict(id="one", back="绿色")]))
        self.assertEqual(self.status()["items"][0]["back"], "红色")

    def test_resending_identical_text_preserves_selected_occurrence_and_origin(self):
        from ankiforge_ai.agent.review import matches_source
        source = "甲 10 毫米。\n乙 10 毫米。"
        self.req["items"][0].update(quote="10 毫米。", offset=source.rindex("10"))
        self.s.request(dict(self.req, source=source), origin="workbench")
        before = self.s.request(self.request_record(report=self.keep))
        patch = dict(id="one", quote="10 毫米。", locator="另一标签")
        change = dict(self.base, op="revise", version=2, source=source, changes=[patch])
        after = self.s.request(change)
        self.assertEqual(after["items"][0]["evidence"][0]["line"], 2)
        self.assertTrue(matches_source(after, source))
        self.assertEqual(before["items"][0]["review"], after["items"][0]["review"])
        moved = self.s.request(dict(change, version=3, changes=[dict(patch, offset=2)]))
        self.assertEqual(moved["items"][0]["evidence"][0]["line"], 1)
        self.assertEqual(moved["items"][0]["review"]["state"], "stale")

    def test_record_scope_version_and_changed_goal(self):
        self.req["items"].append(dict(id="two",front="什么用于恢复？",back="备份",quote="备份用于恢复。",locator="第二段"))
        self.s.request(self.req)
        review = self.request_record()
        other = Service(self.file, self.target, "new")
        with self.assertRaises(Problem):
            other.request(dict(review, session="new"))
        v2 = self.s.request(review)
        self.assertEqual(v2["items"][1]["review"]["state"], "unreviewed")
        v3 = self.s.request(dict(self.base, op="revise", version=2, changes=[dict(id="two", back="用备份")]))
        self.assertEqual(v3["items"][0]["review"], v2["items"][0]["review"])
        v4 = self.s.request(dict(self.base, op="revise", version=3, changes=[], goal="改为比较备份与缓存"))
        self.assertNotIn("record", v4["items"][0]["review"])
        self.assertEqual(v4["items"][0]["review"]["state"], "stale")

    def test_cloze_question_does_not_include_hidden_contents(self):
        self.target.plan = SimpleNamespace(kind="cloze", warnings=[])
        self.req["items"][0]["front"] = "缓存可以{{c1::重取::动作}}，备份用于{{c2::恢复}}。"
        self.s.request(self.req)
        prep = self.s.request(dict(self.action, action="prepare"))
        question = prep["questions"][0]["front"]
        self.assertNotIn("重取", question)
        self.assertNotIn("恢复", question)
        self.assertIn("动作", question)
        v2 = self.s.request(dict(self.base, op="revise", version=1, changes=[
            dict(id="one", front="缓存可以{{c1::忽略::动作}}，备份用于{{c2::恢复}}。")]))
        reasons = v2["items"][0]["review"]["reasons"]
        self.assertIn("挖空", reasons[0])
        self.assertNotIn("答案未改", str(reasons))
        v3 = self.s.request(dict(self.base, op="revise", version=2, changes=[], goal="基础应用"))
        reasons = v3["items"][0]["review"]["reasons"]
        self.assertIn("挖空", str(reasons))
        self.assertNotIn("答案未改", str(reasons))

    def test_legacy_workbench_auto_goal_does_not_repeat_the_hidden_answer(self):
        self.target.plan = SimpleNamespace(kind="cloze", warnings=[])
        front = "图中 A 点的高度为 {{c1::六米}}。"
        self.req.pop("source")
        self.req.update(method="visual", goal=front, items=[dict(id="one", front=front,
            back="注意单位", png=_pixel(bytes([255, 0, 0])), evidence=[dict(kind="image", locator="随卡原图")])])
        self.s.request(self.req, origin="workbench")
        prepared = self.s.request(dict(self.action, action="prepare"))
        self.assertNotIn("六米", str(prepared))
        self.assertEqual(self.status()["goal"], front)  # original is unchanged

    def test_material_handoff_is_opt_in_exact_version_per_session_and_expiring(self):
        from ankiforge_ai.agent import review
        image = _pixel(bytes([0, 25, 60]))
        self.req["items"][0]["png"] = image
        first = self.s.request(self.req, origin="workbench")
        prepare = dict(self.action, action="prepare", include_source=True)
        get_picture = dict(self.action, action="image", item_id="one")
        for cmd in (prepare, get_picture):
            with self.assertRaises(Problem):
                self.s.request(cmd)
        self.assertNotIn(image, str(Service.public(first)))
        self.assertNotIn(self.req["source"], str(Service.public(self.status())))
        with self.assertRaises(Problem):
            review.Handoff(first, "live", source="私人草稿", pictures=False)
        grant = review.Handoff(first, "live", source=self.req["source"], pictures=True)
        self.s = Service(self.file, self.target, "live", review_grant=grant)
        self.assertEqual(self.s.request(prepare)["source"], self.req["source"])
        self.assertEqual(self.s.request(get_picture)["image_png"], image)
        self.assertNotIn("source", self.s.request(dict(prepare, include_source=False)))
        self.assertNotIn(self.req["source"], repr(grant))
        prompt = review.handoff_prompt(first, source=True, pictures=True)
        self.assertIn(self.req["id"], prompt)
        self.assertIn("第 1 版", prompt)
        self.assertIn("原文", prompt)
        self.assertIn("图片", prompt)
        self.assertNotIn(self.req["source"], prompt)
        self.assertNotIn(self.req["items"][0]["back"], prompt)
        self.assertNotIn(image, prompt)
        self.assertNotIn("live", prompt)
        self.assertIn("仅按摘录", review.handoff_prompt(first))
        self.assertTrue(grant.matches_reply(dict(id=self.req["id"], version=1), "live"))
        self.assertFalse(grant.matches_reply(dict(id=self.req["id"], version=2), "live"))
        with self.assertRaises(Problem):
            Service(self.file, self.target, "new", review_grant=grant).request(dict(prepare, session="new"))
        second = self.s.request(dict(self.base, op="revise", version=1, changes=[dict(id="one", back="新答")]))
        with self.assertRaises(Problem):
            self.s.request(dict(prepare, version=2))
        grant = review.Handoff(second, "live", source=self.req["source"], pictures=True)
        grant.expires = 0
        with self.assertRaises(Problem):
            Service(self.file, self.target, "live", review_grant=grant).request(dict(get_picture, version=2))
        with closing(sqlite3.connect(self.file)) as db:
            self.assertNotIn("备份用于恢复", db.execute("SELECT body FROM tasks").fetchone()[0])

    def test_do_not_disclose_selected_picture_on_another_task_or_an_unselected_item(self):
        from ankiforge_ai.agent import review
        self.req["items"][0]["png"] = _pixel(bytes([5, 10, 20]))
        self.req["items"].append(dict(self.req["items"][0], id="two", selected=False, front="其他问题"))
        first = self.s.request(self.req)
        grant = review.Handoff(first, "live", pictures=True)
        self.s = Service(self.file, self.target, "live", review_grant=grant)
        self.s.request(dict(self.req, id="another_19"))
        with self.assertRaises(Problem):
            self.s.request(dict(self.action, action="image", item_id="two"))
        with self.assertRaises(Problem):
            self.s.request(dict(self.action, action="image", id="another_19", item_id="one"))
        with self.assertRaises(Problem):
            self.s.request(dict(self.action, action="prepare", include_source=True))
        self.assertEqual(self.s.request(dict(self.action, action="image", item_id="one"))["item_id"], "one")
        grant.revoke()
        with self.assertRaises(Problem):
            self.s.request(dict(self.action, action="image", item_id="one"))
