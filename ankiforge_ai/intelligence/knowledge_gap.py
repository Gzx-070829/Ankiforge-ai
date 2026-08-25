"""Pure, session-local self-assessment guidance for grounded knowledge plans."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, replace
from enum import Enum

from .learning_intent import KnowledgePointPriority
from .planning import KnowledgePlan, build_knowledge_plan_id


_SAFE_POINT_ID = re.compile(r"^point-[a-f0-9]{16}$")
_MAX_DIAGNOSTIC_ITEMS = 5
_PRIORITY_ORDER = {
    KnowledgePointPriority.ESSENTIAL: 0,
    KnowledgePointPriority.IMPORTANT: 1,
    KnowledgePointPriority.OPTIONAL: 2,
}
_PROMPT_STEMS = {
    "concept": "Review the concept {title} and select your current review status.",
    "definition": "Review the definition {title} and select your current review status.",
    "comparison": "Review the comparison {title} and select your current review status.",
    "process": "Review the process {title} and select your current review status.",
    "formula": "Review the formula {title} and select your current review status.",
    "code": "Review the code topic {title} and select your current review status.",
    "table": "Review the table relationship {title} and select your current review status.",
    "transcript": "Review the transcript topic {title} and select your current review status.",
    "mistake": "Review the common mistake {title} and select your current review status.",
    "exam": "Review the exam topic {title} and select your current review status.",
    "fact": "Review the fact {title} and select your current review status.",
}


def _knowledge_gap_session_id(plan: KnowledgePlan) -> str:
    point_ids = tuple(sorted(point.point_id for point in plan.points))
    digest = hashlib.sha256(
        "\x1f".join(
            (
                plan.document_id,
                plan.source,
                plan.planning_version,
                repr(plan.learning_intent.to_safe_dict()),
                *plan.chunk_ids,
                *point_ids,
            )
        ).encode("utf-8")
    ).hexdigest()[:16]
    return f"gap-session-{digest}"


class KnowledgeStatus(str, Enum):
    UNKNOWN = "unknown"
    MASTERED = "mastered"
    UNCERTAIN = "uncertain"
    NEEDS_REVIEW = "needs_review"


@dataclass(frozen=True, repr=False)
class DiagnosticQuestion:
    question_id: str
    knowledge_point_id: str
    prompt: str
    source_label: str = ""

    def __post_init__(self) -> None:
        if not isinstance(self.question_id, str) or not self.question_id or len(self.question_id) > 64:
            raise ValueError("question_id must be a bounded non-empty string")
        if not isinstance(self.knowledge_point_id, str) or not _SAFE_POINT_ID.fullmatch(self.knowledge_point_id):
            raise ValueError("knowledge_point_id must be a safe stable identifier")
        if not isinstance(self.prompt, str) or not self.prompt.strip() or len(self.prompt) > 320:
            raise ValueError("prompt must be a bounded non-empty string")
        if not isinstance(self.source_label, str) or len(self.source_label) > 256:
            raise ValueError("source_label must be a bounded string")

    def __repr__(self) -> str:
        return (
            "DiagnosticQuestion("
            f"question_id={self.question_id!r}, "
            f"knowledge_point_id={self.knowledge_point_id!r})"
        )


@dataclass(frozen=True, repr=False)
class KnowledgeGapAssessment:
    statuses: tuple[tuple[str, KnowledgeStatus], ...] = ()
    session_id: str = ""

    def __post_init__(self) -> None:
        if isinstance(self.statuses, (str, bytes)):
            raise TypeError("statuses must be a bounded sequence")
        statuses = tuple(self.statuses)
        if len(statuses) > _MAX_DIAGNOSTIC_ITEMS:
            raise ValueError("statuses must contain at most five entries")
        normalized = []
        for item in statuses:
            if not isinstance(item, tuple) or len(item) != 2:
                raise ValueError("status entries must be point ID/status pairs")
            point_id, raw_status = item
            if not isinstance(point_id, str) or not _SAFE_POINT_ID.fullmatch(point_id):
                raise ValueError("status entries must use safe point IDs")
            try:
                status = KnowledgeStatus(raw_status)
            except (TypeError, ValueError):
                raise ValueError("status entries must use supported statuses") from None
            normalized.append((point_id, status))
        if len({point_id for point_id, _ in normalized}) != len(normalized):
            raise ValueError("status entries must not repeat a point ID")
        if (
            not isinstance(self.session_id, str)
            or (
                self.session_id
                and not re.fullmatch(r"gap-session-[a-f0-9]{16}", self.session_id)
            )
        ):
            raise ValueError("session_id must be an opaque plan-session identifier")
        object.__setattr__(self, "statuses", tuple(normalized))

    @classmethod
    def for_plan(cls, plan: KnowledgePlan, statuses=()):
        if not isinstance(plan, KnowledgePlan):
            raise TypeError("plan must be a KnowledgePlan")
        return cls(tuple(statuses), _knowledge_gap_session_id(plan))

    def belongs_to(self, plan: KnowledgePlan) -> bool:
        if not isinstance(plan, KnowledgePlan):
            raise TypeError("plan must be a KnowledgePlan")
        return bool(self.session_id) and self.session_id == _knowledge_gap_session_id(
            plan
        )

    def __repr__(self) -> str:
        return f"KnowledgeGapAssessment(status_count={len(self.statuses)})"


@dataclass(frozen=True, repr=False)
class KnowledgeGapAdjustment:
    original_plan: KnowledgePlan
    adjusted_plan: KnowledgePlan
    skipped_mastered_point_ids: tuple[str, ...]
    assessment: KnowledgeGapAssessment

    def __post_init__(self) -> None:
        if not isinstance(self.original_plan, KnowledgePlan) or not isinstance(self.adjusted_plan, KnowledgePlan):
            raise TypeError("adjustment plans must be KnowledgePlan instances")
        if not isinstance(self.assessment, KnowledgeGapAssessment):
            raise TypeError("assessment must be a KnowledgeGapAssessment")
        skipped = tuple(self.skipped_mastered_point_ids)
        if any(not isinstance(point_id, str) or not _SAFE_POINT_ID.fullmatch(point_id) for point_id in skipped):
            raise ValueError("skipped mastered point IDs must be safe")
        object.__setattr__(self, "skipped_mastered_point_ids", skipped)

    def __repr__(self) -> str:
        return (
            "KnowledgeGapAdjustment("
            f"status_count={len(self.assessment.statuses)}, "
            f"skipped_mastered_count={len(self.skipped_mastered_point_ids)})"
        )


def build_diagnostic_questions(
    plan: KnowledgePlan,
    *,
    max_questions: int = 5,
) -> tuple[DiagnosticQuestion, ...]:
    """Build up to three essential-point status prompts without any external call."""
    if not isinstance(plan, KnowledgePlan):
        raise TypeError("plan must be a KnowledgePlan")
    if isinstance(max_questions, bool) or not isinstance(max_questions, int) or not 1 <= max_questions <= _MAX_DIAGNOSTIC_ITEMS:
        raise ValueError("max_questions must be between 1 and 5")
    essential = tuple(
        point for point in plan.points
        if point.priority is KnowledgePointPriority.ESSENTIAL
    )
    # The normal session check-in is intentionally short; callers may still bound it lower.
    count = min(len(essential), max_questions, 3)
    return tuple(
        DiagnosticQuestion(
            question_id=f"gap-{index:02d}-{point.point_id[-8:]}",
            knowledge_point_id=point.point_id,
            prompt=_PROMPT_STEMS[point.point_type].format(title=point.title),
            source_label=(point.source_locations[0].file_label if point.source_locations else ""),
        )
        for index, point in enumerate(essential[:count], start=1)
    )


def knowledge_gap_status_payload(
    assessment: KnowledgeGapAssessment,
) -> dict[str, str]:
    """Return the sole safe hand-off: point IDs and user-selected statuses."""
    if not isinstance(assessment, KnowledgeGapAssessment):
        raise TypeError("assessment must be a KnowledgeGapAssessment")
    return {
        point_id: status.value
        for point_id, status in sorted(assessment.statuses)
    }


def apply_knowledge_gap_assessment(
    plan: KnowledgePlan,
    assessment: KnowledgeGapAssessment | None,
    *,
    include_mastered: bool = False,
) -> KnowledgeGapAdjustment:
    """Deterministically prioritize a user's own status selections within the hard cap."""
    if not isinstance(plan, KnowledgePlan):
        raise TypeError("plan must be a KnowledgePlan")
    if not isinstance(include_mastered, bool):
        raise TypeError("include_mastered must be a bool")
    if assessment is None:
        assessment = KnowledgeGapAssessment()
    if not isinstance(assessment, KnowledgeGapAssessment):
        raise TypeError("assessment must be a KnowledgeGapAssessment or None")
    if not assessment.statuses:
        return KnowledgeGapAdjustment(plan, plan, (), assessment)
    if not assessment.belongs_to(plan):
        raise ValueError("knowledge gap assessment session does not match the plan")

    status_by_id = dict(assessment.statuses)
    known_ids = {point.point_id for point in plan.points}
    unknown_ids = set(status_by_id) - known_ids
    if unknown_ids:
        raise ValueError("assessment references points outside the plan")

    adjusted = []
    skipped_mastered = []
    for original_index, point in enumerate(plan.points):
        status = status_by_id.get(point.point_id, KnowledgeStatus.UNKNOWN)
        priority = _adjusted_priority(point.priority, status)
        desired = point.desired_card_count
        if status is KnowledgeStatus.MASTERED:
            if include_mastered:
                desired = 1
            else:
                desired = 0
                skipped_mastered.append(point.point_id)
        adjusted.append((
            _PRIORITY_ORDER[priority],
            _status_sort_order(status),
            original_index,
            replace(point, priority=priority, desired_card_count=desired),
        ))

    ordered_points = tuple(item[-1] for item in sorted(adjusted, key=lambda item: item[:3]))
    reconciled = _reconcile_card_counts(ordered_points, plan.learning_intent.card_count.hard_max)
    adjusted_plan_id = build_knowledge_plan_id(
        document_id=plan.document_id,
        source=plan.source,
        learning_intent=plan.learning_intent,
        planning_version=plan.planning_version,
        point_ids=(point.point_id for point in reconciled),
    )
    return KnowledgeGapAdjustment(
        original_plan=plan,
        adjusted_plan=replace(plan, plan_id=adjusted_plan_id, points=reconciled),
        skipped_mastered_point_ids=tuple(skipped_mastered),
        assessment=assessment,
    )


