"""Opt-in feedback for the current note or a small explicit browser selection."""
from __future__ import annotations

from .ui_locale import preference_label, ui
import time
import json
import secrets
from dataclasses import dataclass

from aqt import mw
from aqt.qt import (QApplication, QCheckBox, QComboBox, QDialog, QPlainTextEdit,
                    QTimer, QVBoxLayout, Qt, sip)

from ..agent import feedback
from .agent_controller import active
from .learning_handoff import deadline, short_prompt
from .learning_theme import dark_mode, qt_style
from .learning_widgets import button, label, row
from .reading import brand, frame
from .native import card_html

_REGISTERED = []
_ACTION = "AnkiForge · 改进原卡…"
_SUGGESTIONS = {
    "题意不清": "把对象与范围写进题面，让问题脱离原文也能理解。",
    "答案太长": "先给简短结论，保留必要条件，把例子和说明移入补充。",
    "条件遗漏": "保留结论成立的必要条件，特别核对时间起点、对象和范围。",
    "依据过时": "注意材料的日期与适用版本，未能核实的地方标明待确认。",
    "难度不合适": "根据已掌握的前置知识调整提问难度，同时保留必要事实。",
}


def register(gui_hooks):
    if gui_hooks in _REGISTERED:
        return
    for name, callback in (("browser_will_show_context_menu", _browser),
                           ("reviewer_will_show_context_menu", _reviewer),
                           ("card_will_show", card_html),
                           ("reviewer_did_show_answer", _on_answer),
                           ("reviewer_did_show_question", _clear),
                           ("reviewer_will_end", _clear),
                           ("webview_did_receive_js_message", _command)):
        hook = getattr(gui_hooks, name, None)
        if hook is not None:
            hook.append(callback)
    _REGISTERED.append(gui_hooks)


def _browser(browser, menu):
    action = menu.addAction(ui(_ACTION, "AnkiForge · Improve original card…"))
    action.triggered.connect(lambda: FeedbackDialog(browser, list(browser.selected_notes())).show())


def _reviewer(reviewer, menu):
    if reviewer.card:
        request = getattr(reviewer, "_af_later", None)
        if request and request.current():
            item = menu.addAction("AnkiForge · " + request.label())
            item.setEnabled(not request.busy)
            token = request.token
            item.triggered.connect(lambda: request.act(token))
        nid = reviewer.card.nid
        action = menu.addAction(ui(_ACTION, "AnkiForge · Improve original card…"))
        action.triggered.connect(lambda: FeedbackDialog(mw, [nid]).show())


_PREFIX = "ankiforge-ai:later:"
_REMOVE = 'window.afLaterResize?.disconnect(); document.querySelector("#af-later")?.remove();'
_SHOW = """
((command,label) => {
  const edit = document.querySelector("#innertable .stat > button");
  const middle = document.querySelector("#middle");
  if (!edit || !middle || document.dir === "rtl") return;
  const btn = document.createElement("button");
  btn.id = "af-later";
  btn.textContent = label;
  btn.style.cssText = "position:fixed;margin:0;white-space:nowrap;box-shadow:none;border:0;" +
    "background:#f5e6db;color:#963c1b;border-radius:8px;padding-inline:12px;font-weight:600";
  if (document.querySelector(".nightMode,.night_mode")) {
    btn.style.background = "#442f25";
    btn.style.color = "#ffbc90";
  }
  btn.onmousedown = e => e.preventDefault();
  btn.onclick = () => { btn.disabled = true; pycmd(command); };
  document.body.append(btn);
  const layout = () => {
    const box = edit.getBoundingClientRect();
    btn.style.top = box.top + "px";
    btn.style.left = box.right + 12 + "px";
    const grading = middle.querySelector("button")?.getBoundingClientRect();
    btn.style.visibility = grading && innerWidth >= 780 &&
        box.right + btn.offsetWidth + 28 < grading.left ? "visible" : "hidden";
  };
  window.afLaterResize = new ResizeObserver(layout);
  window.afLaterResize.observe(middle);
  layout();
})(%s,%s)
"""


