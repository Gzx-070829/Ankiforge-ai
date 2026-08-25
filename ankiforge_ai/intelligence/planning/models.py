"""Immutable knowledge-plan and coverage models."""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from itertools import islice

from ...document import DEFAULT_DOCUMENT_LIMITS, SourceLocation
from ..learning_intent import (
    CoverageStatus,
    KnowledgePointPriority,
    LearningGoal,
    LearningIntent,
)


_SAFE_PLAN_ID = re.compile(r"^plan-[a-f0-9]{16}$")
_SAFE_POINT_ID = re.compile(r"^point-[a-f0-9]{16}$")
_SAFE_CHUNK_ID = re.compile(r"^chunk-[a-f0-9]{16}$")
_SAFE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,127}$")
_SAFE_REASON_CODE = re.compile(r"^[a-z][a-z0-9_.-]{0,119}$")
_LEGACY_PRIORITY = {
    "high": KnowledgePointPriority.ESSENTIAL,
    "medium": KnowledgePointPriority.IMPORTANT,
    "low": KnowledgePointPriority.OPTIONAL,
}
_LEGACY_TEMPLATE = {"exam_answer": "exam"}
MAX_DOCUMENT_CHUNKS = 48
MAX_PLAN_POINTS = 96
MAX_POINT_SOURCE_CHUNKS = 4
SUPPORTED_POINT_TYPES = frozenset(
    {
        "concept",
        "definition",
        "comparison",
        "process",
        "formula",
        "code",
        "table",
        "transcript",
        "mistake",
        "exam",
        "fact",
    }
)
SUPPORTED_TEMPLATES = frozenset(
    {
        "concept",
        "definition",
        "compare_contrast",
        "process_steps",
        "formula_rule",
        "exam",
        "quick_review",
        "code_understanding",
        "mistake_trap",
        "table_relationship",
    }
)


@dataclass(frozen=True, repr=False)
class KnowledgePointPlan:
    knowledge_point_id: str
    title: str
    point_type: str
    learning_goal: LearningGoal
    priority: KnowledgePointPriority
    section_id: str
    source_chunk_ids: tuple[str, ...]
    source_locations: tuple[SourceLocation, ...]
    recommended_template_id: str
    rationale_internal: str
    coverage_status: CoverageStatus
    desired_card_count: int
    optional_detail: str | None
    confidence: float
    reason_code: str

    def __post_init__(self) -> None:
        if not isinstance(
            self.knowledge_point_id, str
        ) or not _SAFE_POINT_ID.fullmatch(
            self.knowledge_point_id
        ):
            raise ValueError("knowledge_point_id must be a safe stable identifier")
        try:
            learning_goal = LearningGoal(self.learning_goal)
        except (TypeError, ValueError):
            raise ValueError("learning_goal must be a supported LearningGoal") from None
        try:
            priority = KnowledgePointPriority(self.priority)
        except (TypeError, ValueError):
            raise ValueError("priority must be essential, important, or optional") from None
        try:
            coverage_status = CoverageStatus(self.coverage_status)
        except (TypeError, ValueError):
            raise ValueError("coverage_status must be a supported CoverageStatus") from None
        _validate_id(self.section_id, "section_id")
        for value, name, limit in (
            (self.title, "title", 240),
            (self.point_type, "point_type", 40),
            (self.section_id, "section_id", 128),
            (self.recommended_template_id, "recommended_template_id", 64),
            (self.rationale_internal, "rationale_internal", 240),
            (self.reason_code, "reason_code", 120),
        ):
            if not isinstance(value, str) or not value.strip() or len(value) > limit:
                raise ValueError(f"{name} must be a bounded non-empty string")
        if self.point_type not in SUPPORTED_POINT_TYPES:
            raise ValueError("point_type is unsupported")
        if self.recommended_template_id not in SUPPORTED_TEMPLATES:
            raise ValueError("recommended_template_id is unsupported")
        if not _SAFE_REASON_CODE.fullmatch(self.reason_code):
            raise ValueError("reason_code must be a safe bounded code")
        if (
            isinstance(self.desired_card_count, bool)
            or not isinstance(self.desired_card_count, int)
            or not 0 <= self.desired_card_count <= 2
        ):
            raise ValueError("desired_card_count must be within 0-2")
        if (
            isinstance(self.confidence, bool)
            or not isinstance(self.confidence, (int, float))
            or not 0 <= self.confidence <= 1
        ):
            raise ValueError("confidence must be within 0-1")
        if self.optional_detail is not None and (
            not isinstance(self.optional_detail, str)
            or len(self.optional_detail) > 240
        ):
            raise ValueError("optional_detail must be a bounded string or None")
        chunk_ids = _bounded_tuple(
            self.source_chunk_ids,
            MAX_POINT_SOURCE_CHUNKS,
            "source_chunk_ids",
        )
        if not chunk_ids or len(set(chunk_ids)) != len(chunk_ids):
            raise ValueError("source_chunk_ids must contain unique chunks")
        if not all(
            isinstance(chunk_id, str) and _SAFE_CHUNK_ID.fullmatch(chunk_id)
            for chunk_id in chunk_ids
        ):
            raise ValueError("source_chunk_ids must contain safe chunk IDs")
        locations = _bounded_tuple(
            self.source_locations,
            DEFAULT_DOCUMENT_LIMITS.max_document_blocks,
            "source_locations",
        )
        if not all(isinstance(location, SourceLocation) for location in locations):
            raise TypeError("source_locations must contain SourceLocation instances")
        if len(set(locations)) != len(locations):
            raise ValueError("source_locations must be unique")
        object.__setattr__(self, "source_chunk_ids", chunk_ids)
        object.__setattr__(self, "source_locations", locations)
        object.__setattr__(self, "learning_goal", learning_goal)
        object.__setattr__(self, "priority", priority)
        object.__setattr__(self, "coverage_status", coverage_status)
        object.__setattr__(self, "confidence", float(self.confidence))

    @property
    def point_id(self) -> str:
        return self.knowledge_point_id

    @property
    def recommended_template(self) -> str:
        return self.recommended_template_id

    @property
    def rationale(self) -> str:
        return self.rationale_internal

    def __repr__(self) -> str:
        return (
            "KnowledgePointPlan("
            f"knowledge_point_id={self.knowledge_point_id!r}, "
            f"type={self.point_type!r}, priority={self.priority.value!r}, "
            f"section_id={self.section_id!r}, "
            f"source_chunks={len(self.source_chunk_ids)})"
        )


