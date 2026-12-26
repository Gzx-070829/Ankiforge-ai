"""First use without provisioning a provider, a note type or sample course."""
from __future__ import annotations

from .ui_locale import current_language, ui
from aqt.qt import (
    QApplication, QCheckBox, QDialog, QKeySequence, QPlainTextEdit, QShortcut, QTimer, Qt, QVBoxLayout, sip,
)
from .learning_theme import dark_mode, qt_style
from .learning_widgets import button, label, row
from .reading import frame
from .studio import watch, icon
from .studio_reading import PracticeView


class FromChat(QDialog):
    def __init__(self, page, *, lesson="", target=None):
        super().__init__(page.window())
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setWindowTitle(ui("AnkiForge · 接续对话", "AnkiForge · Continue a chat"))
        self.setStyleSheet(qt_style(dark_mode()))
        self.resize(max(360, min(600, page.window().width()-48)), 378 if lesson else 346)
        self.owner = page.owner
        self.copied = self.received = False
        self.language = current_language()
        body = QVBoxLayout(self)
        body.setContentsMargins(26, 24, 26, 24)
        body.setSpacing(17)
        body.addWidget(label(target["course_name"] if target else
                             ui("用我和助手讨论的材料", "Use my conversation"), "pageTitle"))
        if target:
            body.addWidget(label(ui(f"牌组　{target['deck_name']}", f"Deck   {target['deck_name']}"), "byline"))
        elif lesson:
            body.addWidget(label(lesson, "byline"))
        self.step = label("", "lead")
        body.addWidget(self.step)
        goal = ""
        self.prompt = QPlainTextEdit()
        self.prompt.setAccessibleName(ui("给已有助手的短句，可修改", "Editable prompt for your assistant"))
        self.context = (goal, getattr(page, "course_id", None), lesson) if not target else (
            self.original, target["course_name"], target["deck_name"])
        saved, sentence = getattr(page, "_chat_sentence", (None, ""))
        if saved == self.context:
            text = sentence
        elif lesson and (not target or target["status"] == "ordinary"):
            text = ui(f"用刚讨论的内容给「{lesson}」出一道新题，在 Anki 里让我先试答。",
                      f"Make a new question for “{lesson}” from our discussion. Let me try it in Anki.")
        elif target:
            text = ui(f"用刚讨论的内容，按「{lesson}」已确认的问法再出一道新题，在 Anki 里让我先答。",
                      f"Use our last point and the approved instructions for “{lesson}” to make one new question. Let me try it in Anki.")
        else:
            text = ui("把刚才讨论的内容用 AnkiForge 做成一道题。先核对牌组与有效问法，交给我在 Anki 里试答。",
                      "Use AnkiForge to turn our conversation into a question. Check the deck and instructions, then let me try it in Anki.")
        self.prompt.setPlainText(text)
        self.prompt.textChanged.connect(lambda: self._edited(page))
        self.prompt.setProperty("af", "material")
        self.prompt.setTabChangesFocus(True)
        body.addWidget(self.prompt, 1)
        from .agent_controller import isolated_route
        self.route = isolated_route()
        if self.route or target:
            self.paths = button("", self._paths, "quiet")
            self.route_text = QPlainTextEdit()
            self.route_text.setAccessibleName(ui("核对信息与可选的本机工具位置", "Check details and optional local paths"))
            self.route_text.setReadOnly(True)
            self.route_text.setTabChangesFocus(True)
            self.route_text.hide()
            self.prompt.setMinimumHeight(79)
            body.addWidget(self.paths, 0, Qt.AlignmentFlag.AlignLeft)
            body.addWidget(self.route_text, 1)
            self.include_paths = QCheckBox(ui("复制时附上本机工具路径", "Include local tool paths when copying"))
            self.include_paths.hide()
            self.include_paths.toggled.connect(self._scope_label)
            body.addWidget(self.include_paths)
            self._scope_label()
            self.resize(self.width(), self.height() + 60)
        self.setup = button(ui("连接设置", "Connection"), page._connection, "quiet")
        self.copy = button(ui("复制这句话", "Copy prompt"), self._copy, "ink")
        self.copy.setEnabled(bool(self.prompt.toPlainText().strip() and (not self.route or self.owner.bridge)))
        self.copy.setToolTip(ui("仅复制文字，不发送也不开启连接", "Copies text only. Does not send or connect."))
        if target:
            self.recheck = button(ui("重新核对", "Check again"), lambda: self._check(renew=True), "ink")
            self.recheck.hide()
            self.open_draft = button(ui("去试答", "Try the draft"), self._open_draft, "ink")
            self.open_draft.hide()
            body.addLayout(row(self.setup, None, self.recheck, self.copy, self.open_draft))
        else:
            body.addLayout(row(self.setup, None, self.copy))
        self.refresh()
        self._timer = QTimer(self)
        self._timer.timeout.connect(self.refresh)
        self._timer.start(650)
        watch(self, lambda dark: self.setStyleSheet(qt_style(dark)))

    def _edited(self, page):
        page._chat_sentence = self.context, self.prompt.toPlainText()
        self.copied = False
        self.copy.setEnabled(bool(self.prompt.toPlainText().strip() and (not self.route or self.owner.bridge)))
        self.copy.setText(ui("复制这句话", "Copy prompt"))

    def _paths(self):
        opened = self.route_text.isHidden()
        self.route_text.setVisible(opened)
        self.include_paths.setVisible(opened and bool(self.route))
        self._scope_label()
        self.resize(self.width(), self.height() + (162 if opened else -162))

    def _details(self):
        return ui("只用本次独立库的工具。找不到就先停。",
                  "Use only the tools for this isolated collection. Stop if unavailable.") if self.route else ""

    def _scope_label(self, *_):
        included = self.include_paths.isChecked()
        text = ui("已附工具路径 · 查看", "Paths included · Inspect") if included else (
            ui("核对信息与工具路径", "Check details and paths") if self._details() and self.route else
            ui("查看核对信息", "Inspect deck check") if self._details() else ui("查看本次工具路径", "Inspect local paths"))
        self.paths.setText(text if self.route_text.isHidden() else ui("收起", "Hide details"))
        self.route_text.setPlainText("\n\n".join(filter(None, (self._details(), self.route))))
        if hasattr(self, "copy"):
            self.copied = False
            self.copy.setText(ui("复制这句话", "Copy prompt"))

    def refresh(self):
        if self.owner.stopped.is_set():
            self.reject()
            return
        if self.route:
            self.copy.setEnabled(bool(self.owner.bridge and self.prompt.toPlainText().strip()))
        for item, primary in ((self.setup, not self.owner.bridge), (self.copy, bool(self.owner.bridge))):
            tone = "ink" if primary else "quiet"
            if item.property("af") != tone:
                item.setProperty("af", tone)
                item.style().unpolish(item)
                item.style().polish(item)
        if not self.owner.bridge:
            self.step.setText(ui("先开启本机连接。", "Enable local access to continue."))
        elif self.copied:
            self.step.setText(ui("回到原对话粘贴并发送，等待助手回稿。", "Paste and send in your chat, then wait for a draft."))
        elif self.owner.last_rpc:
            self.step.setText(ui("工具已访问，可复制给助手。", "Tool connected. Copy the prompt for your assistant."))
        else:
            self.step.setText(ui("等待工具访问。首次使用可附上路径。", "Waiting for tool access. You can include paths on first use."))

    def message(self):
        parts = [self.prompt.toPlainText(), self._details()]
        if self.route and self.include_paths.isChecked():
            parts.append(self.route)
        return "\n\n".join(filter(None, parts))

    def _copy(self):
        if self.prompt.toPlainText().strip() and (not self.route or self.owner.bridge):
            clip = QApplication.clipboard()
            text = self.message()
            clip.setText(text)
            if clip.text() != text:
                self.copy.setText(ui("复制失败，请重试", "Copy failed. Retry"))
                return
            self.copied = True
            self.refresh()
            self.copy.setText("Copied, not sent" if self.language == "en" else "已复制，未发送")


