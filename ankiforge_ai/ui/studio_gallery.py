"""The workspace's current action and recent course covers. No Anki collection queries."""
from __future__ import annotations

import re

from .ui_locale import ui
from aqt.qt import (
    QFrame, QGridLayout, QHBoxLayout, QLineEdit, QMenu, QPainter, QPushButton,
    QSize, QSizePolicy, Qt, QVBoxLayout, QWidget,
)
from PyQt6.QtCore import QRectF
from PyQt6.QtGui import QColor, QFontMetrics, QPen

from .learning_theme import colors, dark_mode
from .learning_widgets import button, label, row
from .studio import SCENES, art, change, font, icon, options, paint_cover, tool, vector
from .studio_appearance import choose_cover, cover_pixmap

_SCENE = {
    "pine": ("松风", "#222921", "#FFECCC", (.706, .34)),
    "moon": ("月海", "#FFF9E9", "#091B34", (.706, .36)),
    "planet": ("星野", "#41271E", "#FFC8A4", (.742, .40)),
}


def _draw(p, family, color, text, x, y, width, height):
    p.setFont(family)
    p.setPen(QColor(color))
    metrics = QFontMetrics(family)
    short = metrics.elidedText(text, Qt.TextElideMode.ElideRight, max(1, int(width)))
    p.drawText(QRectF(x, y, max(1, width), height),
               Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, short)


