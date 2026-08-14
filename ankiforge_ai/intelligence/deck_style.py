"""Opt-in aggregate-only deck-style profile foundation.

This module contains no Anki query or collection access. Callers may construct a
read-only query specification and pass already sampled note-shaped data to the
pure summarizer.
"""

from __future__ import annotations

import html
import math
import re
import statistics
import unicodedata
from collections import Counter
from dataclasses import dataclass
from itertools import islice
from typing import Mapping, Optional


DEFAULT_DECK_STYLE_MAX_NOTES = 20
MAX_STYLE_FIELDS = 32
MAX_STYLE_TAGS = 16
MAX_STYLE_HINTS = 8
MAX_STYLE_TEXT_CHARS = 12_000
REAL_DECK_STYLE_SAMPLING_ENABLED = True
DECK_STYLE_PREFERENCE_ROLE = "style_preference_not_source"
_HTML_TAG = re.compile(r"</?[A-Za-z][^>\n]{0,200}>")
_BULLET_LINE = re.compile(r"^\s*(?:[-*+]\s+|\d+[.)]\s+)")
_ABSOLUTE_WINDOWS_PATH = re.compile(r"^[A-Za-z]:[\\/]")
_LATIN_LETTER = re.compile(r"[A-Za-z]")
_COMPLETION_MARKER = re.compile(r"(?:_{2,}|\.{3,}|…)$")
_INTERROGATIVE_START = re.compile(
    r"^(?:what|why|when|where|who|which|how|is|are|does|do|can|define|explain)\b",
    re.IGNORECASE,
)
_CJK_INTERROGATIVE_START = re.compile(
    r"^(?:什么|为何|为什么|如何|谁|何时|什么时候|哪里|哪|是否|请解释|请定义)"
)


@dataclass(frozen=True, repr=False)
class DeckStyleQuery:
    enabled: bool = False
    selected_deck_id: Optional[int] = None
    selected_deck_label: Optional[str] = None
    max_notes: int = DEFAULT_DECK_STYLE_MAX_NOTES
    include_descendants: bool = False
    allow_full_scan: bool = False
    allow_mutation: bool = False
    aggregate_only: bool = True
    real_sampling_enabled: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.enabled, bool):
            raise TypeError("enabled must be a boolean")
        _validate_max_notes(self.max_notes)
        if self.enabled:
            _validate_deck_id(self.selected_deck_id)
            label = _validate_deck_label(self.selected_deck_label)
            object.__setattr__(self, "selected_deck_label", label)
        elif self.selected_deck_id is not None or self.selected_deck_label is not None:
            raise ValueError("disabled deck style cannot select a deck")
        if self.real_sampling_enabled and not self.enabled:
            raise ValueError("real sampling requires opt-in deck style")
        for value, name, expected in (
            (self.include_descendants, "include_descendants", False),
            (self.allow_full_scan, "allow_full_scan", False),
            (self.allow_mutation, "allow_mutation", False),
            (self.aggregate_only, "aggregate_only", True),
            (self.real_sampling_enabled, "real_sampling_enabled", False),
        ):
            if not isinstance(value, bool):
                raise TypeError(f"{name} must be a boolean")
            if name == "real_sampling_enabled":
                if value and not REAL_DECK_STYLE_SAMPLING_ENABLED:
                    raise ValueError("real sampling is disabled")
            elif value is not expected:
                raise ValueError(f"{name} violates the read-only query policy")

    def __repr__(self) -> str:
        return (
            "DeckStyleQuery("
            f"enabled={self.enabled}, selected_deck_id={self.selected_deck_id!r}, "
            f"selected_deck_label={self.selected_deck_label!r}, "
            f"max_notes={self.max_notes}, aggregate_only=True)"
        )


