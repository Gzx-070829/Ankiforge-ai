"""Focus-safe review shortcuts isolated from the review panel."""

from __future__ import annotations

from aqt.qt import (
    QAbstractSpinBox,
    QApplication,
    QComboBox,
    QDialog,
    QEvent,
    QLineEdit,
    QObject,
    QPlainTextEdit,
    QTextEdit,
    Qt,
)


_ACTIONS = {
    "K": "keep",
    "D": "discard",
    "E": "edit",
    "Up": "previous",
    "Down": "next",
}
_TEXT_ENTRY_PROPERTIES = (
    "textEntry",
    "ankiEditor",
    "editorWidget",
    "reviewShortcutBlocked",
)


class ReviewShortcutPolicy:
    """Pure key/focus decision with no event or callback side effects."""

    def action_for(
        self,
        key_name: str,
        *,
        focus: object,
        active_modal: object | None = None,
        editing: bool = False,
        enabled: bool = True,
    ) -> str | None:
        if (
            key_name not in _ACTIONS
            or not enabled
            or editing
            or active_modal is not None
            or focus is None
            or _is_text_entry(focus)
        ):
            return None
        return _ACTIONS[key_name]


class ReviewShortcutController(QObject):
    """Application event filter scoped to one disposable card-maker panel."""

    def __init__(
        self,
        panel,
        *,
        current_candidate,
        keep,
        discard,
        edit,
        previous,
        next,
        enabled=lambda: True,
        editing=lambda: False,
        policy=None,
        application=None,
    ):
        super().__init__(panel)
        callbacks = (current_candidate, keep, discard, edit, previous, next)
        if not all(callable(callback) for callback in callbacks):
            raise TypeError("review shortcut callbacks must be callable")
        if not callable(enabled) or not callable(editing):
            raise TypeError("review shortcut state getters must be callable")
        self._panel = panel
        self._current_candidate = current_candidate
        self._callbacks = {
            "keep": keep,
            "discard": discard,
            "edit": edit,
            "previous": previous,
            "next": next,
        }
        self._enabled = enabled
        self._editing = editing
        self._policy = policy or ReviewShortcutPolicy()
        self._application = application or QApplication.instance()
        self._editing_active = False
        self._disposed = False
        if self._application is not None:
            self._application.installEventFilter(self)

    def eventFilter(self, watched, event):
        if self._disposed or event.type() != QEvent.Type.KeyPress:
            return False
        if _event_has_modifiers(event):
            return False
        app = self._application
        if app is None:
            return False
        focus = app.focusWidget()
        if not self._focus_is_inside_panel(focus):
            return False
        candidate = self._current_candidate()
        candidate_id = _candidate_id(candidate)
        if candidate_id is None:
            return False
        action = self._policy.action_for(
            _event_key_name(event),
            focus=focus,
            active_modal=app.activeModalWidget(),
            editing=self._editing_active or bool(self._editing()),
            enabled=bool(self._enabled()),
        )
        if action is None:
            return False
        callback = self._callbacks.get(action)
        if callback is None:
            return False
        if action == "edit":
            self._editing_active = True
            try:
                callback(candidate_id)
            finally:
                self._editing_active = False
        else:
            callback(candidate_id)
        event.accept()
        return True

    def dispose(self):
        if self._disposed:
            return
        self._disposed = True
        if self._application is not None:
            self._application.removeEventFilter(self)
        self._callbacks.clear()
        self._current_candidate = lambda: None
        self._enabled = lambda: False
        self._editing = lambda: False
        self._application = None
        self._panel = None

    def _focus_is_inside_panel(self, focus) -> bool:
        if focus is None or self._panel is None:
            return False
        return focus is self._panel or bool(self._panel.isAncestorOf(focus))


def _is_text_entry(focus) -> bool:
    if isinstance(
        focus,
        (QTextEdit, QPlainTextEdit, QLineEdit, QAbstractSpinBox, QDialog),
    ):
        return True
    if isinstance(focus, QComboBox):
        return True
    property_getter = getattr(focus, "property", None)
    return bool(
        callable(property_getter)
        and any(property_getter(name) for name in _TEXT_ENTRY_PROPERTIES)
    )


def _candidate_id(candidate) -> str | None:
    if isinstance(candidate, str):
        value = candidate
    elif isinstance(candidate, dict):
        value = candidate.get("id") or candidate.get("candidate_id")
    else:
        value = getattr(candidate, "id", None)
    return value if isinstance(value, str) and value else None


def _event_key_name(event) -> str:
    explicit = getattr(event, "key_name", None)
    if isinstance(explicit, str):
        return explicit
    key = event.key()
    keys = getattr(Qt, "Key", Qt)
    mapping = {
        getattr(keys, "Key_K", None): "K",
        getattr(keys, "Key_D", None): "D",
        getattr(keys, "Key_E", None): "E",
        getattr(keys, "Key_Up", None): "Up",
        getattr(keys, "Key_Down", None): "Down",
    }
    return mapping.get(key, "")


def _event_has_modifiers(event) -> bool:
    modifiers = getattr(event, "modifiers", None)
    if not callable(modifiers):
        return False
    no_modifier = getattr(
        getattr(Qt, "KeyboardModifier", Qt),
        "NoModifier",
        0,
    )
    flags = modifiers()
    if flags == no_modifier:
        return False
    # Qt on macOS also reports KeypadModifier for the arrow keys.
    keypad = getattr(getattr(Qt, "KeyboardModifier", Qt), "KeypadModifier", None)
    return not (keypad is not None and flags == keypad and _event_key_name(event) in ("Up", "Down"))


__all__ = ["ReviewShortcutController", "ReviewShortcutPolicy"]
