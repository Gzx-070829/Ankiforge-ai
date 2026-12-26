"""UI lifetime, explicit opt-in, and Anki's serial collection operation queue."""

from __future__ import annotations

from .ui_locale import problem_text, ui
import secrets
import threading
import weakref
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

from aqt import dialogs, mw
from aqt.operations import CollectionOp, QueryOp
from aqt.qt import (
    QDialog, QHBoxLayout, QLabel, QListWidget, QMessageBox, QPlainTextEdit,
    QPushButton, QTimer, QVBoxLayout, Qt, QComboBox, QFormLayout, QLineEdit,
    QSpinBox, QScrollArea, QWidget, QTabWidget, sip,
)

from ..agent.collection import Problem, Target
from ..agent.edits import checkpoint
from ..agent.dispatch import MainQueue
from ..agent.service import Service, build_info
from ..agent import review, templates
from ..agent.transport import Bridge
from .agent_review import ReviewDialog
from .review_handoff import HandoffDialog

_current = None


def _message(exc):
    return problem_text(str(exc)) if isinstance(exc, Problem) else ui("操作未完成，请重新打开任务核对状态。", "Could not finish. Reopen the task to check its status.")


def _warn(message):
    QMessageBox.warning(mw, "AnkiForge AI", message)


def agent_connection_enabled():
    return bool(_current and _current.col is mw.col and _current.bridge and not _current.stopped.is_set())


def isolated_route():
    """An opted-in lab may supply a verified, session-specific CLI. Never read the link."""
    tool = getattr(_current, "isolated_cli", None)
    if not tool or _current.stopped.is_set():
        return ""
    skill = tool.parent.parent / "SKILL.md"
    return ui(
        f"只用本次独立库。先读「{skill}」。每次请求都用 Python 运行「{tool}」，"
        f'加 --link "{_current.link}"。不要读出连接文件，也不要改用默认连接。断开就停。',
        f"Use this isolated profile only. Read “{skill}”. Run “{tool}” with Python "
        f'and --link "{_current.link}" on every request. Never read the link contents, '
        "fall back to a default connection or continue when disconnected.")


def _refresh_agent_status():
    from .. import _dialog_instance
    if _dialog_instance and not sip.isdeleted(_dialog_instance) and hasattr(_dialog_instance, "refresh_agent_status"):
        _dialog_instance.refresh_agent_status()


def shutdown(*_args):
    global _current
    from .. import _dialog_instance
    if _dialog_instance and not sip.isdeleted(_dialog_instance):
        _dialog_instance.close_for_profile()
    if _current:
        _current.stop()
        _current = None
    from .studio_appearance import reset_cache
    reset_cache()


def active():
    global _current
    if _current and _current.col is not mw.col:
        shutdown()
    if not mw.col:
        raise Problem(ui("请先打开 Anki 用户配置。", "Open an Anki profile first."))
    if _current is None:
        _current = Controller()
    return _current


def open_tasks():
    try:
        active().show_tasks()
    except Problem as exc:
        _warn(str(exc))


def local_preferences():
    owner = active()
    return Service(owner.path, Target(owner.col), owner.session).profile()


def local_models():
    return Target(active().col).capabilities()["models"]


