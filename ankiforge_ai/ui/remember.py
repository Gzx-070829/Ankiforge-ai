"""A local, opt-in teaching note based on a single saved comparison."""
from __future__ import annotations

from .ui_locale import preference_label, ui
from aqt.qt import QCheckBox, QDialog, QLineEdit, QPlainTextEdit, QScrollArea, Qt, QVBoxLayout, QWidget, sip

from ..agent.workshop import explicit_request
from .course_surface import prepare
from .learning_widgets import button, combo, label, pane, row, short

_DIRECTIONS = (("", "不限问法"), ("application", "只在应用时"), ("recognition", "只在理解时"),
               ("expression", "只在表达时"), ("recall", "只在回忆时"))
_METHOD = {"formula": "数学与工程", "language": "语言", "visual": "图像与图表", "concept": "概念辨析"}
_FIELD = {"front": "正面", "back": "背面", "extra": "补充"}
_SCOPE = {"global": "通用", "course": "本课", "once": "试用"}


def _input(name, limit, hint=""):
    field = QLineEdit()
    field.setMaxLength(limit)
    field.setAccessibleName(name)
    field.setPlaceholderText(hint)
    return field


def _content(window, title, caption, size):
    prepare(window)
    window.setWindowTitle("AnkiForge · " + title)
    window.setMinimumSize(410, 480)
    window.resize(*size)
    outer = QVBoxLayout(window)
    outer.setContentsMargins(22, 16, 22, 17)
    outer.setSpacing(9)
    outer.addLayout(row(label(title, "title"), label(caption, "eyebrow", wrap=False)))
    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    area.setStyleSheet("QScrollArea { border:none; background:transparent }")
    page = QWidget()
    page.setProperty("af", "surface")
    body = QVBoxLayout(page)
    body.setContentsMargins(0, 1, 6, 1)
    body.setSpacing(13)
    area.setWidget(page)
    outer.addWidget(area, 1)
    return outer, body


