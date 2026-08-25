"""Balanced, deterministic planning over existing structural chunks."""

from __future__ import annotations

import hashlib
import re
import unicodedata
from dataclasses import dataclass
from itertools import islice

from ...document import BlockKind, DocumentIR

from ..analyzer import analyze_document
from ..chunking import DocumentChunk
from ..learning_intent import (
    ContentDepth,
    CoverageStatus,
    KnowledgePointPriority,
    LearningGoal,
    LearningIntent,
)
from ..models import DocumentAnalysis
from ..template_router import route_template
from .models import (
    KnowledgePlan,
    KnowledgePointPlan,
    OmittedKnowledgePointRecord,
    build_knowledge_plan_id,
)


MAX_PLAN_POINTS = 96
_DEFINITION = re.compile(
    r"(?:\b(?:means|defined\s+as|refers\s+to)\b"
    r"|\b(?:is|are)\s+(?:an?\s+|the\s+type\s+of\b|types?\s+of\b)"
    r"|(?:定义为|是指|指的是))",
    re.IGNORECASE,
)
_COMPARISON = re.compile(
    r"(?:\b(?:unlike|versus|whereas|difference)\b|(?:相比|区别|不同于|对比))",
    re.IGNORECASE,
)
_PROCESS_STAGE = re.compile(
    r"(?:\b(?:first|then|next|finally|step)\b|(?:首先|然后|最后|步骤))",
    re.IGNORECASE,
)
_EXAM = re.compile(r"\b(?:exam|quiz|test|learning objective|objective:)\b|(?:考试|考点|学习目标)", re.IGNORECASE)
_MISTAKE = re.compile(r"\b(?:common mistake|mistake|pitfall|misconception|trap)\b|(?:常见错误|误区|易错)", re.IGNORECASE)
_FACT = re.compile(r"\b(?:trivia|historically|history note|date|named after)\b|(?:冷知识|历史上)", re.IGNORECASE)
_MECHANISM = re.compile(r"\b(?:why|because|therefore|causes?|prevents?|mechanism)\b|(?:为什么|因为|机制|导致)", re.IGNORECASE)
_OBJECTIVE = re.compile(r"\b(?:learning objective|objective:)\b|(?:学习目标)", re.IGNORECASE)
_BOILERPLATE = re.compile(
    r"\b(?:copyright|all rights reserved|acknowledgements?|contact details?|table of contents|privacy policy)\b"
    r"|(?:版权所有|保留所有权利|致谢|联系方式|目录)",
    re.IGNORECASE,
)

_GOAL_TYPE_WEIGHT = {
    LearningGoal.CORE_UNDERSTANDING: {
        "concept": 7, "definition": 6, "comparison": 6, "process": 3,
        "formula": 3, "code": 3, "table": 3, "mistake": 1, "exam": 1, "fact": 0,
    },
    LearningGoal.SYSTEMATIC_LEARNING: {
        "concept": 5, "definition": 5, "comparison": 4, "process": 5,
        "formula": 4, "code": 4, "table": 4, "mistake": 3, "exam": 3, "fact": 2,
    },
    LearningGoal.EXAM_REVIEW: {
        "concept": 3, "definition": 6, "comparison": 6, "process": 4,
        "formula": 7, "code": 4, "table": 5, "mistake": 7, "exam": 7, "fact": 5,
    },
    LearningGoal.DEEP_UNDERSTANDING: {
        "concept": 7, "definition": 3, "comparison": 7, "process": 6,
        "formula": 5, "code": 5, "table": 5, "mistake": 4, "exam": 2, "fact": 0,
    },
}
_TEMPLATE_BY_TYPE = {
    "concept": "concept",
    "definition": "definition",
    "comparison": "compare_contrast",
    "process": "process_steps",
    "formula": "formula_rule",
    "exam": "exam",
    "code": "code_understanding",
    "table": "table_relationship",
    "mistake": "mistake_trap",
    "fact": "quick_review",
    "transcript": "quick_review",
}
_PRIORITY_RANK = {
    KnowledgePointPriority.ESSENTIAL: 0,
    KnowledgePointPriority.IMPORTANT: 1,
    KnowledgePointPriority.OPTIONAL: 2,
}


@dataclass(frozen=True)
class _Candidate:
    chunk: DocumentChunk
    title: str
    point_type: str
    score: int
    priority: KnowledgePointPriority
    section_round: int
    explicit_objective: bool
    reason_code: str


