"""Separate navigation, one edit scope and the actual write selection."""
from __future__ import annotations

from .ui_locale import mark_label, scope_label, ui
from aqt.qt import (
    QCheckBox, QFrame, QHBoxLayout, QLineEdit, QListWidget, QListWidgetItem,
    Qt, QVBoxLayout, QWidget,
)

from .batch_logic import changed, concise_title, matching, omission, separate_check, write_alerts
from .learning_widgets import button, combo, label, row, short
from .review_content import item_title
from .review_summary import needs_attention, question

def _filters():
    return [("all", ui("全部", "All")), ("attention", ui("需要判断", "Needs review")), ("changed", ui("已修改", "Edited")),
            ("kept", ui("保留", "Kept")), ("excluded", ui("已排除", "Excluded")), ("duplicate", ui("重复", "Duplicate"))]


def _requests():
    return {
        "trial": (ui("按试学标记改题", "Use trial marks"), "逐条按试学标记改题。没有标记的请按补充要求或学习目标精简。"),
        "shorten": (ui("缩短答案", "Shorten answer"), "缩短答案，保留结论、必要条件和单位。"),
        "condition": (ui("补充必要条件", "Add conditions"), "对照依据补充必要条件，标出无法核实的部分。"),
        "beginner": (ui("适合初学者", "For beginners"), "改成适合初学者的问答，补出理解所需的关键一步。"),
        "advanced": (ui("提高难度", "More difficult"), "提高难度，侧重应用和容易混淆的边界。"),
        "direction": (ui("改变练习方向", "Change focus"), "按指定方向调整提问和答案。"),
        "regenerate": (ui("重新生成", "Regenerate"), "按原学习目标重新生成选中的内容，保留用户补充。"),
    }


_CHECKED = Qt.CheckState.Checked
_OFF = Qt.CheckState.Unchecked


