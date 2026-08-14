import unittest
from dataclasses import replace

from ankiforge_ai.intelligence import (
    ContentDepth, CoverageStatus, IntelligenceLevel, LearningGoal,
    LearningIntent, analyze_document, assess_generation_coverage,
    build_safe_run_settings_snapshot, route_template,
)
from ankiforge_ai.pipeline.generation_settings import GenerationSettings
from ankiforge_ai.workbench.generation_lifecycle import _generation_settings_from_run
from ankiforge_ai.workbench.generation_lifecycle import _assess_run_coverage
from ankiforge_ai.intelligence.planning import OmittedKnowledgePointRecord
from ankiforge_ai.ui.universal_document_generation_adapter import build_imported_generation_run
from ankiforge_ai.document import BlockKind, DocumentBlock, DocumentIR, DocumentSection


POINT = "point-0000000000000001"


def _analysis():
    document = DocumentIR(
        schema_version=1, document_id="review-router", title="Review", language_hint="en",
        source_type="text", source_label="review.txt", original_char_count=12, extracted_char_count=12,
        sections=(DocumentSection(
            section_id="section", heading="Review", heading_path=("Review",),
            blocks=(DocumentBlock("block", BlockKind.PARAGRAPH, "fact"),),
        ),),
    )
    return analyze_document(document)


class Task4ReviewFixTests(unittest.TestCase):
    def test_explicit_discard_beats_blocked_and_undecided_stays_generated(self):
        point = {"point_id": POINT, "priority": "essential", "section_id": "section"}
        discarded = assess_generation_coverage(
            (point,), ({"candidate_id": "card-one", "point_id": POINT, "section_id": "section"},),
            section_ids=("section",), review_decisions={"card-one": "discard"}, blocked_candidate_ids=("card-one",),
        )
        self.assertIs(discarded.point(POINT).status, CoverageStatus.DISCARDED)
        pending = assess_generation_coverage(
            (point,), (
                {"candidate_id": "card-one", "point_id": POINT, "section_id": "section"},
                {"candidate_id": "card-two", "point_id": POINT, "section_id": "section"},
            ), section_ids=("section",), review_decisions={"card-one": "discard", "card-two": None},
        )
        self.assertIs(pending.point(POINT).status, CoverageStatus.GENERATED)

    def test_run_context_rejects_nested_secret_and_noncanonical_setting_values(self):
        intent = LearningIntent()
        with self.assertRaises(ValueError):
            build_safe_run_settings_snapshot(
                generation_settings={"card_mode": {"api_key": "secret"}}, learning_intent=intent,
                intelligence_level=IntelligenceLevel.STANDARD, document_count=1,
            )
        with self.assertRaises(ValueError):
            build_safe_run_settings_snapshot(
                generation_settings={"language": "unbounded"}, learning_intent=intent,
                intelligence_level=IntelligenceLevel.STANDARD, document_count=1,
            )

    def test_depth_changes_untyped_systematic_route_before_style(self):
        analysis = _analysis()
        core = LearningIntent(LearningGoal.SYSTEMATIC_LEARNING, ContentDepth.CORE)
        detailed = LearningIntent(LearningGoal.SYSTEMATIC_LEARNING, ContentDepth.DETAILED)
        self.assertEqual(route_template(analysis, learning_intent=core, style_hints=("concept",)).template_id, "quick_review")
        self.assertEqual(route_template(analysis, learning_intent=detailed, style_hints=("quick_review",)).template_id, "concept")

    def test_imported_run_round_trips_the_exact_safe_settings(self):
        from tests.test_universal_document_ui_contract import UniversalDocumentUIContractTests
        settings = GenerationSettings(
            card_mode="quick_review", card_count="fewer", answer_length="medium", language="zh",
            learning_goal="deep_understanding", content_depth="detailed",
            preferred_card_min=3, preferred_card_max=4, card_hard_max=5,
        )
        run = build_imported_generation_run(
            (UniversalDocumentUIContractTests.make_worker_result(),), generation_settings=settings,
            level=IntelligenceLevel.STANDARD, request_id=91,
        )
        self.assertEqual(_generation_settings_from_run(run), settings)

    def test_lifecycle_coverage_keeps_review_outcomes_and_omitted_essentials(self):
        from tests.test_universal_document_ui_contract import UniversalDocumentUIContractTests
        run = build_imported_generation_run(
            (UniversalDocumentUIContractTests.make_worker_result(),),
            generation_settings=GenerationSettings(), level=IntelligenceLevel.STANDARD, request_id=92,
        )
        point = run.plan.points[0]
        omitted_id = "point-ffffffffffffffff"
        omitted = OmittedKnowledgePointRecord(
            knowledge_point_id=omitted_id, section_id=point.section_id,
            source_chunk_ids=point.source_chunk_ids, learning_goal=point.learning_goal,
            priority="essential", coverage_status="missing", reason_code="review_omitted",
        )
        run = replace(
            run, plan=replace(run.plan, omitted_essential_points=(omitted,)),
            coverage_candidates=(("card-one", point.point_id, point.section_id),),
            review_decisions=(("card-one", "discard"),),
        )
        report = _assess_run_coverage(run)
        self.assertIs(report.point(point.point_id).status, CoverageStatus.DISCARDED)
        self.assertIs(report.point(omitted_id).status, CoverageStatus.MISSING)
        self.assertIn(omitted_id, report.missing_high_priority_point_ids)
