import unittest
from collections.abc import Mapping

from ankiforge_ai.intelligence import (
    ContentDepth, IntelligenceLevel, LearningGoal, LearningIntent,
    build_safe_run_settings_snapshot,
)


class RunContextV016Tests(unittest.TestCase):
    def test_snapshot_is_redacted_whitelisted_and_immutable(self):
        snapshot = build_safe_run_settings_snapshot(
            generation_settings={"card_mode": "concept", "api_key": "secret", "private": "old card body"},
            learning_intent=LearningIntent(LearningGoal.DEEP_UNDERSTANDING, ContentDepth.DETAILED),
            intelligence_level=IntelligenceLevel.DEEP, document_count=2,
            deck_style_payload={"aggregate": {"formatting": ("bullets",), "diagnostic_answer": "nope"}},
            gap_status_by_point_id={"point-0000000000000001": "missing"},
        )
        self.assertIsInstance(snapshot, Mapping)
        self.assertEqual(snapshot["learning_intent"]["goal"], "deep_understanding")
        self.assertEqual(snapshot["document_count"], 2)
        self.assertNotIn("api_key", repr(snapshot).casefold())
        self.assertNotIn("old card body", repr(snapshot).casefold())
        self.assertNotIn("diagnostic_answer", repr(snapshot).casefold())
        with self.assertRaises(TypeError):
            snapshot["card_mode"] = "exam"