class CourseChat(FromChat):
    """A continuation is tied to one finished draft, even across a connection change."""
    def __init__(self, page, target, receipt):
        self.target = target
        self.page = page
        self.original = self._identity(receipt)
        self.connection = self._connection(page.owner)
        self.pending = self.stale = False
        self.reason = ""
        super().__init__(page, lesson=target["course_name"], target=target)

    @staticmethod
    def _identity(row):
        return tuple(row.get(key) for key in ("id", "course", "deck_id", "version"))

    @staticmethod
    def _connection(owner):
        return owner.session, owner.bridge, owner._scope_version

    def _details(self):
        t = self.target
        deck = t["deck_name"]
        args = f'deck_id={t["deck_id"]}, course_check="{t["course_check"]}"'
        extra = ui("仅用本次独立工具。", "Use only the isolated tools. ") if self.route else ""
        name = t["course_name"]
        if name not in self.prompt.toPlainText():
            extra += ui(f"目标课「{name}」。", f"Course “{name}”. ")
        return extra + ui(f"先用 AnkiForge prepare 核对牌组「{deck}」（{args}），不匹配就停。",
                          f"Check deck “{deck}” with AnkiForge prepare ({args}). Stop on a mismatch.")

    def _edited(self, page):
        super()._edited(page)
        self._scope_label()
        self.refresh()

    def observed(self, data):
        if self.pending or not self.isVisible():
            return
        if self.received:
            return
        match = next((r for r in data.get("resume", {}).values()
                      if r.get("continued_from") == self.target["course_check"] and r.get("state") == "draft"), None)
        if match and match.get("id"):
            self.draft_id = match["id"]
            self.received = True
            self.refresh()
        elif data.get("next_study") != self.target:
            self._invalidate(data)
            self.refresh()

    def _open_draft(self):
        if not self.received or self.page.busy:
            return
        page, ident = self.page, self.draft_id
        self.close()
        page.open_task(ident, "trial")

    def _invalidate(self, data):
        live = data.get("next_study", {})
        self.stale = True
        if live.get("status") == "deck":
            self.reason = ui("请先切回本课牌组，再重新核对。", "Switch back to the course deck, then check again.")
        elif live.get("status") == "access":
            self.reason = ui("请在「课程与方法」核对默认课与授权。", "Check the default course and access in Courses.")
        elif live.get("pair") != self.target["pair"] or not live:
            self.reason = ui("原题已变化。请回到最新草稿接续。", "Reopen the latest draft to continue.")
        else:
            self.reason = ui("本课问法或设置已变化，请重新核对。", "Course settings changed. Check again.")

    def refresh(self):
        super().refresh()
        if self.received:
            self.copy.hide()
            self.setup.hide()
            self.recheck.hide()
            self.prompt.setReadOnly(True)
            self.paths.hide()
            self.route_text.hide()
            self.include_paths.hide()
            self.open_draft.show()
            self.open_draft.setEnabled(not self.page.busy)
            self.step.setText(ui("已收到草稿", "Draft received"))
            return
        connected = bool(self.owner.bridge)
        if not connected or self._connection(self.owner) != self.connection:
            self.stale = True
            self.reason = ui("连接已变化，请重新核对。", "The connection changed. Check again.")
        self.copy.setVisible(not self.stale)
        self.copy.setEnabled(bool(connected and not self.pending and not self.stale and self.prompt.toPlainText().strip()))
        self.recheck.setVisible(self.stale and connected)
        self.recheck.setEnabled(not self.pending)
        if self.pending:
            self.step.setText(ui("正在核对课程与牌组…", "Checking course and deck…"))
        elif self.stale and connected:
            self.step.setText(self.reason)

    def _copy(self):
        self._check(renew=False)

    def _check(self, *, renew):
        from ..agent.home_preview import can_continue
        from .agent_controller import isolated_route
        self.refresh()
        if self.pending or not self.owner.bridge or (not renew and not self.copy.isEnabled()):
            return
        self.pending = True
        connection = self._connection(self.owner)
        text = self.message()
        self.refresh()

        def checked(data):
            if sip.isdeleted(self) or not self.isVisible():
                return
            self.pending = False
            current = data.get("next_study", {})
            receipt = data.get("resume", {}).get(self.target["pair"], {})
            ok = (connection == self._connection(self.owner) and self.owner.bridge
                  and self.route == isolated_route() and can_continue(receipt)
                  and self.original == self._identity(receipt) and current.get("course_check")
                  and all(current.get(k) == self.target[k] for k in ("pair", "deck_name", "course_name"))
                  and (renew or self.target == current and self.connection == connection))
            if not ok:
                self._invalidate(data)
                self.page.updated()
                self.refresh()
                if self.recheck.isVisible():
                    self.recheck.setFocus()
                return
            if renew:
                self.connection, self.target = connection, current
                self.stale = False
                self.include_paths.setChecked(False)
                self._scope_label()
                self.refresh()
                self.copy.setFocus()
            else:
                self.refresh()
                if self.copy.isEnabled() and text == self.message():
                    super(CourseChat, self)._copy()

        self.owner.run(lambda s: s.workspace(headline=True), checked, lambda _: checked({}))


