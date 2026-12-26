"""Study faces are ephemeral. Only position and user-requested flags are saved locally."""
from copy import deepcopy
import json
import unittest

from ankiforge_ai.ui.trial import Progress
from ankiforge_ai.agent import selection


class PracticeBeforeWriting(unittest.TestCase):
    def test_each_real_face_tracked_through_reopen_and_partial_revision(self):
        fields = [dict(ord=0, direction="cloze", question="第一个", answer="秘密"),
                  dict(ord=3, direction="cloze", question="第二个", answer="不同")]
        rows = [dict(id="a", selected=True, faces=fields),
                dict(id="b", selected=True, faces=fields[:1]),
                dict(id="c", duplicate=True, selected=True, faces=fields),
                dict(id="d", selected=False, faces=fields)]
        t = Progress(rows)
        self.assertEqual([f.key for f in t.queue], ["a/0", "b/0", "a/3"])
        t.flip()
        t.move(1)
        t.flip()
        t.move(2)
        t.flip()
        t.flag("能猜对", "核对这一步")
        t.move(1)
        saved = t.snapshot()
        self.assertNotIn("秘密", json.dumps(saved, ensure_ascii=False))
        revised = deepcopy(rows)
        revised[0]["faces"][1] = dict(fields[1], answer="新的答案")
        t = Progress(revised, saved)
        self.assertEqual(t.index, 1)
        self.assertFalse(t.back)
        self.assertEqual((len(t.visited), len(t.revisit)), (2, 1))
        self.assertFalse(t.issues)
        t.move(2)
        self.assertEqual(t.current.ord, 3)
        t.flip()
        self.assertFalse(t.revisit)

    def test_flag_cannot_leave_original_selection_or_turn_into_a_global_rule(self):
        task = dict(id="x", version=1, method="formula", goal="选择条件", state="draft",
                    items=[dict(id="a", front="问题"), dict(id="b", front="其他")])
        msg = dict(reason="能猜对", detail="下标颠倒也能答对")
        selection.issue(task, "session", ["a"], "trial", "按标记改写", issues={"a": msg})
        self.assertNotIn("颠倒", str(selection.describe(task, "session")))
        scope = selection.read(task, "session", dict(op="project", action="selection", id="x",
                                                      session="session", version=2))
        self.assertEqual([i["id"] for i in scope["selected"]], ["a"])
        self.assertEqual(scope["selected"][0]["trial_issue"], msg)
        with self.assertRaises(ValueError):
            selection.issue(task, "session", ["a"], "trial", "要求", issues={"b": msg})
        self.assertEqual(task["version"], 2)
