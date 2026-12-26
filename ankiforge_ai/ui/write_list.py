"""The same checklist as BatchPanel, shown full-width with actual per-template counts."""
from __future__ import annotations

from .ui_locale import scope_label, ui
import re

from aqt.qt import (
    QFrame, QHBoxLayout, QPainter, QPen, QSize, QSizePolicy, Qt, QVBoxLayout, QWidget,
)
from PyQt6.QtCore import QEvent, QPointF, QRect, QRectF
from PyQt6.QtGui import QColor, QFontMetrics, QTextLayout, QTextOption
from PyQt6.QtWidgets import QStyle, QStyledItemDelegate

from .batch_logic import concise_title, omission, separate_check
from .learning_theme import colors, dark_mode
from .learning_widgets import button, label
from .review_content import item_title, receipt_status, structure_change
from .review_summary import question
from .studio import font


def describe(item):
    """One scope per note. Preview cards on an old note are retained, not created."""
    if not item["selected"]:
        return omission(item)
    if item.get("duplicate"):
        return "重复跳过"
    if item.get("conflict") or structure_change(item):
        return "冲突" if item.get("conflict") else "结构变化"
    return "原位更新" if item.get("edit_target") else "新增"


def totals(items):
    result = dict(new=0, cards=0, updates=0, covered=0, excluded=0, pending=0, repeats=0, blocked=0)
    keys = {"新增": "new", "原位更新": "updates", "已排除": "excluded", "已覆盖": "covered",
            "重复跳过": "repeats", "待确认": "pending"}
    for item in items:
        key = keys.get(describe(item), "blocked")
        result[key] += 1
        if key == "new":
            result["cards"] += item.get("preview_cards", 0)
    return result


def receipt(items):
    counts = dict(new=0, cards=0, updates=0, covered=0, excluded=0, pending=0, repeats=0, blocked=0)
    for item in items:
        status = item.get("status")
        if status == "created":
            counts["new"] += 1
            counts["cards"] += len(item.get("card_ids", []))
        elif status == "updated":
            counts["updates"] += 1
        elif status == "skipped":
            key = {"已覆盖": "covered", "待确认": "pending", "重复跳过": "repeats"}.get(omission(item), "excluded")
            counts[key] += 1
        else:
            counts["blocked"] += 1
    return counts


def _caption(painter, rect, face, tone, message, *, keep_tail=False):
    painter.setPen(QColor(tone))
    painter.setFont(face)
    metrics = QFontMetrics(face)
    width = max(0, rect.width())
    line = metrics.elidedText(message, Qt.TextElideMode.ElideRight, width)
    if keep_tail and line != message:
        # Prefer a break between complete clauses to slicing through an
        # equation. If the final clause won't fit, show both ends.
        last = re.search(r"[。；]\s*([^。；]+[。？?]?)$", message)
        tail = last[1] if last else ""
        line = metrics.elidedText(message, Qt.TextElideMode.ElideMiddle, width)
        if tail and metrics.horizontalAdvance(tail) <= width:
            line = tail
            for stop in re.finditer(r"[,，、。；]", message[:last.start()]):
                candidate = message[:stop.start()] + " … " + tail
                if metrics.horizontalAdvance(candidate) > width:
                    break
                line = candidate
    painter.drawText(rect, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, line)


