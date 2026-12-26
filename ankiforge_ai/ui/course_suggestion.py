"""Opt-in, local trial suggestions. No access to free-form marks or answers."""
from __future__ import annotations

from PyQt6 import sip
from PyQt6.QtWidgets import QDialog, QFrame, QPlainTextEdit, QVBoxLayout

from .learning_library import _button, _combo, _label, _row
from .course_surface import prepare


_SUGGESTIONS = {
    "题意不清": "题面说清对象和范围，让每道题单独出现时也能作答。",
    "能猜对": "若套用错误规则也能答对，换一个能区分结果的条件，或只问关键一步。",
    "理由没懂": "答案里保留一条决定结论的依据，点明它和结论的关系。",
    "太长": "先给简短答案和必要条件，把可选解释放在补充里。",
    "已经会了": "已掌握的基础知识只作前提，优先练容易混淆的应用。",
    "自定义意见": "优先处理会影响作答的疑问，保留有依据的等价答案。",
}
_REASON = {
    "formula": "用一句话说明为何能用这个公式，保留必要单位。",
    "visual": "解释图中结论时，指出支持它的具体读数或位置。",
    "language": "说明容易误解的语境限制，接受意图和语气相同的自然说法。",
}


class CourseSuggestion(QDialog):
    """On acceptance either return a one-off requirement or save a course note."""

    def __init__(self, parent, owner, task, counts):
        super().__init__(parent)
        self.owner = owner
        self.project = task.get("project", {}).get("id", "")
        self.requirement = self.saved_course = ""
        self._saving = False
        self.setWindowTitle("AnkiForge · 试学建议")
        prepare(self)
        self.resize(518, 387)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 19, 22, 18)
        layout.setSpacing(12)
        layout.addWidget(_label("怎样改题更适合你？", "title"))
        layout.addWidget(_label("仅根据标记类别建议，不复制原话、试答或卡片。"))
        self.reason = _combo("试学标记")
        for key in sorted(_SUGGESTIONS, key=lambda k: counts.get(k, 0), reverse=True):
            if counts.get(key, 0) > 0:
                advice = _SUGGESTIONS[key]
                if key == "理由没懂":
                    advice = _REASON.get(task.get("method"), advice)
                self.reason.addItem(f"{key}  ·  {counts[key]} 次", advice)
        layout.addLayout(_row(_label("试学标记", "eyebrow"), self.reason))
        paper = QFrame()
        paper.setProperty("af", "starter")
        content = QVBoxLayout(paper)
        content.setContentsMargins(17, 15, 17, 15)
        self.advice = _label("", "lead")
        self.advice.setMinimumHeight(45)
        content.addWidget(self.advice)
        layout.addWidget(paper)
        self.scope = _combo("建议生效范围")
        self.scope.addItem("仅本次修改", None)
        layout.addLayout(_row(_label("使用范围", "eyebrow"), self.scope))
        self.heading = _label("原有补充说明")
        layout.addWidget(self.heading)
        self.previous = QPlainTextEdit()
        self.previous.setReadOnly(True)
        self.previous.setProperty("af", "source")
        self.previous.setAccessibleName("已有课程补充说明")
        self.previous.setFixedHeight(72)
        layout.addWidget(self.previous)
        self.hint = _label("")
        layout.addWidget(self.hint)
        layout.addStretch()
        self.notice = _label("正在查找可用课程…")
        layout.addWidget(self.notice)
        self.apply = _button("", self._apply, "primary")
        layout.addLayout(_row(_button("取消", self.reject, "quiet"), None, self.apply))
        self.reason.currentIndexChanged.connect(self._preview)
        self.scope.currentIndexChanged.connect(self._preview)
        self._preview()
        project = self.project
        owner.run(lambda s: s.learning_library("suggestion_courses", project=project),
                  self._loaded, self._failed)

    def _loaded(self, data):
        if sip.isdeleted(self):
            return
        for course in data["courses"]:
            self.scope.addItem("本课程 · " + course["name"], course)
        if data["courses"]:
            self.notice.hide()
        else:
            self.notice.setText("没有可用课程。可在学习偏好中建立或启用课程。")

    def _preview(self):
        advice = self.reason.currentData() or ""
        self.advice.setText(advice or "请先标记想改的题。")
        course = self.scope.currentData()
        self.heading.setVisible(bool(course and course["notes"]))
        self.previous.setVisible(bool(course and course["notes"]))
        self.apply.setEnabled(bool(advice))
        if course:
            notes = course["notes"]
            self.previous.setPlainText(notes)
            self.apply.setText("确认追加到本课程")
            hint = "追加到本课的补充说明，后续起草可沿用。已有草稿不变。"
            if advice in notes.splitlines():
                hint = "这门课程已有相同建议，无需重复添加。"
                self.apply.setEnabled(False)
            elif len(notes) + bool(notes) + len(advice) > 500:
                hint = "追加后会超过 500 字。请先整理这门课程的补充说明，或仅用于本次。"
                self.apply.setEnabled(False)
            self.hint.setText(hint)
            self.hint.setMinimumHeight(self.hint.heightForWidth(max(200, self.width() - 44)))
        else:
            self.apply.setText("填入本次修改要求")
            self.hint.setText("填入后可编辑，课程偏好不变。")

    def _apply(self):
        advice, course = self.reason.currentData(), self.scope.currentData()
        if not course:
            self.requirement = advice
            self.accept()
            return
        self._saving = True
        self.setEnabled(False)
        project = self.project
        self.owner.run(lambda s: s.learning_library("append_suggestion", project=project,
                                                   preview=course, suggestion=advice),
                       self._saved, self._failed)

    def _saved(self, row):
        if not sip.isdeleted(self):
            self._saving = False
            self.saved_course = row["name"]
            self.accept()

    def _failed(self, message):
        if not sip.isdeleted(self):
            self._saving = False
            self.setEnabled(True)
            self.notice.show()
            self.notice.setText(message)

    def reject(self):
        if not self._saving or getattr(self.owner, "stopped", None) and self.owner.stopped.is_set():
            super().reject()
