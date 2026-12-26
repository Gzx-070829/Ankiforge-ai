"""No Qt, network, or user data. Simulate local phone imports and handoff state."""
import unittest
from tests.agent import test_course_guidance as setup
from tests.cards.test_mobile_capture import SAMPLE, read_capture
from ankiforge_ai.agent.collection import Problem


class CaptureChoices(unittest.TestCase):
    def setUp(self):
        self.c = setup.CrossEntry()
        self.c.setUp()
        self.addCleanup(self.c.doCleanups)
        self.s = self.c.s
        self.fields = read_capture(SAMPLE)
        self.a, fresh = self.s.import_capture(self.fields, course=self.c.course)
        self.assertTrue(fresh)
        self.assertFalse(self.a["shared"])

    def local(self, p, action):
        return self.s.request(dict(op="project", session=self.s.session, id=p["id"],
                                   version=p["version"], action=action), origin="desktop")

    def test_course_change_cannot_silently_open_old_project(self):
        for course in (self.c.other, ""):
            with self.subTest(course=course), self.assertRaisesRegex(Problem, "其他课程"):
                self.s.import_capture(self.fields, course=course)

    def test_dedup_unshared_same_course(self):
        p, added = self.s.import_capture(self.fields, course=self.c.course)
        self.assertFalse(added)
        self.assertEqual((p["id"], p["version"], p["shared"]),
                         (self.a["id"], self.a["version"], False))

    def test_new_local_must_not_open_previously_shared_as_local(self):
        a = self.local(self.a, "share")
        with self.assertRaisesRegex(Problem, "共享"):
            self.s.import_capture(self.fields, course=self.c.course)
        # A failed import cannot silently change the older user's grant.
        self.assertTrue(self.s.request(dict(op="project", id=a["id"], action="status",
                                         session=self.s.session), origin="desktop")["shared"])

    def test_copy_can_be_retried_without_creating_another_copy(self):
        old = self.local(self.a, "share")
        ref = "a" * 32
        b, added = self.s.import_capture(self.fields, course=self.c.other, copy_ref=ref)
        self.assertTrue(added)
        self.assertNotEqual(b["id"], old["id"])
        self.assertEqual(b["course"], self.c.other)
        self.assertFalse(b["shared"])
        with self.assertRaises(Problem):
            self.s.request(dict(op="project", id=b["id"], action="status", session=self.s.session), wire=True)
        same, added = self.s.import_capture(self.fields, course=self.c.other, copy_ref=ref)
        self.assertFalse(added)
        self.assertEqual(same["id"], b["id"])
        self.assertNotIn("独立教室备注", str(same))
        self.assertTrue(self.s.request(dict(op="project", id=old["id"], action="status",
                                         session=self.s.session), origin="desktop")["shared"])

    def test_cleaned_id_stays_dead_new_copy_is_local(self):
        self.local(self.a, "clean")
        with self.assertRaises(Problem):
            self.s.import_capture(self.fields, course=self.c.course)
        p, new = self.s.import_capture(self.fields, course=self.c.course, copy_ref="b" * 32)
        self.assertTrue(new)
        self.assertFalse(p["shared"])
        self.assertNotEqual(p["id"], self.a["id"])
        with self.assertRaises(Problem):
            self.s.request(dict(op="project", id=self.a["id"], action="status",
                               session=self.s.session), origin="desktop")

    def test_appending_a_duplicate_does_not_implicitly_revoke_older_grant(self):
        a = self.local(self.a, "share")
        p, added = self.s.import_capture(self.fields, destination=(a["id"], a["version"]))
        self.assertFalse(added)
        self.assertTrue(p["shared"])

    def test_ref_cannot_be_supplied_along_with_existing_destination(self):
        with self.assertRaises(Problem):
            self.s.import_capture(self.fields, destination=(self.a["id"], self.a["version"]),
                                  copy_ref="c" * 32)
        for ref in (True, "", "../sample", "f" * 31):
            with self.assertRaises(Problem):
                self.s.import_capture(self.fields, copy_ref=ref)