class Sample(QDialog):
    """Fixed and explicitly labelled. No controller, checkpoints or collection objects."""
    @property
    def _example(self):
        return (
            dict(front=ui("全程的平均速度大小是多少？\n骑行者沿直线同向骑行。前一小时为 12\u00a0km/h，后一小时为 24\u00a0km/h。",
                "What was the average speed?\nA cyclist rides in a straight line at 12 km/h for one hour, then at 24 km/h for one hour."),
                 back=ui("18\u00a0km/h\n两段时间相同。全程 36\u00a0km，用时 2\u00a0h。",
                     "18 km/h\nThe times are equal. The cyclist covers 36 km in 2 hours."),
                 extra=r"\[v=\frac{12+24}{2}=18\,\mathrm{km/h}\]"),
            dict(front=ui("全程的平均速度大小是多少？\n骑行者沿直线同向骑行。前 12\u00a0km 为 12\u00a0km/h，后 12\u00a0km 为 24\u00a0km/h。",
                "What was the average speed?\nA cyclist rides in a straight line for 12 km at 12 km/h, then another 12 km at 24 km/h."),
                 back=ui("16\u00a0km/h\n前段用时 1\u00a0h，后段只用 0.5\u00a0h。全程 24\u00a0km。",
                     "16 km/h\nThe first leg takes 1 hour and the second takes 0.5 hours. The total distance is 24 km."),
                 extra=r"\[v=\frac{24}{1+0.5}=16\,\mathrm{km/h}\]"),
        )

    def __init__(self, parent):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setWindowTitle(ui("AnkiForge · 离线示例", "AnkiForge · Offline example"))
        self.resize(min(parent.width(), 760), min(504, parent.height()))
        self.setMinimumSize(348, 430)
        self.back = False
        self.answers = ["", ""]
        self.index = 0
        self.setStyleSheet(qt_style(dark_mode()))
        body = QVBoxLayout(self)
        pad = 18 if parent.width() < 510 else 32
        body.setContentsMargins(pad, pad, pad, pad)
        body.setSpacing(14)
        self.head = label(ui("离线示例", "Offline example"), "section")
        body.addLayout(row((self.head, 1), label(ui("不写入 Anki", "No notes will be added"), "muted", wrap=False)))
        body.addWidget(frame("hairline"))
        self.view = PracticeView(self)
        body.addWidget(self.view, 1)
        self.mine = label(ui("我的回答", "My answer"), "byline")
        body.addWidget(self.mine)
        self.answer = QPlainTextEdit()
        self.answer.setProperty("af", "response")
        self.answer.setAccessibleName(ui("本题试答，仅本窗口保留", "Your answer stays in this window"))
        self.answer.setPlaceholderText(ui("先试答，关窗清空", "Try an answer. Cleared on close."))
        self.answer.setTabChangesFocus(True)
        self.answer.setFixedHeight(74)
        body.addWidget(self.answer)
        self.error = label("", "warning")
        self.error.hide()
        body.addWidget(self.error)
        self.next = button(ui("显示答案", "Show answer"), self.advance, "ink")
        self.other = button(ui("换一道", "Try another"), self.switch, "tint")
        self.other.hide()
        icon(self.other, "new", "accent")
        self.close_action = button(ui("返回", "Back"), self.reject, "quiet")
        body.addWidget(frame("hairline"))
        body.addLayout(row(self.close_action, None, self.other, self.next))
        self.setTabOrder(self.answer, self.next)
        self.shortcut = QShortcut(QKeySequence("Space"), self)
        self.shortcut.setAutoRepeat(False)
        self.shortcut.activated.connect(self.advance)
        app = QApplication.instance()
        app.focusChanged.connect(self._focus)
        self.finished.connect(self._finish)
        self.view.loaded.connect(self.ready)
        self.view.failed.connect(self.fail)
        self.display()
        watch(self, self.theme)

    def _focus(self, _old, new):
        self.shortcut.setEnabled(new not in (self.answer, self.close_action, self.other, self.next) and not self.back)

    def _finish(self, *_):
        QApplication.instance().focusChanged.disconnect(self._focus)
        self.answers.clear()
        self.answer.clear()
        self.view.dispose()

    def fail(self, message):
        self.error.setText(message)
        self.error.show()

    def theme(self, dark):
        self.setStyleSheet(qt_style(dark))
        self.view.set_dark(dark)
        icon(self.other, "new", "accent")

    def display(self):
        self.head.setText(ui("换个条件", "A new condition") if self.index else ui("骑行例题", "Cycling"))
        self.answer.setPlainText(self.answers[self.index])
        self.mine.setVisible(self.back and bool(self.answers[self.index]))
        self.answer.setVisible(not self.back or bool(self.answers[self.index]))
        self.answer.setReadOnly(self.back)
        self._focus(None, QApplication.focusWidget())
        self.next.setEnabled(False)
        self.other.hide()
        self.view.display(self._example[self.index], self.back,
                          explanation=ui("等时间可直接平均两个速度，等路程时要按实际用时计算。",
                              "For equal times, average the two speeds. For equal distances, divide total distance by total time.") if self.index else "")

    def ready(self):
        self.other.setVisible(self.back)
        self.other.setText(ui("回原题", "Original") if self.index else ui("换一道", "Try another"))
        self.next.setText((ui("完成", "Finish") if self.index else ui("换一道", "Try another")) if self.back else ui("显示答案", "Show answer"))
        if self.back and not self.index:
            self.other.hide()
        self.next.setEnabled(True)
        if not self.back:
            self.setTabOrder(self.answer, self.next)

    def switch(self):
        self.index = 1 - self.index
        self.back = not self.index
        self.display()

    def advance(self):
        if not self.view.ready or not self.next.isEnabled():
            return
        if self.back:
            if not self.index:
                self.switch()
                return
            self.accept()
        else:
            self.answers[self.index] = self.answer.toPlainText()
            self.back = True
            self.display()