@dataclass(frozen=True, repr=False)
class DeckStyleProfile:
    enabled: bool = False
    selected_deck_id: Optional[int] = None
    selected_deck_label: Optional[str] = None
    sampled_note_count: int = 0
    field_names: tuple[str, ...] = ()
    front_length_range: tuple[int, int] = (0, 0)
    back_length_range: tuple[int, int] = (0, 0)
    median_front_length: int = 0
    median_back_length: int = 0
    bullet_ratio: float = 0.0
    html_ratio: float = 0.0
    common_layout_patterns: tuple[str, ...] = ()
    common_tags: tuple[str, ...] = ()
    preferred_template_hints: tuple[str, ...] = ()
    question_style_patterns: tuple[str, ...] = ()
    answer_density_band: str = "unknown"
    language_tendency_band: str = "unknown"
    examples_included: bool = False
    real_sampling_enabled: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.enabled, bool):
            raise TypeError("enabled must be a boolean")
        if self.enabled:
            _validate_deck_id(self.selected_deck_id)
            label = _validate_deck_label(self.selected_deck_label)
            object.__setattr__(self, "selected_deck_label", label)
        elif self.selected_deck_id is not None or self.selected_deck_label is not None:
            raise ValueError("disabled profile cannot select a deck")
        if self.real_sampling_enabled and not self.enabled:
            raise ValueError("real sampling requires opt-in deck style")
        if (
            isinstance(self.sampled_note_count, bool)
            or not isinstance(self.sampled_note_count, int)
            or not 0 <= self.sampled_note_count <= DEFAULT_DECK_STYLE_MAX_NOTES
        ):
            raise ValueError("sampled_note_count must be between zero and twenty")
        field_names = _validated_labels(
            self.field_names,
            MAX_STYLE_FIELDS,
            "field_names",
        )
        patterns = _validated_values(
            self.common_layout_patterns,
            ("plain", "bulleted", "html"),
            "common_layout_patterns",
        )
        tags = _validated_labels(
            self.common_tags,
            MAX_STYLE_TAGS,
            "common_tags",
        )
        hints = _validated_labels(
            self.preferred_template_hints,
            MAX_STYLE_HINTS,
            "preferred_template_hints",
        )
        front_range = _validated_range(
            self.front_length_range,
            "front_length_range",
        )
        back_range = _validated_range(
            self.back_length_range,
            "back_length_range",
        )
        question_patterns = _validated_values(
            self.question_style_patterns,
            ("direct_question", "term_prompt", "completion_prompt"),
            "question_style_patterns",
        )
        for value, name in (
            (self.median_front_length, "median_front_length"),
            (self.median_back_length, "median_back_length"),
        ):
            if (
                isinstance(value, bool)
                or not isinstance(value, int)
                or not 0 <= value <= MAX_STYLE_TEXT_CHARS
            ):
                raise ValueError(f"{name} must be a bounded non-negative integer")
        for median, value_range, name in (
            (
                self.median_front_length,
                front_range,
                "median_front_length",
            ),
            (
                self.median_back_length,
                back_range,
                "median_back_length",
            ),
        ):
            if (
                self.sampled_note_count
                and median
                and not value_range[0] <= median <= value_range[1]
            ):
                raise ValueError(f"{name} must stay inside its length range")
        if self.answer_density_band not in {
            "unknown", "concise", "balanced", "detailed"
        }:
            raise ValueError("answer_density_band is unsupported")
        if self.language_tendency_band not in {"unknown", "zh", "en", "mixed"}:
            raise ValueError("language_tendency_band is unsupported")
        for value, name in (
            (self.bullet_ratio, "bullet_ratio"),
            (self.html_ratio, "html_ratio"),
        ):
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise TypeError(f"{name} must be a finite ratio")
            if not math.isfinite(value) or not 0.0 <= value <= 1.0:
                raise ValueError(f"{name} must be between zero and one")
            object.__setattr__(self, name, float(value))
        for value, name in (
            (self.examples_included, "examples_included"),
            (self.real_sampling_enabled, "real_sampling_enabled"),
        ):
            if not isinstance(value, bool):
                raise TypeError(f"{name} must be a boolean")
            if value:
                if name == "real_sampling_enabled":
                    if not REAL_DECK_STYLE_SAMPLING_ENABLED:
                        raise ValueError("real sampling is disabled")
                    continue
                raise ValueError("note examples are disabled by default")
        if not self.enabled and (
            self.sampled_note_count
            or field_names
            or patterns
            or tags
            or hints
            or front_range != (0, 0)
            or back_range != (0, 0)
            or self.median_front_length
            or self.median_back_length
            or self.bullet_ratio
            or self.html_ratio
            or question_patterns
            or self.answer_density_band != "unknown"
            or self.language_tendency_band != "unknown"
        ):
            raise ValueError("disabled profile cannot contain sampled aggregates")
        object.__setattr__(self, "field_names", field_names)
        object.__setattr__(self, "front_length_range", front_range)
        object.__setattr__(self, "back_length_range", back_range)
        object.__setattr__(self, "common_layout_patterns", patterns)
        object.__setattr__(self, "common_tags", tags)
        object.__setattr__(self, "preferred_template_hints", hints)
        object.__setattr__(self, "question_style_patterns", question_patterns)

    def to_provider_payload(self) -> dict:
        if not self.enabled:
            return {"enabled": False}
        return {
            "enabled": True,
            "sampled_note_count": self.sampled_note_count,
            "field_names": self.field_names,
            "front_length_range": self.front_length_range,
            "back_length_range": self.back_length_range,
            "median_front_length": self.median_front_length,
            "median_back_length": self.median_back_length,
            "bullet_ratio": self.bullet_ratio,
            "html_ratio": self.html_ratio,
            "common_layout_patterns": self.common_layout_patterns,
            "common_tags": self.common_tags,
            "preferred_template_hints": self.preferred_template_hints,
            "question_style_patterns": self.question_style_patterns,
            "answer_density_band": self.answer_density_band,
            "language_tendency_band": self.language_tendency_band,
            "examples_included": False,
        }

    def __repr__(self) -> str:
        return (
            "DeckStyleProfile("
            f"enabled={self.enabled}, selected_deck_id={self.selected_deck_id!r}, "
            f"selected_deck_label={self.selected_deck_label!r}, "
            f"sampled_notes={self.sampled_note_count}, "
            f"fields={len(self.field_names)}, layouts={len(self.common_layout_patterns)}, "
            f"tags={len(self.common_tags)}, hints={len(self.preferred_template_hints)}, "
            f"examples=False, real_sampling={self.real_sampling_enabled})"
        )


