import json
import unittest
from dataclasses import replace

from ankiforge_ai.document import (
    BlockKind,
    DocumentBlock,
    DocumentIR,
    DocumentSection,
    SourceLocation,
)
from ankiforge_ai.intelligence import (
    CardCountPreference,
    ContentDepth,
    CoverageStatus,
    KnowledgePointPriority,
    LearningGoal,
    LearningIntent,
    analyze_document,
)
from ankiforge_ai.intelligence.chunking import DocumentChunk
from ankiforge_ai.intelligence.planning import (
    KnowledgePlan,
    KnowledgePointPlan,
    build_local_knowledge_plan,
    parse_llm_knowledge_plan,
)
from ankiforge_ai.ui.document_import_queue import DocumentImportWorkerResult
from ankiforge_ai.ui.universal_document_generation_adapter import (
    build_imported_knowledge_plan,
)


def _matrix_fixture():
    specifications = (
        ("foundations", BlockKind.PARAGRAPH, "Normalization is defined as organizing data to reduce harmful redundancy."),
        ("causality", BlockKind.PARAGRAPH, "Why normalization prevents update anomalies because each fact has one authoritative location."),
        ("alternatives", BlockKind.PARAGRAPH, "Unlike denormalization, normalization separates facts instead of duplicating them."),
        ("workflow", BlockKind.LIST, "First identify dependencies. Then split relations. Finally verify lossless joins."),
        ("metrics", BlockKind.FORMULA, "Redundancy score = repeated facts / total facts"),
        ("assessment", BlockKind.PARAGRAPH, "Learning objective: explain the three normal forms precisely in an exam answer."),
        ("pitfalls", BlockKind.PARAGRAPH, "Common mistake: treating every repeated value as a normalization violation."),
        ("implementation", BlockKind.CODE, "def normalize(schema): return split_by_dependency(schema)"),
        ("relationships", BlockKind.TABLE, "Normal form | dependency rule\n2NF | removes partial dependencies"),
        ("causality", BlockKind.PARAGRAPH, "For example, an orders table can be decomposed into orders and customers."),
        ("history", BlockKind.PARAGRAPH, "Trivia: the term normalization became common in early relational database research."),
        ("administration", BlockKind.PARAGRAPH, "Copyright 2026. All rights reserved. Acknowledgements and contact details."),
    )
    grouped = {}
    for section_id, kind, text in specifications:
        grouped.setdefault(section_id, []).append((kind, text))
    sections = []
    chunks = []
    sequence = 0
    for section_index, (section_id, entries) in enumerate(grouped.items(), start=1):
        blocks = []
        for block_index, (kind, text) in enumerate(entries, start=1):
            block_id = f"{section_id}-{block_index}"
            location = SourceLocation(
                file_label="normalization.md",
                section=section_id,
                line_start=section_index * 10 + block_index,
            )
            block = DocumentBlock(block_id, kind, text, location)
            blocks.append(block)
            chunks.append(
                DocumentChunk(
                    chunk_id=f"chunk-{sequence + 1:016x}",
                    document_id="doc-normalization",
                    sequence=sequence,
                    section_id=section_id,
                    heading_path=(section_id.title(),),
                    text=text,
                    block_ids=(block_id,),
                    block_kinds=(kind,),
                    source_locations=(location,),
                )
            )
            sequence += 1
        sections.append(
            DocumentSection(
                section_id=section_id,
                heading=section_id.title(),
                heading_path=(section_id.title(),),
                blocks=tuple(blocks),
            )
        )
    char_count = sum(len(block.text) for section in sections for block in section.blocks)
    document = DocumentIR(
        schema_version=1,
        document_id="doc-normalization",
        title="Normalization",
        language_hint="en",
        source_type="markdown",
        source_label="normalization.md",
        sections=tuple(sections),
        original_char_count=char_count,
        extracted_char_count=char_count,
    )
    return document, tuple(chunks), analyze_document(document)


