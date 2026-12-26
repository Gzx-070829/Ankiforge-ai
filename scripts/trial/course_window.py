"""Only the elective Windows lab supplies this local lesson adapter."""
from __future__ import annotations

from aqt.qt import QCheckBox, QDialog, QLineEdit, QMessageBox, QRadioButton, QButtonGroup, Qt, QWidget, sip
from ankiforge_ai.ui.learning_widgets import button, label, row
from ankiforge_ai.ui.learning_theme import colors, dark_mode
from ankiforge_ai.ui.remember import _content
from ankiforge_ai.ui.reading import frame
from ankiforge_ai.ui.ui_locale import ui
from ankiforge_ai.agent.collection import Problem

import course_questions as night


def course_name(info):
    name = info["title"]
    if info["deck_name"] != name:
        name += ui("  ·  牌组 ", "  ·  Deck ") + info["deck_name"]
    return name


class NextQuestion(QDialog):
    def __init__(self, parent, owner, before, *, carry=None):
        super().__init__(parent)
        self.before, self.owner = before, owner
        self.mode = ""
        self.locked = False
        self.request_id = None
        self.result_data = None
        self.source = source = before.get("source")
        title = (ui("保存试用问法", "Save trial") if source and source["adopt"]
                 else ui("调整问法", "Question style"))
        shell, page = _content(self, title, "", (510, 420))
        self.setMinimumSize(358, 372)
        self.resize(min(510, max(365, parent.width()-24)), 460 if source or before["paused"] else 408)
        self.choices, self.group = {}, QButtonGroup(self)
        palette = colors(dark_mode())
        page.setSpacing(11)
        current = before["rule"]
        self.pause = button(ui("暂停", "Pause") if current.get("enabled") else ui("恢复", "Resume"),
                            lambda: self.apply("pause" if current.get("enabled") else "resume"), "quiet")
        self.pause.setVisible(bool(current and not source and carry is None))
        name = night.PROMPTS[current["style"]][0] if current else ui("常规练习", "Standard practice")
        context = course_name(before) + "  ·  " + name
        if before["paused"]:
            context += ui("（已暂停）", " (paused)")
        if (source or carry is not None) and current.get("reminder") and current["reminder"] != (
                source.get("reminder") if source else carry):
            context += "  ·  " + current["reminder"]
        page.addLayout(row((label(context, "byline"), 1), self.pause))
        page.addWidget(frame("hairline"))
        if source and not source["adopt"]:
            page.addWidget(label(ui("手改留在原题，请为新题选择问法。",
                                   "Your edits stay on that question. Pick a style for new ones."), "lead"))
        elif carry is not None:
            page.addWidget(label(ui("已重新核对本课。请再选一次问法，确认提醒。",
                                   "Course refreshed. Choose a style again and check your reminder."), "lead"))
        options = row()
        for key, (name, _) in night.PROMPTS.items():
            selector = QRadioButton(name)
            selector.setCursor(Qt.CursorShape.PointingHandCursor)
            selector.setStyleSheet("""
                QRadioButton {font-size:16px; font-weight:600; color:%(text)s; spacing:9px; padding:9px 2px;
                              border:2px solid transparent; border-radius:6px;}
                QRadioButton::indicator {height:16px; width:16px; border-radius:9px; border:1px solid %(muted)s;
                                        background:%(sheet)s;}
                QRadioButton::indicator:checked {width:9px; height:9px; border:5px solid %(good)s;}
                QRadioButton:checked {color:%(good)s;}
                QRadioButton:focus {border-color:%(accent)s;}
            """ % palette)
            self.group.addButton(selector)
            self.choices[key] = selector
            selector.toggled.connect(self.change)
            options.addWidget(selector, 1)
        page.addLayout(options)
        page.addWidget(label(ui("我的提醒", "My reminder"), "lead"))
        self.question = QLineEdit()
        self.question.setAccessibleName(ui("我的提醒，附在题末", "My reminder at the end of the question"))
        self.question.setMaxLength(512)
        self.question.inputRejected.connect(self._too_long)
        self.question.setPlaceholderText(ui("选填，哪一项最容易漏？", "Optional. What might you miss?"))
        self.question.textChanged.connect(self.change)
        page.addWidget(self.question)
        self.activate = QCheckBox(ui("保存后启用本课问法", "Enable after saving"))
        self.activate.setVisible(before["paused"])
        self.activate.setChecked(not before["paused"])
        self.activate.toggled.connect(self.change)
        page.addWidget(self.activate)
        self.state = label("", "byline")
        page.addWidget(self.state)
        page.addStretch()
        self.problem = label("", "warning")
        self.problem.hide()
        self.retry = button(ui("重新选择", "Choose again"), self.reselect, "lineAction")
        self.retry.hide()
        shell.addLayout(row((self.problem, 1), self.retry))
        self.cancel = button(ui("取消", "Cancel"), self.reject, "quiet")
        self.temporary = button(ui("只试一题", "Try once"), lambda: self.apply("once"), "lineAction")
        self.temporary.setVisible(not source)
        self.save = button("", lambda: self.apply("course"), "ink")
        shell.addLayout(row(self.cancel, None, self.temporary, self.save))
        if carry is not None:
            self.question.setText(carry)
        elif source and source["adopt"]:
            self.choices[source["style"]].setChecked(True)
            self.question.setText(source["reminder"])
        elif current and not source:
            self.choices[current["style"]].setChecked(True)
            self.question.setText(current["reminder"])
        self.change()

    def _too_long(self):
        self.problem.setText(ui(f"提醒请写在 {night.LIMIT} 字以内。", f"Use up to {night.LIMIT} characters."))
        self.problem.show()

    def reject(self):
        if not self.locked:
            super().reject()

    def reselect(self):
        if not self.locked:
            self.mode = "reselect"
            self.accept()

    def change(self, *_args):
        self.style = next((k for k, w in self.choices.items() if w.isChecked()), "")
        reminder = self.question.text().strip()
        current = self.before["rule"]
        same = self.style and (self.style, reminder) == (current.get("style"), current.get("reminder"))
        same_state = same and current.get("enabled") == self.activate.isChecked()
        valid = bool(self.style) and len(reminder) <= night.LIMIT
        self.save.setEnabled(valid and not same_state)
        self.temporary.setEnabled(valid and not self.source)
        paused = self.before["paused"] and not self.activate.isChecked()
        self.save.setText(ui("保存并暂停", "Save paused") if paused else
                          ui("保存并启用", "Save and enable") if self.before["paused"] else
                          ui("设为本课问法", "Set for course"))
        self.state.setText(ui("保存后仍暂停，恢复后才用于新题。", "Stays paused until you resume it.") if paused else
                           ui("只影响本课后续新题。", "Applies only to new questions in this course."))
        self.problem.setText(ui(f"提醒请写在 {night.LIMIT} 字以内，已输入 {len(reminder)} 字。",
                                f"Your reminder has {len(reminder)} characters. The limit is {night.LIMIT}."))
        self.problem.setVisible(len(reminder) > night.LIMIT)
        self.retry.hide()

    def apply(self, action):
        if self.locked or self.owner.generating or self.mode:
            return
        self.locked = True
        self.setEnabled(False)
        reminder, style = self.question.text().strip(), self.style
        # A retry of this exact choice has one id. Never apply it to a
        # different version, course or prompt entered after a rejection.
        if action == "once":
            if not self.request_id or self.request_id[:2] != (style, reminder):
                self.request_id = (style, reminder, "night_"+style+"_"+night.token_hex(8))
            self.owner.generating = True
        key = self.request_id[2] if action == "once" else None
        activate = action != "course" or self.activate.isChecked()

        def failed(message):
            if action == "once":
                self.owner.generating = False
            if not sip.isdeleted(self):
                self.locked = False
                self.setEnabled(True)
                self.problem.setText(message)
                self.problem.show()
                self.retry.show()

        def success(result):
            if action == "once":
                self.owner.generating = False
            if not sip.isdeleted(self):
                self.mode = action
                self.result_data = result
                self.locked = False
                self.accept()

        self.owner.controller.run(lambda s: night.choose(s, self.owner.meta, self.before, action,
                                                          style, reminder, key=key, activate=activate), success, failed)