def knowledge_point_plan_from_legacy(
    *,
    point_id,
    title,
    point_type,
    priority,
    section_id,
    source_chunk_ids,
    source_locations,
    recommended_template,
    rationale,
) -> KnowledgePointPlan:
    """Deserialize the exact pre-v0.16 point shape into canonical fields."""

    try:
        canonical_priority = _LEGACY_PRIORITY[priority]
    except (KeyError, TypeError):
        raise ValueError("legacy priority must be high, medium, or low") from None
    canonical_template = _LEGACY_TEMPLATE.get(
        recommended_template,
        recommended_template,
    )
    return KnowledgePointPlan(
        knowledge_point_id=point_id,
        title=title,
        point_type=point_type,
        learning_goal=LearningGoal.CORE_UNDERSTANDING,
        priority=canonical_priority,
        section_id=section_id,
        source_chunk_ids=source_chunk_ids,
        source_locations=source_locations,
        recommended_template_id=canonical_template,
        rationale_internal=rationale,
        coverage_status=CoverageStatus.PLANNED,
        desired_card_count=1,
        optional_detail=None,
        confidence=1.0,
        reason_code="legacy_import",
    )


@dataclass(frozen=True, repr=False)
class OmittedKnowledgePointRecord:
    knowledge_point_id: str
    section_id: str
    source_chunk_ids: tuple[str, ...]
    learning_goal: LearningGoal
    priority: KnowledgePointPriority
    coverage_status: CoverageStatus
    reason_code: str

    def __post_init__(self) -> None:
        if not isinstance(
            self.knowledge_point_id, str
        ) or not _SAFE_POINT_ID.fullmatch(self.knowledge_point_id):
            raise ValueError("knowledge_point_id must be a safe stable identifier")
        _validate_id(self.section_id, "section_id")
        chunk_ids = _validated_ids(
            self.source_chunk_ids,
            MAX_POINT_SOURCE_CHUNKS,
            _SAFE_CHUNK_ID,
            "source_chunk_ids",
        )
        if not chunk_ids:
            raise ValueError("source_chunk_ids must not be empty")
        try:
            learning_goal = LearningGoal(self.learning_goal)
        except (TypeError, ValueError):
            raise ValueError("learning_goal must be a supported LearningGoal") from None
        try:
            priority = KnowledgePointPriority(self.priority)
        except (TypeError, ValueError):
            raise ValueError("priority must be a supported priority") from None
        try:
            coverage_status = CoverageStatus(self.coverage_status)
        except (TypeError, ValueError):
            raise ValueError("coverage_status must be supported") from None
        if priority is not KnowledgePointPriority.ESSENTIAL:
            raise ValueError("omitted point priority must be essential")
        if coverage_status is not CoverageStatus.MISSING:
            raise ValueError("omitted point coverage_status must be missing")
        if (
            not isinstance(self.reason_code, str)
            or not _SAFE_REASON_CODE.fullmatch(self.reason_code)
        ):
            raise ValueError("reason_code must be a safe bounded code")
        object.__setattr__(self, "source_chunk_ids", chunk_ids)
        object.__setattr__(self, "learning_goal", learning_goal)
        object.__setattr__(self, "priority", priority)
        object.__setattr__(self, "coverage_status", coverage_status)

    @property
    def point_id(self) -> str:
        return self.knowledge_point_id

    def __repr__(self) -> str:
        return (
            "OmittedKnowledgePointRecord("
            f"knowledge_point_id={self.knowledge_point_id!r}, "
            f"section_id={self.section_id!r}, "
            f"source_chunks={len(self.source_chunk_ids)})"
        )