def _matrix_import_result(document_id, *, chunk_offset):
    document, chunks, _analysis = _matrix_fixture()
    document = replace(document, document_id=document_id)
    chunks = tuple(
        replace(
            chunk,
            chunk_id=f"chunk-{chunk_offset + index:016x}",
            document_id=document_id,
        )
        for index, chunk in enumerate(chunks, start=1)
    )
    return DocumentImportWorkerResult(
        document=document,
        file_type="markdown",
        importer_name="fixture",
        analysis=analyze_document(document),
        chunks=chunks,
    )


class KnowledgePlannerCanonicalModelTests(unittest.TestCase):
    def setUp(self):
        self.location = SourceLocation(
            file_label="normalization.md", section="normalization", line_start=7
        )
        self.point = KnowledgePointPlan(
            knowledge_point_id="point-0123456789abcdef",
            title="Why normalization prevents update anomalies",
            point_type="concept",
            learning_goal=LearningGoal.DEEP_UNDERSTANDING,
            priority=KnowledgePointPriority.ESSENTIAL,
            section_id="normalization",
            source_chunk_ids=("chunk-0123456789abcdef",),
            source_locations=(self.location,),
            recommended_template_id="concept",
            rationale_internal="goal.deep.mechanism",
            coverage_status=CoverageStatus.PLANNED,
            desired_card_count=1,
            optional_detail="Boundary conditions",
            confidence=0.9,
            reason_code="mechanism_signal",
        )

    def test_canonical_fields_freeze_sequences_and_keep_legacy_properties_read_only(self):
        point = replace(
            self.point,
            source_chunk_ids=list(self.point.source_chunk_ids),
            source_locations=list(self.point.source_locations),
        )
        plan = KnowledgePlan(
            plan_id="plan-0123456789abcdef",
            document_id="doc-normalization",
            source="local",
            chunk_ids=list(point.source_chunk_ids),
            points=[point],
            learning_intent=LearningIntent(
                LearningGoal.DEEP_UNDERSTANDING,
                ContentDepth.DETAILED,
                CardCountPreference(8, 12, 12),
            ),
        )

        self.assertEqual(point.point_id, point.knowledge_point_id)
        self.assertEqual(point.recommended_template, point.recommended_template_id)
        self.assertEqual(point.rationale, point.rationale_internal)
        self.assertIsInstance(point.source_chunk_ids, tuple)
        self.assertIsInstance(point.source_locations, tuple)
        self.assertIsInstance(plan.points, tuple)
        self.assertEqual(plan.planning_version, "v0.16")
        self.assertNotIn(point.title, repr(point))
        self.assertNotIn(point.rationale_internal, repr(point))
        with self.assertRaises(AttributeError):
            point.point_id = "point-fedcba9876543210"

    def test_knowledge_plan_preserves_existing_positional_field_order(self):
        intent = LearningIntent(
            LearningGoal.DEEP_UNDERSTANDING,
            ContentDepth.DETAILED,
            CardCountPreference(8, 12, 12),
        )

        plan = KnowledgePlan(
            "plan-0123456789abcdef",
            "doc-normalization",
            "local",
            self.point.source_chunk_ids,
            (self.point,),
            intent,
            "v0.16",
        )

        self.assertEqual(plan.learning_intent, intent)
        self.assertEqual(plan.planning_version, "v0.16")
        self.assertEqual(plan.omitted_essential_points, ())

    def test_canonical_model_rejects_invalid_bounds_enums_and_references(self):
        invalid_changes = (
            {"priority": "high"},
            {"coverage_status": "pending"},
            {"desired_card_count": -1},
            {"desired_card_count": 3},
            {"confidence": -0.01},
            {"confidence": 1.01},
            {"rationale_internal": "x" * 241},
            {"source_chunk_ids": ("../source-dump",)},
        )
        for changes in invalid_changes:
            with self.subTest(changes=changes), self.assertRaises((TypeError, ValueError)):
                replace(self.point, **changes)
        with self.assertRaisesRegex(ValueError, "reference"):
            KnowledgePlan(
                plan_id="plan-0123456789abcdef",
                document_id="doc-normalization",
                source="local",
                chunk_ids=("chunk-fedcba9876543210",),
                points=(self.point,),
                learning_intent=LearningIntent(),
            )

    def test_legacy_constructor_aliases_are_rejected_and_explicit_factory_is_required(self):
        from ankiforge_ai.intelligence import planning

        with self.assertRaises(TypeError):
            KnowledgePointPlan(
                point_id=self.point.point_id,
                title=self.point.title,
                point_type=self.point.point_type,
                priority="high",
                section_id=self.point.section_id,
                source_chunk_ids=self.point.source_chunk_ids,
                source_locations=self.point.source_locations,
                recommended_template="concept",
                rationale="legacy reason",
            )
        with self.assertRaises(TypeError):
            replace(self.point, recommended_template="quick_review")

        factory = getattr(planning, "knowledge_point_plan_from_legacy", None)
        self.assertTrue(callable(factory))
        restored = factory(
            point_id=self.point.point_id,
            title=self.point.title,
            point_type=self.point.point_type,
            priority="high",
            section_id=self.point.section_id,
            source_chunk_ids=self.point.source_chunk_ids,
            source_locations=self.point.source_locations,
            recommended_template="exam_answer",
            rationale="legacy reason",
        )
        self.assertEqual(restored.knowledge_point_id, self.point.knowledge_point_id)
        self.assertEqual(restored.priority, KnowledgePointPriority.ESSENTIAL)
        self.assertEqual(restored.recommended_template_id, "exam")


class KnowledgePlannerBehaviorMatrixTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.document, cls.chunks, cls.analysis = _matrix_fixture()
        cls.fixed_count = CardCountPreference(8, 12, 12)
        cls.matrix = {
            goal: {
                depth: build_local_knowledge_plan(
                    cls.document,
                    cls.chunks,
                    cls.analysis,
                    learning_intent=LearningIntent(goal, depth, cls.fixed_count),
                )
                for depth in ContentDepth
            }
            for goal in LearningGoal
        }

    def test_all_twelve_intents_have_distinct_semantic_signatures_and_monotonic_depth(self):
        signatures = set()
        for goal in LearningGoal:
            core = self.matrix[goal][ContentDepth.CORE]
            standard = self.matrix[goal][ContentDepth.STANDARD]
            detailed = self.matrix[goal][ContentDepth.DETAILED]
            core_ids = {point.point_id for point in core.points}
            standard_ids = {point.point_id for point in standard.points}
            detailed_ids = {point.point_id for point in detailed.points}
            self.assertLess(core_ids, standard_ids, goal)
            self.assertLess(standard_ids, detailed_ids, goal)
            for depth, plan in self.matrix[goal].items():
                signatures.add(
                    tuple(
                        (point.point_id, point.priority, point.recommended_template_id)
                        for point in plan.points
                    )
                )
                self.assertEqual(plan.learning_intent, LearningIntent(goal, depth, self.fixed_count))
                self.assertLessEqual(len(plan.points), self.fixed_count.hard_max)
        self.assertEqual(len(signatures), 12)

    def test_systematic_binding_cap_keeps_priority_bands_monotonic(self):
        count = CardCountPreference(8, 10, 10)
        plans = {
            depth: build_local_knowledge_plan(
                self.document,
                self.chunks,
                self.analysis,
                learning_intent=LearningIntent(
                    LearningGoal.SYSTEMATIC_LEARNING,
                    depth,
                    count,
                ),
            )
            for depth in ContentDepth
        }

        core_ids = {point.point_id for point in plans[ContentDepth.CORE].points}
        standard_ids = {
            point.point_id for point in plans[ContentDepth.STANDARD].points
        }
        detailed = plans[ContentDepth.DETAILED]
        detailed_ids = {point.point_id for point in detailed.points}

        self.assertTrue(core_ids.issubset(standard_ids))
        self.assertTrue(standard_ids.issubset(detailed_ids))
        self.assertEqual(len(detailed.points), count.hard_max)
        self.assertNotIn(
            KnowledgePointPriority.OPTIONAL,
            {point.priority for point in detailed.points},
        )

    def test_goal_specific_priority_and_template_emphasis_is_semantic(self):
        exam = self.matrix[LearningGoal.EXAM_REVIEW][ContentDepth.DETAILED]
        deep = self.matrix[LearningGoal.DEEP_UNDERSTANDING][ContentDepth.DETAILED]
        exam_by_type = {point.point_type: point for point in exam.points}
        deep_by_type = {point.point_type: point for point in deep.points}

        for point_type in ("formula", "mistake", "definition"):
            self.assertEqual(
                exam_by_type[point_type].priority,
                KnowledgePointPriority.ESSENTIAL,
            )
        deep_mechanism = next(
            point for point in deep.points if point.reason_code == "mechanism_signal"
        )
        self.assertEqual(
            deep_mechanism.priority,
            KnowledgePointPriority.ESSENTIAL,
        )
        for point_type in ("comparison",):
            self.assertEqual(
                deep_by_type[point_type].priority,
                KnowledgePointPriority.ESSENTIAL,
            )
        self.assertEqual(exam_by_type["formula"].recommended_template_id, "formula_rule")
        self.assertEqual(exam_by_type["mistake"].recommended_template_id, "mistake_trap")
        self.assertEqual(deep_by_type["comparison"].recommended_template_id, "compare_contrast")

    def test_core_filters_noise_and_systematic_balances_sections_before_second_point(self):
        core = self.matrix[LearningGoal.CORE_UNDERSTANDING][ContentDepth.DETAILED]
        titles = " ".join(point.title for point in core.points).casefold()
        self.assertNotIn("copyright", titles)
        core_depth_titles = " ".join(
            point.title
            for point in self.matrix[LearningGoal.CORE_UNDERSTANDING][ContentDepth.CORE].points
        ).casefold()
        self.assertNotIn("trivia", core_depth_titles)

        systematic = self.matrix[LearningGoal.SYSTEMATIC_LEARNING][ContentDepth.DETAILED]
        important = tuple(
            point
            for point in systematic.points
            if point.priority is KnowledgePointPriority.IMPORTANT
        )
        causality_indexes = [
            index
            for index, point in enumerate(important)
            if point.section_id == "causality"
        ]
        first_index_by_section = {}
        for index, point in enumerate(important):
            first_index_by_section.setdefault(point.section_id, index)
        self.assertGreater(causality_indexes[1], max(first_index_by_section.values()))

    def test_hard_cap_is_applied_after_semantic_eligibility_and_order(self):
        intent = LearningIntent(
            LearningGoal.EXAM_REVIEW,
            ContentDepth.DETAILED,
            CardCountPreference(2, 3, 3),
        )
        capped = build_local_knowledge_plan(
            self.document, self.chunks, self.analysis, learning_intent=intent
        )
        uncapped = build_local_knowledge_plan(
            self.document,
            self.chunks,
            self.analysis,
            learning_intent=replace(intent, card_count=CardCountPreference(8, 12, 12)),
        )
        self.assertEqual(capped.points, uncapped.points[:3])
        self.assertTrue(all(point.priority is KnowledgePointPriority.ESSENTIAL for point in capped.points))

    def test_hard_cap_records_omitted_eligible_essentials_as_safe_metadata(self):
        capped_intent = LearningIntent(
            LearningGoal.EXAM_REVIEW,
            ContentDepth.DETAILED,
            CardCountPreference(2, 3, 3),
        )
        uncapped_intent = replace(
            capped_intent,
            card_count=CardCountPreference(8, 12, 12),
        )
        capped = build_local_knowledge_plan(
            self.document,
            self.chunks,
            self.analysis,
            learning_intent=capped_intent,
        )
        uncapped = build_local_knowledge_plan(
            self.document,
            self.chunks,
            self.analysis,
            learning_intent=uncapped_intent,
        )
        selected_ids = {point.point_id for point in capped.points}
        expected = tuple(
            point.point_id
            for point in uncapped.points
            if point.priority is KnowledgePointPriority.ESSENTIAL
            and point.point_id not in selected_ids
        )

        records = capped.omitted_essential_points
        self.assertEqual(tuple(record.point_id for record in records), expected)
        self.assertTrue(records)
        self.assertTrue(
            all(record.coverage_status is CoverageStatus.MISSING for record in records)
        )
        rendered = repr(records)
        self.assertNotIn("Learning objective", rendered)
        self.assertNotIn("normalization.md", rendered)