def receipt_line(owner, parent):
    bar = QWidget()
    parent.night_status = label("", "byline")
    parent.night_undo = button(ui("撤销", "Undo"), lambda: restore(owner, parent), "quiet")
    parent.night_retry = button(ui("重新选择", "Choose again"),
                                lambda: teach(owner, parent, carry=parent.night_carry), "lineAction")
    line = row((parent.night_status, 1), parent.night_undo, parent.night_retry)
    line.setContentsMargins(0, 0, 0, 0)
    bar.setLayout(line)
    bar.hide()
    parent.night_receipt = bar
    return bar


def notify(parent, message, receipt=None, *, carry=None):
    if not sip.isdeleted(parent):
        parent.night_change = receipt
        parent.night_carry = carry
        parent.night_retry.setVisible(carry is not None)
        parent.night_status.setText(message)
        parent.night_undo.setEnabled(True)
        parent.night_undo.setVisible(bool(receipt))
        parent.night_receipt.show()


def restore(owner, parent):
    if owner.teaching or owner.generating:
        return
    snapshot = parent.night_change
    owner.teaching = True
    parent.night_undo.setEnabled(False)

    def complete(result):
        owner.teaching = False
        if snapshot["action"] == "recover":
            owner.meta = result["meta"]
            notify(parent, ui("已撤销接续，课程和草稿保留。", "Relinking undone. Courses and drafts kept."))
        else:
            notify(parent, ui("已撤销。原题不变。", "Undone. Original question unchanged."))
        owner.controller.learning_changed()

    def failed(message):
        owner.teaching = False
        notify(parent, message, snapshot)
        owner.controller.learning_changed()

    owner.controller.run(lambda s: night.undo(s, owner.meta, snapshot), complete, failed)


