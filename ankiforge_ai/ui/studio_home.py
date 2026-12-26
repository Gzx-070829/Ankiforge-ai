"""A workbench over the existing local plans, editor cursor and review receipts."""
from __future__ import annotations

from aqt.qt import (
    QCheckBox, QDialog, QFrame, QHBoxLayout, QLineEdit, QListWidget,
    QMenu, QPlainTextEdit, QScrollArea, QSizePolicy, QSpinBox, QTimer, Qt, QVBoxLayout,
    QWidget, sip,
)
from PyQt6.QtCore import QEvent
from PyQt6.QtWidgets import QGridLayout, QLayout

from .ui_locale import language_menu, ui
from .learning_widgets import button, combo, label, row, short
from .practice_mode import purposes
from .reading import frame
from .studio import icon, navigate_host, tool, vector, watch
from .studio_gallery import Gallery, Hero
from .studio_next import NextStudy, completed
from ..agent.home_preview import can_continue
from .learning_theme import colors, dark_mode, qt_style

_USER = Qt.ItemDataRole.UserRole


class Goal(QPlainTextEdit):
    """Grow with the question. Send genuine source pastes to the material area."""
    def __init__(self, studio):
        super().__init__()
        self.studio = studio
        self._composing = False
        self._base = 36
        self.setAccessibleName("学习目标 / Goal")
        self.setProperty("af", "command")
        self.setTabChangesFocus(True)
        self.setAcceptDrops(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.textChanged.connect(self.fit)
        self.fit()

    def text(self):
        return self.toPlainText()

    def setText(self, text):
        if self.text() != text:
            self.setPlainText(text)

    def fit(self, minimum=None):
        if minimum is not None:
            self._base = minimum
        doc = self.document()
        # QPlainTextDocumentLayout measures its height in wrapped lines.
        lines = max(1, min(6, int(doc.documentLayout().documentSize().height())))
        height = max(self._base, self.fontMetrics().lineSpacing() * lines + 13)
        if height != self.maximumHeight():
            self.setFixedHeight(height)
            self.ensureCursorVisible()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if event.oldSize().width() != event.size().width():
            self.fit()

    def inputMethodEvent(self, event):
        self._composing = bool(event.preeditString())
        super().inputMethodEvent(event)

    def keyPressEvent(self, event):
        if (event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter)
                and event.modifiers() == Qt.KeyboardModifier.ControlModifier):
            if not self._composing and not event.isAutoRepeat():
                self.studio.start()
            event.accept()
            return
        super().keyPressEvent(event)

    def canInsertFromMimeData(self, data):
        return data.hasUrls() or super().canInsertFromMimeData(data)

    def insertFromMimeData(self, data):
        text = data.text()
        remaining = len(self.text()) - len(self.textCursor().selectedText())
        paragraph = not remaining and text.strip() and not (
            self.studio._expanded or self.studio._show_text or self.studio.page._path
            or self.studio.page.source.toPlainText())
        if data.hasUrls() or paragraph or "\n" in text or len(text) + remaining > 300:
            self.studio.paste(data)
        else:
            super().insertFromMimeData(data)

    def dropEvent(self, event):
        self.studio.paste(event.mimeData())
        event.acceptProposedAction()


class Starter(QWidget):
    """A single keyboard stop, with no second arrow button or tile."""
    def __init__(self, name, title, action):
        super().__init__()
        box = QHBoxLayout(self)
        box.setContentsMargins(0, 0, 0, 0)
        self.action = button(title, action, "quiet")
        self.action.setCursor(Qt.CursorShape.PointingHandCursor)
        self.icon = name
        box.addWidget(self.action)
        watch(self, self.refresh)
        self.refresh()

    def primary(self, active):
        role = "ink" if active else "quiet"
        if role != self.action.property("af"):
            self.action.setProperty("af", role)
            self.action.style().unpolish(self.action)
            self.action.style().polish(self.action)
            self.action.updateGeometry()
            self.refresh()

    def refresh(self, *_):
        icon(self.action, self.icon, "ink-text" if self.action.property("af") == "ink"
             else "good" if self.icon == "trial" else "accent", 19)


