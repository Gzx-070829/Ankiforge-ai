"""Small, plain-text Qt components for the learning workspace."""
from aqt.qt import (
    QComboBox, QFileDialog, QFrame, QHBoxLayout, QLabel, QPushButton, QSizePolicy,
    Qt, QVBoxLayout,
)


def label(text="", role="", *, wrap=True):
    w = QLabel()
    w.setTextFormat(Qt.TextFormat.PlainText)
    w.setText(text)
    w.setWordWrap(wrap)
    if role:
        w.setProperty("af", role)
    if wrap:
        w.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
    return w


def button(text, slot, role=""):
    w = QPushButton(text)
    w.setAutoDefault(False)
    if role:
        w.setProperty("af", role)
    w.clicked.connect(lambda _checked=False: slot())
    return w


def combo(title, options=()):
    w = QComboBox()
    w.setAccessibleName(title)
    w.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
    for key, name in options:
        w.addItem(name, key)
    return w


def row(*widgets):
    line = QHBoxLayout()
    line.setSpacing(9)
    for obj in widgets:
        if obj is None:
            line.addStretch()
        elif isinstance(obj, tuple):
            line.addWidget(*obj)
        else:
            line.addWidget(obj)
    return line


def pane():
    box = QFrame()
    box.setProperty("af", "panel")
    body = QVBoxLayout(box)
    body.setSpacing(12)
    body.setContentsMargins(19, 18, 19, 18)
    return box, body


def choose_file(parent):
    from .ui_locale import ui
    return QFileDialog.getOpenFileName(parent, ui("选择学习材料", "Choose study material"), "",
        ui("学习材料", "Study files") + " (*.txt *.md *.markdown *.docx *.pptx *.pdf *.png *.jpg *.jpeg)")[0]


def short(text, n=65):
    text = " ".join(text.split())
    return text[:n] + "…" if len(text) > n else text
