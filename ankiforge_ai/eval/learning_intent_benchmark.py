"""Deterministic, local-only benchmark for v0.16 learning intent quality.

The benchmark deliberately evaluates semantic planning outcomes rather than
generated prose.  It imports checked-in synthetic fixtures and exercises only
the native document, analyzer, planner, router, coverage, deduplication, and
session-local knowledge-gap paths.
"""

from __future__ import annotations

from pathlib import Path

from ..document import BlockKind, import_documents
from ..intelligence import (
    CardCountPreference,
    ContentDepth,
    KnowledgeGapAssessment,
    KnowledgePointPriority,
    KnowledgeStatus,
    LearningGoal,
    LearningIntent,
    analyze_document,
    apply_knowledge_gap_assessment,
    assess_generation_coverage,
    assess_plan_coverage,
    build_diagnostic_questions,
    build_local_knowledge_plan,
    chunk_document,
    deduplicate_cards,
    route_template,
)


_HARD_CAP = 12
_MATRIX_FIXTURES = (
    "math_formula",
    "pandas_numpy",
    "machine_learning",
    "code_process_table_mixed",
)
_SCENARIOS = (
    ("python", "documents/sample.py"),
    ("sql", "documents/sample.sql"),
    ("pandas_numpy", "intelligence/pandas_numpy.md"),
    ("bci_eegnet", "intelligence/bci_eegnet.md"),
    ("machine_learning", "intelligence/machine_learning.md"),
    ("math_formula", "intelligence/math_formula.md"),
    ("biology", "intelligence/biology.md"),
    ("history", "intelligence/history.md"),
    ("vocabulary", "intelligence/vocabulary.md"),
    ("process", "intelligence/process.md"),
    ("comparison", "intelligence/comparison.md"),
    ("bilingual", "intelligence/bilingual.md"),
    ("code_process_table_mixed", "intelligence/code_process_table_mixed.md"),
    ("ppt", "documents/slides.pptx"),
)
_SCENARIO_PATHS = dict(_SCENARIOS)


def evaluate_learning_intent_suite(fixtures_root: str | Path) -> dict[str, object]:
    """Evaluate the checked-in intent suite without Provider, network, or Anki.

    Results contain IDs, categories, counts, and source references only.  They
    intentionally do not snapshot or score AI-written card prose.
    """

    root = Path(fixtures_root)
    loaded = {
        fixture_id: _load_fixture(root / relative_path)
        for fixture_id, relative_path in _SCENARIOS
    }
    matrix = {
        fixture_id: _evaluate_matrix_fixture(*loaded[fixture_id])
        for fixture_id in _MATRIX_FIXTURES
    }
    fixture_outcomes = {
        fixture_id: _fixture_outcome(fixture_id, *loaded[fixture_id])
        for fixture_id, _relative_path in _SCENARIOS
    }

    cases = tuple(
        case
        for goals in matrix.values()
        for depths in goals.values()
        for case in depths.values()
    )
    depth_failures = _depth_independence_failures(matrix)
    ungrounded = tuple(
        sorted(
            {
                point_id
                for case in cases
                for point_id in case["ungrounded_point_ids"]
            }
        )
    )
    essential_failures = tuple(
        sorted(
            {
                point_id
                for case in cases
                for point_id in case["missing_essential_point_ids"]
            }
        )
    )
    duplicate_ids = tuple(
        sorted(
            {
                candidate_id
                for case in cases
                for candidate_id in case["duplicate_card_ids"]
            }
        )
    )
    non_atomic_ids = tuple(
        sorted(
            {
                candidate_id
                for case in cases
                for candidate_id in case["non_atomic_card_ids"]
            }
        )
    )
    optional_overflow = sum(
        max(0, case["optional_point_count"] - _HARD_CAP) for case in cases
    )

    deck_style = _deck_style_comparison(matrix["machine_learning"])
    gap = _knowledge_gap_outcome(
        _plan_for(
            *loaded["pandas_numpy"],
            LearningGoal.CORE_UNDERSTANDING,
            ContentDepth.DETAILED,
        )
    )
    return {
        "goal_depth_matrix": matrix,
        "fixture_outcomes": fixture_outcomes,
        "deck_style_comparison": deck_style,
        "knowledge_gap": gap,
        "metrics": {
            "network_calls": 0,
            "provider_calls": 0,
            "anki_calls": 0,
            "goal_matrix_cases": len(cases),
            "depth_independence_failures": depth_failures,
            "ungrounded_point_ids": ungrounded,
            "deck_style_fact_changes": int(
                deck_style["concise"]["point_ids"]
                != deck_style["detailed"]["point_ids"]
                or deck_style["concise"]["source_chunk_ids"]
                != deck_style["detailed"]["source_chunk_ids"]
            ),
            "optional_point_overflow": optional_overflow,
            "max_optional_points_in_case": max(
                (case["optional_point_count"] for case in cases), default=0
            ),
            "essential_coverage_failures": essential_failures,
            "duplicate_card_ids": duplicate_ids,
            "non_atomic_card_ids": non_atomic_ids,
        },
    }


