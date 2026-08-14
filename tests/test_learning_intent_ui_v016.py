import ast
import importlib
import sys
import types
import unittest
from dataclasses import replace
from pathlib import Path

from ankiforge_ai.intelligence import (
    ContentDepth,
    KnowledgePointPriority,
    LearningGoal,
    LearningIntent,
)
from ankiforge_ai.intelligence.deck_style import DeckStyleProfile
from ankiforge_ai.intelligence.knowledge_gap import KnowledgeGapAdjustment
from ankiforge_ai.intelligence.planning import KnowledgePlan, KnowledgePointPlan


class _Signal:
    def __init__(self):
        self.callbacks = []

    def connect(self, callback):
        self.callbacks.append(callback)

    def emit(self, *args):
        for callback in tuple(self.callbacks):
            callback(*args)


class _Widget:
    def __init__(self, parent=None):
        self.parent = parent


class _Combo(_Widget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.items = []
        self.index = -1
        self.currentIndexChanged = _Signal()

    def addItem(self, text, data=None):
        self.items.append([text, data])
        if self.index < 0:
            self.index = 0

    def currentData(self):
        return self.items[self.index][1]

    def findData(self, value):
        return next((i for i, item in enumerate(self.items) if item[1] == value), -1)

    def setCurrentIndex(self, index):
        self.index = index
        self.currentIndexChanged.emit(index)

    def setItemText(self, index, text):
        self.items[index][0] = text


class _Label(_Widget):
    def __init__(self, text="", parent=None):
        super().__init__(parent)
        self.value = text

    def setText(self, value):
        self.value = value

    def text(self):
        return self.value

    def setWordWrap(self, unused):
        return None

    def setProperty(self, *unused):
        return None


class _Layout:
    def __init__(self, *unused):
        self.items = []

    def setContentsMargins(self, *unused):
        return None

    def setSpacing(self, *unused):
        return None

    def addWidget(self, widget, *unused):
        self.items.append(widget)

    def addLayout(self, layout, *unused):
        self.items.append(layout)


def _install_selector_qt():
    qt = types.ModuleType("aqt.qt")
    qt.QComboBox = _Combo
    qt.QHBoxLayout = _Layout
    qt.QLabel = _Label
    qt.QVBoxLayout = _Layout
    qt.QWidget = _Widget
    aqt = types.ModuleType("aqt")
    aqt.qt = qt
    sys.modules["aqt"] = aqt
    sys.modules["aqt.qt"] = qt


def _point(point_id, priority):
    return KnowledgePointPlan(
        knowledge_point_id=point_id,
        title="Grounded title",
        point_type="concept",
        learning_goal=LearningGoal.SYSTEMATIC_LEARNING,
        priority=priority,
        section_id="section",
        source_chunk_ids=("chunk-0000000000000001",),
        source_locations=(),
        recommended_template_id="concept",
        rationale_internal="test",
        coverage_status="planned",
        desired_card_count=1,
        optional_detail=None,
        confidence=0.8,
        reason_code="test_reason",
    )


def _plan():
    intent = LearningIntent(
        LearningGoal.SYSTEMATIC_LEARNING,
        ContentDepth.STANDARD,
    )
    return KnowledgePlan(
        plan_id="plan-0000000000000001",
        document_id="document",
        source="local",
        chunk_ids=("chunk-0000000000000001",),
        points=(
            _point("point-0000000000000001", KnowledgePointPriority.ESSENTIAL),
            _point("point-0000000000000002", KnowledgePointPriority.IMPORTANT),
        ),
        learning_intent=intent,
    )


class LearningIntentUIV016Tests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        _install_selector_qt()
        sys.modules.pop("ankiforge_ai.ui.learning_intent_selector", None)
        cls.selector_module = importlib.import_module(
            "ankiforge_ai.ui.learning_intent_selector"
        )

    def test_selector_owns_one_goal_choice_and_recommendation_never_locks_it(self):
        selector = self.selector_module.LearningIntentSelector(language="zh")
        self.assertEqual(selector.selected_goal(), LearningGoal.CORE_UNDERSTANDING)
        selector.set_recommendation(
            types.SimpleNamespace(
                intent=LearningIntent(LearningGoal.EXAM_REVIEW),
                reason_code="goal.exam_review",
                confidence="high",
            )
        )
        selector.goal_combo.setCurrentIndex(
            selector.goal_combo.findData(LearningGoal.DEEP_UNDERSTANDING.value)
        )
        self.assertEqual(selector.selected_goal(), LearningGoal.DEEP_UNDERSTANDING)
        self.assertNotIn("high", selector.recommendation_label.text())
        self.assertNotIn("exam_review", selector.recommendation_label.text())

    def test_plan_presenter_reports_only_translated_labels_and_counts(self):
        from ankiforge_ai.ui.learning_intent_presenter import (
            LearningPlanView,
            present_learning_plan,
        )

        plan = _plan()
        estimate = types.SimpleNamespace(
            estimated_card_min=3,
            estimated_card_max=6,
            estimated_call_min=2,
            estimated_call_max=7,
        )
        gap = KnowledgeGapAdjustment(plan, plan, (), self._empty_assessment())
        view = present_learning_plan(
            plan,
            estimate,
            language="zh",
            deck_style_profile=DeckStyleProfile(),
            gap_adjustment=gap,
        )
        self.assertIsInstance(view, LearningPlanView)
        self.assertEqual(
            tuple(view.__dataclass_fields__),
            (
                "goal_label",
                "depth_label",
                "essential_count",
                "important_count",
                "candidate_range",
                "call_range",
                "deck_style_summary",
                "gap_summary",
            ),
        )
        self.assertEqual((view.goal_label, view.depth_label), ("系统学习", "标准"))
        self.assertEqual((view.essential_count, view.important_count), (1, 1))
        rendered = repr(view)
        for forbidden in ("systematic_learning", "standard", "confidence", "score"):
            self.assertNotIn(forbidden, rendered)

    def test_panel_source_keeps_goal_visible_and_depth_in_disclosure(self):
        source = (Path(__file__).parents[1] / "ankiforge_ai" / "ui" / "card_maker_panel.py").read_text(encoding="utf-8")
        build = self._function_source(source, "_build_generation_section")
        self.assertLess(build.index("LearningIntentSelector"), build.index("generation_settings_container"))
        self.assertGreater(build.index("content_depth_combo"), build.index("generation_settings_container"))
        for forbidden in ("provider_combo", "model_input", "api_key_input"):
            self.assertNotIn(forbidden, build)

    @staticmethod
    def _empty_assessment():
        from ankiforge_ai.intelligence.knowledge_gap import KnowledgeGapAssessment

        return KnowledgeGapAssessment()

    @staticmethod
    def _function_source(source, name):
        node = next(
            item
            for item in ast.walk(ast.parse(source))
            if isinstance(item, ast.FunctionDef) and item.name == name
        )
        return ast.get_source_segment(source, node) or ""


if __name__ == "__main__":
    unittest.main()