class Hero(QWidget):
    def __init__(self, parent, choose):
        super().__init__(parent)
        self.first = True
        self.data = self.sample = None
        self.composing = False
        self.text = ("", "", "")
        self.requirement = ""
        self.other_action = None
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.action = button("", choose, "ink")
        self.action.setParent(self)
        self.action.setCursor(Qt.CursorShape.PointingHandCursor)
        self.other = button("", lambda: self.other_action() if self.other_action else None, "quiet")
        self.other.setParent(self)
        self.other.setCursor(Qt.CursorShape.PointingHandCursor)
        self.other.hide()
        self.menu = tool("more", ui("本课操作", "Course actions"), lambda: None, tone="#FFFFFF")
        self.menu.setParent(self)
        self.menu.hide()
        self.scenes = QFrame(self)
        self.scenes.setObjectName("Scenes")
        self.scenes.setStyleSheet("QFrame#Scenes{background:rgba(16,23,27,148);border:0;border-radius:13px}")
        line = QHBoxLayout(self.scenes)
        line.setSpacing(0)
        line.setContentsMargins(4, 0, 4, 0)
        self.dots = {}
        for key in SCENES:
            dot = button("", lambda k=key: change(self, hero=k))
            dot.setFixedSize(27, 26)
            dot.setCursor(Qt.CursorShape.PointingHandCursor)
            dot.setCheckable(True)
            dot.setStyleSheet("""
              QPushButton {border:1px solid transparent; background:transparent; color:#c8cbd0;
                           padding:0; border-radius:9px; min-height:18px; font:20px "Arial"}
              QPushButton:checked {font-weight:bold; color:#fff}
              QPushButton:hover {background:rgba(255,255,255,30);color:#fff}
              QPushButton:focus {border-color:white}
            """)
            line.addWidget(dot)
            self.dots[key] = dot
        self.configure(True, "", "", "", "")

    def attach_sample(self, starter):
        self.sample = starter
        starter.primary(True)
        starter.setParent(self)
        self.refresh()

    def focus_input(self, active):
        if active != self.composing:
            self.composing = active
            self.position(self.width())
            self.update()

    def configure(self, first, title, topic, label, action, *, requirement="", other="", callback=None):
        self.first = first
        self.text = (title, topic, label)
        self.requirement = requirement
        self.other_action = callback
        self.other.setText(other)
        self.setAccessibleName(" · ".join(t for t in (label, topic, title, requirement) if t))
        self.setToolTip(" ".join(t for t in (title, requirement) if t) if len(title + requirement) > 30 else "")
        self.action.setText(action + "  " if action else "")
        self.action.setVisible(bool(action))
        self.refresh()

    def refresh(self):
        self.scene = key = options()["hero"]
        self.menu.setToolTip(ui("本课操作", "Course actions"))
        self.menu.setAccessibleName(self.menu.toolTip())
        self.menu.setStyleSheet("""
            QPushButton {background:rgba(18,27,29,163);border:1px solid transparent;border-radius:16px;}
            QPushButton:hover, QPushButton:focus {border-color:#fff;background:rgba(18,27,29,220);}
        """)
        icon(self.menu, "more", "#fff", 19)
        for k, dot in self.dots.items():
            title = ui(_SCENE[k][0], {"pine": "Pines", "moon": "Moon", "planet": "Stars"}[k])
            dot.setToolTip(title)
            dot.setAccessibleName(ui("切换到", "Switch to ") + title)
            dot.setChecked(key == k)
            dot.setText("━" if key == k else "•")
        light_ink = key == "moon" or key == "none" and dark_mode()
        bg, fg, hover = ("#FBF7EA", "#182339", "#FFFFFF") if light_ink else (
            "#382218" if key == "planet" else "#242A25", "#FFFEFA", "#454B45")
        self.action.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        icon(self.action, "arrow", fg, 18)
        css = f"""
          QPushButton {{color:{fg};background:{bg};border:2px solid {bg};border-radius:10px;
                        padding:0 16px;min-height:36px;max-height:36px;font-weight:600;font-size:15px}}
          QPushButton:hover {{background:{hover};border-color:{hover}}}
          QPushButton:pressed {{padding-top:1px}}
          QPushButton:focus {{border-color:#C76737}}
        """
        self.action.setStyleSheet(css)
        shade = "rgba(4,22,43,118)" if light_ink else "rgba(255,250,232,155)"
        self.other.setStyleSheet(f"""
          QPushButton {{color:{bg};background:transparent;border:2px solid transparent;border-radius:9px;
                        padding:0 10px;min-height:36px;font-weight:600;font-size:15px}}
          QPushButton:hover,QPushButton:focus {{background:{shade};border-color:{bg}}}
        """)
        if self.sample:
            start = self.sample.action
            start.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
            start.setStyleSheet(css)
            icon(start, "arrow", fg, 18)
        self.position(self.width())
        self.update()

    def position(self, width):
        feature = bool(self.requirement)
        if feature:
            h = (236 if width < 620 else min(284, max(246, round(width * .287))))
            if self.scene == "none":
                h -= 12
        elif self.first and self.composing:
            h = 0 if self.scene == "none" else min(157, max(90, round(width / 5.9)))
        elif self.scene == "none":
            h = 125 if self.first else 161
        elif self.first:
            h = min(276, max(186, int(width * .285)))
        else:
            h = min(222, max(192, round(width / 4.8)))
        compact = width < 620
        size = max(126, self.action.sizeHint().width() + 5)
        other = self.other.sizeHint().width() + 4
        free = width - self.inset(width) - (54 if compact and self.data and not self.first else 16)
        together = size + 10 + other <= free
        if self.other_action and not together:
            h += 48
        self._stacked_actions = bool(self.other_action and not together)
        if (not self.first and self.scene != "none" and not feature and width > 690
                and getattr(self, "has_history", False) and self.parentWidget().height() > 540):
            h = max(h, min(264, round(width*.29)))
        if h != self.height():
            self.setFixedHeight(h)
        x = self.inset(width)
        self.menu.setVisible(bool((compact or feature or getattr(self, "has_history", False)) and self.data and not self.first))
        self.menu.move(width - 50, h - 51)
        if not compact:
            self.menu.move(width - 50, 16)
        self.scenes.setVisible(self.scene != "none" and not self.first and not compact)
        self.scenes.setGeometry(width - 106, h - 43, 89, 26)
        y = h - (68 if compact else 82) if feature else h - (60 if compact or self.scene == "none" else 69)
        self.action.setGeometry(x, y, min(size, max(100, width-x-58)), 40)
        self.other.setVisible(bool(self.other_action))
        if self.other_action and not together:
            self.action.setGeometry(x, y - 46, min(size, free), 40)
            self.other.setGeometry(x, y, min(other, free), 40)
        else:
            self.other.setGeometry(x + size + 10, y, other, 40)
        if self.sample:
            size = max(133, self.sample.action.sizeHint().width() + 6)
            self.sample.setGeometry(x, round(h * .54), size, 42)

    def inset(self, width):
        if self.scene == "none":
            return 0
        return int(min(52, max(18, width * (.04 if self.first else .048))))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.position(event.size().width())

    def paintEvent(self, event):
        title, topic, caption = self.text
        # The grid already identifies this course. A featured question
        # needs the course line only when its tile has been folded away.
        if not self.first and self.data and not getattr(self, "has_history", True) and not self.requirement:
            topic = ""
        key = self.scene
        pal = colors(dark_mode())
        width, h = self.width(), self.height()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if key != "none":
            _, ink, mist, focus = _SCENE[key]
            # Preserve the clear sky beneath the question. The cover's
            # subject stays to the right of the text even at phone width.
            if width / h < 3.2:
                focus = (focus[0] - (.085 if key == "planet" else .10), focus[1])
            paint_cover(p, QRectF(self.rect()), art(key), radius=16, focal=focus, mist=mist)
            detail = ink
        else:
            ink, detail = pal["text"], pal["muted"]
        x = self.inset(width)
        compact = width < 620
        w = width - 2*x if key == "none" else int(width * (.65 if compact else .56)) - x
        size = (29 if compact else 38) if self.first else (25 if compact else 33)
        floor = 20 if compact else 25
        while size > floor and QFontMetrics(font(size, serif=True, bold=True)).horizontalAdvance(title) > w:
            size -= 1
        face = font(size, serif=True, bold=True)
        if self.requirement:
            self._lesson(p, title, topic, x, ink)
        elif self.first:
            if not self.composing:
                _draw(p, face, ink, title, x, h * .54 - size - 30, w, size + 14)
        else:
            top = 4 if key == "none" else 18 if compact else max(22, (h - 145) // 2)
            if not topic:
                top += 8
            _draw(p, font(15 if compact else 16, bold=True), detail, topic, x, top, w, 24)
            y = top + (32 if topic else 13)
            metrics = QFontMetrics(face)
            line = metrics.elidedText(title, Qt.TextElideMode.ElideRight, w)
            if line != title:
                first = line.rstrip("…")
                # Avoid a last line made up of a single character or a stop.
                if metrics.horizontalAdvance(title[len(first):]) < w * .23:
                    first = metrics.elidedText(title, Qt.TextElideMode.ElideRight, round(w * .74)).rstrip("…")
                pos = first.rfind(" ")
                split = pos if pos > len(first) * .65 else max(1, len(first))
                while split > 1 and (title[split:split+1] in "。！？：；、，）】》」”’…,.?!:;)]"
                                     or title[split-1] in "（【《「“‘(["):
                    split -= 1
                # A short expression like (x ∗ h)[−2] reads as a unit. Give
                # it the next line when the available sky cannot fit it.
                for group in re.finditer(r"\([^()\n]{1,18}\)(?:\[[+−-]?\d{1,4}\])?[。，？?]?", title):
                    if 0 < group.start() < split < group.end() and metrics.horizontalAdvance(group[0]) <= w:
                        split = group.start()
                        break
                _draw(p, face, ink, title[:split], x, y, w, size + 8)
                _draw(p, face, ink, title[split:].lstrip(), x, y+size+7, w, size + 8)
            else:
                _draw(p, face, ink, title, x, y, w, size + 12)
        p.end()

    def _lesson(self, painter, title, topic, x, ink):
        width = self.width()
        small = width < 620
        h = self.height()
        boundary = .645 if small and self.scene in ("pine", "planet") else .72 if small else .59
        span = width-2*x if self.scene == "none" else int(width * boundary) - x
        top = max(9, (h - (48 if self._stacked_actions else 0) - (188 if small else 200))//2)
        _draw(painter, font(15, bold=True), ink, topic, x, top, span, 24)
        size = 27 if small else 36
        while size > (21 if small else 25) and QFontMetrics(font(size, serif=True, bold=True)).horizontalAdvance(title) > span:
            size -= 1
        at = top + (30 if small else 32)
        _draw(painter, font(size, serif=True, bold=True), ink, title, x, at, span, size+12)
        sub = font(15 if small else 16)
        metrics = QFontMetrics(sub)
        y = at + (43 if small else 54)
        clause = self.requirement
        if metrics.horizontalAdvance(clause) > span:
            fit = len(metrics.elidedText(clause, Qt.TextElideMode.ElideRight, span).rstrip("…"))
            stop = max(clause.rfind(c, 0, fit) for c in " 。；，、")
            fit = stop+1 if stop >= fit*.55 else fit
            _draw(painter, sub, ink, clause[:fit], x, y, span, 23)
            y += 23
            clause = clause[fit:].lstrip()
        _draw(painter, sub, ink, clause, x, y, span, 23)


class CourseTile(QPushButton):
    def __init__(self, entry, open_item, context, grid):
        super().__init__()
        self.data = entry
        self.grid = grid
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAutoDefault(False)
        self.setAccessibleName(entry["title"] + " · " + entry["hint"])
        self.setToolTip(entry["detail"] if len(entry["title"]) > 11 or len(entry["hint"]) > 22 else "")
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.clicked.connect(lambda *_: open_item(entry))
        self.menu = tool("more", ui("任务与封面 · ", "Task and cover · ") + entry["title"], lambda: context(self))
        self.menu.setParent(self)
        self.menu.setStyleSheet("""
            QPushButton {background:transparent; padding:0; min-height:34px; border:1px solid transparent;}
            QPushButton:hover, QPushButton:focus {border-color:""" + colors(dark_mode())["accent"] + """}
        """)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(lambda *_: context(self))

    def sizeHint(self):
        return QSize(220, 234 if self.grid else 87)

    def image_height(self):
        return max(103, min(258, int(self.width() / 1.50)))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        h = self.image_height() if self.grid else 0
        self.menu.move(self.width()-36, h+5 if self.grid else 23)
        self.setFixedHeight(h+68 if self.grid else 85)

    def paintEvent(self, event):
        entry = self.data
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        pal = colors(dark_mode())
        active = self.isDown() or self.hasFocus()
        w, h = self.width(), self.height()
        area = QRectF(1, 1, w-2, self.image_height()-2) if self.grid else QRectF(1, 10, 87, 62)
        if not self.grid:
            p.setPen(QColor(pal["border"]))
            p.drawLine(0, h-1, w, h-1)
        pix = cover_pixmap(entry["key"], entry["title"])
        paint_cover(p, area, pix, radius=13 if self.grid else 8)
        if pix.isNull():
            p.setPen(QColor(pal["accent"]))
            p.setFont(font(49 if self.grid else 26, serif=True, bold=True))
            p.drawText(area, Qt.AlignmentFlag.AlignCenter, entry["title"][:1])
        if active:
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor(pal["accent"]), 2))
            p.drawRoundedRect(area, 13, 13)
        x = 2 if self.grid else 106
        y = self.image_height() + 9 if self.grid else 16
        _draw(p, font(18, bold=True), pal["accent" if self.underMouse() or active else "text"],
              entry["title"], x, y, w-x-38, 27)
        hint = entry["hint"].split(" · ")[-1] if self.grid and w < 231 else entry["hint"]
        _draw(p, font(14), pal["muted"], hint, x, y+28, w-x-(6 if self.grid else 38), 23)
        p.end()


