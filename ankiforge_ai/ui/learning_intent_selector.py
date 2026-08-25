"""Compact, always-visible learning-goal choice for the card maker."""

from __future__ import annotations

from aqt.qt import QComboBox, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from ..intelligence import LearningGoal
from .product_i18n import product_text


_GOAL_COPY_KEYS = (
    (LearningGoal.CORE_UNDERSTANDING, "learning_goal_core"),
    (LearningGoal.SYSTEMATIC_LEARNING, "learning_goal_systematic"),
    (LearningGoal.EXAM_REVIEW, "learning_goal_exam"),
    (LearningGoal.DEEP_UNDERSTANDING, "learning_goal_deep"),
)


class LearningIntentSelector(QWidget):
    """Own one user-controlled goal choice and a non-binding recommendation."""

    def __init__(self, parent=None, *, language="zh"):
        super().__init__(parent)
        self._language = _validated_language(language)
        self._recommended_goal = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        row = QHBoxLayout()
        self.prompt_label = QLabel()
        self.goal_combo = QComboBox()
        for goal, key in _GOAL_COPY_KEYS:
            self.goal_combo.addItem(product_text(self._language, key), goal.value)
        row.addWidget(self.prompt_label)
        row.addWidget(self.goal_combo, 1)
        layout.addLayout(row)

        self.recommendation_label = QLabel()
        self.recommendation_label.setProperty("role", "muted")
        self.recommendation_label.setWordWrap(True)
        layout.addWidget(self.recommendation_label)
        self._retranslate()

    def selected_goal(self) -> LearningGoal:
        try:
            return LearningGoal(self.goal_combo.currentData())
        except (TypeError, ValueError):
            return LearningGoal.CORE_UNDERSTANDING

    def set_recommendation(self, recommendation) -> None:
        intent = getattr(recommendation, "intent", None)
        goal = getattr(intent, "goal", None)
        try:
            self._recommended_goal = LearningGoal(goal)
        except (TypeError, ValueError):
            self._recommended_goal = None
        self._update_recommendation_copy()

    def set_language(self, language) -> None:
        self._language = _validated_language(language)
        self._retranslate()

    def _retranslate(self) -> None:
        self.prompt_label.setText(
            product_text(self._language, "learning_goal_question")
        )
        for index, (_goal, key) in enumerate(_GOAL_COPY_KEYS):
            self.goal_combo.setItemText(index, product_text(self._language, key))
        self._update_recommendation_copy()

    def _update_recommendation_copy(self) -> None:
        if self._recommended_goal is None:
            self.recommendation_label.setText(
                product_text(self._language, "learning_goal_recommendation_default")
            )
            return
        key = dict(_GOAL_COPY_KEYS)[self._recommended_goal]
        self.recommendation_label.setText(
            product_text(
                self._language,
                "learning_goal_recommendation",
                goal=product_text(self._language, key),
            )
        )


def _validated_language(language: str) -> str:
    if language not in {"zh", "en"}:
        raise ValueError("language must be zh or en")
    return language


__all__ = ["LearningIntentSelector"]