class RememberDialog(QDialog):
    def __init__(self, parent, shown, key, number, data):
        super().__init__(parent)
        self.data, self.shown, self.key = data, shown, key
        self.owner = parent.owner
        self.result_data = None
        self.saving = False
        tried = data.get("tried")
        title = ui("把试用留在本课", "Keep trial in this course") if tried else ui("以后也这样问", "Ask this way again")
        method = preference_label("method", data["method"], _METHOD[data["method"]])
        caption = ui(f"第 {number} 题", f"Question {number}") + f"  ·  {method}"
        outer, body = _content(self, title, caption, (700, 675) if tried else (700, 660))
        card, details = pane()
        details.setSpacing(7)
        details.setContentsMargins(0, 4, 0, 8)
        body.addWidget(card)
        self.compare = combo(ui("查看改动", "See changes"), [
            (i, preference_label("field", r["field"], _FIELD[r["field"]])) for i, r in enumerate(data["diff"])
        ])
        self.compare.setMaximumWidth(96)
        self.compare.setVisible(len(data["diff"]) > 1)
        self.full = button(ui("展开", "Expand"), self._expand, "quiet")
        details.addLayout(row(label(ui("这次试过的问法", "Approach tried") if tried else ui("只看这次修改", "Current edit only"), "heading"), self.compare, self.full))
        self.before, self.after = label("", "scope"), label("", "revision")
        for heading, field in ((ui("范围", "Scope") if tried else ui("改前", "Before"), self.before), (ui("试题", "Question") if tried else ui("改后", "After"), self.after)):
            details.addLayout(row(label(heading, "muted", wrap=False), (field, 1)))
        self.expanded = False
        self.compare.currentIndexChanged.connect(self._show)
        self._show()
        self.reason = QPlainTextEdit()
        self.reason.setAccessibleName(ui("原因，仅此处可见", "Private reason"))
        self.reason.setTabChangesFocus(True)
        self.reason.setFixedHeight(64)
        self.reason.setPlaceholderText(ui("选填原因，如“下次先让我解释判断依据。”",
            "Reason for change (optional, cleared on close). Type the instruction below."))
        self.extract = button(ui("提取要求", "Extract instruction"), self._extract, "ghost")
        self.extract.setEnabled(False)
        self.reason.textChanged.connect(lambda: self.extract.setEnabled(
            bool(explicit_request(self.reason.toPlainText()[:1000]))))
        self.reason.setToolTip(ui("例如“我容易跳步。下次先让我解释判断依据。” 只把你选定的要求放进下面的规则。",
            "Only selected instructions should go into the rule below."))
        self.extract.setToolTip(ui("在本机提取“下次、以后、请”后面的要求，覆盖下方候选。请去掉不想保存的细节。",
            "Extracts text following a Chinese request marker locally and replaces the proposed rule below. Remove private details."))
        details.addLayout(row((self.reason, 1), self.extract))
        self.reason.setVisible(not tried)
        self.extract.setVisible(not tried)
        body.addWidget(label(ui("下次沿用这条规则", "Reuse this rule") if tried else ui("下次怎么问？", "How should the next question be asked?"), "heading"))
        self.rule = QPlainTextEdit()
        self.rule.setAccessibleName(ui("下次怎么问", "Next instruction"))
        self.rule.setPlaceholderText(ui("写一句下次可以直接使用的要求", "Write an instruction you can reuse directly"))
        self.rule.setPlainText(data["proposal"])
        self.rule.setTabChangesFocus(True)
        self.rule.setFixedHeight(82)
        body.addWidget(self.rule)
        self.scope = _input(ui("何时使用", "When to use"), 160, ui("适合哪类问题？用一个短语限定范围", "Limit this to a specific type of question"))
        self.direction = combo(ui("练习方向", "Practice focus"), [
            (k, preference_label("direction", k, title) if k else ui(title, "Any focus"))
            for k, title in _DIRECTIONS
        ])
        self.direction.setCurrentIndex(max(0, self.direction.findData(data["direction"])))
        self.direction.setMaximumWidth(154)
        body.addLayout(row(label(ui("适用", "Applies to"), "muted", wrap=False), (self.scope, 2), (self.direction, 1)))
        sample = {"formula": ui("先列每对下标，再写乘积和。", "List each index pair before summing the products."),
                  "language": ui("先口述组会结论，再核对人群和限制。", "State the conclusion aloud, then check population and limitations."),
                  "visual": ui("先报图例和读数，再比较差值。", "Read the legend and values before comparing the difference."),
                  "concept": ui("举一个条件不满足的反例。", "Give a counterexample where a condition fails.")}[data["method"]]
        self.example = _input(ui("本机示例，选填，不交给助手", "Optional local example, excluded from assistant requests"), 260, ui("选填，例如“", "Optional, e.g. “") + sample + "”")
        self.example.setToolTip(ui("不附在给助手的要求中。手动导出方法时会包含这条示例。",
            "This example is kept out of assistant requests but included in manual method exports."))
        self.options = button("", self._options, "quiet")
        self.options.setCheckable(True)
        body.addWidget(self.options, 0, Qt.AlignmentFlag.AlignLeft)
        self.more = QWidget()
        options = QVBoxLayout(self.more)
        options.setContentsMargins(0, 0, 0, 0)
        options.setSpacing(10)
        options.addLayout(row(label(ui("本机示例", "Local example"), "muted", wrap=False), (self.example, 1)))
        self.exceptions = _input(ui("什么时候跳过", "When to skip"), 160)
        self.exceptions.setText(ui("本次另有要求或不属于这类问题时跳过", "Skip for other question types or conflicting instructions"))
        options.addLayout(row(label(ui("例外", "Exceptions"), "muted", wrap=False), (self.exceptions, 1)))
        self.topic = _input(ui("可选主题词", "Optional topic"), 60, ui("选填，仅在学习目标或主题含此词时使用", "Use only when this keyword appears in the goal or topic"))
        options.addLayout(row(label(ui("主题", "Topic"), "muted", wrap=False), (self.topic, 1)))
        body.addWidget(self.more)
        self.options.setChecked(bool(tried))
        self._options()
        if tried:
            self.scope.setText(tried["scope"])
            self.exceptions.setText(tried["exceptions"])
            if tried.get("example") and tried["example"] != "未留示例":
                self.example.setText(tried["example"])
            self.topic.setText(tried["topic"])
        self.course = combo(ui("保存到哪一课", "Save to course"), [(r["id"], r["name"]) for r in data["courses"]] + [("", ui("新建一门课…", "New course…"))])
        default = data["course"] or data["bound"]
        self.course.setCurrentIndex(self.course.findData(default) if default else self.course.count() - 1)
        self.new = _input(ui("新课程名称", "New course name"), 50, ui("课程名称", "Course name"))
        body.addLayout(row(label(ui("课程", "Course"), "muted", wrap=False), (self.course, 1), (self.new, 1)))
        self.authorize = QCheckBox()
        self.authorize.setText(ui("设为本牌组默认课，允许已连接的助手沿用要求",
            "Make this the default course for this deck and allow connected assistants to use its instructions"))
        body.addWidget(self.authorize)
        self.scope_note = label("", "muted")
        body.addWidget(self.scope_note)
        self.course.currentIndexChanged.connect(self._course)
        self._course()
        body.addStretch()
        self.message = label("", "warning")
        self.message.hide()
        outer.addWidget(self.message)
        self.cancel = button(ui("取消", "Cancel"), self.reject, "quiet")
        self.once = button(ui("只试一次", "Try once"), lambda: self._save(True), "quiet")
        self.once.setVisible(not tried)
        self.once.setToolTip(ui("当前连接 10 分钟内，本牌组下一批同类新稿只用这条问法。之后恢复原设置。",
            "Use this rule alone for the next matching batch on this connection within 10 minutes."))
        self.save = button(ui("保存到本课", "Save to course"), lambda: self._save(False), "primary")
        outer.addLayout(row(self.cancel, None, self.once, self.save))
        (self.scope if self.rule.toPlainText().strip() and not tried else self.rule).setFocus()

    def _options(self):
        show = self.options.isChecked()
        self.more.setVisible(show)
        self.options.setText(("▾  " if show else "▸  ") + ui("例外、主题与本机示例", "Exceptions, topic and local example"))

    def _expand(self):
        self.expanded = not self.expanded
        self._show()

    def _show(self, *_):
        diff = self.data["diff"][self.compare.currentIndex()]
        for w, k in ((self.before, "before"), (self.after, "after")):
            text = diff[k] or ui("（空白）", "(blank)")
            w.setText(text if self.expanded else short(text, 100))
        self.full.setText(ui("收起", "Collapse") if self.expanded else ui("展开", "Expand"))
        self.full.setVisible(any(len(diff[k]) > 100 for k in ("before", "after")))

    def _extract(self):
        candidate = explicit_request(self.reason.toPlainText()[:1000])
        if candidate:
            self.rule.setPlainText(candidate)
            self.rule.setFocus()

    def _course(self, *_):
        cid = self.course.currentData()
        self.new.setVisible(not cid)
        active = bool(cid and cid == self.data["shared"])
        self.authorize.setVisible(not active)
        self.authorize.setChecked(False)
        deck = short(self.data["deck"], 22)
        if active:
            text = ui(f"「{deck}」已授权沿用本课要求。", f"Course instructions authorized for “{deck}”.")
        else:
            swap = ui("勾选将替换原默认课。", "Checking replaces the default course. ") if self.data["bound"] and cid != self.data["bound"] else ""
            text = ui(f"{swap}不勾选则仅本机保存。授权范围不含旧卡或材料。",
                f"{swap}Leave unchecked to save locally. Access excludes existing notes and materials.")
        self.scope_note.setText(text)

    def reject(self):
        if not self.saving:
            super().reject()

    def _save(self, once):
        cid = self.course.currentData()
        fields = [(self.rule.toPlainText(), self.rule, ui("请写一句希望下次怎样问。", "Describe how to ask next time.")),
                  (self.scope.text(), self.scope, ui("请限定适用范围，避免影响其他题。", "Specify the scope so other questions are unaffected.")),
                  (self.exceptions.text(), self.exceptions, ui("请说明什么时候跳过。", "Explain when to skip this rule."))]
        if not once and not cid:
            fields.append((self.new.text(), self.new, ui("请给新课程起个名字。", "Name the new course.")))
        for text, field, error in fields:
            if not text.strip():
                self._failed(error)
                if field is self.exceptions:
                    self.options.setChecked(True)
                    self._options()
                field.setFocus()
                return
        if len(self.rule.toPlainText()) > 700:
            self._failed(ui("请把规则缩短到 700 字以内。", "Shorten the rule to 700 characters or fewer."))
            return
        payload = dict(course="" if once else cid, lifetime="once" if once else "course",
                       scope=self.scope.text().strip(), instructions=self.rule.toPlainText().strip(),
                       direction=self.direction.currentData(), topic=self.topic.text().strip(),
                       exceptions=self.exceptions.text().strip(), example=self.example.text().strip())
        if once:
            payload["expected_binding"] = [self.data["bound"], self.data["shared"]]
        if not once and not cid:
            payload["new_course"] = self.new.text().strip()
        if not once and self.authorize.isChecked():
            payload.update(authorize=True, expected_binding=[self.data["bound"], self.data["shared"]])
        self.saving = True
        self.setEnabled(False)
        adopt = bool(self.data.get("tried"))
        self.owner.run(lambda s: s.teaching(self.shown, item=self.key, save=payload, adopt=adopt),
                       self._done, self._failed)

    def _failed(self, message):
        if not sip.isdeleted(self):
            self.saving = False
            self.setEnabled(True)
            self.message.setText(message)
            self.message.show()

    def _done(self, result):
        if not sip.isdeleted(self):
            self.result_data = result
            self.saving = False
            self.accept()


