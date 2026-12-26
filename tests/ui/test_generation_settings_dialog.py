import importlib
import sys
import types
import unittest


class _Signal:
    def __init__(self):
        self.callbacks = []

    def connect(self, callback):
        self.callbacks.append(callback)

    def emit(self):
        for callback in tuple(self.callbacks):
            callback()


class _QtNamespace:
    Dialog = 1
    WindowTitleHint = 2
    WindowCloseButtonHint = 4
    WindowMinimizeButtonHint = 8
    WindowMaximizeButtonHint = 16


class _Qt:
    WindowType = _QtNamespace


class _Widget:
    def __init__(self, parent=None):
        self.parent = parent
        self.object_name = ""
        self.properties = {}

    def setObjectName(self, value):
        self.object_name = value

    def setProperty(self, name, value):
        self.properties[name] = value


class _Dialog(_Widget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.modal = False
        self.window_title = ""
        self.window_flags = 0
        self.minimum_width = 0
        self.maximum_width = 0
        self.maximum_height = 0
        self.size = (0, 0)
        self.exec_count = 0
        self.accept_count = 0

    def setModal(self, value):
        self.modal = bool(value)

    def setWindowTitle(self, value):
        self.window_title = value

    def setWindowFlags(self, value):
        self.window_flags = value

    def setMinimumWidth(self, value):
        self.minimum_width = value

    def setMaximumWidth(self, value):
        self.maximum_width = value

    def setMaximumHeight(self, value):
        self.maximum_height = value

    def resize(self, width, height):
        self.size = (width, height)

    def exec(self):
        self.exec_count += 1
        return 1

    def accept(self):
        self.accept_count += 1


class _Frame(_Widget):
    class Shape:
        NoFrame = 0


class _Label(_Widget):
    def __init__(self, text="", parent=None):
        super().__init__(parent)
        self.value = text

    def setText(self, value):
        self.value = value

    def text(self):
        return self.value

    def setWordWrap(self, _value):
        return None


class _Button(_Label):
    def __init__(self, text="", parent=None):
        super().__init__(text, parent)
        self.clicked = _Signal()

    def setMinimumHeight(self, _value):
        return None


class _ScrollArea(_Widget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.widget = None
        self.widget_resizable = False

    def setWidget(self, widget):
        self.widget = widget

    def setWidgetResizable(self, value):
        self.widget_resizable = bool(value)

    def setFrameShape(self, _value):
        return None


class _Layout:
    def __init__(self, _parent=None):
        self.items = []

    def setContentsMargins(self, *_values):
        return None

    def setSpacing(self, _value):
        return None

    def addWidget(self, widget, *_args):
        self.items.append(widget)

    def addLayout(self, layout, *_args):
        self.items.append(layout)

    def addStretch(self):
        self.items.append("stretch")


def _install_qt_stub():
    qt = types.ModuleType("aqt.qt")
    qt.QDialog = _Dialog
    qt.QFrame = _Frame
    qt.QHBoxLayout = _Layout
    qt.QLabel = _Label
    qt.QPushButton = _Button
    qt.QScrollArea = _ScrollArea
    qt.Qt = _Qt
    qt.QVBoxLayout = _Layout
    qt.QWidget = _Widget
    aqt = types.ModuleType("aqt")
    aqt.qt = qt
    sys.modules["aqt"] = aqt
    sys.modules["aqt.qt"] = qt


class GenerationSettingsDialogTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _install_qt_stub()
        sys.modules.pop("ankiforge_ai.ui.generation_settings_dialog", None)
        cls.module = importlib.import_module(
            "ankiforge_ai.ui.generation_settings_dialog"
        )

    def test_dialog_is_compact_modal_and_does_not_offer_maximize(self):
        content = _Widget()
        dialog = self.module.GenerationSettingsDialog(
            content,
            language="zh",
        )

        self.assertTrue(dialog.modal)
        self.assertEqual(dialog.size, (520, 620))
        self.assertEqual(dialog.minimum_width, 460)
        self.assertEqual(dialog.maximum_width, 560)
        self.assertEqual(dialog.maximum_height, 680)
        self.assertFalse(
            dialog.window_flags & _QtNamespace.WindowMaximizeButtonHint
        )
        self.assertFalse(
            dialog.window_flags & _QtNamespace.WindowMinimizeButtonHint
        )
        self.assertIs(dialog.scroll_area.widget, content)
        self.assertTrue(dialog.scroll_area.widget_resizable)

    def test_reopening_reuses_content_and_preserves_session_values(self):
        content = _Widget()
        content.selection = "detailed"
        dialog = self.module.GenerationSettingsDialog(
            content,
            language="en",
        )

        self.assertEqual(dialog.open(), 1)
        content.selection = "core"
        self.assertEqual(dialog.open(), 1)

        self.assertEqual(dialog.exec_count, 2)
        self.assertIs(dialog.scroll_area.widget, content)
        self.assertEqual(content.selection, "core")

    def test_language_copy_updates_without_rebuilding_content(self):
        content = _Widget()
        dialog = self.module.GenerationSettingsDialog(
            content,
            language="zh",
        )

        dialog.set_language("en")

        self.assertEqual(dialog.window_title, "Generation settings")
        self.assertEqual(dialog.title_label.text(), "Generation settings")
        self.assertEqual(dialog.help_label.text(), "Adjust when needed; the defaults suit most material.")
        self.assertEqual(dialog.done_btn.text(), "Done")
        self.assertIs(dialog.scroll_area.widget, content)


if __name__ == "__main__":
    unittest.main()
