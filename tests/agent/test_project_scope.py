"""Project titles and draft labels must respect the current material selection."""
from ankiforge_ai.agent import projects
from ankiforge_ai.document.learning_source import from_text
from tests.agent.test_learning_projects import ProjectCase


SECRET = "内测花园编号"
TEXT = f"# {SECRET}\n隐藏的苗圃。\n# 水仙\n水仙需要日照。"


class ProjectTitleScope(ProjectCase):
    def partial(self, source=TEXT, **kwargs):
        p = self.local("create", source=source, **kwargs)
        self.assertEqual(len(p["sections"]), 2)
        return self.local("change", version=p["version"], selected=[p["sections"][1]["id"]])

    def shared(self, p):
        self.local("share", version=p["version"])
        return self.rpc("status")

    def test_auto_title_stays_local_including_plan_and_batch(self):
        p = self.partial()
        self.assertEqual(p["title"], SECRET)
        public = self.shared(p)
        self.assertNotIn(SECRET, str(public))
        point, = public["plan"]
        self.assertEqual(point["section"], p["sections"][1]["id"])
        task = self.rpc("draft", version=public["version"], batch="garden_batch_01",
                        deck_id=1, model_id=2, items=[dict(id="sun", point=point["id"],
                        front="水仙需要什么？", back="日照。",
                        refs=[dict(section=point["section"], quote="水仙需要日照。")])])
        self.assertNotIn(SECRET, str(task))
        self.assertEqual(self.local("status")["title"], SECRET)

    def test_rename_only_changes_project_label(self):
        p = self.partial(f"第一章 {SECRET}\n隐藏的苗圃。\n第二章 水仙\n水仙需要日照。")
        p = self.local("change", version=p["version"], title="花卉练习")
        public = self.shared(p)
        self.assertEqual(public["title"], "花卉练习")
        self.assertNotIn(SECRET, str(public))
        self.assertIn(SECRET, self.local("status")["materials"][0]["title"])

    def test_explicit_titles_survive_partial_sharing(self):
        p = self.partial(material_title="栽培笔记", title="花卉练习")
        public = self.shared(p)
        self.assertEqual(public["title"], "花卉练习")
        self.assertEqual(public["materials"][0]["title"], "栽培笔记")
        self.assertNotIn(SECRET, str(public))

    def test_explicit_material_name_inherited_by_project(self):
        public = self.shared(self.partial(material_title="花园课"))
        self.assertEqual(public["title"], "花园课")
        self.assertNotIn("_explicit_title", str(public))

    def test_legacy_rename_kept_after_omitting_related_evidence(self):
        p = self.local("create", source=TEXT, title="花卉课")
        first, second = p["sections"]
        plan = [dict(id="mixed", section=second["id"], also=[first["id"]], title=SECRET,
                     practice="辨认", why="跨节对照")]
        p = self.local("plan", version=p["version"], plan=plan)
        with self.s._transaction() as db:
            saved = projects.load(db, p["id"], self.col.identity)
            saved.pop("_explicit_title")
            projects.save(db, saved)
        p = self.local("change", version=p["version"], selected=[second["id"]])
        public = self.shared(p)
        self.assertEqual(public["title"], "花卉课")
        self.assertEqual(public["plan"], [])
        self.assertNotIn(SECRET, str(public))

    def test_legacy_snapshot_and_reselecting_first_heading(self):
        p = self.partial()
        with self.s._transaction() as db:
            saved = projects.load(db, p["id"], self.col.identity)
            saved.pop("_explicit_title", None)
            saved["materials"][0].pop("_explicit_title", None)
            projects.save(db, saved)
        public = self.shared(p)
        self.assertNotIn(SECRET, str(public))
        p = self.local("change", version=public["version"], selected=[p["sections"][0]["id"]])
        public = self.shared(p)
        self.assertEqual(public["title"], SECRET)
        self.assertEqual(public["materials"][0]["title"], SECRET)

    def test_wholly_omitted_original_does_not_name_next_material(self):
        p = self.local("create", document=from_text(TEXT))
        p = self.local("append", version=p["version"], source="# 栀子\n保持通风。")
        p = self.local("change", version=p["version"], selected=[p["sections"][-1]["id"]])
        public = self.shared(p)
        self.assertEqual(len(public["materials"]), 1)
        self.assertNotIn(SECRET, str(public))
