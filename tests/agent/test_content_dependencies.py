"""Content can be internally inconsistent even with individually valid references."""
import base64
import hashlib
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from ankiforge_ai.agent.edits import choose_local, local_delta, patches, rebase
from ankiforge_ai.agent.service import Service, Problem
from tests.agent.test_agent_recovery import _pixel
from tests.agent.test_agent_service import Target, submission


class DependentContent(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.svc = Service(Path(folder.name) / "draft.db", Target(), "live")
        self.req = submission()
        self.red = _pixel(bytes([200, 0, 0]))
        self.green = _pixel(bytes([0, 200, 0]))
        self.visual = dict(self.req, method="visual", items=[
            dict(id="one", png=self.red, evidence=[dict(kind="image", locator="图 A 左侧")],
                 front="标记是什么颜色？", back="红色")])
        self.change = dict(session="live", op="revise", id=self.req["id"], version=1)
        self.status = dict(session="live", op="status", id=self.req["id"])

    def test_local_red_and_remote_green_answer_have_a_specific_durable_recheck(self):
        original = self.svc.request(self.visual)
        local = dict(original["items"][0])
        local["evidence"] = [dict(local["evidence"][0], locator="图 A 正中")]
        pending = local_delta(original, [local])
        # Fixtures are already decoded PNGs; the separate desktop test uses the Qt codec.
        with patch("ankiforge_ai.agent.inputs.normalize_image", side_effect=lambda p: p):
            incoming = self.svc.request(dict(self.change, changes=[
                dict(id="one", image=self.green, locator="图 B", back="绿色")]))
            merged, conflicts = rebase(incoming, pending)
            choose_local(merged[0], conflicts[0])
            self.svc.request(dict(self.change, version=2, changes=patches(incoming, merged)), origin="editor")
        svc = Service(self.svc.path, self.svc.target, "live")
        current = svc.request(self.status)
        row, = current["items"]
        self.assertEqual((current["version"], row["png"], row["back"]), (3, self.red, "绿色"))
        self.assertEqual(row["evidence"][0]["locator"], "图 A 正中")
        self.assertEqual(row["evidence"][0]["version"], hashlib.sha256(base64.b64decode(self.red)).hexdigest())
        self.assertEqual(current["problems"], [])
        self.assertIn("review", row)
        self.assertEqual(row["review"]["state"], "stale")
        reason = "".join(row["review"]["reasons"])
        self.assertIn("原图", reason)
        self.assertIn("另一张图", reason)
        self.assertIn("答案", reason)
        # A later selection or another harmless revision must not erase the unresolved risk.
        deselected = svc.request(dict(self.change, version=3, changes=[dict(id="one", selected=False)]))
        self.assertEqual(deselected["items"][0]["review"]["reasons"], row["review"]["reasons"])
        self.assertNotIn(self.red, str(Service.public(deselected)))
        self.assertNotIn(self.green, str(Service.public(deselected)))
        with self.assertRaises(Problem):
            svc.commit(incoming)
        # Repeated non-answer edits, including another region change, and an
        # inconclusive review must preserve the actual cross-version warning.
        for version, change in enumerate((dict(locator="图 A 右侧"), dict(extra="看颜色")), 4):
            v = svc.request(dict(self.change, version=version, changes=[dict(id="one", **change)]))
            self.assertIn("另一张图", v["items"][0]["review"]["reasons"][0])
        cmd = dict(self.change, op="review", version=6)
        observed = svc.request(dict(cmd, action="compare", method="same_session", answers=[
            dict(id="one", independent_answer="没有原图", text_access="none", image_seen=False)]))
        v7 = svc.request(dict(cmd, action="record", comparison=observed["comparison"],
                              reports=[dict(id="one", decision="uncertain", category="uncertain",
                                            reason="看不到原图", evidence="需补图")]))
        self.assertIn("另一张图", v7["items"][0]["review"]["reasons"][0])
        final = svc.request(dict(self.change, version=7, changes=[dict(id="one", back="红色")]))
        self.assertNotIn("另一张图", str(final["items"][0]["review"]))

    def test_conflict_rebased_twice_does_not_resurrect_a_retracted_source(self):
        self.req["items"][0].update(png=self.red, caption="原图注")
        first = self.svc.request(self.req)
        pending = local_delta(first, [dict(first["items"][0], caption="我的图注")])
        rev = dict(self.change, source="暂时新增条件。缓存可以重取。", changes=[
            dict(id="one", caption="他的图注", quote="缓存可以重取。")])
        remote = self.svc.request(rev)
        rows, conflicts = rebase(remote, pending)
        self.assertTrue(conflicts)
        saved = local_delta(remote, rows, conflicts)
        latest = self.svc.request(dict(self.change, version=2, source=self.req["source"], changes=[
            dict(id="one", caption="原图注", quote="缓存可以重取。")]))
        rows, conflicts = rebase(latest, saved)
        self.assertFalse(conflicts)
        self.assertEqual(patches(latest, rows), [dict(id="one", caption="我的图注")])

    def test_restore_keeps_legacy_png_bytes_even_when_encoder_would_change_them(self):
        original = self.svc.request(self.visual)
        with patch("ankiforge_ai.agent.inputs.normalize_image", return_value=self.green):
            remote = self.svc.request(dict(self.change, changes=[
                dict(id="one", image=self.green, locator="图 B", back="绿色")]))
            local = dict(remote["items"][0], png=self.red, evidence=original["items"][0]["evidence"])
            saved = self.svc.request(dict(self.change, version=2,
                                          changes=patches(remote, [local])), origin="editor")
        self.assertEqual(saved["items"][0]["png"], self.red)
        self.assertIn("另一张图", saved["items"][0]["review"]["reasons"][0])

    def test_new_picture_with_still_valid_answer_is_a_prompt_to_compare_not_an_error(self):
        self.visual["items"][0].update(front="标记是否有颜色？", back="有。")
        self.svc.request(self.visual)
        with patch("ankiforge_ai.agent.inputs.normalize_image", side_effect=lambda p: p):
            swapped = self.svc.request(dict(self.change, changes=[
                dict(id="one", image=self.green, locator="图 B")]))
        row, = swapped["items"]
        self.assertFalse(swapped["problems"])
        self.assertIn("review", row)
        self.assertIn("图片", row["review"]["changes"])
        self.assertNotIn("错误", "".join(row["review"]["reasons"]))
        self.assertNotIn("record", row["review"])
        self.assertEqual(row["back"], "有。")
        result, _ = self.svc.commit(swapped)
        self.assertEqual(result["counts"]["created"], 1)

    def test_source_document_version_changes_even_when_the_excerpt_is_identical(self):
        self.svc.request(self.req)
        new = self.svc.request(dict(self.change, source="仅限联网时。缓存可以重取。",
                                    changes=[dict(id="one", quote="缓存可以重取。")]))
        row, = new["items"]
        self.assertIn("review", row)
        self.assertIn("材料", "".join(row["review"]["reasons"]))
        self.assertEqual(row["back"], "重取")
        self.assertEqual(row["review"]["state"], "stale")
        self.assertNotIn("仅限联网时", str(new))

    def test_target_or_question_can_change_independently_of_the_answer(self):
        first = self.svc.request(self.req)
        q = self.svc.request(dict(self.change, changes=[dict(id="one", front="备份丢失怎么办？")]))
        self.assertIn("题面", "".join(q["items"][0].get("review", {}).get("reasons", [])))
        goal = self.svc.request(dict(self.change, version=2, changes=[], goal="练习开放回忆"))
        self.assertEqual(goal["goal"], "练习开放回忆")
        self.assertIn("目标", "".join(goal["items"][0]["review"]["reasons"]))
        self.assertEqual(goal["items"][0]["back"], first["items"][0]["back"])
        with self.assertRaises(Problem):
            self.svc.commit(q)

    def test_unresolved_location_and_goal_survive_a_later_edit_to_extra(self):
        self.svc.request(self.visual)
        self.svc.request(dict(self.change, changes=[dict(id="one", locator="图 A 右侧")],
                              goal="辨析右边的颜色"))
        later = self.svc.request(dict(self.change, version=2, changes=[dict(id="one", extra="看色块")]))
        reasons = "".join(later["items"][0]["review"]["reasons"])
        self.assertIn("图证位置", reasons)
        self.assertIn("目标", reasons)
        self.assertIn("补充", reasons)

    def test_region_coordinates_do_not_survive_a_different_picture_by_accident(self):
        box = dict(x=1, y=5, w=200, h=300)
        self.visual["items"][0]["evidence"][0]["roi"] = box
        v1 = self.svc.request(self.visual)
        note = dict(v1["items"][0], extra="按原图回答")
        patched = patches(v1, [note])
        self.assertEqual(patched, [{"id":"one","extra":"按原图回答"}])
        v2 = self.svc.request(dict(self.change, changes=[dict(id="one", locator="图 A 右下角")]))
        self.assertIn("图证", "".join(v2["items"][0]["review"]["reasons"]))
        self.assertEqual(v2["items"][0]["evidence"][0]["roi"], box)
        with patch("ankiforge_ai.agent.inputs.normalize_image", side_effect=lambda p:p):
            v3 = self.svc.request(dict(self.change, version=2, changes=[
                dict(id="one", image=self.green, locator="图 B")]))
        self.assertNotIn("roi", v3["items"][0]["evidence"][0])
        for bad in (dict(box, w=True), dict(box, h=0), dict(box, x=999), {}, None):
            self.visual["items"][0]["evidence"][0]["roi"] = bad
            with self.subTest(bad=bad), self.assertRaises(Problem):
                self.svc.request(dict(self.visual, id="invalid_region"))
        with self.assertRaises(Problem):
            self.svc.request(dict(self.req, id="text_region", items=[dict(
                id="a", front="问", back="答", evidence=[dict(quote="缓存可以重取。", locator="例", roi=box)])]))