def _adjusted_priority(priority: KnowledgePointPriority, status: KnowledgeStatus) -> KnowledgePointPriority:
    if status is KnowledgeStatus.NEEDS_REVIEW:
        return _promote(priority)
    if status is KnowledgeStatus.MASTERED:
        return _demote(priority)
    return priority


def _promote(priority: KnowledgePointPriority) -> KnowledgePointPriority:
    return {
        KnowledgePointPriority.OPTIONAL: KnowledgePointPriority.IMPORTANT,
        KnowledgePointPriority.IMPORTANT: KnowledgePointPriority.ESSENTIAL,
        KnowledgePointPriority.ESSENTIAL: KnowledgePointPriority.ESSENTIAL,
    }[priority]


def _demote(priority: KnowledgePointPriority) -> KnowledgePointPriority:
    return {
        KnowledgePointPriority.ESSENTIAL: KnowledgePointPriority.IMPORTANT,
        KnowledgePointPriority.IMPORTANT: KnowledgePointPriority.OPTIONAL,
        KnowledgePointPriority.OPTIONAL: KnowledgePointPriority.OPTIONAL,
    }[priority]


def _status_sort_order(status: KnowledgeStatus) -> int:
    return {
        KnowledgeStatus.NEEDS_REVIEW: 0,
        KnowledgeStatus.UNCERTAIN: 1,
        KnowledgeStatus.UNKNOWN: 2,
        KnowledgeStatus.MASTERED: 3,
    }[status]


def _reconcile_card_counts(points, hard_max: int):
    remaining = hard_max
    reconciled = []
    for point in points:
        desired = min(point.desired_card_count, remaining)
        reconciled.append(replace(point, desired_card_count=desired))
        remaining -= desired
    return tuple(reconciled)


__all__ = [
    "DiagnosticQuestion",
    "KnowledgeGapAdjustment",
    "KnowledgeGapAssessment",
    "KnowledgeStatus",
    "apply_knowledge_gap_assessment",
    "build_diagnostic_questions",
    "knowledge_gap_status_payload",
]