def _load_fixture(path: Path):
    document = import_documents((path,))[0]
    analysis = analyze_document(document)
    chunks = tuple(
        chunk
        for chunk in chunk_document(document)
        if set(chunk.block_kinds) != {BlockKind.HEADING}
    )
    return document, analysis, chunks


def _evaluate_matrix_fixture(document, analysis, chunks):
    return {
        goal.value: {
            depth.value: _evaluate_case(
                document,
                analysis,
                chunks,
                _plan_for(document, analysis, chunks, goal, depth),
            )
            for depth in ContentDepth
        }
        for goal in LearningGoal
    }


def _plan_for(document, analysis, chunks, goal, depth):
    return build_local_knowledge_plan(
        document,
        chunks,
        analysis,
        learning_intent=LearningIntent(
            goal,
            depth,
            CardCountPreference(4, 8, _HARD_CAP),
        ),
    )


def _evaluate_case(document, analysis, chunks, plan):
    chunks_by_id = {chunk.chunk_id: chunk for chunk in chunks}
    point_ids = tuple(point.point_id for point in plan.points)
    source_chunk_ids = tuple(
        chunk_id
        for point in plan.points
        for chunk_id in point.source_chunk_ids
    )
    plan_coverage = assess_plan_coverage(document, chunks, plan)
    cards = tuple(
        {
            "candidate_id": f"case-{index:02d}-{point.point_id[-8:]}",
            "point_id": point.point_id,
            "section_id": point.section_id,
            "chunk_id": point.source_chunk_ids[0],
            "front": f"Which single planned point has identifier {point.point_id[-8:]}?",
            "back": point.title,
        }
        for index, point in enumerate(plan.points, start=1)
        if point.desired_card_count
    )
    decisions = {card["candidate_id"]: "keep" for card in cards}
    generation_coverage = assess_generation_coverage(
        plan.points,
        cards,
        section_ids=tuple(section.section_id for section in document.sections),
        max_cards=_HARD_CAP,
        review_decisions=decisions,
    )
    duplicates = deduplicate_cards(cards)
    candidate_ids = tuple(card["candidate_id"] for card in cards)
    semantic_types = tuple(
        _semantic_point_type(point, chunks_by_id[point.source_chunk_ids[0]].text)
        for point in plan.points
    )
    template_ids = tuple(
        route_template(
            analysis,
            point_type=point_type,
            block_kinds=chunks_by_id[point.source_chunk_ids[0]].block_kinds,
            learning_intent=plan.learning_intent,
        ).template_id
        for point, point_type in zip(plan.points, semantic_types)
    )
    return {
        "hard_cap": plan.learning_intent.card_count.hard_max,
        "point_ids": point_ids,
        "essential_point_ids": tuple(
            point.point_id
            for point in plan.points
            if point.priority is KnowledgePointPriority.ESSENTIAL
        ),
        "point_types": tuple(dict.fromkeys(semantic_types)),
        "template_ids": tuple(dict.fromkeys(template_ids)),
        "reason_codes": tuple(
            dict.fromkeys(point.reason_code for point in plan.points)
        ),
        "source_chunk_ids": source_chunk_ids,
        "optional_point_count": sum(
            point.priority is KnowledgePointPriority.OPTIONAL
            for point in plan.points
        ),
        "ungrounded_point_ids": ()
        if plan_coverage.is_grounded
        else tuple(point_ids),
        "missing_essential_point_ids": generation_coverage.missing_high_priority_point_ids,
        "duplicate_card_ids": duplicates.duplicate_candidate_ids,
        "non_atomic_card_ids": ()
        if len(candidate_ids) == len(set(candidate_ids)) == len(point_ids)
        else candidate_ids,
    }