class Summary(QWidget):
    """Plain language scope visible before approving, independent of filters."""
    def __init__(self, parent):
        super().__init__(parent)
        block = QVBoxLayout(self)
        block.setContentsMargins(0, 0, 0, 0)
        self.deck = label("", "byline")
        self.deck.setMinimumWidth(0)
        self.version = label("", "muted", wrap=False)
        self.version.hide()
        self.impact = label("", "section")
        block.addWidget(self.deck)
        block.addWidget(self.impact)
        self.context = label("", "noteLine")
        block.addWidget(self.context)
        self.hide()

    def update_for(self, d, width):
        task = d.task
        tiny = width < 520
        self.layout().setSpacing(8 if tiny or d.height() < 650 else 13)
        values = totals(d.items) if d.draft else receipt(d.items)
        skipped = values["excluded"] + values["covered"] + values["repeats"] + values["pending"]
        total = len(d.items)
        n = total - skipped
        self.version.setText(ui(f'已选 {n} / {total}', f"{n} / {total} selected"))
        self.version.setAccessibleName(ui(f'草稿第 {task["version"]} 版，已选 {n} / {total}', f"Draft v{task['version']}, {n} / {total} selected"))
        self.version.setToolTip(ui(f'草稿第 {task["version"]} 版', f"Draft v{task['version']}"))
        if not d.draft:
            self.version.setText(ui("写入回执", "Receipt"))
            self.version.setAccessibleName(ui("写入回执", "Receipt"))
            if any((i.get("current") or {}).get("state") in ("removed", "replaced") for i in d.items):
                self.version.setText(ui("历史回执", "Past receipt"))
                self.version.setAccessibleName(self.version.text())
        # Distinguish historical receipts from the current collection.
        historical = not d.draft and any((i.get("current") or {}).get("state") in
                                        ("removed", "replaced") for i in d.items)
        caption = ui("历史牌组", "Previous deck") if historical else ui("牌组", "Deck")
        self.deck.setText(caption + "　" + task["deck"])
        self.deck.setAccessibleName(self.deck.text())
        self.deck.setToolTip(" · ".join([task["model"], self.version.accessibleName()]))
        new, cards, updates = (values[k] for k in ("new", "cards", "updates"))
        outcome = []
        if new:
            outcome.append(ui(f"新增 {new} 条笔记（{cards} 张新卡）",
                              f"{new} new note" + ("s" if new != 1 else "") +
                              f" ({cards} new card" + ("s" if cards != 1 else "") + ")"))
        if updates:
            outcome.append(ui(f"更新 {updates} 条", f"{updates} updated"))
        summary = " · ".join(outcome)
        if not d.draft and summary:
            prefix = ui("当时", "Previously · ") if historical else ui("已", "Saved · ")
            summary = prefix + summary
        self.impact.setText(summary)
        self.impact.setVisible(bool(summary))
        parts = []
        individual = [i for i in d.items if separate_check(i)] if d.draft else []
        separately_skipped = sum(describe(i) == "已排除" for i in individual)
        for key, title in (("covered", ui("已覆盖", "Covered")), ("excluded", ui("排除", "Excluded")), ("repeats", ui("重复", "Duplicates")),
                           ("pending", ui("待确认", "Pending")), ("blocked", ui("受阻", "Blocked"))):
            if key == "blocked" and not d.draft:
                continue
            amount = values[key] - (separately_skipped if key == "excluded" else 0)
            if amount:
                parts.append(ui(f"{title} {amount} 条", f"{title} {amount}"))
        context = []
        if individual:
            checked = sum(bool(i["selected"]) for i in individual)
            if checked != len(individual):
                context = [ui(f"单独核对 {len(individual)} 条，已勾选 {checked} 条",
                              f"Individual checks · {checked} of {len(individual)} selected")]
        if any(i.get("pending_selection") and not i["selected"] and not i.get("variation_explanation")
               for i in d.items):
            context = [ui("升级后请重新勾选", "Reselect after upgrade") if d.draft else ui("未重新确认的条目已跳过", "Skipped entries awaiting reconfirmation")]
        if not d.draft:
            for key, title in (("failed", ui("失败", "Failed")), ("not_attempted", ui("未尝试", "Not attempted")),
                               ("uncertain", ui("待核对", "Verify")), ("pending", ui("未写入", "Pending"))):
                number = sum(receipt_status(i) == key for i in d.items)
                if number:
                    parts.append(f"{title} {number}")
            saved = [i for i in d.items if i.get("status") in ("created", "updated")]
            current = sum((i.get("current") or {}).get("state") == "unchanged" for i in saved)
            context = [] if current == len(saved) and saved else (
                [ui(f"当前一致 {current} / {len(saved)} 条", f"Verified · {current} / {len(saved)}")] if saved else
                [ui("没有已确认写入的笔记", "No confirmed changes")])
            if saved and all((i.get("current") or {}).get("state") in ("removed", "replaced") for i in saved):
                context = [ui("原笔记已撤销、删除或替换", "Originals undone, deleted or replaced")]
        if d.draft and getattr(d.owner, "temporary_profile", False):
            context.insert(0, ui("临时练习退出时会清除本次写入的卡片。", "Quitting this practice clears all cards written here."))
        self.context.setText("   ·   ".join(context + parts))
        self.context.setVisible(bool(context or parts))
        self.values = values


