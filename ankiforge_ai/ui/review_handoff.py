"""Local consent to expose one material revision to the connected host."""
from __future__ import annotations

from .ui_locale import ui
from aqt.qt import (QApplication, QCheckBox, QDialog, QHBoxLayout,
                    QLabel, QPlainTextEdit, QPushButton, Qt, QVBoxLayout)

from ..agent.review import handoff_prompt
from .learning_handoff import deadline, short_prompt
from .learning_theme import dark_mode, qt_style


class HandoffDialog(QDialog):
    def __init__(self, parent, task, *, chars, active, other, apply, active_handoff=None):
        super().__init__(parent)
        self.setWindowTitle(ui("请 Agent 复核 · 选择依据", "Assistant review · Choose evidence"))
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setStyleSheet(qt_style(dark_mode()))
        self.resize(530, 420)
        self.task, self.apply = task, apply
        self.setMinimumWidth(390)
        layout = QVBoxLayout(self)
        layout.setSpacing(10)

        def line(message, title=False):
            label = QLabel(message)
            label.setWordWrap(True)
            label.setTextFormat(Qt.TextFormat.PlainText)
            if title:
                font = label.font()
                font.setBold(True)
                label.setFont(font)
            layout.addWidget(label)
            return label

        selected = [i for i in task["items"] if i["selected"]]
        count = sum(bool(i.get("png")) for i in selected)
        line(ui(f'第 {task["version"]} 版 · 已选 {len(selected)} 条 · 需要开放哪些原件？',
            f"Version {task['version']} · {len(selected)} selected · Which originals may be shared?"), True)
        line(ui("本机连接已允许查看任务和摘录。以下原件默认不开放。Agent 可能将读取的内容发给其模型服务，请只选允许分享的材料。",
            "The local connection already allows access to the task and excerpts. Originals below are off by default. Assistants may send content to a model provider. Select only what you can share."))
        missing = (ui("项目原文请在学习任务核对所选范围后交给 Agent", "Select the source scope in the project before sharing") if task.get("project") else
                   ui("工作台原文不可用，请在原窗口核对材料是否仍与摘录一致", "Source unavailable. Check the original against the excerpts"))
        self.original = QCheckBox(ui(f"工作台整份原文（{chars:,} 字，含未摘录部分）",
            f"Full workspace source ({chars:,} characters, including uncited text)") if chars else missing)
        self.pictures = QCheckBox(ui(f"已选笔记的随卡图片（{count} 张，含框选区以外的内容）",
            f"Images for selected notes ({count}, including areas outside marked regions)") if count else ui("所选笔记没有随卡图片", "No images in selected notes"))
        for box, available in ((self.original, chars), (self.pictures, count)):
            box.setEnabled(bool(available))
            box.toggled.connect(self.update_prompt)
            layout.addWidget(box)

        line(ui("本机同一系统用户下能使用连接的程序均可读取获准原件。仅开放本版，最长 10 分钟。换版、关闭审核或断开连接即停止，已取走的内容无法收回。",
            "Programs with access to the connection under your system account can read these originals. Access lasts up to 10 minutes for this version and ends on revision, closing review or disconnecting. Retrieved copies cannot be recalled."))
        if active:
            line(ui(f"当前开放{active}。重新选择将替换它，取消则维持原授权。",
                f"Currently shared: {active}. A new selection replaces it. Cancel keeps current access."), True)
            if active_handoff:
                line(deadline(active_handoff))
        elif other:
            line(ui("另一个任务已有临时授权。新请求将替换之前的授权。",
                "Another task has temporary access. A new request will replace that grant."), True)
        self.discover = QCheckBox(ui("允许当前连接直接发现请求（同一系统用户的其他助手也能发现）",
            "Make discoverable to assistants on this connection under your account"))
        layout.addWidget(self.discover)
        line(ui("默认凭短码接手。请把短句发给已接入的助手，旧版可复制完整指令。",
            "A short code is required by default. Send the prompt to your connected assistant or copy full instructions for older versions."))
        self.prompt = QPlainTextEdit()
        self.prompt.setReadOnly(True)
        self.prompt.setMinimumHeight(76)
        self.prompt.setAccessibleName(ui("复核请求", "Review request"))
        layout.addWidget(self.prompt, 1)
        self.notice = line("")
        row = QHBoxLayout()
        layout.addLayout(row)

        def button(text, action):
            widget = QPushButton(text)
            widget.setAutoDefault(False)
            widget.clicked.connect(action)
            row.addWidget(widget)
            return widget

        self.revoke = button(ui("收回授权", "Revoke"), lambda: self.finish(revoke=True))
        self.revoke.setVisible(bool(active))
        row.addStretch()
        self.cancel = button(ui("取消", "Cancel"), self.reject)
        self.cancel.setDefault(True)
        self.grant = button(ui("仅开放所选", "Allow selected"), self.finish)
        self.full = button(ui("复制完整指令", "Copy full"), lambda: self.finish(copy=True, full=True))
        self.copy = button(ui("复制短句", "Copy prompt"), lambda: self.finish(copy=True))
        self.copy.setProperty("af", "primary")
        self.update_prompt()

    def update_prompt(self):
        source = self.original.isChecked()
        pictures = self.pictures.isChecked()
        self.prompt.setPlainText(handoff_prompt(self.task, source=source, pictures=pictures))
        self.grant.setVisible(source or pictures)
        self.full.setText(ui("开放并复制完整指令", "Allow and copy full") if source or pictures else ui("复制完整指令", "Copy full"))
        self.copy.setText(ui("开放并复制短句", "Allow and copy") if source or pictures else ui("仅用摘录并复制短句", "Copy · excerpts only"))
        self.notice.hide()

    def finish(self, _checked=False, *, revoke=False, copy=False, full=False):
        message = self.apply(False if revoke else self.original.isChecked(),
                             False if revoke else self.pictures.isChecked(),
                             revoke=revoke, discover=self.discover.isChecked() and not revoke)
        if isinstance(message, str) and message:
            self.notice.setText(message)
            self.notice.show()
            return
        if copy:
            QApplication.clipboard().setText(self.prompt.toPlainText() if full else short_prompt(message))
        self.accept()