def changed(owner, parent, receipt):
    status = receipt["after"]
    name = night.PROMPTS[status["rule"]["style"]][0]
    message = (ui("已暂停　·　", "Paused · ") if status["paused"] else ui("后续新题　·　", "New questions · ")) + name
    notify(parent, message, receipt)
    owner.controller.learning_changed()


def teach(owner, parent, *, shown=None, adopt=False, carry=None):
    if owner.generating or owner.teaching:
        return
    owner.teaching = True

    def fail(message):
        owner.teaching = False
        retained = carry
        if shown and adopt:
            # An expired trial is no longer an adoption. Offer a fresh choice
            # and keep text only from the exact local sample, never an edit.
            retained = night.Transfer().reminder(dict(task_id=shown["id"], item_id="signal",
                origin="draft", state="local", original=shown["items"][0])) or ""
        notify(parent, message, carry=retained)

    def show(before):
        if (sip.isdeleted(parent) or not parent.isVisible() or
                (shown and (parent.task is not shown or parent._closed or parent._changes()))):
            owner.teaching = False
            return
        if before["once"]:
            fail("请先用完待试问法，或在「本次要求」中取消。")
            return
        dlg = NextQuestion(parent, owner, before, carry=carry)
        accepted = dlg.exec()
        owner.teaching = False
        if not accepted or sip.isdeleted(parent):
            if not sip.isdeleted(dlg):
                dlg.deleteLater()
            return
        if dlg.mode == "reselect":
            teach(owner, parent, carry=dlg.question.text())
        elif dlg.mode == "once":
            owner.controller.present(dlg.result_data)
            owner.controller.learning_changed()
        else:
            if shown and adopt:
                shown.get("_local_edits", {}).pop("trial_applied", None)
                parent._trial_adopted = True
                parent._sync()
            changed(owner, parent, dlg.result_data)
        dlg.deleteLater()

    def read(s):
        if shown:
            return night.prepare(s, owner.meta, shown, adopt=adopt)
        return night.summary(s, owner.meta)

    owner.controller.run(read, show, fail)


