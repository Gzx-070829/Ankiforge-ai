"""Scoped desktop navigation and appearance for the workspace, trial and practice."""
from __future__ import annotations

from .ui_locale import ui, current_language
from functools import lru_cache

from aqt import mw
from aqt.qt import (
    QCheckBox, QDialog, QEvent, QFrame, QHBoxLayout, QIcon, QLabel, QMenu, QPainter, QPixmap,
    QPushButton, QSize, QSizePolicy, QTimer, Qt, QVBoxLayout, QWidget, sip,
)
from PyQt6.QtCore import QRectF
from PyQt6.QtGui import QColor, QFont, QPainterPath, QLinearGradient

from .learning_theme import colors, dark_mode, qt_style
from .learning_widgets import button, label, row
from .reading import frame
from .studio_appearance import (
    SCENES, art, art_bytes, change, deck_art, native_options, options, watch,
)

_PATHS = {
    "home": "M3 3h7v7H3z M14 3h7v7h-7z M3 14h7v7H3z M14 14h7v7h-7z",
    "trial": "M2.5 5q4.5-2 9.5.5 5-2.5 9.5-.5v15q-4.5-2.5-9.5.2-5-2.7-9.5-.2z M12 5.5v14.7",
    "keep": "M8 4H6q-2 0-2 2v14q0 2 2 2h12q2 0 2-2V6q0-2-2-2h-2 M8.5 2h7v4h-7z M8 13l3 3 5-6",
    "decks": "M3 10h18v11H3z M5 6h14 M7 2h10",
    "review": "M4 6a9 9 0 1 1-1 9 M4 2v5h5 M12 7v5l4 2",
    "appearance": "M12 2a10 10 0 1 0 0 20c1 0 2-1 1.5-2l-1-2c-1-2 1-4 3-4h3a4 4 0 0 0 4-4C22 6 18 2 12 2Z M6 12h1 M9 7h1 M14 6h1 M18 9h1",
    "sun": "M17 12a5 5 0 1 1-10 0 5 5 0 0 1 10 0 M12 1v2 M12 21v2 M1 12h2 M21 12h2 M4 4l1.5 1.5 M18.5 18.5 20 20 M4 20l1.5-1.5 M18.5 5.5 20 4",
    "moon": "M21 14A9.4 9.4 0 0 1 10 3a9.4 9.4 0 1 0 11 11z",
    "settings": "M4 6h6 M14 6h6 M4 18h3 M11 18h9 M4 12h11 M19 12h1 M14 6a2 2 0 1 0-4 0 2 2 0 0 0 4 0 M19 12a2 2 0 1 0-4 0 2 2 0 0 0 4 0 M11 18a2 2 0 1 0-4 0 2 2 0 0 0 4 0",
    "methods": "M5 3h15v18H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2z M3 17h17 M8 3v14 M12 8h4",
    "menu": "M3 5h18 M3 12h18 M3 19h18",
    "more": "M5 12h.3 M12 12h.3 M19 12h.3",
    "plus": "M3 12h18 M12 3v18",
    "arrow": "M4 12h16 M13 5l7 7-7 7",
    "up": "M12 20V4 M5 11l7-7 7 7",
    "go": "M6 18 18 6 M6 6h12v12",
    "list": "M4 5h1 M9 5h12 M4 12h1 M9 12h12 M4 19h1 M9 19h12",
    "search": "M17 10a7 7 0 1 1-14 0 7 7 0 0 1 14 0 M15 15l6 6",
    "new": "M10 4q0 8-8 9 8 0 8 8 1-8 8-8-7-1-8-9z M19 2v6 M16 5h6",
    "edit": "M15 5l4 4 M4 16l13-13 4 4L8 20l-5 1z",
    "mark": "M5 21V4c5-4 9 4 15 0v10c-6 4-10-4-15 0",
    "close": "M5 5l14 14 M5 19 19 5",
    "left": "M15 5 8 12l7 7",
    "right": "m9 5 7 7-7 7",
    "down": "M5 9l7 7 7-7",
    "upload": "M12 16V3 M6 9l6-6 6 6 M3 14v6h18v-6",
    "check": "M4 12l5 5L20 6",
}
_LABELS = {
    "home": ("工作台", "Home"), "trial": ("试学", "Try cards"), "keep": ("写入清单", "Review list"),
    "decks": ("牌组", "Decks"), "review": ("复习", "Review"), "settings": ("连接与设置", "Connection"),
    "methods": ("课程与方法", "Courses"), "appearance": ("更换封面", "Appearance"),
    "moon": ("深色模式", "Dark mode"), "sun": ("浅色模式", "Light mode"),
}


