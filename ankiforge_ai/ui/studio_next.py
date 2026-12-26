"""One native row for revisiting a draft and one for the next instruction."""
from __future__ import annotations

from aqt.qt import QGridLayout, QHBoxLayout, QPainter, QSizePolicy, QVBoxLayout, QWidget
from PyQt6.QtCore import QRectF

from ..agent.home_preview import completed
from .learning_widgets import button, label, row, short
from .reading import frame
from .studio import paint_cover
from .studio_appearance import cover_pixmap
from .ui_locale import ui


class Miniature(QWidget):
    def __init__(self):
        super().__init__()
        self.source = None
        self.setFixedSize(80, 66)

    def paintEvent(self, event):
        if self.source:
            painter = QPainter(self)
            paint_cover(painter, QRectF(self.rect()), self.source, radius=8)
            painter.end()


class Line(QWidget):
    def __init__(self, title, action, thumbnail=False):
        super().__init__()
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        body = QVBoxLayout(self)
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(12)
        self.title = label(title, "folio")
        self.aside = label("", "byline", wrap=False)
        body.addLayout(row((self.title, 1), self.aside))
        body.addWidget(frame("hairline"))
        strip = QHBoxLayout()
        strip.setSpacing(14)
        self.image = Miniature() if thumbnail else None
        if self.image:
            strip.addWidget(self.image)
        words = QVBoxLayout()
        words.setSpacing(4)
        self.lead = label("", "heading")
        self.detail = label("", "noteLine")
        words.addStretch()
        words.addWidget(self.lead)
        words.addWidget(self.detail)
        words.addStretch()
        strip.addLayout(words, 1)
        self.action = button("", action, "lineAction")
        strip.addWidget(self.action)
        body.addLayout(strip)

    def set(self, text, info, action, aside=""):
        self.lead.setText(short(text, 42))
        self.lead.setToolTip(text if len(text) > 42 else "")
        self.detail.setText(short(info, 42))
        self.detail.setVisible(bool(info))
        self.detail.setToolTip(info if len(info) > 42 else "")
        self.action.setText(action)
        self.action.setVisible(bool(action))
        self.aside.setText(aside)
        self.aside.setVisible(bool(aside))


class NextStudy(QWidget):
    def __init__(self, studio):
        super().__init__()
        self.studio = studio
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.old = Line(ui("上次的题", "Last question"), self.reopen, True)
        self.rule = Line(ui("我的问法", "My instructions"), self.configure_rule)
        self.grid = QGridLayout(self)
        self.grid.setContentsMargins(0, 30, 0, 10)
        self.grid.setHorizontalSpacing(39)
        self.grid.setVerticalSpacing(22)
        self._stacked = None
        self._configure = None
        self._edit = self._adjust = None
        self._action = ""
        self.entry = None
        self.arrange(800)
        self.hide()

    def reopen(self):
        if self.entry:
            self.studio.open_entry(self.entry, "trial" if self._revisit else "keep")

    def configure_rule(self):
        if self._configure:
            self._configure()

    def arrange(self, width):
        narrow = width < 712
        source = self.old.image.source
        self.old.image.setVisible(width >= 370 and source is not None and not source.isNull())
        # When the secondary cover button disappears, the same edit
        # window also offers the course's pause/resume action.
        compact = bool(self._adjust and self.studio.hero.other.isHidden())
        self._configure = self._adjust if compact else self._edit
        self.rule.action.setText(ui("调整", "Edit") if compact else self._action)
        layout = narrow, self.rule.isHidden(), self.old.isHidden()
        if self._stacked != layout:
            self._stacked = layout
            self.grid.removeWidget(self.rule)
            self.grid.removeWidget(self.old)
            self.grid.addWidget(self.old, 0, 0)
            self.grid.addWidget(self.rule, 1 if narrow else 0, 0 if narrow else 1)
            self.grid.setColumnStretch(0, int(narrow or not self.old.isHidden()))
            self.grid.setColumnStretch(1, 0 if narrow or self.rule.isHidden() else 1)
            self.grid.setContentsMargins(0, 22 if narrow else 31, 0, 8)

    def display(self, entry, headline, spec, done):
        self.done = done
        self._revisit = done and bool(spec.get("create"))
        self.entry = entry
        self._edit = spec.get("edit")
        self._adjust = spec.get("adjust")
        self._action = spec["edit_label"]
        self.old.title.setText(ui("上次的题", "Last question") if done else ui("正在作答", "In progress"))
        self.old.image.source = cover_pixmap(entry["key"], entry["title"])
        self.old.image.update()
        self.old.set(spec.get("last") or headline or entry["title"] if done else ui("尚未答完", "Not finished"), "",
                     ui("回看原题", "Revisit") if self._revisit else ui("看清单", "List"))
        self.rule.title.setText(ui("我的问法", "My instructions"))
        self.rule.set(spec["rule"], spec.get("note", ""), spec["edit_label"],
                      spec.get("scope", ui("仅下次新题", "Next draft")))
        self.rule.setVisible(not self.studio.lesson or (not done and bool(spec.get("create"))
                             and spec.get("has_instruction", True)))
        if self.studio.lesson and done:
            self.old.title.setText(ui("上次的题", "Last question"))
        self.old.setVisible(done)
        self.setVisible(not (self.old.isHidden() and self.rule.isHidden()))
        self.arrange(self.studio.hero.width())