def new(owner, shown=None, *, trigger):
    if owner.generating or owner.teaching:
        return
    owner.generating = True
    previous = trigger.text()
    pending = ui("出题中…", "Preparing…")
    trigger.setText(pending)
    trigger.setEnabled(False)

    def unlock():
        owner.generating = False
        if not sip.isdeleted(trigger):
            if trigger.text() == pending:
                trigger.setText(previous)
            trigger.setEnabled(True)

    def present(task):
        unlock()
        owner.controller.present(task)
        owner.controller.learning_changed()

    def failed(message):
        unlock()
        owner.controller.learning_changed()
        QMessageBox.warning(owner.app.activeWindow(), "本机出题", message)

    owner.controller.run(lambda s: night.create(s, owner.meta, shown), present, failed)


def repair(owner, window, choices):
    from ankiforge_ai.ui.learning_widgets import combo
    if owner.generating or owner.teaching:
        return
    box = QDialog(window)
    shell, page = _content(box, ui("核对问法", "Check methods"), "", (540, 475))
    page.addWidget(label(course_name(choices[0]) + ui("  ·  本机一次只能用一种卷积问法。",
                                                  " · Local lessons use one convolution style at a time."), "lead"))
    scope = {"course": ui("本课", "Course"), "global": ui("全局", "Global"), "once": ui("本次", "Once")}
    select = combo(ui("生效中的问法", "Effective methods"), [(-1, ui("选择要核对的问法…", "Choose a method…"))] +
                   [(i, scope[link["origin"]] + "  ·  " + link["name"] +
                     ("" if link["supported"] else ui("（不兼容）", " (unsupported)"))) for i, link in enumerate(choices)])
    select.setObjectName("effectiveRule")
    page.addWidget(select)
    detail = label("", "nextPreview")
    page.addWidget(detail)
    identity = label("", "lead")
    identity.hide()

    def toggle_details():
        identity.setVisible(more.isChecked())
        more.setText(ui("收起详情", "Hide details") if more.isChecked() else ui("适用范围与版本", "Scope and version"))

    more = button(ui("适用范围与版本", "Scope and version"), toggle_details, "quiet")
    more.setCheckable(True)
    page.addLayout(row(more, None))
    page.addWidget(identity)
    page.addStretch()
    effect = label("", "lead")
    shell.addWidget(effect)
    stop = button(ui("仅本课停用", "Disable for this course"), box.accept, "ink")
    stop.setObjectName("excludeForCourse")
    stop.setEnabled(False)
    cancel = button(ui("取消", "Cancel"), box.reject, "quiet")
    shell.addLayout(row(cancel, None, stop))

    def show():
        index = select.currentData()
        # If two current options have the same label, show their exact
        # identities during selection so a learner can tell them apart.
        ambiguous = index >= 0 and sum(select.itemText(i) == select.currentText()
                                       for i in range(select.count())) > 1
        more.setChecked(ambiguous)
        toggle_details()
        more.setVisible(index >= 0)
        stop.setEnabled(index >= 0 and choices[index]["origin"] != "once")
        if index < 0:
            detail.setText(ui("可用问法为「先列下标对」和「找出零贡献」。",
                              "Choose between 先列下标对 and 找出零贡献 for this lesson."))
            identity.clear()
            effect.clear()
            return
        link = choices[index]
        effect.setText(ui("只在本课排除这条全局方法，其他课不变。",
                          "Exclude this global method here only. Other courses stay unchanged.") if link["origin"] == "global"
                       else ui("请在原题的「本次要求」中取消，或等临时问法过期。",
                               "Cancel in the original question’s instructions, or wait for expiry.") if link["origin"] == "once"
                       else ui("只暂停所选方法，已有草稿不变。", "Only this method will pause. Drafts stay unchanged."))
        filters = " · ".join(x for x in (link["scope"], link["topic"] if link["topic"] != link["scope"] else "",
                                        "应用" if link["direction"] == "application" else link["direction"]) if x)
        detail.setText(link["instructions"])
        identity.setText(ui("适用　", "Scope  ") + filters + ui("\n例外　", "\nExceptions  ") +
                         link["exceptions"] + "\n" + link["id"] + "　·　" + link["version"])
    select.currentIndexChanged.connect(show)
    show()
    owner.teaching = True
    approved = box.exec()
    index = select.currentData() if not sip.isdeleted(box) else -1
    if not sip.isdeleted(box):
        box.deleteLater()
    if not approved or index < 0:
        owner.teaching = False
        return
    def done(receipt):
        owner.teaching = False
        notify(window, ui("仅本课停用　·　", "Disabled here · ") + receipt["link"]["name"], receipt)
        owner.controller.learning_changed()

    def failed(message):
        owner.teaching = False
        notify(window, message)
        owner.controller.learning_changed()

    owner.controller.run(lambda s: night.pause_conflict(s, owner.meta, choices[index]), done, failed)


