"""Local editor for task choices, remembered preferences and inert method files."""
from __future__ import annotations

import json
from pathlib import Path
import secrets

from PyQt6 import sip
from PyQt6.QtCore import QIODevice, QSaveFile, Qt
from PyQt6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QFileDialog, QFormLayout, QFrame, QGridLayout, QHBoxLayout, QLabel,
    QLineEdit, QMessageBox, QPlainTextEdit, QPushButton, QScrollArea, QSpinBox,
    QTabWidget, QVBoxLayout, QWidget,
)

from ..agent.collection import Problem
from ..agent.preferences import LANG_CODES
from ..agent import learning_library as library
from .ui_locale import preference_label, ui
from .course_surface import course_style
from .learning_theme import dark_mode, qt_style

_METHODS = {"concept": "概念辨析", "formula": "数学与工程", "language": "语言", "visual": "图像与图表"}
_CHOICES = {
    "method": _METHODS,
    "level": {"beginner": "初学", "familiar": "已有基础", "advanced": "熟练"},
    "direction": {"recognition": "辨认与理解", "recall": "主动回忆", "application": "应用", "expression": "主动表达"},
    "detail": {"short": "精简", "standard": "适中", "detailed": "详细"},
}
_FIELDS = {"scope": "适合", "instructions": "怎么改", "avoid": "改前", "example": "改后",
           "source": "来源", "check": "怎么核对", "exceptions": "适用边界", "inputs": "需要准备"}
_CURRENT = "@task"


def _label(text, style="muted"):
    field = QLabel()
    field.setProperty("af", style)
    field.setWordWrap(True)
    field.setTextFormat(Qt.TextFormat.PlainText)
    field.setText(text)
    return field


def _button(text, action, style=""):
    btn = QPushButton(text)
    btn.setProperty("af", style)
    btn.setAutoDefault(False)
    btn.clicked.connect(action)
    return btn


def _combo(title):
    combo = QComboBox()
    combo.setAccessibleName(title)
    combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
    return combo


def _row(*widgets):
    row = QHBoxLayout()
    row.setSpacing(10)
    for index, item in enumerate(widgets):
        if item is None:
            row.addStretch()
        else:
            stretch = isinstance(item, (QLineEdit, QComboBox)) or index == 0 and isinstance(item, QLabel)
            row.addWidget(item, int(stretch))
    return row


def _confirm(parent, title, detail):
    box = QMessageBox(parent)
    box.setWindowTitle("AnkiForge · " + title)
    box.setTextFormat(Qt.TextFormat.PlainText)
    box.setText(detail)
    box.setStandardButtons(QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No)
    box.setDefaultButton(QMessageBox.StandardButton.No)
    return box.exec() == QMessageBox.StandardButton.Yes


def _editor(layout):
    scroll = QScrollArea()
    scroll.setWidgetResizable(True)
    surface = QWidget()
    surface.setProperty("af", "surface")
    form = QFormLayout(surface)
    form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
    form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
    form.setFormAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignLeft)
    form.setVerticalSpacing(11)
    form.setHorizontalSpacing(14)
    form.setContentsMargins(0, 8, 10, 8)
    scroll.setWidget(surface)
    layout.addWidget(scroll, 1)
    return form


