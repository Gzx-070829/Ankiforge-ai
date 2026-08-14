"""Bilingual, presentation-only learning plan summaries."""

from __future__ import annotations

from dataclasses import dataclass

from ..intelligence import (
    ContentDepth,
    KnowledgePointPriority,
    LearningGoal,
)
from ..intelligence.deck_style import DeckStyleProfile
from ..intelligence.knowledge_gap import KnowledgeGapAdjustment
from ..intelligence.planning import KnowledgePlan
from .product_i18n import product_text


_GOAL_KEYS = {
    LearningGoal.CORE_UNDERSTANDING: "learning_goal_core",
    LearningGoal.SYSTEMATIC_LEARNING: "learning_goal_systematic",
    LearningGoal.EXAM_REVIEW: "learning_goal_exam",
    LearningGoal.DEEP_UNDERSTANDING: "learning_goal_deep",
}
_DEPTH_KEYS = {
    ContentDepth.CORE: "content_depth_core",
    ContentDepth.STANDARD: "content_depth_standard",
    ContentDepth.DETAILED: "content_depth_detailed",
}


@dataclass(frozen=True, repr=False)
class LearningPlanView:
    goal_label: str
    depth_label: str
    essential_count: int
    important_count: int
    candidate_range: str
    call_range: str
    deck_style_summary: str
    gap_summary: str

    def __repr__(self) -> str:
        return (
            "LearningPlanView("
            f"goal_label={self.goal_label!r}, depth_label={self.depth_label!r}, "
            f"essential_count={self.essential_count}, "
            f"important_count={self.important_count}, "
            f"candidate_range={self.candidate_range!r}, "
            f"call_range={self.call_range!r}, "
            f"deck_style_summary={self.deck_style_summary!r}, "
            f"gap_summary={self.gap_summary!r})"
        )


def present_learning_plan(
    plan,
    estimate,
    *,
    language,
    deck_style_profile,
    gap_adjustment,
) -> LearningPlanView:
    if not isinstance(plan, KnowledgePlan):
        raise TypeError("plan must be a KnowledgePlan")
    if language not in {"zh", "en"}:
        raise ValueError("language must be zh or en")
    if not isinstance(deck_style_profile, DeckStyleProfile):
        raise TypeError("deck_style_profile must be a DeckStyleProfile")
    if gap_adjustment is not None and not isinstance(
        gap_adjustment, KnowledgeGapAdjustment
    ):
        raise TypeError("gap_adjustment must be a KnowledgeGapAdjustment or None")
    if (
        gap_adjustment is not None
        and gap_adjustment.original_plan != plan
    ):
        raise ValueError("gap_adjustment must belong to the presented plan")
    display_plan = (
        gap_adjustment.adjusted_plan
        if gap_adjustment is not None
        else plan
    )

    candidate_min = _bounded_estimate_value(
        estimate, "estimated_card_min", plan.learning_intent.card_count.preferred_min
    )
    candidate_max = _bounded_estimate_value(
        estimate, "estimated_card_max", plan.learning_intent.card_count.preferred_max
    )
    candidate_max = min(candidate_max, plan.learning_intent.card_count.hard_max)
    candidate_min = min(candidate_min, candidate_max)
    call_min = _bounded_estimate_value(estimate, "estimated_call_min", 1)
    call_max = _bounded_estimate_value(estimate, "estimated_call_max", call_min)
    if call_max < call_min:
        call_max = call_min

    essential = sum(
        point.priority is KnowledgePointPriority.ESSENTIAL
        for point in display_plan.points
    )
    important = sum(
        point.priority is KnowledgePointPriority.IMPORTANT
        for point in display_plan.points
    )
    mastered = (
        sum(
            status.value == "mastered"
            for _point_id, status in gap_adjustment.assessment.statuses
        )
        if gap_adjustment is not None
        else 0
    )
    return LearningPlanView(
        goal_label=product_text(language, _GOAL_KEYS[plan.learning_intent.goal]),
        depth_label=product_text(language, _DEPTH_KEYS[plan.learning_intent.depth]),
        essential_count=essential,
        important_count=important,
        candidate_range=product_text(
            language,
            "learning_plan_candidate_range",
            minimum=candidate_min,
            maximum=candidate_max,
        ),
        call_range=product_text(
            language,
            "learning_plan_call_range",
            minimum=call_min,
            maximum=call_max,
        ),
        deck_style_summary=product_text(
            language,
            "deck_style_ready" if deck_style_profile.enabled else "deck_style_off",
        ),
        gap_summary=product_text(
            language,
            "knowledge_gap_mastered_deprioritized" if mastered else "knowledge_gap_off",
            count=mastered,
        ),
    )


def _bounded_estimate_value(estimate, name: str, default: int) -> int:
    value = getattr(estimate, name, default) if estimate is not None else default
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ValueError(f"{name} must be a non-negative integer")
    return value


__all__ = ["LearningPlanView", "present_learning_plan"]