def recover(owner, window, shown):
    if owner.generating or owner.teaching:
        return
    owner.teaching = True
    dialog = QMessageBox(window)
    dialog.setWindowTitle(ui("恢复课程", "Restore lesson"))
    dialog.setTextFormat(Qt.TextFormat.PlainText)
    deck, name = shown["deck"], shown["name"]
    if shown["course"]:
        dialog.setText(ui(f"原课程已删除。用牌组「{deck}」当前绑定的「{name}」继续？",
                          f"The original course was deleted. Continue with “{name}”, now linked to “{deck}”?"))
        confirm = ui("使用这门课", "Use this course")
    else:
        dialog.setText(ui(f"原课程已删除。新建「{name}」并绑定牌组「{deck}」？",
                          f"The original course was deleted. Create “{name}” and link it to “{deck}”?"))
        confirm = ui("新建并绑定", "Create and link")
    dialog.setInformativeText(ui("只接续本机练习，旧草稿保留。撤销接续会保留课程与牌组绑定。",
                                 "Local practice only. Drafts stay intact. Undo keeps the course and deck link."))
    approve = dialog.addButton(confirm, QMessageBox.ButtonRole.AcceptRole)
    approve.setObjectName("confirmCourseRoute")
    cancel = dialog.addButton(ui("取消", "Cancel"), QMessageBox.ButtonRole.RejectRole)
    dialog.setDefaultButton(cancel)
    dialog.exec()
    if sip.isdeleted(dialog) or dialog.clickedButton() != approve:
        owner.teaching = False
        return

    def done(receipt):
        owner.teaching = False
        owner.meta = receipt["meta"]
        notify(window, ui("已接续　·　", "Continuing · ") + name, receipt)
        owner.controller.learning_changed()

    def failed(message):
        owner.teaching = False
        notify(window, message)
        owner.controller.learning_changed()

    owner.controller.run(lambda s: night.recover(s, owner.meta, shown), done, failed)


