import sys
import unittest
from dataclasses import FrozenInstanceError

from ankiforge_ai.document import BlockKind, DocumentBlock, DocumentIR, DocumentSection
from ankiforge_ai.intelligence.analyzer import analyze_document
from ankiforge_ai.intelligence.learning_intent import (
    CardCountPreference,
    ContentDepth,
    CoverageStatus,
    KnowledgePointPriority,
    LearningGoal,
    LearningIntent,
    learning_intent_from_settings,
)
from ankiforge_ai.intelligence.intent_recommender import (
    answer_detail_for_intent,
    critic_expectations_for_intent,
    recommend_learning_intent,
)
from ankiforge_ai.pipeline.generation_settings import GenerationSettings


def _document(document_id, sections):
    return DocumentIR(
        schema_version=1,
        document_id=document_id,
        title="Study notes",
        language_hint="en",
        source_type="markdown",
        source_label="study.md",
        sections=tuple(
            DocumentSection(
                section_id=f"section-{index}",
                heading=heading,
                heading_path=(heading,),
                blocks=tuple(
                    DocumentBlock(f"block-{index}-{block_index}", kind, text)
                    for block_index, (kind, text) in enumerate(blocks)
                ),
            )
            for index, (heading, blocks) in enumerate(sections)
        ),
    )


class LearningIntentModelTests(unittest.TestCase):
    def test_defaults_are_small_safe_and_independent(self):
        intent = LearningIntent()
        self.assertIs(intent.goal, LearningGoal.CORE_UNDERSTANDING)
        self.assertIs(intent.depth, ContentDepth.STANDARD)
        self.assertEqual(
            intent.card_count,
            CardCountPreference(preferred_min=4, preferred_max=8, hard_max=8),
        )
        with self.assertRaises(FrozenInstanceError):
            intent.depth = ContentDepth.DETAILED

    def test_count_range_and_enum_values_are_validated(self):
        self.assertEqual(
            tuple(item.value for item in KnowledgePointPriority),
            ("essential", "important", "optional"),
        )
        self.assertEqual(
            tuple(item.value for item in CoverageStatus),
            (
                "planned",
                "generated",
                "covered",
                "partially_covered",
                "missing",
                "discarded",
                "blocked",
            ),
        )
        for values in ((0, 4, 8), (5, 4, 8), (4, 9, 8), (4, 8, 31)):
            with self.subTest(values=values):
                with self.assertRaises(ValueError):
                    CardCountPreference(*values)

    def test_models_normalize_enum_inputs_and_only_expose_safe_metadata(self):
        intent = LearningIntent(goal="exam_review", depth="core")

        self.assertIs(intent.goal, LearningGoal.EXAM_REVIEW)
        self.assertIs(intent.depth, ContentDepth.CORE)
        self.assertEqual(
            intent.to_safe_dict(),
            {
                "goal": "exam_review",
                "depth": "core",
                "card_count": {
                    "preferred_min": 4,
                    "preferred_max": 8,
                    "hard_max": 8,
                },
            },
        )
        self.assertNotIn("secret lesson text", repr(intent))

    def test_settings_boundary_builds_independent_immutable_intent(self):
        intent = learning_intent_from_settings(
            GenerationSettings(
                learning_goal="deep_understanding",
                content_depth="detailed",
                preferred_card_min=7,
                preferred_card_max=10,
                card_hard_max=12,
            )
        )

        self.assertEqual(
            intent,
            LearningIntent(
                goal=LearningGoal.DEEP_UNDERSTANDING,
                depth=ContentDepth.DETAILED,
                card_count=CardCountPreference(7, 10, 12),
            ),
        )


class LearningIntentRecommenderTests(unittest.TestCase):
    def test_recommends_goals_by_document_signals_in_precedence_order(self):
        core_document = _document(
            "core-doc",
            (("Concept", ((BlockKind.PARAGRAPH, "A neuron carries signals."),)),),
        )
        systematic_document = _document(
            "systematic-doc",
            (
                ("Part one", ((BlockKind.LIST, "First topic."),)),
                ("Part two", ((BlockKind.LIST, "Second topic."),)),
                ("Part three", ((BlockKind.LIST, "Third topic."),)),
            ),
        )
        exam_document = _document(
            "exam-doc",
            (("Review", ((BlockKind.FORMULA, "Exam question: define F = ma."),)),),
        )
        deep_document = _document(
            "deep-doc",
            ((
                "Mechanism",
                ((
                    BlockKind.PARAGRAPH,
                    "Why does the mechanism cause this result compared with alternatives?",
                ),),
            ),),
        )

        cases = (
            (core_document, LearningGoal.CORE_UNDERSTANDING),
            (systematic_document, LearningGoal.SYSTEMATIC_LEARNING),
            (exam_document, LearningGoal.EXAM_REVIEW),
            (deep_document, LearningGoal.DEEP_UNDERSTANDING),
        )
        for document, expected in cases:
            with self.subTest(goal=expected.value):
                self.assertIs(recommend_learning_intent(document).intent.goal, expected)

    def test_recommendation_range_uses_analysis_and_depth_not_document_size(self):
        document = _document(
            "range-doc",
            (("Concepts", ((BlockKind.PARAGRAPH, "A definition is a statement."),)),),
        )
        analysis = analyze_document(document)

        core = recommend_learning_intent(document, analysis, depth=ContentDepth.CORE)
        detailed = recommend_learning_intent(document, analysis, depth=ContentDepth.DETAILED)

        self.assertEqual(core.intent.card_count, CardCountPreference(1, 1, 1))
        self.assertEqual(detailed.intent.card_count, CardCountPreference(1, 1, 1))
        self.assertEqual(core.reason_code, "goal.core_understanding")

    def test_recommendation_never_loads_provider_modules_or_source_text_into_repr(self):
        document = _document(
            "local-doc",
            (("Concept", ((BlockKind.PARAGRAPH, "Private material only."),)),),
        )
        before = {name for name in sys.modules if "provider" in name.casefold()}

        recommendation = recommend_learning_intent(document)

        after = {name for name in sys.modules if "provider" in name.casefold()}
        self.assertEqual(after, before)
        self.assertNotIn("Private material", repr(recommendation))

    def test_detail_and_critic_rules_follow_goal_with_bounded_common_guards(self):
        expected_details = {
            LearningGoal.CORE_UNDERSTANDING: "concise_core",
            LearningGoal.SYSTEMATIC_LEARNING: "balanced",
            LearningGoal.EXAM_REVIEW: "precise_recall",
            LearningGoal.DEEP_UNDERSTANDING: "mechanism_focused",
        }

        for goal, expected_detail in expected_details.items():
            with self.subTest(goal=goal.value):
                expectations = critic_expectations_for_intent(LearningIntent(goal=goal))
                self.assertEqual(answer_detail_for_intent(LearningIntent(goal=goal)), expected_detail)
                self.assertIn("source_grounded", expectations)
                self.assertIn("atomic", expectations)
                self.assertTrue(all(rule.replace("_", "").isalnum() for rule in expectations))


if __name__ == "__main__":
    unittest.main()
