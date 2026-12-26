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
from ankiforge_ai.workbench.generation_lifecycle import _append_supplement_cards, apply_coverage_supplement
from ankiforge_ai.intelligence.planning import OmittedKnowledgePointRecord
from ankiforge_ai.intelligence.generation_run import ChunkGenerationSnapshot, ChunkGenerationState
from ankiforge_ai.intelligence import CallPurpose, GenerationStage, reserve_run_call, start_chunk, succeed_chunk, transition_run
from ankiforge_ai.ui.universal_document_generation_adapter import build_imported_generation_run
from ankiforge_ai.document import BlockKind, DocumentBlock, DocumentIR, DocumentSection
from ankiforge_ai.document.limits import MAX_FILES_PER_BATCH
from ankiforge_ai.intelligence.deck_style import DeckStyleProfile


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
        from tests.documents.test_universal_document_ui_contract import UniversalDocumentUIContractTests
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
        from tests.documents.test_universal_document_ui_contract import UniversalDocumentUIContractTests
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

    def test_omitted_only_essential_does_not_reserve_or_call_supplement(self):
        run = self._deep_checked_run()
        point = run.plan.points[0]
        omitted = OmittedKnowledgePointRecord(
            knowledge_point_id="point-eeeeeeeeeeeeeeee", section_id=point.section_id,
            source_chunk_ids=point.source_chunk_ids, learning_goal=point.learning_goal,
            priority="essential", coverage_status="missing", reason_code="review_omitted",
        )
        run = replace(run, plan=replace(run.plan, points=(), omitted_essential_points=(omitted,)))
        run = replace(run, coverage_report=_assess_run_coverage(run))
        calls = []
        result = apply_coverage_supplement(
            run, supplement_callback=lambda *_args: calls.append("called"), continue_if_current=lambda: True,
        )
        self.assertEqual(calls, [])
        self.assertEqual(result.call_budget.call_count, run.call_budget.call_count)

    def test_supplement_acceptance_is_recorded_as_reviewed_keep(self):
        run = self._deep_checked_run()
        point = run.plan.points[0]
        chunk_id = point.source_chunk_ids[0]
        source = run.document_snapshot["chunk_text_by_id"][chunk_id]
        current = _append_supplement_cards(run, {
            chunk_id: ({
                "candidate_id": "card-supplement", "point_id": point.point_id,
                "section_id": point.section_id, "front": "What is the source fact?",
                "back": source[:500], "source_excerpt": source[:200],
            },),
        })
        self.assertEqual(dict(current.review_decisions)["card-supplement"], "keep")
        self.assertIs(_assess_run_coverage(current).point(point.point_id).status, CoverageStatus.COVERED)

    def test_coverage_candidate_history_rejects_a_merged_97th_record(self):
        run = self._deep_checked_run()
        records = tuple(
            (f"card-{index}", "point-0000000000000001", "section") for index in range(96)
        )
        card = {"candidate_id": "card-extra", "point_id": "point-0000000000000001", "section_id": "section"}
        chunks = (ChunkGenerationSnapshot(run.chunks[0].chunk_id, ChunkGenerationState.SUCCEEDED, (card,)),)
        with self.assertRaisesRegex(ValueError, "coverage_candidates"):
            replace(run, chunks=chunks, coverage_candidates=records)

    def test_run_context_rejects_raw_deck_samples_and_overlimit_documents(self):
        intent = LearningIntent()
        for payload in (
            {"raw_note": {"note_id": "note-123", "front": "old card body"}},
            {"aggregate": {"card_sample": {"card_id": "card-456", "back": "diagnostic answer"}}},
        ):
            with self.subTest(payload=payload), self.assertRaises(ValueError):
                build_safe_run_settings_snapshot(
                    generation_settings={}, learning_intent=intent,
                    intelligence_level=IntelligenceLevel.STANDARD, document_count=1,
                    deck_style_payload=payload,
                )
        with self.assertRaises(ValueError):
            build_safe_run_settings_snapshot(
                generation_settings={}, learning_intent=intent,
                intelligence_level=IntelligenceLevel.STANDARD, document_count=MAX_FILES_PER_BATCH + 1,
            )

    def test_run_context_uses_document_batch_limit_and_established_style_profile(self):
        intent = LearningIntent()
        profile = DeckStyleProfile(
            enabled=True, selected_deck_id=1, selected_deck_label="Study",
            sampled_note_count=2, field_names=("Front Side", "Answer", "中文字段"),
            front_length_range=(1, 40), back_length_range=(2, 80),
            common_layout_patterns=("plain",), common_tags=("biology::cell", "中文标签"),
            preferred_template_hints=("concept",),
        )
        snapshot = build_safe_run_settings_snapshot(
            generation_settings={}, learning_intent=intent,
            intelligence_level=IntelligenceLevel.STANDARD,
            document_count=MAX_FILES_PER_BATCH,
            deck_style_payload=profile.to_provider_payload(),
        )
        self.assertEqual(snapshot["document_count"], MAX_FILES_PER_BATCH)
        self.assertEqual(profile.field_names, ("Front Side", "Answer", "中文字段"))
        self.assertNotIn("field_names", snapshot["deck_style"])
        self.assertNotIn("common_tags", snapshot["deck_style"])
        self.assertNotIn("preferred_template_hints", snapshot["deck_style"])
        with self.assertRaises(ValueError):
            build_safe_run_settings_snapshot(
                generation_settings={}, learning_intent=intent,
                intelligence_level=IntelligenceLevel.STANDARD,
                document_count=MAX_FILES_PER_BATCH + 1,
            )
        with self.assertRaises(ValueError):
            build_safe_run_settings_snapshot(
                generation_settings={}, learning_intent=intent,
                intelligence_level=IntelligenceLevel.STANDARD, document_count=1,
                deck_style_payload={
                    **profile.to_provider_payload(),
                    "raw_note_sample": {"front": "private source prose"},
                },
            )

    @staticmethod
    def _deep_checked_run():
        from tests.documents.test_universal_document_ui_contract import UniversalDocumentUIContractTests
        run = build_imported_generation_run(
            (UniversalDocumentUIContractTests.make_worker_result(),),
            generation_settings=GenerationSettings(), level=IntelligenceLevel.DEEP, request_id=93,
        )
        run = transition_run(run, GenerationStage.PLANNING)
        run = reserve_run_call(run, CallPurpose.PLANNER)
        run = transition_run(run, GenerationStage.GENERATING)
        run = reserve_run_call(run, CallPurpose.GENERATE)
        for chunk in run.chunks:
            run = succeed_chunk(start_chunk(run, chunk.chunk_id), chunk.chunk_id, ())
        return transition_run(
            transition_run(run, GenerationStage.REVIEWING),
            GenerationStage.CHECKING_COVERAGE,
        )