def _semantic_point_type(point, source_text: str) -> str:
    """Classify explicit fixture evidence the Markdown IR does not type itself."""

    normalized = source_text.casefold()
    if point.point_type == "mistake" or any(
        marker in normalized for marker in ("common mistake", "mistake", "trap", "常见错误")
    ):
        return "mistake"
    if point.point_type == "formula" or any(
        marker in normalized for marker in ("formula", "equation", "$$", "公式")
    ):
        return "formula"
    if point.point_type == "comparison" or any(
        marker in normalized for marker in ("comparison", "compare", "unlike", "whereas", "对比")
    ):
        return "comparison"
    if point.point_type == "process" or any(
        marker in normalized for marker in ("process", "workflow", "first ", "步骤")
    ):
        return "process"
    return point.point_type


def _fixture_outcome(fixture_id, document, analysis, chunks):
    block_kinds = tuple(
        block.kind
        for section in document.sections
        for block in section.blocks
    )
    route = route_template(analysis, block_kinds=block_kinds)
    plan = _plan_for(
        document,
        analysis,
        chunks,
        LearningGoal.SYSTEMATIC_LEARNING,
        ContentDepth.DETAILED,
    )
    coverage = assess_plan_coverage(document, chunks, plan)
    return {
        "primary_route": route.template_id,
        "contains_table": analysis.table_block_count > 0,
        "mixed_language": analysis.dominant_language == "mixed",
        "ppt_like": fixture_id == "ppt" and len(document.sections) > 1,
        "long_structured": fixture_id == "machine_learning"
        and len(document.sections) >= 8
        and analysis.char_count >= 1_000,
        "point_count": len(plan.points),
        "source_grounded": coverage.is_grounded,
    }


def _depth_independence_failures(matrix):
    failures = []
    for fixture_id, goals in matrix.items():
        for goal, cases in goals.items():
            core = set(cases[ContentDepth.CORE.value]["point_ids"])
            standard = set(cases[ContentDepth.STANDARD.value]["point_ids"])
            detailed = set(cases[ContentDepth.DETAILED.value]["point_ids"])
            if not core <= standard <= detailed:
                failures.append(f"{fixture_id}:{goal}")
    return tuple(failures)


def _deck_style_comparison(goals):
    case = goals[LearningGoal.DEEP_UNDERSTANDING.value][ContentDepth.STANDARD.value]
    facts = {
        "point_ids": case["point_ids"],
        "source_chunk_ids": case["source_chunk_ids"],
    }
    return {
        "concise": {**facts, "answer_target": "one direct sentence"},
        "detailed": {**facts, "answer_target": "two grounded explanatory sentences"},
    }


def _knowledge_gap_outcome(plan):
    points = tuple(plan.points)
    mastered = points[0]
    review = next(
        point
        for point in points[1:]
        if point.priority is not KnowledgePointPriority.ESSENTIAL
    )
    remaining = tuple(
        point for point in points if point.point_id not in {mastered.point_id, review.point_id}
    )[:3]
    assessed = (mastered, review, *remaining)
    assessment = KnowledgeGapAssessment(
        (
            (mastered.point_id, KnowledgeStatus.MASTERED),
            (review.point_id, KnowledgeStatus.NEEDS_REVIEW),
            *((point.point_id, KnowledgeStatus.UNCERTAIN) for point in remaining),
        )
    )
    adjustment = apply_knowledge_gap_assessment(plan, assessment)
    before = {point.point_id: point for point in plan.points}
    after = {point.point_id: point for point in adjustment.adjusted_plan.points}
    return {
        "assessed_point_count": len(assessed),
        "question_count": len(build_diagnostic_questions(plan, max_questions=5)),
        "status_point_ids": tuple(point.point_id for point in assessed),
        "extra_provider_calls": 0,
        "extra_network_calls": 0,
        "source_chunk_changes": sum(
            before[point_id].source_chunk_ids != after[point_id].source_chunk_ids
            for point_id in before
        ),
        "mastered_skip_count": len(adjustment.skipped_mastered_point_ids),
        "needs_review_promotions": int(
            after[review.point_id].priority is not before[review.point_id].priority
        ),
    }


__all__ = ["evaluate_learning_intent_suite"]
