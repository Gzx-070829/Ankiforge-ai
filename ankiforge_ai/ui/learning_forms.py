"""Edit one pending point or add a source. Unsent work stays on this device."""
from __future__ import annotations

from .ui_locale import ui
import secrets

from aqt.qt import (QCheckBox, QComboBox, QDialog, QFormLayout, QLineEdit, QListWidget,
                    QListWidgetItem, QMessageBox, QPlainTextEdit, QScrollArea, QSpinBox,
                    QTimer, Qt, QVBoxLayout, QWidget, sip)

from ..agent.collection import Problem
from ..agent.study_plan import cost
from .course_surface import prepare
from .learning_widgets import button, choose_file, combo, label, row, short

_CHECKED = Qt.CheckState.Checked
_USER = Qt.ItemDataRole.UserRole
_KINDS = (("basic", "单向问答"), ("cloze", "挖空"), ("occlusion", "图片遮挡"),
          ("reverse", "双向问答"), ("optional_reverse", "可选双向"))
_ROLES = (("card", "制卡"), ("explain", "只作解释"), ("visit", "稍后再练"), ("skip", "跳过"))
_LABELS = {
    "basic": "Basic", "cloze": "Cloze", "occlusion": "Image occlusion",
    "reverse": "Reversed", "optional_reverse": "Optional reverse",
    "card": "Make a card", "explain": "Explain only", "visit": "Practice later", "skip": "Skip",
}


def plan_choices(options):
    return [(key, ui(zh, _LABELS[key])) for key, zh in options]


_FIELDS = ("id", "section", "title", "practice", "why", "role", "kind", "cards", "after", "also")


def _read(w):
    if isinstance(w, QComboBox):
        return w.currentData()
    if isinstance(w, QSpinBox):
        return w.value()
    if isinstance(w, QPlainTextEdit):
        return w.toPlainText()
    if isinstance(w, QListWidget):
        return [w.item(i).data(_USER) for i in range(w.count()) if w.item(i).checkState() == _CHECKED]
    if isinstance(w, QCheckBox):
        return w.isChecked()
    return w.text()


def _write(w, value):
    if isinstance(w, QComboBox):
        w.setCurrentIndex(max(0, w.findData(value)))
    elif isinstance(w, QSpinBox):
        w.setValue(value)
    elif isinstance(w, QPlainTextEdit):
        w.setPlainText(value)
    elif isinstance(w, QListWidget):
        for i in range(w.count()):
            item = w.item(i)
            item.setCheckState(_CHECKED if item.data(_USER) in value else Qt.CheckState.Unchecked)
    elif isinstance(w, QCheckBox):
        w.setChecked(value)
    else:
        w.setText(value)


