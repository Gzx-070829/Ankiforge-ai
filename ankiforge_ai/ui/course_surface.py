"""Scoped reading and form styles for the local course editor."""
from __future__ import annotations

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QLabel
from .learning_theme import colors, dark_mode, qt_style


def course_style(dark):
    return """
QTabWidget::pane { border:0; border-top:1px solid %(border)s; border-radius:0; background:%(bg)s; }
QTabWidget::tab-bar { left:0; }
QTabBar::tab { font-size:15px; padding:11px 12px; }
QTabBar::tab:selected { font-weight:600; }
QLabel[af="methodText"] { font-size:16px; color:%(text)s; }
QLabel[af="revision"] { font-size:16px; color:%(good)s; }
QLabel[af="scope"] { color:%(muted)s; font-size:14px; }
QPlainTextEdit[af="source"] { border:0; padding:6px 0; font-size:16px; background:transparent; }
QPlainTextEdit[af="source"]:focus { border:1px solid %(field)s; }
QFrame[af="methodSection"] { background:transparent; border:0; border-top:1px solid %(border)s; }
QFrame[af="methodSection"] QCheckBox { font-size:15px; spacing:9px; }
QLabel[af="before"] { color:%(muted)s; padding:4px 0 6px 0; }
QLineEdit, QSpinBox, QComboBox { padding:7px 9px; }
QComboBox[af="selection"] { font-size:16px; font-weight:600; background:%(bar)s; border-color:transparent; }
QComboBox[af="selection"]:focus { border-color:%(accent)s; }
QPushButton[af="quiet"]:disabled { background:transparent; border:0; color:%(dim)s; }
""" % colors(dark)


def prepare(window):
    dark = dark_mode()
    window.setStyleSheet(qt_style(dark) + course_style(dark))


class Picture(QLabel):
    """Pan enlarged local evidence directly, while retaining native scroll bars."""

    def __init__(self, area):
        super().__init__()
        self.area = area
        self.origin = None
        self.setAccessibleName("原图")
        self.setStyleSheet("background:white")

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self.origin = event.globalPosition()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            event.accept()
        else:
            super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self.origin is None:
            return super().mouseMoveEvent(event)
        delta = event.globalPosition() - self.origin
        self.origin = event.globalPosition()
        for bar, distance in ((self.area.horizontalScrollBar(), delta.x()),
                              (self.area.verticalScrollBar(), delta.y())):
            bar.setValue(bar.value() - round(distance))

    def mouseReleaseEvent(self, event):
        self.origin = None
        self.unsetCursor()
        super().mouseReleaseEvent(event)
