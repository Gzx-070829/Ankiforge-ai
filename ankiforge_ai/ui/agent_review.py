"""User approval surface. Only the native approve button can request a commit."""

from __future__ import annotations

from .ui_locale import problem_text, ui
from collections import Counter
from html import escape
from time import monotonic

from aqt.qt import (
    QApplication, QDialog, QHBoxLayout, QLabel, QMenu, QMessageBox,
    QPushButton, QTabWidget, QTimer, Qt,
    QVBoxLayout, QWidget, sip,
)
from aqt.theme import theme_manager
from aqt.webview import AnkiWebView

from ..agent.edits import choose_local, local_delta, patches, rebase

from .batch_logic import (
    card_receipt, concise_title, content_status, only_checks, request_status, restore, retain, revision, waiting_for_edit,
)
from .batch_panel import BatchPanel
from .learning_widgets import button, label, row
from .reading import frame
from .reading_render import SHOW, STYLE
from .trial import Progress
from .trial_panel import TrialControls
from .learning_theme import dark_mode, html_style, qt_style
from .review_content import (
    _STATUS, item_title as _item_title, preview as _preview, receipt_status,
    assessment_text, structure_change,
)
from . import studio_conflict, studio_edit
from .review_summary import needs_attention, specific_hints

_STATUS_EN = dict(updated="Updated", created="Added", skipped="Skipped", failed="Failed", not_attempted="Not attempted",
                  uncertain="Unverified", pending="Pending")


_CSS = """
body { margin:0; padding:10px; font:16px/1.6 system-ui,sans-serif; overflow-wrap:anywhere;
       background:var(--af-panel) }
article { margin:0 auto; max-width:65rem }
header, .digest, .direction, .side > b { font-family:var(--af-font); color:var(--af-text) }
header { color:var(--af-muted); font-size:14px; padding:2px 10px 7px;
         display:flex; justify-content:space-between; border-bottom:1px solid var(--af-border) }
/* Keep real layout widths and heights for native image/font/readiness checks.
   Switching notes only changes the visible container, never regenerates a card. */
main:not(.inspect-all) > article:not(.current),
main:not(.inspect-all):not(.actual) > article > .native,
main.actual > article > .digest, main.inspect-all > article > .digest {
  visibility:hidden; height:0; overflow:hidden
}
.digest { padding:4px 10px 0; user-select:text }
.topic { font-size:14px; color:var(--af-muted); margin-top:9px }
.question-row { display:flex; align-items:center; gap:15px; padding:15px 0 }
.question-text { flex:1; min-width:0; font-size:21px; font-weight:600; line-height:1.55 }
.thumbnail { background:none; cursor:zoom-in; padding:0; border:0; width:min(31%,175px) }
.thumbnail > img { display:block; max-width:100%; max-height:94px; margin:auto; border-radius:5px }
.digest:has(.proof[open]) .thumbnail { display:none }
.answer-row { display:grid; grid-template-columns:max-content minmax(0,1fr);
              align-items:baseline; gap:16px; padding:12px 15px; margin-bottom:8px;
              background:var(--af-soft); border-radius:var(--af-radius) }
.answer-row > b { color:var(--af-accent); font-size:15px }
.answer-text { font-size:18px; line-height:1.6 }
.answer-list .lead { display:block; margin-top:5px; padding:8px 12px; background:var(--af-soft) }
.answer-list[open] .lead { display:none }
.extra-text { white-space:pre-wrap }
.annotations { padding:6px 0; font-size:15px }
.annotations p { margin:5px 0; white-space:pre-wrap }
.digest summary { cursor:pointer; font-weight:600; padding:5px 0 }
.digest summary:hover { text-decoration:underline }
.digest :is(summary,button,a):focus-visible { outline:2px solid var(--af-accent); outline-offset:1px }
.digest mjx-container:focus-visible { outline:1px dotted var(--af-muted); outline-offset:2px }
.attention, .annotations .hint { background:var(--af-warn-bg); color:var(--af-warn);
          padding:6px 12px; margin:6px 0 12px; border-left:3px solid var(--af-warn) }
.references { display:flex; align-items:baseline; flex-wrap:wrap; gap:0 20px;
              border-top:1px solid var(--af-border); padding:6px 0; margin-top:9px }
.references > details[open] { flex-basis:100%; min-width:0 }
.no-record { padding:4px 0; color:var(--af-muted); font-size:14px }
.proof[open], .agent-record[open] { padding:6px 12px; background:var(--af-bg) }
.image-tools { display:flex; flex-wrap:wrap; gap:8px; margin:6px 0 }
.image-tools button { cursor:pointer; font-size:15px; padding:4px 12px }
.image-view { width:100%; overflow:auto; position:relative }
.image-view.zoomed { max-height:60vh }
.image-canvas { position:relative; margin:auto }
.zoomed .image-canvas { width:200% }
.image-canvas img { width:100%; display:block; height:auto; max-height:none }
.region { position:absolute; outline:3px solid #da5504; box-shadow:0 0 0 5px white;
          box-sizing:border-box; pointer-events:none }
.region b { position:absolute; bottom:100%; left:0; padding:0 5px; color:white;
            background:#9f3f04; font-style:normal }
.direction { padding:6px 12px; font-weight:600; border-top:1px solid var(--af-border) }
.sides { display:grid; grid-template-columns:repeat(2,minmax(0,1fr)) }
.side { padding:8px 12px 12px; min-width:0 }
.side + .side { border-left:1px solid var(--af-border) }
.face { overflow:auto; line-height:1.55; padding:8px; overflow-wrap:anywhere; border-radius:6px }
.side > b { display:block; font-size:14px; color:var(--af-muted); margin-bottom:6px }
.hint { padding:9px 16px; background:var(--af-warn-bg); color:var(--af-warn); font-size:14px }
.changes { background:var(--af-bg); padding:4px 14px; margin-top:9px; font-size:15px }
.changes .field { padding:7px 0; white-space:pre-wrap }
.changes .field div { display:block; padding-left:12px }
.changes img { max-height:110px; max-width:100% }
.changes small { color:var(--af-muted) }
.face img { max-width:100%; height:auto }
.face mjx-container[display], .digest mjx-container { max-width:100%; overflow:auto; padding:5px 0 }
@media (max-width:670px) {
 .sides { grid-template-columns:minmax(0,1fr) }
 .side + .side { border-left:0; border-top:1px solid var(--af-border) }
 .question-text { font-size:19px }
 .digest { padding-inline:4px }
}
@media (max-width:450px) {
 .answer-row { display:block; padding:8px 12px }
}
"""

# Run only fixed code in the page. Never expose a write/approval bridge to HTML.
_RENDER = """
(() => {
 const root = document.getElementById("batch-%d");
 if (!root || root.dataset.render) return;
 root.dataset.render = "loading";
 (async () => {
   const faces = Array.from(root.querySelectorAll(".face"));
   if (!faces.length || !window.MathJax) throw Error();
   for (const copy of root.querySelectorAll("img[data-af-copy]")) {
     const source = copy.closest("article").querySelector(".proof .image-canvas img");
     if (!source || !source.src.startsWith("data:image/png;base64,")) throw Error();
     copy.src = source.src;
     copy.removeAttribute("data-af-copy");
   }
   root.dataset.stage = "typeset";
   await MathJax.startup.promise;
   await MathJax.typesetPromise([...faces, ...root.querySelectorAll(".question-text,.answer-text,.extra-text,.math-delta")]);
   // img.decode() can stay pending in a never-shown QWebEngineView.
   // Decode the actual pixels off the compositor and compare intrinsic sizes.
   root.dataset.stage = "images";
   const verified = new Set();
   for (const img of root.querySelectorAll("img")) {
     if (!img.complete) await new Promise((resolve, reject) => {
       img.addEventListener("load", resolve, {once:true});
       img.addEventListener("error", reject, {once:true});
     });
     if (!img.naturalWidth || !img.naturalHeight) throw Error();
     if (verified.has(img.src)) continue;
     if (window.createImageBitmap) {
       const bitmap = await createImageBitmap(img);
       const valid = bitmap.width === img.naturalWidth && bitmap.height === img.naturalHeight;
       bitmap.close();
       if (!valid) throw Error();
     } else await img.decode();
     verified.add(img.src);
   }
   root.dataset.stage = "geometry";
   for (const proof of root.querySelectorAll(".proof")) {
     const view = proof.querySelector(".image-view");
     if (!view) continue;
     const zoom = proof.querySelector(".zoom");
     const canvas = view.querySelector(".image-canvas");
     const image = canvas.querySelector("img");
     const thumb = proof.closest("article").querySelector(".thumbnail");
     if (thumb) {
       thumb.append(image.cloneNode());
       thumb.addEventListener("click", () => {
         proof.open = true;
         proof.querySelector("summary").focus({preventScroll:true});
         proof.scrollIntoView({block:"start"});
       });
     }
     const toggle = (active, region) => {
       zoom.setAttribute("aria-pressed", String(active));
       zoom.textContent = active ? "%s" : "%s";
       view.classList.toggle("zoomed", active);
       canvas.style.maxWidth = active ? "" : image.naturalWidth + "px";
       const focus = region || view.querySelector(".region") || canvas;
       view.scrollLeft = focus.offsetLeft + (focus.offsetWidth - view.clientWidth)/2;
       view.scrollTop = focus.offsetTop + (focus.offsetHeight - view.clientHeight)/2;
       view.scrollIntoView({block:"nearest"});
     };
     canvas.style.maxWidth = image.naturalWidth + "px";
     image.draggable = false;
     let drag;
     canvas.addEventListener("click", () => {
       if (!view.classList.contains("zoomed")) toggle(true);
     });
     view.addEventListener("pointerdown", e => {
       if (e.button !== 0 || !view.classList.contains("zoomed")) return;
       drag = [e.clientX + view.scrollLeft, e.clientY + view.scrollTop];
       view.setPointerCapture(e.pointerId);
       e.preventDefault();
     });
     view.addEventListener("pointermove", e => {
       if (drag && view.hasPointerCapture(e.pointerId)) view.scrollTo(drag[0]-e.clientX, drag[1]-e.clientY);
     });
     view.addEventListener("lostpointercapture", () => {drag = null;});
     zoom.addEventListener("click", () => toggle(!view.classList.contains("zoomed")));
     for (const button of proof.querySelectorAll("[data-region]")) {
       button.addEventListener("click", () => toggle(true, Array.from(view.querySelectorAll(".region"))
         .find(box => box.textContent === button.dataset.region)));
     }
   }
   // Trigger layout so fonts used only by the new math glyphs start loading.
   void root.offsetWidth;
   root.dataset.stage = "fonts";
   await document.fonts.ready;
   if (root.querySelector("mjx-merror,[data-mjx-error]")) throw Error();
   if (faces.some(face => !face.clientHeight || !face.clientWidth)) throw Error();
   // Chromium suspends animation frames behind the single-column list.
   // All content, font and geometry checks above still run while hidden.
   const painted = () => new Promise(done => {
     if (document.hidden) return done();
     const finish = () => {
       document.removeEventListener("visibilitychange", finish);
       done();
     };
     document.addEventListener("visibilitychange", finish);
     requestAnimationFrame(finish);
   });
   root.dataset.stage = "frame";
   await painted();
   await painted();
   delete root.dataset.stage;
   root.dataset.render = "ready";
 })().catch(() => root.dataset.render = "failed");
})()
"""