@lru_cache(maxsize=180)
def vector(name, ink, size=20):
    if name == "brand":
        shape = ('<path fill="' + ("#FFAF76" if dark_mode() else "#C65A2B") +
                 '" d="M1 7 12 1.5 23 7 12 12.5Z"/>'
                 f'<path d="M1.5 11.5 12 17l10.5-5.5 M1.5 16 12 21.5 22.5 16" stroke="{ink}" stroke-width="1.85"/>')
    else:
        weight = 3.6 if name == "more" else 1.72
        shape = f'<path stroke="{ink}" stroke-width="{weight}" d="{_PATHS[name]}"/>'
    xml = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{size*3}" height="{size*3}" '
           f'viewBox="0 0 24 24" fill="none" stroke-linecap="round" stroke-linejoin="round">{shape}</svg>')
    pixmap = QPixmap()
    pixmap.loadFromData(xml.encode(), "SVG")
    pixmap.setDevicePixelRatio(3)
    return pixmap


def icon(target, name, tone="muted", size=19):
    color = colors(dark_mode()).get(tone, tone)
    target.setIcon(QIcon(vector(name, color, size)))
    target.setIconSize(QSize(size, size))


def tool(name, title, action, *, size=36, tone="muted", role="quiet"):
    w = button("", action, role)
    w.setToolTip(title)
    w.setAccessibleName(title)
    w.setFixedSize(size, size)
    w.setCursor(Qt.CursorShape.PointingHandCursor)
    w.setProperty("afIcon", True)
    icon(w, name, tone)
    watch(w, lambda _: icon(w, name, tone))
    return w


def font(size, *, serif=False, bold=False):
    face = QFont()
    face.setFamilies(["Georgia", "Noto Serif SC", "Source Han Serif SC", "Songti SC", "STZhongsong", "SimSun"]
                     if serif else ["Segoe UI", "Microsoft YaHei", "PingFang SC", "Noto Sans CJK SC"])
    face.setPixelSize(size)
    face.setWeight(QFont.Weight.Bold if bold else QFont.Weight.Normal)
    face.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
    return face


def paint_cover(painter, rect, pixmap, *, radius=13, focal=(.5, .5), mist=None):
    """Crop to fill about the art's focal point. Never stretch an illustration."""
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    mask = QPainterPath()
    mask.addRoundedRect(rect, radius, radius)
    painter.setClipPath(mask)
    if pixmap.isNull():
        painter.fillRect(rect, QColor(mist or colors(dark_mode())["side"]))
    else:
        zoom = max(rect.width() / pixmap.width(), rect.height() / pixmap.height())
        w, h = rect.width() / zoom, rect.height() / zoom
        x = (pixmap.width() - w) * focal[0]
        y = (pixmap.height() - h) * focal[1]
        painter.drawPixmap(rect, pixmap, QRectF(x, y, w, h))
    if mist:
        gradient = QLinearGradient(rect.topLeft(), rect.topRight())
        color = QColor(mist)
        color.setAlpha(217 if rect.width() < 620 else 138)
        gradient.setColorAt(0, color)
        warm = mist == "#FFECCC" and rect.width() < 620
        color.setAlpha(211 if warm else 180 if rect.width() < 620 else 115)
        gradient.setColorAt(.38, color)
        if warm:
            color.setAlpha(182)
            gradient.setColorAt(.57, color)
        color.setAlpha(0)
        gradient.setColorAt(.79 if warm else .70 if rect.width() < 620 else .59, color)
        painter.fillRect(rect, gradient)
    painter.restore()


class ArtButton(QPushButton):
    """An image that remains a real focusable button at every display scale."""
    def __init__(self, name, title, fn):
        super().__init__()
        self.name = name
        self.setAccessibleName(title)
        self.setToolTip(title)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAutoDefault(False)
        self.clicked.connect(lambda *_: fn())
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setFixedHeight(84)

    def paintEvent(self, event):
        p = QPainter(self)
        rect = QRectF(self.rect()).adjusted(3, 3, -3, -3)
        paint_cover(p, rect, art(self.name) if self.name != "none" else QPixmap(), radius=10)
        pal = colors(dark_mode())
        if self.name == "none":
            p.setPen(QColor(pal["text"]))
            p.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, self.accessibleName())
        if self.hasFocus() or self.isChecked() or self.underMouse():
            from aqt.qt import QPen
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.setPen(QPen(QColor(pal["accent"]), 2))
            p.drawRoundedRect(rect.adjusted(-2, -2, 2, 2), 12, 12)
        p.end()


