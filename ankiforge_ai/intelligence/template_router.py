"""Pure, source-first routing to the ten public card-template families."""

from __future__ import annotations

from ..document import BlockKind
from ..pipeline.generation_settings import selectable_card_mode_profiles
from .learning_intent import ContentDepth, LearningGoal, LearningIntent
from .models import DocumentAnalysis, TemplateRoute


# Mode ids are legacy UI inputs.  Template ids are the canonical public output.
_TEMPLATE_BY_MODE = {
    "concept": "concept", "definition": "definition", "exam": "exam",
    "quick_review": "quick_review", "compare_contrast": "compare_contrast",
    "process_steps": "process_steps", "formula_rule": "formula_rule",
    "mistake_trap": "mistake_trap", "code_understanding": "code_understanding",
    "table_relationship": "table_relationship",
    "transcript_summary_candidate": "concept",
}
_CONSTRAINTS = {
    "code_understanding": "preserve_code_context",
    "table_relationship": "preserve_table_headers_and_relationships",
    "transcript_summary_candidate": "preserve_timestamp_context",
    "formula_rule": "preserve_formula_and_conditions",
    "compare_contrast": "compare_on_shared_dimension",
    "process_steps": "preserve_explicit_order",
    "definition": "preserve_term_and_definition",
    "mistake_trap": "require_explicit_misconception",
}


def route_template(
    analysis: DocumentAnalysis,
    requested_mode: str = "auto",
    *,
    point_type: str | None = None,
    block_kinds=(),
    learning_intent: LearningIntent | None = None,
    style_hints: tuple[str, ...] = (),
) -> TemplateRoute:
    if not isinstance(analysis, DocumentAnalysis):
        raise TypeError("analysis must be a DocumentAnalysis")
    if learning_intent is not None and not isinstance(learning_intent, LearningIntent):
        raise TypeError("learning_intent must be a LearningIntent or None")
    if isinstance(style_hints, (str, bytes)):
        raise TypeError("style_hints must be a sequence")
    hints = tuple(style_hints)
    if not all(isinstance(hint, str) for hint in hints):
        raise ValueError("style_hints must contain strings")
    selectable = {profile.mode_id for profile in selectable_card_mode_profiles()}
    if requested_mode not in selectable:
        raise ValueError("requested mode must be a selectable card mode")
    if requested_mode != "auto":
        return _route(requested_mode, 1.0, "explicit_mode", True)
    try:
        normalized_kinds = {kind if isinstance(kind, BlockKind) else BlockKind(kind) for kind in block_kinds}
    except (TypeError, ValueError):
        raise ValueError("block_kinds must contain known block kinds") from None
    mode_id, reason_code, confidence = _auto_mode(
        analysis, point_type, normalized_kinds, learning_intent, hints
    )
    return _route(mode_id, confidence, reason_code, False)


def _route(mode_id: str, confidence: float, reason_code: str, overridden: bool) -> TemplateRoute:
    return TemplateRoute(mode_id=mode_id, template_id=_TEMPLATE_BY_MODE[mode_id], confidence=confidence,
                         reason_code=reason_code, source_constraints=_source_constraints(mode_id), overridden=overridden)


def _auto_mode(analysis, point_type, block_kinds, intent, style_hints):
    kind = point_type.casefold() if isinstance(point_type, str) else ""
    # Local source evidence always wins.  Cloze is intentionally absent here.
    rules = (
        (kind in {"formula", "rule"} or BlockKind.FORMULA in block_kinds, "formula_rule", "auto.formula"),
        (kind in {"code", "code_understanding"} or BlockKind.CODE in block_kinds, "code_understanding", "auto.code"),
        (kind in {"table", "relationship"} or BlockKind.TABLE in block_kinds, "table_relationship", "auto.table"),
        (kind in {"transcript", "summary"} or BlockKind.TRANSCRIPT in block_kinds, "transcript_summary_candidate", "auto.transcript"),
        (kind in {"comparison", "compare"}, "compare_contrast", "auto.comparison"),
        (kind in {"process", "sequence"}, "process_steps", "auto.process"),
        (kind in {"definition", "term"}, "definition", "auto.definition"),
        (kind in {"mistake", "trap"}, "mistake_trap", "auto.mistake"),
    )
    for matches, mode, reason in rules:
        if matches:
            return mode, reason, 0.92
    # Intent only selects among an otherwise untyped point. This prevents a
    # global document signal from changing a specifically grounded point.
    if intent is not None and intent.goal is LearningGoal.EXAM_REVIEW:
        return "exam", "intent.exam_review", max(0.75, analysis.confidence)
    if intent is not None and intent.goal is LearningGoal.DEEP_UNDERSTANDING:
        return "concept", "intent.deep_understanding", max(0.75, analysis.confidence)
    if intent is not None and intent.goal is LearningGoal.SYSTEMATIC_LEARNING:
        if intent.depth is ContentDepth.CORE:
            return "quick_review", "intent.systematic.core", max(0.7, analysis.confidence)
        if intent.depth is ContentDepth.DETAILED:
            return "concept", "intent.systematic.detailed", max(0.7, analysis.confidence)
    for matches, mode, reason in (
        (analysis.has_code, "code_understanding", "auto.code"),
        (analysis.has_tables, "table_relationship", "auto.table"),
        (analysis.has_transcript, "transcript_summary_candidate", "auto.transcript"),
        (analysis.has_formulas, "formula_rule", "auto.formula"),
        (analysis.has_comparisons, "compare_contrast", "auto.comparison"),
        (analysis.has_processes, "process_steps", "auto.process"),
        (analysis.has_definitions, "definition", "auto.definition"),
    ):
        if matches:
            return mode, reason, max(0.8, analysis.confidence)
    for hint in style_hints:
        if hint in _TEMPLATE_BY_MODE and hint != "transcript_summary_candidate":
            return hint, "style_hint", max(0.65, analysis.confidence)
    return "concept", "auto.concept_fallback", max(0.5, analysis.confidence)


def _source_constraints(mode_id: str) -> tuple[str, ...]:
    constraint = _CONSTRAINTS.get(mode_id)
    return ("grounded_in_source_chunks",) if constraint is None else ("grounded_in_source_chunks", constraint)