@dataclass
class _Later:
    collection: object
    card: object
    ident: str = ""
    undo_stamp: int = 0
    token: str = ""
    busy: bool = False

    def current(self):
        r = mw.reviewer
        return (mw.col is self.collection and mw.state == "review" and r.state == "answer"
                and r.card is self.card and getattr(r, "_af_later", None) is self)

    def label(self):
        return ui("撤回稍后再练", "Undo practice later") if self.ident else ui("稍后再练", "Practice later")

    def render(self, visible=None):
        self.token = secrets.token_hex(16)
        if visible is None:
            from .native import options
            try:
                visible = options()["review"]
            except Exception:
                visible = False
        if not visible:
            _bottom(_REMOVE)
            return
        _bottom(_REMOVE + _SHOW % (json.dumps(_PREFIX + self.token), json.dumps(self.label())))

    def act(self, token):
        if token != self.token or self.busy or not self.current():
            return
        self.busy = True
        undo = bool(self.ident)

        def done(view):
            if not self.current():
                return
            self.busy = False
            self.undo_stamp = 0 if undo else view.get("undo_stamp", 0)
            self.ident = view["id"] if self.undo_stamp else ""
            self.render()
            if (undo and not view) or (not undo and not self.undo_stamp):
                from aqt.utils import tooltip
                tooltip(ui("练习已更新，请在练习记录中处理。", "Practice updated. Open practice history to continue.") if undo else ui("已在练习记录中。", "Already in practice history."), parent=mw)

        def failed(message):
            if self.current():
                from aqt.utils import tooltip
                self.busy = False
                self.render()
                tooltip(message, parent=mw)

        try:
            from .variation import defer_review, undo_review
            if undo:
                undo_review(active(), self.ident, self.undo_stamp, done, failed)
            else:
                defer_review(active(), self.card.id, done, failed)
        except Exception:
            failed(ui("未能保存，请从更多菜单重试。", "Could not save. Retry from the More menu."))


def _bottom(js):
    try:
        mw.reviewer.bottom.web.eval(js)
    except (AttributeError, RuntimeError):
        pass  # Older builds still have the native More menu.


def _clear(*_):
    if getattr(mw.reviewer, "_af_later", None):
        mw.reviewer._af_later = None
        _bottom(_REMOVE)


def _on_answer(card):
    request = mw.reviewer._af_later = _Later(mw.col, card)
    request.render()


def _command(handled, message, context):
    if not message.startswith(_PREFIX) or handled[0]:
        return handled
    # The card WebView is untrusted. Only the separate Anki footer may act.
    if getattr(context, "reviewer", None) is mw.reviewer:
        request = getattr(mw.reviewer, "_af_later", None)
        if request:
            request.act(message[len(_PREFIX):])
    return (True, None)


def _prompt(ident):
    return (ui(f"请用 AnkiForge 读取改进请求 {ident}（project 的 feedback 操作）。"
            "只修改反馈涉及的字段，保留助记、来源和卡数，明确未核实之处。"
            "提交原位修改草稿时带上上述 feedback 编号及原笔记版本，等我在 Anki 里确认。",
        f"Use AnkiForge to read improvement request {ident} via project feedback. Only edit fields covered by feedback. Keep mnemonics, sources and card counts. Flag unverified details. Include the feedback ID and original note version with the in-place revision draft and wait for my confirmation in Anki."))