class Appearance(QDialog):
    def __init__(self, parent):
        super().__init__(parent)
        self.setWindowTitle(ui("AnkiForge · 外观", "AnkiForge · Appearance"))
        self.setStyleSheet(qt_style(dark_mode()))
        self.resize(650, 454)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(28, 24, 28, 22)
        outer.setSpacing(16)
        outer.addLayout(row(label(ui("封面与外观", "Covers and appearance"), "pageTitle"), None, button(ui("完成", "Done"), self.accept, "ink")))
        self.scenes = {}
        scenes = QHBoxLayout()
        for name, caption in zip((*SCENES, "none"), (ui("松风", "Pines"), ui("月海", "Moon"), ui("星野", "Stars"), ui("无大图", "No cover"))):
            shot = ArtButton(name, caption, lambda n=name: change(self, hero=n))
            shot.setCheckable(True)
            box = QVBoxLayout()
            box.addWidget(shot)
            select = button(caption, lambda n=name: change(self, hero=n), "quiet")
            box.addWidget(select)
            scenes.addLayout(box, 1)
            self.scenes[name] = shot
        outer.addLayout(scenes)
        from .reading import Modes
        self.modes = Modes([("host", ui("跟随 Anki", "Follow Anki")), ("light", ui("浅色", "Light")), ("dark", ui("深色", "Dark"))],
                           lambda mode: change(self, mode=mode))
        outer.addLayout(row(label(ui("明暗", "Theme"), "heading", wrap=False), None, self.modes))
        outer.addWidget(frame("hairline"))
        self.toggles = {}
        for key, name in (("decks", ui("美化 Anki 牌组页", "Style the Anki deck list")), ("review", ui("美化正式复习中的学习卡 3", "Style AnkiForge Study Card 3 in reviews"))):
            box = QCheckBox(name)
            box.clicked.connect(lambda on, k=key: change(self, **{k: on}))
            outer.addWidget(box)
            self.toggles[key] = box
        outer.addStretch()
        self.refresh(dark_mode())
        watch(self, self.refresh)

    def refresh(self, dark):
        self.setStyleSheet(qt_style(dark))
        prefs = options()
        self.modes.select(prefs["mode"])
        for name, shot in self.scenes.items():
            shot.setChecked(name == prefs["hero"])
        for key, toggle in self.toggles.items():
            toggle.setChecked(prefs[key])


def navigate_host(action, parent):
    """Keep scheduling and deck selection entirely in Anki."""
    if action == "appearance":
        dialog = Appearance(parent)
        dialog.exec()
        dialog.deleteLater()
    elif action in ("moon", "sun"):
        change(parent, mode="light" if dark_mode() else "dark")
    elif action in ("decks", "review"):
        if not mw.col or mw.state not in ("deckBrowser", "overview", "review"):
            return
        if action == "decks":
            mw.moveToState("deckBrowser")
        elif mw.state != "review":
            mw.moveToState("review")
        # Anki owns these modeless windows and will stay underneath a visible child.
        # Hide the workspace without discarding a live trial or a text selection.
        from .. import _dialog_instance
        if _dialog_instance and not sip.isdeleted(_dialog_instance):
            _dialog_instance.hide()
        if parent is not mw:
            parent.window().hide()
        mw.showNormal() if mw.isMinimized() else mw.show()
        mw.raise_()
        mw.activateWindow()
    elif action == "settings":
        from .agent_controller import active
        controller = active()
        controller.show_tasks()
        controller.manager.tabs.setCurrentIndex(1)
    elif action in ("home", "methods", "trial", "keep"):
        from .. import _open_from_anki
        window = _open_from_anki()
        if window.pages.currentWidget() is not window.learning:
            window.show_learning()
        page = window.learning
        if action == "home":
            page.show_home()
        elif action == "methods":
            page.preferences()
        else:
            page.studio.open_target(action)


