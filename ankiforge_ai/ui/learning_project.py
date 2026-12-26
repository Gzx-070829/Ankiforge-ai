"""Plan, source and receipt views for one persisted learning project."""
from __future__ import annotations

from .ui_locale import study_state, ui
import base64
from html import escape

from aqt.qt import (QBoxLayout, QCheckBox, QTextEdit, QListWidget, QListWidgetItem,
                    QMenu, QMessageBox, QPixmap, QPlainTextEdit, QScrollArea, QTabWidget,
                    QTimer, Qt, QVBoxLayout, QWidget, sip)

from ..agent.study_plan import READING_ORDER, cost
from .learning_forms import ProjectForm, _FIELDS, _KINDS, _ROLES, plan_choices
from .learning_theme import colors, dark_mode
from .practice_mode import PracticeDialog, summary as practice_summary
from .reading import Contents, frame
from .learning_widgets import button, combo, label, row, short
from .course_surface import Picture, course_style
from .studio_appearance import watch

_USER = Qt.ItemDataRole.UserRole
_CHECKED = Qt.CheckState.Checked


def sharing_summary(p):
    selected = [s for s in p["sections"] if s["selected"]]
    images = sum(bool(s.get("has_image")) for s in selected)
    info = p.get("guidance") or {}
    if p.get("guidance_omitted"):
        profile = ui("本次未附带偏好和方法", "Preferences and methods omitted")
    else:
        prefs = info.get("preferences", {})
        options = []
        for include, zh, en in ((p.get("notes"), "备注", "notes"), (p.get("exclude"), "排除", "exclusions"),
                                (prefs, "偏好", "preferences"), (info.get("choices"), "本次要求", "task instructions"),
                                (info.get("active"), "方法", "methods"),
                                (info.get("needs"), "待匹配方法", "conditional methods")):
            if include:
                options.append(ui(zh, en))
        profile = ui("、", ", ").join(options) or ui("无附加偏好", "No extra settings")
        if p.get("legacy_preferences") and not p.get("shared"):
            profile = ui("旧任务，交接前核对偏好", "Older task · Review settings first")
    n = len(selected)
    data = ui(f"{n} 节", f"{n} section" + ("s" if n != 1 else ""))
    if images:
        data += ui(f"（含 {images} 张整图）", f" with {images} full image" + ("s" if images != 1 else ""))
    return ui(f"{data}、计划与相关批次  ·  {profile}。\n本机连接可读通用偏好。助手可能转交模型。",
              f"{data}, plan and related batches  ·  {profile}.\n"
              "Connected assistants can read general preferences and may forward data to a model.")


def _list(name):
    w = QListWidget()
    w.setAccessibleName(name)
    w.setTextElideMode(Qt.TextElideMode.ElideRight)
    w.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    w.setSpacing(2)
    w.setMinimumHeight(54)
    return w


def _entry(listing, title, key, tip=""):
    obj = QListWidgetItem(title)
    obj.setData(_USER, key)
    obj.setToolTip(tip or title)
    listing.addItem(obj)
    return obj


def _selected(listing):
    entry = listing.currentItem()
    return entry.data(_USER) if entry else None


def _split(title):
    page = QWidget()
    box = QVBoxLayout(page)
    box.setSpacing(10)
    box.setContentsMargins(0, 2, 0, 8)
    split = QBoxLayout(QBoxLayout.Direction.LeftToRight)
    split.setSpacing(24)
    box.addLayout(split, 1)
    listing = _list(title)
    listing.setProperty("af", "index")
    split.addWidget(listing, 3)
    side = QWidget()
    body = QVBoxLayout(side)
    body.setContentsMargins(2, 2, 2, 2)
    body.setSpacing(9)
    split.addWidget(side, 7)
    return page, box, split, listing, body