@dataclass(frozen=True, repr=False)
class KnowledgePlan:
    plan_id: str
    document_id: str
    source: str
    chunk_ids: tuple[str, ...]
    points: tuple[KnowledgePointPlan, ...]
    learning_intent: LearningIntent = field(default_factory=LearningIntent)
    planning_version: str = "v0.16"
    omitted_essential_points: tuple[OmittedKnowledgePointRecord, ...] = ()

    def __post_init__(self) -> None:
        if not isinstance(self.plan_id, str) or not _SAFE_PLAN_ID.fullmatch(
            self.plan_id
        ):
            raise ValueError("plan_id must be a safe stable identifier")
        _validate_id(self.document_id, "document_id")
        if self.source not in {"local", "llm"}:
            raise ValueError("plan source must be local or llm")
        if not isinstance(self.learning_intent, LearningIntent):
            raise TypeError("learning_intent must be a LearningIntent")
        if self.planning_version != "v0.16":
            raise ValueError("planning_version must be v0.16")
        chunk_ids = _bounded_tuple(
            self.chunk_ids,
            MAX_DOCUMENT_CHUNKS,
            "chunk_ids",
        )
        points = _bounded_tuple(self.points, MAX_PLAN_POINTS, "points")
        omitted = _bounded_tuple(
            self.omitted_essential_points,
            MAX_PLAN_POINTS,
            "omitted_essential_points",
        )
        if (
            not all(isinstance(chunk_id, str) for chunk_id in chunk_ids)
            or len(set(chunk_ids)) != len(chunk_ids)
            or not all(_SAFE_CHUNK_ID.fullmatch(chunk_id) for chunk_id in chunk_ids)
        ):
            raise ValueError("plan chunk_ids must be unique and bounded")
        if not all(isinstance(point, KnowledgePointPlan) for point in points):
            raise ValueError("plan points must be valid and bounded")
        if len({point.point_id for point in points}) != len(points):
            raise ValueError("plan point IDs must be unique")
        if not all(isinstance(item, OmittedKnowledgePointRecord) for item in omitted):
            raise ValueError("omitted_essential_points must contain safe records")
        omitted_ids = tuple(item.point_id for item in omitted)
        if len(set(omitted_ids)) != len(omitted_ids):
            raise ValueError("omitted essential point IDs must be unique")
        if set(omitted_ids) & {point.point_id for point in points}:
            raise ValueError("selected and omitted point IDs overlap")
        chunk_id_set = set(chunk_ids)
        if any(
            not set(point.source_chunk_ids).issubset(chunk_id_set)
            for point in points
        ) or any(
            not set(item.source_chunk_ids).issubset(chunk_id_set)
            for item in omitted
        ):
            raise ValueError("plan point reference is absent from plan chunk_ids")
        object.__setattr__(self, "chunk_ids", chunk_ids)
        object.__setattr__(self, "points", points)
        object.__setattr__(self, "omitted_essential_points", omitted)

    def __repr__(self) -> str:
        return (
            "KnowledgePlan("
            f"plan_id={self.plan_id!r}, document_id={self.document_id!r}, "
            f"source={self.source!r}, chunks={len(self.chunk_ids)}, "
            f"points={len(self.points)}, "
            f"omitted_essentials={len(self.omitted_essential_points)})"
        )


def build_knowledge_plan_id(
    *,
    document_id: str,
    source: str,
    learning_intent: LearningIntent,
    planning_version: str,
    point_ids,
) -> str:
    """Hash canonical plan identity and selected point order."""

    _validate_id(document_id, "document_id")
    if source not in {"local", "llm"}:
        raise ValueError("plan source must be local or llm")
    if not isinstance(learning_intent, LearningIntent):
        raise TypeError("learning_intent must be a LearningIntent")
    if planning_version != "v0.16":
        raise ValueError("planning_version must be v0.16")
    ordered_ids = _validated_ids(
        point_ids,
        MAX_PLAN_POINTS,
        _SAFE_POINT_ID,
        "point_ids",
    )
    counts = learning_intent.card_count
    digest = hashlib.sha256(
        "\x1f".join(
            (
                planning_version,
                source,
                document_id,
                learning_intent.goal.value,
                learning_intent.depth.value,
                str(counts.preferred_min),
                str(counts.preferred_max),
                str(counts.hard_max),
                *ordered_ids,
            )
        ).encode("utf-8")
    ).hexdigest()[:16]
    return "plan-" + digest


