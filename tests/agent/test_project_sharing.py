"""Synthetic SQLite only. Exercise native and wire boundaries using fresh journals."""
from pathlib import Path
import tempfile
import unittest
import time
from unittest.mock import patch

from ankiforge_ai.agent import project_preferences, projects
from ankiforge_ai.agent.service import Problem, Service
from tests.agent.test_agent_service import submission
from tests.agent.test_course_guidance import Classroom


class Sharing(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "sharing.db"
        self.s = Service(self.path, Classroom(), "live")
        self.old = dict(notes="OLD_NOTE", exclude="OLD_EXCLUDE", preferences=dict(
            known="OLD_KNOWN", languages=dict(v=1, source="en", answer="de")))
        self.course = self.save(None, self.old)
        self.bind()

    def tearDown(self):
        self.assertFalse(self.s.target.notes)

    def bind(self, share=True):
        self.s.learning_library("bind", course=self.course, deck_id=1, enabled=True, share=share)

    def save(self, course, settings, enabled=True):
        return self.s.learning_library("save", course=course, name="Sample", options=settings, enabled=enabled)["id"]

    def request(self, action, *, wire=False, key="project_01", **params):
        return self.s.request(dict(op="project", session=self.s.session, action=action, id=key, **params),
                              wire=wire, origin="agent" if wire else "desktop")

    def create(self, **params):
        return self.request("create", source="Paper.", **params)

    def share(self, p, omit=False):
        return self.request("share", version=p["version"], preview=p["sharing_preview"], omit_guidance=omit)

    def quick(self):
        return self.s.request(dict(op="capabilities", prepare=dict(deck_id=1, method="concept")), wire=True)["guidance"]

    def status(self, p):
        return self.request("status", wire=True, handoff_code=p["handoff"]["code"])

    def lookup(self, p):
        return self.s.request(dict(op="capabilities", code=p["handoff"]["code"]), wire=True)["handoffs"]

    def draft(self, p, *, stamped=True):
        point = p["plan"][0]
        stamp = {"use": p["guidance"]["use"]} if stamped else {}
        return self.request("draft", version=p["version"], wire=True, batch="batch_001", deck_id=1, model_id=2,
                            items=[dict(id="one", point=point["id"], front="What?", back="Paper.",
                                        refs=[dict(section=point["section"], quote="Paper.")])], **stamp)

    def rule(self, **more):
        return self.s.learning_library("remember", course=self.course, method="concept", name="Rule",
                                       instructions="PRIVATE_RULE", scope="test", exceptions="exception",
                                       example="PRIVATE_EXAMPLE", **more)

    def test_partial_desktop_edit_only_pins_changed_role_and_explicit_fields(self):
        self.save("", dict(self.old, goal="OLD_GOAL"))
        p = self.create(preferences=dict(languages=dict(v=1, check="es")),
                        practice=dict(languages=dict(v=1, question="ko")))
        form = {k: p[k] for k in ("notes", "exclude", "budget", "goal", "method", "preferences")}
        self.assertEqual(project_preferences.changes(p, form), {})
        form["preferences"] = dict(form["preferences"], languages=dict(p["preferences"]["languages"], answer="ja"),
                                   focus="KEEP", visual="")
        delta = project_preferences.changes(p, form)
        self.assertNotIn("OLD_", str(delta))
        edited = self.request("change", version=p["version"], **delta)
        self.s.learning_library("delete", course="")
        self.s = Service(self.path, Classroom(), "restart")
        with self.assertRaises(Problem):
            self.share(edited)
        fresh = self.request("status")
        sent = self.status(self.share(fresh))
        self.assertNotIn("OLD_", str(sent))
        self.assertEqual(sent["preferences"], dict(focus="KEEP", languages=dict(v=1, question="ko", answer="ja", check="es")))
        self.assertEqual(sent["plan"], edited["plan"])
        self.assertNotIn("sharing_preview", sent)
        self.assertEqual(self.draft(sent, stamped=False)["preferences"]["languages"], sent["preferences"]["languages"])

    def test_legacy_requires_preview_omission_is_per_grant(self):
        self.rule(lifetime="course")
        self.create(course=self.course, practice=dict(topic="PRIVATE_TOPIC", purpose="understand"))
        with self.s._transaction() as db:
            p = projects.load(db, "project_01", self.s.target.identity)
            p.pop("_overrides")
            projects.save(db, p)
        p = self.request("status")
        self.assertTrue(p["legacy_preferences"])
        with self.assertRaises(Problem):
            self.request("share", version=p["version"])
        grant = self.share(p, omit=True)
        for response in (self.status(grant), self.request("status", wire=True, practice=dict(direction="application"))):
            for key in ("OLD_", "PRIVATE_", "understand"):
                self.assertNotIn(key, str(response))
            self.assertFalse(response["preferences"])
            self.assertFalse(response["guidance"]["course_applied"])
        self.assertIn("OLD_", str(self.quick()))
        draft = self.draft(self.status(grant))
        self.assertNotIn("languages", draft["preferences"])
        full = self.share(self.request("status"))
        self.assertIn("OLD_NOTE", str(self.status(full)))
        self.assertIn("PRIVATE_RULE", str(self.status(full)))
        self.assertNotIn("PRIVATE_EXAMPLE", str(self.status(full)))
        self.assertFalse(self.lookup(grant))
        self.assertNotIn("languages", self.s.request(dict(op="status", id=draft["id"], session="live"))["preferences"])

    def test_pause_only_restores_same_grant_but_never_old_method_receipt(self):
        grant = self.share(self.create(course=self.course))
        before = self.status(grant)
        self.save(self.course, self.old, False)
        self.assertFalse(self.lookup(grant))
        self.assertTrue(self.s.projects()[0]["shared"])
        self.assertNotIn("handoff", self.request("status"))
        with self.assertRaises(Problem):
            self.status(grant)
        self.save(self.course, self.old)
        self.assertEqual(self.status(grant)["preferences"], before["preferences"])
        with self.assertRaises(Problem):
            self.draft(before)
        self.draft(self.status(grant))

    def test_sensitive_edit_and_rollback_retire_old_ticket_and_direct_reads(self):
        grant = self.share(self.create(course=self.course))
        before = self.status(grant)
        self.save(self.course, dict(self.old, notes="PRIVATE_NEW"), False)
        self.save(self.course, self.old)
        self.assertFalse(self.lookup(grant))
        self.assertFalse(self.s.projects()[0]["shared"])
        for action, fields in (("status", {}), ("read", dict(section=before["sections"][0]["id"])),
                               ("coverage", {})):
            with self.assertRaises(Problem):
                self.request(action, wire=True, **fields)
        with self.assertRaises(Problem):
            self.draft(before, stamped=False)
        with self.assertRaises(Problem):
            self.share(grant)
        current = self.share(self.request("status"))
        self.assertFalse(self.lookup(grant))
        self.assertTrue(self.lookup(current))
        self.s.learning_library("delete", course=self.course)
        self.save(None, self.old)
        self.assertFalse(self.lookup(current))

    def test_rebind_never_restores_wire_creation_and_desktop_grant_is_independent(self):
        agent = self.create(wire=True, deck_id=1)
        self.bind(False)
        self.bind()
        with self.assertRaises(Problem):
            self.request("status", wire=True)
        with self.assertRaises(Problem):
            self.create(wire=True, deck_id=1)
        with self.assertRaises(Problem):
            self.draft(agent)
        local = self.share(self.request("status"))
        self.bind(False)
        self.assertIn("OLD_NOTE", str(self.status(local)))
        revoked = self.request("revoke", version=local["version"])
        renewed = self.share(revoked)
        self.assertFalse(self.lookup(local))
        self.assertTrue(self.lookup(renewed))

    def test_selection_cannot_pick_up_new_course_rule(self):
        task = self.s.request(dict(submission(), use=self.quick()["use"]), wire=True)
        issued = self.s.issue_batch(task, ["one"], "shorten", "short")
        self.rule(lifetime="course")
        selected = self.request("selection", wire=True, key=task["id"], version=issued["version"])
        self.assertNotIn("teaching", selected)
        self.assertIn("PRIVATE_RULE", str(self.quick()))

    def test_skipped_method_does_not_return_on_revision(self):
        rule = self.rule(lifetime="course")
        first = self.s.request(dict(submission(), use=self.quick()["use"]), wire=True)
        self.s.teaching(first, skip=[rule["id"]])
        task = self.s.request(dict(submission(), id="another_001", use=self.quick()["use"]), wire=True)
        issued = self.s.issue_batch(task, ["one"], "shorten", "short")
        self.assertIn("PRIVATE_RULE", str(self.quick()))
        selected = self.request("selection", wire=True, key=task["id"], version=issued["version"])
        self.assertNotIn("PRIVATE_RULE", str(selected))

    def test_project_regrant_cannot_restore_selection_teaching(self):
        self.rule(lifetime="course")
        self.share(self.create(course=self.course))
        task = self.draft(self.request("status", wire=True))
        issued = self.s.issue_batch(task, ["one"], "shorten", "short")
        def pick():
            return self.request("selection", wire=True, key=task["id"], version=issued["version"])
        self.assertIn("PRIVATE_RULE", str(pick()))
        revoked = self.request("revoke", version=self.request("status")["version"])
        self.share(revoked)
        self.assertNotIn("teaching", pick())

    def test_general_profile_edit_blocks_desktop_only(self):
        grant = self.share(self.create())
        self.create(wire=True, key="agent_001")
        self.s.profile(dict(known="PRIVATE_NEW"))
        self.assertFalse(self.lookup(grant))
        self.assertEqual(self.request("status", wire=True, key="agent_001")["preferences"]["known"], "PRIVATE_NEW")

    def test_expired_skip_does_not_broaden_an_existing_handoff(self):
        rule = self.rule(lifetime="course")
        first = self.s.request(dict(submission(), use=self.quick()["use"]), wire=True)
        self.s.teaching(first, skip=[rule["id"]])
        grant = self.share(self.create(course=self.course))
        self.assertNotIn("PRIVATE_RULE", str(self.status(grant)))
        with patch("time.time", return_value=time.time() + 601):
            self.assertIn("PRIVATE_RULE", str(self.quick()))
            self.assertNotIn("PRIVATE_RULE", str(self.status(grant)))
            self.assertIn("PRIVATE_RULE", str(self.status(self.share(self.request("status")))))

    def test_trial_added_later_needs_new_grant(self):
        grant = self.share(self.create(course=self.course))
        self.rule(lifetime="once", deck_id=1)
        self.assertNotIn("PRIVATE_RULE", str(self.status(grant)))
        self.assertIn("PRIVATE_RULE", str(self.status(self.share(self.request("status")))))

    def test_variation_method_preview_guards_intervening_change(self):
        task = self.s.request(dict(submission(), use=self.quick()["use"]), wire=True)
        view = self.s.variation("draft", shown=task, item_id="one")
        self.save(self.course, dict(notes="PRIVATE_NEW"))
        with self.assertRaises(Problem):
            self.s.variation("share", id=view["id"], methods=True, method_preview=view["method_preview"])
        sent = self.s.variation("share", id=view["id"], methods=False, method_preview=view["method_preview"])
        payload = self.request("variation", wire=True, key=sent["id"], version=sent["version"],
                               handoff_code=sent["handoff"]["code"])
        self.assertEqual(payload["languages"], self.old["preferences"]["languages"])
        self.assertFalse(payload["teaching"])

    def test_pre_upgrade_populated_form_is_also_reviewed(self):
        self.create(course=self.course, notes="OLD_NOTE")
        with self.s._transaction() as db:
            db.execute("UPDATE learning SET body=json_remove(body,'$._field_edits')")
        old = self.request("status")
        self.assertTrue(old["legacy_preferences"])
        with self.assertRaises(Problem):
            self.request("share", version=old["version"])
        grant = self.share(old, omit=True)
        sent = self.status(grant)
        self.assertNotIn("OLD_", str(sent))
        self.assertNotIn("languages", self.draft(sent, stamped=False)["preferences"])

    def test_agent_before_first_batch_keeps_pins_and_uses_current_goal(self):
        self.save("", dict(self.old, goal="OLD_GOAL"))
        p = self.create(wire=True, deck_id=3, preferences=dict(languages=dict(v=1, answer="ja")))
        self.request("change", wire=True, version=p["version"], preferences=dict(focus="KEEP"))
        self.s.learning_library("delete", course="")
        fresh = self.request("status", wire=True)
        self.assertNotIn("OLD_", str(fresh))
        self.assertEqual(fresh["preferences"], dict(focus="KEEP", languages=dict(v=1, answer="ja")))
        point = fresh["plan"][0]
        sent = self.request("draft", version=fresh["version"], wire=True, batch="batch_001",
                            deck_id=3, model_id=2, items=[dict(id="one", point=point["id"], front="What?",
                            back="Paper.", refs=[dict(section=point["section"], quote="Paper.")])])
        self.assertEqual(sent["goal"], fresh["goal"])
        self.assertNotIn("OLD_", str(sent))

    def test_method_change_retires_grant_without_touching_draft(self):
        self.share(self.create(course=self.course))
        old = self.draft(self.request("status", wire=True))
        live = self.share(self.request("status"))
        self.rule(lifetime="course")
        self.assertFalse(self.lookup(live))
        current = self.request("status")
        self.assertFalse(current["shared"])
        self.assertIn("PRIVATE_RULE", str(self.status(self.share(current))))
        saved = self.s.request(dict(op="status", session="live", id=old["id"]))
        self.assertEqual(saved["version"], old["version"])
        self.assertEqual(saved["preferences"], old["preferences"])
        self.assertEqual(saved["items"][0]["back"], old["items"][0]["back"])
