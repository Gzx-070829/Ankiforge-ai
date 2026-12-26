"""Evidence transformations. Only training material is used in archived traces."""
import json
import unittest

from scripts.compat import review_evidence as experiment


class TestLearningEvidence(unittest.TestCase):
    def setUp(self):
        self.row = dict(id="card", front="问", back="答", extra="补",
                        refs=[dict(section="private", location="图左", kind="image",
                                   roi={"x": 0, "y": 0, "w": 100, "h": 200})])

    def test_no_response_or_identifying_keys_in_first_stage(self):
        view = experiment.for_reader([self.row], "chart")
        self.assertEqual(view[0], {"n": 1, "front": "问", "image": "chart.png"})
        end = experiment.for_reader([self.row], "chart", reveal=True)[0]
        self.assertEqual(end["back"], "答")
        self.assertEqual(end["evidence"][0]["where"], "图左")
        self.assertNotIn("private", str(end))

    def test_old_and_new_have_equal_image_behavior(self):
        old = dict(self.row)
        old["image_file"] = "chart.png"
        old["evidence"] = [dict(kind="image", locator="图左", roi=old.pop("refs")[0]["roi"])]
        self.assertEqual(experiment.for_reader([self.row], "chart", True),
                         experiment.for_reader([old], "chart", True))
        self.assertNotIn("image", experiment.for_reader([dict(front="a")], "engineering")[0])

    def test_first_visible_is_not_silently_substituted_for_first_accepted(self):
        entries = [dict(number=i, start=f"2026-12-01T00:00:0{i}+00:00",
                        end=f"2026-12-01T00:00:0{i}.200+00:00", elapsed_ms=200,
                        request={"name": name, "arguments": {"id": "job00001"}},
                        reply={"isError": False, "rpc_ms": 20,
                               "arguments_size": {"chars": 3, "bytes": 5},
                               "structured_size": {"chars": 4, "bytes": 8}})
                   for i, name in enumerate(("capabilities", "submit", "open", "review"), 1)]
        self.assertRaises(ValueError, experiment.first_metrics, entries, "job00001")
        entries[2]["reply"].update(review_ready_ms=196, review_visible_ms=55,
                                  review={"id": "job00001", "version": 1, "ready": True})
        info = experiment.first_metrics(entries, "job00001")
        self.assertEqual(info["rpc_calls"], 3)
        self.assertEqual(info["arguments_chars"], 9)
        self.assertEqual(info["structured_bytes"], 24)
        self.assertEqual(info["rpc_ms"], 60)
        self.assertEqual(info["elapsed_s"], 2.2)

    def test_replay_never_exports_host_context_or_reused_grants(self):
        event = experiment.event({"name": "project", "arguments": dict(
            action="draft", session="private", deck_id=88, model_id=99, id="job00001",
            grant="private", known_versions={}, version=11, comparison="private",
            items=[dict(front="问", back="答")], callback="private")})
        self.assertNotIn("private", json.dumps(event))
        self.assertEqual(set(event), {"op", "id", "action", "items"})
        self.assertRaises(ValueError, experiment.event, {"name": "approve", "arguments": {}})