class NoteRows(QStyledItemDelegate):
    """Customized hit zone uses the very same Qt.CheckStateRole as keyboard edits."""
    def __init__(self, panel, dialog):
        super().__init__(panel.list)
        self.panel, self.dialog = panel, dialog

    def single(self, item):
        """Use the available row for the actual Q/A. More complex notes retain their real inspector."""
        if (not item or not self.dialog.draft or self.panel.mode != "keep" or
                len(self.panel.rows) != 1 or item.get("duplicate") or item.get("edit_target")
                or item.get("pending_selection") or item.get("variation_explanation")
                or self.panel.groups.get("blocked") or separate_check(item)
                or self.dialog.task.get("kind") != "basic" or not item.get("back")
                or item.get("png") or item.get("preview_cards") != 1):
            return ()
        def plain(value):
            return "\n".join(concise_title(line) for line in value.splitlines()).strip()
        front, back = plain(item["front"]), plain(item["back"])
        if not front or ui("〔公式〕", "[formula]") in (front+back):
            return ()
        rows = [(front, "text", 18, len(front)<38),
                (back, "good", 19 if len(back)<48 else 17, len(back)<48)]
        reason = self.panel.groups.get("selected",{}).get(0)
        if item.get("extra") and not self.dialog.task.get("template_warnings"):
            rows.append((plain(item["extra"]), "muted", 16, False))
        if reason:
            rows.append((reason, "accent", 15, False))
        return rows

    def _single_layout(self, row, width, *, painter=None, palette=None):
        y = 14
        for text, role, px, heavy in row:
            layout = QTextLayout(text.replace("\n","\u2028"), font(px, bold=heavy))
            opts = QTextOption()
            opts.setWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
            layout.setTextOption(opts)
            layout.beginLayout()
            while True:
                line = layout.createLine()
                if not line.isValid():
                    break
                line.setLineWidth(max(55, width))
                line.setPosition(QPointF(0,y))
                y += line.height() + 3
            layout.endLayout()
            if painter:
                painter.setPen(QColor(palette[role]))
                layout.draw(painter, QPointF(0,0))
            y += 11
        return int(y + 4)

    def sizeHint(self, option, index):
        single = self.single(self._row(index))
        if single:
            width = self.panel.list.viewport().width()
            return QSize(95, self._single_layout(single, width-70))
        return QSize(95, 65 if self.panel.width() < 540 or self.dialog.height() < 670 else 74)

    def _row(self, index):
        n = index.row()
        if n < 0 or n >= len(self.panel.rows):
            return None
        return self.panel.rows[n]

    def paint(self, painter, option, index):
        item = self._row(index)
        if not item:
            return
        painter.save()
        try:
            self._draw(painter, option, index, item)
        finally:
            painter.restore()

    def _draw(self, p, option, index, item):
        palette = colors(dark_mode())
        state = QStyle.StateFlag
        r = option.rect
        selected = bool(option.state & state.State_Selected)
        focus = selected and self.panel.list.hasFocus()
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if focus or option.state & state.State_MouseOver:
            p.fillRect(r, QColor(palette["side"]))
        p.setPen(QPen(QColor(palette["border"])))
        p.drawLine(r.bottomLeft(), r.bottomRight())
        single = self.single(item)
        y = r.top()+27 if single else r.center().y()
        x = r.left()+5
        written = not self.dialog.draft
        if focus:
            p.setPen(QPen(QColor(palette["accent"]), 2))
            p.drawLine(r.left(), y-19, r.left(), y+19)
        box = QRectF(x, y-10, 20, 20)
        checkable = bool(index.flags() & Qt.ItemFlag.ItemIsUserCheckable)
        checked = checkable and index.data(Qt.ItemDataRole.CheckStateRole) == Qt.CheckState.Checked.value
        enabled = checkable and self.panel.list.isEnabled()
        fill = palette["ink" if checked else "bg"] if enabled else palette["bar"]
        border = palette["ink"] if enabled and checked else palette["muted" if enabled else "border"]
        if written:
            saved = (item.get("status") in ("created", "updated")
                     and item.get("current", {}).get("state") == "unchanged")
            checked = saved
            fill = palette["good-bg"] if saved else palette["bar"]
            border = fill
        p.setPen(QPen(QColor(border), 1.35))
        p.setBrush(QColor(fill))
        p.drawRoundedRect(box, 5, 5)
        if checked:
            p.setPen(QPen(QColor(palette["good" if written else "ink-text" if enabled else "muted"]), 1.7))
            p.drawLine(QPointF(x+5, y), QPointF(x+9, y+4))
            p.drawLine(QPointF(x+9, y+4), QPointF(x+16, y-4))
        elif not checkable:
            p.setPen(QPen(QColor(palette["dim"]), 1.5))
            p.drawLine(x+5, y, x+15, y)
        narrow = r.width() < 540
        start = x + (30 if narrow else 40)
        n = index.row()
        title = question(item, item.get("faces") or [])
        title = concise_title(title.split("\n", 1)[0]) or ui(f"第 {n+1} 题", f"Question {n + 1}")
        maxw = r.right() - start - 25
        if self.dialog.draft and separate_check(item) and item.get("diff"):
            action = ui("查看差异", "Show changes")
            style = font(14, bold=True)
            length = QFontMetrics(style).horizontalAdvance(action) + 3
            _caption(p, QRect(start+maxw-length, y-13, length, 26), style, palette["ink"], action)
            maxw -= length + 12
        color = palette["text" if checked else "muted"]
        # Shared conditions often precede the question. Keep the ending
        # visible so near-identical prompts can still be told apart.
        if single:
            p.save()
            p.setClipRect(r)
            p.translate(start, r.top())
            self._single_layout(single, maxw, painter=p, palette=palette)
            p.restore()
        else:
            _caption(p, QRect(start, y-24, maxw, 25), font(16 if narrow else 17, bold=checked and len(title)<24),
                     color, title, keep_tail=True)
            text, tone = self.describe(item, n)
            _caption(p, QRect(start, y+2, maxw, 21), font(14 if narrow else 15), palette[tone], text)
        x = r.right()-12
        p.setPen(QPen(QColor(palette["muted"]), 1.45))
        p.drawLine(x-3, y-5, x+2, y)
        p.drawLine(x+2, y, x-3, y+5)

    def describe(self, item, n):
        if not self.dialog.draft:
            title = item_title(item, False)
            if receipt_status(item) in ("failed", "uncertain"):
                return title, "danger"
            tone = "accent" if item.get("current", {}).get("state", "unchanged") != "unchanged" else "muted"
            return title, tone
        identity = describe(item)
        caption = scope_label(identity)
        if identity in ("冲突", "结构变化"):
            return ui(f"第 {n+1} 条 · {identity}，写入已暂停", f"Note {n + 1} · {caption}. Write paused."), "danger"
        if item.get("duplicate") and identity not in ("已覆盖", "待确认"):
            return ui("题面重复，跳过", "Duplicate prompt, skipped"), "muted"
        if identity == "待确认" and item.get("pending_selection") and not item.get("match"):
            if item.get("variation_explanation"):
                return ui("临时练习 · 勾选后再确认", "Practice · select and confirm"), "muted"
            return ui("旧稿待确认", "Previous draft · confirm"), "muted"
        if identity == "已排除" and item.get("_requires_selection") == "duplicate":
            return ui("重复已解除 · 核对后可重新勾选", "Duplicate resolved · check before reselecting"), "accent"
        if identity == "已排除" and separate_check(item):
            if separate_check(item) == "renamed":
                return ui("重名已解除 · 核对后单独勾选", "Name free again · select individually"), "accent"
            return ui("旧题曾有变化 · 核对后单独勾选", "Original changed · select individually"), "accent"
        parts = [caption]
        if item.get("variation_explanation"):
            parts.append(ui("来自换一道", "From practice"))
        if item["selected"]:
            count = item.get("preview_cards", 0)
            if item.get("edit_target"):
                parts.append(ui(f"保留 {count} 张卡和学习记录", f"Keeps {count} cards and study history"))
            elif count != 1:
                parts.append(ui(f"{count} 张卡", f"{count} cards"))
            if n in self.panel.groups.get("selected", {}):
                parts.append(ui("待核对", "Check"))
                return "  ·  ".join(parts), "accent"
            progress = self.dialog.progress
            keys = {face.key for face in progress.queue if face.note == n}
            if keys & progress.revisit:
                parts.append(ui("修改后待重看", "Review after edits"))
            elif keys and (len(self.dialog.items) != 1 or not keys.issubset(progress.visited)):
                seen = len(keys & progress.visited)
                parts.append((ui("已试学", "Tried") if seen == len(keys) else ui(f"已试 {seen} / {len(keys)}", f"Tried {seen} / {len(keys)}")) if seen else ui("未试学", "Untried"))
        elif identity == "待确认":
            parts.append(ui("暂不写入", "Skip for now"))
        return "  ·  ".join(parts), "muted"

    def editorEvent(self, event, model, option, index):
        if self.panel.mode != "keep" and not self.dialog.receipt:
            return super().editorEvent(event, model, option, index)
        kind = event.type()
        if kind == QEvent.Type.MouseButtonRelease and event.button() == Qt.MouseButton.LeftButton:
            tick = event.position().x() - option.rect.left() < 39
            if tick and index.flags() & Qt.ItemFlag.ItemIsUserCheckable:
                return self._toggle(index)
            self._inspect(index)
            return True
        if kind == QEvent.Type.KeyPress:
            if event.key() in (Qt.Key.Key_Enter, Qt.Key.Key_Return):
                self._inspect(index)
                return True
            if event.key() in (Qt.Key.Key_Space, Qt.Key.Key_Select):
                return self._toggle(index)
        return False

    def eventFilter(self, watched, event):
        # QListWidget consumes Return itself on Windows. Intercept it here,
        # before a dialog default action or a delegate can handle it again.
        if (event.type() == QEvent.Type.KeyPress and watched is self.panel.list
                and (self.dialog.mode == "keep" or self.dialog.receipt)
                and event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter)):
            index = watched.currentIndex()
            if index.isValid() and not watched.isRowHidden(index.row()) and not event.isAutoRepeat():
                self._inspect(index)
            return True
        return False

    def _inspect(self, index):
        d = self.dialog
        if not d._busy and (d.mode == "keep" or d.receipt) and self.panel.list.isEnabled():
            d.picker.setCurrentIndex(index.row())
            d.toggle.setChecked(False)
            d._arrange()
            (d.to_keep if d.to_keep.isVisible() else d.toggle).setFocus()

    def _toggle(self, index):
        if index.flags() & Qt.ItemFlag.ItemIsUserCheckable and self.panel.list.isEnabled():
            entry = self.panel.list.item(index.row())
            checked = Qt.CheckState.Checked
            entry.setCheckState(Qt.CheckState.Unchecked if entry.checkState() == checked else checked)
        return True


