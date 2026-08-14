"""The sole v0.16 constructor for a redacted immutable run settings snapshot."""

from __future__ import annotations

import re
import math
from enum import Enum
from types import MappingProxyType
from typing import Mapping

from .learning_intent import LearningIntent
from .models import IntelligenceLevel
from ..pipeline.generation_settings import GenerationSettings

_GENERATION_SETTING_KEYS = frozenset({
    "card_mode", "card_count", "answer_length", "language", "learning_goal",
    "content_depth", "preferred_card_min", "preferred_card_max", "card_hard_max",
})
_DECK_STYLE_KEYS = frozenset({
    "enabled", "sampled_note_count", "field_names", "front_length_range",
    "back_length_range", "bullet_ratio", "html_ratio", "common_layout_patterns",
    "common_tags", "preferred_template_hints", "examples_included",
})
_SAFE_POINT_ID = re.compile(r"^point-[a-f0-9]{16}$")
_SAFE_STATUS = frozenset({"planned", "generated", "covered", "partially_covered", "missing", "discarded", "blocked"})
_SAFE_FIELD_NAME = re.compile(r"^[A-Za-z][A-Za-z0-9_]{0,31}$")
_SAFE_TAG = re.compile(r"^[A-Za-z][A-Za-z0-9_.-]{0,47}$")
_MAX_SAFE_DOCUMENTS = 3
_STYLE_LAYOUTS = frozenset({"plain", "bulleted", "html"})
_STYLE_TEMPLATES = frozenset({"concept", "definition", "compare_contrast", "process_steps", "formula_rule", "exam", "quick_review", "code_understanding", "mistake_trap", "table_relationship"})


def build_safe_run_settings_snapshot(*, generation_settings: Mapping[str, object], learning_intent: LearningIntent,
                                     intelligence_level: IntelligenceLevel, document_count: int,
                                     deck_style_payload: Mapping[str, object] | None = None,
                                     gap_status_by_point_id: Mapping[str, str] | None = None) -> dict[str, object]:
    """Copy only stable settings/aggregate metadata; never card or source contents."""
    if not isinstance(generation_settings, Mapping): raise TypeError("generation_settings must be a mapping")
    if not isinstance(learning_intent, LearningIntent): raise TypeError("learning_intent must be a LearningIntent")
    try: level = IntelligenceLevel(intelligence_level)
    except (TypeError, ValueError): raise ValueError("intelligence_level is unsupported") from None
    if isinstance(document_count, bool) or not isinstance(document_count, int) or not 1 <= document_count <= _MAX_SAFE_DOCUMENTS: raise ValueError("document_count must be within the safe batch limit")
    raw_settings = {key: generation_settings[key] for key in _GENERATION_SETTING_KEYS if key in generation_settings}
    try:
        settings = GenerationSettings(**raw_settings).to_safe_dict()
    except (TypeError, ValueError):
        raise ValueError("generation settings must contain only canonical safe values") from None
    deck_style = _safe_deck_style(deck_style_payload)
    gaps = _safe_gaps(gap_status_by_point_id)
    return _freeze({"generation_settings": settings, "learning_intent": learning_intent.to_safe_dict(),
                    "intelligence_level": level.value, "document_count": document_count,
                    "deck_style": deck_style, "gap_status_by_point_id": gaps})


def _safe_deck_style(payload):
    if payload is None: return {"enabled": False}
    if not isinstance(payload, Mapping): raise TypeError("deck_style_payload must be a mapping")
    # Provider payloads can be passed directly; a legacy aggregate wrapper is tolerated.
    source = payload.get("aggregate", payload)
    if not isinstance(source, Mapping): raise ValueError("deck_style aggregate must be a mapping")
    values = {key: source[key] for key in _DECK_STYLE_KEYS if key in source}
    if not _valid_deck_style(values):
        raise ValueError("deck_style payload must contain only bounded aggregates")
    return values


def _safe_gaps(gaps):
    if gaps is None: return {}
    if not isinstance(gaps, Mapping): raise TypeError("gap_status_by_point_id must be a mapping")
    safe = {}
    for point_id, status in gaps.items():
        if not isinstance(point_id, str) or not _SAFE_POINT_ID.fullmatch(point_id) or status not in _SAFE_STATUS:
            raise ValueError("gap status entries must use safe point IDs and statuses")
        safe[point_id] = status
    return dict(sorted(safe.items()))


def _valid_deck_style(values):
    if "enabled" in values and not isinstance(values["enabled"], bool): return False
    if "examples_included" in values and values["examples_included"] is not False: return False
    if "sampled_note_count" in values and (isinstance(values["sampled_note_count"], bool) or not isinstance(values["sampled_note_count"], int) or not 0 <= values["sampled_note_count"] <= 20): return False
    for name in ("bullet_ratio", "html_ratio"):
        if name in values and (isinstance(values[name], bool) or not isinstance(values[name], (int, float)) or not math.isfinite(values[name]) or not 0 <= values[name] <= 1): return False
    for name in ("front_length_range", "back_length_range"):
        if name in values and (not isinstance(values[name], (tuple, list)) or len(values[name]) != 2 or any(isinstance(item, bool) or not isinstance(item, int) or not 0 <= item <= 12_000 for item in values[name])): return False
    if "field_names" in values and not _valid_labels(values["field_names"], _SAFE_FIELD_NAME): return False
    if "common_tags" in values and not _valid_labels(values["common_tags"], _SAFE_TAG): return False
    if "common_layout_patterns" in values and (not isinstance(values["common_layout_patterns"], (tuple, list)) or len(values["common_layout_patterns"]) > 8 or any(item not in _STYLE_LAYOUTS for item in values["common_layout_patterns"])): return False
    if "preferred_template_hints" in values and (not isinstance(values["preferred_template_hints"], (tuple, list)) or len(values["preferred_template_hints"]) > 10 or any(item not in _STYLE_TEMPLATES for item in values["preferred_template_hints"])): return False
    return True


def _safe_style_label(value):
    return not any(marker in value.casefold() for marker in ("api_key", "authorization", "bearer", "password", "card_id", "note_id", "note-", "card-", "source", "answer", "body"))


def _valid_labels(values, pattern):
    return (
        isinstance(values, (tuple, list)) and len(values) <= 32
        and all(isinstance(item, str) and pattern.fullmatch(item) and _safe_style_label(item) for item in values)
    )


def _freeze(value):
    if isinstance(value, Enum): return value.value
    if value is None or isinstance(value, (bool, int, float, str)):
        if isinstance(value, float) and not math.isfinite(value): raise ValueError("snapshot numbers must be finite")
        if isinstance(value, str) and len(value) > 256: raise ValueError("snapshot strings must be bounded")
        return value
    if isinstance(value, Mapping):
        if len(value) > 64 or not all(isinstance(key, str) and len(key) <= 64 for key in value): raise ValueError("snapshot mapping must be bounded")
        return MappingProxyType({key: _freeze(item) for key, item in value.items()})
    if isinstance(value, (tuple, list)):
        if len(value) > 64: raise ValueError("snapshot sequence must be bounded")
        return tuple(_freeze(item) for item in value)
    raise TypeError("snapshot values must be primitive mappings or tuples")
