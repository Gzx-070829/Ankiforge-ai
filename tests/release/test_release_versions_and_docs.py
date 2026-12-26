import hashlib
import json
from pathlib import Path
import struct
import unittest

import ankiforge_ai


ROOT = Path(__file__).resolve().parents[2]
VERSION = "0.26.1"
SCREENSHOT_NAMES = (
    "01_zh_create_learning_goal.png",
    "02_content_depth.png",
    "03_recommended_plan.png",
    "04_deck_style_opt_in.png",
    "05_deck_style_summary.png",
    "06_knowledge_gap_entry.png",
    "07_diagnostic_question.png",
    "08_knowledge_gap_result.png",
    "09_review_keyboard_hints.png",
    "10_review_priority_indicator.png",
    "11_en_create.png",
    "12_en_review.png",
)
MOCK_DISCLOSURE = "Mock UI preview — no live Anki, Provider, or collection"


class V016ReleaseContractTests(unittest.TestCase):
    def test_current_runtime_manifest_and_release_surfaces_use_exact_version(self):
        manifest = json.loads(self.read("ankiforge_ai/manifest.json"))

        self.assertEqual(ankiforge_ai.__version__, VERSION)
        self.assertEqual(manifest["version"], VERSION)
        self.assertEqual(manifest["human_version"], VERSION)
        for path in (
            "README.md",
            "README.en.md",
            "docs/release_notes_v0_26.md",
            "docs/manual_anki_acceptance.md",
        ):
            with self.subTest(path=path):
                surface = self.read(path)
                self.assertIn(VERSION, surface)
                self.assertNotIn("0.15.0", surface)
        self.assertIn("0.25.4", self.read("docs/release_notes_v0_25_4.md"))
        self.assertIn("0.25.3", self.read("docs/release_notes_v0_25_3.md"))
        self.assertIn("0.25.2", self.read("docs/release_notes_v0_25_2.md"))
        self.assertIn("0.25.1", self.read("docs/release_notes_v0_25_1.md"))
        self.assertIn("0.25.0", self.read("docs/release_notes_v0_25.md"))
        self.assertIn("0.24.0", self.read("docs/release_notes_v0_24.md"))
        self.assertIn("0.23.0", self.read("docs/release_notes_v0_23.md"))
        self.assertIn("0.22.0", self.read("docs/release_notes_v0_22.md"))
        self.assertIn("0.21.0", self.read("docs/release_notes_v0_21.md"))
        self.assertIn("0.20.0", self.read("docs/release_notes_v0_20.md"))
        self.assertIn("0.19.0", self.read("docs/release_notes_v0_19.md"))
        self.assertIn("0.18.0", self.read("docs/release_notes_v0_18.md"))
        self.assertIn("0.17.0", self.read("docs/release_notes_v0_17.md"))
        for path in ("docs/release_notes_v0_16.md", "docs/ankiweb_description_v0_16.md"):
            self.assertIn("0.16.0", self.read(path))

    def test_required_learning_intent_guides_are_present_and_literal(self):
        required_paths = (
            "docs/v0_16_learning_intent_quality.md",
            "docs/learning_goals.md",
            "docs/content_depth.md",
            "docs/knowledge_planning.md",
            "docs/deck_style_profile.md",
            "docs/knowledge_gap_preview.md",
            "docs/review_keyboard_workflow.md",
            "docs/ai_cost_and_call_budget.md",
            "docs/release_notes_v0_16.md",
            "docs/ankiweb_description_v0_16.md",
        )
        for path in required_paths:
            with self.subTest(path=path):
                self.assertTrue((ROOT / path).is_file())

        goals = self.read("docs/learning_goals.md").casefold()
        for value in (
            "core understanding",
            "核心理解",
            "systematic learning",
            "系统学习",
            "exam review",
            "考试复习",
            "deep understanding",
            "深入理解",
        ):
            self.assertIn(value, goals)

        depths = self.read("docs/content_depth.md").casefold()
        for value in ("core", "核心", "standard", "标准", "detailed", "详细"):
            self.assertIn(value, depths)
        self.assertIn("same hard cap", depths)

        workflow = self.read("docs/review_keyboard_workflow.md")
        for key in ("K", "D", "E", "↑", "↓"):
            self.assertIn(f"`{key}`", workflow)

    def test_status_and_safety_claims_are_truthful(self):
        release = self.read("docs/release_notes_v0_16.md").casefold()
        for required in (
            "fully implemented",
            "goal/depth planning",
            "semantic coverage",
            "ten safe families",
            "guarded shortcuts",
            "implemented with limitations",
            "selected-deck-only",
            "20-note",
            "aggregate",
            "experimental",
            "session-only",
            "self-assessment",
            "deferred from v0.16",
            "persistent mastery",
            "rag",
            "ocr",
            "cloze",
        ):
            self.assertIn(required, release)
        self.assertIn("not objective measurement", release)
        for required in (
            "automatic and transport-level retry are not implemented",
            "user-confirmed failed-chunk-only retry",
            "original run's remaining global call/card budget",
        ):
            self.assertIn(required, release)
        self.assertNotIn("failed-chunk retry is not implemented", release)

        deck_style = self.read("docs/deck_style_profile.md").casefold()
        for required in (
            "default-off",
            "selected deck",
            "maximum 20",
            "aggregate-only",
            "does not mutate",
        ):
            self.assertIn(required, deck_style)

        gap = self.read("docs/knowledge_gap_preview.md").casefold()
        for required in (
            "session-only self-assessment",
            "not objective measurement",
            "up to three by default",
            "one or two when fewer meaningful essential points exist",
            "never more than five",
            "zero extra provider calls",
            "not persisted",
        ):
            self.assertIn(required, gap)

        cost = self.read("docs/ai_cost_and_call_budget.md").casefold()
        for required in (
            "automatic and transport-level retry are not implemented",
            "user-confirmed failed-chunk-only retry",
            "original run's remaining global call/card budget",
        ):
            self.assertIn(required, cost)
        self.assertNotIn(
            "automatic retry and failed-chunk retry are not implemented",
            cost,
        )

        ankiweb = self.read("docs/ankiweb_description_v0_16.md").casefold()
        for required in (
            "1227582295",
            "add-on, not a deck",
            "api key",
            "session-only",
            "human review",
            "final confirmation",
            "no automatic provider calls",
            "no automatic writes",
            "does not mutate old cards",
            "pdf",
            "fallback",
            "not ocr",
            "automatic and transport-level retry are not implemented",
            "user-confirmed failed-chunk-only retry",
            "original run's remaining global call/card budget",
            "cloze is not implemented",
        ):
            self.assertIn(required, ankiweb)
        self.assertNotIn("**retry is not implemented**", ankiweb)

    def test_manual_anki_acceptance_has_all_v016_safety_scenarios(self):
        acceptance = self.read("docs/manual_anki_acceptance.md").casefold()
        for required in (
            "four-goal switching",
            "recommendation override",
            "plan difference",
            "core / standard / detailed",
            "same hard cap",
            "count changes without depth changes",
            "deckstyle default-off",
            "exact selected deck",
            "20-note cap",
            "no note mutation",
            "deckstyle failure fallback",
            "gap skip",
            "up to three by default",
            "one or two when fewer meaningful essential points exist",
            "never more than five",
            "gap plan influence",
            "zero extra provider calls",
            "gap failure fallback",
            "user-confirmed failed-chunk-only retry",
            "original run's remaining global call/card budget",
            "k / d / e / ↑ / ↓",
            "text/edit-dialog guard",
            "close during generation",
            "stale callback",
            "duplicate hard gate",
            "final confirmation",
            "write summary",
            "safe write checks",
        ):
            self.assertIn(required, acceptance)

    def test_offline_preview_has_exact_verified_1440_by_900_assets(self):
        html = self.read("docs/assets/ui_preview_v0_16.html")
        self.assertIn(MOCK_DISCLOSURE, html)
        self.assertIn('id="document-action"', html)
        self.assertIn('id="settings-action"', html)
        self.assertIn('id="generate-action"', html)
        for label in ("Document capabilities", "AI settings", "Generate candidates"):
            self.assertIn(label, html)
        manifest_path = ROOT / "docs/assets/screenshots/v0_16/manifest.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))

        self.assertIs(manifest["offline_ui_preview_mock"], True)
        self.assertEqual(manifest["viewport"], {"width": 1440, "height": 900})
        entries = manifest["screenshots"]
        self.assertEqual(tuple(entry["filename"] for entry in entries), SCREENSHOT_NAMES)
        for entry in entries:
            with self.subTest(filename=entry["filename"]):
                self.assertTrue(entry["scenario"])
                path = manifest_path.parent / entry["filename"]
                data = path.read_bytes()
                self.assertEqual(data[:8], b"\x89PNG\r\n\x1a\n")
                self.assertEqual(struct.unpack(">II", data[16:24]), (1440, 900))
                self.assertEqual(hashlib.sha256(data).hexdigest(), entry["sha256"])

    @staticmethod
    def read(relative_path):
        return (ROOT / relative_path).read_text(encoding="utf-8")


if __name__ == "__main__":
    unittest.main()
