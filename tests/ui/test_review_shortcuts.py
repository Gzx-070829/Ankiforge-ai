import importlib
import sys
import types
import unittest
from pathlib import Path


class QObject:
    def __init__(self, parent=None):
        self.parent = parent


class QEvent:
    class Type:
        KeyPress = 6


class QApplication:
    _instance = None

    @classmethod
    def instance(cls):
        return cls._instance


class QTextEdit: pass
class QPlainTextEdit: pass
class QLineEdit: pass
class QComboBox:
    def __init__(self, editable=False): self._editable = editable
    def isEditable(self): return self._editable
class QAbstractSpinBox: pass
class QDialog: pass


def _install_qt():
    qt = types.ModuleType("aqt.qt")
    for value in (
        QObject, QEvent, QApplication, QTextEdit, QPlainTextEdit, QLineEdit,
        QComboBox, QAbstractSpinBox, QDialog,
    ):
        setattr(qt, value.__name__, value)
    qt.Qt = types.SimpleNamespace(
        Key=types.SimpleNamespace(),
        KeyboardModifier=types.SimpleNamespace(NoModifier=0, KeypadModifier=2),
    )
    aqt = types.ModuleType("aqt")
    aqt.qt = qt
    sys.modules["aqt"] = aqt
    sys.modules["aqt.qt"] = qt


class PlainWidget:
    def property(self, unused): return None


class FakeEditorWidget(PlainWidget):
    def property(self, name):
        return name in {"ankiEditor", "textEntry"}


class _Panel:
    def __init__(self, children): self.children = set(children)
    def isAncestorOf(self, widget): return widget in self.children


class _App:
    def __init__(self, focus):
        self.focus = focus
        self.modal = None
        self.installed = []
        self.removed = []
    def installEventFilter(self, value): self.installed.append(value)
    def removeEventFilter(self, value): self.removed.append(value)
    def focusWidget(self): return self.focus
    def activeModalWidget(self): return self.modal


class _KeyEvent:
    def __init__(self, key_name, modifiers=0):
        self.key_name = key_name
        self._modifiers = modifiers
        self.accepted = False
    def type(self): return QEvent.Type.KeyPress
    def modifiers(self): return self._modifiers
    def accept(self): self.accepted = True


