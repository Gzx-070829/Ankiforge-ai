"""One temporary exercise, separate from the draft's progress and editor."""

from __future__ import annotations

from .ui_locale import ui
from datetime import datetime

from aqt.qt import (
    QAbstractButton, QApplication, QCheckBox, QDialog, QFrame, QHBoxLayout, QLayout, QLineEdit, QMenu, QPlainTextEdit,
    QScrollArea, QSizePolicy, QTimer, Qt, QVBoxLayout, QWidget, sip,
)

from ..agent.collection import Problem
from .learning_handoff import deadline
from .learning_theme import dark_mode, qt_style
from .learning_widgets import button, label, row
from .studio import StudioRail, navigate_host, tool, watch
from .studio_reading import PracticeView
from .text_changes import highlight
from .variation import confirm_delete, local_view, neutral_reference, refresh_history


class Wording(QPlainTextEdit):
    """Wrap short prompts and multi-line scratch work without sharing their values."""

    def __init__(self, hint, name):
        super().__init__()
        self.setProperty("af", "response")
        self.setFixedHeight(78)
        self.setTabChangesFocus(True)
        self.setPlaceholderText(hint)
        self.setAccessibleName(name)

    def text(self):
        return self.toPlainText()

    def setText(self, value):
        self.setPlainText(value)
        self.setCursorPosition(self.document().characterCount() - 1)

    def setCursorPosition(self, pos):
        cursor = self.textCursor()
        cursor.setPosition(pos)
        self.setTextCursor(cursor)