def build_local_knowledge_plan(
    document: DocumentIR,
    chunks,
    analysis: DocumentAnalysis | None = None,
    *,
    learning_intent: LearningIntent | None = None,
    max_points: int | None = None,
) -> KnowledgePlan:
    resolved_chunks = _validated_chunks(document, chunks)
    resolved_analysis = analyze_document(document) if analysis is None else analysis
    if not isinstance(resolved_analysis, DocumentAnalysis):
        raise TypeError("analysis must be a DocumentAnalysis or None")
    if resolved_analysis.document_id != document.document_id:
        raise ValueError("analysis document does not match the plan document")
    uses_legacy_default = learning_intent is None
    intent = LearningIntent() if uses_legacy_default else learning_intent
    if not isinstance(intent, LearningIntent):
        raise TypeError("learning_intent must be a LearningIntent or None")
    point_limit = (
        min(MAX_PLAN_POINTS, resolved_analysis.estimated_knowledge_points)
        if uses_legacy_default
        else min(MAX_PLAN_POINTS, intent.card_count.hard_max)
    )
    if max_points is not None:
        if (
            isinstance(max_points, bool)
            or not isinstance(max_points, int)
            or not 0 <= max_points <= MAX_PLAN_POINTS
        ):
            raise ValueError("max_points must be within the plan limit")
        point_limit = min(point_limit, max_points)

    candidates = _build_candidates(
        document,
        resolved_chunks,
        intent,
    )
    allowed_priorities = set(KnowledgePointPriority) if uses_legacy_default else {
        ContentDepth.CORE: {KnowledgePointPriority.ESSENTIAL},
        ContentDepth.STANDARD: {
            KnowledgePointPriority.ESSENTIAL,
            KnowledgePointPriority.IMPORTANT,
        },
        ContentDepth.DETAILED: set(KnowledgePointPriority),
    }[intent.depth]
    eligible = [
        candidate
        for candidate in candidates
        if candidate.priority in allowed_priorities
    ]
    if intent.goal is LearningGoal.SYSTEMATIC_LEARNING:
        eligible.sort(
            key=lambda candidate: (
                _PRIORITY_RANK[candidate.priority],
                candidate.section_round,
                -candidate.score,
                candidate.chunk.sequence,
                _stable_point_id(document.document_id, candidate),
            )
        )
    else:
        eligible.sort(
            key=lambda candidate: (
                _PRIORITY_RANK[candidate.priority],
                -candidate.score,
                candidate.section_round,
                candidate.chunk.sequence,
                _stable_point_id(document.document_id, candidate),
            )
        )
    selected_candidates = eligible[:point_limit]
    omitted_candidates = tuple(
        candidate
        for candidate in eligible[point_limit:]
        if candidate.priority is KnowledgePointPriority.ESSENTIAL
    )

    selected = []
    seen_titles = set()
    for candidate in selected_candidates:
        normalized_title = normalize_point_text(candidate.title)
        if normalized_title in seen_titles:
            continue
        seen_titles.add(normalized_title)
        route = route_template(
            resolved_analysis,
            requested_mode="auto",
            point_type=candidate.point_type,
            block_kinds=candidate.chunk.block_kinds,
            learning_intent=intent,
        )
        selected.append(
            KnowledgePointPlan(
                knowledge_point_id=_stable_point_id(document.document_id, candidate),
                title=candidate.title,
                point_type=candidate.point_type,
                learning_goal=intent.goal,
                priority=candidate.priority,
                section_id=candidate.chunk.section_id,
                source_chunk_ids=(candidate.chunk.chunk_id,),
                source_locations=candidate.chunk.source_locations,
                recommended_template_id=route.template_id,
                rationale_internal=(
                    f"goal.{intent.goal.value}.{candidate.reason_code}"
                ),
                coverage_status=CoverageStatus.PLANNED,
                desired_card_count=1,
                optional_detail=None,
                confidence=route.confidence,
                reason_code=candidate.reason_code,
            )
        )

    chunk_ids = tuple(chunk.chunk_id for chunk in resolved_chunks)
    omitted = tuple(
        OmittedKnowledgePointRecord(
            knowledge_point_id=_stable_point_id(document.document_id, candidate),
            section_id=candidate.chunk.section_id,
            source_chunk_ids=(candidate.chunk.chunk_id,),
            learning_goal=intent.goal,
            priority=KnowledgePointPriority.ESSENTIAL,
            coverage_status=CoverageStatus.MISSING,
            reason_code=candidate.reason_code,
        )
        for candidate in omitted_candidates
    )
    return KnowledgePlan(
        plan_id=build_knowledge_plan_id(
            document_id=document.document_id,
            source="local",
            learning_intent=intent,
            planning_version="v0.16",
            point_ids=(point.point_id for point in selected),
        ),
        document_id=document.document_id,
        source="local",
        chunk_ids=chunk_ids,
        points=tuple(selected),
        omitted_essential_points=omitted,
        learning_intent=intent,
    )


def _build_candidates(
    document: DocumentIR,
    chunks: tuple[DocumentChunk, ...],
    intent: LearningIntent,
) -> list[_Candidate]:
    result = []
    seen_titles = set()
    section_counts: dict[str, int] = {}
    for chunk in chunks:
        title = _candidate_title(chunk)
        if title is None or _BOILERPLATE.search(chunk.text):
            continue
        normalized = normalize_point_text(title)
        if not normalized or normalized in seen_titles:
            continue
        seen_titles.add(normalized)
        point_type = _point_type(chunk, title)
        section_round = section_counts.get(chunk.section_id, 0)
        section_counts[chunk.section_id] = section_round + 1
        explicit_objective = bool(_OBJECTIVE.search(chunk.text))
        score = _GOAL_TYPE_WEIGHT[intent.goal][
            "concept" if point_type == "transcript" else point_type
        ]
        if explicit_objective:
            score += 4
        if _has_heading_prominence(chunk, title):
            score += 3
        if _has_grounded_repetition(chunk, title, chunks):
            score += 2
        if section_round == 0:
            score += 2
        priority = (
            KnowledgePointPriority.ESSENTIAL
            if score >= 8 or explicit_objective
            else KnowledgePointPriority.IMPORTANT
            if score >= 5
            else KnowledgePointPriority.OPTIONAL
        )
        result.append(
            _Candidate(
                chunk=chunk,
                title=title,
                point_type=point_type,
                score=score,
                priority=priority,
                section_round=section_round,
                explicit_objective=explicit_objective,
                reason_code=_reason_code(point_type, chunk.text),
            )
        )
    return result


