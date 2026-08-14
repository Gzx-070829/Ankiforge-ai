import unittest

from ankiforge_ai.document import BlockKind, DocumentBlock, DocumentIR, DocumentSection
from ankiforge_ai.intelligence import (
    ContentDepth, LearningGoal, LearningIntent, analyze_document, route_template,
)


def _analysis():
    document = DocumentIR(
        schema_version=1, document_id="doc-route-v016", title="Routing", language_hint="en",
        source_type="text", source_label="routing.txt", original_char_count=12,
        extracted_char_count=12, sections=(DocumentSection(
            section_id="routing", heading="Routing", heading_path=("Routing",),
            blocks=(DocumentBlock("block", BlockKind.PARAGRAPH, "A grounded fact."),),
        ),),
    )
    return analyze_document(document)


class TemplateRouterV016Tests(unittest.TestCase):
    def test_all_public_modes_have_canonical_template_ids(self):
        expected = {
            "concept", "definition", "compare_contrast", "process_steps",
            "formula_rule", "exam", "quick_review", "code_understanding",
            "mistake_trap", "table_relationship",
        }
        analysis = _analysis()
        self.assertEqual(
            {route_template(analysis, requested_mode=mode).template_id for mode in expected},
            expected,
        )

    def test_source_evidence_precedes_goal_and_style(self):
        route = route_template(
            _analysis(), point_type="formula",
            learning_intent=LearningIntent(LearningGoal.DEEP_UNDERSTANDING, ContentDepth.DETAILED),
            style_hints=("quick_review",),
        )
        self.assertEqual(route.template_id, "formula_rule")
        self.assertIn("grounded_in_source_chunks", route.source_constraints)

    def test_goal_routes_ambiguous_points_without_overriding_source_types(self):
        exam = LearningIntent(LearningGoal.EXAM_REVIEW, ContentDepth.STANDARD)
        deep = LearningIntent(LearningGoal.DEEP_UNDERSTANDING, ContentDepth.DETAILED)
        analysis = _analysis()
        self.assertEqual(route_template(analysis, learning_intent=exam).template_id, "exam")
        self.assertEqual(route_template(analysis, point_type="process", learning_intent=deep).template_id, "process_steps")
        self.assertEqual(route_template(analysis, point_type="code", learning_intent=exam).template_id, "code_understanding")