class VariationDialog(QDialog):
    def __init__(self, controller, parent, view):
        super().__init__(parent)
        self.owner = controller
        self.origin = parent if view.get("task_id") and (getattr(parent, "task", None) or {}).get("id") == view["task_id"] else None
        self.masking = None
        self.view = view
        self.closed = self.busy = self.pending = self.back = False
        self.practice = self.original_view = None
        self.setWindowTitle(ui("AnkiForge · 换一道", "AnkiForge · Try another"))
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.finished.connect(self._dispose)
        root = QHBoxLayout(self)
        root.setSizeConstraint(QLayout.SizeConstraint.SetNoConstraint)
        self.setMinimumSize(360, 420)
        root.setSpacing(0)
        root.setContentsMargins(0, 0, 0, 0)
        self.rail = StudioRail(self, self._navigate, current="trial")
        root.addWidget(self.rail)
        self.body = QVBoxLayout()
        root.addLayout(self.body, 1)
        self.body.setSpacing(16)
        self.navigation = tool("menu", ui("导航", "Navigation"), lambda: self.rail.popup(self.navigation))
        self.more = tool("more", ui("更多练习操作", "More practice options"), self._menu)
        self.context = label("", "muted", wrap=False)
        self.heading = label(ui("换一道", "Try another"), "heading", wrap=False)
        self.body.addLayout(row(self.navigation, self.heading, None, self.context, self.more))

        center = QHBoxLayout()
        self.page = QWidget()
        self.page.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        center.addWidget(self.page)
        self.body.addLayout(center, 1)
        self.column = QVBoxLayout(self.page)
        self.column.setContentsMargins(0, 0, 0, 0)
        self.column.setSpacing(14)
        self.course = label("", "heading", wrap=False)
        self.course.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.column.addStretch()
        self.column.addWidget(self.course)
        self._form()
        self.error = label("", "warning")
        self.error.hide()
        self.column.addWidget(self.error)
        self.mine = button("", self._toggle_mine, "quiet")
        self.mine.hide()
        self.column.addLayout(row(self.mine, None))
        self.response = Wording(ui("临时试答，关窗清空", "Try an answer. Cleared on close."),
                                ui("我的试答，仅本窗口保留", "Your answer stays in this window"))
        self.response.hide()
        self.column.addWidget(self.response)
        self.column.addStretch()
        line = QFrame()
        line.setProperty("af", "hairline")
        self.column.addWidget(line)
        self.leave = button(ui("‹  回原题", "‹  Original") if self.origin else ui("返回", "Back"), self.reject, "quiet")
        self.other = button("", self._secondary, "ghost")
        self.main = button("", self._primary, "ink")
        self.replace = button(ui("改原题", "Edit original"), self._compare, "quiet")
        self.replace.setToolTip(ui("先对比改动。确认后进入草稿，原卡暂不改变。",
            "Compare changes first. Confirm to create a draft. The original card stays unchanged."))
        self.controls = row(self.leave, self.replace, None, self.other, self.main)
        self.column.addLayout(self.controls)

        self.clock = QTimer(self)
        self.clock.setSingleShot(True)
        self.clock.setTimerType(Qt.TimerType.PreciseTimer)
        self.clock.timeout.connect(self.refresh)
        self.measure = QTimer(self)
        self.measure.setSingleShot(True)
        self.measure.timeout.connect(self._measure)
        self._theme(dark_mode())
        watch(self, self._theme)
        self.resize(parent.size().boundedTo(self.screen().availableGeometry().size()))
        self._show(view)
        if self.concern.isVisibleTo(self):
            self.concern.setFocus()

    def _form(self):
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setStyleSheet("QScrollArea, QScrollArea > QWidget > QWidget { background:transparent }")
        panel = QWidget()
        self.scroll.setWidget(panel)
        self.column.addWidget(self.scroll, 1)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(0, 20, 8, 12)
        layout.setSpacing(12)
        self.head = label("", "hero")
        self.form_layout = layout
        self.source = label("", "scope")
        self.detail = label("", "lead")
        self.concern = Wording(ui("这次想检验哪一步？", "Which step would you like to check?"), ui("本次要求，可自写或选一种变化，最多 300 字", "Describe a change or choose one. Up to 300 characters."))
        self.concern.setText(self.view.get("concern", ""))
        # Local suggestions only. The learner can edit the request before
        # the usual explicit handoff. Never change any grants from here.
        self.intent = QWidget()
        intent_layout = QHBoxLayout(self.intent)
        intent_layout.setContentsMargins(0, 0, 0, 0)
        intent_layout.setSpacing(8)
        self._suggestions = (
            (ui("只改一处", "One change"), ui("只改一个关键条件，检验我是否真的理解了原来那一步。", "Change one key condition to test whether I understood that step.")),
            (ui("换个情境", "New context"), ui("换个情境考同一个方法，看我能不能自己判断何时用它。",
                "Test the same method in a different context so I have to decide when to use it.")),
        )
        self.presets = []
        self._prefix = ""
        self._combined = ""
        for title, prompt in self._suggestions:
            choice = button(title, lambda v=prompt: self._suggest(v), "ghost")
            choice.setToolTip(prompt)
            choice.setAccessibleDescription(prompt)
            self.presets.append(choice)
            intent_layout.addWidget(choice)
        intent_layout.addStretch()
        self.concern.textChanged.connect(self._intent_changed)
        self._intent_changed()
        self.scope = label("", "lead")
        self.methods = QCheckBox(ui("附上本课方法、备注与偏好", "Include course methods, notes and preferences"))
        self.methods.setToolTip(ui("勾选后附上本课方法、备注、排除项和偏好文字。"
                                   "取消勾选后，原题已有的制卡语言代码仍随题交接。已连接的助手仍可读取全局偏好。",
            "Include course methods, notes, exclusions and preference text. The original question’s language codes "
            "are shared even if unchecked. A connected assistant can still read general preferences."))
        self.methods.setAccessibleDescription(self.methods.toolTip())
        self.methods.setChecked(bool(self.view.get("course") and self.view.get("has_methods")))
        self.media = QCheckBox(ui("附上整张随卡图（读图需要）", "Include full card image for graph questions"))
        self.discover = QCheckBox(ui("允许本次连接直接找到这道题", "Let this connection find the question directly"))
        self.expiry = label("", "accent")
        for widget in (self.head, self.source, self.detail, self.concern, self.intent, self.scope, self.methods,
                       self.media, self.discover, self.expiry):
            layout.addWidget(widget)
        layout.addStretch()

    def _intent_changed(self):
        text = self.concern.text()
        self._allow_suggestions(text)
        for button, (label_text, prompt) in zip(self.presets, self._suggestions):
            selected = text == prompt or text == self._combined and text.endswith(prompt)
            button.setCheckable(True)
            button.setChecked(selected)
            button.setText(("＋ " if self._prefix and not selected and self.intent.isEnabled() else "") + label_text)
            button.setToolTip((ui("保留你的疑问，再加上这句要求。", "Keep your question and add this request. ") if self._prefix else "") + prompt)

    def _allow_suggestions(self, text):
        exact = any(text == p for _, p in self._suggestions)
        if exact or not text.strip():
            self._prefix = self._combined = ""
        elif text != getattr(self, "_combined", ""):
            self._prefix = text
            self._combined = ""
        # Never replace custom wording. A manually edited preset has become
        # the learner's own request and might conflict with a second preset.
        fits = all(len(self._prefix) + 1 + len(p) <= 300 for _, p in self._suggestions)
        self.intent.setEnabled(fits and not any(p in self._prefix for _, p in self._suggestions))

    def _suggest(self, text):
        if self.busy or self.closed or not self.intent.isEnabled():
            return
        if self.view["state"] not in ("local", "failed"):
            return
        prefix = getattr(self, "_prefix", "")
        self._combined = (prefix + "\n" if prefix else "") + text
        self.concern.setText(self._combined)
        self.concern.setCursorPosition(0)
        self.concern.setFocus()

    def _remove_original(self):
        self.measure.stop()
        if self.original_view:
            self.original_view.dispose()
            self.original_view.hide()
            self.original_view.deleteLater()
            self.original_view = None

    def _measure(self):
        display = self.original_view
        if self.practice:
            self._fit_question()
            return
        if not display or not display.ready or self.closed:
            return

        def height(px):
            if display is self.original_view and not self.closed and not sip.isdeleted(display) and px:
                display.setFixedHeight(min(232, max(48, int(px) + 6)))

        display.web.evalWithCallback("document.querySelector('.original-front')?.offsetHeight", height)

    def _schedule_fit(self, *_):
        if not self.closed and self.practice:
            self.measure.start(35)

    def _fit_question(self):
        # Only constrain short text. Let figures and long/custom faces scroll
        # in the full available space, just like an ordinary trial.
        view = self.practice
        if self.closed or not view.ready:
            return
        if self.view.get("has_image") or self.response.isHidden():
            view.setMaximumHeight(16777215)
            return
        stamp = (view.width(), self.back)

        def fit(size):
            if (self.closed or view is not self.practice or sip.isdeleted(view) or not view.ready
                    or self.response.isHidden() or stamp != (view.width(), self.back)):
                return
            cap = max(88, round(size)+14) if isinstance(size, (int, float)) and size > 0 else 16777215
            if abs(view.maximumHeight() - cap) > 3:
                view.setMaximumHeight(cap)

        view.web.evalWithCallback("""(() => {
          const page = document.querySelector('main.af-studio-face[data-render="ready"]');
          if (!page || page.querySelector('img')) return 0;
          return page.getBoundingClientRect().height * (window.devicePixelRatio / %s);
        })()""" % view.web.devicePixelRatioF(), fit)

    def _toggle_mine(self):
        if not self.back or not self.response.text():
            return
        self.response.setVisible(self.response.isHidden())
        self._answer_heading()
        self._schedule_fit()

    def _answer_heading(self):
        self.mine.setVisible(bool(self.back and self.response.text()))
        if self.back:
            self.mine.setText(("▸  " if self.response.isHidden() else "▾  ") + ui("我的回答", "My answer"))
            self.mine.setAccessibleName(ui("展开我的回答", "Show my answer") if self.response.isHidden()
                                        else ui("收起我的回答", "Hide my answer"))

    def _original(self, text):
        # Only the source question. Discard this webview before the new
        # practice begins, including its old DOM and accessibility tree.
        if self.original_view and text == self.head.text():
            return
        self._remove_original()
        self.head.setText(text)
        self.head.show()
        if r"\(" not in text and r"\[" not in text:
            return
        display = self.original_view = PracticeView(self.page)
        display.setFixedHeight(100)
        self.form_layout.insertWidget(0, display)
        self.head.hide()

        def fallback(_error):
            if display is self.original_view and not self.closed:
                self.head.show()
                self._remove_original()

        display.loaded.connect(self._measure)
        display.failed.connect(fallback)
        display._render('<style>.original-front {font:600 23px/1.7 var(--af-font);'
                        'white-space:pre-wrap;overflow-wrap:anywhere;text-wrap:pretty}'
                        '.original-front mjx-container {max-width:100%;overflow:auto}</style>'
                        '<div class="original-front">' + highlight(text, text) + '</div>')

    def _mask_source(self, hide):
        """Never replace the learner's current item or steal focus on a late reply."""
        ident = self.view.get("item_id")
        origin = self.owner.windows.get(self.view.get("task_id")) if hide and ident else self.masking
        if not origin or sip.isdeleted(origin) or not hasattr(origin, "masked_by") or origin._closed:
            return
        if hide:
            self.masking = origin
            origin.masked_by[ident] = self
        else:
            self.masking = None
            if origin.masked_by.get(ident) is not self:
                return
            del origin.masked_by[ident]
        origin._sync()

    def _dispose(self, *_):
        self._mask_source(False)
        self.closed = True
        self.clock.stop()
        self._remove_original()
        if self.practice:
            self.practice.dispose()
        if self.origin and not sip.isdeleted(self.origin) and self.origin.isVisible():
            self.origin.raise_()
            self.origin.activateWindow()

    def _theme(self, dark):
        self.setStyleSheet(qt_style(dark))
        if self.practice:
            self.practice.set_dark(dark)
        if self.original_view:
            self.original_view.set_dark(dark)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        wide = self.width() >= 1010
        self.navigation.setVisible(self.rail.isHidden())
        self.replace.setVisible(self.back and self.width() >= 650)
        if self.back and self.view.get("state") == "ready":
            self.other.setVisible(self.width() >= 650)
        elif (self.practice and not self.back and not self.busy and self.view.get("state") == "ready"
              and not self._response_chosen and not self.response.text() and not self.response.hasFocus()):
            self.response.setVisible(self._response_space())
            self._practice_actions()
        pad = 44 if wide else 18
        self.body.setContentsMargins(pad, 24 if wide else 12, pad, 32 if wide else 16)
        self.main.setMinimumWidth(144 if wide else 0)
        short = self.height() < 630 or self.width() < 540
        self.heading.setVisible(self.width() >= 465)
        self.controls.setSpacing(3 if self.width() < 550 else 9)
        self.response.setFixedHeight(64 if short else 92)
        self.form_layout.setSpacing(8 if short else 12)
        self.form_layout.setContentsMargins(0, 6 if short else 12, 6, 8)
        self.column.setSpacing(8 if short else 14)
        self.concern.setFixedHeight(106 if self.width() < 560 and self.height() >= 595 else 82)
        if self.original_view:
            self.measure.start(120)
        else:
            self._schedule_fit()

    def _navigate(self, action):
        if action in ("trial", "keep"):
            self.reject()
            if self.origin and action == "keep":
                self.origin.set_mode("keep")
            elif not self.origin:
                navigate_host("home", self.parentWidget())
        elif action != "methods" or self.back:
            if action == "home":
                self.reject()
                navigate_host(action, self.parentWidget())
                return
            navigate_host(action, self)

    def _connection(self):
        return self.owner.session, self.owner._scope_version, bool(self.owner.bridge)

    def _show(self, view):
        self.clock.stop()
        editing = self.view["state"] in ("local", "failed")
        self.view = view
        self.lesson = getattr(self.owner, "fixed_lesson", None)
        self.fixed = bool(self.lesson and self.lesson.supports(view))
        self.connection = self._connection()
        self.deck_needed = view["origin"] == "review" and self.owner.allowed_deck != view["deck_id"]
        state = view["state"]
        ready = state == "ready"
        self._mask_source(ready and not self.back)
        shared = state == "shared"
        form = state in ("local", "failed")
        fallback = ui("复习卡", "Review card") if view["origin"] == "review" else ui("试学草稿", "Trial draft")
        self.course.setText(view["course"] or view.get("deck_name") or fallback)
        self.course.setToolTip(self.course.text())
        stage = ui("正式复习", "Anki review") if view["origin"] == "review" else ui("试学草稿", "Trial draft")
        self.context.setText((stage if form else ui("临时练习", "Practice")) + ui(" · 不计分", " · Ungraded"))
        if getattr(self.lesson, "dynamic", False):
            self.setWindowTitle(ui("隔离课程 · 换一道 · 本机出题", "Practice course · Offline variation"))
            self.context.setText(ui("本机出题 · 不计分", "Offline practice · Ungraded"))
        elif self.lesson:
            self.setWindowTitle(ui("12·26 临时库 · 换一道 · 离线固定题", "12·26 test collection · Try another · Offline example"))
            self.context.setText(ui("离线固定题 · 不计分", "Offline example · Ungraded"))
        if not form:
            self._remove_original()
            self.concern.clear()
            self.head.show()
        self.rail.set_methods_visible(ready and self.back)
        self.replace.setVisible(ready and self.back and self.width() >= 650)
        self.page.setMaximumWidth(1100 if ready and view.get("has_image") else 800)
        self.scroll.setVisible(not ready)
        if ready:
            self.head.clear()
            self.detail.clear()
            self.source.clear()
            self.expiry.clear()
            self.concern.clear()
            if not self.practice:
                self.response.clear()
                self.response.setReadOnly(False)
                self._response_chosen = False
                self.response.setVisible(self._response_space())
                self.practice = PracticeView(self.page)
                self.column.insertWidget(self.column.indexOf(self.scroll), self.practice, 1)
                self.practice.web.page().contentsSizeChanged.connect(self._schedule_fit)
                self.practice.loaded.connect(self._loaded)
                self.practice.failed.connect(self._error)
                self.practice.display(view["item"], explanation=view.get("explanation", ""))
            self._practice_actions()
            return
        if self.practice:
            self.practice.dispose()
            self.practice.hide()
            self.practice.deleteLater()
            self.practice = None
            self.back = False
            self.response.clear()
            self.response.setReadOnly(False)
            self.response.hide()
            self.mine.hide()
        self.concern.setVisible(form)
        self.intent.setVisible(form)
        self.source.hide()
        if form or shared:
            deck = view["deck_name"]
            self.source.setText(ui("牌组  ", "Deck  ") + deck)
            self.source.setVisible(deck != self.course.text())
            self.course.setToolTip(f"{self.course.text()} · {deck}\n{neutral_reference(view)}"
                                   if deck != self.course.text() else deck + "\n" + neutral_reference(view))
        self.expiry.setVisible(shared)
        self.scope.setVisible(form)
        options = form and not self.deck_needed and bool(self.owner.bridge)
        self.methods.setVisible(options and view.get("has_methods", False))
        self.media.setVisible(options and view["has_image"])
        self.discover.setVisible(options)
        if form:
            # The form already owns its text, including an intentional empty
            # string. Restore the saved request only on return from handoff.
            if not editing:
                self.concern.setText(view.get("concern", ""))
            self._original(view["original"]["front"])
            if self.lesson:
                for field in (self.intent, self.concern, self.scope, self.source,
                              self.methods, self.media, self.discover):
                    field.hide()
                self.detail.setVisible(not self.fixed)
                if self.fixed:
                    self.detail.clear()
                    self._buttons(ui("只改一处", "One change"), ui("换个情境", "New context"))
                else:
                    if getattr(self.lesson, "dynamic", False):
                        self.detail.setText(ui("这道题无法直接变式。可回到工作台再出一题。",
                                               "Return to Home to generate a new exercise."))
                    else:
                        self.detail.setText(ui("这道题没有配套的固定练习。安装版可把你选的题交给助手。",
                            "No offline example for this card. The installed version can share a question with your assistant."))
                    self._buttons(ui("返回", "Back"))
                return
            self.detail.setText(view.get("reason", ""))
            self.detail.setVisible(bool(view.get("reason")))
            self.scope.setText(ui("本次 10 分钟　目标、问答、依据、疑问和已有语种代码\n本机连接　全局偏好仍可读取",
                "For 10 min   Goal, Q&A, evidence, concern and any language codes\nConnection   General preferences remain readable"))
            if not self.owner.bridge:
                self.scope.setText(ui("尚未连接助手。可先保存在本机，稍后从工作台继续。", "No assistant connected. Save locally and resume from Home later."))
            elif self.deck_needed:
                self.scope.setText(ui("请先允许查询这个牌组的旧卡，再决定交接范围。",
                    "Allow access to existing cards in this deck first, then choose what to share."))
            self._buttons(ui("连接助手", "Connect") if not self.owner.bridge else ui("旧卡权限", "Deck access") if self.deck_needed else ui("授权并交接", "Allow and share"),
                          ui("保存并返回", "Save and return"))
            return
        self.detail.show()
        if shared:
            self.head.setText(ui("助手已取题", "Assistant retrieved question") if view.get("read") else ui("等待助手接手", "Waiting for assistant"))
            handoff = view["handoff"]
            remaining = datetime.fromisoformat(handoff["expires_at"]).timestamp() - datetime.now().timestamp()
            self.clock.start(max(100, int(remaining * 1000) + 1))
            scope = [ui("题目、答案、依据和已有语种代码", "question, answer, evidence and any language codes")]
            if view.get("media"):
                scope.append(ui("整张随卡图", "full card image"))
            if view.get("methods"):
                scope.append(ui("方法、备注、偏好与排除项", "methods, notes, preferences and exclusions"))
            if handoff["discover"]:
                scope.append(ui("本次连接可发现", "visible to this connection"))
            next_step = (ui("可先做别的题，从工作台回来。", "You can continue studying and return from Home.") if view.get("read") or handoff["discover"]
                         else ui("把下方指令发给正在学习的助手。", "Send the prompt below to the assistant you are using."))
            self.detail.setText(next_step + ui("\n本次开放", "\nShared for this request: ") + ui("、", ", ").join(scope) + ui("。", "."))
            self.expiry.setText(deadline(handoff))
            self._buttons(ui("复制交接指令", "Copy prompt"), ui("撤回授权", "Revoke access"))
        elif state == "done":
            kept = bool(view.get("result_task_id"))
            self.head.setText(ui("已送去核对", "Sent for review") if kept else ui("练习已结束", "Practice complete"))
            self.detail.setText(ui("已存为草稿。请勾选要保留的笔记，再确认写入。", "Draft saved. Select the notes to keep and confirm before writing.") if kept else ui("没有新增卡片或评分。", "No cards or ratings added."))
            self._buttons(ui("查看待审", "View draft") if kept else ui("完成", "Done"))
        else:
            self.head.setText(ui("原题或材料已变化", "Original or material changed") if state == "changed" else ui("已取消", "Cancelled"))
            self.detail.setText(view.get("reason") or ui("这次请求不会再接收回稿。", "This request no longer accepts responses."))
            self._buttons(ui("返回", "Back"))

    def _buttons(self, main, other=""):
        self.main.setText(main)
        self.main.setEnabled(True)
        self.other.setText(other)
        self.other.setEnabled(True)
        self.other.setVisible(bool(other))
        self.leave.setVisible(main not in (ui("完成", "Done"), ui("返回", "Back")))

    def _loaded(self):
        if self.practice and not self.closed:
            self._sync_ready()
            self._schedule_fit()
            if not self.back and self.isActiveWindow() and not self.response.hasFocus():
                self.main.setFocus()

    def _response_space(self):
        return self.height() >= 565 and not (self.view.get("has_image") and self.width() < 780)

    def _practice_actions(self):
        if self.back:
            self.context.setText(ui("临时练习 · 未写入", "Practice · Unsaved"))
            self._buttons(ui("旧卡权限", "Deck access") if self.deck_needed else ui("加入待审", "Add to drafts"), ui("结束练习", "End practice"))
            self.other.setVisible(self.width() >= 650)
        else:
            self._buttons(ui("显示答案", "Show answer"), ui("写下试答", "Type answer") if self.response.isHidden() else ui("收起试答", "Hide answer box"))
        self._answer_heading()
        self._schedule_fit()
        self._sync_ready()
        if not self.back and not self.response.isHidden():
            QWidget.setTabOrder(self.response, self.main)

    def _sync_ready(self):
        ready = self.practice.ready and not self.busy and not self.closed
        self.main.setEnabled(ready)
        self.other.setEnabled(ready)
        self.replace.setEnabled(ready)

    def _settings(self):
        self.owner.show_tasks()
        manager = self.owner.manager
        manager.tabs.setCurrentIndex(1)
        (manager.scope if self.owner.bridge and self.deck_needed else manager.toggle).setFocus()
        manager.activateWindow()

    def _primary(self):
        if self.busy or self.closed:
            return
        state = self.view["state"]
        if state == "ready":
            if not self.practice.ready:
                return
            if not self.back:
                self.back = True
                self._mask_source(False)
                self.replace.setVisible(self.width() >= 650)
                self.response.setVisible(bool(self.response.text()))
                self.response.setReadOnly(True)
                self.response.verticalScrollBar().setValue(0)
                self.practice.setMaximumHeight(16777215)
                self.rail.set_methods_visible(True)
                self.practice.set_back(True)
                self._practice_actions()
                self.main.clearFocus()
            elif self.deck_needed:
                self._settings()
            else:
                self._run("keep")
        elif state in ("local", "failed"):
            if self.lesson:
                if self.fixed:
                    self._run("fixed", index=0)
                else:
                    self.reject()
                return
            if not self._within_limit():
                return
            if self.connection != self._connection():
                self.refresh()
            elif not self.owner.bridge or self.deck_needed:
                self._settings()
            else:
                self._run("share", concern=self.concern.text(), discover=self.discover.isChecked(),
                          methods=self.methods.isVisible() and self.methods.isChecked(),
                          method_preview=self.view.get("method_preview"),
                          media=self.media.isVisible() and self.media.isChecked())
        elif state == "shared":
            handoff = self.view["handoff"]
            if (self.connection != self._connection() or
                    datetime.fromisoformat(handoff["expires_at"]).timestamp() <= datetime.now().timestamp()):
                self.refresh()
                return
            QApplication.clipboard().setText(
                ui(f'请用 AnkiForge 接手换一道，短码 {handoff["code"]}。'
                '先看这次的原题和获准方法，只回一题临时自测。依据不足请说明。',
                    f"Use AnkiForge to pick up practice code {handoff['code']}. Check the original question and permitted methods, then return one temporary practice question. Flag insufficient evidence."))
            self.main.setText(ui("已复制，未发送", "Copied, not sent"))
        elif self.view.get("result_task_id"):
            self._open_result()
        else:
            self.accept()

    def _within_limit(self):
        if len(self.concern.text()) <= 300:
            return True
        self._error(ui("要求超过 300 字，请缩短后再试。", "Shorten your request to 300 characters or fewer."))
        self.concern.setFocus()
        return False

    def _secondary(self):
        state = self.view["state"]
        if state == "ready" and not self.back:
            self._response_chosen = True
            self.response.setVisible(self.response.isHidden())
            if self.response.isVisible():
                self.response.setFocus()
            self._practice_actions()
        elif state == "ready":
            menu = QMenu(self)
            self._finish_options(menu)
            self._popup(menu, self.other)
        elif state == "shared":
            self._run("revoke")
        elif self.fixed:
            self._run("fixed", index=1)
        elif self._within_limit():
            self._run("save", concern=self.concern.text())

    def _popup(self, menu, source):
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        menu.popup(source.mapToGlobal(source.rect().bottomLeft()))

    def _finish_options(self, menu):
        for text, outcome in ((ui("这次会了", "Got it"), "understood"),
                              (ui("暴露了误解", "Found a misconception"), "mistake"),
                              (ui("直接结束", "Finish now"), "skip")):
            menu.addAction(text, lambda checked=False, value=outcome: self._run("finish", outcome=value))

    def _menu(self):
        menu = QMenu(self)
        if self.back and self.practice.ready and self.replace.isHidden():
            menu.addAction(ui("改原题…", "Edit original…"), self._compare)
            if self.other.isHidden():
                self._finish_options(menu.addMenu(ui("结束练习", "End practice")))
            menu.addSeparator()
        menu.addAction(ui("刷新进度", "Refresh status"), self.refresh)
        if self.view["state"] in ("local", "shared", "failed", "ready", "changed"):
            menu.addAction(ui("取消本次练习", "Cancel practice"), lambda: self._run("cancel"))
        menu.addAction(ui("删除本地记录…", "Delete local record…"), self._delete)
        self._popup(menu, self.more)

    def _delete(self):
        confirm_delete(self, self.view, lambda: self._run("delete"))

    def _compare(self):
        if self.deck_needed:
            self._settings()
            return
        if not self.back or not self.practice.ready or not self.view.get("can_replace"):
            self._error(ui("原题当前不支持替换。可将独立考点加入待审。",
                "This original cannot be replaced. You can add a separate question to drafts."))
            return
        view = self.view
        from .variation_compare import ComparisonDialog
        draft = view["origin"] == "draft"
        fields = [(name, (view["original"][k], view["item"][k]))
                  for k, name in (("front", ui("题面", "Prompt")), ("back", ui("答案", "Answer")))
                  if view["original"][k] != view["item"][k]]
        if view.get("previous_marks"):
            fields.append((ui("读图标记", "Image markers"), (ui(f'原题定位框 {view["previous_marks"]} 处', f"Original markers: {view['previous_marks']}"), ui("移除旧定位框，保留原图和练习区", "Remove old markers. Keep the image and practice area."))))
        dialog = ComparisonDialog(
            self, ui("修改原草稿", "Edit original draft") if draft else ui("提出旧卡修订", "Suggest a revision"), (ui("原稿", "Before"), ui("改后", "After")), fields,
            warning=ui("本题已有修订。请确认要替换下面的内容。", "This question already has edits. Check the content you will replace.") if view.get("prior_edit") else "",
            summary=ui("取消勾选，只改以下字段。其余内容保持原样。",
                "Clear selection and change only the fields below. Other fields stay unchanged."),
            confirm=ui("更新草稿", "Update draft") if draft else ui("送去核对", "Submit for review"))

        def apply():
            current = self.owner.windows.get(view.get("task_id"))
            if (view["updated"] != self.view["updated"] or not self.back or
                    (draft and current and not sip.isdeleted(current) and
                    (current._busy or current._changes() or current._incoming or current._conflicts))):
                self._error(ui("原题有更改，请回原题处理后再试。", "The original changed. Return to it before trying again."))
                return
            self._run("replace")

        dialog.accepted.connect(apply)
        dialog.open()

    def _open_result(self):
        ident = self.view["result_task_id"]
        self._lock(True)

        def present(task):
            if not self.closed and not sip.isdeleted(self):
                self.accept()
                self.owner.present(task)

        self.owner.run(lambda s: s.request(dict(op="open", session=s.session, id=ident)), present, self._failed)

    def _error(self, message):
        if not self.closed and not sip.isdeleted(self):
            self.error.setText(message)
            self.error.show()

    def _failed(self, message):
        if not self.closed and not sip.isdeleted(self):
            self._lock(False)
            self._error(message)

    def _lock(self, busy, *, reading=False):
        self.busy = busy
        if reading:
            # A status read must not disable the editor or cancel the IME.
            return
        self.more.setEnabled(not busy)
        self.page.setEnabled(not busy)
        if busy:
            self.error.hide()

    def refresh(self):
        if self.busy:
            self.pending = True
        elif not self.closed:
            self._run("get")

    def _run(self, action, **kwargs):
        if self.closed or self.busy:
            return
        if action in ("share", "revoke", "delete", "cancel", "replace"):
            # Discard outstanding reads issued against a previous grant.
            self.owner.project_epoch += 1
        self._lock(True, reading=action == "get")
        ident = self.view["id"]
        connection = self._connection()

        def operation(service):
            if action == "fixed":
                return self.lesson.open(service, ident, kwargs["index"])
            if action == "share" and (service.session, service.feedback_epoch, True) != connection:
                raise Problem(ui("连接或权限已变，请重新确认。", "Connection or permissions changed. Check again."))
            return local_view(service, action, id=ident, **kwargs)

        def done(view):
            if action != "get":
                self.owner.learning_changed()
                refresh_history(self.owner)
            if self.closed or sip.isdeleted(self):
                return
            self._lock(False)
            if action in ("save", "delete", "finish"):
                self.accept()
                return
            if action == "revoke" or connection != self.connection:
                for option in (self.methods, self.media, self.discover):
                    option.setChecked(False)
                if action != "revoke" and self.view["state"] in ("local", "failed"):
                    self.methods.setChecked(bool(view.get("course") and view.get("has_methods")))
            self._show(view)
            if action in ("keep", "replace") and view.get("result_task_id"):
                self._open_result()
            elif self.pending or connection != self._connection():
                self.pending = False
                self.refresh()

        self.owner.run(operation, done, self._failed)

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Space, Qt.Key.Key_Return, Qt.Key.Key_Enter):
            focus = self.focusWidget()
            if not event.isAutoRepeat() and not event.modifiers():
                if isinstance(focus, QAbstractButton):
                    focus.click()
                elif self.practice and not self.back and self.main.isEnabled() and not isinstance(focus, (QLineEdit, QPlainTextEdit)):
                    self.main.click()
            event.accept()
        else:
            super().keyPressEvent(event)