class ProjectForm(QDialog):
    """A native-only recovery buffer cannot publish a plan or widen a grant."""

    def __init__(self, details, mode, point=None, recovery=None):
        super().__init__(details)
        self.details = details
        self.page = details.page
        self.owner = self.page.owner
        self.p = self.page.project
        self.mode = mode
        self.ident = (point or {}).get("id") or (recovery or {}).get("point") or "pt" + secrets.token_hex(5)
        self.fields = {}
        self._busy = self._dirty = self._finished = False
        self._pending = None
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self._save_local)
        prepare(self)
        self.setWindowTitle("AnkiForge · " + dict(plan=ui("调整学习点", "Edit learning goal"), append=ui("补充材料", "Add material"), title=ui("任务名称", "Task name"))[mode])
        self.resize(620, 680 if mode == "plan" else 440)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        body = QVBoxLayout(self)
        body.setContentsMargins(24, 22, 24, 18)
        body.setSpacing(10)
        heading = {"plan": ui("调整未出卡的学习点", "Edit a goal with no cards yet") if point else ui("新增学习点", "Add learning goal"),
                   "append": ui("补充一份材料", "Add more material"), "title": ui("给任务命名", "Name task")}[mode]
        body.addWidget(label(heading, "title"))
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        box = QWidget()
        box.setProperty("af", "surface")
        self.form = QFormLayout(box)
        self.form.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        self.form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.AllNonFixedFieldsGrow)
        self.form.setContentsMargins(1, 2, 6, 2)
        self.form.setVerticalSpacing(12)
        scroll.setWidget(box)
        body.addWidget(scroll, 1)
        if mode == "plan":
            self._plan(point)
        elif mode == "append":
            self._append()
        else:
            self._line("title", ui("任务名称", "Task name"), self.p["title"], 100)
        self.notice = label(ui("关闭后可在本机继续编辑。应用后需重新交接。", "Resume locally after closing. Share again after applying changes."), "muted")
        body.addWidget(self.notice)
        self.discard = button(ui("放弃本次编辑", "Discard edits"), self._discard, "ghost")
        self.save = button(ui("保存到计划", "Save to plan") if mode == "plan" else ui("应用", "Apply"), self._apply, "primary")
        body.addLayout(row(self.discard, None, button(ui("稍后继续", "Resume later"), self.reject), self.save))
        if recovery:
            for k, v in recovery["fields"].items():
                if k in self.fields:
                    _write(self.fields[k], v)
            if mode == "plan" and any(recovery["fields"].get(k) for k in ("after", "also")):
                self.related.setChecked(True)
                self._related()
            if recovery["version"] == self.p["version"]:
                self.notice.setText(ui("已恢复上次未提交的输入。请核对后应用。", "Recovered unsaved input. Review before applying."))
            else:
                self.notice.setText(ui("任务已变化，已取回旧输入。请核对范围、顺序与新计划再保存。",
                    "Task changed. Previous input restored. Check the scope, order and revised plan before saving."))
        if mode == "plan":
            self._limits()
        for widget in self.fields.values():
            for name in ("currentIndexChanged", "itemChanged", "valueChanged", "textChanged", "toggled"):
                signal = getattr(widget, name, None)
                if signal is not None:
                    signal.connect(self._change)
                    break

    def _line(self, name, caption, initial, maximum):
        w = self.fields[name] = QLineEdit()
        w.setMaxLength(maximum)
        w.setText(initial)
        w.setAccessibleName(caption)
        self.form.addRow(caption, w)
        return w

    def _choice(self, key, caption, values, selected):
        w = self.fields[key] = combo(caption, values)
        w.setCurrentIndex(max(0, w.findData(selected)))
        self.form.addRow(caption, w)
        return w

    def _multiple(self, key, caption, options, checked):
        w = self.fields[key] = QListWidget()
        w.setAccessibleName(caption)
        w.setMaximumHeight(88)
        w.setMinimumHeight(60)
        for ident, title in options:
            line = QListWidgetItem(short(title, 72))
            line.setData(_USER, ident)
            line.setCheckState(_CHECKED if ident in checked else Qt.CheckState.Unchecked)
            w.addItem(line)
        if options:
            self.form.addRow(caption, w)

    def _plan(self, point):
        item = point or {}
        sections = [(s["id"], f'{s["title"]} · {s["locator"]}') for s in self.p["sections"] if s["selected"]]
        self.current = [{k: r[k] for k in _FIELDS} for r in self.p["plan"] if not r.get("batch")]
        pos = next((n for n, v in enumerate(self.current) if v["id"] == self.ident), len(self.current))
        self._line("title", ui("学习点", "Learning goal"), item.get("title", ""), 140)
        self._choice("section", ui("主要来源", "Main source"), sections, item.get("section"))
        self._choice("role", ui("本次用途", "Purpose"), plan_choices(_ROLES), item.get("role")).currentIndexChanged.connect(self._limits)
        self._line("why", ui("取舍理由", "Why"), item.get("why", ""), 220)
        self._line("practice", ui("如何提问", "How to ask"), item.get("practice", "说明条件与适用边界"), 200)
        self._choice("kind", ui("笔记类型", "Note type"), plan_choices(_KINDS), item.get("kind")).currentIndexChanged.connect(self._limits)
        count = self.fields["cards"] = QSpinBox()
        pos_field = self.fields["position"] = QSpinBox()
        pos_field.setRange(1, len(self.current) + int(pos == len(self.current)))
        pos_field.setValue(pos + 1)
        self.impact = label("", "accent")
        count.valueChanged.connect(self._impact)
        self._limits()
        count.setValue(item.get("cards", 1))
        self.form.addRow(ui("实际卡数", "Card count"), row(count, (self.impact, 1)))
        self.form.addRow(ui("待办顺序", "Order"), pos_field)
        options = [(r["id"], r["title"]) for r in self.p["plan"] if r["id"] != self.ident]
        self.related = button(ui("前置学习点与合并依据", "Prerequisites and supporting sources"), self._related, "ghost")
        self.related.setCheckable(True)
        self.form.addRow(self.related)
        self._multiple("after", ui("前置学习点", "Prerequisites"), options, item.get("after", []))
        self._multiple("also", ui("合并依据", "Supporting sources"), sections, item.get("also", []))
        self.related.setChecked(bool(item.get("after") or item.get("also")))
        self._related()
        self._impact()

    def _related(self):
        for key in ("after", "also"):
            if self.fields[key].count():
                self.form.setRowVisible(self.fields[key], self.related.isChecked())

    def _impact(self, *_):
        other = sum(cost(r) for r in self.p["plan"] if r["id"] != self.ident)
        total = other + self.fields["cards"].value()
        self.impact.setText(ui(f'全任务计划 {total} / {self.p["budget"]} 张', f"Planned cards {total} / {self.p['budget']}") + (ui(" · 超出上限", " · Over limit") if total > self.p["budget"] else ""))

    def _limits(self, *_):
        if "cards" not in self.fields:
            return
        kind = self.fields["kind"].currentData()
        make = self.fields["role"].currentData() == "card"
        low, high = {"basic": (1, 1), "reverse": (2, 2), "optional_reverse": (1, 2),
                     "cloze": (1, 30), "occlusion": (1, 6)}[kind] if make else (0, 0)
        self.fields["cards"].setRange(low, high)
        self.fields["cards"].setEnabled(low != high)
        self.fields["kind"].setEnabled(make)

    def _append(self):
        text = self.fields["source"] = QPlainTextEdit()
        text.setPlaceholderText(ui("粘贴后续材料，或在下方选择文件。新内容单独分节，保留已生成的批次和手改。",
            "Paste more material or choose a file below. New material gets a separate section. Existing batches and edits stay unchanged."))
        text.setMinimumHeight(140)
        self.form.addRow(text)
        self.fields["file"] = QLineEdit()
        self.fields["file"].setReadOnly(True)
        self.fields["file"].setPlaceholderText(ui("不选文件时使用上方文字", "Uses text above if no file is selected"))
        self.form.addRow(row((self.fields["file"], 1), button(ui("选择文件", "Choose file"), self._choose),
                             button(ui("清除", "Clear"), self.fields["file"].clear, "ghost")))
        self.fields["reference"] = QCheckBox(ui("仅引用磁盘上的原件，移动或更改后需重新导入", "Reference the original only. Reimport if moved or changed."))
        self.form.addRow(self.fields["reference"])

    def _choose(self):
        path = choose_file(self)
        if path:
            self.fields["file"].setText(path)

    def _change(self, *_):
        self._dirty = True
        self.timer.start(420)

    def _values(self):
        return {k: _read(w) for k, w in self.fields.items()}

    def _save_local(self):
        if self._dirty and not self._finished:
            data = dict(mode=self.mode, version=self.p["version"], point=self.ident, fields=self._values())
            self._pending = self.owner._saves.submit(self.page._disk.project_buffer, self.p["id"], data)
            self._dirty = False

    def flush(self):
        if self._finished:
            return True
        self.timer.stop()
        self._save_local()
        try:
            if self._pending:
                self._pending.result()
        except Exception:
            self._dirty = True
            self.notice.setText(ui("本机保存失败，输入保留在此窗口中。请先复制内容并检查磁盘。",
                "Could not save locally. Your input is still here. Copy it before checking the disk."))
            return False
        return True

    def reject(self):
        if not self._busy and self.flush():
            self.details.buffer_changed()
            super().reject()

    def _discard(self):
        if self._busy:
            return
        if QMessageBox.question(self, ui("放弃未提交的编辑", "Discard unsaved edits"), ui("清除这份本机编辑？原计划不变。", "Remove these local edits? The original plan stays unchanged."),
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No) == QMessageBox.StandardButton.Yes:
            self.timer.stop()
            if self._pending:
                self._pending.exception()
            try:
                self.page._disk.project_buffer(self.p["id"], {})
            except Exception:
                self.notice.setText(ui("清除失败，请重试。", "Could not clear. Try again."))
                return
            self._finished = True
            self.reject()

    def _apply(self):
        if self._busy or not self.flush():
            return
        values = self._values()
        mode = self.mode
        if mode == "plan":
            pos = values.pop("position")
            rows = [v for v in self.current if v["id"] != self.ident]
            rows.insert(pos - 1, dict(values, id=self.ident))
            values = dict(plan=rows)
        elif mode == "append":
            if values["file"] and values["source"].strip():
                self.notice.setText(ui("每次添加一种材料。请保留文字或文件其中一项。", "Add one source at a time. Choose text or a file."))
                return
            if values["file"]:
                from .learning_materials import choose_pages
                options = choose_pages(self, values["file"])
                if options is None:
                    return
                values.update(options)
                values.pop("source")
            else:
                values = dict(source=values["source"])
        else:
            mode = "change"
        request = dict(op="project", action=mode, id=self.p["id"], session=self.owner.session,
                       version=self.p["version"], **values)
        self._busy = True
        self.setEnabled(False)
        self.notice.setText(ui("正在检查范围和卡数…", "Checking scope and card count…"))
        self.owner.project_epoch += 1

        def apply(s):
            result = s.request(request, origin="desktop")
            s.project_buffer(request["id"], {})
            return result

        def done(result):
            if sip.isdeleted(self) or self.page._closed:
                return
            self._busy = False
            self.setEnabled(True)
            if isinstance(result, str):
                self.notice.setText(result + ui(" 输入已保留。", " Your input is preserved."))
                return
            self._finished = True
            self.page._present(result)
            self.accept()

        self.owner.run(apply, done, done)