def review_local(parent_widget, *, source, goal, method, items, deck_id=None, model_id=None,
                 preferences=None, origin="workbench", task_id=None, on_saved=None, on_finish=None):
    """Provider output follows the same path as external drafts."""
    try:
        owner = active()
    except Problem as exc:
        (on_finish or _warn)(str(exc))
        return
    if getattr(parent_widget, "_saving_draft", False):
        return
    parent_widget._saving_draft = True
    task_id = task_id or "local_" + secrets.token_hex(12)

    def submit(service, restart_from=None):
        caps = service.request({"op": "capabilities"})
        mid = model_id or caps["model_id"]
        if mid is None:
            raise Problem(ui("找不到兼容问答模板。请在“草稿与 Agent → 连接与模板”创建独立的问答类型。",
                "No compatible note type found. Create a separate Basic type under Access."))
        request = dict(op="submit", session=owner.session, id=task_id,
                       deck_id=deck_id or caps["deck_id"], model_id=mid,
                       **({"source": source} if source else {}),
                       goal=goal, method=method, items=items, preferences=preferences or {})
        return service.local_batch(request, origin, restart_from)

    def finish(result):
        if owner.stopped.is_set() or sip.isdeleted(parent_widget) or getattr(parent_widget, "_disposed", False):
            return  # Never ask a closed workbench to start another batch.
        declined = False
        if isinstance(result, dict) and result.get("restart_from"):
            choice = QMessageBox.question(
                parent_widget, ui("重新开一批草稿", "Start a new draft batch"),
                result["message"] + ui("要用工作台当前内容另开一批吗？原记录不变，新草稿须重新预览和确认。",
                    "Start a new batch from the current workspace? The original stays unchanged. Preview and confirm the new draft separately."),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if choice == QMessageBox.StandardButton.Yes:
                prior = result["restart_from"]
                owner.run(lambda service: submit(service, prior), finish, finish)
                return
            result = result["previous"]
            declined = True
        parent_widget._saving_draft = False
        if isinstance(result, str):
            (on_finish or _warn)(result)
        elif result and not owner.stopped.is_set():
            if on_finish:
                if declined or result["state"] == "unavailable":
                    on_finish(ui("草稿未创建。原记录和文字都已保留。", "Draft not created. Your text and previous record remain."))
                    return
                on_finish("")
            if on_saved and not declined and result["state"] != "unavailable":
                on_saved()
            if origin == "workbench" and not on_finish:
                owner._sources[result["id"]] = parent_widget
            owner.present(result)
        elif on_finish:
            on_finish(ui("内容还在这里，可以重新保存。", "Your text is here. You can save again."))

    owner.run(submit, finish, finish)


class Controller:
    def __init__(self):
        self.col = mw.col
        self.path = Path(mw.pm.profileFolder()) / "ankiforge-review.sqlite3"
        self.link = Path.home() / ".ankiforge" / "link.json"
        self.session = secrets.token_urlsafe(24)
        self.stopped = threading.Event()
        self._dispatch = MainQueue(mw.taskman.run_on_main, self._handle)
        self.queue = self._dispatch.queue
        self._scope_version = 0
        self.project_epoch = 0
        self.last_rpc = None
        self.bridge = self.manager = None
        self._allowed_deck = None
        self.windows = {}
        self.material_reads = {}
        self._sources = weakref.WeakValueDictionary()
        self._review_grant = None
        self._expiry = QTimer(mw)
        self._expiry.setSingleShot(True)
        self._expiry.setTimerType(Qt.TimerType.PreciseTimer)
        self._expiry.timeout.connect(self._revoke)
        self._buffers = {}
        self._saves = ThreadPoolExecutor(max_workers=1, thread_name_prefix="AnkiForgeEdits")

    def stop(self):
        self.stopped.set()
        from .variation import shutdown_variations
        shutdown_variations(self)
        self.disconnect()
        self._expiry.deleteLater()
        for window in list(self.windows.values()):
            window.reject()
        if self.manager:
            self.manager.reject()
        self._saves.shutdown(wait=True)

    def disconnect(self):
        self._revoke()
        self.allowed_deck = None
        if self.bridge:
            self.bridge.close()
            self.bridge = None
        self.session = secrets.token_urlsafe(24)
        self.last_rpc = None
        self.material_reads.clear()
        self._dispatch.disconnect()
        if not self.stopped.is_set():
            for dialog in list(self.windows.values()):
                if not sip.isdeleted(dialog):
                    dialog.expire_batch()
        _refresh_agent_status()

        if not self.stopped.is_set():
            self._refresh_variations()

    def _refresh_variations(self, ident=None):
        if (not self.stopped.is_set() and (getattr(self, "_variation_windows", None)
                                           or getattr(self, "_variation_history", None))):
            from .variation import refresh_variations
            refresh_variations(self, ident)

    def connect(self):
        if not self.bridge:
            session = self.session
            bridge = Bridge(self.link, lambda req: self.dispatch(req, session))
            bridge.start()
            self.bridge = bridge
            _refresh_agent_status()
            self._refresh_variations()

    def dispatch(self, req, session):
        if self.stopped.is_set() or self.session != session:
            return {"error": "连接已关闭。"}
        return self._dispatch.call((req, session, self._scope_version, self._review_grant, self.project_epoch))

    def _handle(self, entry, done):
        req, session, scope, grant, epoch = entry
        if self.stopped.is_set() or session != self.session:
            done({"error": "连接已关闭。"})
            return

        def request(service):
            if req["op"] == "project" and epoch != self.project_epoch:
                raise Problem("任务范围已变，请重新核对。")
            if session != self.session or scope != self._scope_version:
                raise Problem("连接已变化。")
            if req["op"] == "project":
                current = service.still_current
                service.still_current = lambda: current() and epoch == self.project_epoch
            return service.request(req, wire=True)

        def success(view):
            if req["op"] == "project" and epoch != self.project_epoch:
                done({"error": "任务范围已变，请先查询进度。"})
                return
            if session != self.session or self._scope_version != scope:
                done({"error": "连接或牌组权限已变化，请核对原任务。"})
                return
            if (req["op"] == "review" and view.get("phase") in ("prepare", "image")
                    and ("source" in view or "image_png" in view or req.get("handoff_code"))):
                if not grant or self._review_grant is not grant or not grant.matches_reply(view, session):
                    done({"error": "本版原件授权已变化，请在 Anki 重新选择。"})
                    return
            if (grant and self._review_grant is grant and view.get("id") == grant.key[0]
                    and "state" in view and not grant.permits(view, session)):
                self._revoke()
            self.last_rpc = req["op"]
            if self.manager:
                self.manager.update_button()
            done(Service.public(view, req))
            if req["op"] == "status" and view.get("id") in self.windows:
                # A compact status is not a rendered approval. Retire the
                # visible button without another collection scan on each poll.
                self.windows[view["id"]].observe_status(view)
            if req["op"] == "project" and req.get("action") in ("status", "read", "image"):
                self._record_read(req, view)
            edited = req["op"] in ("submit", "revise", "review", "project") and view.get("state") == "draft"
            if req["op"] == "open" or (edited and not req.get("defer_open")):
                self.present(view, automatic=edited)
            elif edited and view["id"] in self.windows:
                self.windows[view["id"]].offer(view)
            if req["op"] == "capabilities" or edited or (req["op"] == "project" and req.get("action") not in (
                    "read", "image", "status", "coverage", "feedback", "selection", "variation_image")):
                self.learning_changed()
            if req["op"] == "project" and req.get("action") in ("variation", "variation_reply"):
                self._refresh_variations(view["id"])
            if req["op"] == "project" and req.get("action") == "change":
                self.refresh_batches(view)

        self.run(request, success, lambda msg: done({"error": msg}))

    def run(self, callback, success, failure=_warn, write=False):
        def alive():
            return not self.stopped.is_set() and self.col is mw.col

        def operation(col):
            if self.stopped.is_set() or col is not self.col:
                raise Problem("原学习库已关闭。")
            service = Service(self.path, Target(col), self.session, lambda: self.allowed_deck,
                              review_grant=self._review_grant)
            service.feedback_epoch = self._scope_version
            service.still_current = lambda: (not self.stopped.is_set() and self.col is col and
                                            self.session == service.session and
                                            self._scope_version == service.feedback_epoch)
            if write:
                task, changes = callback(service)
                return SimpleNamespace(task=task, changes=changes)
            value = callback(service)
            if isinstance(value, dict) and value.get("state") == "draft" and "snapshot" in value:
                value["_local_edits"] = service.local_edits(value)
            return value

        def failed(exc):
            if alive():
                failure(_message(exc))

        if write:
            job = CollectionOp(parent=mw, op=operation).success(
                lambda result: success(result.task) if alive() else None)
        else:
            job = QueryOp(parent=mw, op=operation,
                          success=lambda result: success(result) if alive() else None)
        job.failure(failed).run_in_background()

    @property
    def allowed_deck(self):
        return self._allowed_deck

    @allowed_deck.setter
    def allowed_deck(self, deck):
        if deck != self._allowed_deck:
            self._revoke()
            self._scope_version += 1
            self._allowed_deck = deck
            self._refresh_variations()

    def _revoke(self, ident=None):
        grant = self._review_grant
        if grant and (ident is None or ident == grant.key[0]):
            grant.revoke()
            self._review_grant = None
            self._expiry.stop()
            dialog = self.windows.get(grant.key[0])
            if dialog and not sip.isdeleted(dialog):
                dialog.share.setText(ui("请 Agent 复核", "Ask for review"))

    def _source(self, task):
        panel = self._sources.get(task["id"])
        if (not panel or sip.isdeleted(panel) or panel._disposed or panel._collection is not self.col
                or self.col is not mw.col):
            return None
        text, _ = panel._local_material()
        return text if review.matches_source(task, text) else None

    def _share(self, dialog, shown):
        if not self.bridge:
            self.show_tasks()
            self.manager.tabs.setCurrentIndex(1)
            self.manager.toggle.setFocus()
            return
        ident, session, scope = shown["id"], self.session, self.allowed_deck
        old = self._review_grant
        active = ""
        if old and old.key[0] == ident:
            active = ui("和", " and ").join(label for flag, label in ((old.source, ui("整份原文", "full source")), (old.images, ui("随卡图片", "attached images"))) if flag) or ui("摘录", "excerpt")

        def apply(original, pictures, *, revoke=False, discover=False):
            if revoke:
                if not active or not old or old is not self._review_grant:
                    return ui("授权已变化，请重新查看当前请求。", "Permissions changed. Review the current request again.")
                self._revoke(ident)
                return ""
            if (self.stopped.is_set() or session != self.session or scope != self.allowed_deck
                    or dialog._closed or dialog.task is not shown or dialog._incoming
                    or self._review_grant is not old or not dialog._can_share(dialog._changes() or dialog._conflicts)):
                return ui("任务或权限已有变化，请关闭此窗口并重新核对。", "The task or permissions changed. Close this window and check again.")
            text = self._source(shown) if original else None
            if original and not text:
                return ui("工作台已关闭或原文已改动，请取消原文选项。", "The workspace closed or the source changed. Deselect the full source.")
            new = review.Handoff(shown, session, source=text, pictures=pictures, discover=discover)
            self._revoke()
            self._review_grant = new
            self._expiry.start(600000)
            dialog.share.setText(ui("管理复核授权", "Review permissions"))
            return new.handoff

        window = HandoffDialog(dialog, shown, chars=len(self._source(shown) or ""),
                               active=active, other=bool(old and not active), apply=apply,
                               active_handoff=old.handoff if active else None)
        window.open()

    def _record_read(self, req, view):
        # A successful tool response only proves data was returned. Never
        # imply that the host has started reasoning or examined an image.
        from .. import _dialog_instance
        key = (req.get("id"), view.get("version"))
        if not all(key):
            return
        if len(self.material_reads) > 100:
            self.material_reads.pop(next(iter(self.material_reads)))
        first = key not in self.material_reads
        counts = self.material_reads.setdefault(key, {"read": set(), "image": set()})
        action = req["action"]
        if action in counts:
            counts[action].update(req.get("sections") or [req.get("section")])
        if _dialog_instance and not sip.isdeleted(_dialog_instance):
            page = getattr(_dialog_instance, "learning", None)
            if page and not page._closed and page.project and key == (page.project["id"], page.project["version"]):
                page.details.received()
            elif first and page and not page._closed and not page.project:
                page.updated()

    def learning_changed(self):
        from .. import _dialog_instance
        if (_dialog_instance and not sip.isdeleted(_dialog_instance) and
                not _dialog_instance._session_torn_down and hasattr(_dialog_instance, "learning")):
            _dialog_instance.learning.updated()

    def refresh_batches(self, project):
        for batch in project.get("batches", ()):
            dialog = self.windows.get(batch["id"])
            if dialog and not sip.isdeleted(dialog) and dialog.draft:
                request = dict(op="status", id=batch["id"], session=self.session)
                self.run(lambda s, r=request: s.request(r), dialog.offer, dialog.error)

    def _resume(self, task):
        from .. import _open_from_anki
        main = _open_from_anki()
        main.show_learning(task.get("project", {}).get("id"))

    def review_failed(self, dialog, shown, message):
        """Offer the latest state without replacing the open question or the learner's edits."""
        if sip.isdeleted(dialog) or dialog._closed or dialog.task is not shown:
            return
        dialog.check_again(message)

    def review_status(self, dialog, shown):
        def deliver(task=None, failure=""):
            if not sip.isdeleted(dialog) and not dialog._closed and dialog.task is shown:
                dialog.received_status(task, failure)

        status = dict(op="status", id=shown["id"], session=self.session)
        self.run(lambda service: service.request(status), deliver, lambda message: deliver(failure=message))

    def _request_batch(self, dialog, task, ids, action, requirements, *, issues=None, discover=False):
        if not self.bridge:
            dialog.error(ui("请先开启本机连接，再交给 Agent 修订。", "Enable the local connection before requesting edits."))
            self.show_tasks()
            return
        session = self.session

        def ready(view):
            if session != self.session or dialog._closed or sip.isdeleted(dialog):
                return
            if dialog.task is not task or dialog._changes() or dialog._incoming:
                dialog.offer(view)
                return
            dialog.refresh(view)
            dialog.show_batch_instructions()

        def issue(service):
            if session != service.session:
                raise Problem(ui("连接已变化，请重新检查。", "The connection changed. Check it again."))
            return service.issue_batch(task, ids, action, requirements, issues=issues, discover=discover)

        self._revoke(task["id"])
        self.run(issue, ready, lambda message: self.review_failed(dialog, task, message))

    def _course(self, dialog, task, counts):
        from .course_suggestion import CourseSuggestion
        prompt = CourseSuggestion(dialog, self, task, counts)
        if not prompt.exec() or dialog._closed:
            return
        if prompt.saved_course:
            self.learning_changed()
            dialog.panel.help.setText(ui(f"已追加到「{prompt.saved_course}」，下次新建任务生效。", f"Added to “{prompt.saved_course}”. Applies to new tasks."))
        elif prompt.requirement:
            if dialog.task is not task or dialog._incoming:
                dialog.panel.help.setText(ui("草稿有更新。请重新查看题目后调整要求。", "The draft changed. Review the question again before revising the request."))
                return
            entry = dialog.panel.requirement
            text = " ".join(filter(None, (entry.text().strip(), prompt.requirement)))
            if len(text) > entry.maxLength():
                dialog.panel.help.setText(ui("补充内容太长，请先缩短原要求。", "The addition is too long. Shorten the original request first."))
                return
            entry.setText(text)
            entry.setFocus()

    def present(self, task, *, automatic=False):
        ident = task["id"]
        existing = self.windows.get(ident)
        if existing:
            existing.offer(task)
            if not automatic:
                existing.showNormal()
                existing.raise_()
                existing.activateWindow()
            return

        def checkpoint_local(buffer):
            self._buffers[ident] = buffer
            future = self._saves.submit(checkpoint, self.path, ident, task["collection"], buffer)

            def complete(f):
                failed = f.exception() is not None

                def report():
                    if self.stopped.is_set() or self._buffers.get(ident) is not buffer:
                        return
                    if failed:
                        _warn(ui("本地编辑尚未备份到磁盘。请先保留修改，并检查用户目录的空间和权限。",
                            "Edits have not been saved to disk. Keep a copy and check storage and permissions for your profile folder."))
                    elif not buffer:
                        self._buffers.pop(ident, None)

                if failed or not buffer:
                    mw.taskman.run_on_main(report)

            future.add_done_callback(complete)

        def save(changes):
            self._revoke(ident)
            shown = dialog.task
            request = dict(op="revise", id=ident, session=self.session,
                           version=shown["version"], changes=changes)

            def success(view):
                # The text edits have been published. Study progress remains local.
                dialog.refresh(view)
                # Reconcile ords with the published version. Even a completely
                # unchecked list can have marks the learner wants to recover.
                checkpoint_local(dict(version=view["version"], trial=dialog.progress.snapshot()) if dialog.progress.all else {})
                self.learning_changed()

            def failed(message):
                self.review_failed(dialog, shown, message)

            # Only a gesture made on the visible scope can grant a new selection.
            seen = dialog.task["snapshot"] if any(c.get("selected") or "old_card" in c or "cut" in c
                                                     for c in changes) else None
            self.run(lambda service: service.request(request, origin="editor", editor_snapshot=seen), success, failed)

        def action(method, write=False, clean=False):
            self._revoke(ident)
            shown = dialog.task

            def failed(message):
                if write or method is Service.withdraw_batch:
                    self.review_failed(dialog, shown, message)
                else:
                    dialog.error(message)

            def completed(view):
                if not dialog._closed:
                    if clean:
                        dialog.accept()
                    else:
                        dialog.refresh(view)
                self.learning_changed()

            self.run(lambda service: method(service, shown), completed, failed, write=write)

        def browse(query):
            browser = dialogs.open("Browser", mw)
            browser.search_for(query)
            dialog.accept()

        def closed(*_):
            self._revoke(ident)
            self.windows.pop(ident, None)
            if not dialog.draft:
                self._buffers.pop(ident, None)
            if self.manager and not self.stopped.is_set():
                self.manager.reload()
            if not self.stopped.is_set():
                self.learning_changed()

        local = getattr(self, "fixed_lesson", None) is not None
        dialog = ReviewDialog(mw, task, save, lambda: action(Service.commit, write=True),
                              lambda: action(Service.cancel), lambda: action(Service.clean, clean=True),
                              browse, owner=self, on_buffer=checkpoint_local,
                              on_share=None if local else lambda shown: self._share(dialog, shown),
                              on_request_batch=None if local else lambda *args, **kw: self._request_batch(dialog, *args, **kw),
                              on_continue=self._resume, on_course=self._course, on_withdraw=lambda: action(Service.withdraw_batch),
                              buffer=self._buffers.get(ident, task.get("_local_edits", {})))
        project = task.get("project", {}).get("id")
        reading = next((w for w in reversed(list(self.windows.values())) if automatic
                        and w.draft and w.isVisible() and not w.isMinimized()
                        and w.mode == "trial" and not w._closed), None)
        self.windows[ident] = dialog
        dialog.finished.connect(closed)
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        if reading:
            # Pre-render the next complete batch without stealing keystrokes.
            dialog.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
            dialog.show()
            dialog.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, False)
            reading.raise_()
            if project and project == reading.task.get("project", {}).get("id"):
                reading.offer_next(dialog)
        else:
            dialog.show()
            dialog.raise_()

    def show_tasks(self):
        if self.manager is None:
            self.manager = TaskWindow(self)
            self.manager.finished.connect(lambda *_: setattr(self, "manager", None))
        self.manager.show()
        self.manager.raise_()
        self.manager.reload()