class FeedbackDialog(QDialog):
    def __init__(self, parent, ids):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setWindowTitle(ui("AnkiForge · 改进原卡", "AnkiForge · Improve original card"))
        self.setStyleSheet(qt_style(dark_mode()))
        self.owner, self.ids = active(), ids
        self.ticket = self.versions = self.scope = None
        self.busy = False
        self.resize(570, 544)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(11)
        self.settings = button(ui("连接与授权", "Connection and access"), self._settings, "ghost")
        layout.addLayout(row(brand(), label(ui("改进原卡", "Improve original card"), "title", wrap=False), None, self.settings))
        paper = frame("paper")
        body = QVBoxLayout(paper)
        body.setContentsMargins(18, 15, 18, 16)
        body.setSpacing(8)
        layout.addWidget(paper)
        self.selection = label(ui(f"已选 {len(ids)} 条笔记", f"Notes selected {len(ids)}"), "eyebrow")
        self.front = label("", "heading")
        self.notice = label("", "muted")
        for w in (self.selection, self.front, self.notice):
            body.addWidget(w)

        self.reason = QComboBox()
        self.reason.setAccessibleName(ui("反馈类型", "Feedback type"))
        for reason in feedback.REASONS:
            self.reason.addItem(preference_label("feedback", reason, reason), reason)
        self.preference = button(ui("建议偏好…", "Suggest preference…"), self._preference, "quiet")
        self.preference.setToolTip(ui("仅在你选择范围并保存后生效。", "Only takes effect after you choose the scope and save."))
        self.reason.currentIndexChanged.connect(
            lambda _: self.preference.setEnabled(self.reason.currentData() in _SUGGESTIONS))
        layout.addLayout(row(label(ui("想改哪里", "What to improve"), "lead", wrap=False), (self.reason, 1), self.preference))
        self.note = QPlainTextEdit()
        self.note.setAccessibleName(ui("具体建议", "Specific feedback"))
        self.note.setPlaceholderText(ui("可选，最多 300 字。例如“我总把计时起点记错，请补上条件。”",
            "Optional, up to 300 characters. For example, I confuse the starting times. Add the missing condition."))
        self.note.setFixedHeight(76)
        layout.addWidget(self.note)
        self.discover = QCheckBox(ui("允许当前连接直接发现请求，发一句话就能接手", "Let this connection discover the request without a code"))
        layout.addWidget(self.discover)
        self.disclosure = label(
            ui("默认凭短码接手，有效 10 分钟。本机同一用户的其他助手也可使用此连接。"
            "所选问答、补充、摘录和反馈可能发给模型服务。图片文件、标签和复习记录不开放。",
                "A short code is required by default and lasts 10 minutes. Other assistants under this system account can use this connection. Selected questions, answers, extras, excerpts and feedback may go to a model provider. Images, tags and review history are excluded."), "muted")
        self.disclosure_text = self.disclosure.text()
        layout.addWidget(self.disclosure)
        self.prompt = QPlainTextEdit(self)
        self.prompt.setReadOnly(True)
        self.prompt.hide()
        self.short = label("", "lead")
        self.short.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.short.hide()
        layout.addWidget(self.short)
        self.status = label(ui("仅用于本次修改。先看差异，确认后原位更新，保留复习历史。",
            "For this revision only. Compare and confirm to update in place. Review history is preserved."), "positive")
        layout.addWidget(self.status)
        layout.addStretch()
        layout.addWidget(frame("hairline"))
        self.cancel = button(ui("关闭", "Close"), self.reject, "quiet")
        self.withdraw = button(ui("撤回请求", "Withdraw"), self._withdraw, "ghost")
        self.full = button(ui("复制完整指令", "Copy full instructions"), lambda: self._copy(True))
        self.withdraw.hide()
        self.full.hide()
        self.next = button(ui("准备修改请求", "Prepare request"), self._advance, "primary")
        layout.addLayout(row(self.withdraw, None, self.cancel, self.full, self.next))
        self.watch = QTimer(self)
        self.watch.timeout.connect(self._state)
        self.watch.start(500)
        self._state()

    def _settings(self):
        self.owner.show_tasks()
        self.owner.manager.tabs.setCurrentIndex(1)
        self.owner.manager.scope.setFocus()

    def _preference(self):
        from .learning_library import LibraryDialog
        LibraryDialog(self, self.owner, reason=_SUGGESTIONS[self.reason.currentData()]).exec()

    def _show_ticket(self, ticket):
        self.ticket = ticket
        self.windows = set(self.owner.windows)
        waiting = bool(ticket)
        self.next.setText(ui("复制短句", "Copy prompt") if waiting else ui("准备修改请求", "Prepare request"))
        self.reason.setEnabled(not waiting)
        self.note.setReadOnly(waiting)
        self.discover.setVisible(not waiting)
        self.preference.setVisible(not waiting)
        for w in (self.short, self.full, self.withdraw):
            w.setVisible(waiting)
        if ticket:
            self.reason.setCurrentIndex(self.reason.findData(ticket["reason"]))
            self.note.setPlainText(ticket["note"])
            self.prompt.setPlainText(_prompt(ticket["id"]))
            h = ticket["handoff"]
            self.short.setText(short_prompt(h))
            self.status.setText(ui("等待助手接手  ·  ", "Waiting for assistant · ") + deadline(h))
            mode = ui("已允许当前连接直接发现请求。", "Discoverable by this connection. ") if h["discover"] else ui("请带短码发送。", "Include the short code. ")
            self.disclosure.setText(mode + ui("关闭后可从同一选择找回。撤回、到期或断开连接后失效。",
                "Reopen with the same selection. Access ends on withdrawal, expiry or disconnection."))
        else:
            self.discover.setChecked(False)
            self.prompt.clear()
            self.short.clear()
            self.disclosure.setText(self.disclosure_text)

    def _state(self):
        owner = self.owner
        if owner.stopped.is_set() or owner.col is not mw.col:
            self.reject()
            return
        stamp = owner.session, owner._scope_version, bool(owner.bridge)
        if self.busy:
            return
        if self.ticket:
            if stamp != self.scope:
                self.reject()
                return
            if time.time() >= self.ticket["expires_at"]:
                self._refresh(ui("请求已到期。请核对后重新发起。", "Request expired. Check and share again."))
            elif self.windows != set(owner.windows):
                self._refresh(ui("原请求已结束。若已收到修改，请在草稿中核对。", "Previous request ended. Check drafts for returned edits."))
            return
        if stamp == self.scope:
            return
        self.scope = stamp
        self.versions = None
        self.front.clear()
        self.next.setEnabled(False)
        if not owner.bridge or not owner.allowed_deck:
            self.notice.setText(ui("请先启用本机连接，选择允许查询的牌组。返回这里后可继续。",
                "Enable the local connection, choose an allowed deck and return here."))
            return
        self.notice.setText(ui("正在核对选中笔记…", "Checking selected notes…"))

        def loaded(info):
            if sip.isdeleted(self) or stamp != self.scope:
                return
            if isinstance(info, str):
                self.notice.setText(info)
                self.next.setEnabled(True)
                self.next.setText(ui("重新核对", "Check again"))
                return
            self.versions = info["versions"]
            self.selection.setText(ui(f'已选 {len(self.ids)} 条笔记  ·  涉及 {info["cards"]} 张卡',
                f"Selected notes {len(self.ids)} · Affected cards {info['cards']}"))
            self.front.setText("\n".join(" ".join(t.split())[:80] for t in info["fronts"][:2])
                               + (ui(f"  等 {len(self.ids)} 条", f"  ·  {len(self.ids)} total") if len(self.ids) > 2 else ""))
            missing = len(self.ids) - info["excerpts"]
            self.notice.setText(ui(f"有 {missing} 条缺少文字依据，请核对原件。", f"Notes without text evidence: {missing}. Check the originals.") if missing else ui("附有文字摘录，未重新核实原件。", "Excerpts included. Originals have not been rechecked."))
            self._show_ticket(info["ticket"])
            self.next.setEnabled(True)

        owner.run(lambda service: feedback.overview(service, self.ids), loaded, loaded)

    def _refresh(self, message):
        self._show_ticket(None)
        self.status.setText(message)
        self.scope = None
        self._state()

    def _copy(self, full):
        self._state()
        if self.ticket and not self.busy and self.isVisible():
            QApplication.clipboard().setText(self.prompt.toPlainText() if full else self.short.text())
            self.status.setText(ui("已复制，未发送  ·  ", "Copied, not sent · ") + deadline(self.ticket["handoff"]))

    def _withdraw(self):
        if not self.ticket or self.busy:
            return
        ident = self.ticket["id"]
        self.busy = True
        self.next.setEnabled(False)
        self.full.setEnabled(False)
        self.withdraw.setEnabled(False)

        def finished(result):
            if sip.isdeleted(self):
                return
            self.busy = False
            self.full.setEnabled(True)
            self.withdraw.setEnabled(True)
            if isinstance(result, str):
                self._refresh(result)
            elif result:
                self._refresh(ui("已撤回。可调整反馈后重新发起。已取走的内容无法收回。",
                    "Withdrawn. Edit and submit again if needed. Retrieved content cannot be recalled."))
            else:
                self._refresh(ui("原请求已结束。若已收到修改，请在草稿中核对。", "Previous request ended. Check drafts for returned edits."))

        self.owner.run(lambda s: feedback.revoke(s, ident), finished, finished)

    def _advance(self):
        if self.ticket:
            self._copy(False)
            return
        if not self.versions:
            self.scope = None
        self._state()
        if not self.isVisible() or not self.versions or self.busy:
            return
        reason, text = self.reason.currentData(), self.note.toPlainText()
        if len(text.strip()) > 300:
            self.status.setText(ui("具体建议最多 300 字，请缩短后再试。", "Limit feedback to 300 characters."))
            return
        stamp, versions, discover = self.scope, self.versions, self.discover.isChecked()
        self.busy = True
        self.next.setEnabled(False)
        self.reason.setEnabled(False)
        self.note.setReadOnly(True)
        self.discover.setEnabled(False)

        def finished(result):
            if sip.isdeleted(self) or not self.isVisible():
                return
            self.busy = False
            self.discover.setEnabled(True)
            if isinstance(result, str) or stamp != (self.owner.session, self.owner._scope_version, bool(self.owner.bridge)):
                self._refresh(result if isinstance(result, str) else ui("授权已变化，请重新核对。", "Access changed. Check again."))
                return
            self._show_ticket(result)
            self.next.setEnabled(True)

        def issue(service):
            if stamp != (service.session, getattr(service, "feedback_epoch", 0), True):
                return ui("授权已变化，请重新核对。", "Access changed. Check again.")
            return feedback.issue(service, self.ids, reason, text, versions=versions, discover=discover)

        self.owner.run(issue, finished, finished)
