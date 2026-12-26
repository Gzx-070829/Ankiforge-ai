"""Only a newly created local question takes the question-specific plan path."""
from tests.agent.test_learning_projects import ProjectCase
from ankiforge_ai.agent.service import Problem

GOAL = "第一章 如何区分借书证有效期和还书期限？"
SOURCE = "我的问题（待核对）\n" + GOAL
REQUEST = dict(goal=GOAL, material_title="我的问题", source=SOURCE)


class QuestionPlan(ProjectCase):
    def test_local_only_and_explicit_handoff(self):
        p = self.local("create", **REQUEST, question_only=True)
        self.assertFalse(p["shared"])
        self.assertEqual(len(p["sections"]), 1)
        row, = p["plan"]
        self.assertEqual(p["question_section"], row["section"])
        self.assertIn("待核对", row["title"])
        self.assertNotIn("章节顺序", row["why"])
        self.assertIn("追问", row["practice"])
        with self.assertRaises(Problem):
            self.rpc("status")
        self.assertEqual(self.local("status")["question_section"], row["section"])
        self.local("share", version=p["version"])
        shared = self.rpc("status")
        self.assertNotIn("question_section", shared)
        self.assertEqual(shared["plan"], p["plan"])
        self.assertEqual(self.rpc("read", sections=[row["section"]])["sections"][0]["text"], SOURCE)

    def test_matching_names_are_not_authority(self):
        for fake in (True, False, 1):
            with self.assertRaises(Problem):
                self.rpc("create", **REQUEST, question_only=fake)
        with self.assertRaises(Problem):
            self.local("create", **REQUEST, question_only=1)
        with self.assertRaises(Problem):
            self.local("create", **(REQUEST | dict(source="真实材料")), question_only=True)
        with self.assertRaises(Problem):
            self.local("create", **REQUEST, question_only=True, image="x")
        self.rpc("create", **REQUEST)
        p = self.local("status")
        self.assertNotIn("question_section", p)
        self.assertNotIn("追问", p["plan"][0]["practice"])

    def test_legacy_local_sources_unchanged(self):
        p = self.local("create", **REQUEST)
        self.assertNotIn("question_section", p)
        self.assertFalse(p["shared"])
        old = self.local("status")
        self.assertEqual(old["plan"], p["plan"])
        self.assertEqual(old["version"], p["version"])

    def test_existing_exclusions_and_budget_are_respected(self):
        p = self.local("create", **REQUEST, question_only=True, exclude="有效期")
        self.assertEqual(p["plan"][0]["role"], "skip")
        self.assertEqual(p["planned"], 0)
        self.assertFalse(p["shared"])
        p = self.local("change", version=p["version"], exclude="", budget=1)
        self.assertEqual(p["plan"][0]["role"], "card")
        self.assertEqual(p["planned"], 1)
        self.assertIn("核对", p["plan"][0]["practice"])

    def test_replanning_and_append_keep_evidence_separate(self):
        p = self.local("create", **REQUEST, question_only=True)
        sec = p["question_section"]
        p = self.local("append", version=p["version"], source="第二节 凭证\n必须当天使用。")
        p = self.local("change", version=p["version"], budget=4)
        q, ordinary = p["plan"]
        self.assertEqual(q["section"], sec)
        self.assertIn("追问", q["practice"])
        self.assertNotIn("追问", ordinary["practice"])
        self.assertNotEqual(q["section"], ordinary["section"])
        row = dict(id="chosen", title="本人手改", section=sec, why="复习易错处", practice="比较两个时限")
        p = self.local("plan", version=p["version"], plan=[row])
        self.assertTrue(p["custom_plan"])
        self.assertEqual(p["plan"][0]["practice"], row["practice"])
