"""Strict parser for caller-supplied planner JSON; performs no Provider call."""

from __future__ import annotations

import json
from collections.abc import Mapping
from itertools import islice

from ...document import DocumentIR

from ..chunking import DocumentChunk
from ..learning_intent import (
    ContentDepth,
    CoverageStatus,
    KnowledgePointPriority,
    LearningGoal,
    LearningIntent,
)
from .local_planner import (
    MAX_PLAN_POINTS,
    _validated_chunks,
    build_local_knowledge_plan,
    normalize_point_text,
)
from .models import (
    MAX_POINT_SOURCE_CHUNKS,
    SUPPORTED_POINT_TYPES,
    SUPPORTED_TEMPLATES,
    KnowledgePlan,
    KnowledgePointPlan,
    build_knowledge_plan_id,
)


_LEGACY_POINT_FIELDS = {
    "title",
    "point_type",
    "priority",
    "source_chunk_ids",
    "recommended_template",
    "rationale",
}
_CANONICAL_POINT_FIELDS = {
    "knowledge_point_id",
    "title",
    "point_type",
    "learning_goal",
    "priority",
    "section_id",
    "source_chunk_ids",
    "source_locations",
    "recommended_template_id",
    "rationale_internal",
    "coverage_status",
    "desired_card_count",
    "optional_detail",
    "confidence",
    "reason_code",
}
_LEGACY_PRIORITY = {
    "high": KnowledgePointPriority.ESSENTIAL,
    "medium": KnowledgePointPriority.IMPORTANT,
    "low": KnowledgePointPriority.OPTIONAL,
}
_LEGACY_TEMPLATE = {"exam_answer": "exam"}
MAX_LLM_PLAN_JSON_CHARS = 256_000


def parse_llm_knowledge_plan(
    payload,
    document: DocumentIR,
    chunks,
    *,
    fallback_plan: KnowledgePlan | None = None,
    learning_intent: LearningIntent | None = None,
) -> KnowledgePlan:
    resolved_chunks = _validated_chunks(document, chunks)
    intent = (
        learning_intent
        if learning_intent is not None
        else fallback_plan.learning_intent
        if isinstance(fallback_plan, KnowledgePlan)
        else LearningIntent()
    )
    if not isinstance(intent, LearningIntent):
        raise TypeError("learning_intent must be a LearningIntent or None")
    has_meaningful_intent = learning_intent is not None or (
        isinstance(fallback_plan, KnowledgePlan)
        and fallback_plan.learning_intent != LearningIntent()
    )
    local_fallback = build_local_knowledge_plan(
        document,
        resolved_chunks,
        **({"learning_intent": intent} if has_meaningful_intent else {}),
    )
    fallback = (
        fallback_plan
        if _is_valid_fallback(
            fallback_plan,
            document,
            resolved_chunks,
            intent,
        )
        else local_fallback
    )
    try:
        return _parse_payload(
            payload,
            document,
            resolved_chunks,
            intent,
            fallback,
        )
    except (
        TypeError,
        ValueError,
        json.JSONDecodeError,
        UnicodeError,
        RecursionError,
    ):
        return fallback


