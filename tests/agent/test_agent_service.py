import base64
import json
import tempfile
import unittest
from pathlib import Path

from ankiforge_ai.agent.collection import fields, validate_png
from ankiforge_ai.agent.service import Service, Problem


def submission():
    return dict(op="submit", id="task_0001", session="live", deck_id=1, model_id=2,
                method="concept", goal="辨析用途", source="正文\n缓存可以重取。备份用于恢复。",
                items=[dict(id="one", front="缓存丢失怎么办？", back="重取",
                            quote="缓存可以重取。", locator="课堂笔记")])


class Target:
    identity = "test"
    deck = "独立练习"
    model = "问答题"
    signature = "v1"
    duplicates = set()

    def __init__(self):
        self.notes = {}

    def inspect(self, deck_id, model_id):
        return self.deck, self.model, self.signature

    def preview(self, card):
        return fields(card, preview=True)

    def existing(self, cards):
        return self.duplicates

    def create(self, item):
        self.notes[item["marker"]] = (101, [201])

    def lookup(self, item):
        return self.notes.get(item["marker"])

    def observe(self, item, task):
        exists = any(nid == item["note_id"] for nid, _ in self.notes.values())
        return {"state": "unchanged" if exists else "removed", "exists": exists}

    def begin(self):
        pass

    def finish(self):
        return None


