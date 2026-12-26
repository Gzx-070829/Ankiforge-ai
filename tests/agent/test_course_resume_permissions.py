"""Read-only continuation from a completed synthetic classroom. No Qt or clipboard."""
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from ankiforge_ai.agent import edits
from ankiforge_ai.agent.service import Problem, Service
from tests.agent.test_agent_service import submission
from tests.agent.test_course_guidance import Classroom


class Room(Classroom):
    selected = 1
    name = "甲牌组"

    def capabilities(self):
        caps = super().capabilities()
        caps["deck_id"] = self.selected
        caps["decks"][0]["name"] = self.name
        return caps


class Continue(unittest.TestCase):
    def setUp(self):
        work = TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.path = Path(work.name) / "disposable.sqlite"
        self.room = Room()
        self.s = Service(self.path, self.room, "live")
        self.a = self.course("甲课", 1)
        self.b = self.course("乙课", 2)
        self.batch()

    def course(self, label, deck):
        key = self.s.learning_library("save", course=None, name=label, enabled=True, options=dict(method="concept"))["id"]
        self.bind(key, deck)
        self.s.learning_library("remember", course=key, lifetime="course", method="concept", name=label + "方法",
                                instructions="先比较", scope="概念", exceptions="无")
        return key

    def bind(self, course, deck=1, share=True):
        self.s.learning_library("bind", deck_id=deck, course=course, enabled=True, share=share)

    def batch(self, ident="test_chat"):
        self.task = self.s.request(dict(submission(), session=self.s.session, id=ident, deck_id=1, method="concept",
                                        use=self.prepare(deck_id=1, method="concept")["use"]))
        self.checkpoint(1)

    def checkpoint(self, seen):
        task = self.task
        changes = edits.local_delta(task, task["items"])
        changes.update(trial=dict(cursor=task["items"][0]["id"] + "/0", position=1, total=1,
                                  active_seen=seen, active_revisit=0))
        edits.checkpoint(self.path, task["id"], self.room.identity, changes)

    def next(self):
        return self.s.workspace(headline=True)["next_study"]

    def prepare(self, **kw):
        req = dict(op="capabilities", prepare=kw)
        return Service.public(self.s.request(req, wire=True), req)["guidance"]

    def checked_target(self):
        target = self.next()
        self.assertEqual((target["course_name"], target["deck_name"]), ("甲课", "甲牌组"))
        args = dict(deck_id=target["deck_id"], course_check=target["course_check"])
        self.assertRegex(args["course_check"], r"^[0-9a-f]{16}$")
        out = self.prepare(**args)
        self.assertEqual(out["active"][0]["name"], "甲课方法")
        self.assertNotIn(self.a, str(out))
        self.assertNotIn("course_check", str(out))
        self.assertNotIn(self.task["items"][0]["front"], str(out))
        return args

    def test_active_deck_and_name_are_part_of_the_checked_target(self):
        args = self.checked_target()
        for bad in (dict(args, method="formula"), dict(args, deck_id=2), dict(args, deck_id=True),
                    dict(args, course_check=""), dict(course_check=args["course_check"])):
            self.assertRaises(Problem, self.prepare, **bad)
        self.room.selected = 2
        self.assertEqual(self.prepare()["active"][0]["name"], "乙课方法")
        self.assertEqual(self.next()["status"], "deck")
        self.assertRaises(Problem, self.prepare, **args)
        self.room.selected = 1
        self.room.name = "同编号新名称"
        self.assertRaises(Problem, self.prepare, **args)

    def test_reconnect_new_batch_and_incomplete_trial_need_fresh_confirmation(self):
        args = self.checked_target()
        self.s = Service(self.path, self.room, "another")
        self.assertRaises(Problem, self.prepare, **args)
        args = self.checked_target()
        self.batch("another_test_chat")
        self.assertRaises(Problem, self.prepare, **args)
        args = self.checked_target()
        self.checkpoint(0)
        self.assertRaises(Problem, self.prepare, **args)

    def test_revoke_regrant_switch_and_method_change(self):
        args = self.checked_target()
        self.bind(self.a, share=False)
        self.assertFalse(self.prepare(deck_id=1)["methods"])
        self.assertRaises(Problem, self.prepare, **args)
        self.bind(self.a)
        self.assertRaises(Problem, self.prepare, **args)
        args = self.checked_target()
        self.bind(self.b)
        self.assertRaises(Problem, self.prepare, **args)
        self.bind(self.a)
        args = self.checked_target()
        self.s.learning_library("remember", course=self.a, lifetime="course", method="concept", name="新版",
                                instructions="保留条件", scope="概念", exceptions="无")
        self.assertRaises(Problem, self.prepare, **args)
        self.assertIsNone(self.s.allowed_deck)
