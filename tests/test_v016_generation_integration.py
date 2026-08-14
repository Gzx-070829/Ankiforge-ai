import ast
import importlib
import sys
import types
import unittest
from pathlib import Path


class _Fake:
    def __init__(self, *unused, **kwargs):
        self.cleared = False
        self._text = kwargs.get("text", "")
    def clear(self): self.cleared = True; self._text = ""
    def setAttribute(self, *unused): return None
    def setWindowTitle(self, *unused): return None
    def setMinimumWidth(self, *unused): return None
    def setWordWrap(self, *unused): return None
    def setProperty(self, *unused): return None
    def setText(self, value): self._text = value
    def text(self): return self._text


class _Dialog(_Fake):
    class DialogCode:
        Accepted = 1
        Rejected = 0
    def reject(self): self.rejected = True
    def accept(self): self.accepted = True


class _Combo(_Fake):
    def __init__(self, *unused, **kwargs): super().__init__(*unused, **kwargs); self.items=[]; self.index=0
    def addItem(self, text, data=None): self.items.append((text, data))
    def currentData(self): return self.items[self.index][1] if self.items else None


class _Check(_Fake):
    def __init__(self, *unused, **kwargs): super().__init__(*unused, **kwargs); self.checked=False
    def isChecked(self): return self.checked


class _Layout(_Fake):
    def addWidget(self, *unused): return None
    def addLayout(self, *unused): return None
    def addRow(self, *unused): return None
    def addStretch(self, *unused): return None


def _install_gap_qt():
    qt = types.ModuleType("aqt.qt")
    qt.QDialog = _Dialog
    qt.QComboBox = _Combo
    qt.QCheckBox = _Check
    qt.QFormLayout = _Layout
    qt.QHBoxLayout = _Layout
    qt.QLabel = _Fake
    qt.QLineEdit = _Fake
    qt.QPushButton = _Fake
    qt.QVBoxLayout = _Layout
    qt.Qt = types.SimpleNamespace(WidgetAttribute=types.SimpleNamespace(WA_DeleteOnClose=1))
    aqt = types.ModuleType("aqt")
    aqt.qt = qt
    sys.modules["aqt"] = aqt
    sys.modules["aqt.qt"] = qt


class _Answer:
    def __init__(self): self.value = "private diagnostic answer"
    def clear(self): self.value = ""


