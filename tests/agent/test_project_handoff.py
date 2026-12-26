"""No live link. Exercise controller-shaped responses via both the CLI and service."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from ankiforge_ai.agent.collection import Problem
from ankiforge_ai.agent.service import Service
from skills.ankiforge.scripts import forge
from tests.agent.test_agent_service import submission
from tests.agent.test_course_guidance import Classroom


class Handoff(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "lesson.sqlite"
        self.s = Service(self.path, Classroom(), "live")
        self.s.save_defaults(dict(known="GLOBAL_KNOWN", focus="GLOBAL_FOCUS", language="GLOBAL_LANGUAGE"),
                             "GLOBAL_NOTE")
        self.local = self.s.learning_library
        self.course = self.local("save", course=None, name="所属课", enabled=True, options=dict(
            method="concept", notes="COURSE_NOTE", exclude="COURSE_EXCLUDE"))["id"]
        self.other = self.local("save", course=None, name="另一课", enabled=True,
                                options={"method": "concept", "notes": "OTHER_PRIVATE"})["id"]
        self.local("bind", deck_id=1, course=self.course, enabled=True, share=True)
        self.local("bind", deck_id=2, course=self.other, enabled=True, share=True)

    def wire(self, request):
        return Service.public(self.s.request(request, wire=True), request)

    def pickup(self, ticket, kind=None, legacy=False, discovery=False):
        def dispatch(path, req):
            try:
                if legacy and req["op"] == "capabilities":
                    data = self.wire(dict(op="capabilities"))
                    data.update(unknown_new_private_field="GLOBAL_FUTURE", handoffs=[ticket])
                    return data
                return self.wire(req)
            except Problem as e:
                return {"error": str(e)}

        with patch.object(forge, "_send", dispatch):
            args = dict(op="capabilities", pickup=True)
            if not discovery:
                args.update(code=ticket["code"])
            if kind:
                args["kind"] = kind
            return forge.invoke(None, args)

    def test_variation_does_not_echo_caps_or_private_examples(self):
        caps = self.wire(dict(op="capabilities"))
        self.assertIn("GLOBAL_KNOWN", str(caps))
        self.assertNotIn("COURSE_NOTE", str(caps))
        data = self.wire(dict(op="capabilities", prepare=dict(method="concept", deck_id=1)))
        self.assertIn("COURSE_NOTE", str(data["guidance"]))
        self.assertNotIn("OTHER_PRIVATE", str(data))
        shown = self.s.request(dict(submission(), use=data["guidance"]["use"]))
        v = self.s.variation("draft", shown=shown, item_id="one", concern="换一个情境")
        sent = self.s.variation("share", id=v["id"], media=False, methods=False, discover=True)
        h = sent["handoff"]
        code = self.wire(dict(op="capabilities", code=h["code"]))
        self.assertNotIn("GLOBAL_", str(code))
        for args in ({}, dict(legacy=True), dict(discovery=True)):
            response = self.pickup(h, **args)
            self.assertEqual(response["handoff"]["data"]["teaching"], {})
            self.assertNotIn("GLOBAL_", str(response))
            self.assertNotIn("COURSE_", str(response))
            self.assertNotIn("OTHER_PRIVATE", str(response))
            self.assertNotIn("decks", response)
        self.s.variation("revoke", id=v["id"])
        self.assertEqual(self.pickup(h)["error"], "handoff_unavailable")

    def test_selection_never_returns_connection_defaults(self):
        shown = self.s.issue_batch(self.s.request(submission()), ["one"], "shorten", "更短")
        response = self.pickup(shown["handoff"])
        self.assertEqual(response["handoff"]["data"]["selected"][0]["id"], "one")
        self.assertNotIn("GLOBAL_", str(response))
        self.assertNotIn("COURSE_", str(response))

    def lang(self, **codes):
        self.local("save", course="", name="", enabled=True, options={
            "preferences": {"languages": {"v": 1, "check": "zh", "answer": "zh"}}})
        self.local("save", course=self.course, name="所属课", enabled=True, options={
            "preferences": {"languages": {"v": 1, "question": "zh", "answer": "en"}}})
        return dict(v=1, **codes)

    def test_language_codes_three_paths_resume_and_scoped_edit(self):
        query = self.lang(source="en", check="en")
        expected = dict(v=1, source="en", check="en", answer="en", question="zh")
        def prep():
            return self.wire(dict(op="capabilities", prepare=dict(method="concept", deck_id=1,
                                                                     languages=query)))["guidance"]
        rules = prep()
        self.assertEqual(rules["languages"], expected)
        self.assertIn("check", rules["language_overrides"])
        draft = self.s.request(dict(submission(), use=rules["use"]))
        self.assertEqual(draft["preferences"]["languages"], expected)
        for ident, local in (("mobile-remote", False), ("mobile-local", True)):
            common = dict(op="project", session="live", id=ident)
            create = dict(common, action="create", source="课堂材料", preferences=dict(languages=query),
                          **(dict(course=self.course) if local else dict(deck_id=1)))
            if local:
                self.s.request(create, origin="desktop")
                share = self.s.request(dict(common, action="share", version=1), origin="desktop")
                response = self.pickup(share["handoff"])["handoff"]["data"]
            else:
                response = self.wire(create)
            self.assertEqual(response["guidance"]["languages"], expected)
        self.s = Service(self.path, Classroom(), "new")
        query = dict(id=draft["id"], session="new")
        fresh = self.s.request(dict(query, op="status"))
        self.assertEqual(fresh["preferences"]["languages"], expected)
        edited = self.s.issue_batch(fresh, ["one"], "shorten", "缩短")
        selected = self.pickup(edited["handoff"])["handoff"]["data"]
        self.assertEqual(selected["languages"], expected)
        updated = self.s.request(dict(query, op="revise", version=edited["version"], selection=selected["selection"],
                                      changes=[dict(id="one", back="again")]), wire=True)
        self.assertEqual(updated["preferences"]["languages"], expected)
        v = self.s.variation("draft", shown=updated, item_id="one", concern="换情境")
        sent = self.s.variation("share", id=v["id"], media=False, methods=False)
        got = self.pickup(sent["handoff"])
        self.assertEqual(got["handoff"]["data"]["languages"], expected)
        self.assertNotIn("GLOBAL_", str(got))
        with self.s._transaction() as db:
            raw = db.execute("SELECT body FROM tasks WHERE id=?", (draft["id"],)).fetchone()[0]
            self.assertNotIn("GLOBAL_", raw)
            self.assertNotIn("languages", db.execute("SELECT options FROM learning_profiles WHERE id=?",
                                                     (self.course,)).fetchone()[0])

    def test_language_change_does_not_rewrite_previously_authorized_task(self):
        self.lang()
        result = self.wire(dict(op="capabilities", prepare=dict(deck_id=1, method="concept")))
        locked = result["guidance"]["use"]
        self.local("save", course=self.course, name="所属课", enabled=True,
                   options={"preferences": {"languages": {"v": 1, "answer": "ja"}}})
        with self.assertRaises(Problem):
            self.s.request(dict(submission(), use=locked))
        for bad in ({"check": "en"}, {"v": True, "answer": "en"}, {"v": 1, "answer": "secret prose"},
                    {"v": 1, "note": "secret prose"}, {"v": 2, "question": "en"}):
            with self.subTest(value=bad), self.assertRaises(Problem) as reason:
                self.wire(dict(op="capabilities", prepare=dict(languages=bad)))
            self.assertNotIn("secret prose", str(reason.exception))

    def test_clear_general_before_first_share_preserves_only_explicit_choices(self):
        self.s.save_defaults({}, "")
        self.local("save", course="", name="", enabled=True, options=dict(
            notes="OLD_NOTE", exclude="OLD_EXCLUDE",
            preferences=dict(known="OLD_KNOWN", languages=dict(v=1, source="en", answer="zh"))))
        def desktop(action, **fields):
            return self.s.request(dict(op="project", session=self.s.session, id="unbound_lesson",
                                       action=action, **fields), origin="desktop")
        before = desktop("create", source="糖溶于水。", course="", preferences=dict(
            focus="KEEP_FOCUS", languages=dict(v=1, answer="ja")), practice=dict(languages=dict(v=1, check="es")))
        self.assertIn("OLD_KNOWN", str(before))
        self.local("delete", course="")
        self.s = Service(self.path, Classroom(), "later")
        ticket = desktop("share", version=before["version"])["handoff"]
        received = self.pickup(ticket)["handoff"]["data"]
        self.assertFalse("OLD_" in str(received), "Cleared preferences returned on first pickup")
        self.assertEqual(received["preferences"], dict(focus="KEEP_FOCUS", languages=dict(v=1, answer="ja", check="es")))
        self.assertEqual(received["version"], before["version"] + 1)
        self.assertEqual(received["plan"], before["plan"])
        self.assertFalse(self.s.target.notes)

    def test_unbound_current_defaults_and_legacy_submission_do_not_change_old_draft(self):
        def general(answer):
            self.local("save", course="", name="", enabled=True, options=dict(
                preferences=dict(languages=dict(v=1, answer=answer))))
        general("zh")
        def create(key):
            return self.wire(dict(op="project", action="create", id=key, session="live",
                                  deck_id=3, source="糖溶于水。", notes="KEEP_NOTE"))
        def submit(p, *, stamp=False):
            point = p["plan"][0]
            req = dict(op="project", action="draft", id=p["id"], version=p["version"], session="live",
                       deck_id=3, batch=p["id"]+"_draft", model_id=2, items=[dict(
                           id="one", front="糖能溶于水吗？", back="能。", point=point["id"],
                           refs=[dict(section=point["section"], quote="糖溶于水。")])])
            if stamp:
                req["use"] = p["guidance"]["use"]
            return self.s.request(req, wire=True)
        old = submit(create("finished_01"), stamp=True)
        p = create("pending_01")
        general("de")
        status = self.wire(dict(op="project", action="status", id=p["id"], session="live"))
        self.assertEqual(status["version"], p["version"])
        self.assertEqual(status["notes"], "KEEP_NOTE")
        self.assertEqual(status["guidance"]["languages"]["answer"], "de")
        with self.assertRaises(Problem):
            submit(p, stamp=True)
        legacy = submit(status)
        self.assertEqual(legacy["preferences"]["languages"]["answer"], "de")
        self.assertNotIn("origin_rules", legacy)
        old_again = self.s.request(dict(op="status", session="live", id=old["id"]))
        self.assertEqual(old_again["preferences"]["languages"]["answer"], "zh")
        self.assertEqual(old_again["version"], old["version"])
        self.assertFalse(self.s.target.notes)

    def test_project_without_override_provenance_keeps_saved_choices(self):
        query = dict(op="project", session="live", id="old_unbound")
        self.wire(dict(query, action="create", source="糖溶于水。", deck_id=3, preferences=dict(
            focus="EXPLICIT", languages=dict(v=1, answer="ja"))))
        with self.s._transaction() as db:
            db.execute("UPDATE learning SET body=json_remove(body,'$._overrides') WHERE id=?", (query["id"],))
        self.local("save", course="", name="", enabled=True, options=dict(
            preferences=dict(focus="NEW_GENERAL", languages=dict(v=1, answer="de"))))
        shown = self.wire(dict(query, action="status"))
        self.assertEqual(shown["preferences"]["focus"], "EXPLICIT")
        self.assertEqual(shown["guidance"]["languages"]["answer"], "ja")