class Course:
    def __init__(self, owner):
        self.owner = owner

    def remember(self, parent, shown, adopt):
        teach(self.owner, parent, shown=shown, adopt=adopt)

    def protects(self, course):
        return bool(course and course == self.owner.meta["course"])

    def prompt_label(self, task, receipt):
        # These two names describe actions already visible on the question.
        # No free-form method name or later course setting belongs here.
        code = night.CODE.fullmatch(task["id"])
        style = code[1] if code else ""
        scope = {"course": ui("本课", "Course"), "once": ui("仅此题", "Once")}.get(receipt.get("scope"))
        if scope and style in night.PROMPTS:
            name = night.PROMPTS[style][0]
            if receipt.get("name") == name and night.requirement(style) in task["items"][0]["front"].splitlines():
                return scope + " · " + name
        return ""

    def old_title(self, headline):
        if headline.startswith("求离散线性卷积 (") and headline.endswith("]。"):
            # Preserve the subscript with the compact local formula.
            return headline.replace("求离散线性卷积 ", "求 ", 1).removesuffix("。").replace("[-", "[−")
        return headline

    def read(self, service):
        try:
            return night.summary(service, self.owner.meta)
        except Problem as exc:
            route = night.recovery(service, self.owner.meta)
            if route:
                return dict(unavailable=ui("原课程已删除，旧草稿仍可回看。",
                                           "The course was deleted. Your drafts are still available."), recovery=route)
            try:
                choices = night.conflicts(service, self.owner.meta)
            except Problem:
                choices = []
            return {"unavailable": str(exc), "choices": choices}

    def describe(self, studio, target, info):
        def adjust():
            teach(self.owner, studio.window())

        def manage():
            if info and info.get("choices"):
                repair(self.owner, studio.window(), info["choices"])
            elif info and info.get("recovery"):
                recover(self.owner, studio.window(), info["recovery"])
            else:
                from ankiforge_ai.ui.learning_library import LibraryDialog
                if self.owner.teaching or self.owner.generating:
                    return
                dialog = LibraryDialog(studio.window(), self.owner.controller, course=self.owner.meta["course"])
                dialog.tabs.setCurrentWidget(dialog.courses)
                dialog.exec()
                if not sip.isdeleted(dialog):
                    dialog.deleteLater()
                self.owner.controller.learning_changed()

        def toggle():
            owner = self.owner
            if owner.teaching or owner.generating:
                return
            owner.teaching = True
            window = studio.window()

            def done(receipt):
                owner.teaching = False
                changed(owner, window, receipt)

            def failed(message):
                owner.teaching = False
                notify(window, message)
                owner.controller.learning_changed()

            action = "resume" if info["paused"] else "pause"
            owner.controller.run(lambda s: night.choose(s, owner.meta, info, action), done, failed)

        if not info or info.get("unavailable"):
            reason = (info or {}).get("unavailable") or ui("请先核对本机练习课。", "Check this local course.")
            review = (ui("恢复课程", "Restore lesson") if info and info.get("recovery") else
                      ui("核对问法", "Check methods") if info and info.get("choices") else
                      ui("核对课程", "Check course"))
            return dict(rule=review, note="", scope="", edit=manage, edit_label=review,
                        other=review, adjust=manage, create=None, action=review, title=night.TOPIC, requirement=reason,
                        hold=reason, topic=night.TOPIC)
        rule = info["rule"]
        active = info["enabled"]
        once = info["once"]
        style = info["style"]
        name = night.PROMPTS[style][0] if active else ui("常规练习", "Standard practice")
        title = name if active else night.TOPIC
        requirement = info["reminder"]
        action = ui("再来一题", "Another question")
        control = toggle if rule and not once else adjust
        button_name = ui("暂停", "Pause") if active else ui("恢复", "Resume") if info["paused"] else ui("调整", "Edit")
        if once:
            control = manage
            action, button_name = ui("只试一题", "Try once"), ui("核对", "Check")
        if not active and (info["skipped"] or info["paused"]):
            name = night.PROMPTS[rule["style"]][0]
            requirement = name + (ui("已暂停", " paused") if info["paused"] else ui("下次跳过", " skipped once"))
            if info["skipped"]:
                control = adjust
        scope = ui("仅此题", "Once") if once else ui("已暂停", "Paused") if info["paused"] else ""
        return dict(rule=name, note="", scope=scope, has_instruction=bool(rule and control is not adjust),
                    title=title, requirement=requirement, action=action, edit=control, edit_label=button_name,
                    other=ui("管理问法", "Manage") if once else ui("调整问法", "Edit style"),
                    adjust=manage if once else adjust, create=lambda: new(self.owner, info, trigger=studio.hero.action),
                    topic=info["title"], resume="")


