"""A supplied image can be evidence by itself, without inventing a quotation."""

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


class ImageEvidence(unittest.TestCase):
    def setUp(self):
        root = TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.svc = Service(Path(root.name) / "task.sqlite3", Target(), "live")
        self.pic = _pixel(bytes([200, 0, 0]))
        self.req = submission()
        del self.req["source"]
        self.ref = dict(kind="image", locator="图 A 左侧")
        self.item = dict(id="one", png=self.pic, evidence=[self.ref], front="是什么颜色？", back="红色")
        self.req.update(method="visual", items=[self.item])
        self.change = dict(session="live", op="revise", id=self.req["id"], version=1)

    def test_image_is_bound_not_a_claim_of_understanding(self):
        draft = self.svc.request(self.req)
        item, = draft["items"]
        ref, = item["evidence"]
        sha = hashlib.sha256(base64.b64decode(self.pic)).hexdigest()
        self.assertEqual(ref["version"], sha)
        self.assertEqual(ref["quote"], "")
        self.assertIn(sha[:12], item["answer_html"])
        self.assertEqual(item["assessment"]["facts"]["status"], "review")
        self.assertNotEqual(item["assessment"]["source"]["status"], "missing")
        self.assertNotIn(self.pic, str(Service.public(draft)))
        self.assertIn("未检查图像内容", "".join(item["warnings"]))
        revised = self.svc.request(dict(self.change, changes=[dict(id="one", locator="图 A 左上角")]))
        self.assertEqual(revised["items"][0]["evidence"][0]["version"], sha)
        self.assertIn("左上角", revised["items"][0]["answer_html"])
        with self.assertRaises(Problem):
            self.svc.commit(draft)

    def test_changed_image_is_never_merged_with_a_locator_for_another_version(self):
        draft = self.svc.request(self.req)
        local = dict(draft["items"][0])
        local["evidence"] = [dict(local["evidence"][0], locator="图 A 正中")]
        pending = local_delta(draft, [local])
        other = _pixel(bytes([0, 200, 0]))
        with patch("ankiforge_ai.agent.inputs.normalize_image", side_effect=lambda x: x):
            with self.assertRaisesRegex(Problem, "图证"):
                self.svc.request(dict(self.change, changes=[dict(id="one", image=other)]))
            remote = self.svc.request(dict(self.change, changes=[dict(
                id="one", image=other, locator="图 B", back="绿色")]))
            rows, conflicts = rebase(remote, pending)
            self.assertEqual([op["field"] for op in conflicts], ["media"])
            self.assertEqual(rebase(remote, local_delta(remote, rows, conflicts)), (rows, conflicts))
            self.assertEqual(rows[0]["png"], other)
            choose_local(rows[0], conflicts[0])
            self.assertEqual(rows[0]["png"], self.pic)
            self.assertEqual(rows[0]["back"], "绿色")
            updated = self.svc.request(dict(self.change, version=2, changes=patches(remote, rows)), origin="editor")
        saved = updated["items"][0]["evidence"][0]
        self.assertEqual(saved["locator"], "图 A 正中")
        self.assertEqual(saved["version"], draft["items"][0]["evidence"][0]["version"])

    def test_replacing_picture_requires_caption_and_masks_to_be_reconsidered(self):
        box = dict(x=40, y=120, w=40, h=85)
        item = dict(self.item, caption="旧图注", occlusions=[box])
        from ankiforge_ai.agent.inputs import new_cards, revise
        task = dict(version=1, items=new_cards(dict(self.req, items=[item])))
        change = dict(id="one", image=_pixel(bytes([255, 0, 90])), locator="图 B")
        with patch("ankiforge_ai.agent.inputs.normalize_image", side_effect=lambda x: x):
            from copy import deepcopy
            for addition, reason in ((dict(occlusions=[box]), "图注"), (dict(caption=""), "遮挡")):
                with self.assertRaisesRegex(Problem, reason):
                    revise(deepcopy(task), dict(changes=[dict(change, **addition)]))
            rows = [dict(task["items"][0], png=change["image"])]
            cmd = patches(task, rows)
            self.assertEqual(cmd[0]["occlusions"], [box])
            self.assertEqual(cmd[0]["caption"], "旧图注")
            revise(task, dict(changes=cmd), "editor")
        self.assertEqual(task["version"], 2)

    def test_unbound_image_and_fabricated_text_are_not_admissible(self):
        missing = dict(self.item)
        del missing["png"]
        for item in (missing, dict(self.item, evidence=[dict(self.ref, quote="红色")]),
                     dict(self.item, evidence=[dict(self.ref, offset=1)]),
                     dict(self.item, evidence=[dict(self.ref, kind="quote")]),
                     dict(self.item, evidence=[dict(self.ref, locator="C:/private")])):
            with self.assertRaises(Problem):
                self.svc.request(dict(self.req, items=[item]))

    def test_mixed_text_and_image_keep_separate_provenance(self):
        text = dict(quote="深红色。", locator="颜色说明")
        self.req.update(source="记录：深红色。")
        self.item.update(evidence=[self.ref, text])
        draft = self.svc.request(self.req)
        item, = draft["items"]
        refs = item["evidence"]
        self.assertNotEqual(refs[0]["version"], refs[1]["version"])
        with self.assertRaisesRegex(Problem, "随卡图片"):
            self.svc.request(dict(self.change, changes=[dict(id="one", image=None)]))
        row = dict(item, evidence=[refs[1]])
        row.pop("png")
        adjusted = self.svc.request(dict(self.change, changes=patches(draft, [row])), origin="editor")
        self.assertEqual(adjusted["items"][0]["evidence"], [refs[1]])
        self.assertNotIn("<img", adjusted["items"][0]["question_html"])
