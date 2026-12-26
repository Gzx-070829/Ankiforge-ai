"""The two entry points share persisted material, plans and native batch history."""
from __future__ import annotations

from .ui_locale import study_state, ui
from pathlib import Path
import secrets
from types import SimpleNamespace

from aqt import mw
from aqt.qt import (
    QApplication, QCheckBox, QHBoxLayout, QLineEdit, QListWidget, QListWidgetItem, QMessageBox,
    QPlainTextEdit, QSpinBox, QStackedWidget, QTimer, Qt, QVBoxLayout, QWidget, sip,
)

from ..agent.collection import Problem
from ..agent.preferences import overlay
from ..agent.service import Service
from .learning_handoff import Instructions, project_prompt
from .learning_project import ProjectView, sharing_summary
from .practice_mode import purposes
from .learning_theme import dark_mode, qt_style
from .learning_widgets import button, choose_file, combo, label, row, short
from .reading import Contents, frame, glyph

_USER = Qt.ItemDataRole.UserRole
_METHODS = (("concept", "概念与原理", "Concepts"), ("formula", "数学与工程", "Math & engineering"),
            ("language", "语言", "Languages"), ("visual", "读图", "Charts & images"))


class MaterialText(QPlainTextEdit):
    """A local file drop uses the explicit importer, never a pasted file URI."""
    def __init__(self, page):
        super().__init__()
        self.page = page

    def insertFromMimeData(self, data):
        if data.hasUrls() and any(url.isLocalFile() for url in data.urls()):
            urls = data.urls()
            if len(urls) != 1:
                self.page.fail(self.page.tr2("先选一份材料，其他文件可以追加。", "Pick one file, then add more."))
                return
            self.page.set_file(urls[0].toLocalFile())
            return
        super().insertFromMimeData(data)


