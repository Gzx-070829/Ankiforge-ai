"""Temporary section filters must not delete a hand-arranged plan."""
from ankiforge_ai.agent.service import Problem, Service
from tests.agent.test_learning_projects import ProjectCase


class PlanSelection(ProjectCase):
    def narrow(self):
        p = self.create(budget=6)
        self.start = dict(id="start", section="s1", title="准备", why="回忆", practice="判断")
        secret = dict(self.start, id="private_step", title="手改标题", practice="手改练习", why="手改依据",
                      also=["s2"], after=["start"], kind="reverse", cards=2)
        self.end = dict(self.start, id="end", title="检查", after=["private_step", "start"])
        p = self.local("plan", version=p["version"], plan=[self.start, secret, self.end])
        p = self.local("fail", version=p["version"], points=["private_step"], error="私有错误")
        return self.local("change", version=p["version"], selected=["s1"], budget=2)

    def test_edit_selected_points_then_restore_private_dependencies_after_restart(self):
        p = self.narrow()
        self.assertEqual((p["omitted_points"], p["planned"]), (1, 2))
        p = self.local("share", version=p["version"])
        view = self.rpc("status")
        self.assertEqual(view["plan"][1]["after"], ["start"])
        for hidden in ("private_step", "手改", "私有错误", "修整", "omitted", "reverse"):
            self.assertNotIn(hidden, str(view))
        visible = [self.start, dict(self.end, after=["start"], title="修改后")]
        with self.assertRaises(Problem):
            self.rpc("plan", version=p["version"], plan=[dict(self.start, id="private_step")])
        with self.assertRaises(Problem):
            self.rpc("plan", version=p["version"], plan=[dict(self.end, after=[])])
        p = self.rpc("plan", version=p["version"], plan=visible)
        p = self.local("append", version=p["version"], supplement_for="s1", source="补充说明。")
        extra = p["sections"][-1]["id"]
        self.s = Service(self.path, self.col, "new")
        selected = ["s1", "s2", extra]
        with self.assertRaisesRegex(Problem, "上限"):
            self.local("change", version=p["version"], selected=selected)
        p = self.local("change", version=p["version"], selected=selected, budget=4)
        self.assertEqual([r["title"] for r in p["plan"]], ["准备", "手改标题", "修改后"])
        self.assertEqual(p["plan"][1]["error"], "私有错误")
        self.assertEqual(p["plan"][1]["also"], ["s2", extra])
        self.assertEqual(p["plan"][2]["after"], ["private_step", "start"])
        self.assertEqual((p["planned"], p["omitted_points"]), (4, 0))

    def test_restore_preserves_batch_created_while_hidden_and_new_material(self):
        p = self.narrow()
        draft = self.local("draft", version=p["version"], batch="ceramics_batch1", deck_id=1, model_id=2,
                           items=[dict(id="mug", point="end", front="如何控制湿度？", back="保持湿润。",
                                       refs=[dict(section="s1", quote="制坯时保持湿润。")])])
        p = self.local("status")
        with self.assertRaisesRegex(Problem, "已有草稿"):
            self.local("change", version=p["version"], selected=["s2"])
        p = self.local("append", version=p["version"], source="追加新的练习。")
        p = self.local("change", version=p["version"], selected=[s["id"] for s in p["sections"]], budget=5)
        self.assertEqual(len(p["plan"]), 4)
        self.assertEqual(p["plan"][2]["batch"], draft["id"])
        self.assertEqual(p["plan"][2]["after"], ["private_step", "start"])