def _label(text=""):
    label = QLabel()
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setWordWrap(True)
    label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
    label.setText(text)
    return label


def _button(text, action):
    button = QPushButton(text)
    button.setAutoDefault(False)
    button.clicked.connect(lambda _checked=False: action())
    return button


def _picker_title(n, item, draft):
    label = _item_title(item, draft)
    if draft and item["selected"] and not item.get("duplicate") and needs_attention(item):
        label += ui(" · 请核对", " · Check")
    return f'{n}  ·  {label}    {concise_title(item["front"])[:48]}'


class ReviewDialog(QDialog):
    def __init__(self, parent, task, on_save, on_approve, on_cancel, on_clean, on_browse,
                 *, on_buffer=None, buffer=None, on_share=None, on_request_batch=None, on_continue=None,
                 on_withdraw=None, on_course=None, owner=None):
        super().__init__(parent)
        self.on_save, self.on_approve = on_save, on_approve
        self.on_cancel, self.on_clean, self.on_browse = on_cancel, on_clean, on_browse
        self.setWindowTitle(ui("AnkiForge AI · 试学与审核", "AnkiForge AI · Trial and review"))
        # Keep Qt's previous wide minimum size hint from blocking the first
        # resize into the compact layout before the navigation rail collapses.
        self.setMinimumSize(356, 485)
        self.resize(1112, 752)
        self.setStyleSheet(qt_style(dark_mode()))
        self.on_request_batch = on_request_batch
        self.on_continue = on_continue
        self.on_withdraw = on_withdraw
        self.on_course = on_course
        self.owner = owner
        self.rule_tip = ""
        self.mode = "review"
        self.progress = Progress([])
        self._initial_trial = (buffer or {}).get("trial")
        self._save_list = QTimer(self)
        self._save_list.setSingleShot(True)
        self._save_list.setInterval(400)
        self._save_list.timeout.connect(self._publish_list)
        self._selection_save = False
        self._next_mode = None
        self._undo_selection = []
        self._narrow = None
        self.receipt = False
        self._epoch = 0
        self._occlusion_job = None
        self._closed = False
        self._busy = False
        self._refresh_required = False
        self._fetching = False
        self._scope_notice = ""
        self._rechecking = False
        self._loading = False
        self._conflicts = []
        self.on_buffer = on_buffer
        self.on_share = on_share
        self._autosave = QTimer(self)
        self._autosave.setSingleShot(True)
        self._autosave.setInterval(350)
        self._autosave.timeout.connect(self._checkpoint)
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._poll)
        self._waiting = QTimer(self)
        self._waiting.setInterval(15000)
        self._waiting.timeout.connect(self._check_expiry)
        self.finished.connect(self._dispose)

        from .studio_review import ReviewHeader
        self.studio = ReviewHeader(self)
        layout = self.layout_box
        self.target = label("", "muted")
        self.heading = label("", "title")
        self.summary = label("", "heading")
        from .remember import open_panel
        self.guidance = button(ui("出题要求", "Instructions"), lambda: open_panel(self), "quiet")
        self.guidance.setToolTip(ui("查看起草时读过哪些要求，并比较当前版本。", "Compare instructions used for this draft with the current version."))
        self.remember = button(ui("以后也这样问", "Ask this way again"), lambda: open_panel(self, edit=True), "ghost")
        layout.addWidget(self.target)
        layout.addWidget(self.heading)
        from . import incremental
        incremental.install(self, layout)
        self.review_status = _label()
        self.review_status.setProperty("af", "muted")
        layout.addWidget(self.summary)
        layout.addWidget(self.review_status)
        self.request = _label()
        self.request.setProperty("af", "accent")
        request_row = QHBoxLayout()
        request_row.addWidget(self.request, 1)
        self.reopen_request = _button(ui("查看接手短句", "View prompt"), self.show_batch_instructions)
        self.reopen_request.hide()
        request_row.addWidget(self.reopen_request)
        self.withdraw = _button(ui("撤回请求", "Withdraw request"), lambda: self._call(self.on_withdraw))
        self.withdraw.setToolTip(ui("保留当前草稿，使已发出的这次勾选请求失效。", "Keep this draft and invalidate the current revision request."))
        self.withdraw.hide()
        request_row.addWidget(self.withdraw)
        layout.addLayout(request_row)
        self.body = frame("panel")
        self.body.setMinimumWidth(1)
        body = QHBoxLayout(self.body)
        body.setContentsMargins(1, 1, 1, 1)
        body.setSpacing(0)
        layout.addWidget(self.body, 1)
        self.panel = BatchPanel(lambda index: self.picker.setCurrentIndex(index), self._batch, self._course)
        from . import write_list
        self._area = 800
        write_list.install(self)
        body.addWidget(self.panel)
        self.trial = TrialControls(self)
        self.masked_by = {}
        self.resume_exercise = button(ui("继续临时练习", "Resume practice"), self._raise_exercise, "ghost")
        self.resume_exercise.hide()
        body.addWidget(self.resume_exercise, 1, Qt.AlignmentFlag.AlignCenter)
        self.detail = frame("paper")
        self.column = column = QVBoxLayout(self.detail)
        column.setContentsMargins(26, 18, 26, 19)
        column.setSpacing(10)
        body.addWidget(self.detail, 1)
        column.addStretch()
        column.addWidget(self.trial.header)
        column.addWidget(self.trial.note)
        self.info = QHBoxLayout()
        column.addLayout(self.info)
        self.tabs = QTabWidget()
        self.tabs.setStyleSheet("QTabWidget::pane { top:0px; border:none; background:transparent }")
        column.addWidget(self.tabs, 1)
        self.web = AnkiWebView(self, title=ui("AnkiForge · 卡片预览", "AnkiForge · Card preview"))
        self.tabs.addTab(self.web, ui("问答摘要", "Summary"))
        studio_edit.install(self, column)
        self.my_answer = label(ui("我的回答", "My answer"), "byline")
        self.my_answer.hide()
        column.addWidget(self.my_answer)
        column.addWidget(self.trial.scratch)
        column.addStretch()
        self._measure = QTimer(self)
        self._measure.setSingleShot(True)
        self._measure.timeout.connect(self._fit_text)
        self.web.page().contentsSizeChanged.connect(self._size_changed)
        column.addWidget(self.trial.footer)
        self.set_hint = label("", "muted")
        self.set_more = button(ui("查看整组", "View batch"), self._open_hints, "ghost")
        column.addLayout(row((self.set_hint, 1), self.set_more))
        studio_conflict.install(self, layout)
        self.tabs.currentChanged.connect(self._sync)
        self.trial_tip = label("", "positive")
        self.more_batches = button("", self._open_next, "ghost")
        self.more_batches.hide()
        self._following = []
        layout.addLayout(row((self.trial_tip, 1), self.more_batches))
        self.notice = _label()
        self.notice.setProperty("af", "muted")
        layout.addWidget(self.notice)
        self.load_new = _button(ui("加载新版本", "Load latest"), self._load_new)
        self.load_new.setProperty("af", "primary")
        layout.addWidget(self.load_new)
        self.actions_box = QWidget()
        actions = QHBoxLayout(self.actions_box)
        actions.setContentsMargins(0, 0, 0, 0)
        layout.addWidget(self.actions_box)
        self.cancel = _button(ui("取消任务", "Cancel task"), self._confirm_cancel)
        self.cancel.hide()
        self.cancel.setProperty("af", "ghost")
        self.clean = _button(ui("清除记录正文", "Clear local content"), self._clean)
        self.clean.setProperty("af", "ghost")
        self.browse = _button(ui("在 Anki 中查看", "View in Anki"), lambda: self._call(self.on_browse, self.task["search"]))
        self.resume = _button(ui("继续制作", "Continue"), lambda: self.on_continue(self.task))
        self.undo = _button(ui("撤销选取", "Undo selection"), self._undo)
        self.undo.setToolTip(ui("撤销本版最后一次保留或排除操作，不影响文字和图片。",
            "Undo the last keep or exclude action in this version. Text and images stay unchanged."))
        self.save = _button(ui("保存并预览", "Save and preview"), lambda: self._call(self.on_save, self._changes()))
        self.share = button(ui("请助手复核", "Ask for review"), self._share, "quiet")
        self.share.setToolTip(ui("复制复核请求。若要分享本版随卡图片或工作台原文，将先由你选择。不会自动发送。",
            "Copy a review request. Choose whether to include images or original material first. Nothing is sent automatically."))
        self.undo_info = button(ui("如何撤销", "How to undo"), self._undo_info, "quiet")
        self.undo_info.setToolTip(ui("查看 Anki 原生撤销范围", "Check the scope of Anki’s Undo command"))
        self.to_keep = button(ui("看写入清单", "Review list"), self._return_list, "ink")
        self.to_trial = button(ui("回到试学", "Back to trial"), self._revisit, "quiet")
        self.approve = _button(ui("确认写入", "Confirm write"), self._approve)
        self.approve.setMinimumHeight(40)
        for control in (self.approve, self.save, self.browse):
            control.setProperty("af", "primary")
        actions.addWidget(self.to_trial)
        actions.addWidget(self.clean)
        actions.addWidget(self.share)
        actions.addWidget(self.guidance)
        actions.addWidget(self.remember)
        actions.addWidget(self.undo_info)
        actions.addStretch()
        for control in (self.undo, self.save, self.to_keep, self.approve, self.resume, self.browse):
            actions.addWidget(control)
        for first, second in ((self.panel.list, self.panel.show_selected),
                              (self.panel.show_selected, self.panel.restore_filter),
                              (self.panel.restore_filter, self.undo), (self.undo, self.approve)):
            QWidget.setTabOrder(first, second)
        self.refresh(task)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setFocus(Qt.FocusReason.OtherFocusReason)
        if buffer and buffer.get("edits") and self.draft:
            self._apply_buffer(buffer)

    def offer_next(self, window):
        self._following.append(window)
        window.finished.connect(self._available_batches)
        self._available_batches()

    def _available_batches(self, *_):
        if self._closed:
            return
        self._following = [d for d in self._following if not sip.isdeleted(d) and not d._closed and d.draft]
        self.more_batches.setVisible(bool(self._following))
        if self._following:
            n = sum(d.task.get("preview_cards", 0) for d in self._following)
            self.more_batches.setText(ui(f"又收到 {len(self._following)} 批 · {n} 张  ›", f"{len(self._following)} more batches · {n} cards  ›"))

    def _open_next(self):
        self._available_batches()
        if self._following:
            other = self._following.pop(0)
            self._available_batches()
            other.showNormal()
            other.raise_()
            other.activateWindow()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "task"):
            self._arrange()
            self._size_changed()

    def set_mode(self, mode, *, single=False):
        if self._closed or self._loading or self._busy or self._conflicts or not self.draft:
            self.modes.select(self.mode)
            return
        if mode == "trial" and not self.progress.queue:
            self.modes.select(self.mode)
            return
        if mode != self.mode:
            if self._changes():
                # Retention edits can be saved into the draft, never auto-approved.
                if self._only_selection() and not self._incoming and not waiting_for_edit(self.task):
                    self._next_mode = mode
                    self._publish_list()
                self.modes.select(self.mode)
                return
            from_detail = self.mode == "review"
            self.mode = mode
            if mode == "trial":
                cur = self.progress.current
                index = self.picker.currentIndex()
                if from_detail and index != cur.note:
                    target = next((n for n, f in enumerate(self.progress.queue) if f.note == index), None)
                    if target is not None:
                        self.progress.move(target)
                self.picker.setCurrentIndex(self.progress.current.note)
                self.trial._restore()
            self.actual.setChecked(False)
            self.tabs.setCurrentIndex(0)
            self.toggle.setChecked(mode in ("edit", "keep") or self.width() >= 820)
            self.panel.filters.setCurrentIndex(0)
            self.panel.query.clear()
            if mode == "keep":
                index = self.picker.currentIndex()
                if not from_detail and self.progress.list_cursor:
                    index = next((i for i, row in enumerate(self.items)
                                  if row["id"] == self.progress.list_cursor), index)
                self.picker.setCurrentIndex(next((i for i, row in enumerate(self.items) if row["selected"]
                                                  and (row.get("conflict") or structure_change(row))),
                                                 index))
            if mode == "edit" and single:
                # This choice changes only the request. It does not discard
                # the learner's flags or change the write selection.
                self.panel.marks = {self.items[self.picker.currentIndex()]["id"]}
                self.panel.operation.setCurrentIndex(0)
                self.panel.discover.setChecked(False)
            elif mode == "edit" and self.progress.issues:
                self.panel.marks = set(self.progress.issues)
                self.panel.operation.setCurrentIndex(0)
            self._reveal()
        self._arrange()
        if mode == "keep" and self.panel.isVisible():
            self._focus_list()

    def _focus_list(self):
        view = self.panel.list
        entry = view.currentItem()
        if entry and not entry.isHidden():
            view.scrollToItem(entry)
        view.setFocus(Qt.FocusReason.OtherFocusReason)

    def keyPressEvent(self, event):
        if (event.key() == Qt.Key.Key_Escape and self.mode == "keep" and self.draft
                and self.to_keep.isVisible() and not self._busy):
            self._return_list()
            event.accept()
            return
        super().keyPressEvent(event)

    def _only_selection(self):
        changes = self._changes()
        return bool(changes) and all(set(row) == {"id", "selected"} for row in changes)

    def _publish_list(self):
        if (self._closed or self._busy or self._refresh_required or self._incoming or self._conflicts
                or not self._only_selection() or waiting_for_edit(self.task)):
            return
        self._selection_save = True
        self._call(self.on_save, self._changes())

    def _course(self):
        if self.on_course and self.progress.issues:
            reasons = Counter(v["reason"] for v in self.progress.issues.values())
            self.on_course(self, self.task, reasons)

    def _return_list(self):
        if self.mode == "keep":
            self.toggle.setChecked(True)
            self._arrange()
            self._focus_list()
        else:
            self.set_mode("keep")

    def _undo_info(self):
        QMessageBox.information(self, ui("撤销写入", "Undo a write"),
            ui("写入后，可在 Anki 的「编辑」菜单撤销最近一次“AnkiForge · 保存笔记”。"
            "请先核对菜单中的操作名称。\n\n若本批无法合并撤销，回执会提示你逐项核对。",
                "In Anki’s Edit menu, verify that Undo lists “AnkiForge · 保存笔记” before using it.\n\nIf Anki could not group this batch into one undo action, check the receipt for individual results."))

    def _confirm_cancel(self):
        if self.draft and not self._incoming and QMessageBox.question(
                self, ui("取消这一批？", "Cancel this batch?"), ui("会停止这批草稿并清除本地暂存。只想稍后再看，可以直接关闭窗口。",
                    "This stops the batch and clears local working edits. Close the window instead to return later."),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No) == QMessageBox.StandardButton.Yes:
            self._call(self.on_cancel)

    def _active_exercise(self):
        face = getattr(self.progress, "current", None)
        if self.mode == "trial" and face and self.draft:
            return self.masked_by.get(face.ident)
        return None

    def _raise_exercise(self):
        other = self._active_exercise()
        if other and not sip.isdeleted(other):
            other.showNormal()
            other.raise_()
            other.activateWindow()

    def _arrange(self):
        narrow = self.width() < 820
        tiny = self.width() < 620
        multiple = len(self.items) > 1
        if narrow != self._narrow:
            if self._narrow is None or (not self.receipt and self.mode != "keep"):
                self.toggle.setChecked(not narrow or self.mode in ("edit", "keep") or self.receipt)
            self._narrow = narrow
        reading = self.mode == "trial"
        choosing = self.mode in ("edit", "keep")
        available = self.studio.arrange()
        listing = not reading and (multiple or choosing or self.receipt)
        sheet = "studySheet" if reading and available >= 600 else "paper"
        if self.detail.property("af") != sheet:
            self.detail.setProperty("af", sheet)
            self.detail.style().unpolish(self.detail)
            self.detail.style().polish(self.detail)
            if self._ready:
                self.web.eval("document.body.style.setProperty('--af-study-paper', 'var(--af-" +
                              ("sheet" if sheet == "studySheet" else "panel") + ")')")
        if reading:
            self.trial.arrange(available)
        else:
            self.tabs.setMaximumHeight(16777215)
            self.column.setContentsMargins(*((0, 4, 0, 0) if narrow else (19 if listing else 0, 5, 0, 0)))
        keeping = self.mode == "keep" or self.receipt
        self._area = available
        expanded = listing and (self.toggle.isChecked() or (choosing and not narrow and not keeping))
        self.toggle.setVisible(bool(listing and not self._conflicts and (
            (not keeping and (narrow or not choosing)) or (self.receipt and not expanded))))
        if keeping:
            self.toggle.setText(ui("看题", "View card") if expanded else ui("回到回执", "Receipt") if self.receipt else ui("回到清单", "Back to list"))
        else:
            self.toggle.setText((ui("看题", "View card") if narrow else ui("收起列表", "Hide list")) if expanded else ui("看清单", "View list") if choosing else ui("目录", "Index"))
        free = narrow or keeping
        self.panel.setMinimumWidth(186 if free else 315 if choosing else 287)
        self.panel.setMaximumWidth(16777215 if free else 315 if choosing else 287)
        self.body.setVisible(not self._conflicts)
        self.panel.setVisible(expanded and not self._conflicts)
        self.detail.setVisible(not self._conflicts and not (expanded and free))
        self.picker.setVisible(not reading and multiple and not expanded)
        gap = max(0, (available-854)//2) if keeping else 0
        self.actions_box.layout().setContentsMargins(gap, 0, gap, 0)
        if keeping and not expanded:
            self.column.setContentsMargins(gap, 4, gap, 0)
        studio_conflict.arrange(self, available)
        self.selected.hide()
        self.reverse.setVisible(self.mode == "review" and self.draft and not self.task.get("feedback")
                                and self.task.get("kind") == "optional_reverse")
        self._sync()

    def show_batch_instructions(self):
        from .learning_handoff import Instructions, batch_prompt
        if self._closed or self._incoming or not waiting_for_edit(self.task):
            self._check_expiry()
            return
        pending = self.task["waiting_edit"]
        positions = ui("、", ", ").join(map(str, pending.get("positions", [])))
        self.handoff = Instructions(self, ui("等待 Agent 修订", "Waiting for assistant edits"), batch_prompt(self.task),
            ui(f'只改第 {positions} 条，共 {pending["count"]} 条笔记。'
               "手写补充、来源、图片和卡数保持原样。保存、替换请求或确认后失效。",
               f'Change only notes {positions} ({pending["count"]} total). Keep personal notes, sources, images '
               "and card counts. Saving, replacing the request or confirming invalidates it."),
            handoff=self.task.get("handoff"))
        self.handoff.open()

    def expire_batch(self):
        """A disconnected session cannot still own a usable edit request."""
        if self._closed:
            return
        if self._incoming:
            self._incoming.pop("waiting_edit", None)
        if self.task.pop("waiting_edit", None):
            self._check_expiry()

    def _check_expiry(self):
        if not self._closed and not waiting_for_edit(self.task):
            self._waiting.stop()
            self._sync()

    def _show_request(self):
        incoming = self._incoming["version"] if self._incoming else None
        message = request_status(self.task, incoming=incoming) if self.draft else ""
        self.request.setToolTip(f"<p>{escape(message)}</p>")
        lines = [line[:78] + "…" if len(line) > 78 else line for line in message.splitlines()]
        self.request.setText("\n".join(lines))
        self.request.setVisible(bool(message))
        waiting = bool(self.draft and not self._incoming and waiting_for_edit(self.task))
        self.withdraw.setVisible(bool(self.on_withdraw and waiting))
        self.reopen_request.setVisible(bool(self.on_request_batch and waiting))
        dialog = getattr(self, "handoff", None)
        if not waiting and dialog is not None and not sip.isdeleted(dialog) and dialog.isVisible():
            dialog.close()

    def _batch(self, indices, operation, prompt):
        if not indices or not self.draft or self._busy or self._closed or self._conflicts or self._incoming or self._refresh_required:
            return
        if operation in ("retain", "exclude"):
            if self.mode != "keep":
                return
            inverse = retain(self.items, indices, operation == "retain")
            if inverse:
                self._undo_selection.append(inverse)
                self._after_selection()
            return
        if self.mode == "edit" and self.on_request_batch and not self._changes() and not self.task.get("scope_closed"):
            ids = [self.items[i]["id"] for i in indices]
            issues = {key: v for key, v in self.progress.issues.items() if key in ids}
            self.on_request_batch(self.task, ids, operation, prompt,
                                  issues=issues, discover=self.panel.discover.isChecked())

    def _undo(self):
        if self._undo_selection and not (self._busy or self._closed or self._conflicts):
            restore(self.items, self._undo_selection.pop())
            self._after_selection()

    def _after_selection(self):
        self._error = ""
        self._autosave.start()
        for i, item in enumerate(self.items):
            self.picker.setItemText(i, _picker_title(i + 1, item, True))
        self.selected.blockSignals(True)
        self.selected.setChecked(self.items[self.picker.currentIndex()]["selected"])
        self.selected.blockSignals(False)
        self._save_list.stop()
        if self._only_selection() and not waiting_for_edit(self.task):
            self._save_list.start()
        self._sync()

    def _checkpoint(self):
        if not self._closed and self.draft and self.on_buffer:
            data = local_delta(self.task, self.items, self._conflicts)
            if self.mode == "keep" and 0 <= self.picker.currentIndex() < len(self.items):
                self.progress.list_cursor = self.items[self.picker.currentIndex()]["id"]
            if self.progress.all:
                data["trial"] = self.progress.checkpoint(self.items) if data["edits"] else self.progress.snapshot()
            self.on_buffer(data if data["edits"] or data.get("trial") else {})

    def _apply_buffer(self, buffer):
        self.mode = "keep" if all(op["field"] == "selected" for op in buffer["edits"]) else "review"
        self.items, self._conflicts = rebase(self.task, buffer)
        self.tabs.setCurrentIndex(0 if self.mode == "keep" else 1)
        self._show_merge()
        if self.mode == "keep" and not self._conflicts and not waiting_for_edit(self.task):
            self._save_list.start()

    def _show_merge(self):
        self.tabs.setEnabled(not self._conflicts)
        if self._conflicts:
            op = self._conflicts[0]
            index = next(n for n, item in enumerate(self.items) if item["id"] == op["id"])
            self.picker.setCurrentIndex(index)
            studio_conflict.show(self, index, op)
        self.conflict.setVisible(bool(self._conflicts))
        for i, item in enumerate(self.items):
            self.picker.setItemText(i, _picker_title(i+1, item, self.draft))
        self._show_item(self.picker.currentIndex())
        self._arrange()

    def _choose(self, local):
        if not self._conflicts:
            return
        op = self._conflicts.pop(0)
        if local:
            item = next(i for i in self.items if i["id"] == op["id"])
            choose_local(item, op)
        self._show_merge()
        if not self._conflicts and self._only_selection():
            self._after_selection()
        self._checkpoint()

    def _revisit(self):
        revisit = self.progress.revisit
        self.set_mode("trial")
        if self.mode == "trial" and revisit:
            first = next((i for i, f in enumerate(self.progress.queue) if f.key in revisit), None)
            if first is not None:
                self.trial.go(first)

    def _locate(self):
        item = self.items[self.picker.currentIndex()]
        self._call(self.on_browse, item["reconcile_query"])

    def _reveal(self):
        index = self.picker.currentIndex()
        actual = self.actual.isChecked()
        self.tabs.setTabText(0, ui("实际卡面", "Card preview") if actual else ui("问答摘要", "Summary"))
        self.digest.setChecked(not actual and self.tabs.currentIndex() == 0)
        if not self._ready or index < 0:
            return
        trial = self.mode == "trial"
        p = self.progress
        if trial and p.current:
            index = p.current.note
        self.web.eval(SHOW % (self._epoch, index + 1, int(trial), int(actual), int(self.trial.reading),
                              p.current.side if trial and p.current else 0, int(p.back), int(dark_mode()),
                              int(self.detail.property("af") == "studySheet")))

        self._size_changed()

    def _size_changed(self, *_):
        if not self._closed and getattr(self, "_ready", False) and self.mode == "trial":
            self._measure.start(34)

    def _fit_text(self):
        """Keep a short answer beside its prompt. Long, custom or illustrated faces retain the whole viewport."""
        if self._closed or not self._ready or self.mode != "trial":
            return
        face = self.progress.current
        if not face or self.trial.reading or self.items[face.note].get("png") or self.trial.scratch.isHidden():
            self.tabs.setMaximumHeight(16777215)
            return
        stamp = (self._epoch, face.key, self.progress.back, self.width())

        def fit(size):
            if (sip.isdeleted(self) or self._closed or not self._ready or self.mode != "trial"
                    or not self.progress.current or self.trial.reading or self.trial.scratch.isHidden()
                    or stamp != (self._epoch,self.progress.current.key,self.progress.back,self.width())):
                return
            cap = max(92, round(size)+22) if isinstance(size,(float,int)) and size > 0 else 16777215
            if abs(self.tabs.maximumHeight()-cap)>3:
                self.tabs.setMaximumHeight(cap)

        self.web.evalWithCallback("""(() => {
          const node = document.querySelector('main.practising > article.current');
          if(!node?.querySelector('.shown .face[data-layout]') || node.querySelector('.shown img')) return 0;
          return node.getBoundingClientRect().height * (window.devicePixelRatio / %s);
        })()""" % self.web.devicePixelRatioF(), fit)

    def _jump_evidence(self):
        index = self.picker.currentIndex()
        if not self._ready or index < 0:
            return
        self.actual.setChecked(False)
        self._reveal()
        self._sync()
        self.web.setFocus()
        self.web.eval("""(() => {
          const proof = document.getElementById("note-%d")?.querySelector(".proof");
          if (!proof) return;
          proof.open = true;
          proof.querySelector("summary").focus({preventScroll:true});
          proof.scrollIntoView({block:"start"});
        })()""" % (index + 1))

    def _jump_answer(self):
        index = self.picker.currentIndex()
        if not self._ready or index < 0:
            return
        self.actual.setChecked(True)
        self._reveal()
        self._sync()
        # Navigate within the preview only. A note can yield several answers.
        self.web.eval("""(() => {
          const note = document.getElementById("note-%d");
          const sides = note?.querySelectorAll(".sides > .side:last-child .face");
          if (!sides?.length) return;
          const n = Number(note.dataset.next || 0) %% sides.length;
          const back = sides[n];
          const direction = back.closest(".sides").dataset.direction;
          const selector = direction === "reverse" ? ".af-front" :
                           direction === "cloze" ? ".cloze" : ".af-back";
          const start = back.querySelector(selector) || back.querySelector("#answer") || back;
          const target = back.offsetHeight < innerHeight * .9 ? back : start;
          target.scrollIntoView({block: target.offsetHeight < innerHeight * .9 ? "center" : "start"});
          note.dataset.next = String(n + 1);
        })()""" % (index + 1))

    def observe_status(self, view):
        """A remote observation can lock a stale list, never approve or merge one."""
        if (self._closed or self._busy or not self.draft or self._refresh_required or self._incoming
                or view.get("id") != self.task["id"] or view["version"] < self.task["version"]):
            return
        keys = ("id", "selected", "duplicate", "conflict")
        def scope(v):
            return [(v["state"], v["version"], v.get("scope_closed")),
                    *[tuple(i.get(k) for k in keys) for i in v["items"]]]
        if scope(self.task) == scope(view):
            return
        self._scope_notice = (ui("这道题刚才重名，请重新核对", "This prompt collided with another note. Check again.")
                              if any(i.get("_retitle") for i in view["items"])
                              else ui("清单已变化，请重新核对", "The list changed. Check it again."))
        self._refresh_required = True
        self._save_list.stop()
        self._sync()

    def check_again(self, message="", *, recheck=False):
        if self._closed or self._fetching or not self.owner:
            return
        self._rechecking = recheck
        self._refresh_required = self._fetching = True
        self._save_list.stop()
        self.error(message)
        self.owner.review_status(self, self.task)

    def received_status(self, task=None, failure=""):
        recheck, self._rechecking = self._rechecking, False
        self._fetching = False
        self._scope_notice = ""
        if task is None:
            retry = ui("暂时查不到最新状态，请重试查询。", "Couldn’t check the latest state. Retry the lookup.")
            generic = ui("操作未完成，请重新打开任务核对状态。", "Could not finish. Reopen the task to check its status.")
            self.error(retry if failure == generic else failure or retry)
            return
        self._refresh_required = False
        if not self.draft or task["state"] != "draft" and not self._changes():
            self.refresh(task)
        elif task["snapshot"] == self.task["snapshot"]:
            # Invalid local text stays available for correction.
            if self._changes():
                self._sync()
            else:
                self.refresh(task)
        else:
            self._error = ""
            self.offer(task)
            if recheck and self._incoming is task:
                self._accept_latest()

    def _lost_selection(self):
        old = {row["id"] for row in self.items if row["selected"]}
        return [str(n) for n, row in enumerate((self._incoming or {}).get("items", []), 1)
                if row["id"] in old and not row["selected"] and row.get("_requires_selection") in ("duplicate", "renamed")]

    def offer(self, task):
        """Do not change the content under an imminent click on the approval button."""
        if self._closed or self._busy or self._refresh_required or task["version"] < self.task["version"]:
            return
        if self._incoming and task["version"] < self._incoming["version"]:
            return
        if self.task["snapshot"] == task["snapshot"]:
            if self._incoming:
                self._incoming = None
                self._sync()
            return
        if not self.draft:
            self.refresh(task)
            return
        if (self.mode == "trial" and not self._incoming and not self._conflicts
                and not self.trial.reading and not self.trial.scratch.hasFocus()
                and not QApplication.activeModalWidget() and not QApplication.activePopupWidget()
                and not self._changes() and only_checks(self.task, task)):
            # No card, target or write decision changed. The approval surface
            # is closed and the new snapshot still needs a complete render.
            self.refresh(task, same_faces=True)
            return
        self._incoming = task
        lost = self._lost_selection()
        self.load_new.setText(ui(f"重新核对 {len(lost)} 条", f"Recheck {len(lost)}") if lost else
                             ui(f'核对第 {task["version"]} 版并合并修改', f"Review v{task['version']} and merge edits") if self._changes() else
                             ui(f'查看第 {task["version"]} 版的最新预览', f"View latest v{task['version']} preview"))
        self._sync()

    def _load_new(self):
        if self._scope_notice or self._retitle_incoming():
            self.check_again(recheck=True)
            return
        if self._refresh_required or self.receipt:
            self.check_again()
            return
        self._accept_latest()

    def _retitle_incoming(self):
        return any(i.get("_retitle") for i in (self._incoming or {}).get("items", []))

    def _accept_latest(self):
        if self._incoming is not None:
            lost = self._lost_selection()
            buffer = local_delta(self.task, self.items, self._conflicts)
            old = {r["id"]: r for r in self.items}
            self.refresh(self._incoming)
            if self.draft and not buffer["edits"]:
                changed = [i for i, row in enumerate(self.items)
                           if row["id"] in old and revision([old[row["id"]]], row)]
                promoted = [i for i, row in enumerate(self.items) if row.get("selected") and
                            old.get(row["id"], {}).get("duplicate") and not row.get("duplicate")]
                if promoted:
                    self.set_mode("keep")
                    self._batch(promoted, "exclude", "")
                elif changed and self.mode != "trial":
                    # Take the learner to what actually changed, even if
                    # a different note was focused on the write list.
                    self.set_mode("review")
                    if self._narrow:
                        self.toggle.setChecked(False)
                        self._arrange()
                    selected = self.picker.currentIndex()
                    self.picker.setCurrentIndex(selected if selected in changed else changed[0])
            if buffer["edits"] and self.draft:
                self._apply_buffer(buffer)
                self._checkpoint()
            if lost and self.draft and not self._conflicts:
                if not buffer["edits"]:
                    self.set_mode("keep")
                self.picker.setCurrentIndex(int(lost[0]) - 1)

    def refresh(self, task, *, same_faces=False):
        if self._closed or sip.isdeleted(self):
            return
        self._timer.stop()
        self._stop_occlusion()
        self._autosave.stop()
        self._save_list.stop()
        self._conflicts.clear()
        self.conflict.hide()
        self.tabs.setEnabled(True)
        self._epoch += 1
        self._ready = self._busy = False
        self._refresh_required = self._fetching = False
        self._scope_notice = ""
        self._rechecking = False
        self._error = ""
        self._incoming = None
        self._loading = True
        if not self._selection_save:
            self._undo_selection.clear()
        self._selection_save = False
        old = getattr(self, "task", {})
        previous = old.get("items", []) if old.get("id") == task["id"] else []
        keep_marks = bool(previous and task["state"] == "draft")
        index = self.picker.currentIndex()
        current = previous[index]["id"] if 0 <= index < len(previous) else None
        self._delta = {}
        if task["state"] == "draft":
            stored = task.get("_local_edits", {}).get("previous", {})
            for row in task["items"]:
                # A live window may span several versions. Compare to what
                # was actually visible, with a local fallback after reopen.
                change = revision(previous, row)
                meaningful = any(v["field"] != "selected" for v in change.get("changes", []))
                if not meaningful and row["id"] in stored:
                    change = revision([row | stored[row["id"]]], row)
                if change:
                    change["changes"] = [v for v in change["changes"] if v["field"] != "selected"]
                    if change["changes"]:
                        self._delta[row["id"]] = change
        self.rule_tip = ""
        self.task = task
        self.draft = task["state"] == "draft"
        self.receipt = task["state"] in ("done", "partial", "uncertain")
        if self.receipt and old.get("state") != task["state"]:
            self.toggle.setChecked(True)
        self._waiting.stop()
        if self.draft and task.get("waiting_edit"):
            self._waiting.start()
        self.items = [dict(item) for item in task["items"]]
        # Refresh from the actual ords; a new request or a changed goal can
        # increment the version without changing a single study face.
        saved = self.progress.snapshot() if keep_marks else self._initial_trial
        self._initial_trial = None
        if not same_faces:
            self.progress = Progress(self.items if self.draft else [], saved)
        self._updated_checks = same_faces
        self.setEnabled(True)
        methods = {"concept": ui("概念辨析", "Concepts"), "formula": ui("公式应用", "Formula application"), "language": ui("语言表达", "Language"), "visual": ui("看图判断", "Visual reasoning")}
        states = {
            "draft": ui("审核卡片", "Review cards"), "done": ui("写入结果", "Results"), "partial": ui("部分完成", "Partially complete"),
            "uncertain": ui("需要核对", "Verification needed"), "cancelled": ui("任务已取消", "Task cancelled"),
            "unavailable": ui("目标已变化，原预览不可用", "Target changed. Original preview unavailable."),
        }
        method = methods.get(task["method"], task["method"])
        self.heading.setText(ui(f'{states[task["state"]]}  ·  {method}  ·  第 {task["version"]} 版',
            f"{states[task['state']]}  ·  {method}  ·  v{task['version']}"))
        project = (task.get("project") or {}).get("title")
        goal = task["goal"]
        if goal == (task.get("feedback") or {}).get("note"):
            goal = ""
        context = "　·　".join(filter(None, [project, goal]))
        short = context[:72] + "…" if len(context) > 72 else context
        self.target.setText(f'{task["deck"]}　/　{task["model"]}' + ("　·　" + short if short else ""))
        self.target.setToolTip(f"<p>{escape(context)}</p>")
        self.heading.setToolTip(ui(f'{task["id"]}  ·  {method}  ·  第 {task["version"]} 版',
            f"{task['id']}  ·  {method}  ·  v{task['version']}"))
        self.picker.clear()
        for n, item in enumerate(self.items, 1):
            self.picker.addItem(_picker_title(n, item, self.draft))
        unavailable = task["state"] == "unavailable" or not all(i.get("faces") for i in self.items)
        index = next((i for i, item in enumerate(self.items) if item["id"] == current), 0)
        if not self.draft or unavailable:
            self.mode = "review"
        elif not keep_marks:
            self.mode = ("review" if any(i.get("edit_target") or i.get("match") for i in self.items)
                         else "edit" if waiting_for_edit(task) else "trial" if self.progress.queue else "keep")
        elif self._next_mode:
            self.mode = self._next_mode
        elif self.mode == "edit" and self.progress.changed:
            self.mode = "review"
        self._next_mode = None
        if self.mode == "trial":
            if self.progress.current:
                index = self.progress.current.note
            else:
                self.mode = "keep"
        self.picker.setCurrentIndex(index)
        self.panel.reset(self.items, self.draft, self.on_request_batch, keep_marks)
        if not keep_marks or self.progress.changed:
            self.panel.marks = set(self.progress.issues)
        self.trial.reset(self.progress)
        if self.draft and self.progress.changed:
            self._autosave.start()
        self.actual.setChecked(False)
        self._reveal()
        self.tabs.setTabText(1, ui("编辑与来源", "Edit and source") if self.draft else ui("逐项结果与来源", "Results and sources"))
        self.tabs.setTabVisible(0, not unavailable)
        self.tabs.setCurrentIndex(1 if unavailable else 0)
        self._loading = False
        self._show_item(index)
        self.cancel_action.setEnabled(self.draft)
        self.clean.hide()
        self.browse.setVisible(not self.draft and bool(task.get("search")))
        self.resume.setVisible(not self.draft and task["state"] != "uncertain" and bool(self.on_continue))
        self._arrange()
        if not unavailable:
            self._render()

    def _show_item(self, index):
        if self._loading or index < 0 or index >= len(self.items):
            return
        self._loading = True
        if self.mode == "keep" and self.draft:
            self.progress.list_cursor = self.items[index]["id"]
        if self.mode != "review" and self.tabs.currentIndex() == 1 and not self._conflicts:
            self.tabs.setCurrentIndex(0)
        item = self.items[index]
        self.locate.setVisible(bool(item.get("reconcile_query")))
        can_edit_sources = self.draft and not self.task.get("feedback")
        self.media.show_item(item, can_edit_sources, self.task.get("kind") == "occlusion")
        task_only = self.task.get("kind") in ("reverse", "optional_reverse") and self.task.get("template_warnings")
        self.media.caption.setPlaceholderText(ui("图注仅保存在任务中，双向模板没有补充栏", "Caption stays with the task. Reversed templates have no extra field.") if task_only else
                                              ui("可选图注 · 答案侧显示，最多 240 字", "Optional caption · shown on back, up to 240 characters"))
        self.sources.show_refs(item, can_edit_sources)
        self.scope_checks.setChecked(False)
        self.assessment.setText("\n".join(assessment_text(item)))
        self.reverse.setChecked(item.get("reverse", False))
        details = list(dict.fromkeys([*self.task.get("template_warnings", []), *specific_hints(item)]))
        if item.get("duplicate"):
            details.append(ui("检测到重复，自动跳过。", "Duplicate detected. Skipped automatically."))
        if not self.draft:
            details.append(_item_title(item, False))
            if item.get("status") in ("created", "updated"):
                ids = "、".join(map(str, item.get("card_ids", [])))
                details.append(ui(f'笔记 ID  {item.get("note_id", "—")}    卡片 ID  {ids or "—"}',
                    f"Note ID  {item.get('note_id', '—')}    Card IDs  {ids or '—'}"))
            elif item.get("reconcile_query"):
                details.append(ui("核对用搜索条件（未证实成功）  ", "Search to verify (success unconfirmed)  ") + item["reconcile_query"])
        self.source.setVisible(bool(details))
        self.source.setText("\n".join(details))
        self.selected.setChecked(item["selected"])
        for key, field in self.fields.items():
            field.setPlainText(item.get(key, ""))
            field.setReadOnly(not self.draft)
        self._loading = False
        self.scroll.verticalScrollBar().setValue(0)
        self._sync()
        self._reveal()

    def _edit(self, key, value):
        if self._loading or not self.draft or self._busy:
            return
        index = self.picker.currentIndex()
        item = self.items[index]
        if key == "selected" and item["selected"] != value:
            self._undo_selection.append({index: item["selected"]})
        if key == "png" and item.get("png") != value:
            self.sources.replace_image(value)
        if key == "png" and value is None:
            item.pop("png", None)
        else:
            item[key] = value
        self._error = ""
        self._autosave.start()
        self.picker.setItemText(index, _picker_title(index+1, item, True))
        self._sync()

    def cut_picture(self):
        from .picture_cut import CutDialog
        if self._busy or self._closed or self._conflicts or not self.draft:
            return
        if self._changes():
            self.error(ui("请先保存当前修改，再裁出题图。", "Save the pending changes before cropping."))
            return
        current = self.task
        item = self.items[self.picker.currentIndex()]
        if not item.get("png"):
            return
        dialog = CutDialog(self, item["png"], saved=True)
        if not dialog.exec():
            return
        if current is not self.task or self._changes() or self._conflicts or self._closed:
            self.error(ui("草稿已变化，请按最新题图重新框选。", "Draft changed. Select the area again."))
            return
        self._call(self.on_save, [dict(id=item["id"], cut=dialog.roi)])

    def local_original(self):
        from .studio_edit import pictures
        from ..agent.picture_cut import read_original
        current = self.task
        item = self.items[self.picker.currentIndex()]

        def show(png):
            if not self._closed and current is self.task and self.items[self.picker.currentIndex()] is item:
                pictures(self, [(ui("本机原证据", "Local original"), dict(png=png)),
                                (ui("随卡题图", "Card image"), item)])

        if self.owner and not self._busy:
            self.owner.run(lambda service: read_original(service, current, item["id"]), show, self.error)

    def _changes(self):
        return patches(self.task, self.items)

    def _stop_occlusion(self):
        if self._occlusion_job is not None:
            self._occlusion_job.cancel()
            self._occlusion_job = None

    def _render(self):
        epoch = self._epoch
        rows = [f for item in self.task["items"] for f in item["faces"]]
        if self.task.get("kind") == "occlusion":
            from .occlusion_preview import OcclusionPreview
            self.web.stdHtml(ui("<p>正在逐张核对原生遮挡图…</p>", "<p>Verifying image occlusion cards…</p>"))

            def complete(result):
                if not self._closed and self._epoch == epoch:
                    self._occlusion_job = None
                    self._display(epoch, result)

            def failed(message):
                if not self._closed and self._epoch == epoch:
                    self._occlusion_job = None
                    self.error(message)

            self._occlusion_job = OcclusionPreview(self, rows, complete, failed)
            self._occlusion_job.start()
        else:
            self._display(epoch, rows)

    def _display(self, epoch, rows):
        position = 0
        parts = []
        try:
            # Before approval the fixed footer carries template limitations
            # even when the user scrolls. Keep them on the receipt as well.
            if not self.draft:
                for warning in self.task.get("template_warnings", []):
                    parts.append(f'<div class="hint tex2jax_ignore">{escape(warning)}</div>')
            for i, item in enumerate(self.task["items"], 1):
                end = position + len(item["faces"])
                if end > len(rows):
                    raise ValueError
                parts.append(_preview(item, i, self.draft, theme_manager.body_classes_for_card_ord,
                                      rows[position:end], delta=self._delta.get(item["id"])))
                position = end
            cards = "".join(parts)
        except (KeyError, ValueError, TypeError):
            self.web.stdHtml(ui("<p>此批次的预览不可用，请查阅逐项内容。</p>", "<p>Batch preview unavailable. Check individual notes.</p>"))
            if self.draft:
                self._error = ui("无法验证预览内容，请重新打开任务或修订卡片。", "Could not verify preview. Reopen the task or edit the cards.")
            self._sync()
            return
        self.web.stdHtml(
            f'<main class="installing" id="batch-{epoch}" data-af-ui="{ui("zh", "en")}">{cards}</main>',
            js=["js/mathjax.js", "js/vendor/mathjax/tex-chtml-full.js"],
            head='<style id="forge-palette">' + html_style(dark_mode()) + "</style><style>" +
                 _CSS + STYLE + "</style>", context=self,
        )
        self._begin_preview(epoch)
        # Notice completed renders promptly without sending a backlog of
        # reads to a stalled WebEngine. Keep the same 18 s timeout in real
        # time, independent of the polling interval and slow Qt event loops.
        self._render_started = monotonic()
        self._poll_pending = False
        self._timer.start(40)

    def _begin_preview(self, epoch):
        number = self.picker.currentIndex() + 1
        self.web.eval(f'document.getElementById("batch-{epoch}")?.querySelector("#note-{number}")?.classList.add("current")')
        self.web.eval(_RENDER % (epoch, ui("适合窗口", "Fit to window"), ui("放大原图", "Enlarge image")))

    def _poll(self):
        epoch = self._epoch
        elapsed = monotonic() - self._render_started
        if elapsed >= 18:
            self._render_failed()
            return
        if elapsed > .8 and self._timer.interval() != 150:
            self._timer.setInterval(150)
        if self._poll_pending:
            return
        self._poll_pending = True

        def result(status):
            if (self._closed or sip.isdeleted(self) or self._epoch != epoch
                    or not self._timer.isActive()):
                return
            self._poll_pending = False
            if monotonic() - self._render_started >= 18 or status == "failed":
                self._render_failed()
            elif status is None:
                # A fast revision can replace the page before its initial
                # eval runs. The JS checks both the epoch and the absence
                # of a render state. Never restart a running/failed check
                # or extend the original deadline.
                self._begin_preview(epoch)
            elif status == "ready":
                self._timer.stop()
                self._ready = True
                self._reveal()
                self._sync()

        self.web.evalWithCallback(
            f'document.getElementById("batch-{epoch}")?.dataset.render', result
        )

    def _render_failed(self):
        self._timer.stop()
        self._error = ui("未能显示完整预览，请核对公式和图片，修订后保存或重新打开。",
            "Incomplete preview. Check formulas and images, then save edits or reopen.")
        self._sync()

    def _sync(self, *_):
        if self._loading or self._closed:
            return
        changed = self._changes()
        dirty = bool(changed or self._conflicts)
        from . import incremental
        incremental.sync(self, dirty)
        list_only = dirty and not self._conflicts and self._only_selection()
        stale = self._incoming is not None or self._refresh_required
        trial = self.mode == "trial"
        editing = self.mode == "edit"
        checking = self.mode == "review"
        keeping = self.mode == "keep"
        self.modes.setEnabled(not (dirty or self._busy))
        self.modes.select(self.mode)
        list_page = (keeping or self.receipt) and not self.panel.isHidden()
        self.target.setVisible(not (self.draft or list_page or self._conflicts))
        exposed = bool(self.owner and self.draft and checking and not self._conflicts
                       and not self.task.get("scope_closed"))
        active = self.task.get("origin_rules", {}).get("active", [])
        self.guidance.setText(ui(f"沿用 {len(active)} 条", f"Reuse {len(active)}") if active else ui("出题要求", "Instructions"))
        self.guidance.setVisible(bool(exposed and active and self.width() >= 685))
        self.guidance.setEnabled(not (dirty or stale or self._busy))
        selected_row = self.items[self.picker.currentIndex()] if self.picker.currentIndex() >= 0 else {}
        tracked = self._delta.get(selected_row.get("id"), {}).get("changes", [])
        before = selected_row.get("edit_target", {}).get("before", {})
        can_learn = (any(c["field"] in ("front", "back", "extra") for c in tracked)
                     or any(f in before and before[f] != selected_row.get(f, "") for f in ("front", "back", "extra")))
        # Do not promote an earlier trial as though it included a later manual edit.
        self._adopt_trial = bool(self.task.get("_local_edits", {}).get("trial_applied")
                                 and not (can_learn and self.task.get("origin_rules", {}).get("local_lesson")))
        self.remember.setText((ui("留在本课", "Keep in course") if self._adopt_trial else ui("记住问法", "Remember style")) if self.width() < 550 else
                              ui("把试用留在本课", "Save trial to course") if self._adopt_trial else ui("以后也这样问", "Ask this way again"))
        self.remember.setVisible(bool(exposed and selected_row and (can_learn or self._adopt_trial)))
        self.remember.setEnabled(not (dirty or stale or self._busy))
        self.heading.setVisible(not (self.draft or list_page))
        self.summary.setVisible(not (self.draft or list_page or self._conflicts))
        self.trial_tip.setVisible(bool(trial and self._updated_checks))
        self.trial_tip.setText(ui("收到复核意见，题面未变", "Review received. Questions unchanged."))
        # Hide the entire earlier face (including scratch work and the
        # WebView's accessible subtree) while solving its variation.
        masked = self._active_exercise() is not None and not self._conflicts
        self.resume_exercise.setVisible(masked)
        if self.mode == "trial":
            self.detail.setVisible(not masked and not self._conflicts)
        self.trial.sync()
        self._show_request()
        if trial and self.draft:
            # A request or feedback text can itself have the answer.
            self.request.setText(ui("已收到新版，请核对修改", "New version received. Review changes.") if stale else
                                 ui("等待已有助手修订", "Waiting for assistant edits") if waiting_for_edit(self.task) else "")
            self.request.setToolTip("")
            self.request.setVisible(bool(self.request.text()))
        edited = set(self._delta).union(row["id"] for row in changed if set(row) != {"id", "selected"})
        self.panel.update_rows(self.items, self.picker.currentIndex(), edited, bool(
            self.on_request_batch and self.draft and not (dirty or stale or self._busy or self.task.get("scope_closed"))
        ), dirty, waiting_for_edit(self.task) and not stale, mode=self.mode, issues=self.progress.issues)
        self.panel.footer.setEnabled(not stale)
        self.panel.list.setEnabled(not (stale and keeping))
        self.panel.all.setEnabled(self.panel.all.isEnabled() and not stale)
        self.undo_info.setVisible(list_page and self.receipt and not self._conflicts and
                                  (self.receipt or any(i["selected"] for i in self.items))
                                  and (self.width() > 560 or not self._undo_selection and not self.receipt))
        self.clean.setText(ui("清除本地记录", "Clear local copy"))
        self.clean.setToolTip(ui("只清除这批草稿和来源的本地正文，保留 Anki 笔记。", "Clear this batch’s local drafts and sources. Keep notes in Anki."))
        self.browse.setText(ui("在 Anki 查看", "View in Anki"))
        self.resume.setText(ui("继续本课", "Continue course") if self.task.get("course_id") else ui("回工作台", "Workbench"))
        self.undo.setVisible(keeping and bool(self._undo_selection) and not self._conflicts)
        self.panel.suggest.setVisible(bool(self.on_course and self.progress.issues and editing))
        for control in (self.picker, self.selected, self.reverse):
            control.setEnabled(not self._conflicts)
        self.source.setVisible(not dirty and bool(self.source.text()))
        if self._refresh_required:
            self.load_new.setText(ui("正在核对…", "Checking…") if self._fetching else ui("重试查询", "Retry lookup"))
        elif self.receipt:
            self.load_new.setText(ui("重新查回执", "Check receipt again"))
        if not self._fetching and (self._scope_notice or self._retitle_incoming()):
            self.load_new.setText(ui("重新核对清单", "Recheck list"))
        self.load_new.setVisible(stale or bool(self.owner and self.receipt and self.task["state"] != "done"))
        self.load_new.setEnabled(not self._fetching)
        self.save.setEnabled(not stale and not self._conflicts and dirty)
        self.cancel_action.setEnabled(not stale and not self._conflicts)
        self.withdraw.setEnabled(not (stale or dirty or self._busy or self.task.get("scope_closed")))
        self.reopen_request.setEnabled(self.withdraw.isEnabled())
        selected = [item for item in self.items if item["selected"]]
        structural = any(structure_change(item) for item in selected)
        duplicates = sum(bool(item.get("duplicate")) for item in selected)
        count = len(selected) - duplicates
        warnings = sum(needs_attention(item) for item in selected if not item.get("duplicate"))
        self.tabs.setTabEnabled(0, not dirty or list_only)
        self.tabs.setTabVisible(1, not (trial or editing or keeping))
        preview = studio_edit.sync(self, selected_row, dirty)
        self.share.setVisible(checking and self.width() >= 490 and self._can_share(dirty))
        self.to_keep.setText(ui("回到写入清单", "Back to list") if keeping else ui("看写入清单", "Review list"))
        self.to_keep.setVisible(bool(self.draft and not dirty and (checking or keeping and not list_page)))
        self.to_trial.setText(ui("重看修改", "Review changes") if self.progress.revisit else ui("回到试学", "Back to trial"))
        self.to_trial.setVisible(bool(self.draft and checking and self.progress.queue and not dirty))
        self.actions_box.setVisible(not (trial or editing or stale or self._conflicts))
        show_save = bool(self.draft and dirty and (not list_only or self._error or waiting_for_edit(self.task)))
        self.save.setVisible(show_save and not self._conflicts)
        self.approve.setEnabled(bool(
            self.draft and keeping and list_page
            and not dirty and not stale and not self.task.get("scope_closed") and self._ready and count
            and not self._busy and not self._error and not self.task.get("problems") and not structural
        ))
        edits = sum(bool(i.get("edit_target")) for i in selected if not i.get("duplicate"))
        verb = ui("更新", "update") if edits and edits == count else ui("保存", "save") if edits else ui("写入", "write")
        total = self.task.get("preview_cards", 0)
        covered = all(i.get("match", {}).get("decision") == "covered" and not i["selected"] for i in self.items)
        self.approve.setVisible(self.draft and keeping and list_page and not stale and not show_save and not covered)
        self.approve.setText(ui("正在核算清单…", "Checking list…") if list_only else
                             ui("请先勾选", "Select notes first") if not count else
                             ui("确认写入", "Confirm write"))
        self.approve.setAccessibleDescription(self.panel.summary.impact.text() if list_page else "")
        if self.task.get("scope_closed"):
            self.approve.setText(ui("需重新授权", "Renew access"))
        elif self.panel.groups.get("blocked"):
            self.approve.setEnabled(False)
            if self.deck_comparison.isVisible() and self.deck_comparison.reload.isVisible():
                self.approve.hide()
            self.approve.setText(ui("处理冲突后写入", "Resolve conflicts first"))
        from .write_list import selection_scope
        selection_scope(self, list_page)
        signals = self.task.get("set_hints", []) if (checking or editing) and not dirty and self.draft else []
        index = {r["id"]: n for n, r in enumerate(self.items, 1)}
        tips = []
        for h in signals:
            numbers = ui("、", ", ").join(str(index[k]) for k in h["ids"] if k in index)
            tips.append(ui(f"第 {numbers} 题　", f"Questions {numbers}  ") + h["hint"])
        self.set_hint.setVisible(bool(tips))
        self._group_hints = tips
        self.set_more.setVisible(len(tips) > 1 or any(len(t) > 90 for t in tips))
        first = tips[0] if tips else ""
        self.set_hint.setText(first if len(first) <= 90 else first[:89] + "…")
        self.review_status.setText("" if self.draft else content_status(self.items))
        self.review_status.setVisible(bool(self.review_status.text()) and not list_page)
        if not self.draft:
            stats = Counter(receipt_status(i) for i in self.items)
            cards = sum(len(i.get("card_ids", [])) for i in self.items if i.get("status") in ("created", "updated"))
            if self.task["state"] == "done":
                deck = self.task["deck"]
                self.heading.setText(ui(f"已写入「{deck}」", f"Saved to “{deck}”") if cards else
                                     ui("本批没有新增或更新", "No notes added or updated"))
            self.summary.setText(("" if self.task["state"] == "done" else self.task["deck"] + "    /    ") + "   ·   ".join(
                [ui(f"{label} {stats[key]} 条笔记", f"{_STATUS_EN.get(key, label)} {stats[key]}") for key, label in _STATUS.items() if stats[key]]
                + [card_receipt(self.items)]
            ))
            skipped = [i for i in self.items if i.get("status") == "skipped"]
            duplicates = sum(bool(i.get("duplicate")) for i in skipped)
            history = [i for i in self.items if i.get("status") in ("created", "updated")]
            same = sum((i.get("current") or {}).get("state") == "unchanged" for i in history)
            details = [ui(f"当前一致 {same} / {len(history)} 条", f"Still match {same} / {len(history)}")] if history else []
            if skipped:
                from .write_list import receipt
                grouping = receipt(skipped)
                omitted = grouping["excluded"]
                duplicates = grouping["repeats"]
                if grouping["covered"]:
                    details.append(ui(f'已覆盖 {grouping["covered"]} 条', f"Covered {grouping['covered']}"))
                if grouping["pending"]:
                    details.append(ui(f'待确认 {grouping["pending"]} 条', f"Pending {grouping['pending']}"))
                if duplicates:
                    details.append(ui(f"重复 {duplicates} 条", f"Duplicates {duplicates}"))
                if omitted:
                    details.append(ui(f"排除 {omitted} 条", f"Excluded {omitted}"))
            self.target.setText(ui("提交回执　·　", "Receipt · ") + "　·　".join(details) if details else ui("本机任务记录", "Local task record"))
            hint = ""
            if self.task["state"] == "unavailable":
                hint = ui("目标或模板已变化。保留历史结果，当前无法重新渲染此模板。",
                    "Target or template changed. Historical results remain available, but this template cannot be rendered.")
            elif self.task["state"] == "cancelled":
                hint = ui("已取消写入。可保留此记录以供查阅，或清除本机保存的正文。",
                    "Write cancelled. Keep this record or clear the locally stored content.")
            elif stats["uncertain"]:
                hint = ui("先查回执，只核对结果，不会再次写入。",
                    "Check the receipt. This will not write any notes again.")
            if self.task.get("undo_warning"):
                hint = (ui("有项目结果不明，请先核对。", "Check uncertain outcomes first. ") if stats["uncertain"] else "") + problem_text(self.task["undo_warning"])
        else:
            budget = (self.task.get("project") or {}).get("remaining")
            if budget is None:
                budget = (self.task.get("preferences") or {}).get("budget")
            generated = ui("保存后重算卡数", "Recalculate cards after saving") if dirty else ui(f'预计 {self.task["preview_cards"]} 张卡', f"Estimated cards {self.task['preview_cards']}")
            allocation = (self.task.get("project") or {}).get("allocated")
            if allocation is not None and not keeping:
                generated += ui(f' / 本批分配 {allocation} 张　·　任务上限 {self.task["project"]["budget"]} 张',
                    f" / Batch {allocation} · Project limit {self.task['project']['budget']}")
            elif budget is not None and not keeping:
                generated += ui(f" / 预算 {budget} 张", f" / Budget {budget}")
            excluded = len(self.items) - len(selected)
            counts = [ui(f"保留 {len(selected)} 条", f"Keep {len(selected)}")] if dirty else []
            if not dirty and (count > edits or not edits):
                counts.append(ui(f"新增 {count - edits} 条", f"Add {count - edits}"))
            if edits and not dirty:
                counts.append(ui(f"原位更新 {edits} 条", f"Update in place {edits}"))
            counts.append(generated)
            if excluded:
                counts.append(ui(f"排除 {excluded} 条", f"Exclude {excluded}"))
            if duplicates and not dirty:
                counts.append(ui(f"跳过重复 {duplicates} 条", f"Skip duplicates {duplicates}"))
            if warnings and not dirty and not keeping:
                counts.append(ui(f"请核对 {warnings} 条", f"Check {warnings}"))
            if keeping and not dirty and self.progress.revisit:
                counts.append(ui(f"修改后待重看 {len(self.progress.revisit)} 张", f"Revisit after edits {len(self.progress.revisit)}"))
            mixed = incremental.summary(self.items) if not dirty else ""
            self.summary.setText(mixed or "  ·  ".join(counts))
            if stale and (self._scope_notice or self._retitle_incoming()):
                hint = self._scope_notice or ui("这道题刚才重名，请重新核对", "This prompt collided with another note. Check again.")
            elif stale and (lost := self._lost_selection()):
                positions = ui("、", ", ").join(lost[:4]) + ("…" if len(lost) > 4 else "")
                hint = ui(f"第 {positions} 条检测到重复，已取消选择，请重新核对。", f"Duplicates found at {positions}. Deselected. Check again.")
            elif stale:
                hint = (ui("已有新版本。其他字段可以合并，冲突时可分别选择要保留的内容。",
                    "New version available. Merge other fields and choose which conflicting edits to keep.") if dirty else
                        ui("任务有更新。当前内容已锁定，请先加载新预览。", "Task updated. The current draft is locked. Load the new preview first."))
            elif self._conflicts:
                hint = ""
            elif dirty and any(i.get("png") and prior.get("png") and i["png"] != prior["png"]
                               for i, prior in zip(self.items, self.task["items"])):
                hint = ui("图片有变化。请按当前图片核对答案、图注、图证位置和遮挡框，再保存。",
                    "Image changed. Check the answer, caption, evidence markers and masks against it before saving.")
            elif list_only:
                hint = (ui("保存清单会撤销正在等待的修改请求。也可先撤销选取，等新题回来。",
                    "Saving the list cancels pending revisions. You can undo selection and wait instead.") if waiting_for_edit(self.task)
                        else "")
            elif dirty:
                hint = ""
            elif self.task.get("problems") or structural:
                from .write_list import blocked_reason
                reason = blocked_reason(self)
                hint = reason or next(iter(self.task.get("problems", [])), ui("卡片结构变化，请核对后再保存。", "Card structure changed. Check before saving."))
                for number, row in enumerate(self.items, 1):
                    if row["id"] + " · " in hint:
                        hint = hint.replace(row["id"] + " · ", ui(f"第 {number} 条 · ", f"Note {number} · "), 1)
                        break
            elif covered:
                hint = ""
            elif not count:
                hint = "" if list_page or not selected else ui("所选笔记已存在，不会重复写入。", "Selected notes already exist. No duplicates will be written.")
            elif checking and not preview:
                hint = ""
            elif not self._ready:
                hint = ui("正在加载正反面、公式和图片…", "Loading card sides, formulas and images…")
            elif self.rule_tip and checking and preview and not self.task.get("budget_notice"):
                hint = self.rule_tip
            elif self.task.get("budget_notice") or self.task.get("template_warnings"):
                warnings = self.task.get("template_warnings", [])
                if warnings and self.task.get("kind") in ("reverse", "optional_reverse"):
                    warnings = ([ui("双向卡的补充和来源只留在草稿里。", "Extra information and sources stay in this draft.")]
                                if list_page and any(i.get("extra") or i.get("caption") or i.get("evidence")
                                                     or i.get("quote") for i in selected) else [])
                hint = " ".join(filter(None, [self.task.get("budget_notice"), *warnings]))
            elif keeping:
                hint = ui("确认后，尚未返回的修改请求将失效。", "Confirming will invalidate pending revision requests.") if waiting_for_edit(self.task) else ""
            else:
                hint = ""
        if list_page and self.panel.groups.get("blocked") and not (stale or dirty):
            from .write_list import blocked_reason
            hint = blocked_reason(self)
        if ((checking and selected_row.get("conflict") or list_page and self.panel.groups.get("blocked"))
                and self.deck_comparison.isVisible() and not stale and not dirty):
            hint = ""
        if self.draft and self.task.get("scope_closed") and not stale:
            hint = ui("旧题访问已关闭。请在连接设置中重新允许本牌组，再打开草稿。",
                "Existing note access is off. Allow this deck under Connection, then reopen the draft.")
        self.notice.setText(ui("正在处理，请稍候…", "Working…") if self._busy and not self._selection_save else self._error or hint)
        self.notice.setVisible(bool(self.notice.text()))
        warning = bool(self._error or stale or self._conflicts or self.task.get("problems") or
                       self.task.get("undo_warning") or self.task.get("budget_notice"))
        tone = "warning" if warning else "muted"
        if self.notice.property("af") != tone:
            self.notice.setMargin(9 if warning else 0)
            self.notice.setProperty("af", tone)
            self.notice.style().unpolish(self.notice)
            self.notice.style().polish(self.notice)
            self.notice.updateGeometry()

    def _open_hints(self):
        box = QMessageBox(self)
        box.setWindowTitle(ui("整组核对", "Review batch"))
        box.setTextFormat(Qt.TextFormat.PlainText)
        box.setText("\n\n".join(self._group_hints))
        box.exec()

    def _can_share(self, dirty):
        return bool(self.on_share and self.draft and not dirty and not self._incoming and not self._refresh_required and not waiting_for_edit(self.task)
                    and any(i["selected"] for i in self.items)
                    and not self._closed and not self._busy and not self.task.get("scope_closed"))

    def _share(self):
        if self._can_share(self._conflicts or self._changes()):
            self.on_share(self.task)

    def _approve(self):
        self._sync()
        if self.panel.show_selected.isVisible() and self.approve.isHidden():
            self.panel.selected_view()
        elif self.approve.isEnabled() and self.approve.isVisible():
            self._call(self.on_approve)

    def _clean(self):
        answer = QMessageBox.question(
            self, ui("清除本地记录正文", "Clear local content"),
            ui("清除本批卡片内容和来源，保留防止重复提交所需的标识。已写入 Anki 的笔记不会被删除。继续吗？",
                "Clear the cards and sources in this batch? Identifiers needed to prevent duplicate submissions will be kept. Notes written to Anki will remain."),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer == QMessageBox.StandardButton.Yes:
            self._call(self.on_clean)

    def _call(self, action, *args):
        if self._busy or self._closed or self._refresh_required or self._incoming and self.draft:
            return
        self._busy = True
        self._sync()
        self.setEnabled(False)
        action(*args)

    def error(self, message):
        if not self._closed and not sip.isdeleted(self):
            self._busy = False
            self._selection_save = False
            self._next_mode = None
            self._error = str(message)
            self.setEnabled(True)
            self._sync()

    def _dispose(self, *_):
        if not self._closed:
            pending = self._autosave.isActive()
            self._autosave.stop()
            if self.draft and (pending or self._changes() or self._conflicts or self.progress.all):
                self._checkpoint()
            self._closed = True
            self._save_list.stop()
            self._waiting.stop()
            self._timer.stop()
            self._stop_occlusion()
            self.web.cleanup()