def _parse_payload(
    payload,
    document: DocumentIR,
    chunks: tuple[DocumentChunk, ...],
    learning_intent: LearningIntent,
    local_plan: KnowledgePlan,
) -> KnowledgePlan:
    if isinstance(payload, str):
        if len(payload) > MAX_LLM_PLAN_JSON_CHARS:
            raise ValueError("planner JSON exceeds its bounded size")
        value = json.loads(payload)
    elif isinstance(payload, Mapping):
        value = payload
    else:
        raise TypeError("planner result must be JSON text or a mapping")
    if not _has_exact_keys(value, {"points"}):
        raise ValueError("planner result must contain only a points list")
    raw_points = _mapping_value(value, "points")
    if not isinstance(raw_points, list):
        raise ValueError("planner result must contain only a points list")
    if not 1 <= len(raw_points) <= MAX_PLAN_POINTS:
        raise ValueError("planner points exceed the bounded plan size")

    by_id = {chunk.chunk_id: chunk for chunk in chunks}
    points = []
    seen_titles = set()
    eligible_by_evidence = {
        normalize_point_text(point.title): point
        for point in local_plan.points
    }
    all_local = build_local_knowledge_plan(
        document,
        chunks,
        learning_intent=LearningIntent(
            learning_intent.goal,
            ContentDepth.DETAILED,
            learning_intent.card_count,
        ),
    )
    all_by_evidence = {
        normalize_point_text(point.title): point
        for point in all_local.points
    }
    for raw in raw_points:
        is_legacy = _has_exact_keys(raw, _LEGACY_POINT_FIELDS)
        is_canonical = _has_exact_keys(raw, _CANONICAL_POINT_FIELDS)
        if not is_legacy and not is_canonical:
            raise ValueError("planner point fields are invalid")
        title = _bounded_string(_mapping_value(raw, "title"), "title", 240)
        point_type = _bounded_string(
            _mapping_value(raw, "point_type"),
            "point_type",
            40,
        )
        raw_priority = _bounded_string(
            _mapping_value(raw, "priority"),
            "priority",
            12,
        )
        priority = (
            _LEGACY_PRIORITY.get(raw_priority)
            if is_legacy
            else _enum_value(raw_priority, KnowledgePointPriority, "priority")
        )
        if priority is None:
            raise ValueError("planner priority is unsupported")
        template_field = (
            "recommended_template"
            if is_legacy
            else "recommended_template_id"
        )
        template = _bounded_string(
            _mapping_value(raw, template_field),
            template_field,
            64,
        )
        template = _LEGACY_TEMPLATE.get(template, template)
        rationale_field = "rationale" if is_legacy else "rationale_internal"
        _bounded_string(
            _mapping_value(raw, rationale_field),
            rationale_field,
            240,
        )
        if point_type not in SUPPORTED_POINT_TYPES:
            raise ValueError("planner point_type is unsupported")
        if template not in SUPPORTED_TEMPLATES:
            raise ValueError("planner template is unsupported")
        raw_chunk_ids = _mapping_value(raw, "source_chunk_ids")
        if (
            not isinstance(raw_chunk_ids, list)
            or not 1 <= len(raw_chunk_ids) <= MAX_POINT_SOURCE_CHUNKS
            or not all(isinstance(item, str) for item in raw_chunk_ids)
        ):
            raise ValueError("planner source_chunk_ids are invalid")
        source_chunk_ids = tuple(raw_chunk_ids)
        if (
            len(set(source_chunk_ids)) != len(source_chunk_ids)
            or any(chunk_id not in by_id for chunk_id in source_chunk_ids)
        ):
            raise ValueError("planner source chunk is unknown")
        source_chunks = tuple(by_id[chunk_id] for chunk_id in source_chunk_ids)
        section_ids = {chunk.section_id for chunk in source_chunks}
        if len(section_ids) != 1:
            raise ValueError("one planner point must remain within one section")
        normalized_title = normalize_point_text(title)
        if not normalized_title or not any(
            normalized_title in normalize_point_text(chunk.text)
            for chunk in source_chunks
        ):
            raise ValueError("planner point is not grounded in source chunks")
        if normalized_title in seen_titles:
            raise ValueError("planner points contain duplicate normalized evidence")
        seen_titles.add(normalized_title)
        evidence_key = normalized_title
        authoritative = eligible_by_evidence.get(evidence_key)
        if authoritative is None:
            if evidence_key in all_by_evidence:
                continue
            raise ValueError("planner point is not a local source candidate")
        if is_canonical:
            if (
                _mapping_value(raw, "knowledge_point_id") != authoritative.point_id
                or _mapping_value(raw, "section_id") != authoritative.section_id
                or _enum_value(
                    _mapping_value(raw, "learning_goal"),
                    LearningGoal,
                    "learning_goal",
                )
                != learning_intent.goal
                or _enum_value(
                    _mapping_value(raw, "coverage_status"),
                    CoverageStatus,
                    "coverage_status",
                )
                != CoverageStatus.PLANNED
            ):
                raise ValueError("canonical planner identity is inconsistent")
            desired = _mapping_value(raw, "desired_card_count")
            confidence = _mapping_value(raw, "confidence")
            detail = _mapping_value(raw, "optional_detail")
            locations = _mapping_value(raw, "source_locations")
            reason = _bounded_string(_mapping_value(raw, "reason_code"), "reason_code", 120)
            if (
                isinstance(desired, bool)
                or not isinstance(desired, int)
                or not 0 <= desired <= 2
                or isinstance(confidence, bool)
                or not isinstance(confidence, (int, float))
                or not 0 <= confidence <= 1
                or (detail is not None and (not isinstance(detail, str) or len(detail) > 240))
                or not isinstance(locations, list)
                or len(locations) > 256
                or reason != authoritative.reason_code
            ):
                raise ValueError("canonical planner metadata is invalid")
        # Locally derived semantics are authoritative. Provider output may only
        # choose and order already eligible, grounded points.
        points.append(
            KnowledgePointPlan(
                knowledge_point_id=authoritative.knowledge_point_id,
                title=authoritative.title,
                point_type=authoritative.point_type,
                learning_goal=authoritative.learning_goal,
                priority=authoritative.priority,
                section_id=authoritative.section_id,
                source_chunk_ids=authoritative.source_chunk_ids,
                source_locations=authoritative.source_locations,
                recommended_template_id=authoritative.recommended_template_id,
                rationale_internal=authoritative.rationale_internal,
                coverage_status=authoritative.coverage_status,
                desired_card_count=authoritative.desired_card_count,
                optional_detail=authoritative.optional_detail,
                confidence=authoritative.confidence,
                reason_code=authoritative.reason_code,
            )
        )
    if not points:
        raise ValueError("planner result contained no unique grounded points")
    chunk_ids = tuple(chunk.chunk_id for chunk in chunks)
    return KnowledgePlan(
        plan_id=build_knowledge_plan_id(
            document_id=document.document_id,
            source="llm",
            learning_intent=learning_intent,
            planning_version="v0.16",
            point_ids=(point.point_id for point in points),
        ),
        document_id=document.document_id,
        source="llm",
        chunk_ids=chunk_ids,
        points=tuple(points),
        omitted_essential_points=local_plan.omitted_essential_points,
        learning_intent=learning_intent,
    )


