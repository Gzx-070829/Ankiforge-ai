"""The sole v0.16 constructor for a redacted immutable run settings snapshot."""

from __future__ import annotations

import re
from enum import Enum
from types import MappingProxyType
from typing import Mapping

from .learning_intent import LearningIntent
from .models import IntelligenceLevel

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


def build_safe_run_settings_snapshot(*, generation_settings: Mapping[str, object], learning_intent: LearningIntent,
                                     intelligence_level: IntelligenceLevel, document_count: int,
                                     deck_style_payload: Mapping[str, object] | None = None,
                                     gap_status_by_point_id: Mapping[str, str] | None = None) -> dict[str, object]:
    """Copy only stable settings/aggregate metadata; never card or source contents."""
    if not isinstance(generation_settings, Mapping): raise TypeError("generation_settings must be a mapping")
    if not isinstance(learning_intent, LearningIntent): raise TypeError("learning_intent must be a LearningIntent")
    try: level = IntelligenceLevel(intelligence_level)
    except (TypeError, ValueError): raise ValueError("intelligence_level is unsupported") from None
    if isinstance(document_count, bool) or not isinstance(document_count, int) or document_count < 1: raise ValueError("document_count must be a positive integer")
    settings = {key: generation_settings[key] for key in _GENERATION_SETTING_KEYS if key in generation_settings}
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
    return {key: source[key] for key in _DECK_STYLE_KEYS if key in source}


def _safe_gaps(gaps):
    if gaps is None: return {}
    if not isinstance(gaps, Mapping): raise TypeError("gap_status_by_point_id must be a mapping")
    safe = {}
    for point_id, status in gaps.items():
        if not isinstance(point_id, str) or not _SAFE_POINT_ID.fullmatch(point_id) or status not in _SAFE_STATUS:
            raise ValueError("gap status entries must use safe point IDs and statuses")
        safe[point_id] = status
    return dict(sorted(safe.items()))


def _freeze(value):
    if isinstance(value, Mapping): return MappingProxyType({key: _freeze(item) for key, item in value.items()})
    if isinstance(value, (tuple, list)): return tuple(_freeze(item) for item in value)
    if isinstance(value, Enum): return value.value
    return value
