"""Real stdio clients, temporary authenticated bridge, no Anki Desktop or personal profile."""

import asyncio
import base64
import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

from scripts.check_mcp_env import require_sdk

from ankiforge_ai.agent.service import Problem, Service
from ankiforge_ai.agent.transport import Bridge
from tests.agent.test_agent_service import Target, submission

SERVER = Path(__file__).resolve().parents[2] / "skills/ankiforge/scripts/forge_mcp.py"


@unittest.skipUnless(importlib.util.find_spec("mcp"), "Run in the separate MCP environment")
class McpTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        require_sdk()

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.link = self.root / "测试" / "link.json"
        self.calls = []
        self.target = Target()
        self.service = Service(self.root / "test.db", self.target, "live")
        self.bridge = Bridge(self.link, self.dispatch)
        self.bridge.start()
        self.addCleanup(self.bridge.close)

    def dispatch(self, req):
        self.calls.append(req)
        if req["op"] == "capabilities":
            return {"session": "live", "operations": ["submit", "revise", "status"]}
        if req["op"] == "search":
            return {"error": "请先授权牌组"}
        if req["op"] == "open" or req.get("id") == "image_01":
            return {"received": req["op"]}
        try:
            return Service.public(self.service.request(req, wire=True), req)
        except Problem as exc:
            return {"error": str(exc)}

    def call(self, requests=None, **kwargs):
        from scripts.check_mcp_client import check
        return asyncio.run(check(self.link, requests, **kwargs))

    def server_cli(self, *args):
        return subprocess.run([sys.executable, str(SERVER), "--link", str(self.link), *args],
                              timeout=20, capture_output=True, env=dict(os.environ, PYTHONUTF8="1"))

    def test_official_client_draft_revision_conflict_and_reconnect(self):
        self.assertEqual(set(self.call()["tools"]),
                         {"capabilities", "submit", "revise", "status", "open", "search", "review", "project"})
        req = submission()
        lookup = dict(id=req["id"], session=req["session"])
        edit = dict(lookup, op="revise", version=1, changes=[{"id": "one", "back": "重新获取"}])
        stale = dict(edit, changes=[{"id": "one", "back": "过时的答案"}])
        caps, draft, changed, conflict, replay = self.call(
            [{"op": "capabilities"}, req, edit, stale, req])
        self.assertEqual(caps["session"], "live")
        self.assertEqual(draft["version"], 1)
        self.assertEqual(changed["version"], 2)
        self.assertIn("error", conflict)
        self.assertEqual(replay["items"][0]["back"], "重新获取")
        self.assertNotIn("marker", replay["items"][0])
        self.assertFalse(self.target.notes)
        status = dict(lookup, op="status")
        self.assertEqual(self.call(status)["state"], "draft")
        # Fixture-only approval using the fake target. No MCP operation can do this.
        self.service.commit(self.service.request(status))
        done, retried = self.call([status, req])
        self.assertEqual(done["state"], "done")
        self.assertEqual(done["items"][0]["card_ids"], [201])
        self.assertEqual(retried["items"][0]["note_id"], 101)
        self.assertEqual(len(self.target.notes), 1)

    def test_staged_review_returns_only_explicitly_released_image_and_no_approval(self):
        from ankiforge_ai.agent.review import Handoff
        from tests.agent.test_agent_recovery import _pixel
        req = submission()
        pic = _pixel(bytes([200, 0, 0]))
        req["items"][0].update(png=pic, evidence=[
            dict(kind="image", locator="标记", roi=dict(x=1, y=2, w=10, h=100))])
        for k in ("quote", "locator"):
            req["items"][0].pop(k, None)
        task = self.service.request(req, origin="workbench")
        self.service._review_grant = Handoff(task, "live", pictures=True)
        review = dict(op="review", id=req["id"], session="live", version=1)
        prepare = dict(review, action="prepare", only=["one"])
        image = dict(review, action="image", item_id="one")
        compare = dict(review, action="compare", method="separate_context", answers=[
            dict(id="one", independent_answer="红", image_seen=True, text_access="none")])
        parts = []
        wrong, prep, info, compared = self.call([dict(prepare, verified=True), prepare, image, compare],
                                               on_image=parts.append)
        self.assertIn("error", wrong)
        self.assertEqual(len(self.calls), 3)
        self.assertNotIn("back", prep["questions"][0])
        self.assertNotIn(pic, str(info))
        self.assertEqual((parts[0].mimeType, parts[0].data), ("image/png", pic))
        self.assertEqual(compared["candidates"][0]["back"], "重取")
        report = dict(id="one", decision="revise", category="off_topic", reason="答非所问",
                      evidence="图中的标记", suggestion="根据图提问并作答")
        record = dict(review, action="record", comparison=compared["comparison"],
                      reports=[report], defer_open=True)
        patched = dict(review, version=2, op="revise", review_fix=True, defer_open=True,
                       changes=[dict(id="one", front="标记什么颜色？", back="红色")])
        bad, recorded, changed, expired, invalid = self.call([
            dict(record, reports=[dict(report, approved=True)]), record, patched,
            dict(image, version=3), dict(image, version=3, include_source=True)])
        self.assertEqual(bad["error"], "invalid_request")
        self.assertEqual(recorded["items"][0]["review"]["record"]["decision"], "revise")
        self.assertEqual(changed["items"][0]["review"]["state"], "stale")
        self.assertIn("未开放", expired["error"])
        self.assertEqual(invalid["error"], "invalid_request")
        self.assertFalse(self.target.notes)

    def test_no_approval_or_parameter_smuggling(self):
        req = submission()
        private = "PRIVATE_INPUT"
        invalid = [dict(req, confirmed=True), dict(req, op="approve"),
                   dict(req, items=[dict(req["items"][0], approved=True)]),
                   dict(req, method=private), dict(op="search", session="live", deck_id=1,
                                                 query="abc", limit=11)]
        results = self.call(invalid)
        self.assertTrue(all("error" in row for row in results))
        self.assertNotIn(private, str(results))
        self.assertFalse(self.calls)

    def test_forward_scope_and_open_preserve_backend_feedback(self):
        query = dict(op="search", session="live", deck_id=1, query="缓存", offset=5, limit=5)
        show = dict(op="open", session="live", id="task_0001")
        result = self.call([query, show])
        self.assertEqual(result, [{"error": "请先授权牌组"}, {"received": "open"}])
        self.assertEqual(self.calls, [query, show])

    def test_partial_note_update_preferences_and_mask_arguments(self):
        update = submission()
        del update["source"]
        update.update(id="image_01", preferences=dict(level="beginner", budget=None,
                      detail="short", direction="recall", known="", focus="", visual="", language="中文"),
                      items=[dict(id="one", note_id=101, revision="a"*64, back="只改这一处")])
        rect = dict(x=300, y=0, w=700, h=1000)
        mask = dict(op="revise", session="live", id="image_01", version=1,
                    changes=[dict(id="one", occlusions=[rect])])
        bad = dict(mask, changes=[dict(id="one", occlusions=[dict(rect, w=0)])])
        remove = dict(update, items=[dict(update["items"][0], image=None)])
        results = self.call([update, mask, remove, bad, dict(update, preferences={"budget": 31})])
        self.assertEqual(self.calls, [update, mask, remove])
        self.assertEqual(results[:3], [{"received": "submit"}, {"received": "revise"}, {"received": "submit"}])
        self.assertEqual([r["error"] for r in results[3:]], ["invalid_request", "invalid_request"])

    def test_image_filename_scope_and_redaction(self):
        images = self.root / "图片"
        images.mkdir()
        blob = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQ"
                                "VR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=")
        (images / "示意图.png").write_bytes(blob)
        (self.root / "private.png").write_bytes(blob)

        def edit(name):
            return dict(op="revise", session="live", id="image_01", version=1,
                        changes=[dict(id="one", image_file=name, caption="示意")])

        success, rejected = self.call([edit("示意图.png"), edit("../private.png")], images=images)
        self.assertEqual(success, {"received": "revise"})
        self.assertIn("error", rejected)
        self.assertNotIn("private", str(rejected))
        self.assertIn("error", self.call(edit("示意图.png")))
        self.assertEqual(len(self.calls), 1)
        row = self.calls[0]["changes"][0]
        self.assertNotIn("image_file", row)
        self.assertEqual(base64.b64decode(row["image"]), blob)

    def test_update_limit_counts_existing_notes_not_total_entries(self):
        rows = [dict(id=str(i), note_id=100 + i, revision="a"*64, back="修改") for i in range(11)]
        new = [dict(id=f"n{i}", front="新增", back="回答", locator="示例", quote="文") for i in range(20)]
        mixed = dict(submission(), id="image_01", items=rows[:10] + new)
        ok, too_many = self.call([mixed, dict(mixed, items=rows)])
        self.assertEqual(ok, {"received": "submit"})
        self.assertEqual(too_many["error"], "invalid_request")
        self.assertIn("10", too_many["hint"])
        self.assertEqual(self.calls, [mixed])

    def test_image_only_reference_is_distinct_from_unverified_text(self):
        req = submission()
        del req["source"]
        ref = dict(kind="image", locator="图中部")
        basic = dict(id="one", front="看标记，横轴是哪一物理量？", back="时间", image="AA==")
        valid = dict(req, id="image_01", items=[dict(basic, evidence=[ref])])
        mixed = dict(valid, items=[dict(basic, evidence=[dict(ref, quote="unsupported")])])
        self.assertEqual(self.call(valid), dict(received="submit"))
        rejected = self.call(mixed)
        self.assertEqual(rejected["error"], "invalid_request")
        self.assertIn("items.0.evidence.0", rejected["hint"])
        self.assertNotIn("unsupported", str(rejected))
        self.assertEqual(self.calls, [valid])

    def test_first_run_no_secrets_and_offline_hint(self):
        config = json.loads(self.server_cli("--config", "json").stdout)["mcpServers"]["ankiforge"]
        self.assertEqual(config["command"], sys.executable)
        self.assertEqual(config["args"], [str(SERVER), "--link", str(self.link)])
        self.assertFalse(self.calls)
        doctor = self.server_cli("--doctor")
        self.assertEqual(doctor.returncode, 0)
        self.assertNotIn(b"live", doctor.stdout)
        self.bridge.close()
        self.assertNotEqual(self.server_cli("--doctor").returncode, 0)
        reply = self.call({"op": "capabilities"})
        self.assertEqual(reply["error"], "connection_failed")
        self.assertIn("status", reply["hint"])

    if os.environ.get("ANKIFORGE_TEST_INSPECTOR"):
        def test_inspector_cli(self):
            config = self.root / "inspector.json"
            config.write_bytes(self.server_cli("--config", "json").stdout)
            env = dict(os.environ, MCP_INSPECTOR_SECRET_STORE="memory", MCP_CATALOG_PATH=str(config))

            def inspect(method, *args):
                proc = subprocess.run(
                    [os.environ.get("ANKIFORGE_TEST_NODE", "node"), env["ANKIFORGE_TEST_INSPECTOR"],
                     "--cli", "--config", str(config), "--server", "ankiforge", "--method", method, *args],
                    timeout=45, capture_output=True, env=env, check=True)
                return json.loads(proc.stdout)

            def invoke(op, **fields):
                args = [f"{k}={v if isinstance(v, str) else json.dumps(v)}" for k, v in fields.items()]
                output = inspect("tools/call", "--tool-name", op, *(["--tool-arg", *args] if args else []))
                self.assertFalse(output["isError"])
                return output["structuredContent"]

            self.assertEqual(len(inspect("tools/list")["tools"]), 8)
            self.assertEqual(invoke("capabilities")["session"], "live")
            first = invoke(**submission())
            lookup = dict(id=first["id"], session="live")
            changed = invoke("revise", **lookup, version=first["version"],
                             changes=[dict(id="one", back="重新取回")])
            self.assertEqual(changed["version"], 2)
            self.assertEqual(invoke("status", **lookup)["items"][0]["back"], "重新取回")
            self.assertFalse(self.target.notes)
