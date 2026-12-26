"""Small controls shared by the native reading and project windows."""
from __future__ import annotations

from aqt.qt import (QColor, QFontMetrics, QFrame, QHBoxLayout, QIcon, QPixmap, QRect, QSize, QStyle,
                    QStyledItemDelegate, Qt)

from .learning_theme import colors, dark_mode
from .learning_widgets import button, label

# The supplied learning-workbench reference includes this set of line icons.
_LINES = {
    "left": "M15 5 8 12l7 7", "right": "m9 5 7 7-7 7",
    "flag": "M5 21V4c5-4 9 4 15 0v10c-6 4-10-4-15 0",
    "book": "M3 5Q7 3 12 6q5-3 9-1v14q-4-2-9 1-5-3-9-1ZM12 6v14",
    "check": "m4 12 5 5 11-11", "layers": "M3 9 14 3l11 6-11 6zM3 14l11 6 11-6M3 19l11 6 11-6",
}


def symbol(name, tone="muted", size=18):
    ink = colors(dark_mode())[tone]
    n = 28 if name == "layers" else 24
    data = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{size * 2}" height="{size * 2}" '
            f'viewBox="0 0 {n} {n}" fill="none" stroke="{ink}" stroke-width="1.9" '
            f'stroke-linecap="round" stroke-linejoin="round"><path d="{_LINES[name]}"/></svg>')
    pixmap = QPixmap()
    pixmap.loadFromData(data.encode(), "SVG")
    pixmap.setDevicePixelRatio(2.0)
    return pixmap


def glyph(control, name, tone="muted"):
    control.setIcon(QIcon(symbol(name, tone)))
    control.setIconSize(QSize(18, 18))


def brand():
    mark = label("", wrap=False)
    mark.setPixmap(symbol("layers", "primary-text", 23))
    mark.setFixedSize(34, 34)
    mark.setStyleSheet("background:" + colors(dark_mode())["primary"] + "; border-radius:9px;")
    mark.setAlignment(Qt.AlignmentFlag.AlignCenter)
    return mark


def frame(role):
    box = QFrame()
    box.setProperty("af", role)
    return box


class Modes(QFrame):
    """Only the active task exposes its own actions."""
    def __init__(self, options, choose):
        super().__init__()
        self.setProperty("af", "modes")
        line = QHBoxLayout(self)
        line.setSpacing(2)
        line.setContentsMargins(3, 3, 3, 3)
        self.buttons = {}
        for key, title in options:
            control = button(title, lambda k=key: choose(k), "mode")
            control.setAccessibleName(title)
            control.setCheckable(True)
            self.buttons[key] = control
            line.addWidget(control)

    def select(self, key):
        for name, control in self.buttons.items():
            control.setChecked(name == key)

class Contents(QStyledItemDelegate):
    """Two text lines with independent elision and no hidden HTML widgets."""
    def sizeHint(self, option, index):
        return QSize(118, max(62, option.fontMetrics.height() * 2 + 19))

    def paint(self, painter, option, index):
        painter.save()
        theme = colors(dark_mode())
        state = QStyle.StateFlag
        selected = bool(option.state & state.State_Selected)
        area = option.rect.adjusted(0, 1, 0, -1)
        if selected or option.state & state.State_MouseOver:

            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(theme["soft" if selected else "hover"]))
            painter.drawRoundedRect(area, 8, 8)
        title, _, hint = str(index.data() or "").partition("\n")
        font = option.font
        font.setPixelSize(15)
        font.setBold(True)
        rect = QRect(area.left() + 12, area.center().y() - 22, max(1, area.width()-24), 23)
        align = Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter

        for line, tone in ((title, "accent" if selected else "text"), (hint, "muted")):
            painter.setPen(QColor(theme[tone]))
            painter.setFont(font)
            text = QFontMetrics(font).elidedText(line, Qt.TextElideMode.ElideRight, rect.width())
            painter.drawText(rect, align, text)
            rect.translate(0, 23)
            font.setPixelSize(13)
            font.setBold(False)
        painter.restore()
