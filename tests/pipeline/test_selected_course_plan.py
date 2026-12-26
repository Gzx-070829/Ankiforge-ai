"""Local SQLite only. Check the destination summary and new points against the live brief."""
from pathlib import Path
import tempfile
import unittest

from ankiforge_ai.agent.mobile_capture import selection_snapshot
from ankiforge_ai.agent.service import Problem, Service
from tests.cards.test_mobile_capture_conflicts import sample
from tests.agent.test_course_guidance import Classroom


class CurrentPlan(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "course.sqlite"
        self.s = Service(self.path, Classroom(), "start")
        self.fields = sample("微积分研究函数的变化率。", subject="微积分")

    def save(self, course="", **opts):
        return self.s.learning_library("save", course=course, name="数学", enabled=True, options=opts)["id"]

    def local(self, action, **fields):
        return self.s.request(dict(op="project", session=self.s.session, id="math_001",
                                   action=action, **fields), origin="desktop")

    def create(self, **fields):
        return self.local("create", source="线性代数研究向量空间。", **fields)

    def preview(self):
        project, = self.s.workspace()["projects"]
        return selection_snapshot(self.s.target.identity, self.fields, project["course"],
                                  "数学" if project["course"] else "", project=project)

    def append(self, shown):
        target = shown["project"]
        return self.s.import_capture(self.fields, destination=(target["id"], target["version"]),
                                     course=shown["course"], shown=shown)[0]

    def test_clear_general_exclusion_then_append(self):
        self.save(exclude="微积分")
        old = self.create()
        self.s.learning_library("delete", course="")
        self.s = Service(self.path, Classroom(), "restart")
        result = self.append(self.preview())
        self.assertEqual(result["exclude"], "")
        self.assertEqual(result["plan"][:-1], old["plan"])
        self.assertEqual(result["plan"][-1]["role"], "card")

    def test_clear_known_then_replan(self):
        self.save(preferences=dict(known="微积分"))
        p = self.local("create", source=self.fields["source"])
        self.assertEqual(p["plan"][0]["role"], "skip")
        self.s.learning_library("delete", course="")
        current = self.local("change", version=p["version"], selected=[p["sections"][0]["id"]])
        self.assertEqual(current["plan"][0]["role"], "card")

    def test_new_course_exclusion_and_updated_goal(self):
        cid = self.save(None, goal="第一章")
        self.create(course=cid)
        before = self.preview()
        self.save(cid, goal="第二章", exclude="微积分")
        with self.assertRaises(Problem):
            self.append(before)
        current = self.preview()
        self.assertEqual(current["project"]["goal"], "第二章")
        p = self.append(current)
        self.assertEqual(p["goal"], current["project"]["goal"])
        self.assertEqual(p["plan"][-1]["role"], "skip")

    def test_goal_falls_back_after_general_clear(self):
        self.save(goal="先学线性代数")
        self.create()
        self.s.learning_library("delete", course="")
        current = self.preview()
        self.assertEqual(current["project"]["goal"], self.local("status")["goal"])
        self.assertEqual(self.append(current)["goal"], current["project"]["goal"])

    def test_keep_task_overrides_when_course_changes(self):
        cid = self.save(None, goal="几何")
        self.create(course=cid, goal="线性代数", exclude="微积分")
        self.save(cid, goal="函数", exclude="")
        shown = self.preview()
        self.assertEqual(shown["project"]["goal"], "线性代数")
        self.assertEqual(self.append(shown)["plan"][-1]["role"], "skip")

    def test_newly_known_topic_in_course_is_skipped(self):
        cid = self.save(None)
        self.create(course=cid)
        self.save(cid, preferences=dict(known="微积分"))
        self.assertEqual(self.append(self.preview())["plan"][-1]["role"], "skip")

    def wire(self, action, **args):
        return self.s.request(dict(op="project", session=self.s.session, id="math_001",
                                   action=action, **args), wire=True)

    def transfer(self):
        p = self.local("status")
        shared = self.local("share", version=p["version"], preview=p["sharing_preview"])
        return self.wire("status", handoff_code=shared["handoff"]["code"]), shared["handoff"]["code"]

    def submit(self, current, *, replace=False, batch="draft_001", point=None):
        row = current["plan"][-1] if point is None else point
        opts = dict(plan=[row]) if replace else {}
        return self.wire("draft", version=current["version"], batch=batch, deck_id=1, model_id=2,
                         use=current["guidance"]["use"], items=[dict(id="one", point=row["id"],
                         front="这门课在研究什么？", back="函数的变化率。",
                         refs=[dict(section=row["section"], quote=self.fields["source"])])], **opts)

    def test_effective_scope_in_old_and_new_handoffs_and_issued_batches(self):
        self.save(goal="全部数学", exclude="微积分")
        course = self.save(None, exclude="", goal="函数")
        self.create(course=course, goal="求导")
        self.append(self.preview())
        before, code = self.transfer()
        self.assertEqual(before["goal"], "求导")
        self.assertEqual(before["plan"][-1]["role"], "card")
        self.save(course, preferences=dict(known="微积分"), exclude="", notes="仅限新授权")
        with self.assertRaises(Problem):
            self.wire("status", handoff_code=code)
        with self.assertRaises(Problem):
            self.submit(before)
        now, code = self.transfer()
        self.assertEqual(now["notes"], "仅限新授权")
        self.assertEqual(now["plan"][-1]["state"], "skip")
        self.assertEqual(now["plan"], self.local("status")["plan"])
        with self.assertRaises(Problem):
            self.submit(now)
        self.save(course, exclude="", goal="函数变化")
        self.s = Service(self.path, Classroom(), "reopened")
        reset, _ = self.transfer()
        self.assertEqual(reset["plan"][-1]["state"], "pending")
        issued = self.submit(reset)
        self.assertEqual(issued["goal"], "求导")
        after = self.local("status")
        self.save(course, exclude="微积分", goal="数列")
        self.assertEqual(self.local("status")["plan"][-1], after["plan"][-1])
        self.assertEqual(self.preview()["project"]["goal"], "求导")

    def test_manual_outline_does_not_bypass_exclusion_or_get_reordered(self):
        p = self.local("create", source=self.fields["source"])
        manual = dict(id="topic1", section=p["sections"][0]["id"], title="我的第一道题",
                      practice="说出变化的含义", why="解释物理意义")
        self.save(exclude="微积分")
        unavailable, _ = self.transfer()
        with self.assertRaisesRegex(Problem, "已排除"):
            self.submit(unavailable, replace=True, point=manual)
        custom = self.local("plan", plan=[manual], version=unavailable["version"])
        self.assertEqual(custom["pending"], 0)
        self.assertEqual(custom["plan"][0]["title"], manual["title"])
        self.s.learning_library("delete", course="")
        valid, _ = self.transfer()
        self.assertEqual(valid["plan"][0]["practice"], manual["practice"])
        self.assertEqual(valid["pending"], 1)
        self.assertEqual(self.submit(valid)["items"][0]["point"], manual["id"])

    def test_general_defaults_follow_agent_only_until_desktop_grant(self):
        initial = self.wire("create", source=self.fields["source"])
        self.save(preferences=dict(known="微积分"))
        now = self.wire("status")
        self.assertEqual(now["plan"][0]["role"], "skip")
        with self.assertRaises(Problem):
            self.submit(initial)
        with self.assertRaises(Problem):
            self.submit(now)
        self.save(preferences=dict(known="微积分", focus="微积分"))
        self.assertEqual(self.wire("status")["plan"][0]["role"], "card")
        self.save(exclude="微积分", preferences=dict(focus="微积分"))
        self.assertEqual(self.wire("status")["plan"][0]["role"], "skip")
        grant, code = self.transfer()
        self.s.learning_library("delete", course="")
        with self.assertRaises(Problem):
            self.wire("status", handoff_code=code)
        self.submit(self.transfer()[0])
