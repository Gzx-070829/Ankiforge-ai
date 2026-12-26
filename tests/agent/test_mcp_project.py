"""Actual MCP stdio client and strict schemas, temporary bridge, no real library."""
from __future__ import annotations

import asyncio
import base64
import importlib.util
from pathlib import Path
import sys
import tempfile
import unittest

from scripts.check_mcp_env import require_sdk
from unittest.mock import patch

from ankiforge_ai.agent.service import Problem, Service
from ankiforge_ai.agent.transport import Bridge
from tests.agent.test_agent_recovery import _pixel
from tests.agent.test_agent_service import Target


@unittest.skipUnless(importlib.util.find_spec("mcp"), "Use the separate MCP environment")
class ProjectProtocol(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        require_sdk()

    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.dir = Path(root.name)
        self.link = self.dir / "connection" / "link.json"
        self.calls = []
        self.target = Target()
        self.service = Service(self.dir / "project.db", self.target, "live")
        self.bridge = Bridge(self.link, self.dispatch)
        self.bridge.start()
        self.addCleanup(self.bridge.close)
        self.base = dict(op="project", session="live", id="project_020")

    def dispatch(self, req):
        self.calls.append(req)
        try:
            return Service.public(self.service.request(req, wire=True), req)
        except Problem as exc:
            return {"error": str(exc)}

    def call(self, reqs, **kwargs):
        from scripts.check_mcp_client import check
        return asyncio.run(check(self.link, reqs, **kwargs))

    def test_project_to_checked_draft_and_filtered_reply(self):
        source = "复习室预约开始后满十分钟仍未签到才会取消。"
        created = self.call(dict(self.base, action="create", source=source, budget=1))
        section = created["sections"][0]["id"]
        plan = dict(id="point", section=section, title="取消条件", practice="条件判断", why="辨认必要前提")
        check = dict(id="one", decision="keep", category="correct", reason="保留起点和未签到前提。",
                     text_access="full", image_seen=False)
        batch = "pilot_020"
        statuses = dict(session="live", id=batch)
        passage, planned, draft, reviewed, result = self.call([
            dict(self.base, action="read", section=section, version=1),
            dict(self.base, action="plan", plan=[plan], version=1),
            dict(self.base, action="draft", batch=batch, version=2, checks=[check], compact=True,
                 defer_open=True, require_display=True, deck_id=1, model_id=2, items=[dict(
                     id="one", point="point", front="复习室预约何时自动取消？",
                     back="预约开始后满十分钟仍未签到时。", refs=[dict(section=section, quote=source)])]),
            dict(statuses, op="review", action="quick", version=1, checks=[check], compact=True),
            dict(statuses, op="status", only=["one"])])
        self.assertIn(source, passage["text"])
        self.assertEqual(planned["plan"][0]["why"], plan["why"])
        self.assertNotIn("front", draft["items"][0])
        self.assertEqual(reviewed["version"], 2)
        self.assertEqual(result["items"][0]["check"]["reason"], check["reason"])
        self.assertFalse(self.target.notes)

    def test_short_material_combines_reads_and_checked_first_draft(self):
        p = self.call(dict(self.base, action="create", source="## 甲\n先登记。\n## 乙\n后领取。", budget=1))
        a, b = [s["id"] for s in p["sections"]]
        read, first, coverage = self.call([
            dict(self.base, action="read", sections=[a, b], version=1),
            dict(self.base, action="draft", batch="pilot_group", version=1, compact=True, deck_id=1, model_id=2,
                 plan=[dict(id="point", section=a, also=[b], title="预约", practice="步骤", why="有先后")],
                 items=[dict(id="collect", point="point", front="领取前做什么？", back="登记。",
                             refs=[dict(section=a, quote="先登记。"), dict(section=b, quote="后领取。")])]),
            dict(self.base, action="coverage", version=2)])
        self.assertEqual(len(read["sections"]), 2)
        self.assertEqual(first["preview_cards"], 1)
        self.assertEqual(coverage["items"][0]["front"], "领取前做什么？")

    def test_rejects_native_actions_and_overbroad_parameters_before_bridge(self):
        image = dict(self.base, action="create", image_file="private.png")
        bad = [dict(self.base, action=op, version=1) for op in ("share", "revoke", "clean", "approve")]
        bad.extend(dict(self.base, action="create", source="test", **{k: "private"})
                   for k in ("course", "selected", "document", "file", "reference", "path", "allowed_deck"))
        bad += [dict(self.base, action="create"), dict(image, source="x"), dict(image, image="other"),
                dict(self.base, action="feedback", note_id=1), dict(self.base, action="selection", ids=["x"]),
                dict(self.base, action="change", version=1, selected=["one"]),
                dict(self.base, action="status", version=1), dict(self.base, action="pause"),
                dict(self.base, action="status", known_versions={"private": []}),
                dict(self.base, action="image"), dict(self.base, action="append", version=1),
                dict(self.base, action="retry", version=1, points=[]),
                dict(self.base, action="fail", version=1, points=["a"]),
                dict(self.base, action="coverage", limit=41),
                dict(self.base, action="draft", items=[], version=1),
                dict(self.base, op="review", action="quick", version=1, checks=[], confirmed=True)]
        bad.append(dict(self.base, action="create", source="test", preferences={"exclude":"private"}))
        errors = self.call(bad)
        self.assertIn("exclude", errors[-1]["hint"])
        self.assertIn("顶层", errors[-1]["hint"])
        self.assertTrue(all(r.get("error") == "invalid_request" for r in errors), errors)
        self.assertNotIn("private", str(errors))
        self.assertFalse(self.calls)

    def test_native_feedback_and_batch_selection_tickets(self):
        from ankiforge_ai.agent import feedback
        from ankiforge_ai.agent.collection import fields
        from tests.agent.test_review_feedback import Target as Library

        library = Library()
        library.deck_id = 7
        library.normalize = False
        library.rendered_fields = lambda row: fields(row, plan=library.plan)
        library._note = library.rendered_fields
        library._ordinals = lambda note, row: [0]
        library.existing = lambda rows, **kwargs: set()
        library.preview = self.target.preview
        self.service = Service(self.dir / "selected.db", library, "live", lambda: 7)
        ticket = feedback.issue(self.service, [1], "题意不清")
        query = dict(self.base, action="feedback", id=ticket["id"])
        source = self.call(query)
        selected, = source["selected"]
        self.assertEqual(selected["note_id"], 1)
        self.assertNotIn("Q2", str(source))
        item = dict(id="one", note_id=1, revision=selected["revision"], front="这项练习要回答什么？")
        check = dict(id="one", decision="uncertain", category="uncertain", reason="只能看到摘录。",
                     uncovered="原文不足，待核对。", text_access="excerpt", image_seen=False)
        task = dict(session="live", id="selected_020")
        submit = dict(task, op="submit", deck_id=7, model_id=9, method="concept", goal="明确提问",
                      items=[item], checks=[check], feedback=ticket["id"], defer_open=True, compact=True)
        draft, spent = self.call([submit, query])
        self.assertEqual(draft["items"][0]["check"]["decision"], "uncertain")
        self.assertIn("error", spent)
        shown = self.service.request(dict(task, op="status"))
        waiting = self.service.issue_batch(shown, ["one"], "shorten", "仅缩短问题")
        read = dict(task, op="project", action="selection")
        old, selection = self.call([dict(read, version=shown["version"]), dict(read, version=waiting["version"])])
        self.assertIn("error", old)
        self.assertNotIn("selected", old)
        self.assertEqual(selection["version"], waiting["version"])
        change = dict(task, op="revise", version=selection["version"], selection=selection["selection"],
                      changes=[dict(id="one", front="练习要求是什么？")], compact=True, defer_open=True)
        refused, revised, result = self.call([dict(change, selection="edit_expired"), change,
                                              dict(task, op="open", only=["one"])])
        self.assertIn("error", refused)
        self.assertEqual(revised["version"], selection["version"] + 1)
        self.assertEqual(result["items"][0]["front"], "练习要求是什么？")
        self.assertEqual(library.notes[1].fields[0], "Q1")

    def test_project_image_is_one_native_block_without_base64_in_text(self):
        pic = _pixel(bytes([130, 64, 24]))
        images = self.dir / "images"
        images.mkdir()
        (images / "示意图.png").write_bytes(base64.b64decode(pic))
        blocks = []
        with patch("ankiforge_ai.agent.images.normalize_image", side_effect=lambda data: data):
            created = self.call(dict(self.base, action="create", image_file="示意图.png"), images=images)
            info = self.call(dict(self.base, action="image", version=1, section=created["sections"][0]["id"]),
                             on_image=blocks.append)
        self.assertNotIn("image_file", self.calls[0])
        self.assertEqual(self.calls[0]["image"], pic)
        self.assertNotIn(pic, str(info))
        self.assertEqual([(b.mimeType, b.data) for b in blocks], [("image/png", pic)])

    def test_valid_discriminators_and_bounded_shapes(self):
        from jsonschema import Draft202012Validator
        scripts = Path(__file__).resolve().parents[2] / "skills/ankiforge/scripts"
        with patch.object(sys, "path", [str(scripts), *sys.path]):
            import forge_mcp
        schemas = forge_mcp.schemas()
        validators = {k: Draft202012Validator(s) for k, (_, s) in schemas.items()}
        for validator in validators.values():
            Draft202012Validator.check_schema(validator.schema)
        args = dict(session="live", id="project_020")
        self.assertFalse(validators["project"].is_valid(dict(args, action="selection")))
        validators["project"].validate(dict(args, action="selection", version=3))
        for action in ("feedback", "coverage", "status"):
            validators["project"].validate(dict(args, action=action))
        for action in ("pause", "resume", "retry"):
            validators["project"].validate(dict(args, action=action, version=3))
        validators["project"].validate(dict(args, action="fail", version=3, points=["p"], error="原因"))
        validators["project"].validate(dict(args, action="append", version=1, image_file="x.png"))
        validators["project"].validate(dict(args, action="change", version=1, exclude="略过", budget=40))
        validators["open"].validate(dict(args, compact=True, only=["p"]))
        validators["revise"].validate(dict(args, version=1, selection="edit_abc123", compact=True,
                                          changes=[dict(id="p", front="new")]))
        self.assertFalse(validators["revise"].is_valid(dict(args, version=1, selection="edit_abc123",
                                                           changes=[dict(id="p", extra="private")])))
        self.assertFalse(validators["submit"].is_valid(dict(args, method="concept", deck_id=1, model_id=2,
                                                           feedback="fb_abc123", goal="x", items=[
                                                               dict(id="p", front="新卡", back="否")])))