class LibraryDialog(QDialog):
    def __init__(self, parent, owner, *, course="", reason="", current=None, on_apply=None):
        super().__init__(parent)
        self.owner, self.on_apply = owner, on_apply
        self.lesson = getattr(owner, "local_practice", None)
        self.reason = reason.strip()
        self.task = None
        if on_apply is not None:
            options = {k: v for k, v in (current or {}).items() if k in library.DEFAULT}
            self.task = dict(id=_CURRENT, name=ui("仅本次任务", "This task only"), enabled=True, options=options)
        self.profiles, self.packages = [], []
        self._busy = self._dirty = False
        self.setWindowTitle(ui("AnkiForge · 学习偏好与方法", "AnkiForge · Learning preferences and methods"))
        dark = dark_mode()
        self.setStyleSheet(qt_style(dark) + course_style(dark))
        self.resize(776, 744)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(26, 22, 26, 18)
        layout.setSpacing(10)
        layout.addLayout(_row(_label(ui("课程与方法", "Courses and methods"), "pageTitle"), _button(ui("关闭", "Close"), self.reject, "quiet")))
        self.tabs = QTabWidget()
        layout.addWidget(self.tabs, 1)
        self._preferences()
        self._methods()
        from .course_methods import CourseMethods
        self.courses = CourseMethods(self)
        self.tabs.addTab(self.courses, ui("牌组与课程", "Decks and courses"))
        self.notice = _label(ui("正在读取本学习库…", "Loading library…"), "scope")
        layout.addWidget(self.notice)
        self.tabs.currentChanged.connect(lambda *_: self.notice.clear() if not self._busy else None)
        self._run("state", lambda info: self._load(info, _CURRENT if self.task else course))

    def _run(self, action, done, **kwargs):
        self._busy = True
        self.tabs.setEnabled(False)

        def finish(data, failed=False):
            if sip.isdeleted(self):
                return
            self._busy = False
            self.tabs.setEnabled(bool(self.profiles) or not failed)
            if failed:
                self.notice.setText(data)
            else:
                done(data)

        self.owner.run(lambda service: service.learning_library(action, **kwargs),
                       finish, lambda message: finish(message, True))

    def _preferences(self):
        page = QWidget()
        self.tabs.addTab(page, ui("学习偏好", "Learning preferences"))
        layout = QVBoxLayout(page)
        layout.setSpacing(10)
        layout.setContentsMargins(0, 6, 0, 0)
        self.scope = _combo(ui("偏好生效范围", "Apply preferences to"))
        self.scope.activated.connect(self._choose)
        self.scope.setProperty("af", "selection")
        layout.addLayout(_row(self.scope, _button(ui("新建课程", "New course"), self._new)))
        self.scope_hint = _label("", "scope")
        layout.addWidget(self.scope_hint)
        if self.reason:
            self.use_reason = _button(ui("加入补充说明", "Add to notes"), self._adopt, "ghost")
            layout.addLayout(_row(_label(ui("反馈建议  ", "Feedback suggestion  ") + self.reason[:80], "accent"), self.use_reason))
        self.form = form = _editor(layout)
        self.profile_scroll = page.findChild(QScrollArea)
        self.name = QLineEdit()
        self.name.setMaxLength(50)
        self.name.setPlaceholderText(ui("例如，商务英语", "e.g. Business English"))
        form.addRow(ui("课程名", "Course name"), self.name)
        self.fields = {}
        for key, title in (("method", ui("方法", "Method")), ("level", ui("基础", "Level")), ("direction", ui("练习", "Practice")), ("detail", ui("详略", "Detail"))):
            combo = _combo(title)
            combo.addItem(ui("沿用默认", "Inherit"), "")
            for code, name in _CHOICES[key].items():
                combo.addItem(preference_label(key, code, name), code)
            self.fields[key] = combo
        self.budget = QSpinBox()
        self.budget.setAccessibleName(ui("实际卡数上限", "Maximum number of cards"))
        self.budget.setRange(0, 60)
        self.budget.setSpecialValueText(ui("沿用默认", "Inherit"))
        self.budget.setSuffix(ui(" 张", " cards"))
        self.budget.setMinimumWidth(115)
        form.addRow(ui("方法", "Method"), _row(self.fields["method"], QLabel(ui("卡数上限", "Card limit")), self.budget))
        form.addRow(ui("基础", "Level"), _row(self.fields["level"], QLabel(ui("答案详略", "Answer detail")), self.fields["detail"]))
        form.addRow(ui("练习方向", "Practice direction"), self.fields["direction"])
        for key, title, hint, n in (
                ("goal", ui("学习目标", "Learning goal"), ui("例如，能在会议中自然地提出不同意见", "e.g. Disagree politely in meetings"), 300),
                ("focus", ui("重点", "Focus"), ui("优先练习的概念、条件或搭配", "Concepts, conditions or phrases to practice first"), 160),
                ("known", ui("已掌握", "Already familiar"), ui("例如，基础问候、常见时态", "e.g. Basic greetings and common tenses"), 160)):
            field = QLineEdit()
            field.setPlaceholderText(hint)
            field.setMaxLength(n)
            self.fields[key] = field
            form.addRow(title, field)
        self.notes = QPlainTextEdit()
        self.notes.setAccessibleName(ui("补充说明", "Notes"))
        self.notes.setFixedHeight(80)
        self.notes.setPlaceholderText(ui("习惯、例外或必须保留的条件，最多 500 字", "Habits, exceptions or conditions to retain (500 characters max)"))
        form.addRow(ui("补充说明", "Notes"), self.notes)
        self.more = _button(ui("更多偏好 · 排除内容、语言和图像", "More preferences · Exclusions, languages and images"), self._expand, "ghost")
        self.more.setCheckable(True)
        form.addRow(self.more)
        self.languages = {}
        self.language_rows = []
        names = ("中文", "English", "日本語", "한국어", "Français", "Deutsch",
                 "Español", "Português", "Italiano", "Русский", "العربية")
        for role, title in (("source", ui("材料", "Source")), ("question", ui("提问", "Question")),
                            ("answer", ui("回答", "Answer")), ("check", ui("自查", "Self-check"))):
            combo = self.languages[role] = _combo(title)
            combo.setObjectName("learn_" + role)
            combo.addItem(ui("沿用默认", "Inherit"), "")
            for code, name in zip(LANG_CODES, names):
                combo.addItem(name, code)
        for a, b in (("source", "question"), ("answer", "check")):
            first, second = self.languages[a], self.languages[b]
            self.language_rows.append(form.rowCount())
            form.addRow(first.accessibleName(), _row(first, QLabel(second.accessibleName()), second))
        for key, title, hint, n in (
                ("exclude", ui("排除内容", "Exclude"), ui("多个主题可用逗号分隔", "Separate topics with commas"), 300),
                ("language", ui("语言习惯", "Language preferences"), ui("例如，中英对照，保留原句语气", "e.g. Use English and Chinese and keep the original tone"), 160),
                ("visual", ui("图像习惯", "Image preferences"), ui("例如，读图时保留图例和单位", "e.g. Keep legends and units on charts"), 160)):
            field = QLineEdit()
            field.setPlaceholderText(hint)
            field.setMaxLength(n)
            self.fields[key] = field
            form.addRow(title, field)
        self.enabled = QCheckBox(ui("启用", "Enable"))
        self.remove = _button(ui("清除", "Clear"), self._delete, "quiet")
        self.save = _button(ui("保存偏好", "Save preferences"), self._save, "primary")
        layout.addLayout(_row(self.enabled, self.remove, None, self.save))
        for widget in (self.name, *self.fields.values(), *self.languages.values(), self.notes, self.budget, self.enabled):
            if isinstance(widget, QComboBox):
                widget.currentIndexChanged.connect(self._changed)
            elif widget is self.budget:
                widget.valueChanged.connect(self._changed)
            elif widget is self.enabled:
                widget.toggled.connect(self._changed)
            else:
                widget.textChanged.connect(self._changed)

    def _changed(self):
        self._dirty = True

    def _expand(self, visible):
        for index in self.language_rows:
            self.form.setRowVisible(index, visible)
        for key in ("exclude", "language", "visual"):
            self.form.setRowVisible(self.fields[key], visible)
        self.more.setChecked(visible)
        self.more.setText(ui("收起更多偏好", "Hide more preferences") if visible else ui("更多偏好 · 排除内容、语言和图像", "More preferences · Exclusions, languages and images"))
        if visible:
            self.profile_scroll.ensureWidgetVisible(self.languages["answer"])

    def _load(self, data, selected):
        self.profiles = ([self.task] if self.task else []) + data["profiles"]
        self._show_profiles(selected)
        self._show_methods(data["packages"])
        self.courses.load(data, selected if selected != _CURRENT else "")
        self.notice.clear()

    def _show_profiles(self, selected):
        self.scope.clear()
        for row in self.profiles:
            caption = row["name"] if row["id"] != "" else ui("通用偏好", "General preferences")
            self.scope.addItem(caption + ("" if row["enabled"] else ui(" · 已停用", " · Disabled")), row["id"])
        self._populate(max(0, self.scope.findData(selected)))

    def _populate(self, index):
        self._return_course = False
        self.index = index
        self.scope.setCurrentIndex(index)
        row = self.profiles[index]
        self.course = row["id"]
        once = self.course == _CURRENT
        opts = row["options"]
        self.form.setRowVisible(self.name, not once and self.course != "")
        self.name.setText(row["name"] if self.course is not None else "")
        self.enabled.setVisible(not once)
        self.enabled.setChecked(row["enabled"])
        self.save.setText(ui("仅本次使用", "Use for this task") if once else ui("保存偏好", "Save preferences"))
        self.remove.setVisible(not once and self.course is not None)
        protected = bool(self.lesson and self.lesson.protects(self.course))
        self.remove.setEnabled(not protected)
        self.remove.setText(ui("删除课程", "Delete course") if self.course else ui("清除通用偏好", "Clear general preferences"))
        if once:
            hint = ui("仅用于当前任务，课程偏好不变。", "Applies to this task only. Course preferences stay the same.")
        elif protected:
            hint = ui("本机出题依赖这门课，不能删除。暂停后可在这里恢复。",
                      "Local practice needs this course. You can pause it and resume here, but cannot delete it.")
        elif self.course == "":
            hint = ui("本机连接可单独读取通用偏好。更改后请重新交接桌面任务。",
                      "Connected assistants can read general preferences separately. Share desktop tasks again after changes.")
        else:
            hint = ui("留空沿用通用偏好。仅暂停课程，重新启用后未到期的交接会恢复。更改课程内容或停止共享后需重新交接。",
                      "Blanks inherit general settings. Re-enabling a paused course resumes unexpired requests. "
                      "Course edits or stopping sharing require a new handoff.")
        self.scope_hint.setText(hint)
        for key, field in self.fields.items():
            val = opts.get(key, "") if key in library.DEFAULT else opts.get("preferences", {}).get(key, "")
            if isinstance(field, QComboBox):
                field.setCurrentIndex(max(0, field.findData(val)))
            else:
                field.setText(val)
        self.budget.setValue(opts.get("budget", 0))
        self.notes.setPlainText(opts.get("notes", ""))
        languages = opts.get("preferences", {}).get("languages", {})
        for role, field in self.languages.items():
            field.setCurrentIndex(max(0, field.findData(languages.get(role, ""))))
        self._expand(bool(languages) or any(self.fields[k].text() for k in ("exclude", "language", "visual")))
        self.profile_scroll.verticalScrollBar().setValue(0)
        if self.reason:
            self.use_reason.setEnabled(True)
        self._dirty = False

    def _discard(self):
        return not self._dirty or _confirm(self, ui("未保存的偏好", "Unsaved preferences"), ui("已修改的偏好尚未保存。放弃这些修改吗？", "Discard unsaved changes to your preferences?"))

    def reject(self):
        if getattr(self.owner, "stopped", None) and self.owner.stopped.is_set():
            super().reject()
        elif self._busy:
            self.notice.setText(ui("正在处理，请稍候。", "Working. Please wait."))
        elif getattr(self.courses, "pending", False) and not _confirm(
                self, ui("尚未保存授权", "Unsaved permissions"), ui("关闭会放弃尚未保存的授权修改。仍要关闭吗？", "Closing will discard unsaved permission changes. Close anyway?")):
            return
        elif self._discard():
            super().reject()

    def _choose(self, index):
        if index == self.index:
            return
        if not self._discard():
            self.scope.setCurrentIndex(self.index)
            return
        selected = self.profiles[index]["id"]
        self.profiles = [p for p in self.profiles if p["id"] is not None or selected is None]
        self._show_profiles(selected)
        self.notice.clear()

    def _new(self):
        if not self._discard():
            return
        self.profiles = [p for p in self.profiles if p["id"] is not None]
        self.profiles.append(dict(name=ui("新课程", "New course"), id=None, enabled=True, options={}))
        self._show_profiles(None)
        self.name.setFocus()

    def _adopt(self):
        try:
            note = library.with_feedback({"notes": self.notes.toPlainText()}, self.reason)
        except Problem as exc:
            self.notice.setText(str(exc))
            return
        self.notes.setPlainText(note["notes"])
        self.use_reason.setEnabled(False)
        self.notes.setFocus()
        self.profile_scroll.ensureWidgetVisible(self.notes)
        self.notice.setText(ui("请核对补充说明，再决定是否使用。", "Check the notes before using them."))

    def _options(self):
        result, prefs = {}, {}
        for key, field in self.fields.items():
            val = field.currentData() if isinstance(field, QComboBox) else field.text().strip()
            if val or self.course == _CURRENT and key not in ("goal", "method"):
                (result if key in library.DEFAULT else prefs)[key] = val
        codes = {role: combo.currentData() for role, combo in self.languages.items() if combo.currentData()}
        if codes:
            prefs["languages"] = dict(v=1, **codes)
        if prefs:
            result["preferences"] = prefs
        if self.budget.value():
            result["budget"] = self.budget.value()
        if self.notes.toPlainText().strip() or self.course == _CURRENT:
            result["notes"] = self.notes.toPlainText().strip()
        return result

    def _save(self):
        options = self._options()
        if self.course == _CURRENT:
            if len(options.get("notes", "")) > 500:
                self.notice.setText(ui("补充说明最多 500 字。", "Keep notes within 500 characters."))
                return
            self.on_apply(options)
            self._dirty = False
            self.accept()
            return

        def saved(row):
            resume = self._return_course
            self._dirty = False

            def refreshed(data):
                self._load(data, row["id"])
                if resume and row["id"]:
                    self.tabs.setCurrentWidget(self.courses)
                self._return_course = False
                self.notice.setText(ui("偏好已保存，已有草稿不变。", "Preferences saved. Existing drafts are unchanged."))

            self._run("state", refreshed)

        self._run("save", saved, course=self.course, name=self.name.text(), enabled=self.enabled.isChecked(),
                  options=options)

    def _delete(self):
        if self.lesson and self.lesson.protects(self.course):
            return
        detail = ui("删除课程及其牌组关联和本课方法设置？已有任务保留。",
            "Delete this course, its deck links and its method settings? Existing tasks will remain.") if self.course else ui("清除通用偏好？已有草稿不变。", "Clear general preferences? Existing drafts will stay unchanged.")
        if not _confirm(self, self.remove.text(), detail):
            return

        def deleted(_):
            self._dirty = False

            def refreshed(data):
                self._load(data, "")
                self.notice.setText(ui("偏好已清除。", "Preferences cleared."))

            self._run("state", refreshed)

        self._run("delete", deleted, course=self.course)

    def _methods(self):
        page = QWidget()
        self.tabs.addTab(page, ui("方法库", "Method library"))
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 6, 0, 0)
        layout.setSpacing(10)
        self.method = _combo(ui("方法及版本", "Method and version"))
        self.method.currentIndexChanged.connect(self._show_method)
        self.method.setProperty("af", "selection")
        self.toggle = _button(ui("启用", "Enable"), self._toggle, "primary")
        layout.addLayout(_row(self.method, self.toggle))
        self.key = _label("", "muted")
        layout.addWidget(self.key)
        self.method_scroll = QScrollArea()
        self.method_scroll.setWidgetResizable(True)
        sheet = QFrame()
        sheet.setProperty("af", "paper")
        form = QGridLayout(sheet)
        form.setContentsMargins(2, 14, 14, 12)
        form.setHorizontalSpacing(19)
        form.setVerticalSpacing(17)
        form.setColumnStretch(1, 1)
        self.details = {}
        style = {"scope": "heading", "source": "muted", "instructions": "methodText", "example": "revision"}
        row = 0
        for key, name in _FIELDS.items():
            if key in ("avoid", "source"):
                rule = QFrame()
                rule.setProperty("af", "hairline")
                form.addWidget(rule, row, 0, 1, 2)
                row += 1
            label = _label("", style.get(key, ""))
            label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            self.details[key] = label
            title = _label(preference_label("method_field", key, name), {"example": "positive", "instructions": "eyebrow"}.get(key, "muted"))
            title.setWordWrap(False)
            form.addWidget(title, row, 0, Qt.AlignmentFlag.AlignTop)
            form.addWidget(label, row, 1)
            row += 1
        form.setRowStretch(row, 1)
        self.method_scroll.setWidget(sheet)
        layout.addWidget(self.method_scroll, 1)
        self.effect = _label("")
        layout.addWidget(self.effect)
        self.uninstall = _button(ui("移除", "Remove"), self._uninstall, "ghost")
        layout.addLayout(_row(_button(ui("导入 JSON", "Import JSON"), self._import), _button(ui("导出", "Export"), self._export),
                              _button(ui("改编", "Adapt"), self._adapt), None, self.uninstall))

    def _show_methods(self, packages, selected=None):
        self.packages = packages
        self.method.clear()
        for idx, p in enumerate(packages):
            state = ui("   ·   全局启用", "   ·   Enabled globally") if p["enabled"] else ""
            self.method.addItem(f'{p["name"]}   ·   {p["version"]}{state}')
            if selected == (p["id"], p["version"]):
                self.method.setCurrentIndex(idx)

    def _show_method(self, index):
        if index < 0:
            return
        pack = self.pack = self.packages[index]
        self.key.setToolTip(pack["id"])
        origin = ui("个人方法", "Personal") if pack.get("personal") else ui("内置", "Built-in") if pack["builtin"] else ui("已导入", "Imported")
        method = preference_label("method", pack["method"], _METHODS[pack["method"]])
        self.key.setText(f"{method}   ·   {origin}")
        self.method_scroll.verticalScrollBar().setValue(0)
        other = next((p for p in self.packages if p["id"] == pack["id"]
                      and p["enabled"] and p["version"] != pack["version"]), None)
        if pack["enabled"]:
            effect = ui("同类任务会向 Agent 提供摘要。停用后保留已有草稿。",
                "The assistant receives a summary for matching tasks. Disabling keeps existing drafts.")
        elif other:
            effect = ui(f'启用此版将替换当前使用的 {other["version"]} 版。已有草稿保持原样。',
                f"Enabling this version replaces version {other['version']}. Existing drafts stay unchanged.")
        else:
            effect = ui("全局启用后，同类任务会向助手提供摘要。本次要求优先。",
                "When enabled globally, matching tasks include a summary for the assistant. Task instructions take priority.")
        self.toggle.setVisible(not pack.get("personal"))
        local_formula = bool(self.lesson and pack["method"] == "formula")
        self.toggle.setEnabled(not local_formula or pack["enabled"])
        if pack.get("personal"):
            effect = ui("仅在指定课程生效。可在「牌组与课程」切换版本。",
                "Only active in assigned courses. Switch versions under Decks and courses.")
        elif local_formula:
            effect = (ui("全局停用会影响其他课。只调整本机练习，请从首页核对问法。",
                         "Disabling globally affects other courses. Check methods on Home to exclude it here only.")
                      if pack["enabled"] else
                      ui("本机卷积课只支持「先列下标对」和「找出零贡献」，请从首页调整问法。",
                         "Local practice supports only 先列下标对 and 找出零贡献. Choose a style on Home."))
        self.effect.setText(effect)
        self.toggle.setText(ui("全局停用", "Disable globally") if pack["enabled"] else ui("全局启用", "Enable globally"))
        self.toggle.setToolTip(ui("限某门课使用时，请到「牌组与课程」单独设置。", "To use this for one course, go to Decks and courses."))
        self.uninstall.setVisible(not pack["builtin"])
        for k, label in self.details.items():
            label.setText(pack[k])

    def _update(self, action, message, **kwargs):
        selected = (self.pack["id"], self.pack["version"])

        def saved(row):
            key = (row["id"], row["version"]) if row else selected

            def reload(data):
                self._show_methods(data["packages"], key)
                self.courses.load(data, self.courses.course.currentData(), key[0])
                self.notice.setText(message)

            self._run("state", reload)

        self._run(action, saved, **kwargs)

    def _toggle(self):
        pack = self.pack
        if self.lesson and pack["method"] == "formula":
            if not pack["enabled"] or not _confirm(self, ui("全局停用", "Disable globally"),
                    ui(f'停用所有课程的全局方法「{pack["name"]}」？只影响本课请取消，在首页核对问法。',
                       f'Disable “{pack["name"]}” globally? For this course only, cancel and check methods on Home.')):
                return
        if not pack["enabled"] and not pack["builtin"] and not _confirm(
                self, ui("启用方法", "Enable method"), ui("请仅启用可信内容。此版将用于整个学习库的匹配任务，替代当前全局版本。只想在一门课使用，请取消并前往「牌组与课程」。",
                    "Only enable methods you trust. This version replaces the global version for matching tasks across the library. For one course, cancel and go to Decks and courses.")):
            return
        self._update("enable", ui("方法已停用。", "Method disabled.") if pack["enabled"] else ui("已启用，仅用于匹配的任务。", "Enabled for matching tasks only."),
                     id=pack["id"], version=pack["version"], enabled=not pack["enabled"])

    def _uninstall(self):
        if _confirm(self, ui("移除方法", "Remove method"), ui("移除选中的本地版本及所有引用此版本的课程关联？其他版本保留。",
            "Remove this local version and its course links? Other versions will remain.")):
            self._update("remove", ui("所选版本已移除。", "Version removed."), id=self.pack["id"], version=self.pack["version"])

    def _import(self):
        path, _ = QFileDialog.getOpenFileName(self, ui("导入制卡方法", "Import card method"), "", "JSON (*.json)")
        if not path:
            return
        try:
            source = Path(path)
            if (source.suffix.lower() != ".json" or path.replace("\\", "/").startswith("//")
                    or source.is_symlink() or not source.is_file()):
                raise OSError
            with source.open("rb") as stream:
                text = stream.read(library.MAX_JSON + 1).decode("utf-8-sig")
        except (OSError, UnicodeError):
            self.notice.setText(ui("请使用本机的 UTF-8 JSON 文件。", "Choose a local UTF-8 JSON file."))
            return
        self._update("import", ui("已导入并停用。请检查来源和步骤后再启用。", "Imported and disabled. Check the source and steps before enabling."), text=text)

    def _export(self):
        pack = self.pack
        if pack.get("personal") and not _confirm(
                self, ui("导出个人方法", "Export personal method"), ui("导出的 JSON 含你写的规则、例外和本机示例，请先核对私人内容。"
                "不会另附原题、修改理由、历史或课程绑定。继续导出吗？",
                    "Check for private details in your rules, exceptions and local examples. The JSON excludes original questions, edit reasons, history and course links. Export?")):
            return
        path, _ = QFileDialog.getSaveFileName(self, ui("导出制卡方法", "Export card method"), f'{pack["id"]}.json', "JSON (*.json)")
        if not path:
            return

        def write(text):
            file = QSaveFile(path)
            data = text.encode("utf-8")
            if (not path.lower().endswith(".json") or not file.open(QIODevice.OpenModeFlag.WriteOnly)
                    or file.write(data) != len(data) or not file.commit()):
                self.notice.setText(ui("未能导出。请检查文件位置和 JSON 后缀。", "Export failed. Check the file location and .json extension."))
                return
            self.notice.setText(ui("已导出方法包，未附加学习档案。", "Method exported without a learner profile."))

        self._run("export", write, id=pack["id"], version=pack["version"])

    def _adapt(self):
        editor = QDialog(self)
        editor.setWindowTitle(ui("改编为新方法", "Adapt as a new method"))
        editor.resize(590, 640)
        layout = QVBoxLayout(editor)
        layout.addWidget(_label(ui("先保留为停用的候选方法，再用新材料核对。请移除私人信息并标注来源。",
            "Save a disabled draft and test it on new material. Remove private details and credit the source.")))
        form = _editor(layout)
        fields = {}
        for k, title in {"name": ui("名称", "Name"), **_FIELDS}.items():
            field = QPlainTextEdit() if k in ("instructions", "check", "example", "avoid") else QLineEdit()
            val = self.pack[k]
            if isinstance(field, QLineEdit):
                field.setMaxLength(library.LIMITS[k])
                if k == "name":
                    val = val[:55] + ui(" · 改编", " · Edit")
                elif k == "source":
                    val = ui("本地改编，原方法来自 ", "Adapted locally from ") + val
                field.setText(val)
            else:
                field.setFixedHeight(96)
                field.setPlainText(val)
            fields[k] = field
            form.addRow(preference_label("method_field", k, title), field)
        hint = _label("")
        layout.addWidget(hint)

        def save():
            data = {k: w.toPlainText() if isinstance(w, QPlainTextEdit) else w.text()
                    for k, w in fields.items()}
            data.update(schema=1, id="local." + secrets.token_hex(7), version="1.0.0",
                        method=self.pack["method"])
            text = json.dumps(data, ensure_ascii=False)
            try:
                library.decode(text)
            except Problem as exc:
                hint.setText(str(exc))
                return
            editor.accept()
            self._update("import", ui("候选方法已保存，核对后再启用。", "Draft saved. Check before enabling."), text=text)

        layout.addLayout(_row(_button(ui("取消", "Cancel"), editor.reject), None, _button(ui("保存候选", "Save draft"), save, "primary")))
        editor.exec()


def open_course_settings(parent, owner):
    dialog = LibraryDialog(parent, owner)
    dialog.tabs.setCurrentWidget(dialog.courses)
    dialog.exec()