class TaskWindow(QDialog):
    def __init__(self, owner):
        super().__init__(mw)
        from .learning_widgets import button, row as line, label as word
        from . import studio_settings
        self.owner = owner
        self.disconnected = self.revoked = False
        self.setWindowTitle(ui("AnkiForge · 连接与设置", "AnkiForge · Connection and settings"))
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.resize(716, 730)
        self.setMinimumSize(360, 430)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 12)
        layout.setSpacing(16)
        self.logo = word("", wrap=False)
        self.indicator = word("", wrap=False)
        layout.addLayout(line(self.logo, word("AnkiForge", "wordmark", wrap=False), None, self.indicator))

        def help_text(message):
            label = QLabel()
            label.setTextFormat(Qt.TextFormat.PlainText)
            label.setText(message)
            label.setWordWrap(True)
            return label

        self.tabs = QTabWidget()
        layout.addWidget(self.tabs, 1)
        home = QWidget()
        body = QVBoxLayout(home)
        self.tabs.addTab(home, ui("最近任务", "Tasks"))
        body.setContentsMargins(0, 18, 0, 0)
        self.tasks = QListWidget()
        body.addWidget(self.tasks, 1)
        row = QHBoxLayout()
        refresh = QPushButton(ui("刷新", "Refresh"))
        refresh.clicked.connect(self.reload)
        row.addWidget(refresh)
        show = QPushButton(ui("打开选中任务", "Open selected task"))
        show.clicked.connect(self.open_selected)
        self.tasks.itemDoubleClicked.connect(lambda *_: self.open_selected())
        row.addWidget(show)
        body.addLayout(row)

        self.access = studio_settings.Access(self, build_info())
        self.tabs.addTab(self.access, ui("连接与权限", "Access"))
        if not owner.bridge:
            self.tabs.setCurrentIndex(1)

        scroller = QScrollArea()
        scroller.setWidgetResizable(True)
        self.tabs.addTab(scroller, ui("学习偏好", "Preferences"))
        prefs = QWidget()
        scroller.setWidget(prefs)
        box = QVBoxLayout(prefs)
        box.addWidget(help_text(ui("开启连接后，助手可读取这些偏好。请勿填写隐私或密钥。",
            "Your assistant can read these preferences when connected. Leave out private details and keys.")))
        self.inputs = {}
        grid = QFormLayout()
        grid.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        box.addLayout(grid)
        for key, title, values in (
            ("level", ui("学习基础", "Experience"), ((ui("初学", "Beginner"), "beginner"), (ui("熟悉", "Familiar"), "familiar"), (ui("熟练", "Advanced"), "advanced"))),
            ("direction", ui("练习方向", "Practice"), ((ui("辨认", "Recognition"), "recognition"), (ui("主动回忆", "Active recall"), "recall"),
                                   (ui("应用", "Application"), "application"), (ui("主动表达", "Expression"), "expression"))),
            ("detail", ui("答案详略", "Answer detail"), ((ui("精简", "Brief"), "short"), (ui("结论与理由", "Conclusion and reasoning"), "standard"), (ui("展开解释", "Detailed"), "detailed"))),
        ):
            combo = QComboBox()
            combo.addItem(ui("按本次目标", "Use task goal"), "")
            for label, value in values:
                combo.addItem(label, value)
            self.inputs[key] = combo
            grid.addRow(title, combo)
        self.budget = QSpinBox()
        self.budget.setRange(0, 30)
        self.budget.setSpecialValueText(ui("按本次目标", "Use task goal"))
        self.budget.setSuffix(ui(" 张", " cards"))
        grid.addRow(ui("每批张数上限", "Batch limit"), self.budget)
        for key, label in (("known", ui("已掌握", "Already know")), ("focus", ui("希望加强", "Focus on")), ("visual", ui("图文偏好", "Visual preferences")),
                           ("language", ui("语言偏好", "Language preferences"))):
            self.inputs[key] = QLineEdit()
            self.inputs[key].setMaxLength(160)
            grid.addRow(label, self.inputs[key])
        self.preferences = QPlainTextEdit()
        self.preferences.setMaximumHeight(80)
        self.preferences.setPlaceholderText(ui("可给外部 Agent 补充说明，最多 500 字。", "Optional instructions for your assistant, up to 500 characters."))
        grid.addRow(ui("给 Agent 的说明", "Assistant instructions"), self.preferences)
        row = QHBoxLayout()
        self.save = QPushButton(ui("保存偏好", "Save preferences"))
        self.save.clicked.connect(self.store_preferences)
        self.clear_prefs = QPushButton(ui("清除长期偏好", "Clear saved preferences"))
        self.clear_prefs.clicked.connect(self._clear_preferences)
        row.addWidget(self.clear_prefs)
        row.addWidget(self.save)
        box.addLayout(row)
        box.addStretch()
        for widget in self.inputs.values():
            signal = widget.currentIndexChanged if isinstance(widget, QComboBox) else widget.textChanged
            signal.connect(self._prefs_changed)
        self.budget.valueChanged.connect(self._prefs_changed)
        self.preferences.textChanged.connect(self._prefs_changed)
        self.loaded = False
        prefs.setEnabled(False)
        self._pref_widget = prefs
        studio_settings.theme(self)

    def _prefs_changed(self, *_):
        self.save.setText(ui("保存偏好", "Save preferences"))

    def _apply_defaults(self, prefs, instructions):
        self.preferences.setPlainText(instructions)
        for key, widget in self.inputs.items():
            value = prefs.get(key, "")
            if isinstance(widget, QComboBox):
                widget.setCurrentIndex(max(0, widget.findData(value)))
            else:
                widget.setText(value)
        self.budget.setValue(prefs.get("budget") or 0)

    def store_preferences(self):
        data = {k: (w.currentData() if isinstance(w, QComboBox) else w.text().strip())
                for k, w in self.inputs.items()}
        data["budget"] = self.budget.value() or None
        value = self.preferences.toPlainText().strip()
        self._set_defaults({k: v for k, v in data.items() if v}, value)

    def _clear_preferences(self):
        self._set_defaults({}, "")

    def _set_defaults(self, data, value):
        def done(_):
            if self.owner.manager is self:
                self._apply_defaults(data, value)
                self.save.setText(ui("偏好已保存", "Preferences saved") if data or value else ui("偏好已清除", "Preferences cleared"))
                self._pref_widget.setEnabled(True)

        def failure(message):
            if self.owner.manager is self:
                self._pref_widget.setEnabled(True)
            _warn(message)

        self._pref_widget.setEnabled(False)
        self.owner.run(lambda service: service.save_defaults(data, value), done, failure)

    def _change_scope(self, *_):
        self.revoked = not bool(self.scope.currentData())
        self.owner.allowed_deck = self.scope.currentData() if self.owner.bridge else None
        self._scope_label()
        for ident, dialog in list(self.owner.windows.items()):
            if "scope_closed" in dialog.task or any(i.get("edit_target") for i in dialog.items):
                req = dict(op="status", session=self.owner.session, id=ident)
                self.owner.run(lambda s, req=req: s.request(req), dialog.offer, dialog.error)

    def _create_basic(self, *, study=False, study_version=3):
        title = (ui(f"创建 AnkiForge 随身卡 {study_version}", f"Create AnkiForge Pocket Card {study_version}")
                 if study_version in (4, 5, 6, 7, 8) else ui("创建 AnkiForge 学习卡 3", "Create AnkiForge Study Card 3"))
        if QMessageBox.question(
            self, title if study else ui("创建 AnkiForge Basic", "Create AnkiForge Basic"),
            ui("另建单向问答类型，每条笔记生成一张卡。第五栏 Guide 保存读图辅助。旧卡不变。继续吗？",
               "Create a separate one-way type with one card per note and a fifth field for figure guides? Existing notes stay unchanged.")
            if study and study_version in (5, 6, 7, 8) else
            ui("在此学习库新增一个独立的单向问答类型。包含题面、答案、补充和来源四个字段，"
            "每条笔记生成一张卡。现有类型不会改变。继续吗？",
                "Add a separate one-way note type to this collection? Each note creates one card with a prompt, answer, extra details and source. Existing types stay unchanged."),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        ) != QMessageBox.StandardButton.Yes:
            return

        def create(service):
            try:
                model, changes = templates.create_basic(service.target.col, with_changes=True, study=study,
                                                         study_version=study_version if study else 1)
            except templates.TemplateError as exc:
                raise Problem(str(exc)) from None
            return model["name"], changes

        def refresh(_):
            from .. import _dialog_instance
            if _dialog_instance and not sip.isdeleted(_dialog_instance):
                panel = getattr(_dialog_instance, "_classic_panel", None)
                if panel and not sip.isdeleted(panel):
                    panel.refresh_local_models()
            if not sip.isdeleted(self):
                self.reload()

        self.owner.run(create, refresh, write=True)

    def _choose_skill(self):
        from aqt.qt import QFileDialog
        name = QFileDialog.getOpenFileName(self, ui("从已解压的技能包选择 ankiforge / SKILL.md", "Select ankiforge / SKILL.md in the extracted package"),
                                           "", "AnkiForge (SKILL.md)")[0]
        if not name:
            return
        path = Path(name)
        if (path.name.lower() != "skill.md" or not (path.parent / "scripts" / "forge.py").is_file()
                or not all(part.isprintable() for part in path.parts)):
            _warn(ui("请选择解压后的 ankiforge 文件夹里的 SKILL.md，保持五个技能目录同级。",
                "Select SKILL.md inside the extracted ankiforge folder. Keep all five skill folders together."))
            return
        self._setup(path)

    def _course_settings(self):
        from .learning_library import open_course_settings
        open_course_settings(self, self.owner)
        self.reload()

    def _setup(self, path=None):
        from .learning_handoff import Instructions
        prefix = ui("请用 AnkiForge", "Please use AnkiForge") if not path else (
            ui(f"请先读取我指定的本机技能文件「{path}」，用配套的 Python CLI",
                f"Read the local skill file “{path}” and use the bundled Python CLI"))
        text = prefix + ui(" 实际调用 capabilities 检查 Anki。只告诉我能否制新卡和当前牌组，不读旧卡，不提交草稿。",
            " to run capabilities against Anki. Only tell me if I can create cards and which deck is active. Do not read existing cards or submit drafts.")
        details = (ui("下面包含你选择的本机文件路径，请核对后再复制。仅选择你信任的配套技能包。",
            "Check the local file path below before copying it. Only use a trusted skill package.")
                   if path else ui("发给已有工具的助手。若它找不到 AnkiForge，请在连接诊断中选择技能文件。",
                       "Send this to your tool-enabled assistant. If it cannot find AnkiForge, select the skill file under Diagnostics."))
        self.guide = Instructions(self, ui("检查助手能否接入", "Check assistant access"), text, details)
        self.guide.open()

    def _begin(self):
        from .learning_handoff import Instructions
        self.guide = Instructions(self, ui("试做第一张卡", "Try your first card"),
            ui("请用 AnkiForge 根据下面的材料做一张问答卡，提交到 Anki 让我试学。只考一个重点，不查旧卡。",
                "Use AnkiForge to create one question and answer from the material below and submit it to Anki for me to try. Test one idea. Do not look up existing cards."),
            ui("把这句发给刚才的助手，附上你想学习的材料。请先去除不想交给助手的内容。",
                "Send this to the same assistant with your material. Remove anything you do not want to share first."))
        self.guide.open()

    def _scope_label(self):
        self.access.show_scope()

    def update_button(self):
        self.access.update_status()

    def connection(self):
        self.access.result.hide()
        self.access.input.clear()
        if self.owner.bridge:
            self.owner.disconnect()
            self.disconnected = True
        else:
            try:
                self.owner.connect()
                self.disconnected = False
            except OSError:
                self.access.unavailable()
                return
        self.update_button()
        self.access.verticalScrollBar().setValue(0)

    def reload(self):
        def update(data):
            if self.owner.manager is not self:
                return
            entries, instructions, preferences, targets, course = data
            self.access.show_course(course)
            if not self.loaded:
                self._apply_defaults(preferences, instructions)
                self.loaded = True
                self._pref_widget.setEnabled(True)
            self.scope.blockSignals(True)
            self.scope.clear()
            self.scope.addItem(ui("不允许查询已有笔记", "Do not allow existing note searches"), None)
            for deck in targets["decks"]:
                self.scope.addItem(ui("允许查询  ·  ", "Allow searches  ·  ") + deck["name"], deck["id"])
                self.scope.setItemData(self.scope.count() - 1, deck["name"], self.scope.deck_name_role)
            self.scope.setCurrentIndex(max(0, self.scope.findData(self.owner.allowed_deck)))
            self.scope.blockSignals(False)
            self.owner.allowed_deck = self.scope.currentData() if self.owner.bridge else None
            self._scope_label()
            self.models.clear()
            names = dict(basic=ui("单向问答", "Basic"), reverse=ui("双向", "Reversed"), optional_reverse=ui("可选双向", "Optional reverse"),
                         cloze=ui("原生挖空", "Cloze"), occlusion=ui("原生图片遮挡", "Image occlusion"))
            for model in targets["models"]:
                self.models.addItem(model["name"] + "  ·  " + names[model["kind"]])
            for model in targets["unsupported"]:
                self.models.addItem(model["name"] + "  ·  " + model["reason"])
            current = self.tasks.currentItem()
            keep = current.data(Qt.ItemDataRole.UserRole) if current else None
            self.tasks.clear()
            selection = 0
            names = dict(draft=ui("待审核", "Awaiting review"), done=ui("已完成", "Complete"), partial=ui("部分完成", "Partially complete"),
                         uncertain=ui("待核对", "Needs verification"), cancelled=ui("已取消", "Cancelled"), writing=ui("需核对", "Verify"))
            for ident, state, goal in entries:
                title = " ".join(goal.split())
                title = title[:32] + "…" if len(title) > 32 else title
                self.tasks.addItem(f"{names[state]}    {title}    ·    {ident[-6:]}")
                item = self.tasks.item(self.tasks.count() - 1)
                item.setData(Qt.ItemDataRole.UserRole, ident)
                item.setToolTip(f"{goal}\n{ident}")
                if ident == keep:
                    selection = self.tasks.count() - 1
            self.tasks.setCurrentRow(selection)

        from .studio_settings import course_status
        self.owner.run(lambda s: (s.recent(), s.preferences(), s.profile(), s.target.capabilities(),
                                  course_status(s)), update)

    def open_selected(self):
        if self.tasks.currentItem():
            ident = self.tasks.currentItem().data(Qt.ItemDataRole.UserRole)
            request = dict(op="status", session=self.owner.session, id=ident)
            self.owner.run(lambda service: service.request(request), self.owner.present)