@dataclass(frozen=True, repr=False)
class PlanCoverage:
    covered_chunk_ids: tuple[str, ...]
    uncovered_chunk_ids: tuple[str, ...]
    covered_section_ids: tuple[str, ...]
    uncovered_section_ids: tuple[str, ...]
    duplicate_point_ids: tuple[str, ...]
    invalid_point_ids: tuple[str, ...]
    is_grounded: bool

    def __post_init__(self) -> None:
        covered_chunks = _validated_ids(
            self.covered_chunk_ids,
            MAX_DOCUMENT_CHUNKS,
            _SAFE_CHUNK_ID,
            "covered_chunk_ids",
        )
        uncovered_chunks = _validated_ids(
            self.uncovered_chunk_ids,
            MAX_DOCUMENT_CHUNKS,
            _SAFE_CHUNK_ID,
            "uncovered_chunk_ids",
        )
        if set(covered_chunks) & set(uncovered_chunks):
            raise ValueError("covered and uncovered chunk IDs overlap")
        if len(covered_chunks) + len(uncovered_chunks) > MAX_DOCUMENT_CHUNKS:
            raise ValueError("coverage chunk IDs exceed the approved limit")
        covered_sections = _validated_ids(
            self.covered_section_ids,
            DEFAULT_DOCUMENT_LIMITS.max_document_blocks,
            _SAFE_ID,
            "covered_section_ids",
        )
        uncovered_sections = _validated_ids(
            self.uncovered_section_ids,
            DEFAULT_DOCUMENT_LIMITS.max_document_blocks,
            _SAFE_ID,
            "uncovered_section_ids",
        )
        if set(covered_sections) & set(uncovered_sections):
            raise ValueError("covered and uncovered section IDs overlap")
        duplicate_points = _validated_ids(
            self.duplicate_point_ids,
            MAX_PLAN_POINTS,
            _SAFE_POINT_ID,
            "duplicate_point_ids",
        )
        invalid_points = _validated_ids(
            self.invalid_point_ids,
            MAX_PLAN_POINTS,
            _SAFE_POINT_ID,
            "invalid_point_ids",
        )
        if not isinstance(self.is_grounded, bool):
            raise TypeError("is_grounded must be a boolean")
        if self.is_grounded and invalid_points:
            raise ValueError("grounded coverage cannot contain invalid points")
        object.__setattr__(self, "covered_chunk_ids", covered_chunks)
        object.__setattr__(self, "uncovered_chunk_ids", uncovered_chunks)
        object.__setattr__(self, "covered_section_ids", covered_sections)
        object.__setattr__(self, "uncovered_section_ids", uncovered_sections)
        object.__setattr__(self, "duplicate_point_ids", duplicate_points)
        object.__setattr__(self, "invalid_point_ids", invalid_points)

    def __repr__(self) -> str:
        return (
            "PlanCoverage("
            f"covered_chunks={len(self.covered_chunk_ids)}, "
            f"uncovered_chunks={len(self.uncovered_chunk_ids)}, "
            f"duplicate_points={len(self.duplicate_point_ids)}, "
            f"invalid_points={len(self.invalid_point_ids)}, "
            f"is_grounded={self.is_grounded})"
        )


def _bounded_tuple(value, limit: int, name: str) -> tuple:
    if isinstance(value, (str, bytes)):
        raise TypeError(f"{name} must be a sequence")
    try:
        result = tuple(islice(iter(value), limit + 1))
    except TypeError:
        raise TypeError(f"{name} must be iterable") from None
    if len(result) > limit:
        raise ValueError(f"{name} exceeds its approved limit")
    return result


def _validated_ids(value, limit: int, pattern, name: str) -> tuple[str, ...]:
    result = _bounded_tuple(value, limit, name)
    if not all(isinstance(item, str) for item in result):
        raise ValueError(f"{name} must contain unique safe IDs")
    if len(set(result)) != len(result) or not all(
        pattern.fullmatch(item) for item in result
    ):
        raise ValueError(f"{name} must contain unique safe IDs")
    return result


def _validate_id(value, name: str) -> None:
    if not isinstance(value, str) or not _SAFE_ID.fullmatch(value):
        raise ValueError(f"{name} must be a safe stable identifier")