def _enum_value(value, enum_type, name: str):
    try:
        return enum_type(value)
    except (TypeError, ValueError):
        raise ValueError(f"planner {name} is unsupported") from None


def _bounded_string(value, name: str, limit: int) -> str:
    if not isinstance(value, str) or not value.strip() or len(value) > limit:
        raise ValueError(f"planner {name} must be a bounded string")
    return value.strip()


def _has_exact_keys(value, expected: set[str]) -> bool:
    if not isinstance(value, Mapping):
        return False
    try:
        if len(value) != len(expected):
            return False
        keys = tuple(islice(iter(value), len(expected) + 1))
        return len(keys) == len(expected) and set(keys) == expected
    except Exception:
        return False


def _mapping_value(value: Mapping, key: str):
    try:
        return value[key]
    except Exception:
        raise ValueError("planner mapping could not be read safely") from None


def _ordered_locations(chunks) -> tuple:
    result = []
    seen = set()
    for chunk in chunks:
        for location in chunk.source_locations:
            if location not in seen:
                seen.add(location)
                result.append(location)
    return tuple(result)


def _is_valid_fallback(
    plan,
    document: DocumentIR,
    chunks: tuple[DocumentChunk, ...],
    learning_intent: LearningIntent,
) -> bool:
    if (
        not isinstance(plan, KnowledgePlan)
        or plan.source != "local"
        or plan.document_id != document.document_id
        or plan.chunk_ids != tuple(chunk.chunk_id for chunk in chunks)
        or plan.learning_intent != learning_intent
    ):
        return False
    by_id = {chunk.chunk_id: chunk for chunk in chunks}
    seen_titles = set()
    for point in plan.points:
        source_chunks = tuple(
            by_id.get(chunk_id) for chunk_id in point.source_chunk_ids
        )
        normalized = normalize_point_text(point.title)
        if (
            any(chunk is None for chunk in source_chunks)
            or not 1 <= len(source_chunks) <= MAX_POINT_SOURCE_CHUNKS
            or point.point_type not in SUPPORTED_POINT_TYPES
            or point.recommended_template_id not in SUPPORTED_TEMPLATES
            or not all(
                chunk.section_id == point.section_id
                for chunk in source_chunks
            )
            or not normalized
            or not any(
                normalized in normalize_point_text(chunk.text)
                for chunk in source_chunks
            )
            or point.source_locations != _ordered_locations(source_chunks)
            or normalized in seen_titles
        ):
            return False
        seen_titles.add(normalized)
    return True