class Gallery(QWidget):
    def __init__(self, parent, open_item, context):
        super().__init__(parent)
        self.open_item = open_item
        self.context = context
        self.entries, self.tiles = [], []
        self.signature = None
        self.layout_box = QVBoxLayout(self)
        self.layout_box.setSpacing(12)
        self.layout_box.setContentsMargins(0, 0, 0, 0)
        self.title = label(ui("最近学习", "Recently studied"), "section", wrap=False)
        self.grid_button = tool("home", ui("画廊", "Gallery"), lambda: change(self, grid=True))
        self.list_button = tool("list", ui("列表", "List"), lambda: change(self, grid=False))
        self.search_button = tool("search", ui("查找课程与任务", "Find courses and tasks"), self._search)
        self.search = QLineEdit()
        self.search.setPlaceholderText(ui("查找课程与任务", "Find courses and tasks"))
        self.search.setClearButtonEnabled(True)
        self.search.setAccessibleName(ui("查找课程与任务", "Find courses and tasks"))
        self.search.textChanged.connect(self.arrange)
        self.search.hide()
        for w in (self.grid_button, self.list_button):
            w.setCheckable(True)
        self.layout_box.addLayout(row(self.title, None, self.search_button, self.grid_button, self.list_button))
        self.layout_box.addWidget(self.search)
        self.layout_grid = QGridLayout()
        self.layout_grid.setHorizontalSpacing(21)
        self.layout_grid.setVerticalSpacing(22)
        self.layout_box.addLayout(self.layout_grid)
        self.empty = label(ui("没有匹配的课程或任务", "No matching courses or tasks"), "muted")
        self.layout_box.addWidget(self.empty)

    def refresh_language(self):
        hint = ui("查找课程与任务", "Find courses and tasks")
        self.search.setPlaceholderText(hint)
        self.search.setAccessibleName(hint)
        self.empty.setText(ui("没有匹配的课程或任务", "No matching courses or tasks"))
        for control, title in ((self.grid_button, ui("画廊", "Gallery")),
                               (self.list_button, ui("列表", "List")), (self.search_button, hint)):
            control.setToolTip(title)
            control.setAccessibleName(title)

    def _search(self):
        if self.search.isHidden():
            self.search.show()
            self.search.setFocus()
        else:
            self.search.clear()
            self.search.hide()

    def display(self, entries):
        self.entries = entries
        self.search_button.setVisible(len(entries) > 5 or bool(self.search.text()))
        self.arrange()

    def resizeEvent(self, event):
        self.arrange()
        super().resizeEvent(event)

    def arrange(self, *_):
        narrow = self.width() < 380
        self.grid_button.setVisible(not narrow)
        self.list_button.setVisible(not narrow)
        grid = options()["grid"] and not narrow
        self.grid_button.setChecked(grid)
        self.list_button.setChecked(not grid)
        query = self.search.text().casefold().strip()
        show = [entry for entry in self.entries if not query or query in entry["detail"].casefold()]
        columns = 3 if self.width() >= 746 else 2 if not narrow else 1
        columns = min(columns, max(1, len(show))) if self.width() < 506 else columns
        if not grid:
            columns = 1
        self.empty.setVisible(not show)
        signature = (grid, columns, show)
        if signature == self.signature:
            for tile in self.tiles:
                tile.update()
            return
        self.signature = signature
        while self.layout_grid.count():
            child = self.layout_grid.takeAt(0).widget()
            child.hide()
            child.deleteLater()
        self.tiles.clear()
        for n in range(3):
            self.layout_grid.setColumnStretch(n, int(n < columns))
        self.layout_grid.setVerticalSpacing(20 if grid else 0)
        available = max(160, int((self.width() - (columns - 1)*21) / columns))
        for i, entry in enumerate(show):
            tile = CourseTile(entry, self.open_item, self.context, grid)
            tile.setFixedHeight(min(258, int(available / 1.5))+68 if grid else 85)
            self.layout_grid.addWidget(tile, i // columns, i % columns)
            self.tiles.append(tile)

    def menu_for_cover(self, tile, menu):
        sub = menu.addMenu(ui("更换这门课的封面", "Change course cover"))
        from .studio_appearance import COVERS
        for name, title in zip((*COVERS, "plain", "custom", "default"),
                               (ui("脑电版画", "EEG print"), ui("橙色波形", "Orange waveform"), ui("纸飞机", "Paper plane"),
                                ui("星野", "Orbit"), ui("文字", "Text"), ui("选择本机图片…", "Choose a local image…"),
                                ui("恢复默认", "Restore default"))):
            action = sub.addAction(title)
            if name in COVERS:
                from aqt.qt import QIcon
                action.setIcon(QIcon(art(name)))
            action.triggered.connect(lambda _, n=name: choose_cover(self, tile.data["key"], n))