def blocked_reason(dialog):
    rows = dialog.panel.groups.get("blocked", {})
    if not rows:
        return ""
    n = dialog.picker.currentIndex()
    if n not in rows:
        n = next(iter(rows))
    row = dialog.items[n]
    if row.get("edit_target") and row.get("conflict"):
        return ui(f"第 {n+1} 条旧卡有冲突。请核对旧卡或取消勾选。", f"Existing note {n + 1} conflicts. Check or deselect it.")
    return ui(f"第 {n+1} 条无法写入。{rows[n]}", f"Cannot write note {n + 1}. {rows[n]}")


def install(dialog):
    d = dialog
    p = d.panel
    p.dialog = d
    p.summary = Summary(p)
    p.layout().insertWidget(0, p.summary)
    p.checkbar = QHBoxLayout()
    p.layout().insertLayout(3, p.checkbar)
    p.classic = p.list.itemDelegate()
    p.notes = NoteRows(p, d)
    p.list.installEventFilter(p.notes)
    p.list.setMouseTracking(True)
    p.list.setResizeMode(p.list.ResizeMode.Adjust)
    p.list.setVerticalScrollMode(p.list.ScrollMode.ScrollPerPixel)
    p.list.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
    p.empty_scope = label(ui("当前筛选没有匹配的笔记", "No notes match this filter."), "noteLine")
    p.empty_scope.setAlignment(Qt.AlignmentFlag.AlignCenter)
    p.layout().insertWidget(p.layout().indexOf(p.list) + 1, p.empty_scope, 1)
    p.scope_bar = QWidget()
    line = QHBoxLayout(p.scope_bar)
    line.setContentsMargins(0, 0, 0, 0)
    line.setSpacing(8)
    p.scope_label = label("", "byline")
    p.show_selected = button(ui("查看全部已选", "View all selected"), p.selected_view, "lineAction")
    p.restore_filter = button(ui("返回原筛选", "Back to filter"), lambda: p.selected_view(restore=True), "quiet")
    line.addWidget(p.restore_filter)
    line.addWidget(p.scope_label, 1)
    line.addWidget(p.show_selected)
    p.layout().addWidget(p.scope_bar)
    p.scope_bar.hide()
    p.empty_scope.hide()