class AgentServiceTest(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name) / "review.db"
        self.target = Target()
        self.service = Service(self.path, self.target, "live")
        self.req = submission()

    def test_workbench_restart_is_explicit_and_does_not_change_rpc_replay(self):
        request = dict(self.req, id="local_draft_098")
        first = self.service.local_batch(request, "workbench")
        self.service.cancel(first)
        answer = self.service.local_batch(request, "workbench")
        self.assertEqual(answer["previous"]["state"], "cancelled")
        self.assertEqual(len(self.service.recent()), 1)
        self.assertEqual(self.service.request(request)["state"], "cancelled")
        with self.assertRaises(Problem):
            self.service.request(dict(request, restart_from=first["id"]))
        second = self.service.local_batch(request, "workbench", answer["restart_from"])
        self.assertNotEqual(first["id"], second["id"])
        self.assertEqual(self.service.local_batch(request, "workbench", first["id"]), second)
        other = Service(self.path, self.target, "again")
        current = dict(request, session="again")
        self.assertEqual(other.local_batch(current, "workbench")["id"], second["id"])
        other.clean(other.cancel(second))
        prompt = other.local_batch(current, "workbench")
        self.assertIsNone(prompt["previous"])
        self.assertEqual(prompt["restart_from"], second["id"])
        with self.assertRaises(Problem):
            other.request(dict(current, id=second["id"]))
        third = other.local_batch(current, "workbench", second["id"])
        self.assertNotIn(third["id"], (first["id"], second["id"]))
        result, _ = other.commit(third)
        self.assertEqual(other.local_batch(current, "workbench")["state"], "done")
        self.target.notes.clear()
        missing = other.local_batch(current, "workbench")
        self.assertEqual(missing["previous"]["id"], result["id"])
        self.assertEqual(other.request(dict(current, id=third["id"]))["state"], "done")
        self.assertFalse(self.target.notes)
        self.assertEqual(other.local_batch(current, "workbench", third["id"])["state"], "draft")
        self.assertFalse(self.target.notes)

    def test_preferences_do_not_leave_copies_in_past_task_bodies(self):
        self.service.save_defaults(dict(known="private-known", budget=3, level="advanced"), "private-guidance")
        self.req["preferences"] = dict(language="private-language", level="beginner")
        view = self.service.request(self.req)
        self.assertEqual(view["preferences"], dict(level="beginner", budget=3))
        self.assertEqual(self.service.profile()["level"], "advanced")
        self.service.save_defaults({}, "")
        self.assertFalse(self.service.profile())
        self.assertFalse(self.service.preferences())
        with self.service._transaction() as db:
            body, = db.execute("select body from tasks").fetchone()
            self.assertNotIn("private-", body)
        self.assertNotIn("private-", str(Service.public(dict(view, preferences=dict(known="private-old")))))
        self.assertEqual(self.service.recent(), [(view["id"], "draft", view["goal"])])
        self.target.identity = "other collection"
        self.assertEqual(self.service.recent(), [])

    def test_display_required_rejects_incompatible_templates_before_submitting(self):
        from types import SimpleNamespace
        protected = dict(self.req, require_display=True)
        self.target.plan = SimpleNamespace(kind="reverse", warnings=("本模板不会显示来源。",))
        with self.assertRaisesRegex(Problem, "来源|显示"):
            self.service.request(protected)
        self.assertFalse(self.service.recent())
        del self.target.plan
        self.assertEqual(self.service.request(protected)["preview_cards"], 1)

    def test_no_agent_approval_or_forged_source(self):
        for change in (dict(confirmed=True), dict(op="approve"), dict(session="other"),
                       dict(source="nothing"), dict(source=""), dict(method="unknown")):
            with self.assertRaises(Problem):
                self.service.request(dict(self.req, **change))
        self.assertFalse(self.target.notes)

    def test_revision_cas_and_replay_after_restart(self):
        draft = self.service.request(self.req)
        self.assertEqual(draft["state"], "draft")
        self.assertNotIn("正文", json.dumps(draft, ensure_ascii=False))
        self.assertNotIn("正文".encode(), self.path.read_bytes())
        other = Service(self.path, self.target, "live")
        change = dict(op="revise", session="live", id=draft["id"], version=1,
                      changes=[dict(id="one", back="重新获取")])
        updated = other.request(change)
        self.assertEqual(updated["version"], 2)
        with self.assertRaises(Problem):
            self.service.commit(draft)
        with self.assertRaises(Problem):
            self.service.request(change)
        self.assertEqual(self.service.request(self.req)["items"][0]["back"], "重新获取")
        self.assertFalse(self.target.notes)
        done, _ = self.service.commit(updated)
        self.assertEqual(done["counts"]["created"], 1)
        self.assertEqual(done["items"][0]["card_ids"], [201])
        self.assertEqual(other.request(self.req)["state"], "done")
        self.assertEqual(len(self.target.notes), 1)
        with self.assertRaises(Problem):
            other.request(dict(self.req, goal="不同"))
        self.service.clean(done)
        with self.assertRaises(Problem):
            other.request(self.req)

    def test_cancel_duplicate_and_target_change(self):
        draft = self.service.request(self.req)
        self.target.signature = "v2"
        with self.assertRaises(Problem):
            self.service.commit(draft)
        self.target.signature = "v1"
        self.target.duplicates = {"缓存丢失怎么办？"}
        with self.assertRaises(Problem):
            self.service.commit(draft)
        self.service.cancel(draft)
        with self.assertRaises(Problem):
            self.service.commit(draft)
        self.assertFalse(self.target.notes)

    def test_ambiguous_after_insert_never_recreates(self):
        create = self.target.create

        def crash(card):
            create(card)
            raise SystemExit()

        self.target.create = crash
        draft = self.service.request(self.req)
        with self.assertRaises(SystemExit):
            self.service.commit(draft)
        other = Service(self.path, self.target, "live")
        recovered = other.request(self.req)
        self.assertEqual(recovered["state"], "done")
        self.assertEqual(recovered["items"][0]["note_id"], 101)
        self.target.notes.clear()
        after_removal = other.request(self.req)
        self.assertEqual(after_removal["state"], "done")
        self.assertEqual(after_removal["items"][0]["current"]["state"], "removed")
        self.assertEqual(after_removal["search"], "")
        self.assertFalse(self.target.notes)

    def test_script_sound_and_unknown_media_rejected(self):
        for bad in (r"\(\href{file:x}{click}\)", "[sound:demo.mp3]", "[latex]x[/latex]"):
            self.req["items"][0]["back"] = bad
            with self.assertRaises(Problem):
                self.service.request(self.req)
        with self.assertRaises(ValueError):
            validate_png(base64.b64encode(b"not a png").decode())

    def test_advisory_compares_answer_to_actual_quote(self):
        source = "The capital of France is Paris."
        self.req["source"] = source
        self.req["items"][0].update(front="What is the capital of France?",
                                     back="The capital of France is Berlin.", quote=source)
        result = self.service.request(self.req)
        self.assertTrue(result["items"][0]["warnings"])
        self.assertFalse(self.target.notes)

    def test_occurrence_must_match_and_ambiguous_quotes_are_labelled(self):
        self.req["source"] = "缓存可以重取。\r\n缓存可以重取。"
        initial = self.service.request(self.req)
        self.assertIn("多处匹配", initial["items"][0]["locator"])
        card = self.req["items"][0]
        with self.assertRaises(Problem):
            self.service.request(dict(self.req, id="other_001", items=[dict(card, offset=4)]))
        second = self.service.request(dict(self.req, id="other_001", items=[dict(card, offset=8)]))
        self.assertIn("第 2 行", second["items"][0]["locator"])