def build_deck_style_query(
    *,
    enabled: bool = False,
    selected_deck_id: Optional[int] = None,
    selected_deck_label: Optional[str] = None,
    max_notes: int = DEFAULT_DECK_STYLE_MAX_NOTES,
    enable_real_sampling: bool = False,
) -> DeckStyleQuery:
    return DeckStyleQuery(
        enabled=enabled,
        selected_deck_id=selected_deck_id,
        selected_deck_label=selected_deck_label,
        max_notes=max_notes,
        real_sampling_enabled=enable_real_sampling,
    )


def summarize_deck_style(
    notes,
    *,
    query: Optional[DeckStyleQuery] = None,
) -> DeckStyleProfile:
    resolved = DeckStyleQuery() if query is None else query
    if not isinstance(resolved, DeckStyleQuery):
        raise TypeError("query must be a DeckStyleQuery")
    if not resolved.enabled:
        return DeckStyleProfile()
    try:
        note_items = tuple(islice(iter(notes), resolved.max_notes))
    except TypeError:
        raise TypeError("notes must be iterable") from None
    field_names = []
    seen_field_names = set()
    front_lengths = []
    back_lengths = []
    tag_counts = Counter()
    tag_first_seen = {}
    hint_counts = Counter()
    hint_first_seen = {}
    html_notes = 0
    bullet_notes = 0
    plain_notes = 0
    question_styles = []
    seen_question_styles = set()
    language_text = []
    for note_index, note in enumerate(note_items):
        fields, front, back, tags, hint = _validated_note(note)
        for field_name in fields:
            if field_name not in seen_field_names:
                if len(field_names) >= MAX_STYLE_FIELDS:
                    raise ValueError("note field names exceed the approved limit")
                seen_field_names.add(field_name)
                field_names.append(field_name)
        plain_front = _plain_text(front)
        plain_back = _plain_text(back)
        front_lengths.append(len(plain_front))
        back_lengths.append(len(plain_back))
        question_style = _question_style(plain_front)
        if question_style not in seen_question_styles:
            seen_question_styles.add(question_style)
            question_styles.append(question_style)
        language_text.extend((plain_front, plain_back))
        combined = f"{front}\n{back}"
        has_html = bool(_HTML_TAG.search(combined))
        has_bullets = any(_BULLET_LINE.match(line) for line in combined.splitlines())
        html_notes += has_html
        bullet_notes += has_bullets
        plain_notes += not has_html and not has_bullets
        for tag in tags:
            if tag not in tag_first_seen:
                tag_first_seen[tag] = len(tag_first_seen)
            tag_counts[tag] += 1
        if hint:
            if hint not in hint_first_seen:
                hint_first_seen[hint] = len(hint_first_seen)
            hint_counts[hint] += 1
    sampled_count = len(note_items)
    layouts = tuple(
        name
        for name, present in (
            ("plain", bool(plain_notes)),
            ("bulleted", bool(bullet_notes)),
            ("html", bool(html_notes)),
        )
        if present
    )
    return DeckStyleProfile(
        enabled=True,
        selected_deck_id=resolved.selected_deck_id,
        selected_deck_label=resolved.selected_deck_label,
        sampled_note_count=sampled_count,
        field_names=tuple(field_names),
        front_length_range=_length_range(front_lengths),
        back_length_range=_length_range(back_lengths),
        median_front_length=_integer_median(front_lengths),
        median_back_length=_integer_median(back_lengths),
        bullet_ratio=0.0 if not sampled_count else round(bullet_notes / sampled_count, 4),
        html_ratio=0.0 if not sampled_count else round(html_notes / sampled_count, 4),
        common_layout_patterns=layouts,
        common_tags=_ranked_values(tag_counts, tag_first_seen, MAX_STYLE_TAGS),
        preferred_template_hints=_ranked_values(
            hint_counts,
            hint_first_seen,
            MAX_STYLE_HINTS,
        ),
        question_style_patterns=tuple(question_styles),
        answer_density_band=_answer_density(back_lengths),
        language_tendency_band=_language_tendency(language_text),
        real_sampling_enabled=resolved.real_sampling_enabled,
    )