class BatchPanel(QFrame):
    """Check marks in Edit are never copied to Keep or interpreted as approval."""
    def __init__(self, navigate, apply, suggest):
        super().__init__()
        self.setProperty("af", "rail")
        self.draft = False
        self.can_request = self.dirty = self.waiting = False
        self.navigate, self.apply = navigate, apply
        self.rows = []
        self.mode = "review"
        self.edited = set()
        self.marks = set()
        self.issues = {}
        self._reasons = ()
        self.return_scope = None
        self.setMinimumWidth(230)
        column = QVBoxLayout(self)
        column.setContentsMargins(13, 15, 13, 15)
        column.setSpacing(9)
        self.title = label("", "heading", wrap=False)
        self.matches = label("", "muted", wrap=False)
        column.addLayout(row(self.title, None, self.matches))
        self.filters = combo(ui("按处理状态筛选", "Filter by status"), _filters())
        self.query = QLineEdit()
        self.query.setClearButtonEnabled(True)
        self.query.setAccessibleName(ui("搜索章节、练习或问答", "Search sections, exercises or cards"))
        self.query.setPlaceholderText(ui("搜索题答", "Search cards"))
        self.controls = controls = QHBoxLayout()
        controls.addWidget(self.filters, 4)
        controls.addWidget(self.query, 5)
        column.addLayout(controls)
        self.all = QCheckBox()
        self.all.clicked.connect(self._toggle_all)
        column.addWidget(self.all)
        self.alerts = QWidget()
        alert_box = QVBoxLayout(self.alerts)
        alert_box.setContentsMargins(0, 0, 0, 0)
        alert_box.setSpacing(4)
        self.blocked = button("", lambda: self._jump("blocked"), "ghost")
        self.pending = button("", lambda: self._jump("selected"), "quiet")
        self.omitted = button("", lambda: self._jump("excluded"), "quiet")
        self.reason = label("", "eyebrow")
        alert_box.addLayout(row(self.blocked, self.pending, self.omitted))
        column.addWidget(self.alerts)
        column.addWidget(self.reason)
        self._chosen_reason = None
        self.groups = {}
        self.list = QListWidget()
        self.list.setProperty("af", "index")
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.list.setSpacing(2)
        column.addWidget(self.list, 1)
        self.issue = label("", "eyebrow")
        self.issue.setMaximumHeight(64)
        column.addWidget(self.issue)
        self.footer = QWidget()
        actions = QVBoxLayout(self.footer)
        actions.setContentsMargins(0, 0, 0, 0)
        actions.setSpacing(7)
        self.operation = combo(ui("希望怎样修改", "Requested changes"), [(k, v[0]) for k, v in _requests().items()])
        self.requirement = QLineEdit()
        self.requirement.setAccessibleName(ui("补充修订要求", "Additional instructions"))
        self.requirement.setMaxLength(360)
        self.suggest = button(ui("下次也这样出题…", "Use this approach next time…"), suggest, "ghost")
        self.discover = QCheckBox(ui("允许当前连接直接找到这次请求", "Let this connection find the request"))
        self.discover.setToolTip(ui("同一系统用户下已接入的助手均可发现。默认仅凭短码接手。",
            "Other connected assistants under your account can find this request. By default a short code is required."))
        self.help = label("", "muted")
        self.execute = button("", self._execute, "primary")
        self.execute.setMinimumHeight(39)
        for w in (self.operation, self.requirement, self.suggest, self.discover, self.help, self.execute):
            actions.addWidget(w)
        column.addWidget(self.footer)
        self.hint = label("", "muted")
        column.addWidget(self.hint)
        self.filters.currentIndexChanged.connect(self._search)
        self.query.textChanged.connect(self._search)
        self.list.currentRowChanged.connect(self._navigate)
        self.list.itemChanged.connect(self._clicked)
        self.operation.currentIndexChanged.connect(self._scope_changed)
        self.requirement.textChanged.connect(self._scope_changed)

    def marked(self, ident, value):
        if value:
            self.marks.add(ident)
        else:
            self.marks.discard(ident)

    def reset(self, rows, draft, requests, keep_marks):
        if not keep_marks:
            self.return_scope = None
            self.marks.clear()
            self.filters.setCurrentIndex(0)
            self.query.clear()
            self.requirement.clear()
            self.discover.setChecked(False)
        self.rows = rows
        self._chosen_reason = None
        self.draft = draft
        self.marks.intersection_update(r["id"] for r in rows)
        self.edited = set()
        self.list.blockSignals(True)
        self.list.clear()
        for _ in rows:
            self.list.addItem(QListWidgetItem())
        self.list.blockSignals(False)

    def update_rows(self, rows, index, edited, can_request, dirty, waiting=False, *, mode, issues):
        self.rows, self.edited = rows, edited
        self.can_request, self.dirty, self.waiting = can_request, dirty, waiting
        self.issues = issues
        editing, keeping = mode == "edit", mode == "keep"
        if not keeping or not self.draft:
            self.return_scope = None
        self.mode = mode
        reasons = tuple(dict.fromkeys(v["reason"] for v in issues.values()))
        if reasons != self._reasons:
            self._reasons = reasons
            self.filters.blockSignals(True)
            old = self.filters.currentData()
            self.filters.clear()
            for key, text in _filters() + [("reason/" + r, mark_label(r)) for r in reasons]:
                self.filters.addItem(text, key)
            self.filters.setCurrentIndex(max(self.filters.findData(old), 0))
            self.filters.blockSignals(False)
        self.title.setText(ui("选择要改的题", "Choose edits") if editing else ui("选择要保留的题", "Choose notes") if keeping else
                           ui("本批笔记", "Batch notes") if self.draft else ui("逐项结果", "Results"))
        self.list.setAccessibleName(ui("选择要修改的笔记", "Select notes to edit") if editing else ui("勾选将写入的笔记", "Select notes to write") if keeping else ui("查看笔记", "View notes"))
        self.footer.setVisible(editing)
        self.suggest.setVisible(editing and bool(issues))
        self.all.setVisible(editing or keeping)
        self._alerts(index, keeping and self.draft)
        if hasattr(self, "dialog"):
            from . import write_list
            write_list.present(self, keeping)
        self.hint.setVisible(False)
        self.filters.setToolTip(ui("筛选会移除隐藏的修订勾选", "Filtering deselects hidden edits") if editing else ui("筛选不改变保留项", "Filters do not change notes to keep"))
        self.list.blockSignals(True)
        for i, note in enumerate(rows):
            item = self.list.item(i)
            duplicate = note.get("duplicate", False)
            mark = issues.get(note["id"])
            status = [f"{i + 1:02d}"]
            if editing:
                status.append(mark_label(mark["reason"]) if mark else ui("待选", "Select"))
            elif keeping:
                action = ui("原位更新", "Update in place") if note.get("edit_target") else ui("新增", "New")
                status.append(scope_label(omission(note)) or (ui("重复，跳过", "Duplicate skipped") if duplicate else
                              action + ui(f' · {note.get("preview_cards", 0)} 张卡', f" · {note.get('preview_cards', 0)} cards")))
            elif self.draft:
                status.append(mark_label(mark["reason"]) if mark else scope_label(omission(note)) or item_title(note, True))
            else:
                status.append(item_title(note, False))
            if self.draft and not duplicate and (note["id"] in edited or changed(note)):
                status.append(ui("已改", "Edited"))
            if keeping and i in self.groups.get("blocked", {}):
                status.insert(1, ui("无法写入", "Blocked"))
            elif keeping and separate_check(note):
                status.append(ui("回车查看差异，空格单独勾选", "Enter for changes, Space to select individually"))
            elif self.draft and not duplicate and note["selected"] and needs_attention(note):
                status.append(ui("待核对", "Review"))
            text = concise_title(question(note, note.get("faces") or [])) or ui("图片题", "Image")
            item.setText("  ·  ".join(status) + "\n" + short(text, 55))
            item.setToolTip(next((g[i] for g in self.groups.values() if i in g),
                                 text[:300] if keeping and len(text) > 20 else ""))
            item.setData(Qt.ItemDataRole.AccessibleTextRole, ui("，", ", ").join(status) + ui("。", ". ") + text[:200])
            if hasattr(self, "notes"):
                parts = self.notes.single(note) if keeping else ()
                item.setData(Qt.ItemDataRole.AccessibleDescriptionRole,
                             "\n".join(part[0] for part in parts[1:]) if parts else "")
            flags = Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable
            if editing or keeping and not duplicate:
                flags |= Qt.ItemFlag.ItemIsUserCheckable
                checked = note["id"] in self.marks if editing else note["selected"]
                item.setCheckState(_CHECKED if checked else _OFF)
            else:
                item.setData(Qt.ItemDataRole.CheckStateRole, None)
            item.setFlags(flags)
        self.list.setCurrentRow(index)
        self.list.blockSignals(False)
        issue = issues.get(rows[index]["id"]) if 0 <= index < len(rows) else None
        detail = (issue or {}).get("detail")
        self.issue.setText(short(detail, 48) if detail else "")
        self.issue.setVisible(bool(detail and editing))
        self._filter()

    def _alerts(self, index, keeping):
        self.groups = write_alerts(self.rows) if keeping else {}
        self.alerts.setVisible(any(self.groups.values()))
        self.reason.setVisible(bool(self._chosen_reason == index and self.groups and
                                    index not in self.groups["blocked"] and not self.groups["blocked"]))
        if not any(self.groups.values()):
            return
        for key, control, title in (("blocked", self.blocked, ui("冲突", "Conflict")),
                                    ("selected", self.pending, ui("待核对", "Review")),
                                    ("excluded", self.omitted, ui("未选提醒", "Excluded"))):
            group = self.groups[key]
            control.setVisible(bool(group) and (key != "excluded" or self.dialog._area >= 540))
            if key != "blocked" and self.dialog._area < 410 and self.groups["blocked"]:
                control.hide()
            control.setText(f"{title} {len(group)}  ›")
            control.setToolTip(ui("跳到下一条并清除搜索筛选，不改变勾选。", "Go to next and clear filters. Keeps selections."))
        key = next((k for k, g in self.groups.items() if index in g), None)
        if key:
            detail = self.groups[key][index]
            action = {"blocked": ui("请处理或排除", "Resolve or exclude"), "selected": ui("仅提醒", "Reminder only"), "excluded": ui("不影响写入", "Does not block writing")}[key]
            self.reason.setText(ui(f"第 {index + 1} 条 · {action}　", f"Note {index + 1} · {action}  ") + short(detail, 120))
            self.reason.setToolTip(detail)
        else:
            self.reason.setText("")
            self.reason.hide()
            self.reason.setToolTip("")

    def _jump(self, key):
        if self.mode != "keep" or not self.list.isEnabled() or not self.groups.get(key):
            return
        group = self.groups[key]
        target = next((i for i in group if i > self.list.currentRow()), next(iter(group)))
        # Clear filters together so their automatic navigation cannot pick another note.
        self.return_scope = None
        for widget in (self.filters, self.query):
            widget.blockSignals(True)
        self.filters.setCurrentIndex(0)
        self.query.clear()
        for widget in (self.filters, self.query):
            widget.blockSignals(False)
        self._chosen_reason = target
        self._filter()
        self.list.setCurrentRow(target)
        self._alerts(target, True)
        self.list.scrollToItem(self.list.item(target))
        self.list.setFocus()
        self.dialog._sync()

    def _navigate(self, index):
        if index >= 0 and not self.list.item(index).isHidden():
            self.navigate(index)

    def _search(self, *_):
        self.return_scope = None
        self._filter()
        current = self.list.currentItem()
        if current and current.isHidden():
            for i in range(self.list.count()):
                if not self.list.item(i).isHidden():
                    self.list.setCurrentRow(i)
                    break
        # A search can leave the cursor unchanged, even in an empty list.
        # Selection and approval then still need to reflect the new filter.
        if self.mode == "keep" and hasattr(self, "dialog") and not self.dialog._loading:
            self.dialog._sync()

    def selected_view(self, *, restore=False):
        if self.mode != "keep" or not self.draft or not self.list.isEnabled():
            return
        if restore:
            if self.return_scope is None:
                return
            mode, text, index, position = self.return_scope
            self.return_scope = None
        else:
            if self.return_scope is not None:
                return
            self.return_scope = (self.filters.currentData(), self.query.text(), self.list.currentRow(),
                                 self.list.verticalScrollBar().value())
            mode, text, index, position = "kept", "", -1, 0
        for w in (self.filters, self.query):
            w.blockSignals(True)
        self.filters.setCurrentIndex(max(0, self.filters.findData(mode)))
        self.query.setText(text)
        for w in (self.filters, self.query):
            w.blockSignals(False)
        self._filter()
        visible = [n for n in range(self.list.count()) if not self.list.item(n).isHidden()]
        if visible:
            self.list.setCurrentRow(index if index in visible else visible[0])
        self.dialog._sync()
        if visible:
            self.list.setFocus(Qt.FocusReason.OtherFocusReason)
            self.list.verticalScrollBar().setValue(position)
        else:
            self.query.setFocus(Qt.FocusReason.OtherFocusReason)

    def _filter(self):
        mode = self.filters.currentData() or "all"
        visible = set(matching(self.rows, mode, self.query.text(), self.edited))
        if mode.startswith("reason/"):
            visible = {i for i in visible if self.issues.get(self.rows[i]["id"], {}).get("reason") == mode[7:]}
        self.list.blockSignals(True)
        for i in range(self.list.count()):
            item = self.list.item(i)
            item.setHidden(i not in visible)
            if self.mode == "edit" and i not in visible:
                self.marked(self.rows[i]["id"], False)
                item.setCheckState(_OFF)
        self.list.blockSignals(False)
        self.matches.setText(ui(f"{len(visible)} / {len(self.rows)} 条", f"{len(visible)} / {len(self.rows)}") if visible else ui("无匹配", "No match"))
        self._scope_changed()

    def _eligible(self):
        return [i for i in range(self.list.count()) if not self.list.item(i).isHidden()
                and (self.mode != "keep" or not (self.rows[i].get("duplicate") or separate_check(self.rows[i])))]

    def indices(self):
        return [i for i in self._eligible() if self.list.item(i).checkState() == _CHECKED]

    def _clicked(self, widget):
        index = self.list.row(widget)
        if index < 0 or widget.isHidden():
            return
        state = widget.checkState() == _CHECKED
        if self.mode == "keep" and not self.rows[index].get("duplicate"):
            self.apply([index], "retain" if state else "exclude", "")
        elif self.mode == "edit":
            self.marked(self.rows[index]["id"], state)
            self._scope_changed()

    def _toggle_all(self, checked):
        if self.mode == "keep":
            indices = self._eligible()
            if indices:
                self.apply(indices, "retain" if checked else "exclude", "")
            self._scope_changed()
            return
        self.list.blockSignals(True)
        for i in self._eligible():
            self.list.item(i).setCheckState(_CHECKED if checked else _OFF)
            self.marked(self.rows[i]["id"], checked)
        self.list.blockSignals(False)
        self._scope_changed()

    def _scope_changed(self, *_):
        n, total = len(self.indices()), len(self._eligible())
        self.all.setTristate(0 < n < total)
        self.all.setCheckState(_CHECKED if n and n == total else Qt.CheckState.PartiallyChecked if n else _OFF)
        self.all.setEnabled(bool(total))
        if self.mode == "keep":
            limited = any(row.get("duplicate") or separate_check(row) for row in self.rows)
            label = (ui("全选可批选项", "Select eligible") if limited else
                     ui("全选结果", "Select results") if self.filters.currentIndex() or self.query.text()
                     else ui("全选", "Select all"))
            label = f"{label}  {n} / {total}" if total else ui("无可批选项", "None eligible")
            scope = ui("勾选或取消只影响当前筛选中可批选的题。跳过重复项，保留单独核对的选择。",
                       "Select or clear eligible results only. Duplicates and individual choices are skipped.")
            self.all.setText(label)
            self.all.setToolTip(scope)
            self.all.setAccessibleDescription(scope)
        else:
            self.all.setToolTip("")
            self.all.setAccessibleDescription("")
            self.all.setText(ui(f"全选当前结果    {n} / {total}", f"Select results    {n} / {total}"))
        key = self.operation.currentData()
        self.requirement.setPlaceholderText(ui("想改练什么？（必填）", "What to practice? (required)") if key == "direction" else ui("补充要求（可选）", "Instructions (optional)"))
        self.execute.setText((ui("替换请求，改 ", "Replace request · ") if self.waiting else ui("请改这 ", "Request edits · ")) + ui(f"{n} 条", f"{n} notes"))
        self.execute.setEnabled(bool(n and self.can_request and
                                     (key != "direction" or self.requirement.text().strip())))
        self.help.setText(ui("先保存手改内容，再交给助手。", "Save manual edits before sharing.") if self.dirty else
                          ui("请先加载最新版本或检查授权。", "Load the latest version or check access.") if not self.can_request else
                          ui("替换会让上一条修订请求失效。", "Replacing invalidates the last revision request.") if self.waiting else
                          "")
        self.help.setVisible(bool(self.help.text()))
        self.hint.setVisible(self.mode == "edit" and bool(self.filters.currentIndex() or self.query.text()))
        self.hint.setText(ui("只修订当前勾选的题，筛选后已移除隐藏项。", "Only selected items will change. Hidden items have been deselected."))

    def _execute(self):
        if self.mode == "edit" and self.execute.isEnabled():
            key = self.operation.currentData()
            self.apply(self.indices(), key, _requests()[key][1] + self.requirement.text().strip())