class LearningPage(QWidget):
    def __init__(self, parent, owner, language):
        super().__init__(parent)
        self.setStyleSheet(qt_style(dark_mode()))
        self.owner, self.language = owner, language
        self.loaded = self.busy = self._loading = self._dirty = self._closed = False
        self._request_refresh = False
        self._read_epoch = 0
        self._show_recent = False
        self._project_to_open = None
        self._save = self.project = self.handoff = self._disk = None
        self._path = ""
        self.options = {}
        self._backup = QTimer(self)
        self._backup.setSingleShot(True)
        self._backup.timeout.connect(self._checkpoint)
        self._updates = QTimer(self)
        self._updates.setSingleShot(True)
        self._updates.timeout.connect(self.refresh)
        self._languages = []
        from .studio import StudioRail, watch
        shell = QHBoxLayout(self)
        shell.setContentsMargins(0, 0, 0, 0)
        shell.setSpacing(0)
        self.rail = StudioRail(self, lambda k: self.studio.navigate(k))
        shell.addWidget(self.rail)
        body = QVBoxLayout()
        shell.addLayout(body, 1)
        watch(self, self._appearance)
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(10)
        self.pages = QStackedWidget()
        self.pages.setMinimumWidth(260)
        body.addWidget(self.pages, 1)
        self.home = QWidget()
        self._make_home()
        self.pages.addWidget(self.home)
        self.details = ProjectView(self)
        self.details.layout().setContentsMargins(22, 20, 22, 18)
        self.pages.addWidget(self.details)
        self.notice = label("", "warning")
        self.notice.hide()
        body.addWidget(self.notice)
        self.working = label("", "positive")
        self.working.hide()
        body.addWidget(self.working)
        self.set_language(language)
        self.home.setEnabled(False)
        self.refresh()

    def tr2(self, zh, en):
        return zh if self.language == "zh" else en

    def _name(self, widget, zh, en, placeholder=False):
        self._languages.append((widget, zh, en, placeholder))
        return widget

    def _make_home(self):
        from .studio_home import StudioHome
        outer = QVBoxLayout(self.home)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        self.studio = StudioHome(self)
        outer.addWidget(self.studio)

    def _appearance(self, dark):
        self.setStyleSheet(qt_style(dark))
        self.studio.theme(dark)
        self.window().setStyleSheet(qt_style(dark)) if self.isVisible() else None

    def _more(self):
        self.extra.setVisible(self.options_toggle.isChecked())
        self.studio.more()

    def _resume_title(self, *_):
        current = self.recent.currentItem()
        if not current:
            self.continue_trial.hide()
            return
        is_project, ident = current.data(_USER)
        entry = self._resume.get((is_project, ident), {})
        active = entry.get("state") == "draft"
        self.open_recent.setText(self.tr2("打开计划", "Open plan") if is_project else
                                 self.tr2("继续试学", "Resume trial") if active else self.tr2("查看结果", "View result"))
        self.continue_trial.setEnabled(is_project and active)
        self.continue_trial.setText(self.tr2("核对修改", "Review edits") if entry.get("changed") else
                                    self.tr2("继续试学", "Resume trial"))

    def _continue_trial(self):
        current = self.recent.currentItem()
        entry = self._resume.get(current.data(_USER)) if current else None
        if entry and entry["state"] == "draft":
            self.open_task(entry["id"])

    def set_language(self, lang):
        self.language = lang
        for widget, zh, en, placeholder in self._languages:
            method = widget.setPlaceholderText if placeholder else widget.setText
            method(self.tr2(zh, en))
        for n, (_, zh, en) in enumerate(_METHODS):
            self.method.setItemText(n, self.tr2(zh, en))
        for i, (zh, en) in enumerate((("沿用默认", "Default"), ("考前速练", "Exam prep"), ("从头理解", "Learn basics"))):
            self.purpose.setItemText(i, self.tr2(zh, en))
        self.budget.setSuffix(self.tr2(" 张", " cards"))
        if self.course.count():
            self.course.setItemText(0, self.tr2("通用偏好", "General"))
        self.rail.set_language(lang)
        self.studio.gallery.refresh_language()
        self._layout()
        self._format()
        if self.loaded and not self.project:
            self.updated()
        self.connection_status()
        self._saved_label()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "details"):
            self._layout()

    def _layout(self):
        self.studio.adjust_layout()
        self.details.adapt(self.pages.width())

    def _format(self, *_):
        suffix = Path(self._path).suffix.lower()
        pages = suffix in (".pdf", ".pptx")
        self.create.setText(self.tr2("选页并查看计划  ›", "Choose pages  ›") if pages else
                            self.tr2("查看学习计划  ›", "See plan  ›"))
        if self._path:
            kind = suffix[1:10].upper()
            self.file_type.setText(self.tr2("已选择", "Selected") + ("   /   " + kind if kind else ""))
            self.file_next.setText(self.tr2("下一步可预览原页，只选要练的部分。", "Preview pages and pick the ones you need.") if pages
                                   else self.tr2("下一步可在计划里核对材料、调整范围。", "Check the source and adjust the plan next."))
            if self.reference.isChecked():
                text = self.tr2("保留本机路径与计划。原件移动或变化后需重新导入。草稿仍保存所引内容。",
                                "Keeps a reference. If the original moves or changes, reimport it. Drafts keep excerpts.")
            else:
                text = self.tr2("保存提取的章节与可用图像。版式或公式可能缺失，请核对。",
                                "Saves extracted sections and available images. Check layout and formulas.")
        else:
            text = self.tr2("PDF、PPTX 可选页，也支持图片、Word、Markdown 和文本。",
                            "Select pages in PDF and PPTX, or use images, DOCX, Markdown or text.")
        self.format.setText(text)
        # A single image is shown as-is. Only mention extraction losses for documents.
        self.format.setVisible(self.reference.isChecked() or suffix not in (".jpeg", ".jpg", ".png"))
        self.studio.refresh_form()

    def _choose(self):
        path = choose_file(self)
        if path:
            self.set_file(path)

    def set_file(self, path):
        self._path = str(path)
        self.file_label.setText(Path(path).name if path else "")
        self.file_label.setToolTip(self._path)
        self.source.setVisible(not bool(path))
        for w in (self.file_box, self.reference, self.remove_file):
            w.setVisible(bool(path))
        self._format()
        self._changed()

    def _example(self):
        self.studio.handoff()

    def _classic(self):
        self.window().show_classic()

    def _save_data(self):
        data = dict(self.options, title=self.title.text(), goal=self.goal.text(),
                    method=self.method.currentData(), budget=self.budget.value(), profile=self.course.currentData() or "",
                    source=self.source.toPlainText(), mode="reference" if self.reference.isChecked() else "copy")
        if self.purpose.currentData():
            data["practice"] = dict(purpose=self.purpose.currentData())
        if self._path:
            data["file"] = self._path
        return data

    def _overrides(self, defaults=None):
        """Store user edits, never a stale copy of an entire course."""
        defaults = self.defaults if defaults is None else defaults
        data = self._save_data()
        for key in defaults:
            if key == "preferences":
                data[key] = {k: v for k, v in data.get(key, {}).items() if v != defaults[key].get(k, "")}
                if "languages" in data[key]:
                    prior = defaults[key].get("languages", {})
                    changed = {k: v for k, v in data[key].pop("languages").items()
                               if k != "v" and prior.get(k) != v}
                    if changed:
                        data[key]["languages"] = dict(v=1, **changed)
                if not data[key]:
                    del data[key]
            elif data.get(key) == defaults[key] or key == "goal" and not data.get(key, "").strip():
                data.pop(key, None)
        return data

    def _layer(self, data):
        prefs = overlay(self.defaults.get("preferences", {}), data.get("preferences", {}))
        self._options(self.defaults | data | {"preferences": prefs}, entered_goal=data.get("goal", ""))

    def _saved_label(self):
        if self._dirty:
            self.save_state.setText(self.tr2("正在保存输入…", "Saving input…"))
        elif self.loaded:
            self.save_state.setText(self.tr2("本机已保存", "Saved locally") if self.source.toPlainText() or self._path
                                    else self.tr2("仅在本机创建计划", "Local plan only"))
        else:
            self.save_state.setText(self.tr2("正在读取…", "Loading…"))

    def _changed(self, *_):
        if not self.loaded or self._loading or self._closed:
            return
        self._dirty = True
        self._saved_label()
        self._backup.start(440)

    def _checkpoint(self):
        if not self._dirty or not self._disk:
            return
        data = self._overrides()
        self._dirty = False
        current = self.owner._saves.submit(self._disk.input_buffer, data)
        self._save = current

        def finished(done):
            def show():
                if not self._closed and not sip.isdeleted(self) and self._save is done and not self._dirty:
                    if done.exception():
                        self._save_failed()
                    else:
                        self._saved_label()
            mw.taskman.run_on_main(show)

        current.add_done_callback(finished)

    def _save_failed(self):
        self._dirty = True
        self.save_state.setText(self.tr2("保存失败", "Not saved"))
        self.fail(ui("本次输入仍在窗口中。请复制保留，并检查文件夹权限、长度和剩余空间。",
            "Your input is still here. Copy it, then check folder permissions, input length and disk space."))

    def flush(self):
        self._backup.stop()
        self._checkpoint()
        try:
            if self._save:
                self._save.result()
        except Exception:
            self._save_failed()
            return False
        return self.details.flush()

    def stop(self):
        self.flush()
        self._closed = True
        self._updates.stop()

    def _clear(self):
        if (self.source.toPlainText().strip() or self._path or self.title.text() or self.goal.text().strip()) and QMessageBox.question(
                self, ui("清空本次输入", "Clear input"), ui("仅清空当前输入，已建任务与原件不变。继续吗？", "Clear this input? Existing tasks and source files will stay unchanged."),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
            return
        self._reset()

    def _reset(self, *, keep_text=False):
        self._loading = True
        self.studio._expanded = self.studio._show_text = False
        self.options_toggle.setChecked(False)
        self.extra.hide()
        self.title.clear()
        self.purpose.setCurrentIndex(0)
        if not keep_text:
            self.source.clear()
        self.set_file("")
        self.reference.setChecked(False)
        self._options(self.defaults)
        self._loading = False
        self._changed()
        self._checkpoint()

    def _options(self, values, *, entered_goal=""):
        self.options = {k: values[k] for k in ("preferences", "notes", "exclude") if k in values}
        from ..agent.learning_library import DEFAULT
        # Keep the inherited goal available for materials, without creating
        # a question from it or appending the learner's next words to it.
        goal = self.defaults.get("goal", "")
        self.goal.inherited = "" if goal == DEFAULT["goal"] else goal
        self.goal.setText(entered_goal)
        self.studio.refresh_form()
        self.method.setCurrentIndex(max(0, self.method.findData(values.get("method"))))
        self.budget.setValue(values.get("budget", 8))

    def _pick_course(self, *_):
        course = self.course.currentData() or ""

        def selected(data):
            if self.course.currentData() == course:
                self._loading = True
                custom = self._overrides()
                self.defaults = data["defaults"]
                self._layer(custom)
                self._loading = False
                self._changed()

        self._run(lambda s: s.workspace(course=course), selected, ui("应用课程偏好…", "Applying course preferences…"))

    def preferences(self):
        if not self.loaded or self.busy or not self.details.flush():
            return
        from .learning_library import LibraryDialog
        current = self.project or self._save_data()
        context = current.get("guidance", {})
        if context.get("preferences") is not None:
            current = dict(current, preferences=context["preferences"])
        course = self.project.get("course", "") if self.project else current.get("profile", "")
        if not current.get("goal"):
            current = dict(current, goal=self.defaults["goal"])

        pending = []
        dialog = LibraryDialog(self, self.owner, course=course, current=current, on_apply=pending.append)
        dialog.exec()
        dialog.deleteLater()
        if pending and self.project:
            from ..agent.project_preferences import changes
            delta = changes(current, pending[-1])
            if delta:
                self.change("change", **delta)
            else:
                self.refresh()
            return
        if pending:
            self._loading = True
            if (pending[-1].get("preferences", {}).get("detail", "") !=
                    current.get("preferences", {}).get("detail", "")):
                self.purpose.setCurrentIndex(0)
            self._layer(pending[-1])
            self._loading = False
            self._changed()
        self.refresh()

    def fail(self, message):
        self.notice.setText(message)
        self.notice.show()

    def _run(self, job, done, text="", *, quiet=False):
        if self.busy or self._closed:
            return
        # A background read must never block a foreground action, replace a
        # pending edit, or navigate back to a page the user has already left.
        self._read_epoch += 1
        epoch = self._read_epoch
        if not quiet:
            self.busy = True
            self.pages.setEnabled(False)
            self.notice.hide()
            self.working.setText(text)
            self.working.setVisible(bool(text))

        def finish(result, failed=False):
            if self._closed or sip.isdeleted(self) or epoch != self._read_epoch:
                return
            if quiet and self.project and self.details.has_open_editor():
                self.details.changed_elsewhere()
                return
            if not quiet:
                self.busy = False
                self.working.hide()
                self.pages.setEnabled(True)
                self.connection_status()
            if failed:
                if self.details.scope_pending():
                    self.details.scope_failed()
                self.fail(result)
            else:
                done(result)
            if self._request_refresh:
                self._request_refresh = False
                self.updated()

        self.owner.run(job, finish, lambda message: finish(message, True))

    def updated(self):
        if not self._closed:
            self._updates.start(160)

    def refresh(self):
        if self.busy:
            self._request_refresh = True
            return
        if self.project:
            if self.details.has_open_editor():
                self.details.changed_elsewhere()
                return
            self.open_project(self.project["id"], quiet=True)
            return
        initial = not self.loaded
        course = self.course.currentData() or ""
        practice = getattr(self.owner, "local_practice", None)

        def read(service):
            data = service.workspace(course=course, initial=initial, headline=True)
            if practice:
                data["lesson"] = practice.read(service)
            return data

        self._run(read, self._landing, ui("读取本机任务…", "Loading local tasks…"),
                  quiet=not initial)

    def _landing(self, data):
        self._loading = True
        current = self.recent.currentItem()
        selected = current.data(_USER) if current else None
        self.recent.clear()
        self._resume = data.get("resume", {})
        courses = {c["id"]: c["name"] for c in data["courses"]}
        entries = []
        for p in data["projects"]:
            title = p["title"]
            if p.get("course") in courses:
                title = courses[p["course"]] + "  /  " + title
            hint = self.tr2("查看计划，决定练什么", "Review the plan")
            if p["paused"]:
                hint = self.tr2("已暂停 · 恢复任务", "Paused · resume task")
            elif p["waiting"]:
                hint = self.tr2("等待助手读取 · 查看交接", "Waiting · see handoff")
            entries.append((True, p["id"], title, hint, p["goal"], p["updated"]))
        for ident, state, goal in data["tasks"]:
            entries.append((False, ident, goal, study_state(state), goal, 0))

        def activity(item):
            return max(item[-1], self._resume.get(item[:2], {}).get("updated", 0))

        for n, (project, ident, title, state, goal, _) in enumerate(sorted(entries, key=activity, reverse=True)):
            resume = self._resume.get((project, ident), {})
            status = resume.get("state")
            if status == "draft":
                state = self.tr2("开始试学", "Try the draft")
                if resume["position"]:
                    pos = f'{resume["position"]} / {resume["total"]}'
                    state = self.tr2(f"上次停在 {pos}  ·  继续试学", f"{pos}  ·  Resume trial")
                if resume["changed"]:
                    state = self.tr2("草稿有改动  ·  回去核对", "Updated · check changes")
            elif status in ("writing", "partial", "uncertain"):
                state = self.tr2("仍需核对写入结果", "Check write status")
            elif status == "done":
                state = self.tr2("已写入  ·  查看回执", "Saved · view receipt")
            entry = QListWidgetItem(f'{short(title, 36)}\n{state}')
            entry.setData(_USER, (project, ident))
            entry.setToolTip(short(title, 120) + "\n" + short(goal, 200))
            self.recent.addItem(entry)
            if entry.data(_USER) == selected:
                self.recent.setCurrentRow(n)
        if self.recent.currentRow() < 0:
            self.recent.setCurrentRow(0)
        self._resume_title()
        self._layout()
        self.course.clear()
        self.course.addItem(self.tr2("通用偏好", "General"), "")
        for c in data["courses"]:
            self.course.addItem(c["name"] + ("" if c["enabled"] else ui(" · 已停用", " · Disabled")), c["id"])
        self.course.setCurrentIndex(max(0, self.course.findData(data["course"])))
        previous = getattr(self, "defaults", None)
        self.defaults = data["defaults"]
        if not self.loaded:
            saved = data["data"]
            self._disk = Service(self.owner.path, SimpleNamespace(identity=data["identity"]), self.owner.session)
            self._layer(saved)
            self.purpose.setCurrentIndex(max(0, self.purpose.findData(saved.get("practice", {}).get("purpose", ""))))
            self.title.setText(saved.get("title", ""))
            self.source.setPlainText(saved.get("source", ""))
            self.set_file(saved.get("file", ""))
            self.reference.setChecked(saved.get("mode") == "reference")
            self.loaded = True
            self.home.setEnabled(True)
            if self.title.text():
                self.options_toggle.setChecked(True)
                self._more()
            self._saved_label()
        elif previous and self.defaults != previous:
            # A changed profile may affect the next task. Never overwrite
            # a task-specific direction or text in progress.
            self._layer(self._overrides(previous))
        self._loading = False
        self.studio.display(data)
        self.connection_status()
        if self._project_to_open:
            pid, self._project_to_open = self._project_to_open, None
            self.open_project(pid)

    def _connection(self):
        self.owner.show_tasks()
        if self.owner.manager:
            self.owner.manager.tabs.setCurrentIndex(1)

    def connection_status(self):
        if self.busy:
            return
        if getattr(self, "studio", None) and not self.project:
            self.studio.connection_changed()
        if self.owner.bridge:
            self.connection_title.setText(self.tr2("本机连接已开启", "Local connection on"))
            self.enable.setText(self.tr2("管理连接与模板", "Connection settings"))
            status = self.tr2("等待助手调用。提交草稿后会自动打开试学。",
                              "Waiting for your assistant. Drafts open here when submitted.")
            if self.owner.last_rpc:
                status = self.tr2("本次连接已收到工具请求。提交后可试学。",
                                  "Request received in this session. Try the drafts once submitted.")
        else:
            self.connection_title.setText(self.tr2("接入已有 Agent", "Connect an Agent"))
            self.enable.setText(self.tr2("设置本机连接  ›", "Set up connection  ›"))
            status = self.tr2("开启连接，再让助手使用配套 Skill。插件无需另填模型密钥。",
                              "Enable the connection and use the bundled Skill. No extra API key.")
        self.status.setText(status)
        self.rail.set_connection(self.connection_title.text() + " · " + status)
        if self.project:
            self.details.connection_changed()
            if self.project.get("shared") and not self.owner.bridge:
                if self.handoff and not sip.isdeleted(self.handoff):
                    self.handoff.close()
                self.updated()

    def _open_recent(self):
        current = self.recent.currentItem()
        if not current:
            return
        project, ident = current.data(_USER)
        if project:
            self.open_project(ident)
        else:
            self.open_task(ident)

    def open_task(self, ident, mode=None):
        def present(view):
            self.owner.present(view)
            window = self.owner.windows.get(ident)
            if window and mode and window.draft and not window._conflicts and not window._changes():
                if mode != "trial" or window.progress.current:
                    window.set_mode(mode)

        self._run(lambda s: s.request(dict(op="open", session=s.session, id=ident)),
                  present, ui("正在打开草稿…", "Opening draft…"))

    def show_home(self):
        if self.busy or not self.details.flush():
            return
        self.project = None
        self.pages.setCurrentWidget(self.home)
        self._show_recent = False
        self._layout()
        self.notice.hide()
        self.refresh()

    def open_project(self, pid, *, quiet=False):
        if not self.loaded:
            self._project_to_open = pid
            return
        if not quiet and self.project and not self.details.flush():
            return
        self._run(lambda s: s.request(dict(op="project", action="status", id=pid, session=s.session),
                                      origin="desktop"),
                  self._present, ui("正在读取资料和计划…", "Loading materials and plan…"), quiet=quiet)

    def _create(self, *, single=False):
        if not self.loaded or self.busy or not self.flush():
            return
        if len(self.goal.text()) > 300:
            self.fail(self.tr2("目标最多 300 字，请把长段落移到材料区。",
                               "Keep the goal within 300 characters. Put longer text in the material area."))
            self.goal.setFocus()
            return
        data = self._overrides()
        if single:
            data["budget"] = 1
        if not self._path and not data["source"].strip():
            question = self.goal.text().strip()
            if not question:
                self.studio.compose_text()
                return
            data["source"] = "我的问题（待核对）\n" + question
            data["material_title"] = self.tr2("我的问题", "My question")
            data["question_only"] = True
            data["goal"] = question
            data["title"] = data["title"] or short(question, 64)
        if self._path:
            from .learning_materials import choose_pages
            opts = choose_pages(self, self._path)
            if opts is None:
                return
            data.update(opts)
            data.pop("source")
            data["reference"] = self.reference.isChecked()
        if not data["title"].strip():
            data.pop("title")
        data.pop("mode")
        data["course"] = data.pop("profile")
        ident = "learn_" + secrets.token_hex(10)

        def finish(p):
            self._reset(keep_text=bool(self._path))
            self._present(p)

        self._run(lambda s: s.request(dict(op="project", action="create", id=ident, session=s.session,
                                           **data), origin="desktop"), finish, ui("整理本机材料，按章节分配卡数…", "Organizing local material and allocating cards by section…"))

    def _present(self, p):
        if (self.handoff and not sip.isdeleted(self.handoff) and self.handoff.isVisible() and
                (not self.project or p.get("handoff") != self.project.get("handoff"))):
            self.handoff.close()
        self.project = p
        self.pages.setCurrentWidget(self.details)
        self.details.display(p)
        self.connection_status()

    def instructions(self, result):
        self.handoff = Instructions(self, ui("等待助手接手", "Waiting for assistant"), project_prompt(result),
            sharing_summary(result), handoff=result.get("handoff"))
        self.handoff.open()

    def change(self, action, **kwargs):
        if not self.project or self.busy:
            return
        if self.details.scope_pending() and "selected" not in kwargs:
            self.details.flush()
            return
        if action == "share" and not self.owner.bridge:
            self._connection()
            self.fail(ui("请先启用本机连接，再回到这里交给 Agent。",
                "Enable the local connection first, then return here to share with your assistant."))
            return
        p = self.project
        session = self.owner.session
        req = dict(op="project", action=action, session=session, id=p["id"], version=p["version"], **kwargs)
        if action in ("change", "plan", "append", "clean", "revoke", "share"):
            self.owner.project_epoch += 1

        def finish(result):
            if action == "clean":
                self.show_home()
                return
            self._present(result)
            if action == "share":
                if self.owner.session != session or not self.owner.bridge:
                    self.fail(ui("连接已变化，请重新交给 Agent。", "Connection changed. Share with your assistant again."))
                    self.updated()
                    return
                self.instructions(result)
            if action == "change":
                self.owner.refresh_batches(result)

        self._run(lambda s: s.request(req, origin="desktop"), finish,
                  ui("读取补充材料…", "Reading additional material…") if action == "append" else ui("保存任务…", "Saving task…"))
