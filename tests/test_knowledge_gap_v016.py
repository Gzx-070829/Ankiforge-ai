import unittest
from dataclasses import replace

from ankiforge_ai.document import SourceLocation
from ankiforge_ai.intelligence import (
    CardCountPreference,
    ContentDepth,
    CoverageStatus,
    KnowledgePointPriority,
    LearningGoal,
    LearningIntent,
)
from ankiforge_ai.intelligence.knowledge_gap import (
    DiagnosticQuestion,
    KnowledgeGapAssessment,
    KnowledgeStatus,
    apply_knowledge_gap_assessment,
    build_diagnostic_questions,
    knowledge_gap_status_payload,
)
from ankiforge_ai.intelligence.planning import KnowledgePlan, KnowledgePointPlan


def _point(index, priority=KnowledgePointPriority.ESSENTIAL, point_type="concept"):
    return KnowledgePointPlan(
        knowledge_point_id=f"point-{index:016x}",
        title=f"Grounded topic {index}",
        point_type=point_type,
        learning_goal=LearningGoal.CORE_UNDERSTANDING,
        priority=priority,
        section_id=f"section-{index}",
        source_chunk_ids=(f"chunk-{index:016x}",),
        source_locations=(SourceLocation(file_label="material.md", section=f"section-{index}", line_start=index),),
        recommended_template_id="concept",
        rationale_internal="core_signal",
        coverage_status=CoverageStatus.PLANNED,
        desired_card_count=1,
        optional_detail=None,
        confidence=0.8,
        reason_code="core_signal",
    )


def _plan():
    points = (
        _point(1), _point(2), _point(3), _point(4, KnowledgePointPriority.IMPORTANT),
        _point(5, KnowledgePointPriority.OPTIONAL),
    )
    return KnowledgePlan(
        plan_id="plan-0123456789abcdef",
        document_id="document-1",
        source="local",
        chunk_ids=tuple(point.source_chunk_ids[0] for point in points),
        points=points,
        learning_intent=LearningIntent(
            LearningGoal.CORE_UNDERSTANDING, ContentDepth.STANDARD,
            CardCountPreference(3, 5, 5),
        ),
    )


class KnowledgeGapV016Tests(unittest.TestCase):
    def test_questions_are_bounded_essential_and_source_grounded(self):
        plan = _plan()
        questions = build_diagnostic_questions(plan, max_questions=5)
        essential_ids = {point.point_id for point in plan.points if point.priority is KnowledgePointPriority.ESSENTIAL}
        self.assertLessEqual(len(questions), 5)
        self.assertEqual(len(questions), 3)
        self.assertTrue(all(question.knowledge_point_id in essential_ids for question in questions))
        self.assertTrue(all(isinstance(question, DiagnosticQuestion) for question in questions))
        for question in questions:
            self.assertIn("Grounded topic", question.prompt)
            self.assertIn("concept", question.prompt)
            self.assertNotIn("answer", question.prompt.casefold())
            self.assertEqual(question.source_label, "material.md")

    def test_assessment_is_status_only_and_safe(self):
        assessment = KnowledgeGapAssessment((("point-0000000000000001", KnowledgeStatus.UNCERTAIN),))
        self.assertFalse(hasattr(assessment, "answers"))
        self.assertNotIn("ability", repr(KnowledgeGapAssessment(())))
        self.assertEqual(knowledge_gap_status_payload(assessment), {"point-0000000000000001": "uncertain"})
        self.assertNotIn("prompt", repr(assessment).casefold())

    def test_adjustment_uses_exact_five_point_rules_without_mutating_plan(self):
        plan = _plan()
        original_plan = replace(plan)
        point_ids = tuple(point.point_id for point in plan.points)
        mastered_one, mastered_two, uncertain, review_one, review_two = point_ids
        assessment = KnowledgeGapAssessment((
            (mastered_one, KnowledgeStatus.MASTERED),
            (mastered_two, KnowledgeStatus.MASTERED),
            (uncertain, KnowledgeStatus.UNCERTAIN),
            (review_one, KnowledgeStatus.NEEDS_REVIEW),
            (review_two, KnowledgeStatus.NEEDS_REVIEW),
        ))
        adjustment = apply_knowledge_gap_assessment(plan, assessment)
        original_by_id = {point.point_id: point for point in plan.points}
        by_id = {point.point_id: point for point in adjustment.adjusted_plan.points}
        self.assertIs(by_id[mastered_one].priority, KnowledgePointPriority.IMPORTANT)
        self.assertEqual(by_id[mastered_one].desired_card_count, 0)
        self.assertIs(by_id[uncertain].priority, original_by_id[uncertain].priority)
        self.assertIs(by_id[review_one].priority, KnowledgePointPriority.ESSENTIAL)
        self.assertLess(
            tuple(point.point_id for point in adjustment.adjusted_plan.points).index(review_one),
            tuple(point.point_id for point in adjustment.adjusted_plan.points).index(mastered_one),
        )
        self.assertEqual(plan, original_plan)
        self.assertLessEqual(sum(point.desired_card_count for point in adjustment.adjusted_plan.points), plan.learning_intent.card_count.hard_max)

        retained = apply_knowledge_gap_assessment(plan, assessment, include_mastered=True)
        retained_by_id = {point.point_id: point for point in retained.adjusted_plan.points}
        self.assertEqual(retained_by_id[mastered_one].desired_card_count, 1)

    def test_skip_empty_and_invalid_assessments_are_safe(self):
        plan = _plan()
        skipped = apply_knowledge_gap_assessment(plan, None)
        self.assertIs(skipped.adjusted_plan, plan)
        self.assertEqual(skipped.skipped_mastered_point_ids, ())
        empty = build_diagnostic_questions(replace(plan, points=()), max_questions=5)
        self.assertEqual(empty, ())
        with self.assertRaises(ValueError):
            apply_knowledge_gap_assessment(plan, KnowledgeGapAssessment((("point-ffffffffffffffff", KnowledgeStatus.UNKNOWN),)))
        with self.assertRaises(ValueError):
            build_diagnostic_questions(plan, max_questions=6)


if __name__ == "__main__":
    unittest.main()
