"""AnkiForge note layouts, keyed by the number visible in the note type.

A saved note type is a copy. Never upgrade its fields, CSS or HTML in place.
Only exact matches may use built-in rendering or desktop enhancements.
"""

from __future__ import annotations

from dataclasses import dataclass
from types import MappingProxyType, ModuleType

from . import learning_1, learning_2, learning_3
from . import pocket_4, pocket_5, pocket_6, pocket_7, pocket_8


@dataclass(frozen=True)
class Layout:
    face: ModuleType
    preview: str = ""
    native_review: bool = False
    contextual: bool = False

    @property
    def fields(self) -> tuple[str, ...]:
        return getattr(self.face, "FIELDS", learning_1.FIELDS)

    def matches(self, model) -> bool:
        return learning_1.matches(
            model, css=self.face.CSS, question=self.face.QUESTION,
            answer=self.face.ANSWER, fields=self.fields,
        )


# Keep the opt-in desktop treatment limited to its supported formats.
# Pocket 4, for instance, has a portable preview but no Guide field.
LAYOUTS = MappingProxyType({
    1: Layout(learning_1),
    2: Layout(learning_2),
    3: Layout(learning_3, preview="learning", native_review=True),
    4: Layout(pocket_4, preview="portable"),
    5: Layout(pocket_5, preview="portable", native_review=True),
    6: Layout(pocket_6, preview="portable", native_review=True, contextual=True),
    7: Layout(pocket_7, preview="portable", native_review=True, contextual=True),
    8: Layout(pocket_8, preview="portable", native_review=True, contextual=True),
})


def for_model(model) -> Layout | None:
    """Check fields, markup and requirements too, even for a familiar name."""
    return next((layout for layout in LAYOUTS.values() if layout.matches(model)), None)


def for_stylesheet(css: str) -> Layout | None:
    """Recognize a style for preview only. This never approves an Anki model."""
    return next((layout for layout in LAYOUTS.values() if layout.face.CSS == css), None)
