"""Native trial controls around Anki's actual pre-write renderer."""
from __future__ import annotations

from .ui_locale import ui
import json

from aqt.qt import (
    QApplication, QComboBox, QDialog, QHBoxLayout, QKeySequence, QLineEdit, QListWidget,
    QListWidgetItem, QMenu, QPlainTextEdit, QProgressBar, QPushButton, QShortcut,
    QPoint, QSizePolicy, QSpinBox, QTextEdit, QTimer, Qt, QVBoxLayout, QWidget, sip,
)

from .learning_widgets import button, label, row
from .reading import frame
from .studio import icon, tool
from .trial import REASONS, navigation_name

def _mark_labels():
    return (
        ui("题意不清　·　缺少条件或指代不明", "Unclear · Missing condition or unclear reference"),
        ui("能猜对　·　换种错误思路也会得到这个答案", "Guessable · A wrong method gives the same answer"),
        ui("理由没懂　·　缺了关键一步或适用条件", "Reasoning · Missing step or condition"),
        ui("太长　·　只留判分要点，把展开说明放到补充", "Too long · Move details to Extra"),
        ui("已经会了　·　换一道能检验迁移的问题", "Already know · Test transfer instead"),
        ui("自定义意见　·　写下希望怎样修改", "Other · Describe the change"),
    )