class StudioHome(QScrollArea):
    def __init__(self, page):
        from .learning_page import MaterialText, _METHODS
        super().__init__(page.home)
        self.page = p = page
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setObjectName("StudioHome")
        self.setAcceptDrops(True)
        self.first = True
        self._pending = []
        self._history = False
        self._target = None
        self._mode = None
        self._records = []
        self._expanded = False
        self._show_text = False
        self._topic = ""
        self._layout_mode = None
        self._recent = None
        self._tiles = []

        # The form stays mounted across first use, returning, theme and gallery updates.
        shell = QWidget()
        shell.setProperty("af", "surface")
        self.setWidget(shell)
        self.column = QVBoxLayout(shell)
        self.column.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.column.setSpacing(0)
        self.column.setSizeConstraint(QLayout.SizeConstraint.SetMinAndMaxSize)
        self.mobile = QWidget()
        line = QHBoxLayout(self.mobile)
        line.setContentsMargins(0, 0, 0, 12)
        self.menu = tool("menu", "导航", lambda: p.rail.popup(self.menu))
        line.addWidget(self.menu)
        self.sign = label("", wrap=False)
        self.sign.setFixedSize(25, 25)
        line.addWidget(self.sign)
        line.addWidget(label("AnkiForge", "wordmark", wrap=False))
        line.addStretch()
        self.cover = tool("appearance", "", lambda: self.navigate("appearance"))
        self.settings = tool("settings", "", p._connection)
        line.addWidget(self.cover)
        line.addWidget(self.settings)
        self.column.addWidget(self.mobile)
        self.hero = Hero(shell, self._continue)
        self.lesson = getattr(p.owner, "local_practice", None)
        self.next_study = NextStudy(self)
        self._go_next = None
        self.first_title = label("今天想学会什么？", "section")
        self._parked = False
        self.compose = QFrame()
        self.compose.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        self.compose.setProperty("af", "composer")
        self.layout_form = QVBoxLayout(self.compose)
        self.layout_form.setSpacing(8)

        self.park_bar = QWidget()
        self.park_line = QHBoxLayout(self.park_bar)
        self.park_line.setContentsMargins(0, 0, 0, 0)
        self.park_line.setSpacing(5)
        self.resume_text = button("", self.unpark, "quiet")
        self.park_chat = button("", self.handoff, "quiet")
        self.new_input = button("", self._fresh, "lineAction")
        self.park_line.addWidget(self.resume_text)
        self.park_line.addStretch(1)
        self.park_line.addWidget(self.park_chat)
        self.park_line.addWidget(self.new_input)
        self.park_bar.hide()
        self.layout_form.addWidget(self.park_bar)
        p.goal = Goal(self)
        self.plus = tool("plus", "添加材料或继续对话", self.menu_add, tone="text")
        self.send = tool("up", "开始制卡", self.start, size=36, tone="ink-text", role="ink")
        self.insert = QWidget()
        top = QHBoxLayout(self.insert)
        top.setSpacing(6)
        top.setContentsMargins(0, 0, 0, 0)
        top.addWidget(self.plus)
        top.addWidget(p.goal, 1)
        top.addWidget(self.send)
        self.layout_form.addWidget(self.insert)
        p.add_file = button("  添加材料", self.menu_add, "quiet")
        p.clear = button("清空", p._clear, "quiet")
        p.source = MaterialText(p)
        p.source.setAccessibleName("学习材料 / Material")
        p.source.setProperty("af", "material")
        p.source.setMinimumHeight(108)
        p.source.setMaximumHeight(218)
        p.source.setTabChangesFocus(True)
        p.source.hide()
        p.file_label = label("", "heading")
        p.file_box = frame("file")
        file_body = QVBoxLayout(p.file_box)
        file_body.setContentsMargins(17, 14, 17, 14)
        file_body.setSpacing(6)
        p.file_type = label("", "positive", wrap=False)
        p.file_next = label("", "muted")
        p.file_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        p.remove_file = button("移除", lambda: p.set_file(""), "quiet")
        p.reference = QCheckBox("仅引用原文件")
        file_body.addLayout(row(p.file_type, (p.file_label, 1), p.remove_file))
        file_body.addWidget(p.reference)
        p.format = label("", "muted")
        file_body.addWidget(p.format)
        for w in (p.file_box, p.file_next):
            w.hide()
        p.file_next.setParent(p.file_box)
        self.layout_form.addWidget(p.source)
        self.layout_form.addWidget(p.file_box)

        self.options = QWidget()
        self.tweaks = QVBoxLayout(self.options)
        self.tweaks.setContentsMargins(0, 0, 0, 0)
        self.tweaks.setSpacing(10)
        p.purpose = purposes()
        p.course = combo("课程档案 / Course")
        p.budget = QSpinBox()
        p.budget.setRange(1, 60)
        p.budget.setValue(8)
        p.budget.setAccessibleName("实际卡数上限 / Card limit")
        p.budget.setMinimumWidth(78)
        self.limit = label("最多", "muted", wrap=False)
        self.picks = QGridLayout()
        self.picks.setSpacing(9)
        self.tweaks.addLayout(self.picks)
        p.options_toggle = button("更多选项", p._more, "quiet")
        p.options_toggle.setCheckable(True)
        p.extra = QWidget()
        p.title = p._name(QLineEdit(), "任务名称 · 可选", "Task title (optional)", True)
        p.title.setAccessibleName("任务名称 / Task title")
        p.title.setMaxLength(100)
        p.method = combo("制卡方法 / Method", [(key, zh) for key, zh, _ in _METHODS])
        self.preferences = button("本次要求", p.preferences, "ghost")
        self.extras = QGridLayout(p.extra)
        self.extras.setContentsMargins(0, 0, 0, 0)
        self.extras.setSpacing(9)
        p.extra.hide()
        self.tweaks.addWidget(p.extra)
        self.layout_form.addWidget(self.options)
        self.options.hide()
        self.footer = QWidget()
        bottom = self.footer_layout = QGridLayout(self.footer)
        bottom.setContentsMargins(0, 0, 0, 0)
        bottom.setSpacing(6)
        self.adjust = button("制卡选项", self.toggle_options, "quiet")
        self.adjust.setCheckable(True)
        p.save_state = label("", "muted")
        p.save_state.hide()
        p.save_state.setParent(self.footer)
        p.create = button("开始制卡", self.start, "ink")
        p.create.setLayoutDirection(Qt.LayoutDirection.RightToLeft)
        from .write_one import start as write_one
        self.write = button("自己写一张", lambda: write_one(p), "lineAction")
        self.layout_form.addWidget(self.footer)

        self.starters = QWidget()
        self.starts = QHBoxLayout(self.starters)
        self.starts.setContentsMargins(0, 0, 0, 0)
        self.starts.setSpacing(12)
        self.bridge = Starter("new", "接续已有对话", self.handoff)
        self.sample = Starter("trial", "离线示例", self.example)
        self.hero.attach_sample(self.sample)
        self.hero.menu.clicked.connect(lambda: self.context(self.hero))
        self.starts.addWidget(self.first_title, 1)
        self.starts.addWidget(self.bridge)
        self.pending = QWidget()
        self.variation_box = QVBoxLayout(self.pending)
        self.variation_box.setContentsMargins(0, 16, 0, 0)
        self.variation_box.setSpacing(8)
        self.pending.hide()
        self.gallery = Gallery(shell, self.open_entry, self.context)
        self.gallery.hide()
        self.gallery_box = QWidget()
        gallery_layout = QVBoxLayout(self.gallery_box)
        gallery_layout.setContentsMargins(0, 24, 0, 0)
        gallery_layout.addWidget(self.gallery)
        self.gallery_box.hide()

        # The task index also powers keyboard selection and older project links.
        p.recent = QListWidget(p.home)
        p.recent.hide()
        p.recent.currentRowChanged.connect(p._resume_title)
        p.open_recent = button("", p._open_recent)
        p.continue_trial = button("", p._continue_trial, "ink")
        p.connection_title = label()
        p.status = label()
        p.enable = button("", p._connection)
        for w in (p.open_recent, p.continue_trial, p.connection_title, p.status, p.enable):
            w.setParent(p.home)
            w.hide()
        p.source.textChanged.connect(self.changed)
        p.goal.textChanged.connect(p._changed)
        p.goal.textChanged.connect(self._actions)
        p.title.textChanged.connect(p._changed)
        p.budget.valueChanged.connect(p._changed)
        p.budget.valueChanged.connect(self._actions)
        p.method.currentIndexChanged.connect(p._changed)
        p.purpose.currentIndexChanged.connect(p._changed)
        p.course.activated.connect(p._pick_course)
        p.reference.toggled.connect(p._format)
        p.reference.toggled.connect(p._changed)
        self._arrange_first(True)
        self.adjust_layout()
        self.theme(dark_mode())

    def _arrange_first(self, first):
        if self._mode == first:
            return
        self.first = first
        self._mode = first
        while self.column.count() > 1:
            self.column.takeAt(1)
        local = getattr(self.page.owner, "fixed_lesson", None) is not None
        self.first_title.setVisible(first and not local)
        self.starters.setVisible(first and not local)
        if local:
            self.compose.hide()
        if first:
            self.column.addWidget(self.starters)
            self.column.addSpacing(14)
            self.column.addWidget(self.compose)
            self.column.addSpacing(24)
            self.column.addWidget(self.hero)
            self.column.addWidget(self.pending)
        else:
            self.first_title.hide()
            self.column.addWidget(self.hero)
            self.column.addWidget(self.next_study)
            self.column.addWidget(self.pending)
            self.column.addSpacing(18)
            self.column.addWidget(self.compose)
        self.column.addWidget(self.gallery_box)
        self._layout_mode = None
        self.refresh_form()

    def theme(self, dark):
        self.sign.setPixmap(vector("brand", colors(dark)["text"], 25))
        self.refresh_form()
        icon(self.page.add_file, "plus", "muted", 17)
        icon(self.page.create, "arrow", "ink-text", 17)
        self.hero.refresh()
        self.gallery.arrange()
        self.viewport().update()

    def refresh_form(self):
        p = self.page
        has_file = bool(p._path)
        active = has_file or self._show_text or self._expanded or bool(p.source.toPlainText())
        show_words = self._layout_mode is not None and not self._layout_mode[0] and not self.first
        self.plus.hide()
        self.plus.setFixedWidth(103 if show_words else 36)
        self.plus.setText(p.tr2("  添加材料", "  Material") if show_words else "")
        self.send.setFixedWidth(108 if show_words else 36)
        self.send.setText(p.tr2("  开始制卡", "  Start") if show_words else "")
        self.footer.setVisible(not self._parked)
        self.write.setText(p.tr2("自己写一张", "Write a card"))
        self.write.setVisible(not has_file)
        self._actions()
        self.park_bar.setVisible(self._parked)
        self.resume_text.setText(p.tr2("继续编辑材料", "Resume editing"))
        self.park_chat.setText(p.tr2("接续对话", "Use a chat"))
        self.new_input.setText(p.tr2("新材料", "New material"))
        self.park_chat.setVisible(self.width() > 615)
        p.source.setVisible(bool(not self._parked and not has_file and (self._show_text or p.source.toPlainText())))
        p.source.setMaximumHeight(196 if p.source.document().characterCount()>130 else 115)
        p.file_box.setVisible(has_file and not self._parked)
        self.insert.setVisible(not self._parked and (not active or has_file or self._expanded or bool(p.goal.text())))
        p.add_file.show()
        self.options.setVisible(self._expanded and not self._parked)
        self.adjust.setChecked(self._expanded)
        p.clear.setVisible(active and not has_file)
        pages = has_file and p._path.lower().endswith((".pdf", ".pptx"))
        if pages:
            p.create.setText(p.tr2("选择页码", "Choose pages"))
        if self.first:
            self.layout_form.setContentsMargins(13, 13, 15, 13)
            self.layout_form.setSpacing(14 if not active else 8)
        else:
            self.layout_form.setContentsMargins(9, 8, 10, 9)
            self.layout_form.setSpacing(9)
        p.goal.fit(76 if self.first and not active else 45)
        inherited = getattr(p.goal, "inherited", "")
        hint = p.tr2(
            "粘贴一段材料，或写下刚才没想通的问题" if self.first and self.width() > 540 else
            "贴入材料，或说说想学什么" if not self.first else "贴入材料，或写下一个问题",
            "Paste notes or write a question")
        if has_file or self._show_text or p.source.toPlainText():
            hint = p.tr2("想练哪一步？（可选）", "What should we focus on? (optional)")
        if inherited and active:
            hint = p.tr2("本课目标 · ", "Course goal · ") + " ".join(inherited.split())
            hint = p.goal.fontMetrics().elidedText(hint, Qt.TextElideMode.ElideRight,
                                                   max(170, self.width() - 174))
        p.goal.setPlaceholderText(hint)
        self.first_title.setText(p.tr2("今天想学什么？", "What are you learning?"))
        p.source.setPlaceholderText(p.tr2("粘贴材料，或拖入文件…", "Paste material or drop a file…"))
        self.adjust.setText(p.tr2("收起", "Collapse") if self._expanded else p.tr2("选项", "Options"))
        self.bridge.action.setText(p.tr2("  从对话接着做", "  From a chat"))
        self.sample.action.setAccessibleName(p.tr2("开始试答，离线示例", "Try an offline example"))
        self.sample.action.setToolTip(p.tr2("离线示例，不写入、不评分", "Offline examples. No notes or ratings."))
        self.sample.action.setText(p.tr2("试一道例题  ", "Try an example  "))
        p.add_file.setText(p.tr2("  添加材料", "  Add material"))
        p.clear.setText(p.tr2("清空", "Clear"))
        p.remove_file.setText(p.tr2("移除", "Remove"))
        p.reference.setText(p.tr2("仅引用原文件", "Reference file only"))
        self.limit.setText(p.tr2("最多", "Limit"))
        p.options_toggle.setText(p.tr2("更多选项", "More options"))
        self.preferences.setText(p.tr2("本次要求", "Task preferences"))
        for control, zh, en in (
            (self.menu, "导航", "Navigation"), (self.cover, "更换封面", "Appearance"),
            (self.settings, "连接与设置", "Connection and settings"),
            (self.plus, "添加材料或继续对话", "Add material or continue a chat"),
            (self.send, "开始制卡", "Start"), (self.bridge.action, "接续已有对话", "From a chat"),
        ):
            control.setAccessibleName(p.tr2(zh, en))
            control.setToolTip(p.tr2(zh, en))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "page") and hasattr(self, "adjust"):
            self.adjust_layout()

    def adjust_layout(self):
        width = self.viewport().width()
        mobile = self.page.rail.isHidden()
        self.mobile.setVisible(mobile)
        margin = max(17, (width-1150)//2, min(44, int(width*.045)))
        if self.first and width > 820:
            margin = max(margin, (width - 930)//2)
        top = 12 if mobile else 26
        if self.first and not mobile:
            top = max(22, min(56, int(self.height()*.065)))
        self.column.setContentsMargins(margin, top, margin, 32)
        available = max(280, width-2*margin)
        self.hero.position(available)
        self.next_study.arrange(available)
        narrow = available < 620
        stamp = narrow, mobile, self.first
        if self._layout_mode != stamp:
            self._layout_mode = stamp
            p = self.page
            for grid in (self.picks, self.extras, self.footer_layout):
                while grid.count():
                    grid.takeAt(0)
            footer = self.footer_layout
            for i, control in enumerate((p.add_file, self.adjust, p.clear)):
                footer.addWidget(control, 0, i)
            footer.setColumnStretch(3, 1)
            footer.addWidget(self.write, 1 if narrow else 0, 0 if narrow else 4,
                             1, 2 if narrow else 1, Qt.AlignmentFlag.AlignLeft)
            footer.addWidget(p.create, 1 if narrow else 0, 2 if narrow else 5,
                             1, 2 if narrow else 1, Qt.AlignmentFlag.AlignRight)
            self.starts.setSpacing(6 if narrow else 12)
            if narrow:
                self.picks.addWidget(p.course, 0, 0, 1, 2)
                self.picks.addWidget(p.purpose, 0, 2)
                self.picks.addWidget(self.limit, 1, 0)
                self.picks.addWidget(p.budget, 1, 1)
                self.picks.addWidget(p.options_toggle, 1, 2)
                self.extras.addWidget(p.title, 0, 0, 1, 2)
                self.extras.addWidget(p.method, 1, 0)
                self.extras.addWidget(self.preferences, 1, 1)
            else:
                for i, w in enumerate((p.course, p.purpose, self.limit, p.budget, p.options_toggle)):
                    self.picks.addWidget(w, 0, i)
                for i, w in enumerate((p.title, p.method, self.preferences)):
                    self.extras.addWidget(w, 0, i)
            self.refresh_form()
            self._show_tiles()

    def _show_tiles(self):
        current = self._target
        grouped = current and (self.lesson or len(self._tiles) == 1 or current["resume"].get("position")
                               or current["resume"].get("state") == "done"
                               or (self._layout_mode and self._layout_mode[0]))
        tiles = [t for t in self._tiles if not grouped or t["key"] != current["key"]]
        recent = (ui("练习课程", "Practice courses") if getattr(self.page.owner, "fixed_lesson", None)
                  else ui("最近学习", "Recently studied"))
        self.gallery.title.setText(ui("其他课程", "Other courses") if grouped else recent)
        self.hero.has_history = bool(grouped)
        self.hero.position(self.hero.width())
        self.gallery_box.setVisible(bool(tiles))
        self.gallery.setVisible(bool(tiles))
        self.gallery.display(tiles)

    def _single(self):
        p = self.page
        # A one-question start is explicit. Files and a custom plan keep
        # their selected limits, including a restored input buffer.
        return (self.first and not self._expanded and not p._path and
                p.budget.value() == getattr(p, "defaults", {}).get("budget", 8))

    def _actions(self, *_):
        p = self.page
        ready = bool(p._path or p.goal.text().strip() or p.source.toPlainText().strip())
        p.create.setVisible(ready)
        self.send.hide()
        if not p._path or not p._path.lower().endswith((".pdf", ".pptx")):
            p.create.setText(ui("开始制卡", "Start"))
        self.sample.setVisible(self.first and not ready)
        self.hero.focus_input(bool(ready))
        self.hero.setVisible(not self.first or not ready or self.height() > 670)

    def changed(self):
        self.page._changed()
        self._actions()
        if self.page.source.toPlainText() and self.page.source.isHidden():
            self.refresh_form()

    def toggle_options(self):
        self._expanded = not self._expanded
        self.refresh_form()

    def more(self):
        if self.page.options_toggle.isChecked():
            self._expanded = True
        self.refresh_form()

    def park(self):
        p = self.page
        self._parked = bool(p.source.toPlainText().strip() or p.goal.text().strip() or p._path)
        self.refresh_form()

    def _fresh(self):
        # Keep the same clear-input confirmation. If the user cancels, the
        # preserved source must stay collapsed, especially while answering.
        self.page._clear()
        self.park()
        if not self._parked:
            self.unpark()

    def unpark(self):
        self._parked = False
        self.refresh_form()
        (self.page.goal if not self.insert.isHidden() else self.page.source).setFocus()

    def compose_text(self):
        self._parked = False
        self._show_text = True
        if self.page._path:
            self.page.set_file("")
        self.refresh_form()
        self.page.source.setFocus()

    def paste(self, data):
        self._parked = False
        if not data.hasUrls():
            self.compose_text()
        self.page.source.insertFromMimeData(data)
        self.refresh_form()

    def dragEnterEvent(self, event):
        if event.mimeData().hasText() or event.mimeData().hasUrls():
            event.acceptProposedAction()

    def dragMoveEvent(self, event):
        self.dragEnterEvent(event)

    def dropEvent(self, event):
        self.paste(event.mimeData())
        event.acceptProposedAction()

    def menu_add(self):
        from .picture_cut import import_picture
        from .phone_capture import pick_capture
        p = self.page
        menu = QMenu(self)
        menu.addAction(p.tr2("导入文件或选择课件页…", "Import a file…"), p._choose)
        menu.addAction(p.tr2("从原图裁出题图…", "Crop an image before import…"), lambda: import_picture(p))
        menu.addAction(p.tr2("导入手机待办…", "Import a phone note…"), lambda: pick_capture(p, self._recent))
        menu.addAction(p.tr2("粘贴或输入材料", "Add text"), self.compose_text)
        menu.addAction(p.tr2("接续已有对话", "From an existing chat"), self.handoff)
        menu.addSeparator()
        menu.addAction(p.tr2("设置本次课程与卡数", "Course and card limit"), self.tune)
        menu.addAction(p.tr2("手写或内置生成", "Manual or provider"), p._classic)
        menu.addAction(p.tr2("离线示例", "Offline example"), self.example)
        if self._history:
            menu.addAction(p.tr2("临时练习记录…", "Practice history…"), self.open_variations)
        menu.addSeparator()
        menu.addAction(p.tr2("清空本次输入", "Clear input"), p._clear)
        language_menu(menu, p.window())
        anchor = self.plus if self.plus.isVisible() else p.add_file
        menu.exec(anchor.mapToGlobal(anchor.rect().bottomLeft()))
        menu.deleteLater()

    def tune(self):
        self._expanded = True
        self.refresh_form()
        self.page.course.setFocus()

    def example(self):
        from .studio_start import Sample
        window = Sample(self.window())
        window.show()

    def handoff(self):
        from .studio_start import CourseChat, FromChat
        from aqt.qt import sip
        dialog = getattr(self, "_chat", None)
        if dialog is not None and not sip.isdeleted(dialog) and isinstance(dialog, CourseChat):
            # Generic handoffs must not inherit the last confirmed course check.
            dialog.close()
            dialog = None
        if dialog is None or sip.isdeleted(dialog):
            self._chat = dialog = FromChat(self.page)
        dialog.show()
        dialog.raise_()
        dialog.activateWindow()

    def start(self):
        p = self.page
        if not p.loaded or p.busy:
            return
        if not p._path and not p.source.toPlainText().strip() and not p.goal.text().strip():
            self.compose_text()
            return
        p._create(single=self._single())

    def navigate(self, key):
        if key == "home":
            if self.page.project:
                self.page.show_home()
            else:
                self.verticalScrollBar().setValue(0)
                (self.hero.action if self.lesson else self.page.goal if self.insert.isVisible() else self.page.source).setFocus()
        elif key == "methods":
            self.page.preferences()
        elif key in ("trial", "keep"):
            self.open_target(key)
        else:
            navigate_host(key, self.window())

    def open_target(self, key):
        drafts = [e for e in self._records if e["resume"].get("state") == "draft"]
        if drafts:
            self.open_entry(drafts[0], key)
            return
        if key == "keep" and self._records:
            entry = next((e for e in self._records if e["resume"].get("state") == "done"), None)
            if entry:
                self.open_entry(entry)
                return
        if key == "trial":
            if self._pending:
                self.practice(self._pending[0]["id"])
            else:
                self.example()
        else:
            self.page.fail(self.page.tr2("还没有可写入的草稿。先创建任务，或让已有助手提交一张卡。",
                                         "There are no drafts to write yet."))

    def _continue(self):
        if self._go_next:
            if not self.page.busy:
                self._go_next()
        elif self._target:
            self.open_entry(self._target, self._target["mode"])
        else:
            self.verticalScrollBar().setValue(0)
            self.page.goal.setFocus()

    def open_entry(self, entry, mode=None):
        project, ident = entry["pair"]
        resume = entry["resume"]
        if mode == "plan" or project and not resume.get("id"):
            self.page.open_project(ident)
        elif resume.get("state") == "draft":
            self.page.open_task(resume["id"], mode or entry["mode"])
        elif project:
            self.page.open_project(ident)
        else:
            self.page.open_task(ident)

    def context(self, tile):
        entry = tile.data
        menu = QMenu(self)
        if entry["resume"].get("state") == "draft":
            menu.addAction(ui("试学", "Try cards"), lambda: self.open_entry(entry, "trial"))
            menu.addAction(ui("核对与编辑", "Review and edit"), lambda: self.open_entry(entry, "review"))
            menu.addAction(ui("写入清单", "Review list"), lambda: self.open_entry(entry, "keep"))
        if entry["pair"][0]:
            menu.addAction(ui("打开学习计划", "Open plan"), lambda: self.open_entry(entry, "plan"))
        if entry.get("group"):
            sub = menu.addMenu(ui("这门课的其他任务", "Other tasks in this course"))
            for record in entry["group"]:
                sub.addAction(record["detail"].replace("&", "&&"), lambda _, e=record: self.open_entry(e))
        if entry.get("course") and getattr(self.page.owner, "fixed_lesson", None) is None:
            menu.addAction(ui("用这门课制卡", "Create cards for this course"), lambda: self.for_course(entry))
        self.gallery.menu_for_cover(tile, menu)
        menu.exec(tile.menu.mapToGlobal(tile.menu.rect().bottomLeft()))
        menu.deleteLater()

    def for_course(self, entry):
        p = self.page
        index = p.course.findData(entry["course"])
        if index >= 0:
            p.course.setCurrentIndex(index)
            p._pick_course()
            self._expanded = True
            self.refresh_form()
            self.verticalScrollBar().setValue(0)
            p.goal.setFocus()

    def open_variations(self):
        from .variation import show_history
        show_history(self.page.owner, self.window())

    def practice(self, ident):
        from .variation import resume_variation
        resume_variation(self.page.owner, self.window(), ident)

    def variations(self, items):
        self._history = bool(items)
        self._pending = [item for item in items if item["state"] not in ("done", "cancelled")]
        while self.variation_box.count():
            widget = self.variation_box.takeAt(0).widget()
            widget.hide()
            widget.deleteLater()
        self.pending.setVisible(bool(self._pending))
        if not self._pending:
            return
        current = self._pending[0]
        status = {"shared": ui("助手已取题", "Question retrieved") if current.get("read") else ui("等待助手", "Waiting for assistant"), "ready": ui("可以试答", "Ready to try"), "changed": ui("核对原题", "Check original"),
                  "failed": ui("查看原因", "See details"), "local": ui("接续练习", "Resume practice")}[current["state"]]
        course = current.get("course") or (ui("复习卡", "Review card") if current["origin"] == "review" else ui("试学草稿", "Trial draft"))
        origin = ui("复习时留下的练习", "Practice saved during review") if current["origin"] == "review" else ui("换一道", "Try another")
        bar = frame("practiceBar")
        layout = QHBoxLayout(bar)
        layout.setContentsMargins(11, 6, 11, 6)
        open_item = lambda: self.practice(current["id"])
        layout.addWidget(tool("new", ui("打开临时练习", "Open practice"), open_item, tone="good"))
        title = label(f"{short(course, 20)} · {origin}", "positive")
        layout.addWidget(title, 1)
        layout.addWidget(button(status+"  ›", open_item, "practice"))
        layout.addWidget(tool("more", ui("全部练习与记录", "Practice history"), self.open_variations, tone="good"))
        self.variation_box.addWidget(bar)

    def _entry(self, pair, title, status, course, subject, updated, resume):
        p = self.page
        action = p.tr2("打开计划", "Open plan") if pair[0] else p.tr2("查看任务", "Open task")
        mode = None
        state = resume.get("state")
        total, pos = resume.get("total"), resume.get("position")
        sub = subject if title != subject else ""
        hint = status
        attention = False
        if state == "draft":
            mode = "trial"
            if total and pos:
                status = p.tr2(f"第 {pos} / {total} 题", f"Card {pos} / {total}")
                seen = resume.get("seen")
                hint = status if seen is None else p.tr2(f"{seen} / {total} 已试", f"{seen} / {total} tried")
                action = p.tr2("继续作答", "Resume")
            else:
                # An untouched draft already has a clear start action.
                status = hint = ""
                action = p.tr2("开始试答", "Try cards")
            if resume.get("conflict") or resume.get("changed"):
                edits = resume.get("changed_count")
                action = p.tr2(f"看 {edits} 处改动" if edits and not resume.get("conflict") else "核对改动",
                               "Review changes")
                mode = "review"
                attention = True
                hint = status = p.tr2("手改与新稿待核对" if resume.get("conflict") else
                                      "已改待重看" if edits else "收到新版", "Updated")
            elif total == 0:
                action = p.tr2("查看清单", "Review list")
                mode = "keep"
        elif state in ("uncertain", "writing", "partial"):
            attention = True
            action = p.tr2("核对结果", "Verify")
        elif state == "done" and not pair[0]:
            action = p.tr2("查看回执", "Receipt")
            hint = status = p.tr2("写入记录", "Write history")
        if not pair[0] and not course:
            key = "task." + pair[1]
        else:
            key = course or "plan." + pair[1]
        detail = " · ".join(t for t in (title, sub, status) if t)
        return dict(key=key, title=title, pair=pair, course=course, mode=mode, action=action, resume=resume,
                    subject=sub, hint=" · ".join(t for t in (short(sub, 28), hint) if t),
                    detail=detail, attention=attention, updated=updated,
                    line=" · ".join(t for t in (status, short(sub, 22)) if t))

    def _chat_question(self, target, expected):
        """Recheck the route. Never send, switch decks or enable access here."""
        from .studio_start import CourseChat
        p = self.page

        def checked(data):
            if (data.get("next_study") != expected or not expected.get("course_check")
                    or not self._target or self._target["pair"] != target["pair"]
                    or not can_continue(data["resume"].get(target["pair"], {}))):
                p.updated()
                p.fail(ui("课程或连接有变化。请重新核对。", "The connection or course has changed. Check again."))
                return
            previous = getattr(self, "_chat", None)
            if previous is not None and not sip.isdeleted(previous):
                previous.close()
            self._chat = CourseChat(p, expected, data["resume"][target["pair"]])
            self._chat.show()
            self._chat.raise_()
            self._chat.activateWindow()

        p._run(lambda s: s.workspace(headline=True), checked, ui("核对课程…", "Checking course…"))

    def _next_spec(self, data, target):
        if self.lesson:
            return self.lesson.describe(self, target, data.get("lesson", {}))
        if getattr(self.page.owner, "fixed_lesson", None) or not target or not (
                target["resume"].get("position") or target["resume"].get("state") == "done"):
            return None
        info = data.get("next_study", {})
        if info.get("pair") != target["pair"]:
            return None
        status = info["status"]
        rule = {
            "active": ui("本课问法可用", "Course instructions available"),
            "once": ui("下一批只试一次", "One batch only"),
            "access": ui("本牌组未授权沿用", "Not authorized for this deck"),
            "deck": ui("请先在 Anki 切回本课牌组", "Switch back to the course deck in Anki"),
            "check": ui("本次没有匹配的问法", "No matching rule this time"),
            "skip": ui("下次跳过本课问法", "Skipped for the next batch"),
            "ordinary": ui("按常规方式练习", "Standard practice"),
        }[status]
        usable = bool(info.get("course_check"))
        return dict(rule=rule, note="", scope="", hold="" if usable else rule,
                    edit=self.page.preferences, edit_label=ui("管理", "Manage"),
                    title=ui("再试一种问法", "Try another approach") if status == "once" else
                          ui("再来一题", "Another question"),
                    topic="", requirement=rule if status == "once" else "",
                    action=ui("继续本课", "Continue course"),
                    create=(lambda: self._chat_question(target, info)) if usable else None)

    def browse_result(self, target):
        from aqt import dialogs, mw
        ident = target["resume"]["id"]

        def browse(receipt):
            if receipt.get("state") == "done" and receipt.get("search"):
                browser = dialogs.open("Browser", mw)
                browser.search_for(receipt["search"])
                browser.raise_()
                browser.activateWindow()
            else:
                self.page.owner.present(receipt)

        self.page._run(lambda s: s.request(dict(op="open", session=s.session, id=ident)),
                       browse, ui("正在打开 Anki…", "Opening Anki…"))

    def connection_changed(self):
        if self._recent and not self.lesson and not getattr(self.page.owner, "fixed_lesson", None):
            owner = self.page.owner
            state = (bool(owner.bridge), bool(owner.last_rpc))
            if self._connection_state != state:
                self._connection_state = state
                if self._recent.get("next_study"):
                    self.page.updated()

    def display(self, data):
        p = self.page
        chat = getattr(self, "_chat", None)
        if chat is not None and not sip.isdeleted(chat) and hasattr(chat, "observed"):
            chat.observed(data)
        self._connection_state = (bool(p.owner.bridge), bool(p.owner.last_rpc))
        entering = self._recent is None
        self._recent = data
        courses = {c["id"]:c["name"] for c in data["courses"]}
        plans = {v["id"]: v for v in data["projects"]}
        rows = []
        for i in range(p.recent.count()):
            item = p.recent.item(i)
            pair = item.data(_USER)
            resume = data["resume"].get(pair, {})
            plan = plans.get(pair[1], {}) if pair[0] else {}
            course = plan.get("course") or resume.get("course", "")
            subject, _, status = item.text().partition("\n")
            subject = plan.get("title", subject)
            if plan.get("waiting") and p.owner.material_reads.get((plan["id"], plan.get("version"))) is not None:
                status = p.tr2("已向助手返回计划", "Plan returned to assistant")
            title = courses.get(course) or subject or p.tr2("制卡任务", "Study task")
            rows.append(self._entry(pair, title, status, course, subject,
                                    max(plan.get("updated", 0), resume.get("updated", 0)), resume))
        # Keep a finished card and a queued variation independent of the last active draft.
        drafts = [r for r in rows if r["resume"].get("state") == "draft"]
        target = next((e for e in rows if e["pair"] == data.get("priority_pair")), None)
        if target is None and "priority_pair" not in data:
            target = next((e for e in rows if e["attention"] or e["resume"].get("state") == "draft"), None)
        groups = {}
        for entry in rows:
            groups.setdefault(entry["key"], []).append(entry)
        tiles = []
        for recent in groups.values():
            top = next((e for e in recent if e["resume"].get("state") == "draft"), recent[0])
            tiles.append(dict(top, group=[e for e in recent if e is not top]))
        self._records = rows
        self._target = target
        self._tiles = tiles
        self.hero.data = next((t for t in tiles if target and t["key"] == target["key"]), None)
        self.variations(data.get("variations", []))
        if entering and target:
            self.park()
        if not rows:
            self._parked = False
        self._arrange_first(not rows and not self._pending and not self.lesson)
        self._go_next = None
        self.next_study.hide()
        spec = self._next_spec(data, target)
        if self.first:
            self.hero.configure(True, p.tr2("平均速度怎么算？", "Average speed?"), "", "", "")
        elif target:
            caption = p.tr2("有改动待核对", "Review changes") if target["attention"] else (
                p.tr2("上次学到这里", "Continue") if target["resume"].get("position") else
                p.tr2("接着学", "Up next"))
            opening = data.get("opening", {})
            headline = opening.get("text") if opening.get("pair") == target["pair"] else ""
            if headline and headline != target["title"]:
                position = target["line"].split(" · ")[0]
                context = "  ·  ".join(t for t in (short(target["title"], 20), position) if t)
            else:
                headline, context = target["title"], target["line"]
            if target["resume"].get("total") == 1:
                # Untitled manual tasks use an excerpt of the question as
                # their title. Repeating that excerpt crowds out the prompt.
                topic = target["title"].rstrip("… .")
                same = headline.startswith(topic) or topic.startswith(headline.rstrip("… ."))
                context = "" if same else short(target["title"], 26)
            if target["resume"].get("state") == "done" and not self.lesson:
                start = spec and spec.get("create")
                presence = data.get("receipt_presence")
                title = {
                    "present": ui("已写入 Anki", "Saved in Anki"),
                    "missing": ui("未找到原笔记", "Original not found"),
                    "partial": ui("部分原笔记未找到", "Some originals not found"),
                }.get(presence, ui("上次写入记录", "Write history"))

                def show_receipt():
                    self.page.open_task(target["resume"]["id"])

                actions = [(ui("查看回执", "Receipt"), show_receipt)]
                if presence == "present":
                    actions.insert(0, (ui("在 Anki 查看", "View in Anki"), lambda: self.browse_result(target)))
                if start:
                    actions.insert(0, (spec["action"], start))
                primary, self._go_next = actions[0]
                other, callback = actions[1] if len(actions) > 1 else ("", None)
                self.hero.configure(False, title, short(target["title"], 28), "", primary,
                                    requirement=spec.get("hold", "") if spec else "",
                                    other=other, callback=callback)
            elif spec and (target["mode"] == "trial" or self.lesson and target["resume"].get("state") == "done") and not target["attention"]:
                done = can_continue(target["resume"])
                if self.lesson:
                    spec["last"] = self.lesson.old_title(headline)
                if target["resume"].get("state") == "draft":
                    self.next_study.display(target, headline, spec, done)
                if self.lesson and not spec.get("create"):
                    spec["resume"] = spec.get("hold", "")
                if done and spec.get("create"):
                    self._go_next = spec["create"]
                    self.hero.configure(False, spec["title"], short(spec["topic"] if self.lesson else target["title"], 22), caption, spec["action"],
                                        requirement=spec["requirement"], other=spec.get("other", ""),
                                        callback=spec.get("adjust"))
                else:
                    if done and not self.lesson:
                        headline = ui("已完成试学", "Practice complete")
                        context = short(target["title"], 22)
                    self.hero.configure(False, headline, context, caption,
                                        ui("回看原题", "Revisit") if done else target["action"],
                                        requirement=spec.get("hold", "") if done else spec.get("resume", ""),
                                        other=spec.get("other", ""), callback=spec.get("adjust"))
            elif (not self.lesson and not getattr(p.owner, "fixed_lesson", None)
                  and target["mode"] == "trial" and can_continue(target["resume"]) and not target["attention"]):
                self._go_next = lambda: self.open_entry(target, "keep")
                self.hero.configure(False, headline, context, caption, ui("查看清单", "Review list"),
                                    other=ui("再答一次", "Try again"),
                                    callback=lambda: self.open_entry(target, "trial"))
            else:
                self.hero.configure(False, headline, context, caption, target["action"],
                                    other=spec.get("other", "") if self.lesson and spec else "",
                                    callback=spec.get("adjust") if self.lesson and spec else None)
        else:
            if self.lesson and spec:
                self._go_next = spec.get("create") or spec["edit"]
                self.hero.configure(False, spec["title"], spec["topic"], "", spec["action"],
                                    requirement=spec["requirement"],
                                    other=spec.get("other", "") if spec.get("create") else "",
                                    callback=spec.get("adjust") if spec.get("create") else None)
            else:
                self.hero.configure(False, p.tr2("新的一课", "A new lesson"), "", "", p.tr2("开始制卡", "Start"))
        if entering and self.first:
            (p.goal if not self.insert.isHidden() else p.source).setFocus(Qt.FocusReason.OtherFocusReason)
        if entering and target and (self._parked or not p.goal.text().strip() and not p.source.hasFocus()):
            self.hero.action.setFocus(Qt.FocusReason.OtherFocusReason)
        p.rail.set_count(sum(int(e["resume"].get("total") or 0) for e in drafts))
        self.adjust_layout()
        self._show_tiles()
        self.refresh_form()
