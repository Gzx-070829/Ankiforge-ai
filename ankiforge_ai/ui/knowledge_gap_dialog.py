"""Session-only knowledge-gap self-assessment dialog."""

from __future__ import annotations

from dataclasses import dataclass, field

from aqt.qt import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    Qt,
    QVBoxLayout,
)

from ..intelligence.knowledge_gap import (
    DiagnosticQuestion,
    KnowledgeGapAssessment,
    KnowledgeStatus,
)


_COPY = {
    "zh": {
        "title": "生成前快速自评",
        "disclaimer": "本次自评只用于当前制卡，不会保存，也不会测量你的客观能力",
        "answer_placeholder": "可选：写下你现在的理解（关闭时会清除）",
        "include_mastered": "仍为已掌握内容生成卡片",
        "use": "使用我的回答",
        "skip": "跳过并生成",
        "unknown": "未选择",
        "mastered": "已掌握",
        "uncertain": "不确定",
        "needs_review": "需要复习",
    },
    "en": {
        "title": "Quick self-assessment",
        "disclaimer": (
            "This session-only self-assessment is not saved and does not "
            "measure your objective ability."
        ),
        "answer_placeholder": "Optional: note your current understanding (cleared on close)",
        "include_mastered": "Still make cards for mastered topics",
        "use": "Use my answers",
        "skip": "Skip and generate",
        "unknown": "Not selected",
        "mastered": "Mastered",
        "uncertain": "Uncertain",
        "needs_review": "Needs review",
    },
}


@dataclass(frozen=True)
class KnowledgeGapDialogOutcome:
    """Immutable status-only result that survives deletion of the Qt dialog."""

    assessment: KnowledgeGapAssessment = field(
        default_factory=KnowledgeGapAssessment
    )
    include_mastered: bool = False

    def __post_init__(self):
        if not isinstance(self.assessment, KnowledgeGapAssessment):
            raise TypeError("assessment must be a KnowledgeGapAssessment")
        if not isinstance(self.include_mastered, bool):
            raise TypeError("include_mastered must be a bool")


class KnowledgeGapResultHolder:
    """Non-Qt owner for the immutable result of one disposable dialog."""

    def __init__(self):
        self._outcome = KnowledgeGapDialogOutcome()

    @property
    def outcome(self) -> KnowledgeGapDialogOutcome:
        return self._outcome

    def capture(
        self,
        assessment: KnowledgeGapAssessment,
        *,
        include_mastered: bool,
    ) -> None:
        self._outcome = KnowledgeGapDialogOutcome(
            assessment=assessment,
            include_mastered=include_mastered,
        )

    def clear(self) -> None:
        self._outcome = KnowledgeGapDialogOutcome()


class KnowledgeGapDialog(QDialog):
    """Collect bounded statuses; short answers never leave this widget."""

    def __init__(
        self,
        questions,
        *,
        language="zh",
        parent=None,
        outcome_holder=None,
    ):
        super().__init__(parent)
        if language not in _COPY:
            raise ValueError("language must be zh or en")
        resolved = tuple(questions)
        if not 3 <= len(resolved) <= 5 or not all(
            isinstance(question, DiagnosticQuestion) for question in resolved
        ):
            raise ValueError("questions must contain three to five diagnostic items")
        self._questions = resolved
        self._language = language
        if outcome_holder is None:
            outcome_holder = KnowledgeGapResultHolder()
        if not isinstance(outcome_holder, KnowledgeGapResultHolder):
            raise TypeError("outcome_holder must be a KnowledgeGapResultHolder")
        self._outcome_holder = outcome_holder
        self._accepted_assessment = False
        self._result_assessment = KnowledgeGapAssessment()
        self._include_mastered_result = False
        self._status_combos = []
        self._short_answer_inputs = []
        copy = _COPY[language]

        self.setObjectName("KnowledgeGapDialog")
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self.setWindowTitle(copy["title"])
        self.setMinimumWidth(560)
        layout = QVBoxLayout(self)
        disclaimer = QLabel(copy["disclaimer"])
        disclaimer.setWordWrap(True)
        disclaimer.setProperty("role", "warning")
        layout.addWidget(disclaimer)

        form = QFormLayout()
        for question in resolved[:5]:
            row = QVBoxLayout()
            prompt = QLabel(question.prompt)
            prompt.setWordWrap(True)
            status = QComboBox()
            for value in KnowledgeStatus:
                status.addItem(copy[value.value], value.value)
            answer = QLineEdit()
            answer.setPlaceholderText(copy["answer_placeholder"])
            answer.setProperty("textEntry", True)
            row.addWidget(prompt)
            row.addWidget(status)
            row.addWidget(answer)
            form.addRow(row)
            self._status_combos.append(status)
            self._short_answer_inputs.append(answer)
        layout.addLayout(form)

        self.include_mastered_checkbox = QCheckBox(copy["include_mastered"])
        layout.addWidget(self.include_mastered_checkbox)
        buttons = QHBoxLayout()
        buttons.addStretch()
        skip = QPushButton(copy["skip"])
        use = QPushButton(copy["use"])
        skip.setProperty("role", "dialogSecondary")
        use.setProperty("role", "dialogPrimary")
        skip.clicked.connect(self.reject)
        use.clicked.connect(self.accept)
        buttons.addWidget(skip)
        buttons.addWidget(use)
        layout.addLayout(buttons)

    def assessment(self) -> KnowledgeGapAssessment:
        return self._result_assessment

    def _current_status_assessment(self) -> KnowledgeGapAssessment:
        statuses = []
        for question, combo in zip(self._questions, self._status_combos):
            status = KnowledgeStatus(combo.currentData())
            if status is not KnowledgeStatus.UNKNOWN:
                statuses.append((question.knowledge_point_id, status))
        return KnowledgeGapAssessment(tuple(statuses))

    def include_mastered(self) -> bool:
        return self._include_mastered_result

    def accept(self):
        self._accepted_assessment = True
        self._result_assessment = self._current_status_assessment()
        self._include_mastered_result = bool(
            self.include_mastered_checkbox.isChecked()
        )
        self._outcome_holder.capture(
            self._result_assessment,
            include_mastered=self._include_mastered_result,
        )
        self._clear_short_answers()
        super().accept()

    def _clear_short_answers(self):
        for widget in self._short_answer_inputs:
            widget.clear()

    def reject(self):
        self._accepted_assessment = False
        self._result_assessment = KnowledgeGapAssessment()
        self._include_mastered_result = False
        self._outcome_holder.clear()
        self._clear_short_answers()
        super().reject()

    def closeEvent(self, event):
        if not self._accepted_assessment:
            self._outcome_holder.clear()
        self._clear_short_answers()
        super().closeEvent(event)


__all__ = [
    "KnowledgeGapDialog",
    "KnowledgeGapDialogOutcome",
    "KnowledgeGapResultHolder",
]
