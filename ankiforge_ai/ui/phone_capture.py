"""A phone note is an input file, never a command, grant or approval."""
from secrets import token_hex

from aqt.qt import QDialog, QFileDialog, QPlainTextEdit, QTimer, QVBoxLayout, sip
from .learning_theme import dark_mode, qt_style
from .learning_widgets import button, combo, label, row, short
from .ui_locale import ui, problem_text
from ..agent.mobile_capture import ExistingCapture, original_id, read_capture, selection_snapshot
from ..agent.collection import Problem


class Capture(QDialog):
    def __init__(self, page, fields, entries):
        super().__init__(page)
        self.page, self.fields = page, fields
        self.library = entries["identity"]
        self.saved = None
        self._busy = False
        self._attempt = 0
        self._timeout = QTimer(self)
        self._timeout.setSingleShot(True)
        self._timeout.timeout.connect(self._unknown)
        # Keep only local identifiers for an unanswered copy, including if
        # a language change rebuilds the page while the controller is alive.
        if not hasattr(page.owner, "_pending_copies"):
            page.owner._pending_copies = {}
            page.owner._received_copies = set()
        self.copies = page.owner._pending_copies
        self._restore_retries(entries)
        self.setWindowTitle(ui("手机待办", "Phone note"))
        self.setStyleSheet(qt_style(dark_mode()))
        self.resize(min(570, max(400, page.width())), min(620, max(510, page.height())))
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 18)
        layout.setSpacing(10)
        layout.addWidget(label(short(fields["title"], 32), "title"))
        self.preview = QPlainTextEdit()
        self.preview.setProperty("af", "material")
        self.preview.setAccessibleName(ui("待导入的文字", "Text to import"))
        self.preview.setReadOnly(True)
        self.preview.setTabChangesFocus(True)
        layout.addWidget(self.preview, 1)
        layout.addWidget(label(ui("存入任务", "Destination"), "heading"))
        self.target = combo(ui("存入任务", "Destination"))
        layout.addWidget(self.target)
        self.course = combo(ui("课程", "Course"))
        self.course_label = label(ui("课程", "Course"), wrap=False)
        self.course_label.setBuddy(self.course)
        layout.addLayout(row(self.course_label, (self.course, 1)))
        self.notice = label("", "good")
        layout.addWidget(self.notice)
        self.error = label("", "warning")
        self.error.hide()
        layout.addWidget(self.error)
        self.cancel = button(ui("取消", "Cancel"), self.reject, "quiet")
        self.refresh = button(ui("刷新", "Refresh"), self._refresh, "quiet")
        self.go = button("", self._submit, "ink")
        layout.addLayout(row(self.cancel, self.refresh, None, self.go))
        self.target.currentIndexChanged.connect(self._choice)
        self.course.currentIndexChanged.connect(self._choice)
        course = page.course.currentData() if hasattr(page, "course") else entries.get("course", "")
        retry = [k[2] for k in self.copies if k[:2] == (self.library, fields["id"])]
        if len(retry) == 1:
            self._populate(entries, "copy", retry[0])
        else:
            self._populate(entries, None, course)
        self.target.setFocus()

    def _restore_retries(self, entries):
        for note, course, ref in entries.get("unconfirmed_copies", ()):
            if note == original_id(self.library, self.fields) and ref not in self.page.owner._received_copies:
                self.copies[(self.library, self.fields["id"], course)] = ref

    def _populate(self, entries, target, course):
        self.courses = {"": ui("不绑定课程", "No course")}
        self.courses.update({c["id"]: c["name"] for c in entries["courses"] if c["enabled"]})
        self.projects = {p["id"]: p for p in entries["projects"]
                         if not p["paused"] and p["course"] in self.courses and "shared" in p}
        original = original_id(self.library, self.fields)
        self.original = next((p for p in entries["projects"] if p["id"] == original), None)
        self.target.blockSignals(True)
        self.course.blockSignals(True)
        self.target.clear()
        self.target.addItem(ui("新建本机任务", "New local project"), None)
        self.target.addItem(ui("另存独立副本", "Save an independent copy"), "copy")
        selected = 0 if target is None else 1 if target == "copy" else -1
        for position, p in enumerate(self.projects.values(), 1):
            if isinstance(target, tuple) and target[0] == p["id"]:
                selected = self.target.count()
            title = f'{position}. {short(p["title"], 20)} · {short(self.courses[p["course"]], 14)}'
            self.target.addItem(ui("追加到 ", "Append to ") + title, (p["id"], p["version"]))
        self.target.setCurrentIndex(selected)
        self.course.clear()
        for key, name in self.courses.items():
            self.course.addItem(name, key)
        self.course.setCurrentIndex(self.course.findData(course))
        self.course.blockSignals(False)
        self.target.blockSignals(False)
        self._choice()

    def _choice(self, *_):
        self.error.hide()
        dest = self.target.currentData()
        item = self.projects[dest[0]] if isinstance(dest, tuple) else None
        self.course.setVisible(not item)
        self.course_label.setVisible(not item)
        valid = self.target.currentIndex() >= 0 and (item is not None or self.course.currentIndex() >= 0)
        self.go.setEnabled(valid and not self._busy)
        self.go.setText(ui("存入本机", "Save locally"))
        if not valid:
            hint = ui("请重新选择任务或课程。", "Choose a project or course again.")
        elif item:
            self.go.setText(ui("追加材料", "Append"))
            hint = (ui("正在共享。追加会停止共享，重复材料不改变共享。",
                       "Shared now. Appending stops sharing. A duplicate leaves sharing unchanged.")
                    if item["shared"] else ui("仅在本机。追加后仍不共享。", "Local only. Appending keeps it private."))
        elif dest == "copy":
            pending = self._copy_key() in self.copies
            self.go.setText(ui("重试", "Retry") if pending else ui("另存副本", "Save a copy"))
            hint = (ui("上次保存结果待核对。重试不会再建一份。", "Save unconfirmed. Retrying won’t make another copy.")
                    if pending else ui("副本不共享。原任务及其共享状态不变。",
                                       "Private copy. Existing projects keep their sharing settings."))
        elif self.original:
            old = self.original
            blocked = (old.get("shared", True) or old["paused"] or old["course"] != self.course.currentData()
                       or any(old[k] != self.fields[k] for k in ("title", "goal")))
            if blocked:
                self.go.setEnabled(False)
                name = self.courses.get(old["course"], ui("课程已停用", "Course disabled"))
                state = ui("共享中", "Shared") if old.get("shared") else ui("未共享", "Private")
                if old["paused"]:
                    state += ui(" · 已暂停", " · Paused")
                hint = f"{name} · {state}\n" + ui("为保留原任务，请选“另存独立副本”。",
                                                  "Choose “Save an independent copy” to keep the original.")
            else:
                self.go.setText(ui("打开任务", "Open project"))
                hint = ui("本机已存有这份待办。不重复添加，不共享。",
                          "Already saved locally. Opens without duplicating or sharing.")
        else:
            hint = ui("仅存本机，不共享。若本课已有这份待办，将打开原任务。",
                      "Private. If already saved in this course, the local project opens instead.")
        self.notice.setText(hint)
        goal = ui("目标  ", "Goal   ") + self.fields["goal"]
        if item:
            goal = (ui("课程  ", "Course   ") + self.courses[item["course"]] + "\n"
                    + ui("任务  ", "Project   ") + item["title"] + f'  ·  {item["id"][-6:]}  ·  v{item["version"]}\n'
                    + ui("沿用目标  ", "Keep goal   ") + item["goal"])
        elif len(self.course.currentText()) > 20:
            goal = ui("课程  ", "Course   ") + self.course.currentText() + "\n" + goal
        if len(self.fields["title"]) > 32:
            goal = self.fields["title"] + "\n" + goal
        self.preview.setPlainText(goal + "\n\n" + self.fields["source"])

    def _copy_key(self):
        return self.library, self.fields["id"], self.course.currentData()

    def _pending(self, busy):
        self._busy = busy
        for widget in (self.target, self.course, self.refresh, self.go, self.cancel):
            widget.setEnabled(not busy)
        if busy:
            self.error.hide()
            self.go.setText(ui("处理中…", "Working…"))
            self._timeout.start(30000)
        else:
            self._timeout.stop()
            self._choice()

    def _unknown(self):
        self._attempt += 1
        self._pending(False)
        self._fail(ui("未收到结果。请重试，或刷新后核对任务。", "No reply. Retry or refresh to check the project."))

    def _fail(self, message):
        self.error.setText(problem_text(message))
        self.error.show()

    def _run(self, work, done):
        self._attempt += 1
        attempt = self._attempt
        self._pending(True)

        def finish(result, failed=False):
            if (sip.isdeleted(self) or self.page._closed or self._attempt != attempt
                    or not self._busy or not self.isVisible()):
                return
            self._pending(False)
            if failed:
                self._fail(result)
            else:
                done(result)

        self.page.owner.run(work, finish, lambda message: finish(message, True))

    def _refresh(self):
        if self._busy:
            return
        course = self.course.currentData()
        dest = self.target.currentData() if self.target.currentIndex() >= 0 else "missing"

        def loaded(entries):
            if entries["identity"] != self.library:
                self.go.setEnabled(False)
                self._fail(ui("学习库已更换。请关闭并重新导入。", "Collection changed. Close and import again."))
                return
            self._restore_retries(entries)
            self._populate(entries, dest, course)

        self._run(lambda s: s.workspace(), loaded)

    def _submit(self):
        if self._busy or self.saved or not self.go.isEnabled():
            return
        dest, course = self.target.currentData(), self.course.currentData()
        pending = self.copies
        ref = project = None
        if dest == "copy":
            key = self._copy_key()
            retry = key in pending
            dest, ref = None, pending.setdefault(key, token_hex(16))
        elif dest:
            project = self.projects[dest[0]]
            course = project["course"]
            self.page.owner.project_epoch += 1
        fields = dict(self.fields)
        shown = selection_snapshot(self.library, fields, course, self.courses[course] if course else "",
                                   copy_ref=ref, project=project)

        def save(service):
            try:
                return service.import_capture(fields, destination=dest, course=course, copy_ref=ref, shown=shown)
            except Problem as exc:
                return dict(message=str(exc), accounted=isinstance(exc, ExistingCapture))

        def received(result):
            # After a lost reply, even a definite failure on the *next*
            # attempt (e.g. course renamed) cannot rule out an earlier commit.
            failed = isinstance(result, dict)
            if ref and (not failed or not retry or result["accounted"]):
                pending.pop(key, None)
                if not failed or result["accounted"]:
                    self.page.owner._received_copies.add(ref)
                    # A lost acknowledgement is harmless. A new desktop session
                    # can check the same result once more without writing.
                    self.page.owner.run(lambda s: s.capture_received(key[0], ref), lambda _: None, lambda _: None)
            if failed:
                self._choice()
                self._fail(result["message"])
                return
            self.saved = result
            self.accept()

        self._run(save, received)

    def reject(self):
        if not self._busy:
            super().reject()


def pick_capture(page, entries):
    if page.busy:
        return
    if not page.loaded or not entries:
        page.fail(ui("任务列表尚未加载。请稍后重试。", "Projects are still loading. Please try again shortly."))
        return
    if not page.flush():
        return
    path, _ = QFileDialog.getOpenFileName(page, ui("选择手机待办", "Choose a phone note"), "", "JSON (*.json)")
    if not path:
        return
    try:
        fields = read_capture(path)
    except Problem as exc:
        page.fail(problem_text(str(exc)))
        return
    dialog = Capture(page, fields, entries)
    try:
        if not dialog.exec() or not dialog.saved or page._closed:
            return
        project, added = dialog.saved
        page._read_epoch += 1  # Ignore any landing-page refresh queued before the import.
        page._present(project)
        if not added:
            message = (ui("未重复添加。原任务仍在共享。", "Not added again. The project is still shared.")
                       if project.get("shared") else
                       ui("已打开上次导入的待办，没有重复添加。",
                          "Opened the previous import. No duplicate was added."))
            page.working.setText(message)
            page.working.show()
    finally:
        if not sip.isdeleted(dialog):
            dialog.deleteLater()
