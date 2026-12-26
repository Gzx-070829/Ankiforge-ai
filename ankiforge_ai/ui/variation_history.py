"""Per-collection practice history. Resolve an item by immutable identity only."""
from __future__ import annotations

from .ui_locale import ui
from aqt.qt import QDialog, QListWidget, QListWidgetItem, QVBoxLayout, Qt, sip

from .learning_theme import dark_mode, qt_style
from .learning_widgets import button, label, row
from .studio import tool, watch
from .variation import _windows, confirm_delete, local_view, neutral_reference, resume_variation


class HistoryDialog(QDialog):
    def __init__(self, controller, parent):
        super().__init__(parent)
        self.owner = controller
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setWindowTitle(ui("AnkiForge · 临时练习", "AnkiForge · Practice"))
        self.resize(min(parent.width(), 660), min(parent.height(), 570))
        self.setMinimumSize(350, 350)
        box = QVBoxLayout(self)
        box.setContentsMargins(20, 20, 20, 20)
        box.setSpacing(16)
        box.addLayout(row((label(ui("临时练习", "Practice"), "title"), 1), tool("review", ui("刷新列表", "Refresh"), self.refresh)))
        self.entries = QListWidget()
        self.entries.setAccessibleName(ui("本机练习记录", "Local practice history"))
        self.entries.setProperty("af", "index")
        self.entries.itemActivated.connect(self._open)
        self.entries.currentItemChanged.connect(self._selection)
        box.addWidget(self.entries, 1)
        self.message = label("", "lead")
        box.addWidget(self.message)
        self.remove = button(ui("删除…", "Delete…"), self._delete, "quiet")
        self.go = button(ui("打开", "Open"), self._open, "ink")
        box.addLayout(row(self.remove, None, button(ui("关闭", "Close"), self.reject, "quiet"), self.go))
        self._selection()
        self._theme(dark_mode())
        watch(self, self._theme)

    def _theme(self, dark):
        self.setStyleSheet(qt_style(dark))

    def _selection(self, *_):
        selected = self.entries.currentItem() is not None
        self.remove.setEnabled(selected)
        self.go.setEnabled(selected)

    def _selected(self):
        item = self.entries.currentItem()
        return item.data(Qt.ItemDataRole.UserRole) if item else {}

    def refresh(self):
        self.owner.run(lambda s: local_view(s, "list"), self._fill, self._error)

    def _error(self, message):
        if not sip.isdeleted(self):
            self.message.setText(message)
            self.message.show()
            self._selection()

    def _fill(self, rows):
        if sip.isdeleted(self):
            return
        status = {
            "local": ui("待交接", "Ready to share"), "shared": ui("等待回题", "Waiting for question"), "ready": ui("可试答", "Ready to try"), "changed": ui("需核对原题", "Check original"),
            "failed": ui("未出题", "No question"), "cancelled": ui("已取消", "Cancelled"), "done": ui("已结束", "Finished"),
        }
        results = {"mistake": ui("暴露了误解", "Found a misconception"), "understood": ui("这次会了", "Got it"), "keep": ui("已留待审", "Saved for review"), "replace": ui("已提修订", "Revision suggested")}
        focused = self._selected().get("id")
        self.entries.clear()
        for index, view in enumerate(rows):
            name = view["deck_name"]
            if view["course"] and view["course"] != name:
                name = view["course"] + " · " + name
            origin = ui("复习", "Review") if view["origin"] == "review" else ui("试学", "Trial")
            state = results.get(view.get("outcome"), status[view["state"]])
            caption = f"{state}　{name}\n{origin}　{neutral_reference(view)}"
            item = QListWidgetItem(caption)
            item.setData(Qt.ItemDataRole.UserRole, view)
            item.setData(Qt.ItemDataRole.AccessibleTextRole, caption)
            self.entries.addItem(item)
            if focused == view["id"] or index == 0:
                self.entries.setCurrentItem(item)
        self.message.setText(ui("还没有练习记录", "No practice history yet"))
        self.message.setVisible(not rows)
        self.entries.setVisible(bool(rows))
        self._selection()

    def _open(self, *_):
        entry = self._selected()
        if entry:
            resume_variation(self.owner, self.parentWidget(), entry["id"])
            self.accept()

    def _delete(self):
        entry = self._selected()
        if not entry:
            return
        ident = entry["id"]

        def remove():
            window = _windows(self.owner).get(ident)
            if window and not sip.isdeleted(window):
                if window.busy:
                    self._error(ui("该练习正在更新，请刷新后重试。", "This exercise is updating. Refresh and try again."))
                    return
                window.reject()
            self.remove.setEnabled(False)
            self.go.setEnabled(False)
            self.owner.project_epoch += 1
            self.owner.run(lambda s: s.variation("delete", id=ident), done, self._error)

        def done(_):
            self.owner.learning_changed()
            if not sip.isdeleted(self):
                self.refresh()

        confirm_delete(self, entry, remove)