def _caption(rule):
    scope = preference_label("scope", rule["scope"], _SCOPE[rule["scope"]])
    return f'{rule["name"]}  ·  {rule["version"]}  ·  {scope}'


class RulesDialog(QDialog):
    def __init__(self, parent, data):
        super().__init__(parent)
        self.owner, self.shown = parent.owner, parent.task
        outer, body = _content(self, ui("这次怎么出题", "Question instructions"),
                               preference_label("method", data["method"], _METHOD[data["method"]]), (614, 610))
        where = next((r["name"] for r in data["courses"] if r["id"] == data["course"]), "")
        original = "、".join(_caption(r) for r in data["original"])
        if not data["confirmed"]:
            original = ui("此稿没有起草回执，无法确定是否读取过方法。", "No drafting receipt. Cannot tell whether methods were read.")
        else:
            original = original or ui("未采用额外方法", "No additional methods")
        body.addWidget(label(ui("起草时读取", "Read when drafting"), "heading"))
        body.addWidget(label(original))
        if data["changed"]:
            body.addWidget(label(ui("要求已有变化。现稿保持原样，你可以选题修改或另起一批。",
                "Instructions changed. This draft is unchanged. Revise selected questions or start another batch."), "warning"))
        body.addWidget(label(ui("现在适用", "Currently applicable") + ("  ·  " + where if where else ""), "heading"))
        for message in (data["purpose"], data["notes"]):
            if message:
                body.addWidget(label(message))
        self.checks = {}
        info = {r["id"]: r["instructions"] for r in data["methods"]}
        rows = data["current"] + data["paused"]
        if not data["available"]:
            body.addWidget(label(ui("原课或授权已变化，请在 Anki 核对后再交接。", "Course or permissions changed. Review in Anki before sharing."), "warning"))
        elif not rows:
            body.addWidget(label(ui("暂无额外出题方法。可在课程设置中选择，或改题后保存自己的问法。",
                "No extra methods. Choose one in course settings or save your own after editing a question."), "muted"))
        for r in rows:
            box, line = pane()
            body.addWidget(box)
            line.setContentsMargins(0, 6, 0, 6)
            line.addWidget(label(_caption(r), "accent"))
            line.addWidget(label(info.get(r["id"], ui("这条方法已临时跳过。", "Temporarily skipped."))))
            if not data["project"]:
                check = QCheckBox(ui("下一批先跳过这条", "Skip for next batch"))
                check.setChecked(r in data["paused"])
                line.addWidget(check)
                self.checks[r["id"]] = check
        if self.checks:
            body.addWidget(label(ui("跳过只在当前连接生效，限这个牌组的下一批同类新稿，10 分钟后自动恢复。",
                "Skips only the next similar batch for this deck on this connection. Resets after 10 minutes."), "muted"))
        if data["project"]:
            body.addWidget(label(ui("临时取消一条方法，请回到课程任务调整本次要求。",
                "To skip a method temporarily, change the task requirements in the course project."), "muted"))
        if any(r["scope"] == "once" for r in rows):
            body.addWidget(button(ui("结束本次试用", "End trial"), lambda: self._apply(True), "ghost"))
        body.addStretch()
        self.error = label("", "warning")
        self.error.hide()
        outer.addWidget(self.error)
        self.settings = button(ui("课程设置", "Course settings"), self._open_settings, "ghost")
        outer.addLayout(row(self.settings, None, button(ui("关闭", "Close"), self.reject, "quiet"),
                            button(ui("应用到下一批", "Apply to next batch"), lambda: self._apply(False), "primary") if self.checks else None))

    def _open_settings(self):
        from .learning_library import open_course_settings
        self.accept()
        open_course_settings(self.parent(), self.owner)

    def _apply(self, cancel):
        ids = [k for k, c in self.checks.items() if c.isChecked()]
        self.setEnabled(False)

        def fail(msg):
            if not sip.isdeleted(self):
                self.setEnabled(True)
                self.error.setText(msg)
                self.error.show()

        self.owner.run(lambda s: s.teaching(self.shown, skip=None if cancel else ids, cancel_trial=cancel),
                       lambda _: self.accept() if not sip.isdeleted(self) else None, fail)