class StudioRail(QFrame):
    """Left navigation. In narrow windows it becomes a keyboard-accessible menu."""
    def __init__(self, parent, navigate, current="home"):
        super().__init__(parent)
        self.setProperty("af", "studioRail")
        self.current, self.navigate = current, navigate
        self.lang = int(current_language() == "en")
        self._methods = True
        self._count = 0
        self._compact = None
        self._caption = None
        self._watch = parent
        self.setFixedWidth(202)
        self.outer = QVBoxLayout(self)
        self.outer.setContentsMargins(15, 20, 15, 20)
        self.outer.setSpacing(6)
        self.brand = button(" AnkiForge", lambda: self.go("home"), "logo")
        self.brand.setAccessibleName("AnkiForge")
        self.brand.setFixedHeight(52)
        self.outer.addWidget(self.brand)
        self.gap = self.outer.addSpacing(19)
        self.controls = {}
        self.sections = []
        for key in ("home", "trial", "keep", "-", "decks", "review", "*",
                    "methods", "appearance", "moon", "/", "settings"):
            if key == "-":
                self.outer.addSpacing(16)
                self.host_label = label("   A N K I", "railCaption", wrap=False)
                self.outer.addWidget(self.host_label)
            elif key == "*":
                self.outer.addStretch()
            elif key == "/":
                self.outer.addWidget(frame("hairline"))
            else:
                w = button("", lambda k=key: self.go(k), "railItem")
                w.setCheckable(True)
                w.setCursor(Qt.CursorShape.PointingHandCursor)
                w.setFixedHeight(42)
                self.outer.addWidget(w)
                self.controls[key] = w
        parent.installEventFilter(self)
        watch(self, self.refresh)
        self.adapt()
        self.refresh(dark_mode())

    def eventFilter(self, obj, event):
        if obj is self._watch and event.type() in (QEvent.Type.Resize, QEvent.Type.Show):
            self.adapt()
        return super().eventFilter(obj, event)

    def adapt(self):
        width = self._watch.width()
        compact = 2 if width < 665 or self._watch.height() < 475 else (1 if width < 1010 else 0)
        small = self._watch.height() < 612
        if self._compact == (compact, small):
            return
        self._compact = compact, small
        self.setFixedWidth(0 if compact == 2 else 74 if compact else 202)
        self.setVisible(compact != 2)
        side = 10 if compact else 15
        pad = 8 if small else 20
        self.outer.setContentsMargins(side, pad, side, pad)
        self.outer.setSpacing(2 if small else 6)
        self.host_label.setVisible(not compact and not small)
        for control in self.controls.values():
            control.setProperty("small", small)
            control.setFixedHeight(36 if small else 42)
        self.refresh(dark_mode())

    def set_language(self, language):
        self.lang = int(language == "en")
        self.refresh(dark_mode())

    def set_methods_visible(self, show):
        self._methods = bool(show)
        self.controls["methods"].setVisible(show)

    def set_count(self, count):
        if self._count == count:
            return
        self._count = count
        self.refresh(dark_mode())

    def set_connection(self, title):
        self._caption = title
        self.controls["settings"].setToolTip(title)

    def select(self, current):
        if self.current == current:
            return
        self.current = current
        self.refresh(dark_mode())

    def go(self, key):
        self.refresh(dark_mode())
        if key in ("moon", "sun"):
            navigate_host(key, self.window())
        else:
            self.navigate(key)

    def refresh(self, dark):
        narrow = bool(self._compact and self._compact[0])
        self.brand.setText("" if narrow else " AnkiForge")
        self.brand.setToolTip("AnkiForge" if narrow else "")
        icon(self.brand, "brand", "text", 30)
        for key, w in self.controls.items():
            glyph = "sun" if key == "moon" and dark else key
            title = _LABELS[glyph][self.lang]
            if self._count and key == "trial":
                title += "   " + str(self._count)
            selected = key == self.current
            w.setText("" if narrow else "  " + title)
            w.setAccessibleName(title)
            tip = self._caption if key == "settings" and self._caption else title
            w.setToolTip(tip if narrow or key == "settings" else "")
            w.setChecked(selected)
            icon(w, glyph, "accent" if selected else "muted", 19)
            w.setProperty("compact", narrow)
            w.style().unpolish(w)
            w.style().polish(w)
        self.brand.setProperty("compact", narrow)
        self.brand.style().unpolish(self.brand)
        self.brand.style().polish(self.brand)

    def popup(self, anchor):
        menu = QMenu(self)
        for key, w in self.controls.items():
            if key == "methods" and not self._methods:
                continue
            if key in ("decks", "methods"):
                menu.addSeparator()
            menu.addAction(w.icon(), w.accessibleName()).triggered.connect(lambda _, k=key: self.go(k))
        menu.exec(anchor.mapToGlobal(anchor.rect().bottomLeft()))
        menu.deleteLater()