class ReviewShortcutsV016Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _install_qt()
        sys.modules.pop("ankiforge_ai.ui.review_shortcuts", None)
        cls.module = importlib.import_module("ankiforge_ai.ui.review_shortcuts")

    def test_policy_has_exact_mapping_and_suppresses_text_entry(self):
        policy = self.module.ReviewShortcutPolicy()
        expected = {
            "K": "keep", "D": "discard", "E": "edit",
            "Up": "previous", "Down": "next",
        }
        for key, action in expected.items():
            self.assertEqual(policy.action_for(key, focus=PlainWidget()), action)
        for focus in (
            QTextEdit(), QPlainTextEdit(), QLineEdit(), QComboBox(False),
            QComboBox(True),
            QAbstractSpinBox(), QDialog(), FakeEditorWidget(),
        ):
            with self.subTest(focus=type(focus).__name__):
                self.assertIsNone(policy.action_for("D", focus=focus))

    def test_policy_blocks_modal_editing_disabled_and_unmarked_keys(self):
        policy = self.module.ReviewShortcutPolicy()
        focus = PlainWidget()
        self.assertIsNone(policy.action_for("D", focus=focus, active_modal=object()))
        self.assertIsNone(policy.action_for("D", focus=focus, editing=True))
        self.assertIsNone(policy.action_for("D", focus=focus, enabled=False))
        self.assertIsNone(policy.action_for("X", focus=focus))

    def test_controller_is_scoped_candidate_aware_and_disposable(self):
        focus = PlainWidget()
        app = _App(focus)
        panel = _Panel((focus,))
        actions = []
        candidate = {"id": "candidate-stable"}
        controller = self.module.ReviewShortcutController(
            panel,
            current_candidate=lambda: candidate,
            keep=lambda candidate_id: actions.append(("keep", candidate_id)),
            discard=lambda candidate_id: actions.append(("discard", candidate_id)),
            edit=lambda candidate_id: actions.append(("edit", candidate_id)),
            previous=lambda candidate_id: actions.append(("previous", candidate_id)),
            next=lambda candidate_id: actions.append(("next", candidate_id)),
            enabled=lambda: True,
            editing=lambda: False,
            application=app,
        )
        event = _KeyEvent("D")
        self.assertTrue(controller.eventFilter(None, event))
        self.assertTrue(event.accepted)
        self.assertEqual(actions, [("discard", "candidate-stable")])

        candidate = None
        self.assertFalse(controller.eventFilter(None, _KeyEvent("K")))
        outside = PlainWidget()
        app.focus = outside
        candidate = {"id": "candidate-stable"}
        self.assertFalse(controller.eventFilter(None, _KeyEvent("K")))
        controller.dispose()
        app.focus = focus
        self.assertFalse(controller.eventFilter(None, _KeyEvent("K")))
        self.assertEqual(app.removed, [controller])

    def test_controller_ignores_write_combo_but_accepts_safe_review_focus(self):
        review_focus = PlainWidget()
        write_combo = QComboBox(False)
        app = _App(write_combo)
        actions = []
        controller = self.module.ReviewShortcutController(
            _Panel((review_focus,)),
            current_candidate=lambda: {"id": "candidate-stable"},
            keep=lambda candidate_id: actions.append(("keep", candidate_id)),
            discard=lambda candidate_id: actions.append(("discard", candidate_id)),
            edit=lambda candidate_id: actions.append(("edit", candidate_id)),
            previous=lambda candidate_id: actions.append(("previous", candidate_id)),
            next=lambda candidate_id: actions.append(("next", candidate_id)),
            application=app,
        )

        self.assertFalse(controller.eventFilter(None, _KeyEvent("D")))
        self.assertEqual(actions, [])
        app.focus = review_focus
        self.assertTrue(controller.eventFilter(None, _KeyEvent("D")))
        self.assertEqual(actions, [("discard", "candidate-stable")])
        controller.dispose()

        panel_source = (
            Path(__file__).parents[2] / "ankiforge_ai" / "ui" / "card_maker_panel.py"
        ).read_text(encoding="utf-8")
        self.assertIn(
            "ReviewShortcutController(\n            self.cards_group,",
            panel_source,
        )

    def test_keypad_flag_is_allowed_only_on_unmodified_navigation(self):
        focus = PlainWidget()
        app = _App(focus)
        actions = []
        controller = self.module.ReviewShortcutController(
            _Panel((focus,)), current_candidate=lambda: "one",
            keep=actions.append, discard=actions.append, edit=actions.append,
            previous=lambda _: actions.append("previous"), next=lambda _: actions.append("next"),
            application=app,
        )
        self.addCleanup(controller.dispose)
        keypad = self.module.Qt.KeyboardModifier.KeypadModifier
        for key in ("Up", "Down"):
            self.assertTrue(controller.eventFilter(None, _KeyEvent(key, keypad)))
            self.assertFalse(controller.eventFilter(None, _KeyEvent(key, keypad | 1)))
        for key in ("K", "D", "E"):
            self.assertFalse(controller.eventFilter(None, _KeyEvent(key, keypad)))
        self.assertEqual(actions, ["previous", "next"])

    def test_controller_rejects_modified_destructive_shortcuts(self):
        focus = PlainWidget()
        app = _App(focus)
        actions = []
        controller = self.module.ReviewShortcutController(
            _Panel((focus,)),
            current_candidate=lambda: {"id": "candidate-stable"},
            keep=lambda candidate_id: actions.append(("keep", candidate_id)),
            discard=lambda candidate_id: actions.append(("discard", candidate_id)),
            edit=lambda candidate_id: actions.append(("edit", candidate_id)),
            previous=lambda candidate_id: actions.append(("previous", candidate_id)),
            next=lambda candidate_id: actions.append(("next", candidate_id)),
            application=app,
        )
        self.assertFalse(controller.eventFilter(None, _KeyEvent("D", modifiers=1)))
        self.assertEqual(actions, [])
        controller.dispose()


if __name__ == "__main__":
    unittest.main()