def details(owner, parent):
    message = QMessageBox(parent)
    message.setWindowTitle(ui("隔离课的保存位置", "Local course storage"))
    message.setTextFormat(Qt.TextFormat.PlainText)
    message.setText(ui("仅保留在这台电脑上", "Only on this computer") + "\n\n" + str(owner.base.parent))
    message.setInformativeText(ui("试答文字随窗口关闭清空。草稿、问法和 Anki 数据保留在这里，再次打开 02 即可继续。",
                                  "Closing the window clears your answer. Drafts, methods and Anki data stay here. Reopen 02 to continue."))
    message.exec()


def install(owner):
    from aqt.qt import QAction
    from ankiforge_ai.ui import main_dialog
    from ankiforge_ai.ui.agent_controller import Controller
    owner.generating = owner.teaching = False
    owner.controller.local_practice = Course(owner)

    class CourseWindow(main_dialog.MainDialog):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            owner.night_window = self
            self.setWindowTitle(owner.title_text)
            self.where = button(ui("保存位置", "Storage"), lambda: details(owner, self), "quiet")
            self.leave = button(ui("退出", "Exit"), owner.mw.close, "quiet")
            self.caption = label(ui("本机出题", "Local practice"), "muted", wrap=False)
            self.bar = row(self.caption, None, self.where, self.leave)
            self.bar.setContentsMargins(16, 5, 10, 4)
            self.layout().insertLayout(0, self.bar)
            self.layout().insertWidget(1, receipt_line(owner, self))

        def resizeEvent(self, event):
            super().resizeEvent(event)
            if hasattr(self, "caption"):
                self.caption.setVisible(self.width() > 385)
                self.bar.setSpacing(2 if self.width() < 520 else 8)

    # Only this one isolated process changes the surrounding chrome.
    main_dialog.MainDialog = CourseWindow
    owner.controller.fixed_lesson = night.Transfer()

    def offline(_controller):
        raise PermissionError("隔离课不启用外部助手。")

    Controller.connect = offline
    action = QAction(ui("返回隔离课", "Return to local practice"), owner.mw)
    action.triggered.connect(lambda _checked: owner.home())
    owner.mw.form.menuTools.addAction(action)
    present = owner.controller.present

    def display(view, **kwargs):
        present(view, **kwargs)
        d = owner.controller.windows.get(view["id"])
        if d is None or hasattr(d, "night_new"):
            return
        d.setWindowTitle(owner.title_text)
        if not d.draft or not night.CODE.fullmatch(view["id"]):
            return
        d.night_teach = button(ui("调整问法", "Edit style"), lambda: teach(owner, d), "quiet")
        d.night_new = button(ui("再来一题", "New"), lambda: new(owner, trigger=d.night_new), "quiet")
        d.night_new.setToolTip(ui("保留这道题，另开一份卷积练习草稿", "Keep this draft and start another question."))
        d.layout_box.insertWidget(1, receipt_line(owner, d))
        layout = d.layout_box.itemAt(0).layout()
        layout.insertWidget(layout.count()-1, d.night_teach)
        layout.insertWidget(layout.count()-1, d.night_new)
        arrange = d.studio.arrange

        def compact():
            width = arrange()
            narrow = d.width() < 610
            d.night_teach.setVisible(d.draft and not d._conflicts and d.mode == "trial")
            d.night_new.setVisible(d.draft and not d._conflicts and d.mode == "trial")
            if narrow and d.mode == "trial":
                d.modes.hide()
                d.studio.home.hide()
                d.studio.chevron.hide()
            return width

        d.studio.arrange = compact
        d._arrange()

    owner.controller.present = display