class TrialControls:
    """A private, keyboard-friendly, ungraded pass through a batch."""
    def __init__(self, dialog):
        self.host = dialog
        self.responses = {}
        self.aliases = {}
        self.reading = False
        # The full index opens on demand. Its rows never contain the answer.
        self.rail = QDialog(dialog, Qt.WindowType.Popup)
        self.rail.setWindowTitle(ui("本批练习", "This batch"))
        layout = QVBoxLayout(self.rail)
        layout.setContentsMargins(13, 15, 13, 14)
        self.count = label("", "positive")
        self.total = label("", "muted", wrap=False)
        layout.addLayout(row(self.count, None, self.total))
        self.list = QListWidget()
        self.list.setProperty("af", "index")
        self.list.setSpacing(2)
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.setAccessibleName(ui("试学列表", "Trial list"))
        self.list.itemClicked.connect(self._picked)
        self.list.itemActivated.connect(self._picked)
        layout.addWidget(self.list, 1)
        self.rename = button(ui("给这张取代号", "Name this card"), self._rename, "quiet")
        self.rename.setToolTip(ui("仅本窗口可见。全部翻面后在目录中显示。", "Private to this window. Shown in the index after all cards are flipped."))
        layout.addWidget(self.rename)
        self.info = label("", "muted")
        layout.addWidget(self.info)

        self.header = QWidget()
        head = QVBoxLayout(self.header)
        head.setContentsMargins(0, 0, 0, 0)
        head.setSpacing(17)
        self.headline = line = QHBoxLayout()
        line.setSpacing(10)
        head.addLayout(line)
        self.badge = label("", wrap=False)
        self.badge.setFixedSize(62, 46)
        self.kind = label("", "heading", wrap=False)
        self.kind.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.kind.setMinimumWidth(0)
        self.position = button("", self._index, "quiet")
        self.position.setToolTip(ui("本批练习", "This batch"))
        self.position.setMinimumWidth(72)
        self.receipt = label("", "byline", wrap=False)
        self.receipt.hide()
        self.adopt = button(ui("设为本课问法", "Use for this course"), self._adopt, "lineAction")
        self.adopt.hide()
        self.method = button(ui(" 本课方法", " Course methods"), dialog.studio.rules_view, "quiet")
        self.proof = button(ui(" 依据", " Evidence"), self.toggle_proof, "quiet")
        self.proof.setToolTip(ui("查看来源、原文或原图", "Show source, original text or image"))
        line.addWidget(self.badge)
        line.addWidget(self.kind, 1)
        for w in (self.receipt, self.adopt, self.method, self.proof, self.position):
            line.addWidget(w)
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.bar.setAccessibleName(ui("当前卡片位置", "Current card"))
        self.bar.setProperty("af", "progress")
        head.addWidget(self.bar)
        self.note = label("", "muted")
        self.scratch = QPlainTextEdit()
        self.scratch.setAccessibleName(ui("这张卡的试答。仅本窗口可见，关窗清空。", "Your answer stays in this window until you close it."))
        self.scratch.setPlaceholderText(ui("临时试答，关窗清空", "Try an answer. Cleared on close."))
        self.scratch.setProperty("af", "response")
        self._folded = None
        self.scratch.setTabChangesFocus(True)
        self.scratch.setFixedHeight(77)
        self.scratch.hide()
        self.scratch.textChanged.connect(self._remember)

        self.footer = QWidget()
        box = QVBoxLayout(self.footer)
        box.setContentsMargins(0, 2, 0, 1)
        box.setSpacing(13)
        box.addWidget(frame("hairline"))
        self.mark = button(ui("标记修改", "Mark for edits"), self.mark_menu, "quiet")
        self.mark.setToolTip(ui("标记修改（R），不影响写入勾选。", "Mark for edits (R). Does not change selection for writing."))
        self.write = button(ui("写下答案", "Type answer"), self.toggle_scratch, "quiet")
        self.write.setToolTip(ui("写下试答，关窗清空。", "Type your answer. Cleared on close."))
        self.write.setAccessibleName(ui("写下试答", "Type answer"))
        self.variation = button(ui(" 换一道", " Try another"), self._another, "tint")
        self.variation.setToolTip(ui("只改一处，或换个情境。先试答，保留前再确认。", "Change a condition or context. Try it, then confirm before keeping it."))
        self.variation.hide()
        self.again = button(ui("回看题目", "Review prompt"), self.flip, "quiet")
        self.prev = tool("left", ui("上一张  ←", "Previous  ←"), lambda: self.step(-1))
        self.next = tool("right", ui("下一张  →", "Next  →"), lambda: self.step(1))
        self.advance = button(ui("显示答案", "Show answer"), self.advance_one, "ink")
        self.advance.setMinimumHeight(41)
        self.edit = button(ui("改题", "Edit"), lambda: dialog.set_mode("review"), "quiet")
        self.keys = row(self.mark, self.edit, self.write, self.variation, None, self.again,
                        self.prev, self.next, self.advance)
        self.secondary = row()
        box.addLayout(self.secondary)
        box.addLayout(self.keys)
        self.split = False
        self._width = 780
        self._stamp = None

        self.shortcuts = []
        for key, fn in (("Space", self.advance_one), ("R", self.mark_menu),
                        ("Left", lambda: self.step(-1)), ("Right", lambda: self.step(1))):
            shortcut = QShortcut(QKeySequence(key), dialog)
            shortcut.setAutoRepeat(False)
            shortcut.setEnabled(False)
            shortcut.activated.connect(fn)
            self.shortcuts.append(shortcut)
        dialog.finished.connect(self._stop)
        QApplication.instance().focusChanged.connect(self._focus)

    def _adopt(self):
        if self.adopt.isVisible() and self.adopt.isEnabled() and self.host._adopt_trial:
            from .remember import open_panel
            open_panel(self.host, edit=True)

    def _picked(self, entry):
        self.rail.hide()
        self.go(self.list.row(entry))

    def _index(self):
        at = self.position
        self.rail.resize(min(self.host.width()-32, 327),
                         min(472, self.host.height()-185, 170+len(self.host.progress.queue)*52))
        self.rail.move(at.mapToGlobal(at.rect().bottomRight()) - QPoint(self.rail.width(), 0))
        self.rail.open()
        self.list.setFocus()
        self.list.scrollToItem(self.list.currentItem())

    def _stop(self, *_):
        self.rail.close()
        self.responses.clear()
        self.scratch.blockSignals(True)
        self.scratch.clear()
        QApplication.instance().focusChanged.disconnect(self._focus)

    def cover(self):
        title = self.host.task.get("course_title") or ""
        self._course = title
        self._stamp = None
        self._art = False
        self.badge.hide()
        icon(self.proof, "trial", "muted", 17)
        icon(self.method, "methods", "muted", 17)
        icon(self.variation, "new", "accent", 18)
        icon(self.write, "edit", "muted", 17)
        icon(self.position, "down", "muted", 14)
        self.position.setLayoutDirection(Qt.LayoutDirection.RightToLeft)

    def arrange(self, width):
        d = self.host
        if not d.progress.current:
            return
        is_image = d.items[d.progress.current.note].get("png")
        inset = max(0 if width < 600 else 20 if width < 840 else 32,
                    (width - (1100 if is_image or self.reading else 800)) // 2)
        self._width = max(120, width - 2 * inset)
        short = d.height() < 650 or width < 570
        self.headline.setSpacing(5 if width < 570 else 12)
        self.header.layout().setSpacing(9 if short else 17)
        self.keys.setSpacing(2 if width < 660 else 9)
        split = self._width < 530 or (self._width < 620 and ui("标记", "Mark") == "Mark")
        if self.split != split:
            self.split = split
            for index, button in enumerate((self.mark, self.edit, self.write, self.variation)):
                (self.keys if split else self.secondary).removeWidget(button)
                (self.secondary if split else self.keys).insertWidget(index, button)
        self.footer.layout().setSpacing(6 if split or short else 11)
        d.column.setContentsMargins(inset, 6 if short else 28, inset, 1 if short else 22)
        d.column.setSpacing(8 if short else 12)

    def _headline(self, revisit):
        reserved = sum(w.sizeHint().width() + self.headline.spacing() for w in
                       (self.position, self.proof, self.method, self.receipt, self.adopt) if not w.isHidden())
        allowance = max(40, self._width - 14 - reserved - (75 if self.badge.isVisibleTo(self.header) else 0))
        name = "  ·  ".join(x for x in (self._course, ui("需重看", "Revisit") if revisit else "") if x)
        self.kind.setText(self.kind.fontMetrics().elidedText(name, Qt.TextElideMode.ElideRight, allowance))
        self.kind.setToolTip(name if self.kind.text() != name else "")

    def _focus(self, *_args):
        if getattr(self.host, "_closed", True):
            return
        widget = QApplication.focusWidget()
        enabled = (self.host.mode == "trial" and self.host.resume_exercise.isHidden() and self.host._ready and not self.host._busy
                   and not self.host._conflicts and not self.reading and self.host.progress.current
                   and not QApplication.activePopupWidget() and not QApplication.activeModalWidget())
        # Includes input method composition, child viewports and combo editors.
        while widget is not None and widget is not self.host:
            if isinstance(widget, (QPlainTextEdit, QTextEdit, QLineEdit, QComboBox, QSpinBox, QMenu)):
                enabled = False
                break
            widget = widget.parentWidget()
        for index, shortcut in enumerate(self.shortcuts):
            native_button = index == 0 and isinstance(QApplication.focusWidget(), QPushButton)
            shortcut.setEnabled(bool(enabled and not native_button))

    def reset(self, progress):
        self.reading = False
        self.cover()
        self.aliases = {k: v for k, v in self.aliases.items() if k in progress.visited}
        self.responses = {k: v for k, v in self.responses.items() if k in progress.all and k not in progress.changed}
        self.list.blockSignals(True)
        self.list.clear()
        for _ in progress.queue:
            self.list.addItem(QListWidgetItem())
        self.list.blockSignals(False)
        self._restore()

    def _remember(self):
        face = self.host.progress.current
        if face:
            self.responses[face.key] = self.scratch.toPlainText()

    def _restore(self):
        face = self.host.progress.current
        self.scratch.blockSignals(True)
        response = self.responses.get(face.key, "") if face else ""
        self.scratch.setPlainText(response)
        self.scratch.blockSignals(False)
        self._folded = None
        self.scratch.setVisible(bool(response) and self.host.mode == "trial")

    def toggle_scratch(self):
        visible = self.scratch.isHidden()
        self._folded = not visible
        self.scratch.setVisible(visible)
        if visible:
            self.scratch.setFocus()
        self.sync()

    def sync(self):
        d = self.host
        p = d.progress
        active = bool(d.mode == "trial" and p.current and d.draft and not d._conflicts)
        for widget in (self.header, self.footer):
            widget.setVisible(active)
        if not active and self.rail.isVisible():
            self.rail.close()
        if not active:
            d.my_answer.hide()
            self.scratch.hide()
            self.note.hide()
            self._focus()
            return
        face = p.current
        narrow = self._width < 710
        tiny = self._width < 460
        item = d.items[face.note]
        n = len(p.queue)
        self.bar.setVisible(n > 1)
        self.position.setVisible(n > 1)
        self.total.setText(ui(f"{n} 张  ", f"{n} cards  "))
        self.prev.setVisible(n > 1 and self._width > 512 and p.index > 0)
        self.next.setVisible(n > 1 and self._width > 512 and not p.back and p.index < n - 1)
        self.position.setText(f"{p.index + 1:02d} / {n:02d}  ")
        self.position.setAccessibleName(ui(f"第 {p.index+1} 张，共 {n} 张，打开试学目录", f"Card {p.index + 1} of {n}. Open index"))
        self.list.blockSignals(True)
        marked = 0
        for index, f in enumerate(p.queue):
            # No names, goals, excerpts, captions or adjacent questions on either side.
            flag = p.issue(f)
            marked += bool(flag)
            state = (ui("待修改", "Marked") if flag else ui("需重看", "Revisit") if f.key in p.revisit
                     else ui("已翻面", "Seen") if f.key in p.visited else "")
            name = navigation_name(p, f, d.items[f.note], d.task["method"], self.aliases if p.back else {})
            entry = self.list.item(index)
            entry.setText(f"{index+1:02d}　 {name}　 {state}")
            entry.setData(Qt.ItemDataRole.AccessibleTextRole, ui(f"第 {index+1} 张，{name}，{state or '尚未翻面'}",
                            f"Card {index+1}, {name}, {state or 'Unseen'}"))
        self.list.setCurrentRow(p.index)
        self.list.blockSignals(False)
        self.bar.setRange(0, n)
        self.bar.setValue(p.index+1)
        self.count.setText(ui(f"已翻面 {len(p.visited)} / {n} 张", f"Seen {len(p.visited)} / {n}"))
        self.info.setText(ui(f"{marked} 张标记修改　·　{len(p.revisit)} 张需重看", f"{marked} marked · {len(p.revisit)} to revisit"))
        self.info.setVisible(bool(marked or p.revisit))
        ready = d._ready and not d._busy
        self.rename.setVisible(p.back)
        self.rename.setEnabled(ready)
        self.rename.setText(ui("修改这张的代号", "Rename card") if face.key in self.aliases else ui("给这张取代号", "Name this card"))
        self.prev.setEnabled(ready and p.index > 0)
        self.next.setEnabled(ready and p.index < n - 1)
        self.advance.setEnabled(ready)
        self.edit.setEnabled(bool(ready and not d._incoming and not d._changes()))
        self.edit.setVisible(not self.reading)
        self.mark.setEnabled(ready and not d._incoming)
        self.write.setEnabled(ready)
        # The generated back has an accessible disclosure for the question.
        self.again.setVisible(p.back and not self.reading and self._width > 710 and
                              not any("afs-recall" in f.get("answer", "") for f in item.get("faces", ())))
        self.variation.setVisible(bool(p.back and not self.reading and d.owner))
        self.variation.setEnabled(bool(ready and not d._incoming and not d._changes()
                                       and not d.task.get("scope_closed")))
        self.proof.setVisible(bool(p.back and (item.get("evidence") or item.get("png") or item.get("quote"))))
        refs = item.get("evidence") or []
        first = refs[0].get("locator", "") if refs else ""
        target = (" " + first if first and self._width >= 720 and len(first) <= 12
                  else ui(" 原图", " Image") if item.get("png") else ui(" 依据", " Evidence"))
        self.proof.setAccessibleName(ui("返回题目", "Back to prompt") if self.reading else ui("查看依据 ", "Evidence ") + first)
        self.proof.setText(ui(" 返回", " Back") if self.reading else target)
        # Use the draft receipt only. Free-form titles, tooltips and
        # accessible names can all give away the answer on the front.
        origin = d.task.get("origin_rules", {}) if d.owner and not d.task.get("scope_closed") else {}
        saved = origin.get("active", [])
        lesson = getattr(d.owner, "local_practice", None)
        receipt = ""
        if saved and not p.back:
            if len(saved) == 1 and lesson:
                receipt = lesson.prompt_label(d.task, saved[0])
            if not receipt:
                scopes = {r.get("scope") for r in saved}
                receipt = (ui("已用本课问法", "Course instructions used") if scopes == {"course"} else
                           ui("仅此题", "This question only") if scopes == {"once"} else
                           ui("已用个人问法", "Personal instructions used"))
        self.receipt.setVisible(bool(receipt))
        self.receipt.setText(receipt if n == 1 else self.receipt.fontMetrics().elidedText(
            receipt, Qt.TextElideMode.ElideRight, max(88, self._width - 168)))
        self.receipt.setAccessibleName(receipt)
        rules = saved if p.back else []
        offer = bool(p.back and not self.reading and getattr(d, "_adopt_trial", False)
                     and not getattr(d, "_trial_adopted", False) and not d.task.get("scope_closed"))
        self.adopt.setVisible(offer)
        self.adopt.setEnabled(bool(ready and not d._incoming and not d._changes()))
        self.method.setVisible(bool(rules and not offer))
        if rules:
            from .remember import _caption
            scopes = {r["scope"] for r in rules}
            scope = {"once": ui("本次", "Once"), "course": ui("本课", "Course"),
                     "global": ui("通用", "General")}.get(rules[0]["scope"]) if len(scopes) == 1 else ""
            summary = " / ".join(_caption(r) for r in rules)
            name = rules[0]["name"] if len(rules) == 1 else ui(f"{len(rules)} 条", f"{len(rules)} rules")
            brief = " · ".join(t for t in (scope, name) if t)
            if self._width < 425:
                brief = (scope or ui("方法", "Rules")) if self._width >= 358 else ""
            clipped = self.method.fontMetrics().elidedText(brief, Qt.TextElideMode.ElideRight, min(174, max(68, self._width - 332)))
            self.method.setText((" " + clipped.replace("&", "&&")) if clipped else "")
            self.method.setAccessibleName(ui("起草时读取的方法 ", "Draft instructions ") + summary)
            self.method.setToolTip(summary)
        else:
            self.method.setText("")
            self.method.setToolTip("")
            self.method.setAccessibleName("")
        self.method.setEnabled(bool(ready and not d._incoming))
        self.badge.setVisible(self._art and not p.back and self._width > 448 and d.height() > 550)
        self._headline(face.key in p.revisit and not p.back)
        self.header.setVisible(bool(self.kind.text() or receipt or n > 1 or offer or rules or not self.proof.isHidden()))
        siblings = len(item["faces"])
        more = (ui(f"{face.display_label}　·　修改这条笔记会影响 {siblings} 张卡",
            f"{face.display_label} · Editing this note affects {siblings} cards") if siblings > 1 else "")
        self.note.setVisible(bool(more))
        self.note.setText(more)
        flag = p.issue(face)
        self.mark.setAccessibleName(ui("已标记，修改标记", "Marked. Edit mark") if flag else ui("标记修改", "Mark for edits"))
        self.mark.setText(ui(" 已标记", " Marked") if flag else ui(" 标记", " Mark"))
        self.mark.setProperty("af", "ghost" if flag else "quiet")
        icon(self.mark, "mark", "accent" if flag else "muted", 18)
        # Reserve writing space for short questions without taking keyboard
        # focus. On a small graph let the learner open it when needed.
        show = bool(self.responses.get(face.key)) or (
            not p.back and d.height() >= 575 and not (item.get("png") and (self._width < 690 or d.height() < 680)))
        if self._folded is not None:
            show = not self._folded and (not p.back or bool(self.responses.get(face.key)))
        self.scratch.setVisible(not self.reading and show)
        d.my_answer.setVisible(bool(p.back and show and not self.reading and d.height() > 520))
        if self.scratch.isHidden():
            d.tabs.setMaximumHeight(16777215)
        d._size_changed()
        small = d.height() < 655 or narrow
        self.scratch.setFixedHeight((86 if small else 96) if p.back and show and d.height() >= 555
                                    else 65 if small else 92)
        self.write.setText((ui(" 我的回答", " My answer") if p.back else ui(" 试答", " Answer"))
                           if self.scratch.isHidden() else ui(" 收起", " Hide"))
        self.write.setCheckable(True)
        self.write.setChecked(not self.scratch.isHidden())
        just_revealed = p.back and not self.scratch.isReadOnly()
        self.scratch.setReadOnly(p.back)
        if just_revealed and show:
            # An editor leaves the caret at the end. Comparisons start at
            # the first line, including after Qt lays out wrapped text.
            field = self.scratch
            def first_line():
                if not sip.isdeleted(field) and field.isReadOnly():
                    field.verticalScrollBar().setValue(0)
            QTimer.singleShot(0, first_line)
        self.write.setAccessibleName((ui("展开我的回答", "Show my answer") if p.back else ui("写下试答", "Type answer"))
                                     if self.scratch.isHidden() else ui("收起试答", "Hide answer box"))
        self.write.setVisible(not self.reading and (p.back and bool(self.responses.get(face.key)) or
                             not p.back and (not show or narrow or d.height() < 650 or bool(item.get("png")))))
        last = p.index + 1 == n
        action = ui("显示答案", "Show answer") if not p.back else (ui("整理标记", "Review marks") if marked else ui("查看清单", "Review list")) if last else ui("下一张", "Next")
        self.advance.setText(ui("返回卡面", "Back to card") if self.reading and d.web.width() <= 690 else
                             action)
        if not p.back and not self.scratch.isHidden():
            QWidget.setTabOrder(self.scratch, self.advance)
        self._focus()

    def _another(self):
        d = self.host
        p = d.progress
        if (not self.variation.isEnabled() or d.mode != "trial" or not p.current or
                not p.back or d._busy or d._incoming or d._changes() or d._closed):
            return
        from .variation import start_variation
        d._checkpoint()
        start_variation(d.owner, d, d.task, d.items[p.current.note])

    def _rename(self):
        p = self.host.progress
        if not p.back or not p.current:
            return
        key = p.current.key
        window = QDialog(self.host)
        window.setWindowTitle(ui("回访代号", "Card nickname"))
        layout = QVBoxLayout(window)
        layout.addWidget(label(ui("全部翻面后在列表显示，仅本窗口可见。清空可移除。", "Visible only here after all cards are flipped. Clear to remove.")))
        entry = QLineEdit(self.aliases.get(key, ""))
        entry.setMaxLength(6)
        entry.setPlaceholderText(ui("最多 6 字，请避开答案", "Up to 6 characters. Avoid the answer."))
        entry.setAccessibleName(ui("回访代号", "Card nickname"))
        layout.addWidget(entry)
        layout.addLayout(row(None, button(ui("取消", "Cancel"), window.reject), button(ui("确定", "OK"), window.accept, "ink")))
        if window.exec() and self.host.progress is p and p.current.key == key:
            self.aliases[key] = entry.text().strip()
            if not self.aliases[key]:
                del self.aliases[key]
            self.sync()

    def go(self, index):
        p = self.host.progress
        if not 0 <= index < len(p.queue) or index == p.index:
            return
        p.move(index)
        self.reading = False
        self._restore()
        self.host.picker.setCurrentIndex(p.current.note)
        self._display()

    def step(self, offset):
        self.go(self.host.progress.index + offset)

    def flip(self):
        if not self.host._ready or self.host.mode != "trial":
            return
        if self.scratch.hasFocus():
            self.advance.setFocus()
        self.host.progress.flip()
        if self.responses.get(self.host.progress.current.key):
            self._folded = False
        self.reading = False
        self._display()

    def advance_one(self):
        if not self.advance.isEnabled() or not self.host._ready or self.host._busy:
            return
        p = self.host.progress
        if self.reading and self.host.web.width() <= 690:
            self.toggle_proof()
        elif not p.back:
            self.flip()
        elif p.index + 1 < len(p.queue):
            self.step(1)
        else:
            self.host.set_mode("edit" if p.issues else "keep")

    def toggle_proof(self):
        if self.host.progress.back:
            self.reading = not self.reading
            self._display()
            if self.reading:
                self._locate_excerpt()

    def _locate_excerpt(self):
        # This is initiated by a desktop action, never by HTML from a card.
        d = self.host
        face = d.progress.current
        task = d.task
        epoch = d._epoch
        item = d.items[face.note]
        if not d.owner or not task.get("project") or not any(
                ref.get("kind") != "image" for ref in item.get("evidence", ())):
            return
        from ..agent.project_drafts import local_excerpts

        def show(rows):
            if (d._closed or d._epoch != epoch or d._incoming or not self.reading or d.mode != "trial"
                    or d.progress.current != face or not d.progress.back):
                return
            d.web.eval("""(() => {
                const panel = document.querySelector('#batch-%d.evidence .current .proof[open]');
                if (!panel) return;
                const entries = panel.querySelectorAll(':scope > p');
                for (const ref of %s) {
                    const entry = entries[ref.index];
                    if (!entry) continue;
                    entry.querySelector('.af-context')?.remove();
                    const excerpt = document.createElement('span');
                    excerpt.className = 'af-context';
                    if (ref.unavailable) {
                        excerpt.textContent = %s;
                    } else {
                        const source = document.createElement('mark');
                        source.textContent = ref.quote;
                        excerpt.append(ref.before, source, ref.after);
                        entry.querySelector('.af-quote')?.setAttribute('hidden', '');
                    }
                    entry.appendChild(excerpt);
                }
            })()""" % (epoch, json.dumps(rows, ensure_ascii=True),
                         json.dumps(ui("原文无法定位，仅显示已存摘录。", "Source unavailable. Showing saved excerpt only."))))

        d.owner.run(lambda service: local_excerpts(service, task["id"], task["version"], item["id"]),
                    show, lambda _: show([dict(index=i, unavailable=True) for i, r in
                                          enumerate(item["evidence"]) if r["kind"] != "image"]))

    def _display(self):
        self.arrange(self.host.detail.width())
        self.sync()
        self.host._reveal()
        self.host._autosave.start()

    def mark_menu(self):
        if not self.mark.isEnabled() or self.host.mode != "trial":
            return
        # Never hand off on a keyboard shortcut. R opens a local choice only.
        p = self.host.progress
        menu = QMenu(self.mark)
        menu.setTitle(ui("这张题需要改什么？", "What should change?"))
        self.menu = menu
        for reason, guide in zip(REASONS, _mark_labels()):
            action = menu.addAction(guide)
            action.triggered.connect(lambda _, r=reason: self.choose(r))
        if p.issue(p.current):
            menu.addSeparator()
            menu.addAction(ui("撤销这张的标记", "Unmark this card")).triggered.connect(lambda: self.choose(None))
        menu.aboutToHide.connect(menu.deleteLater)
        menu.popup(self.mark.mapToGlobal(self.mark.rect().topLeft()))

    def choose(self, reason, detail=""):
        p = self.host.progress
        if reason == "自定义意见" and not detail:
            key = p.current.key
            window = QDialog(self.host)
            window.setWindowTitle(ui("标记想改的地方", "Mark for edits"))
            window.resize(435, 140)
            layout = QVBoxLayout(window)
            layout.addWidget(label(ui("意见会留在草稿里。选中并交给 Agent 后才会共享。",
                "Feedback stays in the draft until you select and share it with your assistant.")))
            entry = QLineEdit((p.issue(p.current) or {}).get("detail", ""))
            entry.setMaxLength(160)
            entry.setPlaceholderText(ui("例如，我把两个下标写反了也能算对", "For example, I got the right answer even with reversed indices"))
            entry.setAccessibleName(ui("修改意见", "Feedback"))
            layout.addWidget(entry)
            submit = button(ui("记下意见", "Save feedback"), window.accept, "ink")
            submit.setEnabled(bool(entry.text().strip()))
            entry.textChanged.connect(lambda v: submit.setEnabled(bool(v.strip())))
            layout.addLayout(row(None, button(ui("取消", "Cancel"), window.reject), submit))
            if not window.exec() or p is not self.host.progress or p.current.key != key:
                return
            detail = entry.text().strip()
        p.flag(reason, detail)
        self.host.panel.marked(p.current.ident, p.current.ident in p.issues)
        self.host._autosave.start()
        self.host._sync()