class ProjectView(QWidget):
    def __init__(self, page):
        super().__init__(page)
        self.page, self.owner = page, page.owner
        self.p = self.editor = self.backup = None
        self._read_stamp = 0
        self._zoom = False
        self._loading = self._scope_dirty = self._incoming = False
        self._scope_timer = QTimer(self)
        self._scope_timer.setSingleShot(True)
        self._scope_timer.timeout.connect(self._apply_scope)
        self.lease = QTimer(self)
        self.lease.setSingleShot(True)
        self.lease.timeout.connect(self.page.refresh)
        body = QVBoxLayout(self)
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(8)
        self.title = label("", "section", wrap=False)
        self.title.setMinimumWidth(0)
        self.title.setMaximumHeight(42)
        self.adjust = button(ui("目标与要求", "Goal and settings"), page.preferences, "quiet")
        self.more = button(ui("更多  ", "More  "), lambda: None, "quiet")
        self.menu = QMenu(self)
        self.rename = self.menu.addAction(ui("任务改名", "Rename task"), lambda: self._form("title"))
        self.add = self.menu.addAction(ui("补充材料…", "Add material…"), lambda: self._form("append"))
        self.pause = self.menu.addAction(ui("暂停", "Pause"), self._pause)
        self.revoke = self.menu.addAction(ui("停止共享", "Stop sharing"), lambda: self.page.change("revoke"))
        self.menu.addSeparator()
        self.menu.addAction(ui("刷新进度", "Refresh progress"), self._reload)
        self.menu.addAction(ui("清理任务材料…", "Clear task material…"), self._clean)
        self.more.setMenu(self.menu)
        body.addLayout(row(button(ui("‹  工作台", "‹  Home"), self.page.show_home, "quiet"), (self.title, 1),
                           self.adjust, self.more))
        self.goal = label("", "lead")
        self.goal.setMaximumHeight(48)
        self.progress = label("", "muted")
        body.addWidget(self.goal)
        body.addWidget(self.progress)
        self.rules = label("", "scope")
        self.practice = button(ui("本次方法", "Task methods"), self._practice, "ghost")
        self.practice_dialog = None
        body.addLayout(row((self.rules, 1), self.practice))
        self.tabs = QTabWidget()
        body.addWidget(self.tabs, 1)
        plan, box, self.plan_split, self.plan, summary = _split(ui("按顺序安排学习点", "Order learning goals"))
        self.tabs.addTab(plan, ui("学习计划", "Study plan"))
        self.plan.setItemDelegate(Contents(self.plan))
        self.selector = combo(ui("切换学习点", "Switch learning goal"))
        self.selector.setProperty("af", "selection")
        self.selector.activated.connect(self.plan.setCurrentRow)
        self.plan.currentRowChanged.connect(self.selector.setCurrentIndex)
        self.selector.hide()
        self.point_title = label("", "eyebrow", wrap=False)
        self.point = QTextEdit()
        self.point.setProperty("af", "chapter")
        self.point.setMinimumHeight(105)
        self.point.document().setDocumentMargin(0)
        self.point.setReadOnly(True)
        self.point.setAccessibleName(ui("取舍、练习与来源", "Choices, practice and sources"))
        self.point.setTabChangesFocus(True)
        summary.addWidget(self.point, 1)
        self.edit = button(ui("调整学习点", "Edit goal"), self._edit)
        self.new = button(ui("＋ 学习点", "＋ Goal"), lambda: self._form("plan"), "ghost")
        self.look = button(ui("查看依据", "Evidence"), self._look, "quiet")
        self.retry = button(ui("重试这一项", "Retry item"), self._retry)
        self.disposition = button(ui("用途  ", "Purpose  "), lambda: None)
        choose = QMenu(self.disposition)
        for title, role, reason in (
            (ui("用它练习", "Practice this"), "card", "这次要独立答出这个学习点。"),
            (ui("已经会了", "Already know"), "skip", "已掌握，本次不出题。"),
            (ui("略过", "Skip"), "skip", "本次略过，保留材料供参考。"),
            (ui("只作解释", "Explain only"), "explain", "只作为其他题目的解释，不单独出题。"),
            (ui("稍后再练", "Practice later"), "visit", "留待下一轮回看，再决定如何练习。"),
        ):
            choose.addAction(title, lambda _=False, k=role, why=reason: self._set_role(k, why))
        self.disposition.setMenu(choose)
        summary.addWidget(frame("hairline"))
        summary.addLayout(row(self.look, None, self.retry, self.disposition, self.edit))
        self.point_header = row((self.selector, 1), (self.point_title, 1), self.new)
        self.point_title.setMaximumHeight(36)
        summary.insertLayout(0, self.point_header)
        self.plan.currentRowChanged.connect(self._show_point)
        self.plan.itemDoubleClicked.connect(lambda *_: self._edit())

        materials, box, self.source_split, self.sections, reading = _split(ui("勾选交给 Agent 的章节", "Select sections to share with your assistant"))
        self.tabs.addTab(materials, ui("资料与范围", "Materials and scope"))
        self.info = label("", "muted")
        box.insertWidget(0, self.info)
        self.section_hint = label("", "muted")
        reading.addWidget(self.section_hint)
        self.text = QPlainTextEdit()
        self.text.setReadOnly(True)
        self.text.setTabChangesFocus(True)
        self.text.setAccessibleName(ui("本节内容", "Section content"))
        self.text.setProperty("af", "source")
        self.text.setMinimumHeight(62)
        reading.addWidget(self.text, 1)
        self.photo = QScrollArea()
        self.picture = Picture(self.photo)
        self.photo.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.photo.setWidget(self.picture)
        self.photo.hide()
        self.photo.setMinimumHeight(85)
        reading.addWidget(self.photo, 2)
        self.zoom = button(ui("放大原图", "Enlarge"), self._zoom_image, "ghost")
        self.zoom.hide()
        self.reread = button(ui("重读本页", "Reload page"), self._read, "quiet")
        self.supplement = button(ui("为这节补证…", "Add evidence…"), self._supplement)
        reading.addLayout(row(self.zoom, self.reread, None, self.supplement))
        self.sections.currentRowChanged.connect(self._read)
        self.sections.itemChanged.connect(self._scope)
        self.scope_message = label(ui("取消勾选后不会向 Agent 开放该节。", "Uncheck a section to withhold it from your assistant."), "muted")
        self.append = button(ui("补充材料…", "Add material…"), lambda: self._form("append"))
        self.revert_scope = button(ui("还原范围", "Reset scope"), self._revert_scope, "ghost")
        self.revert_scope.hide()
        box.addLayout(row((self.scope_message, 1), self.revert_scope, self.append))

        batches = QWidget()
        batch_layout = QVBoxLayout(batches)
        batch_layout.setContentsMargins(14, 14, 14, 14)
        batch_layout.setSpacing(12)
        self.batches = _list(ui("批次与回执", "Batches and receipts"))
        self.batches.setProperty("af", "index")
        batch_layout.addWidget(self.batches, 1)
        self.none = label(ui("还没有草稿。交接后可在这里查看回稿。", "No drafts yet. Responses will appear here after you share."), "muted")
        batch_layout.addWidget(self.none)
        self.batches.itemDoubleClicked.connect(lambda *_: self._open_batch())
        self.tabs.addTab(batches, ui("草稿与结果", "Drafts and results"))
        self.tabs.currentChanged.connect(self._tab)
        self.condition = label("", "scope")
        self.recover = button(ui("继续编辑", "Resume editing"), self._resume)
        self.recover.hide()
        self.share = button(ui("交给已有 Agent", "Share with assistant"), self._share, "primary")
        self.open_batch = button(ui("打开批次", "Open batch"), self._open_batch, "ink")
        self.stop_sharing = button(ui("停止共享", "Stop sharing"), lambda: self.page.change("revoke"), "quiet")
        self.discover = QCheckBox(ui("允许本机已连接的助手发现这次请求", "Let connected assistants find this request"))
        self.discover.setToolTip(ui("仅本次。若不勾选，助手需要你发来的短码。本机连接无法区分同一用户的不同助手。",
            "This request only. Leave unchecked to require a short code. The connection cannot distinguish assistants under the same system account."))
        body.addWidget(frame("hairline"))
        self.preview = button(ui("核对分享", "Review scope"), self._preview, "ghost")
        body.addLayout(row((self.condition, 1), self.preview))
        self.actions = row(self.discover, None, self.stop_sharing, self.recover, self.open_batch, self.share)
        body.addLayout(self.actions)
        watch(self, self._appearance)
        self._appearance(dark_mode())

    def _appearance(self, dark):
        self.setStyleSheet(course_style(dark))
        if self.p:
            pos = self.point.verticalScrollBar().value()
            self._show_point()
            self.point.verticalScrollBar().setValue(pos)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.adapt(event.size().width())

    def _single_question(self):
        p = self.p
        return (p is not None and not p.get("custom_plan") and len(p["plan"]) == len(p["sections"]) == 1
                and p.get("question_section") == p["plan"][0]["section"] and p["plan"][0]["role"] == "card")

    def adapt(self, width):
        narrow = width < 735
        single = self._single_question()
        pad = 18 if narrow else min(44, width // 26)
        self.layout().setContentsMargins(pad, 14 if narrow else 22, pad, 16)
        self.plan.setVisible(not narrow and not single)
        only_goal = self.plan.count() == 1 and self.p and self.p["budget"] == self.p["planned"] == 1
        self.selector.setVisible(narrow and self.plan.count() > 0 and not single and not only_goal)
        self.plan_split.setSpacing(0 if narrow else 24)
        self.source_split.setSpacing(6 if narrow else 20)
        self.source_split.setDirection(QBoxLayout.Direction.TopToBottom if narrow else QBoxLayout.Direction.LeftToRight)
        self.sections.setMaximumHeight((56 if self.sections.count() == 1 else 106) if narrow else 16777215)
        if self.p:
            title = self.p["title"]
            if single and title == short(self.p["goal"], 64):
                title = ui("我的问题", "My question")
            self.title.setText(self.title.fontMetrics().elidedText(
                title, Qt.TextElideMode.ElideRight, max(65, width - 315)))
            self.goal.setText(short(self.goal.toolTip(), max(22, (width - 54) // 9)))
            self.point_title.setVisible(single or not narrow or bool(only_goal))
            self.discover.setText(ui("允许助手发现", "Allow discovery") if narrow else ui("允许已连接的助手发现这次请求", "Let connected assistants find this request"))
            self.adjust.setText(ui("目标", "Goal") if width < 510 else ui("目标与要求", "Goal and settings"))
            self.recover.setText(ui("续改", "Resume") if narrow else ui("继续编辑", "Resume editing"))
            self.stop_sharing.setText(ui("停止共享", "Stop sharing"))
            self.edit.setToolTip(ui("调整本学习点的用途、来源与前置条件", "Change the purpose, source or prerequisites for this goal"))
            self._fit()

    def _tab(self, index):
        if self._loading:
            return
        single = self._single_question()
        self.progress.setVisible(index == 0 and not single and bool(self.progress.text()))
        self.goal.setVisible(index != 1 and not (single and index == 0))
        if index == 1:
            self._read()
        if self.p:
            draft = next((b for b in reversed(self.p["batches"]) if b["state"] == "draft"), None)
            self.open_batch.setVisible(bool(self.batches.count() if index == 2 else draft))
            self.open_batch.setText(ui("打开批次", "Open batch") if index == 2 else ui("继续试学", "Resume trial"))

    def _reload(self):
        self._incoming = False
        self.page.refresh()

    def changed_elsewhere(self):
        self._incoming = True
        self.condition.setText(ui("收到新进度。完成当前编辑后请刷新，避免覆盖更改。",
            "Progress updated. Finish editing and refresh to avoid overwriting changes."))

    def _practice(self):
        if not self.p or not self.p.get("guidance") or self.page.busy or not self.flush():
            return
        dialog = self.practice_dialog = PracticeDialog(self, self.p)
        apply = dialog.exec()
        self.practice_dialog = None
        choices = dialog.choices()
        changes = dict(practice=choices) if choices != dialog.initial else {}
        if dialog.deck is not None and dialog.deck.currentData() != dialog.initial_deck:
            changes["deck_id"] = dialog.deck.currentData()
        dialog.deleteLater()
        if apply and changes:
            self.page.change("change", **changes)
        elif self._incoming:
            self.page.refresh()

    def has_open_editor(self):
        return bool(self.practice_dialog or self._scope_dirty or self.editor and not sip.isdeleted(self.editor) and self.editor.isVisible())

    def flush(self):
        if self.editor and not sip.isdeleted(self.editor) and self.editor.isVisible():
            if not self.editor.flush():
                return False
        if self._scope_dirty:
            self._scope_timer.stop()
            self._apply_scope()
            return False
        return True

    def buffer_changed(self):
        if not self.p or self.page._closed:
            return
        try:
            self.backup = self.page._disk.project_buffer(self.p["id"])
        except Exception:
            self.page.fail(ui("还未读取本机未提交的编辑。请刷新任务。", "Local unsaved edits unavailable. Refresh this task."))
            return
        self.recover.setVisible(bool(self.backup))

    def received(self):
        if self.p and not self._incoming and not self._scope_dirty:
            self._status()

    def _status(self):
        p = self.p
        if p.get("guidance_notice"):
            status = ui("课程暂停或授权已变。请核对课程。若只暂停课程，重新启用后未到期的交接可恢复。",
                        "Check the course or its permissions. A temporary course pause allows unexpired requests to resume when re-enabled.")
        elif p["paused"]:
            status = ui("已暂停。恢复后继续处理未完成的部分。", "Paused. Resume to continue unfinished work.")
        elif p["waiting"]:
            sent = self.owner.material_reads.get((p["id"], p["version"]))
            if sent is None:
                status = ui("等待助手读取。回原对话发短句，也可以停止共享。",
                    "Waiting for assistant. Send the prompt in your original chat or stop sharing.")
            else:
                details = [f'{len(sent[action])} {unit}' for action, unit in
                           (("read", ui("节文字", "text sections")), ("image", ui("张图片", "images"))) if sent[action]]
                status = ui("已向助手返回计划", "Shared the plan") + (ui("和 ", " and ") + ui("、", ", ").join(details) if details else "") + ui("。还未收到新草稿。", ". No new draft yet.")
        elif p["failed"]:
            status = ui("部分题目未生成。选中失败的学习点，可以单独重试。",
                "Some questions could not be generated. Select a failed goal and retry it separately.")
        elif not p["pending"]:
            status = ui("待办已处理。请核对已有草稿，或补充学习点。", "No pending goals. Review the drafts or add a goal.")
        elif p["shared"]:
            status = ui("所选范围共享中。在原对话里继续，或停止共享。", "Sharing selected material. Continue in the original chat or stop sharing.")
        else:
            status = sharing_summary(p)
        self.condition.setText(status)

    def connection_changed(self):
        if not self.p:
            return
        p = self.p
        bridge = bool(self.owner.bridge)
        self.share.setText(ui("恢复任务", "Resume task") if p["paused"] else ui("先接入助手", "Connect first") if not bridge else
                           ui("查看交接", "View request") if p.get("handoff") else ui("继续交接", "Continue sharing") if p["shared"] else
                           ui("交给助手核对", "Request review") if self._single_question() and p["pending"] else ui("交给已有助手", "Share with assistant"))
        can_share = bridge and not p["paused"] and not p.get("handoff") and not p.get("guidance_notice")
        self.preview.setVisible(bool(can_share))
        self.discover.setVisible(bool(can_share))
        if not bridge:
            self.discover.setChecked(False)

    def display(self, p):
        switching = not self.p or p["id"] != self.p["id"]
        self.p, self._loading = p, True
        self._scope_timer.stop()
        self.revert_scope.hide()
        self.append.show()
        self._scope_dirty = self._incoming = False
        self._read_stamp += 1
        if switching:
            self.tabs.setCurrentIndex(0)
        self.title.setToolTip(p["title"])
        self.goal.setToolTip(p["goal"] + "\n" + p.get("notes", ""))
        selected = sum(s["selected"] for s in p["sections"])
        received = sum(b["planned"] for b in p["batches"])
        stage = [ui(f'计划 {p["planned"]} 张', f"Planned cards {p['planned']}")]
        if selected != p["total_sections"]:
            stage.insert(0, ui(f'已选 {selected} / {p["total_sections"]} 节', f"Sections {selected} / {p['total_sections']}"))
        if p["planned"] >= p["budget"] and not (p["budget"] == p["planned"] == 1):
            stage.append(ui(f'上限 {p["budget"]} 张', f"Limit {p['budget']}"))
        if p["batches"]:
            stage += [ui(f'已收到 {len(p["batches"])} 批', f"Batches received {len(p['batches'])}"), ui(f'分配 {received} 张', f"Allocated cards {received}")]
        if p["failed"]:
            stage += [ui(f'待重试 {p["failed"]} 项', f"Retry {p['failed']}")]
        elif p["pending"] and p["batches"]:
            stage += [ui(f'待出题 {p["pending"]} 项', f"Pending {p['pending']}")]
        if p.get("omitted_points"):
            stage.append(ui(f'暂存 {p["omitted_points"]} 项，重新勾选章节可恢复',
                f"{p['omitted_points']} saved. Reselect sections to restore."))
        compact = len(stage) == 1 and not p.get("guidance_notice")
        self.progress.setText("" if compact else "    ·    ".join(stage))
        self.progress.setToolTip(ui(f'已选 {selected} / {p["total_sections"]} 节 · 计划上限 {p["budget"]} 张 · 待出题 {p["pending"]} 项',
            f"Sections {selected} / {p['total_sections']} · Card limit {p['budget']} · Pending {p['pending']}"))
        summary = practice_summary(p)
        if compact:
            summary = stage[0] if summary == ui("通用偏好", "General preferences") else stage[0] + "    ·    " + summary
        self.rules.setText(summary)
        self.rules.setVisible(bool((compact or p.get("guidance") or p.get("guidance_notice")) and summary != ui("通用偏好", "General preferences")))
        self.practice.setVisible(bool(p.get("guidance")))
        self._status()
        self.lease.stop()
        if p["shared"]:
            self.lease.start(max(1000, int(1000 * p.get("expires_in", 1800)) + 500))
        self.share.setEnabled(p["paused"] or bool(selected and not p.get("guidance_notice")))
        self.pause.setText(ui("恢复任务", "Resume task") if p["paused"] else ui("暂停任务", "Pause task"))
        self.revoke.setVisible(p["shared"])
        self.stop_sharing.setVisible(p["shared"])
        if switching or self.discover.isChecked():
            self.discover.setChecked(False)
        self.connection_changed()
        for w in (self.adjust, self.add, self.rename, self.new, self.append):
            w.setEnabled(not p["paused"])
        self.sections.setEnabled(not p["paused"])
        sections = {s["id"]: s for s in p["sections"]}
        pos = (None, None, None) if switching else tuple(_selected(w) for w in (self.plan, self.sections, self.batches))
        self.plan.clear()
        self.selector.clear()
        for n, item in enumerate(p["plan"]):
            state = study_state(item["state"], ui("已清理", "Cleared"))
            section = sections[item["section"]]
            title = section["title"] if not p.get("custom_plan") and section["title"] != section["locator"] else item["title"]
            if title == section["locator"] and " · " in item["practice"]:
                title = item["practice"].split(" · ", 1)[0]
            state = ui("稍后再练", "Practice later") if item["role"] == "visit" else ui("已会", "Known") if item["why"].startswith("已掌握") else state
            info = ui("请重看", "Revisit") if item.get("attention") else state
            line = f'{n+1:02}    {short(title, 40)}\n{info}   ·   {short(section["locator"], 24)}'
            _entry(self.plan, line, item["id"], title)
            self.selector.addItem(f'{n+1:02}　{short(title, 20)}　·　{info}', item["id"])
        self.sections.clear()
        for s in p["sections"]:
            info = ui(f'{s["chars"]} 字', f"{s['chars']} characters") if s["chars"] else ""
            if s["has_image"] and info:
                info += ui("  ·  图", "  ·  Image")
            if s.get("review"):
                info += ui("  ·  需核对", "  ·  Check")
            if s["duplicate"]:
                info += ui("  ·  重复", "  ·  Duplicate")
            title = short(s["title"], 50)
            entry = _entry(self.sections, title + ("\n" + info.strip(" ·") if info else ""), s["id"], s["locator"])
            entry.setCheckState(_CHECKED if s["selected"] else Qt.CheckState.Unchecked)
            if not (s["chars"] or s["has_image"]):
                entry.setFlags(entry.flags() & ~Qt.ItemFlag.ItemIsUserCheckable)
        self.scope_message.setText(
            ui("更改后停止共享，已有草稿保留。", "Changes stop sharing. Drafts are kept.") if p["shared"] else ui(f'已选 {selected} / {p["total_sections"]} 节', f"Sections {selected} / {p['total_sections']}"))
        gaps = [message for m in p["materials"] for message in m["warnings"]]
        self.info.setText(short(gaps[0], 72) + (ui(f"　等 {len(gaps)} 条", f" · {len(gaps)} warnings") if len(gaps) > 1 else "") if gaps else "")
        self.info.setVisible(bool(gaps))
        self.info.setToolTip("\n".join(gaps))
        self.batches.clear()
        for number, b in zip(range(len(p["batches"]), 0, -1), reversed(p["batches"])):
            state = study_state(b["state"], ui("已清理", "Cleared"))
            _entry(self.batches, ui(f'{state}   ·   分配 {b["planned"]} 张   ·   记录写入 {b.get("written",0)} 张\n'
                                 f'第 {number} 批   ·   第 {b.get("version",1)} 版',
                f"{state}   ·   Allocated {b['planned']}   ·   Recorded writes {b.get('written', 0)}\nBatch {number}   ·   v{b.get('version', 1)}"), b["id"], b["id"])
        self.none.setVisible(not p["batches"])
        self.batches.setVisible(bool(p["batches"]))
        self.tabs.setTabText(2, ui(f'草稿与结果  {len(p["batches"])}', f"Drafts and results  {len(p['batches'])}") if p["batches"] else ui("草稿与结果", "Drafts and results"))
        for listing, ident in zip((self.plan, self.sections, self.batches), pos):
            i = next((i for i in range(listing.count()) if listing.item(i).data(_USER) == ident), 0)
            listing.setCurrentRow(i)
        self._loading = False
        self._show_point()
        self._tab(self.tabs.currentIndex())
        self.adapt(self.width())
        self.buffer_changed()

    def _show_point(self, *_):
        if self._loading or not self.p:
            return
        pos = self.plan.currentRow()
        if pos < 0:
            self.point_title.setText(ui("暂无学习点", "No learning goals"))
            self.point.setPlainText(ui("在资料与范围里选一节，或添加学习点。", "Select a section under Materials and scope, or add a goal."))
            for w in (self.edit, self.look, self.disposition):
                w.setEnabled(False)
            self.retry.hide()
            return
        p = self.p
        item = p["plan"][pos]
        chapters = {s["id"]: s for s in p["sections"]}
        plans = {r["id"]: r for r in p["plan"]}
        prior = [plans[k]["title"] for k in item["after"] if k in plans]
        sections = [chapters[k] for k in [item["section"], *item["also"]] if k in chapters]
        sources = []
        for section in sections:
            material = p["materials"][section["material"]]
            source = [material["title"], section["title"], section["locator"]]
            sources.append("   ·   ".join(dict.fromkeys(filter(None, source))))
        marked = bool(item.get("batch"))
        tone = colors(dark_mode())
        title = item["title"]
        practice = item["practice"]
        generic = sections and title == sections[0]["locator"] and practice.split(" · ", 1)[0].endswith(("？", "?"))
        single = self._single_question()
        short_text = (not single and not p.get("custom_plan") and p["planned"] == p["budget"] == 1
                      and len(p["sections"]) == len(p["plan"]) == 1 and not marked
                      and sections and item["role"] == "card" and item["state"] == "pending"
                      and item["practice"].startswith("主动回忆 · "))
        if single:
            title = p["goal"]
        elif short_text:
            title = ui("用这段材料做一题", "One question from this text")
            practice = ui("用自己的话解释关键关系，再说出一个限制。", "Explain the connection in your own words and name one limit.")
        elif (generic or not p.get("custom_plan")) and " · " in practice:
            # Show the skill and the action, never a paragraph clipped from the answer.
            title, practice = practice.split(" · ", 1)
            if title.endswith(("？", "?")):
                pass
            elif title == "主动回忆":
                title = ui("试着用自己的话解释", "Explain in your own words")
                practice = ui("举一个例子，再说说什么情况下不成立。", "Give an example and say when it breaks down.")
            elif title == "条件应用":
                title = ui("什么时候能用这个公式？", "When can you use this formula?")
            elif title == "方法选择":
                title = ui("换一个条件，方法还成立吗？", "If one condition changes, does the method still work?")
            elif title == "情境表达":
                title = ui("换个场合，你会怎么说？", "How would you say this in another setting?")
            else:
                title = practice
                practice = item["practice"].split(" · ", 1)[0] + ui("，用这节材料出一道独立练习。", " · Create a standalone exercise using this section.")
        if short_text:
            self.point_title.setText(ui("待出题", "To practise"))
        elif single:
            self.point_title.setText(ui("待核对", "Check") if item["state"] == "pending" else study_state(item["state"], ui("已清理", "Cleared")))
        else:
            self.point_title.setText(ui(f'学习点   {pos+1:02}  /  {len(p["plan"]):02}', f"Goal   {pos + 1:02}  /  {len(p['plan']):02}"))
        purpose = dict(plan_choices(_ROLES))[item["role"]]
        extra = "   ·   ".join((purpose, dict(plan_choices(_KINDS))[item["kind"]], ui(f'{cost(item)} 张', f"Cards {cost(item)}"))) if cost(item) else purpose
        def paragraph(caption, content, warn=False):
            tint = tone["warn" if warn else "muted"]
            text = escape(content).replace("\n", "<br>")
            return (f'<p style="margin-top:20px;margin-bottom:5px;color:{tint};font-size:14px"><b>{caption}</b></p>'
                    f'<p style="font-size:17px;margin:0;line-height:145%">{text}</p>')
        size = 21 if single and len(title) > 65 else 24
        html = f'<p style="font-size:{size}px;font-weight:bold;margin:0;line-height:145%">{escape(title)}</p>'
        if not single:
            action = escape(practice).replace("\n", "<br>")
            html += f'<p style="font-size:18px;margin-top:12px;line-height:145%">{action}</p>'
            if p.get("custom_plan") or item["why"] != READING_ORDER:
                html += paragraph(ui("选择理由", "Why this goal"), item["why"])
            if short_text:
                html += paragraph(ui("所选材料", "Selection"), item["title"])
            else:
                html += paragraph(ui("材料出处", "Sources"), "\n".join(sources))
        if prior:
            html += paragraph(ui("先练什么", "Practice first"), ui("、", ", ").join(prior))
        warnings = [item.get("error"), item.get("attention"), *[s.get("review") for s in sections]]
        if any(warnings):
            html += paragraph(ui("需要核对", "Check"), "\n".join(dict.fromkeys(filter(None, warnings))), True)
        if not single and (item["kind"] != "basic" or cost(item) > 1):
            html += f'<p style="color:{tone["muted"]};font-size:14px;margin-top:16px">{escape(extra)}</p>'
        self.point.setHtml(html)
        self.look.setText(ui("查看原问题", "Original question") if single else ui("查看依据", "Evidence"))
        self.look.setEnabled(True)
        self.edit.setText(ui("打开原批次", "Original batch") if marked else ui("调整学习点", "Edit goal"))
        self.edit.setEnabled((marked and item["state"] != "cleaned") or not marked and not p["paused"])
        self.disposition.setVisible(not marked)
        self.disposition.setEnabled(not marked and not p["paused"])
        self.disposition.setText(purpose + "  ")
        self.retry.setVisible(item["state"] == "failed" and not p["paused"])

    def _set_role(self, role, reason):
        if self.page.busy or self._scope_dirty or not self.p or self.p["paused"] or self.plan.currentRow() < 0:
            return
        if self.backup:
            self.page.fail(ui("先继续编辑上次暂存的内容，再改变用途。", "Resume the saved edits before changing the purpose."))
            return
        current = _selected(self.plan)
        rows = [{k: r[k] for k in _FIELDS} for r in self.p["plan"] if not r.get("batch")]
        row = next((r for r in rows if r["id"] == current), None)
        if row:
            if role == "card" and row["kind"] in ("cloze", "optional_reverse", "occlusion"):
                self._edit()
                return
            row.update(role=role, why=reason, cards=(2 if row["kind"] == "reverse" else 1) if role == "card" else 0)
            self.page.change("plan", plan=rows)

    def _look(self):
        if self.plan.currentRow() < 0:
            return
        target = self.p["plan"][self.plan.currentRow()]["section"]
        self.sections.setCurrentRow(next(i for i, s in enumerate(self.p["sections"]) if s["id"] == target))
        self.tabs.setCurrentIndex(1)

    def _read(self, *_):
        if self._loading or not self.p or self.tabs.currentIndex() != 1 or self.sections.currentRow() < 0:
            return
        index = self.sections.currentRow()
        s = self.p["sections"][index]
        m = self.p["materials"][s["material"]]
        self._read_stamp += 1
        stamp = self._read_stamp
        title = f'{m["title"]}   ·   {m["format"]}   ·   ' + (ui("本机提取副本", "Local extract") if m["mode"] == "copy" else ui("引用原件", "Original file"))
        hints = [s["locator"], s.get("review") or s["reason"]]
        self.supplement.setVisible(not s.get("supplement_for") and not self.p["paused"])
        self.section_hint.setText("  ·  ".join(filter(None, [
            short(m["title"], 28), ui("本机副本", "Local copy") if m["mode"] == "copy" else ui("引用原件", "Original file"), *hints])))
        self.section_hint.setToolTip(title + "\n" + "\n".join([m["version"], *m["warnings"]]))
        self.text.show()
        self.text.setPlainText(ui("正在读取本节…", "Loading section…"))
        self.photo.hide()
        self.zoom.hide()
        self._image = None
        self.photo.horizontalScrollBar().setValue(0)
        self.photo.verticalScrollBar().setValue(0)
        self._zoom = False
        pid = self.p["id"]

        def read(service):
            from ..agent import projects
            with service._transaction() as db:
                p = projects.load(db, pid, service.target.identity)
                cache = {}
                text = projects.content(db, p, s["id"], local=True, cache=cache)
                image = projects.content(db, p, s["id"], local=True, cache=cache, image=True) if s["has_image"] else ""
                return text, image

        def done(result):
            if sip.isdeleted(self) or stamp != self._read_stamp:
                return
            if isinstance(result, str):
                self.text.setPlainText(result)
                return
            text, image = result
            self.text.setPlainText(text or ui("没有可提取的文字，请查看页图或原件。", "No text extracted. Check the page image or original."))
            if image:
                pixmap = QPixmap()
                if not pixmap.loadFromData(base64.b64decode(image)):
                    self.text.appendPlainText(ui("图片读取失败，请核对原件。", "Image unavailable. Check the original."))
                    return
                self.text.setVisible(bool(text.strip()))
                self._image = pixmap
                self.photo.show()
                self.zoom.show()
                self._fit()
                QTimer.singleShot(50, self._fit)

        self.owner.run(read, done, done)

    def _supplement(self):
        if self._scope_dirty or self.page.busy or self.sections.currentRow() < 0:
            return
        from .learning_materials import supplement
        p = self.p
        section = p["sections"][self.sections.currentRow()]
        opts = supplement(self, section)
        if opts is None:
            return
        if (self.p["id"], self.p["version"]) != (p["id"], p["version"]):
            self.page.fail(ui("材料已更新，请重新选择要补证的章节。", "Material changed. Reselect the section to annotate."))
            return
        self.page.change("append", **opts)

    def _fit(self):
        if sip.isdeleted(self) or not getattr(self, "_image", None) or not self.photo.isVisible():
            return
        image = self._image if self._zoom else self._image.scaled(
            self.photo.maximumViewportSize(), Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation)
        self.picture.setPixmap(image)
        self.picture.resize(image.size())
        self.zoom.setText(ui("适应窗口", "Fit window") if self._zoom else ui("放大原图", "Enlarge"))

    def _zoom_image(self):
        self._zoom = not self._zoom
        self._fit()

    def _scope(self, *_):
        if self._loading or self.page.busy:
            return
        self._scope_dirty = True
        self.share.setEnabled(False)
        self.scope_message.setText(ui("正在保存范围…", "Saving scope…"))
        self._scope_timer.start(330)

    def scope_pending(self):
        return self._scope_dirty

    def scope_failed(self):
        self.scope_message.setText(ui("范围保存失败。选择仍在本窗口，重新勾选可重试。", "Could not save scope. Selection remains here. Reselect to retry."))
        self.revert_scope.show()
        self.append.hide()

    def _revert_scope(self):
        self.display(self.p)
        self._reload()

    def _apply_scope(self):
        if self.page.busy or not self._scope_dirty:
            return
        chosen = [self.sections.item(i).data(_USER) for i in range(self.sections.count())
                  if self.sections.item(i).checkState() == _CHECKED]
        # Only a successful display() clears the pending selection. A failed
        # write must remain visible and block sharing and closing.
        locked = {key for item in self.p["plan"] if item.get("batch") for key in [item["section"], *item["also"]]}
        if not chosen or not locked <= set(chosen):
            self.display(self.p)
            self.page.fail(ui("请至少保留一节。已有批次引用的章节需保留，可在原批次排除卡片。",
                "Keep at least one section. Sections used by existing batches must remain. Exclude cards in the corresponding batch instead."))
            return
        self.page.change("change", selected=chosen)

    def _edit(self):
        if self.plan.currentRow() < 0:
            return
        p = self.p["plan"][self.plan.currentRow()]
        if p.get("batch"):
            self.page.open_task(p["batch"])
        elif not self.p["paused"]:
            self._form("plan", p)

    def _form(self, mode, point=None, recovery=None):
        if self._scope_dirty or self.page.busy:
            return
        if self.backup and not recovery:
            self.page.fail(ui("尚有一份未提交的编辑。请点“继续编辑”保存或放弃，再进行下一项修改。",
                "You have unsaved edits. Resume editing to save or discard them before making another change."))
            return
        self.editor = ProjectForm(self, mode, point, recovery)
        self.editor.finished.connect(self._finished)
        self.editor.open()

    def _finished(self, *_):
        self.editor = None
        if self._incoming:
            self._reload()

    def _resume(self):
        if self.backup:
            key = self.backup["point"]
            point = next((r for r in self.p["plan"] if r["id"] == key and not r.get("batch")), None)
            self._form(self.backup["mode"], point, self.backup)

    def _open_batch(self):
        ident = (_selected(self.batches) if self.tabs.currentIndex() == 2 else
                 next((b["id"] for b in reversed(self.p["batches"]) if b["state"] == "draft"), None))
        if ident:
            self.page.open_task(ident)

    def _retry(self):
        self.page.change("retry", points=[_selected(self.plan)])

    def _pause(self):
        self.page.change("resume" if self.p["paused"] else "pause")

    def _share(self):
        if self.p["paused"]:
            self._pause()
        elif not self._scope_dirty:
            if not self.owner.bridge:
                self.page._connection()
            elif self.p.get("handoff"):
                self.page.instructions(self.p)
            elif self.p.get("legacy_preferences") or self.p.get("guidance_omitted"):
                self._preview()
            else:
                self._send(self.p, False)

    def _preview(self):
        if self.page.busy or self._scope_dirty or not self.p.get("sharing_preview"):
            return
        from .learning_sharing import SharingPreview
        project = self.p
        dialog = SharingPreview(self, project)
        if dialog.exec():
            self._send(project, dialog.omit.isChecked())
        dialog.deleteLater()

    def _send(self, project, omit):
        if (not self.p or self.p["id"] != project["id"] or self.p["version"] != project["version"]
                or self.p.get("sharing_preview") != project.get("sharing_preview")):
            self.page.fail(ui("交接内容已变化，请刷新后核对本次分享。",
                              "Sharing details changed. Refresh and review this request."))
            return
        self.page.change("share", discover=self.discover.isChecked(), omit_guidance=omit,
                         preview=project["sharing_preview"])

    def _clean(self):
        if QMessageBox.question(self, ui("清理本机任务", "Clear local task"),
                ui("清理此任务的提取材料、计划、未提交的编辑并停止共享。"
                "原文件、审核草稿中的摘录和图片、Anki 已有笔记与回执不会删除。继续吗？",
                    "Clear extracted material, the plan and unsaved edits, and stop sharing? Original files, draft excerpts and images, existing Anki notes and receipts will remain."),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No) == QMessageBox.StandardButton.Yes:
            self.page.change("clean")