def selection_scope(d, list_page):
    """Filters constrain bulk checkboxes, never the approved set of notes."""
    p = d.panel
    listing = d.draft and d.mode == "keep" and list_page
    empty = listing and not any(not p.list.item(i).isHidden() for i in range(p.list.count()))
    p.list.setVisible(not empty)
    p.empty_scope.setVisible(empty)
    if not listing:
        p.scope_bar.hide()
        return
    selected = [i for i, row in enumerate(d.items) if row["selected"] and not row.get("duplicate")]
    total = len(selected)
    ready = d.approve.isEnabled() and not d.approve.isHidden()
    hidden = sum(p.list.item(i).isHidden() for i in selected) if ready else 0
    back = p.return_scope is not None
    if back and empty:
        p.empty_scope.setText(ui("还没有选中的笔记", "No notes selected."))
    elif empty:
        p.empty_scope.setText(ui("当前筛选没有匹配的笔记", "No notes match this filter."))
    p.scope_bar.setVisible(bool(hidden or back))
    p.restore_filter.setVisible(back)
    p.show_selected.setVisible(bool(hidden))
    p.scope_label.setVisible(bool(hidden))
    if hidden:
        message = (ui(f"已选 {total} 条，均在筛选外", f"All {total} selected notes are outside this filter")
                   if total == hidden else ui(f"已选 {total} 条，{hidden} 条在筛选外",
                                             f"{total} selected, {hidden} outside this filter"))
        p.scope_label.setText(message)
        p.show_selected.setAccessibleDescription(message)
        role = "ink" if hidden == total else "lineAction"
        if p.show_selected.property("af") != role:
            p.show_selected.setProperty("af", role)
            p.show_selected.style().unpolish(p.show_selected)
            p.show_selected.style().polish(p.show_selected)
        if total == hidden:
            d.approve.setEnabled(False)
            d.approve.hide()