def _validated_note(note: object):
    if not isinstance(note, Mapping):
        raise TypeError("deck style notes must be mappings")
    fields = note.get("fields")
    if not isinstance(fields, Mapping):
        raise TypeError("note fields must be a mapping")
    try:
        field_keys = tuple(islice(iter(fields), MAX_STYLE_FIELDS + 1))
    except TypeError:
        raise TypeError("note fields must be iterable") from None
    if len(field_keys) > MAX_STYLE_FIELDS:
        raise ValueError("note fields exceed the approved limit")
    normalized_fields = {}
    for name in field_keys:
        value = fields[name]
        label = _validate_aggregate_label(name, "field name")
        if not isinstance(value, str):
            raise TypeError("note field values must be strings")
        if len(value) > MAX_STYLE_TEXT_CHARS:
            raise ValueError("note field value exceeds the style limit")
        normalized_fields[label] = value
    front_field = note.get("front_field")
    back_field = note.get("back_field")
    if not isinstance(front_field, str) or not isinstance(back_field, str):
        raise TypeError("front_field and back_field must be strings")
    if front_field not in normalized_fields or back_field not in normalized_fields:
        raise ValueError("named front/back fields must exist")
    tags = note.get("tags", ())
    tags = _validated_labels(tags, MAX_STYLE_TAGS, "note tags")
    hint = note.get("template_hint", "")
    if hint:
        hint = _validate_aggregate_label(hint, "template hint")
    elif not isinstance(hint, str):
        raise TypeError("template_hint must be a string")
    return (
        normalized_fields,
        normalized_fields[front_field],
        normalized_fields[back_field],
        tags,
        hint,
    )


def _plain_text(value: str) -> str:
    return html.unescape(_HTML_TAG.sub("", value)).strip()


def _length_range(values) -> tuple[int, int]:
    if not values:
        return (0, 0)
    return (min(values), max(values))


def _integer_median(values) -> int:
    if not values:
        return 0
    return int(statistics.median(values))