class KnowledgePlannerLLMCompatibilityTests(unittest.TestCase):
    def setUp(self):
        self.document, self.chunks, self.analysis = _matrix_fixture()
        self.intent = LearningIntent(
            LearningGoal.EXAM_REVIEW,
            ContentDepth.CORE,
            CardCountPreference(8, 12, 12),
        )
        self.local = build_local_knowledge_plan(
            self.document, self.chunks, self.analysis, learning_intent=self.intent
        )

    def test_legacy_payload_normalizes_but_cannot_raise_depth_eligibility(self):
        eligible = self.local.points[0]
        optional = next(
            point
            for point in build_local_knowledge_plan(
                self.document,
                self.chunks,
                self.analysis,
                learning_intent=replace(self.intent, depth=ContentDepth.DETAILED),
            ).points
            if point.point_id not in {item.point_id for item in self.local.points}
        )
        payload = {
            "points": [
                {
                    "title": eligible.title,
                    "point_type": eligible.point_type,
                    "priority": "high",
                    "source_chunk_ids": list(eligible.source_chunk_ids),
                    "recommended_template": "exam_answer" if eligible.point_type == "exam" else eligible.recommended_template,
                    "rationale": "legacy_reason",
                },
                {
                    "title": optional.title,
                    "point_type": optional.point_type,
                    "priority": "high",
                    "source_chunk_ids": list(optional.source_chunk_ids),
                    "recommended_template": optional.recommended_template,
                    "rationale": "attempted_priority_raise",
                },
            ]
        }

        parsed = parse_llm_knowledge_plan(
            json.dumps(payload),
            self.document,
            self.chunks,
            fallback_plan=self.local,
            learning_intent=self.intent,
        )

        self.assertEqual(parsed.source, "llm")
        self.assertEqual(tuple(point.point_id for point in parsed.points), (eligible.point_id,))
        self.assertEqual(parsed.points[0].priority, eligible.priority)
        if eligible.point_type == "exam":
            self.assertEqual(parsed.points[0].recommended_template_id, "exam")

    def test_provider_cannot_add_same_section_source_chunk_or_location(self):
        detailed_intent = replace(self.intent, depth=ContentDepth.DETAILED)
        local = build_local_knowledge_plan(
            self.document,
            self.chunks,
            self.analysis,
            learning_intent=detailed_intent,
        )
        eligible = next(
            point for point in local.points if point.section_id == "causality"
        )
        extra = next(
            chunk
            for chunk in self.chunks
            if chunk.section_id == eligible.section_id
            and chunk.chunk_id not in eligible.source_chunk_ids
        )
        payload = {
            "points": [
                {
                    "title": eligible.title,
                    "point_type": eligible.point_type,
                    "priority": "high",
                    "source_chunk_ids": [*eligible.source_chunk_ids, extra.chunk_id],
                    "recommended_template": eligible.recommended_template,
                    "rationale": "attempted_source_expansion",
                }
            ]
        }

        parsed = parse_llm_knowledge_plan(
            payload,
            self.document,
            self.chunks,
            fallback_plan=local,
            learning_intent=detailed_intent,
        )

        self.assertEqual(parsed.source, "llm")
        self.assertEqual(parsed.points[0].source_chunk_ids, eligible.source_chunk_ids)
        self.assertEqual(parsed.points[0].source_locations, eligible.source_locations)

    def test_invalid_nondefault_fallback_rebuilds_with_fallback_intent(self):
        invalid = replace(
            self.local,
            points=(replace(self.local.points[0], title="Invented title"),),
        )

        rebuilt = parse_llm_knowledge_plan(
            None,
            self.document,
            self.chunks,
            fallback_plan=invalid,
        )

        expected = build_local_knowledge_plan(
            self.document,
            self.chunks,
            self.analysis,
            learning_intent=self.intent,
        )
        self.assertEqual(rebuilt, expected)
        self.assertEqual(rebuilt.learning_intent, self.intent)

    def test_malformed_no_intent_input_preserves_legacy_default_planner_path(self):
        rebuilt = parse_llm_knowledge_plan(
            None,
            self.document,
            self.chunks,
        )
        legacy_default = build_local_knowledge_plan(
            self.document,
            self.chunks,
            self.analysis,
        )

        self.assertEqual(rebuilt, legacy_default)
        self.assertEqual(
            tuple(point.point_id for point in rebuilt.points),
            tuple(point.point_id for point in legacy_default.points),
        )