def _stable_point_id(document_id: str, candidate: _Candidate) -> str:
    digest = hashlib.sha256(
        "\x1f".join(
            (
                document_id,
                candidate.chunk.chunk_id,
                normalize_point_text(candidate.title),
            )
        ).encode("utf-8")
    ).hexdigest()[:16]
    return "point-" + digest


def _has_heading_prominence(chunk: DocumentChunk, title: str) -> bool:
    if not chunk.heading_path:
        return False
    first_line = next(
        (line.strip() for line in chunk.text.splitlines() if line.strip()),
        "",
    )
    if first_line.startswith("# "):
        return True
    normalized_title = normalize_point_text(title)
    return any(
        normalized_title == normalize_point_text(heading)
        or normalized_title.startswith(normalize_point_text(heading))
        for heading in chunk.heading_path
        if heading
    )


def _has_grounded_repetition(
    chunk: DocumentChunk,
    title: str,
    chunks: tuple[DocumentChunk, ...],
) -> bool:
    normalized_title = normalize_point_text(title)
    return any(
        other.chunk_id != chunk.chunk_id
        and normalized_title
        and normalized_title in normalize_point_text(other.text)
        for other in chunks
    )


def _reason_code(point_type: str, text: str) -> str:
    if _OBJECTIVE.search(text):
        return "explicit_objective"
    if point_type == "concept" and _MECHANISM.search(text):
        return "mechanism_signal"
    return f"{point_type}_signal"


def normalize_point_text(value: str) -> str:
    normalized = unicodedata.normalize("NFKC", value).casefold()
    return "".join(character for character in normalized if character.isalnum())


def _candidate_title(chunk: DocumentChunk) -> str | None:
    lines = [
        line.strip()
        for line in chunk.text.splitlines()
        if line.strip() and not line.lstrip().startswith("# ")
    ]
    if not lines:
        return None
    if BlockKind.TABLE in chunk.block_kinds and len(lines) > 1:
        candidate = lines[1]
    else:
        candidate = lines[0]
    candidate = candidate.lstrip("-*+ ").strip()
    if not candidate:
        return None
    return candidate[:240]


def _point_type(chunk: DocumentChunk, title: str) -> str:
    kinds = set(chunk.block_kinds)
    if BlockKind.FORMULA in kinds:
        return "formula"
    if BlockKind.CODE in kinds:
        return "code"
    if BlockKind.TABLE in kinds:
        return "table"
    if BlockKind.TRANSCRIPT in kinds:
        return "transcript"
    if _MISTAKE.search(chunk.text):
        return "mistake"
    if _EXAM.search(chunk.text):
        return "exam"
    if _COMPARISON.search(title):
        return "comparison"
    if sum(1 for _ in _PROCESS_STAGE.finditer(title)) >= 2:
        return "process"
    if _DEFINITION.search(title):
        return "definition"
    if _FACT.search(chunk.text):
        return "fact"
    return "concept"


def _validated_chunks(
    document: DocumentIR,
    chunks,
) -> tuple[DocumentChunk, ...]:
    if not isinstance(document, DocumentIR):
        raise TypeError("document must be a DocumentIR")
    if isinstance(chunks, (str, bytes)):
        raise TypeError("chunks must be an iterable of DocumentChunk instances")
    try:
        resolved = tuple(islice(iter(chunks), 49))
    except TypeError:
        raise TypeError(
            "chunks must be an iterable of DocumentChunk instances"
        ) from None
    if len(resolved) > 48:
        raise ValueError("chunks must contain at most 48 DocumentChunk instances")
    if not all(isinstance(chunk, DocumentChunk) for chunk in resolved):
        raise ValueError("chunks must contain at most 48 DocumentChunk instances")
    ids = tuple(chunk.chunk_id for chunk in resolved)
    if len(set(ids)) != len(ids):
        raise ValueError("chunk IDs must be unique")
    section_ids = {section.section_id for section in document.sections}
    block_ids = {
        block.block_id
        for section in document.sections
        for block in section.blocks
    }
    for chunk in resolved:
        if chunk.document_id != document.document_id:
            raise ValueError("chunk document does not match plan document")
        if chunk.section_id not in section_ids:
            raise ValueError("chunk references an unknown section")
        if any(block_id not in block_ids for block_id in chunk.block_ids):
            raise ValueError("chunk references an unknown document block")
    return resolved