def open_panel(parent, *, edit=False):
    shown = parent.task
    index = parent.picker.currentIndex()
    key = parent.items[index]["id"] if edit else None
    adopt = bool(edit and parent._adopt_trial)
    practice = getattr(parent.owner, "local_practice", None)
    if edit and practice and shown.get("origin_rules", {}).get("local_lesson"):
        practice.remember(parent, shown, adopt)
        return

    def show(data):
        if sip.isdeleted(parent) or parent._closed or parent.task is not shown:
            return
        if not edit:
            RulesDialog(parent, data).exec()
            return
        dialog = RememberDialog(parent, shown, key, index + 1, data)
        if not dialog.exec() or sip.isdeleted(parent) or parent._closed:
            return
        entry = dialog.result_data
        if entry["lifetime"] == "once":
            tip = ui("10 分钟内，本牌组下一批同类题只用这条问法。之后恢复原设置。",
                "For 10 min, the next matching batch uses only this rule. Your defaults then resume.")
        elif entry["shared"]:
            tip = ui("已存到本课。下次助手在这副牌组取要求时可沿用。",
                "Saved to this course. Available when your assistant next reads instructions for this deck.")
        else:
            tip = ui("已保存在本机。在课程设置中授权后，助手才能沿用。",
                "Saved locally. Authorize in course settings to let your assistant use it.")
        if adopt:
            shown.get("_local_edits", {}).pop("trial_applied", None)
        parent.rule_tip = tip
        parent._sync()
        if hasattr(parent.owner, "learning_changed"):
            parent.owner.learning_changed()

    parent.owner.run(lambda s: s.teaching(shown, item=key, adopt=adopt), show, parent.error)
