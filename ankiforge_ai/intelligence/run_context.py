"""The sole v0.16 constructor for a redacted immutable run settings snapshot."""

from __future__ import annotations

import re
import math
from enum import Enum
from types import MappingProxyType
from typing import Mapping

from .learning_intent import LearningIntent
from .models import IntelligenceLevel
from ..document.limits import MAX_FILES_PER_BATCH
from ..pipeline.generation_settings import GenerationSettings
from .deck_style import DeckStyleProfile
from .deck_style import DECK_STYLE_PREFERENCE_ROLE

_GENERATION_SETTING_KEYS = frozenset({
    "card_mode", "card_count", "answer_length", "language", "learning_goal",
    "content_depth", "preferred_card_min", "preferred_card_max", "card_hard_max",
})
_DECK_STYLE_KEYS = frozenset({
    "enabled", "sampled_note_count", "field_names", "front_length_range",
    "back_length_range", "bullet_ratio", "html_ratio", "common_layout_patterns",
    "common_tags", "preferred_template_hints", "examples_included",
    "median_front_length", "median_back_length", "question_style_patterns",
    "answer_density_band", "language_tendency_band",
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
    if isinstance(document_count, bool) or not isinstance(document_count, int) or not 1 <= document_count <= MAX_FILES_PER_BATCH: raise ValueError("document_count must be within the imported batch limit")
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
    # Provider payloads can be passed directly; aggregate wrappers are exact.
    if "aggregate" in payload:
        if set(payload) not in ({"aggregate"}, {"role", "aggregate"}):
            raise ValueError("deck_style payload contains unsupported fields")
        if (
            "role" in payload
            and payload["role"] != DECK_STYLE_PREFERENCE_ROLE
        ):
            raise ValueError("deck_style role is unsupported")
    elif set(payload) - _DECK_STYLE_KEYS:
        raise ValueError("deck_style payload contains unsupported fields")
    source = payload.get("aggregate", payload)
    if not isinstance(source, Mapping): raise ValueError("deck_style aggregate must be a mapping")
    if set(source) - _DECK_STYLE_KEYS:
        raise ValueError("deck_style aggregate contains unsupported fields")
    values = dict(source)
    try:
        if values.get("enabled", False):
            profile = DeckStyleProfile(
                selected_deck_id=1,
                selected_deck_label="aggregate",
                **values,
            )
        else:
            profile = DeckStyleProfile(**values)
    except (TypeError, ValueError):
        raise ValueError("deck_style payload must contain only bounded aggregates")
    return {
        **profile.to_provider_payload(),
        "role": DECK_STYLE_PREFERENCE_ROLE,
    }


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
