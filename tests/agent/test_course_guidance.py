"""Use actual wire request boundaries, without personal course material."""
import json
from pathlib import Path
import tempfile
import unittest

from ankiforge_ai.agent import learning_library as library
from ankiforge_ai.agent.service import Service, Problem
from tests.agent.test_agent_service import Target, submission


class Classroom(Target):
    def capabilities(self):
        return dict(deck_id=1, model_id=2, decks=[dict(id=k, name=f"课{k}") for k in (1, 2, 3)])


class CrossEntry(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "local.sqlite"
        self.s = Service(self.path, Classroom(), "live")
        self.local = self.s.learning_library
        self.course = self.local("save", course=None, name="课堂甲", enabled=True, options=dict(
            method="concept", notes="独立教室备注", preferences=dict(detail="short")))["id"]
        self.other = self.local("save", course=None, name="课堂乙", enabled=True,
                                options={"method": "concept"})["id"]
        self.pack = dict(library.BUILTINS[0], id="test.sample", version="1.0.0", method="concept",
                         instructions="辨别不同材料的作用", example="本地私有样例")
        self.local("import", text=json.dumps(self.pack))
        self.choice = dict(id=self.pack["id"], version="1.0.0", course=self.course)
        self.local("assign", **self.choice, enabled=True)
        self.local("bind", deck_id=1, course=self.course, enabled=True, share=True)
        self.local("bind", deck_id=2, course=self.other, enabled=True, share=True)

    def call(self, op, **kwargs):
        req = dict(op=op, **kwargs)
        if op != "capabilities":
            req["session"] = self.s.session
        return Service.public(self.s.request(req, wire=True), req)

    def prep(self, **kw):
        return self.call("capabilities", prepare={"method": "concept", **kw})["guidance"]

    def test_all_three_paths_before_any_draft_and_fresh_session(self):
        self.assertNotIn("guidance", self.call("capabilities"))
        direct = self.prep(deck="课1")
        project = self.call("project", action="create", id="external_1", source="砂砾分层。", deck_id=1)
        base = dict(op="project", session="live", id="desktop_local")
        p = self.s.request(dict(base, action="create", course=self.course, source="陶土。"), origin="desktop")
        self.s.request(dict(base, action="share", version=p["version"]), origin="desktop")
        local = self.call("project", id="desktop_local", action="status")
        for info in (direct, project, local):
            self.assertIn(self.pack["instructions"], info["methods"][0]["instructions"])
            self.assertEqual(info["notes"], "独立教室备注")
            self.assertNotIn("本地私有样例", str(info))
            self.assertNotIn(self.course, str(info))
        self.assertIsNone(self.s.allowed_deck)
        self.s = Service(self.path, Classroom(), "tomorrow")
        again = self.prep(deck_id=1)
        self.assertEqual(again["active"], direct["active"])
        self.assertNotEqual(again["use"], direct["use"])
        self.assertNotIn(self.pack["id"], str(self.prep(deck_id=2)))
        with self.assertRaises(Problem):
            self.call("project", action="create", course=self.course, id="guessed_1", source="明文")
        with self.assertRaises(Problem):
            self.call("project", action="status", id="desktop_local")
        with self.assertRaises(Problem):
            self.prep(deck="课堂甲")

    def test_no_stale_cache_or_silent_acceptance_after_rebinding(self):
        first = self.prep(deck_id=1)
        known = {self.pack["id"]: "1.0.0"}
        self.assertTrue(self.prep(known_versions=known)["methods"])
        self.assertFalse(self.prep(known_versions=known, stamp=first["use"]["stamp"])["methods"])
        self.local("bind", deck_id=1, course=self.course, enabled=True, share=False)
        self.assertNotIn("独立教室备注", str(self.prep()))
        with self.assertRaises(Problem):
            self.s.request(dict(submission(), use=first["use"]), wire=True)
        self.local("bind", deck_id=1, course=self.course, enabled=True, share=True)
        self.assertTrue(self.prep(known_versions=known, stamp=first["use"]["stamp"])["methods"])
        self.assertEqual(self.prep(omit=[self.pack["id"]])["active"], [])
        self.local("assign", **self.choice, enabled=False)
        self.assertEqual(self.prep()["active"], [])
        # Legacy opt-in is still collection-wide.
        self.local("enable", id=self.pack["id"], version="1.0.0", enabled=True)
        self.assertTrue(self.prep(deck_id=2)["methods"])
        self.s.target.identity = "different"
        self.assertFalse(self.prep()["active"])

    def test_rule_from_just_one_change_and_temporary_skip(self):
        first = self.prep()
        draft = self.s.request(dict(submission(), use=first["use"]))
        with self.assertRaises(Problem):
            self.s.teaching(draft, item="one")
        revised = self.s.request(dict(op="revise", id=draft["id"], session="live", version=1,
            changes=[dict(id="one", front="缓存丢失时，先判断能否再取得，再说处理办法。")]), origin="editor")
        pane = self.s.teaching(revised, item="one")
        self.assertEqual(pane["diff"][0]["before"], "缓存丢失怎么办？")
        self.assertIn("判断", pane["proposal"])
        self.assertEqual(len(self.prep()["active"]), 1)  # close without confirmation
        rule = dict(lifetime="course", scope="资料修复", instructions="先判断能否再取得原件",
                    exceptions="纯术语时跳过", course=self.course, direction="", topic="")
        with self.assertRaises(Problem):
            self.s.teaching(draft, item="one", save=rule)
        result = self.s.teaching(revised, item="one", save=rule)
        self.assertIn(result["id"], str(self.prep()["active"]))
        self.assertTrue(self.s.teaching(revised)["changed"])
        self.assertNotIn("缓存", self.local("export", id=result["id"], version=result["version"]))
        self.assertEqual(self.s.request(dict(op="status", id=draft["id"], session="live"))["snapshot"],
                         revised["snapshot"])
        self.assertFalse(self.s.target.notes)
        self.s.teaching(revised, skip=[result["id"]])
        once = self.prep()
        self.assertNotIn(result["id"], str(once))
        self.s.request(dict(submission(), id="another_trial", use=once["use"]))
        self.assertIn(result["id"], str(self.prep()))

    def test_do_not_generalize_spelling_or_arithmetic(self):
        from ankiforge_ai.agent.workshop import propose
        for before, after in [("为什么要 5 次", "为什么要 15 次"),
                              ("先选一款清水", "先选一瓶清水"),
                              ("说明两个要点。", "说明 两个要点！")]:
            self.assertEqual(propose([dict(field="front", before=before, after=after)]), "")

    def test_natural_project_needs_only_specific_missing_inputs_then_keeps_receipt(self):
        self.local("assign", **self.choice, enabled=True, direction="application", topic="陶")
        base = dict(op="project", session="live", id="plain_material")
        desktop = lambda action, **fields: self.s.request(dict(base, action=action, **fields), origin="desktop")
        first = desktop("create", course=self.course, source="红陶吸水。", goal="做一道应用题。")
        self.assertEqual(first["guidance"]["deck_id"], 1)
        desktop("share", version=first["version"])
        waiting = self.call("project", action="status", id=base["id"])
        self.assertEqual(waiting["guidance"]["needs"], ["direction", "topic"])
        self.assertNotIn(self.pack["instructions"], str(waiting))
        self.assertNotIn(self.pack["id"], str(waiting))
        wrong = self.call("project", action="status", id=base["id"], practice={"direction": "recognition"})
        self.assertFalse(wrong["guidance"].get("needs"))
        self.assertNotIn(self.pack["instructions"], str(wrong))
        picked = self.call("project", action="status", id=base["id"],
                           practice={"direction": "application", "topic": "红陶"})
        self.assertIn(self.pack["instructions"], picked["methods"][0]["instructions"])
        self.assertNotIn("decks", picked["guidance"])
        plan = picked["plan"][0]
        task = dict(base, action="draft", batch="plain_result", version=picked["version"],
                    deck_id=1, model_id=2, use=picked["guidance"]["use"],
                    items=[dict(id="a", front="红陶遇水会怎样？", back="吸水。", point=plan["id"],
                                refs=[dict(section=plan["section"], quote="红陶吸水。")])])
        with self.assertRaises(Problem):
            self.s.request(dict(task, deck_id=2), wire=True)
        shown = self.s.request(task)
        self.assertFalse(self.s.teaching(shown)["changed"])
        self.assertEqual(self.s.teaching(shown)["current"][0]["id"], self.pack["id"])
        self.local("assign", **self.choice, enabled=False)
        self.assertTrue(self.s.teaching(shown)["changed"])

    def test_local_deck_change_is_explicit_and_trial_can_be_read_from_anki(self):
        raw = dict(op="project", session="live", id="desktop_deck")
        desktop = lambda action, **fields: self.s.request(dict(raw, action=action, **fields), origin="desktop")
        self.local("remember", course=self.course, method="concept", name="临时规则", instructions="问判断依据",
                   scope="实习", exceptions="只背定义时跳过", lifetime="once", deck_id=1)
        first = desktop("create", course=self.course, source="红陶吸水。")
        self.assertIn("问判断依据", str(first["guidance"]["methods"]))
        another = desktop("change", deck_id=2, version=first["version"])
        self.assertEqual(another["guidance"]["deck_id"], 2)
        self.assertNotIn("问判断依据", str(another["guidance"]["methods"]))
        desktop("share", version=another["version"])
        public = self.call("project", action="status", id=raw["id"])
        self.assertEqual(public["guidance"]["deck_id"], 2)
        self.assertIn(self.pack["instructions"], public["methods"][0]["instructions"])
        with self.assertRaises(Problem):
            self.call("project", action="change", id=raw["id"], version=public["version"], deck_id=1)

    def test_handoff_keeps_the_learners_choices_and_visible_notes(self):
        base = dict(op="project", session="live", id="personal_scope")
        desktop = lambda action, **fields: self.s.request(dict(base, action=action, **fields), origin="desktop")
        local = desktop("create", course=self.course, source="红陶吸水。", practice={
            "omit": [self.choice["id"]], "purpose": "exam", "direction": "application"})
        self.assertEqual(local["guidance"]["skipped"][0]["id"], self.choice["id"])
        self.local("save", course=self.course, enabled=True, name="课堂甲",
                   options=dict(notes="请看修订稿", exclude="第二节"))
        desktop("share", version=local["version"])
        shown = desktop("status")
        result = self.call("project", action="status", id=base["id"], practice={
            "omit": [], "direction": "recognition", "purpose": "understand"})
        self.assertEqual(result["methods"], [])
        self.assertEqual(result["preferences"]["direction"], "application")
        self.assertEqual(result["preferences"]["detail"], "short")
        self.assertEqual(shown["notes"], "请看修订稿")
        self.assertEqual(shown["exclude"], result["exclude"])
        prep = self.prep(purpose="exam")
        with self.assertRaises(Problem):
            self.s.request(dict(submission(), use=prep["use"], preferences={"detail": "detailed"}), wire=True)

    def test_edit_authorization_can_outlive_cleaned_material_without_leaking_rules(self):
        project = self.call("project", action="create", id="personal_demo", deck_id=1, source="红陶吸水。", budget=1)
        first = project["plan"][0]
        req = dict(op="project", action="draft", session="live", id=project["id"], batch="new_batch",
                   deck_id=1, model_id=2, version=project["version"], use=project["guidance"]["use"],
                   items=[dict(id="one", point=first["id"], front="红陶遇水会怎样？", back="吸水。",
                               refs=[dict(section=first["section"], quote="红陶吸水。")])])
        batch = self.s.request(req)
        sent = self.s.issue_batch(batch, ["one"], "shorten", "只改这题")
        selection = dict(id=sent["id"], action="selection", version=sent["version"])
        self.assertIn("teaching", self.call("project", **selection))
        self.s.request(dict(op="project", action="clean", session="live", id=project["id"],
                            version=batch["project"]["version"]), origin="desktop")
        selected = self.call("project", **selection)
        self.assertNotIn("teaching", selected)
        self.assertEqual(selected["selected"][0]["front"], "红陶遇水会怎样？")

    def test_keep_the_used_trial_without_reentering_the_instruction(self):
        rule = dict(course=self.course, method="concept", name="本次问法", instructions="问判断依据",
                    scope="实习", exceptions="只背定义时跳过")
        once = self.local("remember", lifetime="once", deck_id=1, **rule)
        draft = self.s.request(dict(submission(), use=self.prep()["use"]))
        self.assertFalse(any(i["scope"] == "once" for i in self.prep()["active"]))
        self.assertTrue(self.s.local_edits(draft)["trial_applied"])
        info = self.s.teaching(draft, item="one", adopt=True)
        self.assertEqual(info["proposal"], rule["instructions"])
        self.assertNotIn("问判断依据", str(Service.public(draft)))
        store = dict(lifetime="course", scope=rule["scope"], instructions=rule["instructions"],
                     exceptions=rule["exceptions"], course=self.course, direction="", topic="")
        other = Service(self.path, self.s.target, "unrelated")
        with self.assertRaises(Problem):
            other.teaching(draft, item="one", adopt=True)
        self.s.teaching(draft, item="one", adopt=True, save=store)
        self.assertNotIn(once["id"], str(self.prep()))
        self.assertIn("问判断依据", str(self.prep()["methods"]))
        with self.assertRaises(Problem):
            self.s.teaching(draft, item="one", adopt=True, save=store)
        self.assertFalse(self.s.target.notes)

    def test_single_trial_and_saved_versions_are_not_approvals(self):
        self.local("assign", **self.choice, enabled=False)
        rule = dict(course=self.course, method="concept", name="小练习", instructions="请从实例中问一个判断",
                    scope="课堂例题", exceptions="单纯背诵时跳过", direction="recognition")
        self.local("remember", **rule, lifetime="once", deck_id=1)
        self.assertFalse(self.prep(direction="expression")["active"])
        trial = self.prep(direction="recognition")
        self.assertEqual(len(trial["active"]), 1)
        payload = dict(submission(), use=trial["use"])
        view = self.s.request(payload, wire=True)
        self.assertEqual(view["state"], "draft")
        self.assertNotIn("origin_rules", Service.public(view))
        self.assertFalse(self.prep(direction="recognition")["active"])
        self.assertEqual(self.s.request(payload, wire=True)["version"], 1)
        saved = self.local("remember", **rule, lifetime="course")
        first = self.prep(direction="recognition")
        new = self.local("remember", **dict(rule, instructions="先说条件再结论"),
                         lifetime="course", previous=saved["id"], version=saved["version"])
        self.assertNotEqual(self.prep(direction="recognition")["active"], first["active"])
        self.local("assign", course=self.course, id=saved["id"], version=saved["version"], enabled=True)
        self.assertEqual(self.prep(direction="recognition")["active"], first["active"])
        portable = self.local("export", id=new["id"], version=new["version"])
        self.assertNotIn(self.course, portable)
        self.assertEqual(library.decode(portable)["schema"], 1)
        self.assertFalse(self.s.target.notes)