class V016GenerationIntegrationTests(unittest.TestCase):
    def test_imported_candidate_identity_survives_edit_copy_restore_and_removal(self):
        from ankiforge_ai.ui.beginner_flow_models import (
            BeginnerAICardDraft,
            BeginnerFlowSession,
        )

        session = BeginnerFlowSession()
        session.update_material("Grounded material for an imported candidate.")
        draft = BeginnerAICardDraft(
            id="universal-1",
            front="What is grounded?",
            back="The original grounded answer.",
            source_excerpt="Grounded material",
            source_candidate_id="card-0000000000000001",
            knowledge_point_id="point-0000000000000001",
        )
        session.apply_ai_candidate_card_drafts((draft,))
        candidate_id = "candidate-card-0000000000000001"
        session.replace_candidate_content(
            candidate_id,
            "What remains grounded?",
            "The edited grounded answer.",
        )
        edited = session.ai_candidate_card_drafts[0]
        self.assertEqual(edited.back, "The edited grounded answer.")
        self.assertEqual(edited.source_candidate_id, draft.source_candidate_id)
        self.assertEqual(edited.knowledge_point_id, draft.knowledge_point_id)

        copied_id = session.copy_candidate(candidate_id)
        self.assertEqual(len(session.ai_candidate_card_drafts), 2)
        copied = session.ai_candidate_card_drafts[1]
        self.assertEqual(copied.source_candidate_id, copied_id.removeprefix("candidate-"))
        self.assertEqual(copied.knowledge_point_id, draft.knowledge_point_id)
        session.restore_candidate_content(candidate_id)
        restored = session.ai_candidate_card_drafts[0]
        self.assertEqual(restored.back, "The original grounded answer.")
        self.assertEqual(restored.source_candidate_id, draft.source_candidate_id)

        blocked_session = BeginnerFlowSession()
        blocked_session.update_material("Grounded material for blocked removal.")
        blocked_session.apply_ai_candidate_card_drafts((
            BeginnerAICardDraft(
                id="universal-2",
                front="",
                back="Answer",
                source_excerpt="Grounded material",
                source_candidate_id="card-0000000000000002",
                knowledge_point_id="point-0000000000000002",
            ),
        ))
        self.assertEqual(blocked_session.discard_blocking_candidates(), 1)
        self.assertEqual(blocked_session.ai_candidate_card_drafts, ())

    @classmethod
    def setUpClass(cls):
        _install_gap_qt()
        sys.modules.pop("ankiforge_ai.ui.knowledge_gap_dialog", None)
        cls.gap_module = importlib.import_module("ankiforge_ai.ui.knowledge_gap_dialog")

    def test_gap_dialog_contract_is_session_only_statuses_and_clears_answers(self):
        source = (Path(__file__).parents[1] / "ankiforge_ai" / "ui" / "knowledge_gap_dialog.py").read_text(encoding="utf-8")
        rendered = source.casefold()
        self.assertIn("本次自评只用于当前制卡，不会保存，也不会测量你的客观能力", source)
        self.assertIn("Use my answers", source)
        self.assertIn("Skip and generate", source)
        self.assertNotIn("provider", rendered)

        dialog = object.__new__(self.gap_module.KnowledgeGapDialog)
        answer_one, answer_two = _Answer(), _Answer()
        dialog._short_answer_inputs = [answer_one, answer_two]
        dialog._clear_short_answers()
        self.assertEqual((answer_one.value, answer_two.value), ("", ""))

    def test_gap_question_rows_are_bounded_three_to_five_and_close_paths_clear(self):
        source = (Path(__file__).parents[1] / "ankiforge_ai" / "ui" / "knowledge_gap_dialog.py").read_text(encoding="utf-8")
        tree = ast.parse(source)
        values = {
            node.value for node in ast.walk(tree)
            if isinstance(node, ast.Constant) and isinstance(node.value, int)
        }
        self.assertIn(3, values)
        self.assertIn(5, values)
        for method in ("closeEvent", "reject"):
            body = self._function_source(source, method)
            self.assertIn("_clear_short_answers", body)

    def test_panel_freezes_intent_style_gap_and_uses_plan_override_only_for_imports(self):
        source = (Path(__file__).parents[1] / "ankiforge_ai" / "ui" / "card_maker_panel.py").read_text(encoding="utf-8")
        generate = self._function_source(source, "_generate_cards")
        prepare = self._function_source(source, "_prepare_intelligent_generation_run")
        self.assertIn("generation_settings = self._current_generation_settings()", generate)
        self.assertIn("deck_style_profile", generate)
        self.assertIn("build_imported_knowledge_plan", prepare)
        self.assertIn("build_diagnostic_questions", prepare)
        self.assertIn("plan_override=", prepare)
        self.assertIn("gap_assessment=", prepare)
        self.assertIn("deck_style_profile=", prepare)
        self.assertIn("deck_style_profile=", self._function_source(source, "_start_intelligent_generation"))
        self.assertIn("deck_style_profile=", self._function_source(source, "_generate_cards"))

    def test_review_context_uses_candidate_ids_and_never_renders_internal_scores(self):
        source = (Path(__file__).parents[1] / "ankiforge_ai" / "ui" / "card_maker_panel.py").read_text(encoding="utf-8")
        render = self._function_source(source, "_render_cards")
        completion = self._function_source(source, "_handle_intelligent_generation_completion")
        self.assertIn("_review_context_by_candidate_id", completion)
        self.assertIn("_review_context_by_candidate_id.get(card.id)", render)
        for forbidden in ("confidence", "critic_score", "diagnostic_answer"):
            self.assertNotIn(forbidden, render)

    def test_copy_inherits_review_context_and_paste_transition_clears_gap_state(self):
        source = (Path(__file__).parents[1] / "ankiforge_ai" / "ui" / "card_maker_panel.py").read_text(encoding="utf-8")
        copy_card = self._function_source(source, "_copy_card")
        availability = self._function_source(
            source, "_update_optional_guidance_availability"
        )
        self.assertIn("self._review_context_by_candidate_id[copied_id]", copy_card)
        self.assertIn("self._knowledge_gap_assessment = None", availability)
        self.assertIn("self._knowledge_gap_adjustment = None", availability)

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