def present(panel, keeping):
    d = panel.dialog
    keeping = keeping or d.receipt
    if panel.summary.isHidden() == keeping:
        panel.summary.setVisible(keeping)
        panel.setProperty("af", "paper" if keeping else "rail")
        panel.style().unpolish(panel)
        panel.style().polish(panel)
        panel.list.setItemDelegate(panel.notes if keeping else panel.classic)
        panel.list.setSpacing(0 if keeping else 2)
        panel.list.setProperty("af", "checklist" if keeping else "index")
        panel.list.style().unpolish(panel.list)
        panel.list.style().polish(panel.list)
        if keeping:
            panel.filters.setMinimumWidth(98)
            panel.filters.setMaximumWidth(138)
            panel.query.setMaximumWidth(230)
        else:
            for line in (panel.controls, panel.checkbar):
                line.removeWidget(panel.all)
                line.removeWidget(panel.alerts)
            panel.layout().insertWidget(3, panel.alerts)
            panel.layout().insertWidget(3, panel.all)
            panel.filters.setMinimumWidth(0)
            panel.filters.setMaximumWidth(16777215)
            panel.query.setMaximumWidth(16777215)
            panel.controls.setStretch(0, 4)
    if keeping:
        width = d._area
        margin = max(0, (width-854)//2)
        panel.layout().setContentsMargins(margin, 8 if d.height() < 675 else 18, margin, 0)
        panel.summary.update_for(d, width-2*margin)
    else:
        panel.layout().setContentsMargins(13, 15, 13, 15)
    if keeping and len(panel.rows) < 2:
        panel.all.hide()
    if keeping and len(panel.rows) == 1 and panel.notes.single(panel.rows[0]):
        # The full reason is already adjacent to the answer in this row.
        panel.alerts.hide()
        panel.reason.hide()
    panel.title.setVisible(not keeping)
    panel.matches.setVisible(not keeping)
    need_search = len(panel.rows) > 5 or any(map(separate_check, panel.rows))
    search = not keeping or need_search or panel.filters.currentIndex() > 0 or panel.query.text()
    if keeping:
        # Reserve an independent line before a warning can displace the filters.
        stack = search and (d._area < 470 or (any(panel.groups.values()) and d._area < 735))
        line, other = (panel.checkbar, panel.controls) if stack else (panel.controls, panel.checkbar)
        if line.indexOf(panel.all) == -1:
            other.removeWidget(panel.all)
            other.removeWidget(panel.alerts)
            panel.query.setMaximumWidth(16777215 if stack else 230)
            line.insertWidget(0, panel.all, 1)
            line.addWidget(panel.alerts)
    panel.query.setVisible(bool(search))
    panel.filters.setVisible(bool(search))
