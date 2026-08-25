"""Selected-deck-only, read-only collection adapter for style aggregates."""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from itertools import islice
import threading

from ..intelligence.deck_style import (
    DEFAULT_DECK_STYLE_MAX_NOTES,
    MAX_STYLE_FIELDS,
    DeckStyleProfile,
    DeckStyleQuery,
    summarize_deck_style,
)


class DeckStyleSamplingState(str, Enum):
    OFF = "off"
    UNAVAILABLE = "unavailable"
    SUCCESS = "success"
    ERROR = "error"


@dataclass(frozen=True, repr=False)
class DeckStyleSamplingResult:
    state: DeckStyleSamplingState
    profile: DeckStyleProfile
    message_code: str

    def __post_init__(self) -> None:
        if not isinstance(self.state, DeckStyleSamplingState):
            raise TypeError("state must be a DeckStyleSamplingState")
        if not isinstance(self.profile, DeckStyleProfile):
            raise TypeError("profile must be a DeckStyleProfile")
        if not isinstance(self.message_code, str) or not self.message_code:
            raise ValueError("message_code must be a non-empty string")

    @property
    def success(self) -> bool:
        return self.state is DeckStyleSamplingState.SUCCESS


class ReadOnlyDeckStyleSampler:
    """Read no more than twenty notes from one exact selected-deck query."""

    def __init__(self, collection):
        self._collection = collection

    def sample(self, query: DeckStyleQuery) -> DeckStyleSamplingResult:
        if not isinstance(query, DeckStyleQuery):
            raise TypeError("query must be a DeckStyleQuery")
        if not query.enabled or not query.real_sampling_enabled:
            return DeckStyleSamplingResult(
                state=DeckStyleSamplingState.OFF,
                profile=DeckStyleProfile(),
                message_code="deck_style_sampling_off",
            )
        if threading.current_thread() is not threading.main_thread():
            return DeckStyleSamplingResult(
                state=DeckStyleSamplingState.ERROR,
                profile=DeckStyleProfile(),
                message_code="deck_style_collection_context_required",
            )

        ephemeral_notes = []
        try:
            found_ids = self._collection.find_notes(
                f"did:{query.selected_deck_id}"
            )
            note_ids = sorted(
                {
                    note_id
                    for note_id in found_ids
                    if (
                        isinstance(note_id, int)
                        and not isinstance(note_id, bool)
                        and note_id > 0
                    )
                }
            )[: min(query.max_notes, DEFAULT_DECK_STYLE_MAX_NOTES)]
            if not note_ids:
                return _unavailable()
            for note_id in note_ids:
                note = self._collection.get_note(note_id)
                shaped = _ephemeral_note_shape(note)
                if shaped is not None:
                    ephemeral_notes.append(shaped)
            if not ephemeral_notes:
                return _unavailable()
            profile = summarize_deck_style(ephemeral_notes, query=query)
            return DeckStyleSamplingResult(
                state=DeckStyleSamplingState.SUCCESS,
                profile=profile,
                message_code="deck_style_sampled",
            )
        except Exception:
            return DeckStyleSamplingResult(
                state=DeckStyleSamplingState.ERROR,
                profile=DeckStyleProfile(),
                message_code="deck_style_sample_failed",
            )
        finally:
            ephemeral_notes.clear()


def _ephemeral_note_shape(note):
    keys = getattr(note, "keys", None)
    if not callable(keys):
        return None
    field_names = tuple(islice(iter(keys()), MAX_STYLE_FIELDS + 1))
    if len(field_names) < 2 or len(field_names) > MAX_STYLE_FIELDS:
        return None
    if not all(isinstance(name, str) and name.strip() for name in field_names):
        return None
    fields = {name: note[name] for name in field_names}
    if not all(isinstance(value, str) for value in fields.values()):
        return None
    if not fields[field_names[0]].strip() or not fields[field_names[1]].strip():
        return None
    tags = getattr(note, "tags", ())
    note_type = note.note_type()
    note_type_name = note_type.get("name", "") if isinstance(note_type, dict) else ""
    if not isinstance(note_type_name, str):
        note_type_name = ""
    return {
        "fields": fields,
        "front_field": field_names[0],
        "back_field": field_names[1],
        "tags": tuple(tags),
        "template_hint": note_type_name,
    }


def _unavailable() -> DeckStyleSamplingResult:
    return DeckStyleSamplingResult(
        state=DeckStyleSamplingState.UNAVAILABLE,
        profile=DeckStyleProfile(),
        message_code="deck_style_sample_unavailable",
    )


__all__ = [
    "DeckStyleSamplingResult",
    "DeckStyleSamplingState",
    "ReadOnlyDeckStyleSampler",
]