class ImportedKnowledgePlanTests(unittest.TestCase):
    def test_binding_batch_cap_balances_sources_once_and_is_deterministic(self):
        first = _matrix_import_result("doc-first", chunk_offset=100)
        second = _matrix_import_result("doc-second", chunk_offset=200)
        intent = LearningIntent(
            LearningGoal.SYSTEMATIC_LEARNING,
            ContentDepth.DETAILED,
            CardCountPreference(4, 6, 6),
        )

        plan = build_imported_knowledge_plan(
            (first, second), learning_intent=intent
        )
        repeated = build_imported_knowledge_plan(
            (first, second), learning_intent=intent
        )
        first_chunk_ids = {chunk.chunk_id for chunk in first.chunks}
        second_chunk_ids = {chunk.chunk_id for chunk in second.chunks}
        source_counts = (
            sum(point.source_chunk_ids[0] in first_chunk_ids for point in plan.points),
            sum(point.source_chunk_ids[0] in second_chunk_ids for point in plan.points),
        )

        self.assertEqual(len(plan.points), intent.card_count.hard_max)
        self.assertEqual(source_counts, (3, 3))
        self.assertEqual(plan.plan_id, repeated.plan_id)
        self.assertEqual(
            tuple(point.point_id for point in plan.points),
            tuple(point.point_id for point in repeated.points),
        )
        self.assertTrue(
            all(
                set(point.source_chunk_ids).issubset(set(plan.chunk_ids))
                for point in plan.points
            )
        )

    def test_batch_helper_preserves_intent_and_includes_it_in_plan_identity(self):
        document, chunks, analysis = _matrix_fixture()
        result = DocumentImportWorkerResult(
            document=document,
            file_type="markdown",
            importer_name="fixture",
            analysis=analysis,
            chunks=chunks,
        )
        core_intent = LearningIntent(
            LearningGoal.CORE_UNDERSTANDING,
            ContentDepth.CORE,
            CardCountPreference(8, 12, 12),
        )
        exam_intent = replace(core_intent, goal=LearningGoal.EXAM_REVIEW)

        core = build_imported_knowledge_plan((result,), learning_intent=core_intent)
        exam = build_imported_knowledge_plan((result,), learning_intent=exam_intent)

        self.assertEqual(core.learning_intent, core_intent)
        self.assertEqual(exam.learning_intent, exam_intent)
        self.assertNotEqual(core.plan_id, exam.plan_id)
        self.assertTrue(
            all(point.learning_goal is core_intent.goal for point in core.points)
        )
        self.assertTrue(
            all(point.coverage_status is CoverageStatus.PLANNED for point in core.points)
        )

    def test_full_card_count_intent_participates_in_local_and_imported_plan_ids(self):
        document, chunks, analysis = _matrix_fixture()
        first_intent = LearningIntent(
            LearningGoal.CORE_UNDERSTANDING,
            ContentDepth.DETAILED,
            CardCountPreference(1, 12, 12),
        )
        second_intent = replace(
            first_intent,
            card_count=CardCountPreference(8, 12, 12),
        )
        first_local = build_local_knowledge_plan(
            document, chunks, analysis, learning_intent=first_intent
        )
        second_local = build_local_knowledge_plan(
            document, chunks, analysis, learning_intent=second_intent
        )
        self.assertEqual(
            tuple(point.point_id for point in first_local.points),
            tuple(point.point_id for point in second_local.points),
        )
        self.assertNotEqual(first_local.plan_id, second_local.plan_id)

        result = DocumentImportWorkerResult(
            document=document,
            file_type="markdown",
            importer_name="fixture",
            analysis=analysis,
            chunks=chunks,
        )
        first_imported = build_imported_knowledge_plan(
            (result,), learning_intent=first_intent
        )
        second_imported = build_imported_knowledge_plan(
            (result,), learning_intent=second_intent
        )
        self.assertEqual(
            tuple(point.point_id for point in first_imported.points),
            tuple(point.point_id for point in second_imported.points),
        )
        self.assertNotEqual(first_imported.plan_id, second_imported.plan_id)


if __name__ == "__main__":
    unittest.main()