def _question_style(front: str) -> str:
    normalized = front.strip()
    if _COMPLETION_MARKER.search(normalized):
        return "completion_prompt"
    without_punctuation = normalized.rstrip("?？").strip()
    if (
        normalized.endswith(("?", "？"))
        and (
            _INTERROGATIVE_START.search(without_punctuation)
            or _CJK_INTERROGATIVE_START.search(without_punctuation)
            or len(without_punctuation.split()) > 2
        )
    ):
        return "direct_question"
    return "term_prompt"


def _answer_density(back_lengths) -> str:
    median = _integer_median(back_lengths)
    if not back_lengths:
        return "unknown"
    if median <= 80:
        return "concise"
    if median <= 200:
        return "balanced"
    return "detailed"


def _language_tendency(values) -> str:
    combined = "".join(values)
    has_zh = any("\u3400" <= character <= "\u9fff" for character in combined)
    has_en = bool(_LATIN_LETTER.search(combined))
    if has_zh and has_en:
        return "mixed"
    if has_zh:
        return "zh"
    if has_en:
        return "en"
    return "unknown"


def _ranked_values(counts, first_seen, limit: int) -> tuple[str, ...]:
    return tuple(
        sorted(
            counts,
            key=lambda item: (-counts[item], first_seen[item]),
        )[:limit]
    )


def _validate_deck_id(value: object) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        raise ValueError("selected_deck_id must be a positive integer")


def _validate_deck_label(value: object) -> str:
    try:
        label = _validate_aggregate_label(value, "deck label")
    except (TypeError, ValueError):
        raise ValueError("deck label must be a safe bounded label") from None
    normalized = label.replace("\\", "/")
    if (
        normalized.startswith("/")
        or _ABSOLUTE_WINDOWS_PATH.match(label)
        or any(part == ".." for part in normalized.split("/"))
        or "/" in normalized
    ):
        raise ValueError("deck label must not contain a path")
    return label


def _validate_aggregate_label(value: object, name: str) -> str:
    if not isinstance(value, str):
        raise TypeError(f"{name} must be a string")
    normalized = unicodedata.normalize("NFKC", value).strip()
    if (
        not normalized
        or len(normalized) > 120
        or any(unicodedata.category(character).startswith("C") for character in normalized)
    ):
        raise ValueError(f"{name} must be a safe bounded label")
    return normalized


def _validate_max_notes(value: object) -> None:
    if isinstance(value, bool) or not isinstance(value, int):
        raise TypeError("max_notes must be an integer")
    if not 1 <= value <= DEFAULT_DECK_STYLE_MAX_NOTES:
        raise ValueError("max_notes must be between one and twenty")


def _validated_labels(value, limit: int, name: str) -> tuple[str, ...]:
    if isinstance(value, (str, bytes)):
        raise TypeError(f"{name} must be a sequence")
    try:
        result = tuple(islice(iter(value), limit + 1))
    except TypeError:
        raise TypeError(f"{name} must be iterable") from None
    if len(result) > limit:
        raise ValueError(f"{name} exceeds the approved limit")
    labels = tuple(_validate_aggregate_label(item, name) for item in result)
    if len(set(labels)) != len(labels):
        raise ValueError(f"{name} must contain unique labels")
    return labels


def _validated_values(value, allowed, name: str) -> tuple[str, ...]:
    result = _validated_labels(value, len(allowed), name)
    if any(item not in allowed for item in result):
        raise ValueError(f"{name} contains an unsupported value")
    return result


def _validated_range(value, name: str) -> tuple[int, int]:
    if isinstance(value, (str, bytes)):
        raise TypeError(f"{name} must contain two integers")
    try:
        result = tuple(value)
    except TypeError:
        raise TypeError(f"{name} must contain two integers") from None
    if len(result) != 2:
        raise ValueError(f"{name} must contain two integers")
    if any(
        isinstance(item, bool)
        or not isinstance(item, int)
        or not 0 <= item <= MAX_STYLE_TEXT_CHARS
        for item in result
    ):
        raise ValueError(f"{name} must contain bounded non-negative integers")
    if result[0] > result[1]:
        raise ValueError(f"{name} minimum exceeds maximum")
    return result
