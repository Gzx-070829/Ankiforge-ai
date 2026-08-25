"""Local, deterministic learning-intent recommendations from reviewed documents."""

from __future__ import annotations

import math
import re

from ..document import BlockKind, DocumentIR
from .analyzer import analyze_document
from .learning_intent import (
    CardCountPreference,
    ContentDepth,
    LearningGoal,
    LearningIntent,
    LearningIntentRecommendation,
)
from .models import DocumentAnalysis


_EXAM_CUE = re.compile(r"\b(?:exam|objective|question|quiz|test)\b", re.IGNORECASE)
_DEFINITION_OR_FORMULA_CUE = re.compile(
    r"\b(?:definition|define|formula|equation)\b", re.IGNORECASE
)
_DEEP_CUE = re.compile(
    r"\b(?:mechanism|why|causal|cause|assumption)\b", re.IGNORECASE
)
_COMPARISON_OR_PROCESS_CUE = re.compile(
    r"\b(?:compare|comparison|versus|vs\.?|unlike|difference|process|step)\b",
    re.IGNORECASE,
)
_MAX_SIGNAL_CHARS = 120_000
_DEPTH_FACTORS = {
    ContentDepth.CORE: 0.45,
    ContentDepth.STANDARD: 0.75,
    ContentDepth.DETAILED: 1.00,
}
_GOAL_FACTORS = {
    LearningGoal.CORE_UNDERSTANDING: 0.75,
    LearningGoal.SYSTEMATIC_LEARNING: 1.00,
    LearningGoal.EXAM_REVIEW: 1.15,
    LearningGoal.DEEP_UNDERSTANDING: 0.90,
}
_ANSWER_DETAIL = {
    LearningGoal.CORE_UNDERSTANDING: "concise_core",
    LearningGoal.SYSTEMATIC_LEARNING: "balanced",
    LearningGoal.EXAM_REVIEW: "precise_recall",
    LearningGoal.DEEP_UNDERSTANDING: "mechanism_focused",
}
_CRITIC_EXPECTATIONS = {
    LearningGoal.CORE_UNDERSTANDING: ("core_concept",),
    LearningGoal.SYSTEMATIC_LEARNING: ("systematic_coverage",),
    LearningGoal.EXAM_REVIEW: ("precise_recall",),
    LearningGoal.DEEP_UNDERSTANDING: ("mechanism_explanation",),
}


def recommend_learning_intent(
    document: DocumentIR,
    analysis: DocumentAnalysis | None = None,
    *,
    depth: ContentDepth = ContentDepth.STANDARD,
) -> LearningIntentRecommendation:
    """Recommend a bounded intent without providers, UI, or collection access."""

    if not isinstance(document, DocumentIR):
        raise TypeError("document must be a DocumentIR")
    if analysis is not None and not isinstance(analysis, DocumentAnalysis):
        raise TypeError("analysis must be a DocumentAnalysis or None")
    try:
        resolved_depth = ContentDepth(depth)
    except (TypeError, ValueError) as exc:
        raise ValueError("depth must be a supported ContentDepth") from exc

    resolved_analysis = analysis if analysis is not None else analyze_document(document)
    goal = _goal_from_signals(document, resolved_analysis)
    preferred_max = _preferred_max(
        resolved_analysis.estimated_knowledge_points,
        resolved_depth,
        goal,
    )
    intent = LearningIntent(
        goal=goal,
        depth=resolved_depth,
        card_count=CardCountPreference(
            preferred_min=math.ceil(preferred_max * 0.7),
            preferred_max=preferred_max,
            hard_max=preferred_max,
        ),
    )
    return LearningIntentRecommendation(
        intent=intent,
        reason_code=f"goal.{goal.value}",
        confidence=_confidence_for_goal(goal),
    )


def answer_detail_for_intent(intent: LearningIntent) -> str:
    if not isinstance(intent, LearningIntent):
        raise TypeError("intent must be a LearningIntent")
    return _ANSWER_DETAIL[intent.goal]


def critic_expectations_for_intent(intent: LearningIntent) -> tuple[str, ...]:
    if not isinstance(intent, LearningIntent):
        raise TypeError("intent must be a LearningIntent")
    return _CRITIC_EXPECTATIONS[intent.goal] + ("source_grounded", "atomic")


def _goal_from_signals(document: DocumentIR, analysis: DocumentAnalysis) -> LearningGoal:
    text = _document_signal_text(document)
    has_exam = bool(_EXAM_CUE.search(text))
    has_definition_or_formula = bool(_DEFINITION_OR_FORMULA_CUE.search(text)) or bool(
        analysis.definition_count or analysis.formula_count
    )
    if has_exam and has_definition_or_formula:
        return LearningGoal.EXAM_REVIEW

    has_deep_cue = bool(_DEEP_CUE.search(text))
    has_comparison_or_process = bool(_COMPARISON_OR_PROCESS_CUE.search(text)) or bool(
        analysis.comparison_count or analysis.process_count
    )
    if has_deep_cue and has_comparison_or_process:
        return LearningGoal.DEEP_UNDERSTANDING

    list_blocks = sum(
        block.kind in {BlockKind.LIST, BlockKind.LIST_ITEM}
        for section in document.sections
        for block in section.blocks
    )
    if analysis.section_count >= 3 or list_blocks >= 3:
        return LearningGoal.SYSTEMATIC_LEARNING
    return LearningGoal.CORE_UNDERSTANDING


def _document_signal_text(document: DocumentIR) -> str:
    remaining = _MAX_SIGNAL_CHARS
    pieces: list[str] = []
    for section in document.sections:
        for value in (section.heading, *(block.text for block in section.blocks)):
            if not value or remaining <= 0:
                continue
            piece = value[:remaining]
            pieces.append(piece)
            remaining -= len(piece)
    return "\n".join(pieces)


def _preferred_max(
    estimated_knowledge_points: int,
    depth: ContentDepth,
    goal: LearningGoal,
) -> int:
    raw_max = math.ceil(
        estimated_knowledge_points * _DEPTH_FACTORS[depth] * _GOAL_FACTORS[goal]
    )
    return min(30, max(1, raw_max))


def _confidence_for_goal(goal: LearningGoal) -> str:
    return "high" if goal is not LearningGoal.CORE_UNDERSTANDING else "medium"
