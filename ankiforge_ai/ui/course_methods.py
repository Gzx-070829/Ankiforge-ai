"""Local-only course defaults and versioned rules. No connection or grading actions."""
from __future__ import annotations

from .ui_locale import preference_label, ui
from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import QCheckBox, QDialog, QFrame, QLineEdit, QPlainTextEdit, QScrollArea, QSizePolicy, QVBoxLayout, QWidget

from .learning_library import _button, _combo, _confirm, _editor, _label, _row, _CHOICES, _FIELDS, _METHODS
from ..agent.learning_library import LIMITS


def _direction(value, default=""):
    return preference_label("direction", value, _CHOICES["direction"].get(value, default))


def _fill(combo, rows, selected):
    combo.blockSignals(True)
    combo.clear()
    for key, title in rows:
        combo.addItem(title, key)
    combo.setCurrentIndex(max(0, combo.findData(selected)))
    combo.blockSignals(False)


def _panel(layout):
    frame = QFrame()
    frame.setProperty("af", "methodSection")
    layout.addWidget(frame)
    box = QVBoxLayout(frame)
    box.setContentsMargins(0, 15, 0, 0)
    box.setSpacing(8)
    return box


class CourseMethods(QWidget):
    def __init__(self, host):
        super().__init__()
        self.host = host
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 6, 0, 0)
        outer.setSpacing(15)
        self.deck = _combo(ui("选择牌组", "Select deck"))
        self.deck.currentIndexChanged.connect(self._deck)
        self.course = _combo(ui("选择课程", "Select course"))
        self.course.currentIndexChanged.connect(self._course)
        self.course.setProperty("af", "selection")
        self.new = _button(ui("新建课程", "New course"), lambda: self._preferences(True), "ghost")
        self.preferences = _button(ui("编辑偏好", "Edit preferences"), lambda: self._preferences(False), "quiet")
        outer.addLayout(_row(self.course, self.preferences, self.new))

        deck = _panel(outer)
        deck.addLayout(_row(_label(ui("牌组默认课", "Default course"), "heading"), self.deck))
        self.status = _label("")
        deck.addWidget(self.status)
        self.share = QCheckBox(ui("允许助手沿用本课偏好和方法", "Let assistants reuse this course’s preferences and methods"))
        self.offline = bool(getattr(host.owner, "local_practice", None))
        self.share.setVisible(not self.offline)
        privacy = ui("读取旧卡、接收材料需另行授权。", "Reading notes and receiving material require separate permission.")
        self.share.setToolTip(privacy)
        self.share.setAccessibleDescription(privacy)
        self.share.clicked.connect(self._buttons)
        deck.addWidget(self.share)
        self.unbind = _button(ui("解绑", "Unlink"), self._unbind, "quiet")
        self.pause = _button(ui("暂停", "Pause"), self._pause)
        self.bind = _button(ui("设为默认课", "Set as default"), self._bind, "tint")
        deck.addLayout(_row(self.unbind, None, self.pause, self.bind))

        box = _panel(outer)
        self.heading = _label(ui("本课方法", "Course methods"), "heading")
        self.library = _button(ui("查看方法库", "Method library"), self._library, "ghost")
        box.addLayout(_row(self.heading, self.library))
        self.method = _combo(ui("本课方法与可添加的方法", "Available and linked methods"))
        self.method.currentIndexChanged.connect(self._method)
        self.version = _combo(ui("查看方法版本", "View method version"))
        self.version.setFixedWidth(119)
        self.version.currentIndexChanged.connect(self._version)
        box.addLayout(_row(self.method, self.version))
        self.summary = _label("", "scope")
        box.addWidget(self.summary)
        self.preview = QPlainTextEdit()
        self.preview.setReadOnly(True)
        self.preview.setProperty("af", "source")
        self.preview.setAccessibleName(ui("所选版本的适用范围、步骤与限制", "Scope, steps and limits of this version"))
        self.preview.setMinimumHeight(70)
        box.addWidget(self.preview, 1)
        self.compare = _button(ui("对照", "Compare"), self._compare, "ghost")
        self.edit = _button(ui("编辑新版", "Edit new version"), lambda: self._configure(True))
        self.remove = _button(ui("移除", "Remove"), self._remove, "quiet")
        self.toggle = _button(ui("停用", "Disable"), self._toggle)
        self.remove.setToolTip(ui("仅解除本课关联，保留库中版本", "Unlink from this course only. Keep library versions."))
        self.compare.setAccessibleName(ui("对照方法版本", "Compare versions"))
        self.apply = _button(ui("添加到本课", "Add to course"), lambda: self._configure(False), "primary")
        box.addLayout(_row(self.compare, self.edit, None, self.remove, self.toggle, self.apply))
        outer.setStretch(2, 1)

    def load(self, data, course="", key=""):
        self.data = data
        self.courses = {p["id"]: p for p in data["profiles"] if p["id"]}
        self.bindings = {b["deck_id"]: b for b in data.get("bindings", ())}
        self.packs = {}
        for p in data["packages"]:
            self.packs.setdefault(p["id"], {})[p["version"]] = p
        _fill(self.deck, [(d["id"], d["name"]) for d in data.get("decks", ())],
              self.deck.currentData() or data.get("deck_id"))
        current = self.bindings.get(self.deck.currentData(), {}).get("course")
        _fill(self.course, [(k, p["name"] + ("" if p["enabled"] else ui(" · 停用", " · Disabled")))
                            for k, p in self.courses.items()], course or current)
        self.course.setPlaceholderText(ui("先新建一门课程", "Create a course first"))
        self._course(key=key)

    def _preferences(self, create):
        if self.host._dirty:
            self.host.tabs.setCurrentIndex(0)
            self.host.notice.setText(ui("请先保存正在修改的偏好。", "Save pending preference edits first."))
            return
        self.host.tabs.setCurrentIndex(0)
        if create:
            self.host._new()
        else:
            self.host._choose(self.host.scope.findData(self.course.currentData()))
        self.host._return_course = True

    def _library(self):
        self.host.tabs.setCurrentIndex(1)
        if self.pack:
            self.host.method.setCurrentIndex(self.host.packages.index(self.pack))

    def _deck(self):
        link = self.bindings.get(self.deck.currentData())
        if link and link["course"] in self.courses:
            self.course.setCurrentIndex(self.course.findData(link["course"]))
        self._course()

    def _course(self, *_args, key=""):
        cid = self.course.currentData()
        self.link = self.bindings.get(self.deck.currentData())
        self.same = bool(self.link and self.link["course"] == cid)
        self.preferences.setEnabled(bool(cid))
        self.share.setChecked(bool(self.same and self.link["share"]))
        self.share.setEnabled(bool(not self.offline and cid and self.deck.currentData()))
        self.pause.setVisible(self.same)
        self.unbind.setVisible(self.same)
        if self.link:
            p = self.courses.get(self.link["course"], {})
            state = (ui("已暂停", "Paused") if not self.link["enabled"] else ui("课程停用", "Course disabled") if not p.get("enabled")
                     else ui("助手可沿用", "Assistant access") if self.link["share"] else ui("仅本机使用", "Local only"))
            current = p.get("name", ui("原课程", "Previous course"))
            self.status.setText(state if self.same else
                                ui(f"当前默认课　{current} · {state}", f"Default course　{current} · {state}"))
            self.pause.setText(ui("暂停", "Pause") if self.link["enabled"] else ui("恢复", "Resume"))
        else:
            self.status.setText(ui("尚未指定默认课", "No default course") if cid else ui("先新建课程，再与牌组关联。", "Create a course before linking a deck."))
        self._saved_label = self.status.text()
        self._buttons()
        self.rules = {r["id"]: r for r in self.data.get("assignments", ()) if r["course"] == cid}
        self.heading.setText(ui(f"本课方法　{sum(r['enabled'] for r in self.rules.values())} 条启用",
            f"Course methods · {sum(r['enabled'] for r in self.rules.values())} active"))
        rows = []
        for ident, versions in self.packs.items():
            rule = self.rules.get(ident)
            pack = versions.get(rule["version"]) if rule else None
            pack = pack or next(reversed(versions.values()))
            state = (ui("已启用", "Enabled") if rule["enabled"] else ui("已停用", "Disabled")) if rule else ui("可添加", "Available")
            rows.append((ident, f'{state}　{pack["name"]}'))
        rows.sort(key=lambda entry: entry[0] not in self.rules)
        _fill(self.method, rows, key)
        self._method()

    def _buttons(self):
        self.pending = self.share.isChecked() != bool(self.same and self.link["share"])
        self.status.setText(ui("授权修改尚未保存，切换选择将放弃修改。", "Unsaved permissions will be lost if you switch selections.") if self.pending else self._saved_label)
        self.status.setVisible(self.pending or not self.same or not self.link["enabled"]
                               or not self.courses.get(self.link["course"], {}).get("enabled"))
        self.bind.setVisible(self.pending or not self.same)
        self.pause.setEnabled(not self.pending)
        self.bind.setText(ui("保存授权", "Save access") if self.same else ui("设为默认课", "Set as default"))
        self.bind.setEnabled(bool(self.deck.currentData() and self.course.currentData() and
                                  (not self.same or self.share.isChecked() != self.link["share"])))

    def _run(self, action, message, **kwargs):
        cid, key = self.course.currentData(), self.method.currentData()
        selected = self.host.method.currentIndex()
        pending = self.share.isChecked() if self.pending and action != "bind" else None

        def refreshed(data):
            self.load(data, cid, key)
            if pending is not None:
                self.share.setChecked(pending)
                self._buttons()
            self.host._show_methods(data["packages"])
            self.host.method.setCurrentIndex(min(selected, len(data["packages"]) - 1))
            self.host.notice.setText(message)

        self.host._run(action, lambda _: self.host._run("state", refreshed), **kwargs)

    def _bind(self):
        if self.link and not self.same and not _confirm(
                self, ui("更换默认课", "Replace default course"), ui(f"把「{self.deck.currentText()}」的默认课换成「{self.course.currentText()}」？",
                    f"Make “{self.course.currentText()}” the default for “{self.deck.currentText()}”?")):
            return
        self._run("bind", ui("默认课设置已保存。", "Default course saved."), deck_id=self.deck.currentData(), course=self.course.currentData(),
                  enabled=self.link["enabled"] if self.same else True, share=self.share.isChecked())

    def _pause(self):
        active = not self.link["enabled"]
        self._run("bind", ui("默认课已恢复。", "Default course resumed.") if active else ui("默认课已暂停。", "Default course paused."), **dict(self.link, enabled=active))

    def _unbind(self):
        if _confirm(self, ui("解除绑定", "Unlink course"), ui("解除这副牌的默认课和沿用授权？课程与方法仍会保留。",
            "Unlink this deck and revoke reuse permission? Courses and methods will remain.")):
            self._run("bind", ui("默认课已解除。", "Default course unlinked."), deck_id=self.deck.currentData(), course="", enabled=False, share=False)

    def _method(self):
        key = self.method.currentData()
        self.rule = self.rules.get(key)
        versions = self.packs.get(key, {})
        _fill(self.version, [(v, v) for v in reversed(versions)], self.rule["version"] if self.rule else "")
        self._version()

    def _version(self):
        self.pack = self.packs.get(self.method.currentData(), {}).get(self.version.currentData())
        p, r = self.pack, self.rule
        current = bool(p and r and r["version"] == p["version"])
        local_formula = bool(self.host.lesson and self.host.lesson.protects(self.course.currentData())
                             and p and p["method"] == "formula")
        self.apply.setEnabled(bool(p and self.course.currentData() and not local_formula))
        self.toggle.setEnabled(not local_formula)
        self.remove.setEnabled(not local_formula)
        self.toggle.setVisible(current)
        self.remove.setVisible(current)
        self.edit.setVisible(bool(current and p.get("personal") and not local_formula))
        self.compare.setVisible(self.version.count() > 1)
        if not p:
            self.preview.setPlainText(ui("可在方法库导入方法。", "Import methods through the library."))
            self.summary.clear()
            return
        scope = r or p
        filters = [v for v in (_direction(scope.get("direction")), scope.get("topic")) if v]
        origin = ui("本人确认", "User approved") if p.get("personal") else ui("内置", "Built in") if p["builtin"] else ui("导入", "Imported")
        if r and not current:
            filters.insert(0, ui("本课现用 ", "Active in course ") + r["version"])
        if any(v["enabled"] for v in self.packs[p["id"]].values()):
            filters.append(ui("另有全局设置", "Also set globally"))
        self.summary.setText(" · ".join([origin, preference_label("method", p["method"], _METHODS[p["method"]]), *filters]))
        if local_formula:
            self.summary.setText(ui("本机只支持「先列下标对」和「找出零贡献」。请从首页调整或核对问法。",
                                    "Use Home to edit or review local methods. Only 先列下标对 and 找出零贡献 are supported."))
        self.edit.setToolTip(ui("编辑本人确认的方法，生成新版本并保留旧版。",
            "Edit a method you approved. A new version will be created and the original kept."))
        self.library.setToolTip(ui("导入其他方法的新版本，或查看、导出与移除已有版本。", "Import a new version, or view, export and remove existing versions."))
        example = p.get("example")
        shown = ui(f'\n示例　{example}', f"\nExample　{example}") if example and example != "未留示例" else ""
        self.preview.setPlainText(ui(f'{p["instructions"]}\n\n适用　{p["scope"]}{shown}\n例外　{p["exceptions"]}',
            f"{p['instructions']}\n\nApplies to　{p['scope']}{shown}\nExceptions　{p['exceptions']}")
                                  + ("" if p.get("personal") else ui(f'\n来源　{p["source"]}', f"\nSource　{p['source']}")))
        self.preview.verticalScrollBar().setValue(0)
        switch = ui("切换版本", "Switch version")
        if r and tuple(map(int, p["version"].split("."))) < tuple(map(int, r["version"].split("."))):
            switch = ui("退回此版", "Restore version")
        self.apply.setText(ui("适用条件", "Conditions") if current else switch if r else ui("添加到本课", "Add to course"))
        self.toggle.setText(ui("停用", "Disable") if r and r["enabled"] else ui("启用", "Enable"))

    def _toggle(self):
        active = not self.rule["enabled"]
        self._run("assign", ui("本课方法已启用。", "Course method enabled.") if active else ui("本课方法已停用。", "Course method disabled."),
                  **dict(self.rule, enabled=active))

    def _remove(self):
        if _confirm(self, ui("从本课移除", "Remove from course"), ui("解除这条方法与本课的关联？保留方法库与其他课程设置。全局设置仍可能生效。",
            "Unlink this method? Library and other course settings will remain. Global settings may still apply.")):
            self._run("unassign", ui("已解除本课关联。", "Unlinked from course."), course=self.course.currentData(), id=self.pack["id"])

    def _compare(self):
        versions = self.packs[self.pack["id"]]
        dialog = QDialog(self)
        dialog.setWindowTitle(ui("对照版本 · ", "Compare versions · ") + self.pack["name"])
        dialog.resize(660, 440)
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(26, 24, 26, 18)
        layout.setSpacing(15)
        layout.addWidget(_label(self.pack["name"], "title"))
        left, right = _combo(ui("原版", "Original")), _combo(ui("对照版", "Compare with"))
        rows = [(v, v) for v in versions]
        base = self.rule["version"] if self.rule else self.pack["version"]
        target = self.pack["version"]
        if base == target:
            target = next(v for v in reversed(versions) if v != base)
        _fill(left, rows, base)
        _fill(right, rows, target)
        layout.addLayout(_row(left, _label(ui("对照", "Compare")), right))
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setAccessibleName(ui("版本间变化", "Version differences"))
        layout.addWidget(area, 1)

        def show():
            a, b = versions[left.currentData()], versions[right.currentData()]
            sheet = QWidget()
            sheet.setProperty("af", "surface")
            body = QVBoxLayout(sheet)
            body.setContentsMargins(0, 4, 10, 0)
            body.setSpacing(14)
            for key, title in {"name": ui("方法名", "Method name"), **_FIELDS, "direction": ui("原练习方向", "Original focus"), "topic": ui("原关键词", "Original keyword")}.items():
                title = preference_label("method_field", key, title)
                x, y = a.get(key), b.get(key)
                if x != y:
                    if key == "example" and self.pack.get("personal"):
                        title = ui("本机示例", "Local example")
                    if key == "direction":
                        x, y = (_direction(v, ui("不限", "Any")) for v in (x, y))
                    panel = _panel(body)
                    panel.addWidget(_label(title, "heading"))
                    for pack, value, role in ((a, x, "scope"), (b, y, "revision")):
                        caption = _label(pack["version"])
                        caption.setFixedWidth(80)
                        field = _label(value or ui("不限", "Any"), role)
                        field.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
                        panel.addLayout(_row(caption, field))
            if not body.count():
                body.addWidget(_label(ui("两个版本的规则内容一致。", "The two versions use the same rules."), "methodText"))
            body.addStretch()
            area.setWidget(sheet)

        left.currentIndexChanged.connect(show)
        right.currentIndexChanged.connect(show)
        show()
        layout.addLayout(_row(_label(ui("只显示有改动的内容", "Only changed content is shown")), _button(ui("关闭", "Close"), dialog.accept)))
        dialog.exec()

    @staticmethod
    def _previous(form, field, original):
        prior = _label(ui("改前　", "Before　") + (original or ui("不限", "Any")), "before")
        prior.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Maximum)
        prior.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        form.addRow("", prior)
        form.setRowVisible(prior, False)
        if isinstance(field, QPlainTextEdit):
            changed, read = field.textChanged, field.toPlainText
        elif isinstance(field, QLineEdit):
            changed, read = field.textChanged, field.text
        else:
            changed, read = field.currentTextChanged, field.currentText
        changed.connect(lambda *_: form.setRowVisible(prior, read().strip() != original))

    def _configure(self, edit):
        p, r = self.pack, self.rule
        if edit and not (r and p.get("personal") and r["version"] == p["version"]):
            return
        dialog = QDialog(self)
        dialog.resize(650, 650 if edit else 500)
        dialog.setWindowTitle(ui("编辑本课方法", "Edit course method") if edit else self.apply.text())
        layout = QVBoxLayout(dialog)
        layout.setContentsMargins(24, 22, 24, 18)
        layout.setSpacing(12)
        layout.addWidget(_label(p["name"], "title"))
        layout.addWidget(_label(f'{self.course.currentText()}　·　{p["version"]}', "scope"))
        form = _editor(layout)
        fields = {}
        if edit:
            for key, label in (("name", ui("方法名", "Method name")), ("scope", ui("适用情况", "Applies to")), ("instructions", ui("怎么问", "How to ask")),
                               ("example", ui("本机示例", "Local example")), ("exceptions", ui("何时跳过", "When to skip"))):
                if key == "instructions":
                    w = QPlainTextEdit()
                    w.setPlainText(p[key])
                    w.setFixedHeight(126)
                else:
                    w = QLineEdit(p[key])
                    w.setMaxLength(LIMITS[key])
                w.setAccessibleName(label)
                fields[key] = w
                form.addRow(label, w)
                self._previous(form, w, p[key])
        else:
            form.addRow(ui("适用", "Scope"), _label(p["scope"], ""))
            form.addRow(ui("怎么问", "How to ask"), _label(p["instructions"], "methodText"))
            if p.get("example") and p["example"] != "未留示例":
                form.addRow(ui("示例", "Example"), _label(p["example"], ""))
            form.addRow(ui("跳过", "Skip"), _label(p["exceptions"]))
        scope = r or p
        direction = _combo(ui("方法练习方向", "Practice focus"))
        _fill(direction, [("", ui("不限方向", "Any focus")), *((k, _direction(k)) for k in _CHOICES["direction"])], scope.get("direction"))
        topic = QLineEdit(scope.get("topic", ""))
        topic.setMaxLength(60)
        topic.setAccessibleName(ui("适用关键词", "Keyword"))
        topic.setPlaceholderText(ui("可选，限一个关键词，按包含关系匹配", "Optional. Match when the text contains this keyword."))
        form.addRow(ui("练习方向", "Practice focus"), direction)
        form.addRow(ui("关键词", "Keyword"), topic)
        if edit:
            self._previous(form, direction, direction.currentText())
            self._previous(form, topic, topic.text())
        enabled = QCheckBox(ui("在本课启用", "Enable for this course"))
        enabled.setChecked(not r or r["enabled"])
        if not edit:
            form.addRow("", enabled)
        caption = (ui("保存并启用新版，原版仍可选回。", "Save and enable the new version. You can restore the original.") if edit else
                   ui("仅更改本课设置。请先核对方法来源和使用范围。",
                       "Changes apply only to this course. Check the method’s source and scope first."))
        if not edit and r and p["version"] != r["version"]:
            caption = ui(f'本课从 {r["version"]} 切至 {p["version"]}，适用条件可另改。',
                f"Switch this course from {r['version']} to {p['version']}. Conditions can be changed separately.")
        hint = _label(caption)
        layout.addWidget(hint)

        def save():
            opts = dict(course=self.course.currentData(), direction=direction.currentData(), topic=topic.text().strip())
            if edit:
                values = {k: (w.toPlainText() if isinstance(w, QPlainTextEdit) else w.text()).strip()
                          for k, w in fields.items()}
                values["example"] = values["example"] or "未留示例"
                if any(not v or len(v) > LIMITS[k] for k, v in values.items()):
                    hint.setText(ui("请完整填写名称、适用情况、问法和例外。问法最多 700 字。",
                        "Enter a name, scope, instructions and exceptions. Limit instructions to 700 characters."))
                    return
                if all(v == p[k] for k, v in values.items()) and all(opts[k] == r[k] for k in ("direction", "topic")):
                    hint.setText(ui("还没有修改内容。", "No changes yet."))
                    return
                self._run("remember", ui("已启用新版。", "New version enabled."), lifetime="course",
                          previous=p["id"], version=p["version"], method=p["method"], **opts, **values)
            else:
                self._run("assign", ui("已保存本课方法。已有草稿不变。", "Course method saved. Existing drafts are unchanged."), id=p["id"], version=p["version"],
                          enabled=enabled.isChecked(), **opts)
            dialog.accept()

        layout.addLayout(_row(_button(ui("取消", "Cancel"), dialog.reject), None,
                              _button(ui("保存并启用新版", "Save and enable") if edit else ui("保存本课设置", "Save for course"), save, "primary")))
        dialog.exec()
