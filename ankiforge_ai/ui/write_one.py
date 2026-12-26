"""One hand-written Q/A card through the existing local batch and review workflow."""
from __future__ import annotations

from aqt.qt import QDialog, QPlainTextEdit, QTimer, Qt, QVBoxLayout, QWidget
from PyQt6.QtWidgets import QBoxLayout

from ..agent.workbench import local_task_id, one_card
from .learning_theme import dark_mode, qt_style
from .learning_widgets import button, combo, label, row
from .ui_locale import ui


class WriteOne(QDialog):
    def __init__(self, page, caps, material):
        super().__init__(page.window())
        self.page, self.original = page, material
        self._saving_draft = False
        self.setWindowTitle(ui("AnkiForge · 写一张", "AnkiForge · Write a card"))
        self.setStyleSheet(qt_style(dark_mode()))
        self.resize(min(680, max(355, page.window().width()-40)), min(590, max(455, page.window().height()-34)))
        self.setMinimumSize(345, 430)
        self.body = body = QVBoxLayout(self)
        body.setSpacing(10)
        self.show_source = button(ui("查看材料", "View source"), self.toggle, "quiet")
        self.show_source.setVisible(bool(material))
        body.addLayout(row((label(ui("自己写一张", "Write a card"), "section"), 1), self.show_source))
        self.source = QPlainTextEdit(material, self)
        self.source.setAccessibleName(ui("材料原文", "Source text"))
        self.source.setReadOnly(True)
        self.source.setTabChangesFocus(True)
        self.source.setProperty("af","material")
        self.source.setMaximumHeight(99)
        self.source.setMinimumHeight(53)
        self.source.hide()
        body.addWidget(self.source)
        decks = [(x["id"],x["name"]) for x in caps["decks"]]
        models = [(x["id"],x["name"]) for x in caps["models"] if x["kind"] == "basic"]
        self.deck = combo(ui("牌组", "Deck"), decks)
        self.model = combo(ui("问答模板", "Basic note type"), models)
        self.deck.setCurrentIndex(max(0,self.deck.findData(caps["deck_id"])))
        preferred = getattr(page.owner, "practice_model", None)
        if self.model.findData(preferred) < 0:
            preferred = caps["model_id"]
        self.model.setCurrentIndex(max(0,self.model.findData(preferred)))
        self.targets = row((self.deck,1),(self.model,1))
        body.addLayout(self.targets)
        self.front_input, self.back_input = QPlainTextEdit(), QPlainTextEdit()
        for edit, title, hint in (
            (self.front_input, ui("问题", "Question"), ui("下次想问自己什么？", "What would you ask yourself?")),
            (self.back_input, ui("答案", "Answer"), ui("写下能验证你思路的答案", "Write an answer you can check against")),
        ):
            edit.setProperty("af","response")
            edit.setAccessibleName(title)
            edit.setTabChangesFocus(True)
            edit.setPlaceholderText(hint)
            edit.setMinimumHeight(56)
            edit.textChanged.connect(self.changed)
            body.addWidget(label(title,"lead",wrap=False))
            body.addWidget(edit,1)
        self.message = label("", "warning")
        self.message.hide()
        self.cancel = button(ui("取消", "Cancel"), self.reject,"quiet")
        self.done_btn = button(ui("保存并试答", "Save and try"), self.save, "ink")
        body.addWidget(self.message)
        body.addLayout(row(self.cancel,None,self.done_btn))
        self.changed()
        self.setTabOrder(self.front_input,self.back_input)
        self.setTabOrder(self.back_input,self.done_btn)
        self.front_input.setFocus()

    def toggle(self):
        show = self.source.isHidden()
        self.source.setVisible(show)
        self.show_source.setText(ui("收起材料", "Hide source") if show else ui("查看材料", "View source"))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        small = self.width() < 472
        self.targets.setDirection(QBoxLayout.Direction.TopToBottom if small else QBoxLayout.Direction.LeftToRight)
        margin = 16 if small else 26
        self.body.setContentsMargins(margin, 16 if self.height()<530 else 24, margin, margin)
        self.body.setSpacing(5 if self.height()<530 else 10)
        self.source.setMaximumHeight(59 if self.height()<530 else 99)

    def reject(self):
        if self._saving_draft:
            return
        if self.front_input.toPlainText().strip() or self.back_input.toPlainText().strip():
            from aqt.qt import QMessageBox as Box
            if Box.question(self, ui("放弃这张卡？", "Discard this card?"),
                            ui("这次填写的问答尚未保存。", "This question and answer have not been saved."),
                            Box.StandardButton.Discard | Box.StandardButton.Cancel,
                            Box.StandardButton.Cancel) != Box.StandardButton.Discard:
                return
        super().reject()

    def changed(self):
        a,b=self.front_input.toPlainText().strip(),self.back_input.toPlainText().strip()
        error = (ui("问题最多 500 字。", "Keep the question within 500 characters.") if len(a)>500 else
                 ui("答案最多 1500 字。", "Keep the answer within 1,500 characters.") if len(b)>1500 else "")
        self.message.setText(error)
        self.message.setVisible(bool(error))
        self.done_btn.setEnabled(bool(a and b and not error and not self._saving_draft))

    def save(self):
        from .agent_controller import review_local
        if not self.done_btn.isEnabled() or self._saving_draft:
            return
        payload = one_card(source=self.original, front=self.front_input.toPlainText(),
                           back=self.back_input.toPlainText(), deck=self.deck.currentData(),
                           model=self.model.currentData(), lang=self.page.language)
        self.done_btn.setText(ui("正在保存…", "Saving…"))
        self.setEnabled(False)
        def finished(error):
            if error:
                self.setEnabled(True)
                self.done_btn.setText(ui("重新保存", "Retry"))
                self.message.setText(error)
                self.message.show()
                return
            self.page.studio.park()
            self.page.updated()
            self.accept()
        review_local(self, task_id=local_task_id(payload), origin="excerpt" if len(self.original)>100000 else "workbench",
                     on_finish=finished, **payload)


def start(page):
    if page.busy or not page.loaded or not page.flush():
        return
    def show(caps):
        if not any(x["kind"] == "basic" for x in caps["models"]):
            page.fail(ui("请先在「连接与设置」里创建问答模板。", "Create a Basic note type under Connection and settings."))
            return
        material = page.source.toPlainText().strip() or page.goal.text().strip()
        window = WriteOne(page, caps, material)
        try:
            window.exec()
        finally:
            window.deleteLater()
    page._run(lambda s:s.target.capabilities(), show, ui("正在读取牌组…", "Opening decks…"))
