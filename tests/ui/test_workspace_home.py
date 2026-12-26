"""A local prompt can orient the learner. It must not disclose the answer."""
from pathlib import Path
import tempfile
import unittest

from ankiforge_ai.agent import edits
from ankiforge_ai.agent.service import Service
from tests.agent.test_agent_service import submission
from tests.agent.test_course_guidance import Classroom


class Opening(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "draft.sqlite"
        self.s = Service(self.path, Classroom(), "live")

    def opening(self):
        return self.s.workspace(headline=True)["opening"].get("text", "")

    def test_local_selected_face_only(self):
        raw = submission()
        raw["items"].append(dict(raw["items"][0], id="two", front="备份的用途是什么？", back="恢复"))
        task = self.s.request(raw)
        self.assertNotIn("opening", self.s.workspace())
        self.assertEqual(self.opening(), "缓存丢失怎么办？")
        row = task["items"][1]
        buffer = edits.local_delta(task, [dict(row, front="这一步能恢复什么？", back="只在本地")])
        buffer.update(trial=dict(cursor="two/0", total=2, position=2, active_seen=0, active_revisit=0))
        def save():
            edits.checkpoint(self.path, task["id"], self.s.target.identity, buffer)
        save()
        self.assertEqual(self.opening(), "这一步能恢复什么？")
        self.assertNotIn("这一步", str(self.s.request(dict(op="status", session="live", id=task["id"]), wire=True)))
        buffer["trial"]["cursor"] = "two/1"
        save()
        self.assertFalse(self.opening())
        buffer["trial"]["cursor"] = "two/0"
        buffer["edits"] = edits.local_delta(task, [dict(row, selected=False)])["edits"]
        save()
        self.assertFalse(self.opening())
        buffer["trial"]["cursor"] = "one/0"
        buffer["trial"]["active_revisit"] = 1
        save()
        self.assertFalse(self.opening())

    def test_omitted_material_and_other_collection_stay_private(self):
        req = dict(op="project", session="live", id="solo_252", action="create",
                   source="讲义甲，雨量记录。")
        result = self.s.request(req, origin="desktop")
        self.assertIn("雨量记录", self.opening())
        self.s.target.identity = "another"
        self.assertFalse(self.opening())
        self.s.target.identity = "test"
        self.s.request(dict(op="project", action="pause", version=result["version"], id="solo_252",
                            session="live"), origin="desktop")
        self.assertFalse(self.opening())
