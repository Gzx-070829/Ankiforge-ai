"""Learning projects survive a restart without implying a grant or a write."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from ankiforge_ai.agent.service import Problem, Service
from tests.agent.test_agent_service import Target


def material(title="制陶课", suffix=""):
    return dict(title=title, format="markdown", version="a" * 64, warnings=["第 3 节缺少原图。"], sections=[
        dict(id="s1"+suffix, title="制坯", locator="一节", text="制坯时保持湿润。", selected=True, reason=""),
        dict(id="s2"+suffix, title="修整", locator="二节", text="半干后修整。先修口，再修底。", selected=True, reason=""),
        dict(id="s3"+suffix, title="参考文献", locator="三节", text="不应披露的书名", selected=False, reason="仅供回访")])


class ProjectCase(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "tasks.sqlite"
        self.col = Target()
        self.s = Service(self.path, self.col, "live")
        self.pid = "ceramics_unit_1"

    def local(self, action, **kw):
        return self.s.request(dict(op="project", action=action, id=self.pid, session=self.s.session, **kw),
                              origin="desktop")

    def rpc(self, action, **kw):
        return self.s.request(dict(op="project", action=action, id=self.pid, session=self.s.session, **kw),
                              wire=True)

    def create(self, **kw):
        return self.local("create", **(dict(document=material(), title="第一次课", goal="会选操作时机",
                                            budget=2, method="concept") | kw))


class ProjectLifecycle(ProjectCase):
    def test_course_applies_to_plan_without_disclosing_other_courses_or_silent_updates(self):
        s = self.s
        s.learning_library("save", course="", name="", options=dict(preferences={"level": "beginner"},
                            budget=2, method="language"), enabled=True)
        course = s.learning_library("save", course=None, name="我选择的英语课", enabled=True,
                                    options=dict(preferences=dict(direction="expression"), budget=4))
        s.learning_library("enable", id="forge.language", version="1.3.0", enabled=True)
        p = self.local("create", document=material(), course=course["id"], budget=1)
        self.assertEqual(p["budget"], 1)
        self.assertIn("表达", p["plan"][0]["practice"])
        self.assertEqual(p["preferences"]["level"], "beginner")
        p = self.local("share", version=p["version"])
        status = self.rpc("status")
        self.assertNotIn(course["id"], str(status))
        self.assertEqual(status["methods"][0]["id"], "forge.language")
        self.assertEqual(self.rpc("status", known_versions={"forge.language":"1.3.0"})["methods"], [])
        with self.assertRaises(Problem):
            s.request(dict(op="project", action="create", session=s.session, id="project_foreign",
                           course=course["id"], source="不能猜测档案。"), wire=True)
        q = s.request(dict(op="project", action="create", session=s.session, id="project_bilingual",
                           preferences=dict(direction="recognition"), source="E-mail received."), wire=True)
        self.assertEqual(q["method"], "language")
        self.assertIn("理解", q["plan"][0]["practice"])
        self.assertEqual(q["budget"], 2)

    def test_manual_order_and_reasons_survive_renaming_and_appending(self):
        p = self.create()
        row = dict(id="mine", title="自己选的知识点", section="s2", practice="操作判断", why="常忘")
        p = self.local("plan", plan=[row], version=p["version"])
        p = self.local("change", title="新名", notes="加一个例子", version=p["version"])
        self.assertEqual(p["plan"][0]["why"], "常忘")
        p = self.local("append", document=material("新课","c"), version=p["version"])
        self.assertEqual(p["plan"][0]["id"], "mine")
        self.assertNotIn("s1", [r["section"] for r in p["plan"]])

    def test_direction_prerequisites_and_real_cost_change_the_plan(self):
        learner = self.create(method="language", budget=1, preferences={"direction":"recognition"})
        plans = learner["plan"]
        self.assertEqual(plans[0]["cards"], 1)
        self.assertEqual(plans[1]["role"], "visit")
        self.assertTrue(plans[1]["why"])
        p = self.local("change", version=learner["version"], preferences=dict(
            level="advanced", known="制坯", focus="修整", direction="expression"))
        first, second = p["plan"][:2]
        self.assertEqual(first["role"], "skip")
        self.assertEqual(second["role"], "card")
        self.assertNotEqual(plans[0]["practice"], second["practice"])
        self.assertIn("表达", second["practice"])
        self.assertEqual(second["cards"], 1)
        bad = dict(id="x1", section="s2", title="修整", practice="双向", why="辨认和表达", kind="reverse", cards=2)
        with self.assertRaises(Problem):
            self.local("plan", version=p["version"], plan=[bad])
        p = self.local("plan", version=p["version"], plan=[dict(bad, kind="basic", cards=1, practice="判断")])
        self.assertEqual(p["plan"][0]["practice"], "判断")
        self.assertNotIn("参考文献", str(p["plan"]))
        with self.assertRaises(Problem):
            self.local("plan", version=p["version"], plan=[dict(bad, kind="basic", cards=1, after=["future"])])

    def test_restart_and_explicit_handoff_of_selected_sections(self):
        self.assertTrue(hasattr(self.s, "projects"), "A project must exist before any draft")
        p = self.create()
        self.assertEqual(self.s.recent(), [])
        self.assertEqual([s["title"] for s in p["sections"]], ["制坯", "修整", "参考文献"])
        self.assertNotIn("保持湿润", json.dumps(p, ensure_ascii=False))
        self.s = Service(self.path, self.col, "restarted")
        self.assertEqual(self.s.projects()[0]["title"], "第一次课")
        self.assertEqual(self.local("read", section="s1")["text"], "制坯时保持湿润。")
        with self.assertRaises(Problem):
            self.rpc("status")
        self.local("share", version=p["version"])
        self.assertEqual(self.rpc("read", section="s2")["text"], "半干后修整。先修口，再修底。")
        info = self.rpc("status")
        self.assertEqual(info["goal"], "会选操作时机")
        self.assertEqual(len(info["sections"]), 2)
        self.assertNotIn("参考文献", str(info))
        for action, fields in [("read", dict(section="s3")), ("share", {}), ("clean", {}),
                               ("change", dict(selected=["s1", "s3"])), ("append", dict(file="private.pdf"))]:
            with self.subTest(action=action), self.assertRaises(Problem):
                self.rpc(action, version=info["version"], **fields)
        self.s = Service(self.path, self.col, "new")
        with self.assertRaises(Problem):
            self.rpc("read", section="s1")
        self.col.identity = "other"
        self.assertEqual(self.s.projects(), [])
        with self.assertRaises(Problem):
            self.local("status")

    def test_read_multiple_scoped_sections_in_order_or_nothing(self):
        p = self.create()
        p = self.local("share", version=p["version"])
        read = self.rpc("read", version=p["version"], sections=["s2", "s1"])
        self.assertEqual(read["sections"], [{"section": "s2", "text": "半干后修整。先修口，再修底。"},
                                            {"section": "s1", "text": "制坯时保持湿润。"}])
        for args in (dict(sections=["s1", "s3"]), dict(sections=["s1", "s1"]), dict(sections=[]),
                     dict(section="s1", sections=["s2"]), dict(sections=["s1"], version=1)):
            with self.assertRaises(Problem):
                self.rpc("read", **args)
        self.assertEqual(self.rpc("coverage", version=p["version"])["version"], p["version"])
        with self.assertRaisesRegex(Problem, "变化|刷新|已更新"):
            self.rpc("coverage", version=1)

    def test_suggestion_names_the_section_instead_of_cutting_a_paragraph_in_half(self):
        doc = material()
        doc["sections"][0]["outline"] = [dict(title="制陶的主要内容和练习。" * 9)]
        p = self.create(document=doc)
        self.assertEqual(p["plan"][0]["title"], "制坯")

    def test_new_material_does_not_restart_unrelated_work(self):
        p = self.create()
        p = self.local("share", version=p["version"])
        p = self.rpc("fail", points=[p["plan"][1]["id"]], version=p["version"], error="原图欠清")
        old = p
        p = self.local("pause", version=p["version"])
        with self.assertRaises(Problem):
            self.rpc("retry", version=old["version"])
        p = self.local("resume", version=p["version"])
        self.assertEqual([x["state"] for x in p["plan"][:2]], ["pending","failed"])
        p = self.local("append", document=material("补充","b"), version=p["version"])
        self.assertEqual(len(p["sections"]), 6)
        self.assertEqual(p["plan"][1]["error"], "原图欠清")
        self.assertEqual(p["plan"][0]["id"], old["plan"][0]["id"])
        with self.assertRaises(Problem):
            self.rpc("read", section="s1b")
        new = self.local("retry", version=p["version"])
        self.assertEqual(new["plan"][1]["state"], "pending")
        self.assertEqual(new["plan"][0], p["plan"][0])
        self.local("clean", version=new["version"])
        self.assertEqual(self.s.projects(), [])
        self.assertNotIn("修整".encode(), self.path.read_bytes())
        with self.assertRaises(Problem):
            self.create()

    def test_backup_is_profile_local_and_malformed_changes_do_not_destroy_it(self):
        self.assertTrue(hasattr(self.s, "input_buffer"), "unsent material needs a durable local buffer")
        self.assertEqual(self.s.input_buffer(), {})
        data = dict(source="我的输入", goal="保留条件", title="一课", method="formula", budget=5)
        self.s.input_buffer(data)
        with self.assertRaises(Problem):
            self.s.input_buffer(dict(data, api_key="X"))
        self.s = Service(self.path, self.col, "new")
        self.assertEqual(self.s.input_buffer(), data)
        self.col.identity = "other"
        self.assertEqual(self.s.input_buffer(), {})
        self.col.identity = "test"
        self.s.input_buffer({})
        self.assertNotIn("我的输入".encode(), self.path.read_bytes())


class ProjectDrafts(ProjectCase):
    def test_final_cards_release_excluded_slots_only_after_confirmation(self):
        self.starter()
        self.request["items"].append(
            dict(id="trim", point=self.second, front="何时修整？", back="半干后。",
                 refs=[dict(section="s2", quote="半干后修整。")]))
        task = self.rpc("draft", **self.request)
        edited = self.s.request(dict(op="revise", version=1, id=task["id"], session="live",
                                     changes=[dict(id="mug", selected=False)]), origin="editor")
        self.assertEqual(self.rpc("status")["remaining"], 0)
        self.s.commit(edited)
        p = self.rpc("status")
        self.assertEqual((p["remaining"], p["planned"], p["batches"][0]["written"]), (1, 1, 1))
        item = dict(id="new", section="s1", title="新的练习", why="补上取舍", practice="举例")
        p = self.rpc("plan", version=p["version"], plan=[item])
        self.assertEqual(p["planned"], 2)
        with self.assertRaises(Problem):
            self.rpc("plan", version=p["version"], plan=[item, dict(item, id="more")])
        second = self.rpc("draft", **dict(self.request, batch="ceramics_next", version=p["version"],
            items=[dict(self.request["items"][0], id="third", point="new", front="什么时候保持湿润？")]))
        self.assertEqual(self.rpc("status")["remaining"], 0)
        self.s.cancel(second)
        self.assertEqual(self.rpc("status")["remaining"], 1)

    def test_coverage_reads_only_the_linked_question_and_progress_including_exclusions(self):
        self.starter()
        draft = self.rpc("draft", **self.request)
        self.assertEqual(self.rpc("coverage")["items"][0]["front"], draft["items"][0]["front"])
        self.assertNotIn("back", self.rpc("coverage")["items"][0])
        revised = self.s.request(dict(op="revise", session="live", id=draft["id"], version=1,
                                      changes=[dict(id="mug", selected=False)]), origin="editor")
        self.assertEqual(self.rpc("status")["plan"][0]["state"], "excluded")
        self.s.cancel(revised)
        self.assertEqual(self.rpc("status")["plan"][0]["state"], "cancelled")

    def starter(self):
        p = self.create()
        p = self.local("share", version=p["version"])
        self.first = p["plan"][0]["id"]
        self.second = p["plan"][1]["id"]
        self.request = dict(version=p["version"], batch="ceramics_batch1", deck_id=1, model_id=2,
            items=[dict(id="mug", point=self.first, front="制坯时如何控制湿度？", back="保持湿润。",
                        refs=[dict(section="s1", quote="制坯时保持湿润。")])])
        return p

    def test_first_plan_and_draft_share_one_commit_and_never_replace_manual_work(self):
        p = self.starter()
        row = dict(id="water", title="制坯湿度", section="s1", why="防止干裂", practice="情境判断")
        item = dict(self.request["items"][0], point="water")
        combined = dict(self.request, plan=[row], items=[item])
        for bad in (dict(combined, plan=[dict(row, cards=3)]),
                    dict(combined, items=[dict(item, refs=[dict(section="s1", quote="错引")])])):
            with self.assertRaises(Problem):
                self.rpc("draft", **bad)
            current = self.rpc("status")
            self.assertEqual(current["version"], p["version"])
            self.assertFalse(current.get("custom_plan"))
            self.assertFalse(self.s.recent())
        first = self.rpc("draft", **combined)
        current = self.rpc("status")
        self.assertEqual(current["plan"][0]["why"], row["why"])
        self.assertEqual(current["plan_version"], p["plan_version"]+1)
        self.assertEqual(current["version"], p["version"]+1)
        self.assertEqual(first["project"]["plan_version"], current["plan_version"])
        self.assertEqual(self.rpc("draft", **combined)["snapshot"], first["snapshot"])
        with self.assertRaisesRegex(Problem, "已有|单独"):
            self.rpc("draft", **dict(combined, batch="ceramics_batch2", version=current["version"]))

    def test_inline_plan_cannot_overwrite_the_learners_first_edits(self):
        p = self.create()
        chosen = dict(id="chosen", section="s1", title="自己选的", why="容易忘", practice="回忆")
        p = self.local("plan", plan=[chosen], version=p["version"])
        p = self.local("share", version=p["version"])
        with self.assertRaisesRegex(Problem, "已有|单独"):
            self.rpc("draft", version=p["version"], plan=[dict(chosen, why="不同")],
                     batch="pilot_first", deck_id=1, model_id=2,
                     items=[dict(id="test", point="chosen", front="怎么做", back="保持湿润",
                                 refs=[dict(section="s1", quote="制坯时保持湿润。")])])
        self.assertEqual(self.rpc("status")["plan"][0]["why"], "容易忘")

    def test_atomic_first_batch_and_idempotent_reconnect(self):
        self.starter()
        draft = self.rpc("draft", **self.request)
        self.assertTrue(draft["snapshot"])
        self.assertEqual(draft["items"][0]["section_title"], "制坯")
        self.assertEqual(draft["project"]["id"], self.pid)
        self.assertEqual(self.rpc("status")["pending"], 1)
        rev = dict(op="revise", id=draft["id"], session="live", version=1,
                   changes=[dict(id="mug", extra="想想第一次揉面团。")])
        corrected = self.s.request(rev, origin="editor")
        self.assertEqual(self.rpc("draft", **self.request)["items"][0]["extra"], "想想第一次揉面团。")
        self.assertEqual(len(self.s.recent()), 1)
        p = self.rpc("status")
        req = dict(self.request, batch="ceramics_batch2", version=p["version"], items=[
            dict(id="trim", point=self.second, front="什么时候修整？", back="半干后。",
                 refs=[dict(section="s2", quote="半干后修整。")])])
        self.rpc("draft", **req)
        self.assertEqual(self.rpc("status")["remaining"], 0)
        final, _ = self.s.commit(corrected)
        self.assertEqual(final["state"],"done")
        self.assertEqual(self.local("status")["plan"][0]["state"], "done")
        self.assertEqual(self.local("status")["plan"][1]["state"], "draft")
        self.assertEqual(self.local("status")["plan"][0]["batch"], draft["id"])

    def test_false_or_unselected_sources_and_card_count_excess_rollback(self):
        p = self.starter()
        first, = self.request["items"]
        for ref in [dict(section="s1", quote="建好再拆除"), dict(section="s3", quote="不应披露的书名"),
                    dict(section="s2", quote="半干后修整。")]:
            with self.assertRaises(Problem):
                self.rpc("draft", **dict(self.request, items=[dict(first, refs=[ref])]))
        self.col.previews = lambda item: [dict(ord=i, direction="forward", question="q", answer="a") for i in range(2)]
        with self.assertRaisesRegex(Problem,"卡数|张"):
            self.rpc("draft", **self.request)
        self.assertEqual(self.rpc("status")["version"], p["version"])
        self.assertEqual(self.s.recent(), [])
        self.assertFalse(self.col.notes)

    def test_changing_goal_prefers_manual_work_but_invalidates_prior_approval(self):
        self.starter()
        d = self.rpc("draft", **self.request)
        q = self.s.request(dict(op="revise", id=d["id"], session="live", version=d["version"],
                                changes=[dict(id="mug", extra="我的笔记")]), origin="editor")
        self.local("change", goal="比较制坯和修整", version=self.local("status")["version"])
        updated = self.s.request(dict(op="open", id=q["id"], session="live"))
        self.assertEqual(updated["items"][0]["extra"],"我的笔记")
        self.assertIn("学习目标", updated["items"][0]["review"]["changes"])
        with self.assertRaises(Problem):
            self.s.commit(q)
        self.assertFalse(self.col.notes)

    def test_reference_is_not_an_implicit_copy_and_must_match_on_read(self):
        src = self.path.with_name("演示材料.md")
        src.write_text("# 内容\\n仅原件持有的特殊正文".replace("\\n","\n"), encoding="utf8")
        p = self.local("create", file=str(src), reference=True)
        sec = p["sections"][0]["id"]
        self.assertNotIn("仅原件持有的特殊正文".encode(), self.path.read_bytes())
        p = self.local("share", version=p["version"])
        self.assertNotIn(str(src), str(self.rpc("status")))
        self.assertIn("特殊正文", self.rpc("read", section=sec)["text"])
        src.write_text("# 内容\n另一个版本", encoding="utf8")
        with self.assertRaisesRegex(Problem,"版本"):
            self.rpc("read", section=sec)
