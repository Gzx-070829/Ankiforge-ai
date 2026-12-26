import ast
import importlib
import json
import sys
import types
import unittest
from dataclasses import FrozenInstanceError, replace
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

import ankiforge_ai


class _Signal:
    def __init__(self):
        self.callbacks = []

    def connect(self, callback):
        self.callbacks.append(callback)

    def emit(self, *args):
        for callback in tuple(self.callbacks):
            callback(*args)


class _QtNamespace(int):
    def __new__(cls):
        return int.__new__(cls, 0)

    def __getattr__(self, _name):
        return self

    def __call__(self, *unused, **kwargs):
        return self

    def __or__(self, _other):
        return self


class _Fake:
    instances = []

    def __init__(self, *unused, **kwargs):
        self.cleared = False
        self._text = (
            unused[0]
            if unused and isinstance(unused[0], str)
            else kwargs.get("text", "")
        )
        self.clicked = _Signal()
        self.toggled = _Signal()
        self.currentIndexChanged = _Signal()
        self.textChanged = _Signal()
        self.checked = False
        self.visible = True
        self.enabled = True
        self.properties = {}
        type(self).instances.append(self)
    def clear(self): self.cleared = True; self._text = ""
    def setAttribute(self, *unused): return None
    def setWindowTitle(self, *unused): return None
    def setMinimumWidth(self, *unused): return None
    def setWordWrap(self, *unused): return None
    def setProperty(self, name, value): self.properties[name] = value
    def setText(self, value): self._text = value
    def text(self): return self._text
    def setPlaceholderText(self, *unused): return None
    def setVisible(self, visible): self.visible = bool(visible)
    def setEnabled(self, enabled): self.enabled = bool(enabled)
    def setChecked(self, checked): self.checked = bool(checked)
    def isChecked(self): return self.checked
    def blockSignals(self, *unused): return None
    def __getattr__(self, name):
        if name in {
            "accepted", "rejected", "destroyed", "finished", "triggered",
        }:
            signal = _Signal()
            setattr(self, name, signal)
            return signal
        return lambda *unused, **kwargs: None


class _Dialog(_Fake):
    class DialogCode:
        Accepted = 1
        Rejected = 0
    def reject(self): self.rejected = True; self.deleted = True
    def accept(self): self.accepted = True; self.deleted = True


class _Combo(_Fake):
    def __init__(self, *unused, **kwargs): super().__init__(*unused, **kwargs); self.items=[]; self.index=0
    def addItem(self, text, data=None): self.items.append((text, data))
    def currentData(self): return self.items[self.index][1] if self.items else None


class _Check(_Fake):
    pass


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
    qt.QWidget = _Fake
    qt.QFrame = _Fake
    qt.QApplication = type(
        "QApplication",
        (_Fake,),
        {
            "instance": staticmethod(lambda: None),
            "activeModalWidget": staticmethod(lambda: None),
        },
    )
    qt.pyqtSignal = lambda *unused, **kwargs: _Signal()
    qt.Qt = _QtNamespace()

    def module_getattr(name):
        if name.startswith("__"):
            raise AttributeError(name)
        return _Fake

    qt.__getattr__ = module_getattr
    aqt = types.ModuleType("aqt")
    aqt.mw = None
    aqt.qt = qt
    sys.modules["aqt"] = aqt
    sys.modules["aqt.qt"] = qt


class _Answer:
    def __init__(self): self.value = "private diagnostic answer"
    def clear(self): self.value = ""


class _ValueControl:
    def __init__(self, value):
        self.value = value

    def currentData(self):
        return self.value


class _Toggle(_Fake):
    def __init__(self, checked=False):
        super().__init__()
        self.checked = checked


class _Label(_Fake):
    pass


class V016GenerationIntegrationTests(unittest.TestCase):
    def test_generation_settings_entry_opens_the_existing_modal(self):
        class _DialogSpy:
            def __init__(self):
                self.open_count = 0

            def open(self):
                self.open_count += 1
                return 1

        dialog = _DialogSpy()
        panel = SimpleNamespace(generation_settings_dialog=dialog)

        result = self.panel_module.CardMakerPanel._open_generation_settings(
            panel
        )

        self.assertEqual(result, 1)
        self.assertEqual(dialog.open_count, 1)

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
        sys.modules.pop("ankiforge_ai.ui.card_maker_panel", None)
        cls.gap_module = importlib.import_module("ankiforge_ai.ui.knowledge_gap_dialog")
        cls.panel_module = importlib.import_module("ankiforge_ai.ui.card_maker_panel")

    @staticmethod
    def _worker_result():
        from ankiforge_ai.ui.document_import_queue import DocumentImportWorkerResult
        from tests.pipeline.test_knowledge_plan_goals import _matrix_fixture

        document, chunks, analysis = _matrix_fixture()
        return DocumentImportWorkerResult(
            document=document,
            file_type="markdown",
            importer_name="fixture",
            analysis=analysis,
            chunks=chunks,
        )

    def test_public_accept_captures_immutable_statuses_and_clears_answers(self):
        from ankiforge_ai.intelligence.knowledge_gap import (
            DiagnosticQuestion,
            KnowledgeStatus,
        )

        holder_type = getattr(self.gap_module, "KnowledgeGapResultHolder", None)
        self.assertIsNotNone(holder_type)
        holder = holder_type()
        questions = tuple(
            DiagnosticQuestion(
                question_id=f"gap-{index:02d}-12345678",
                knowledge_point_id=f"point-{index:016x}",
                prompt=f"Grounded question {index}?",
                source_label="material.md",
            )
            for index in range(1, 4)
        )
        dialog = self.gap_module.KnowledgeGapDialog(
            questions,
            language="en",
            outcome_holder=holder,
        )
        dialog._status_combos[0].index = 1
        dialog._short_answer_inputs[0].setText("private answer")
        dialog.include_mastered_checkbox.checked = True

        dialog.accept()

        outcome = holder.outcome
        self.assertEqual(
            outcome.assessment.statuses,
            ((questions[0].knowledge_point_id, KnowledgeStatus.MASTERED),),
        )
        self.assertTrue(outcome.include_mastered)
        self.assertTrue(dialog.accepted)
        self.assertTrue(all(widget.text() == "" for widget in dialog._short_answer_inputs))
        with self.assertRaises(FrozenInstanceError):
            outcome.include_mastered = False

    def test_gap_dialog_shows_every_available_one_or_two_question_preview(self):
        from ankiforge_ai.intelligence.knowledge_gap import DiagnosticQuestion

        questions = tuple(
            DiagnosticQuestion(
                question_id=f"gap-{index:02d}-12345678",
                knowledge_point_id=f"point-{index:016x}",
                prompt=f"Grounded question {index}?",
                source_label="material.md",
            )
            for index in range(1, 3)
        )

        for count in (1, 2):
            with self.subTest(count=count):
                try:
                    dialog = self.gap_module.KnowledgeGapDialog(
                        questions[:count],
                        language="en",
                    )
                except ValueError as exc:
                    self.fail(f"small preview was rejected: {exc}")
                self.assertEqual(len(dialog._questions), count)
                self.assertEqual(len(dialog._status_combos), count)

    def test_dialog_use_button_calls_public_accept_path(self):
        from ankiforge_ai.intelligence.knowledge_gap import DiagnosticQuestion

        holder_type = getattr(self.gap_module, "KnowledgeGapResultHolder", None)
        self.assertIsNotNone(holder_type)
        holder = holder_type()
        questions = tuple(
            DiagnosticQuestion(
                question_id=f"gap-{index:02d}-87654321",
                knowledge_point_id=f"point-{index + 10:016x}",
                prompt=f"Question {index}?",
                source_label="material.md",
            )
            for index in range(1, 4)
        )
        before = len(_Fake.instances)
        dialog = self.gap_module.KnowledgeGapDialog(
            questions,
            language="en",
            outcome_holder=holder,
        )
        created = _Fake.instances[before:]
        use_button = next(widget for widget in created if widget.text() == "Use my answers")

        self.assertEqual(use_button.clicked.callbacks[0].__name__, "accept")
        use_button.clicked.emit()
        self.assertTrue(dialog.accepted)

    def test_panel_consumes_gap_holder_after_delete_on_close_without_wrapper_access(self):
        from ankiforge_ai.intelligence import (
            IntelligenceLevel,
            KnowledgeStatus,
            learning_intent_from_settings,
        )
        from ankiforge_ai.intelligence.knowledge_gap import KnowledgeGapAssessment
        from ankiforge_ai.pipeline.generation_settings import GenerationSettings
        from ankiforge_ai.ui.universal_document_generation_adapter import (
            build_imported_knowledge_plan,
        )

        result = self._worker_result()
        settings = GenerationSettings(card_mode="auto", card_count="fewer")
        original_plan = build_imported_knowledge_plan(
            (result,),
            learning_intent=learning_intent_from_settings(settings),
        )
        mastered_id = original_plan.points[0].point_id

        class DeletedDialog:
            def __init__(self, questions, *, outcome_holder, **unused):
                self.questions = questions
                self.outcome_holder = outcome_holder
                self.deleted = False

            def exec(self):
                self.outcome_holder.capture(
                    KnowledgeGapAssessment(((mastered_id, KnowledgeStatus.MASTERED),)),
                    include_mastered=False,
                )
                self.deleted = True
                return 1

            def assessment(self):
                raise AssertionError("deleted dialog wrapper was accessed")

            def include_mastered(self):
                raise AssertionError("deleted dialog wrapper was accessed")

        panel = object.__new__(self.panel_module.CardMakerPanel)
        panel._document_import_queue = SimpleNamespace(successful_results=(result,))
        panel.knowledge_gap_btn = _Toggle(True)
        panel.knowledge_gap_help_label = _Label()
        panel.language = "en"
        panel._next_intelligence_request_id = 0
        panel._knowledge_gap_assessment = None
        panel._knowledge_gap_adjustment = None
        panel._current_intelligence_level = lambda: IntelligenceLevel.FAST
        panel._update_learning_plan_preview = lambda: None
        panel._set_generation_message = lambda *_unused: None

        with mock.patch.object(
            self.panel_module,
            "KnowledgeGapDialog",
            DeletedDialog,
        ):
            run = panel._prepare_intelligent_generation_run(
                settings,
                deck_style_profile=self.panel_module.DeckStyleProfile(),
            )

        self.assertIsNotNone(run)
        adjusted = {point.point_id: point for point in run.plan.points}
        self.assertEqual(adjusted[mastered_id].desired_card_count, 0)
        self.assertEqual(
            dict(run.settings_snapshot["gap_status_by_point_id"]),
            {mastered_id: "mastered"},
        )

    def test_panel_uses_small_gap_previews_and_only_falls_back_when_none_exist(self):
        from ankiforge_ai.intelligence import (
            IntelligenceLevel,
            learning_intent_from_settings,
        )
        from ankiforge_ai.intelligence.knowledge_gap import KnowledgeGapAssessment
        from ankiforge_ai.pipeline.generation_settings import GenerationSettings
        from ankiforge_ai.ui.universal_document_generation_adapter import (
            build_imported_knowledge_plan,
        )

        result = self._worker_result()
        settings = GenerationSettings(card_mode="auto", card_count="fewer")
        original_plan = build_imported_knowledge_plan(
            (result,),
            learning_intent=learning_intent_from_settings(settings),
        )
        seen_question_counts = []

        class SmallPreviewDialog:
            def __init__(self, questions, *, outcome_holder, **unused):
                seen_question_counts.append(len(questions))
                self.outcome_holder = outcome_holder

            def exec(self):
                self.outcome_holder.capture(
                    KnowledgeGapAssessment(),
                    include_mastered=False,
                )
                return 1

        for count in (1, 2):
            panel = object.__new__(self.panel_module.CardMakerPanel)
            panel._document_import_queue = SimpleNamespace(
                successful_results=(result,)
            )
            panel.knowledge_gap_btn = _Toggle(True)
            panel.knowledge_gap_help_label = _Label()
            panel.language = "en"
            panel._next_intelligence_request_id = 0
            panel._knowledge_gap_assessment = None
            panel._knowledge_gap_adjustment = None
            panel._current_intelligence_level = lambda: IntelligenceLevel.FAST
            panel._update_learning_plan_preview = lambda: None
            panel._set_generation_message = lambda *_unused: None
            small_plan = replace(original_plan, points=original_plan.points[:count])

            with mock.patch.object(
                self.panel_module,
                "build_imported_knowledge_plan",
                return_value=small_plan,
            ), mock.patch.object(
                self.panel_module,
                "KnowledgeGapDialog",
                SmallPreviewDialog,
            ):
                run = panel._prepare_intelligent_generation_run(
                    settings,
                    deck_style_profile=self.panel_module.DeckStyleProfile(),
                )

            self.assertIsNotNone(run)
            self.assertEqual(run.call_budget.call_count, 0)

        self.assertEqual(seen_question_counts, [1, 2])

        fallback_panel = object.__new__(self.panel_module.CardMakerPanel)
        fallback_panel._document_import_queue = SimpleNamespace(
            successful_results=(result,)
        )
        fallback_panel.knowledge_gap_btn = _Toggle(True)
        fallback_panel.knowledge_gap_help_label = _Label()
        fallback_panel.language = "en"
        fallback_panel._next_intelligence_request_id = 0
        fallback_panel._knowledge_gap_assessment = None
        fallback_panel._knowledge_gap_adjustment = None
        fallback_panel._current_intelligence_level = lambda: IntelligenceLevel.FAST
        fallback_panel._update_learning_plan_preview = lambda: None
        fallback_panel._set_generation_message = lambda *_unused: None
        with mock.patch.object(
            self.panel_module,
            "build_diagnostic_questions",
            return_value=(),
        ), mock.patch.object(
            self.panel_module,
            "KnowledgeGapDialog",
            side_effect=AssertionError("empty preview must not open a dialog"),
        ):
            fallback_run = fallback_panel._prepare_intelligent_generation_run(
                settings,
                deck_style_profile=self.panel_module.DeckStyleProfile(),
            )

        self.assertIsNotNone(fallback_run)
        self.assertEqual(fallback_run.call_budget.call_count, 0)
        self.assertTrue(fallback_panel.knowledge_gap_help_label.text())

    def test_gap_dialog_contract_is_session_only_statuses_and_clears_answers(self):
        source = (Path(__file__).parents[2] / "ankiforge_ai" / "ui" / "knowledge_gap_dialog.py").read_text(encoding="utf-8")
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

    def test_adjusted_plan_operatively_bounds_fake_provider_points_and_quota(self):
        from ankiforge_ai.intelligence import (
            IntelligenceLevel,
            KnowledgeStatus,
            apply_knowledge_gap_assessment,
            learning_intent_from_settings,
        )
        from ankiforge_ai.intelligence.knowledge_gap import KnowledgeGapAssessment
        from ankiforge_ai.pipeline.generation_settings import GenerationSettings
        from ankiforge_ai.ui.beginner_ai_card_drafts import (
            BeginnerAIProviderRuntimeSettings,
        )
        from ankiforge_ai.ui.universal_document_generation_adapter import (
            BoundedProviderGenerationAdapter,
            build_imported_generation_run,
            build_imported_knowledge_plan,
        )
        from ankiforge_ai.workbench.generation_lifecycle import (
            execute_generation_lifecycle,
        )

        result = self._worker_result()
        settings = GenerationSettings(card_mode="auto", card_count="fewer")
        intent = learning_intent_from_settings(settings)
        local_plan = build_imported_knowledge_plan(
            (result,),
            learning_intent=intent,
        )
        self.assertGreaterEqual(len(local_plan.points), 3)
        shared_chunk = local_plan.chunk_ids[0]
        desired = (1, 2, 1)
        base_plan = replace(
            local_plan,
            points=tuple(
                replace(
                    point,
                    source_chunk_ids=(shared_chunk,),
                    desired_card_count=(desired[index] if index < 3 else 0),
                )
                for index, point in enumerate(local_plan.points)
            ),
        )
        original_snapshot = replace(base_plan)
        mastered_id = base_plan.points[0].point_id
        assessment = KnowledgeGapAssessment.for_plan(
            base_plan,
            ((mastered_id, KnowledgeStatus.MASTERED),),
        )
        adjusted = apply_knowledge_gap_assessment(base_plan, assessment)
        skipped = apply_knowledge_gap_assessment(base_plan, None)
        self.assertIs(skipped.adjusted_plan, base_plan)

        runtime = BeginnerAIProviderRuntimeSettings(
            provider_name="Fake",
            base_url="https://provider.invalid/v1",
            model="fake-model",
            api_key="session-secret",
        )

        def execute(plan, gap_assessment, request_id):
            provider_requests = []

            class FakeProvider:
                def complete_json(self, **kwargs):
                    self.assert_no_planner(kwargs["purpose"])
                    request = json.loads(kwargs["user_prompt"])
                    provider_requests.append(request)
                    cards = []
                    for point in request["points"]:
                        for card_index in range(
                            point.get("desired_card_count", 1)
                        ):
                            cards.append({
                                "point_id": point["point_id"],
                                "front": f"Question {card_index}: {point['title']}?",
                                "back": point["evidence"],
                                "source_excerpt": point["evidence"],
                            })
                    return {"cards": cards}

                @staticmethod
                def assert_no_planner(purpose):
                    if purpose != "generate":
                        raise AssertionError(f"unexpected purpose: {purpose}")

            client = FakeProvider()
            run = build_imported_generation_run(
                (result,),
                generation_settings=settings,
                level=IntelligenceLevel.FAST,
                request_id=request_id,
                learning_intent=intent,
                plan_override=plan,
                gap_assessment=gap_assessment,
            )
            adapter = BoundedProviderGenerationAdapter(
                runtime_settings=runtime,
                generation_settings=settings,
                provider_client_factory=lambda: client,
            )
            completion = execute_generation_lifecycle(
                run,
                planner_callback=None,
                generator_callback=adapter,
                critic_callback=None,
            )
            return provider_requests, completion.run

        skipped_requests, skipped_run = execute(
            skipped.adjusted_plan,
            None,
            1,
        )
        adjusted_requests, adjusted_run = execute(
            adjusted.adjusted_plan,
            assessment,
            2,
        )

        skipped_points = {
            point["point_id"]: point.get("desired_card_count")
            for request in skipped_requests
            for point in request["points"]
        }
        adjusted_points = {
            point["point_id"]: point.get("desired_card_count")
            for request in adjusted_requests
            for point in request["points"]
        }
        self.assertEqual(skipped_points[mastered_id], 1)
        self.assertNotIn(mastered_id, adjusted_points)
        self.assertEqual(sum(adjusted_points.values()), 3)
        self.assertEqual(
            sum(request["max_cards"] for request in adjusted_requests),
            3,
        )
        self.assertEqual(len(adjusted_requests), len(skipped_requests))
        self.assertEqual(len(adjusted_requests), 1)
        self.assertTrue(all(
            point["priority"] in {"essential", "important", "optional"}
            for request in adjusted_requests
            for point in request["points"]
        ))
        self.assertNotIn(
            mastered_id,
            {card["point_id"] for card in adjusted_run.cards},
        )
        self.assertIn(
            mastered_id,
            {card["point_id"] for card in skipped_run.cards},
        )
        self.assertEqual(base_plan, original_snapshot)

    def test_standard_and_deep_planner_payload_excludes_zero_quota_points(self):
        from ankiforge_ai.intelligence import (
            IntelligenceLevel,
            learning_intent_from_settings,
        )
        from ankiforge_ai.pipeline.generation_settings import GenerationSettings
        from ankiforge_ai.ui.beginner_ai_card_drafts import (
            BeginnerAIProviderRuntimeSettings,
        )
        from ankiforge_ai.ui.universal_document_generation_adapter import (
            BoundedProviderGenerationAdapter,
            build_imported_generation_run,
            build_imported_knowledge_plan,
        )
        from ankiforge_ai.workbench.generation_lifecycle import (
            execute_generation_lifecycle,
        )

        result = self._worker_result()
        settings = GenerationSettings(card_mode="auto", card_count="fewer")
        intent = learning_intent_from_settings(settings)
        local_plan = build_imported_knowledge_plan(
            (result,),
            learning_intent=intent,
        )
        desired_counts = (0, 2, 1)
        adjusted_plan = replace(
            local_plan,
            points=tuple(
                replace(
                    point,
                    desired_card_count=(
                        desired_counts[index] if index < 3 else 0
                    ),
                )
                for index, point in enumerate(local_plan.points)
            ),
        )
        expected = {
            point.point_id: point.desired_card_count
            for point in adjusted_plan.points
            if point.desired_card_count > 0
        }
        zero_ids = {
            point.point_id
            for point in adjusted_plan.points
            if point.desired_card_count == 0
        }
        runtime = BeginnerAIProviderRuntimeSettings(
            provider_name="Fake",
            base_url="https://provider.invalid/v1",
            model="fake-model",
            api_key="session-secret",
        )

        for request_id, level in enumerate(
            (IntelligenceLevel.STANDARD, IntelligenceLevel.DEEP),
            start=20,
        ):
            with self.subTest(level=level.value):
                provider_calls = []

                class FakeProvider:
                    def complete_json(self, **kwargs):
                        request = json.loads(kwargs["user_prompt"])
                        provider_calls.append((kwargs["purpose"], request))
                        if kwargs["purpose"] == "planner":
                            requested_ids = [
                                point["point_id"]
                                for point in request["points"]
                            ]
                            return {
                                "point_ids": (
                                    [next(iter(zero_ids)), *requested_ids]
                                    if level is IntelligenceLevel.DEEP
                                    else requested_ids
                                )
                            }
                        if kwargs["purpose"] == "generate":
                            return {"cards": []}
                        raise AssertionError(
                            f"unexpected purpose: {kwargs['purpose']}"
                        )

                client = FakeProvider()
                run = build_imported_generation_run(
                    (result,),
                    generation_settings=settings,
                    level=level,
                    request_id=request_id,
                    learning_intent=intent,
                    plan_override=adjusted_plan,
                )
                adapter = BoundedProviderGenerationAdapter(
                    runtime_settings=runtime,
                    generation_settings=settings,
                    provider_client_factory=lambda: client,
                )
                completed = execute_generation_lifecycle(
                    run,
                    planner_callback=adapter.planner_callback,
                    generator_callback=adapter,
                    critic_callback=adapter.critic_callback,
                    supplement_callback=None,
                ).run

                planner_request = next(
                    request
                    for purpose, request in provider_calls
                    if purpose == "planner"
                )
                planner_points = {
                    point["point_id"]: point.get("desired_card_count")
                    for point in planner_request["points"]
                }
                self.assertEqual(planner_points, expected)
                self.assertTrue(all(
                    point["priority"] in {
                        "essential", "important", "optional",
                    }
                    for point in planner_request["points"]
                ))
                generated_ids = {
                    point["point_id"]
                    for purpose, request in provider_calls
                    if purpose == "generate"
                    for point in request["points"]
                }
                self.assertFalse(generated_ids & zero_ids)
                self.assertEqual(completed.plan.points, adjusted_plan.points)

    def test_standard_and_deep_all_zero_plan_completes_without_provider_or_reservation(self):
        from ankiforge_ai.intelligence import (
            CoverageStatus,
            IntelligenceLevel,
            learning_intent_from_settings,
        )
        from ankiforge_ai.pipeline.generation_settings import GenerationSettings
        from ankiforge_ai.ui.beginner_ai_card_drafts import (
            BeginnerAIProviderRuntimeSettings,
        )
        from ankiforge_ai.ui.universal_document_generation_adapter import (
            BoundedProviderGenerationAdapter,
            build_imported_generation_run,
            build_imported_knowledge_plan,
        )
        from ankiforge_ai.workbench.generation_lifecycle import (
            execute_generation_lifecycle,
        )

        result = self._worker_result()
        settings = GenerationSettings(card_mode="auto", card_count="fewer")
        intent = learning_intent_from_settings(settings)
        local_plan = build_imported_knowledge_plan(
            (result,),
            learning_intent=intent,
        )
        all_zero_plan = replace(
            local_plan,
            points=tuple(
                replace(point, desired_card_count=0)
                for point in local_plan.points
            ),
        )
        runtime = BeginnerAIProviderRuntimeSettings(
            provider_name="Fake",
            base_url="https://provider.invalid/v1",
            model="fake-model",
            api_key="session-secret",
        )

        for request_id, level in enumerate(
            (IntelligenceLevel.STANDARD, IntelligenceLevel.DEEP),
            start=30,
        ):
            with self.subTest(level=level.value):
                provider_calls = []

                class FailingIfCalledProvider:
                    def complete_json(self, **kwargs):
                        provider_calls.append(kwargs["purpose"])
                        if kwargs["purpose"] == "planner":
                            request = json.loads(kwargs["user_prompt"])
                            return {
                                "point_ids": [
                                    point["point_id"]
                                    for point in request["points"]
                                ]
                            }
                        return {"cards": []}

                client = FailingIfCalledProvider()
                run = build_imported_generation_run(
                    (result,),
                    generation_settings=settings,
                    level=level,
                    request_id=request_id,
                    learning_intent=intent,
                    plan_override=all_zero_plan,
                )
                original_budget = run.call_budget
                adapter = BoundedProviderGenerationAdapter(
                    runtime_settings=runtime,
                    generation_settings=settings,
                    provider_client_factory=lambda: client,
                )

                completed = execute_generation_lifecycle(
                    run,
                    planner_callback=adapter.planner_callback,
                    generator_callback=adapter,
                    critic_callback=adapter.critic_callback,
                    supplement_callback=adapter.supplement_callback,
                ).run

                self.assertEqual(provider_calls, [])
                self.assertEqual(completed.call_budget, original_budget)
                self.assertEqual(completed.call_budget.reservations, ())
                self.assertEqual(completed.cards, ())
                self.assertEqual(completed.status.value, "completed")
                self.assertEqual(completed.stage.value, "completed")
                self.assertEqual(completed.plan.points, all_zero_plan.points)
                self.assertIsNotNone(completed.coverage_report)
                self.assertEqual(
                    len(completed.coverage_report.point_results),
                    len(all_zero_plan.points),
                )
                self.assertTrue(all(
                    result.status is CoverageStatus.PLANNED
                    for result in completed.coverage_report.point_results
                ))
                self.assertEqual(
                    completed.coverage_report.missing_high_priority_point_ids,
                    (),
                )
                self.assertFalse(
                    completed.coverage_report.supplement_recommended
                )

    def test_planner_reverse_order_reorders_only_positive_quota_slots(self):
        from ankiforge_ai.intelligence import (
            IntelligenceLevel,
            learning_intent_from_settings,
        )
        from ankiforge_ai.pipeline.generation_settings import GenerationSettings
        from ankiforge_ai.ui.beginner_ai_card_drafts import (
            BeginnerAIProviderRuntimeSettings,
        )
        from ankiforge_ai.ui.universal_document_generation_adapter import (
            BoundedProviderGenerationAdapter,
            build_imported_generation_run,
            build_imported_knowledge_plan,
        )
        from ankiforge_ai.workbench.generation_lifecycle import (
            execute_generation_lifecycle,
        )

        result = self._worker_result()
        settings = GenerationSettings(card_mode="auto", card_count="fewer")
        intent = learning_intent_from_settings(settings)
        local_plan = build_imported_knowledge_plan(
            (result,),
            learning_intent=intent,
        )
        adjusted_plan = replace(
            local_plan,
            points=tuple(
                replace(
                    point,
                    desired_card_count=(0 if index % 2 else 1),
                )
                for index, point in enumerate(local_plan.points)
            ),
        )
        original_ids = tuple(point.point_id for point in adjusted_plan.points)
        positive_ids = tuple(
            point.point_id
            for point in adjusted_plan.points
            if point.desired_card_count > 0
        )
        zero_slots = {
            index: point.point_id
            for index, point in enumerate(adjusted_plan.points)
            if point.desired_card_count == 0
        }
        provider_calls = []

        class ReversePlannerProvider:
            def complete_json(self, **kwargs):
                request = json.loads(kwargs["user_prompt"])
                provider_calls.append(kwargs["purpose"])
                if kwargs["purpose"] == "planner":
                    return {
                        "point_ids": list(reversed([
                            point["point_id"]
                            for point in request["points"]
                        ]))
                    }
                if kwargs["purpose"] == "generate":
                    return {"cards": []}
                raise AssertionError(kwargs["purpose"])

        adapter = BoundedProviderGenerationAdapter(
            runtime_settings=BeginnerAIProviderRuntimeSettings(
                provider_name="Fake",
                base_url="https://provider.invalid/v1",
                model="fake-model",
                api_key="session-secret",
            ),
            generation_settings=settings,
            provider_client_factory=ReversePlannerProvider,
        )
        run = build_imported_generation_run(
            (result,),
            generation_settings=settings,
            level=IntelligenceLevel.STANDARD,
            request_id=35,
            learning_intent=intent,
            plan_override=adjusted_plan,
        )

        completed = execute_generation_lifecycle(
            run,
            planner_callback=adapter.planner_callback,
            generator_callback=adapter,
            critic_callback=adapter.critic_callback,
            supplement_callback=None,
        ).run

        completed_ids = tuple(point.point_id for point in completed.plan.points)
        self.assertNotEqual(tuple(reversed(original_ids)), completed_ids)
        self.assertEqual(
            tuple(
                point.point_id
                for point in completed.plan.points
                if point.desired_card_count > 0
            ),
            tuple(reversed(positive_ids)),
        )
        for index, point_id in zero_slots.items():
            self.assertEqual(completed_ids[index], point_id)
            self.assertEqual(completed.plan.points[index].desired_card_count, 0)
        self.assertEqual(set(completed_ids), set(original_ids))
        self.assertEqual(provider_calls.count("planner"), 1)

    def test_panel_treats_completed_all_zero_run_as_successful_noop(self):
        from ankiforge_ai.intelligence import (
            IntelligenceLevel,
            learning_intent_from_settings,
        )
        from ankiforge_ai.pipeline.generation_settings import GenerationSettings
        from ankiforge_ai.ui.product_i18n import PRODUCT_COPY
        from ankiforge_ai.ui.universal_document_generation_adapter import (
            build_imported_generation_run,
            build_imported_knowledge_plan,
        )
        from ankiforge_ai.workbench.generation_lifecycle import (
            execute_generation_lifecycle,
        )

        result = self._worker_result()
        settings = GenerationSettings(card_mode="auto", card_count="fewer")
        intent = learning_intent_from_settings(settings)
        plan = build_imported_knowledge_plan(
            (result,),
            learning_intent=intent,
        )
        zero_plan = replace(
            plan,
            points=tuple(
                replace(point, desired_card_count=0)
                for point in plan.points
            ),
        )
        run = build_imported_generation_run(
            (result,),
            generation_settings=settings,
            level=IntelligenceLevel.STANDARD,
            request_id=36,
            learning_intent=intent,
            plan_override=zero_plan,
        )
        forbidden = lambda *_args, **_kwargs: (_ for _ in ()).throw(
            AssertionError("provider callback must not run")
        )
        completed = execute_generation_lifecycle(
            run,
            planner_callback=forbidden,
            generator_callback=forbidden,
            critic_callback=forbidden,
            supplement_callback=forbidden,
        ).run

        class Session:
            closed = False

            def __init__(self):
                self.errors = []
                self.successful_noops = 0
                self.candidate_card_previews = ()

            def record_document_intelligence_artifacts(self, **_kwargs):
                return None

            def record_ai_card_draft_error(self, *args):
                self.errors.append(args)

            def complete_ai_candidate_generation_without_cards(self):
                self.successful_noops += 1

        messages = []
        panel = object.__new__(self.panel_module.CardMakerPanel)
        panel._disposed = False
        panel.session = Session()
        panel._document_import_queue = SimpleNamespace(
            successful_results=(result,)
        )
        panel._current_intelligence_estimate_view = None
        panel._last_intelligence_run = None
        panel._review_context_by_candidate_id = {"stale": {}}
        panel._set_generation_message = (
            lambda key, **values: messages.append((key, values))
        )
        panel.generation_progress_label = _Label()
        panel.retry_failed_generation_btn = _Fake()
        panel._refresh_product_state = lambda: None
        panel._render_cards = lambda: None
        panel.language = "en"

        panel._handle_intelligent_generation_completion(
            SimpleNamespace(run=completed, error_code=None)
        )

        self.assertEqual(panel.session.errors, [])
        self.assertEqual(panel.session.successful_noops, 1)
        self.assertEqual(
            messages,
            [("knowledge_gap_no_cards_requested", {})],
        )
        self.assertEqual(panel._review_context_by_candidate_id, {})
        self.assertEqual(
            PRODUCT_COPY["zh"]["knowledge_gap_no_cards_requested"],
            "本次自评后无需生成卡片",
        )
        self.assertEqual(
            PRODUCT_COPY["en"]["knowledge_gap_no_cards_requested"],
            "No cards requested after this self-assessment.",
        )

    def test_multi_batch_quota_aggregation_and_exhausted_supplement_are_no_call(self):
        from ankiforge_ai.intelligence import (
            CallPurpose,
            GenerationStage,
            IntelligenceLevel,
            assess_generation_coverage,
            learning_intent_from_settings,
            reserve_run_call,
            start_chunk,
            succeed_chunk,
            transition_run,
        )
        from ankiforge_ai.pipeline.generation_settings import GenerationSettings
        from ankiforge_ai.ui.beginner_ai_card_drafts import (
            BeginnerAIProviderRuntimeSettings,
        )
        from ankiforge_ai.ui.universal_document_generation_adapter import (
            BoundedProviderGenerationAdapter,
            build_imported_generation_run,
            build_imported_knowledge_plan,
        )
        from ankiforge_ai.workbench.generation_lifecycle import (
            apply_coverage_supplement,
            execute_generation_lifecycle,
        )

        result = self._worker_result()
        settings = GenerationSettings(card_mode="auto", card_count="fewer")
        intent = learning_intent_from_settings(settings)
        local_plan = build_imported_knowledge_plan(
            (result,),
            learning_intent=intent,
        )
        desired_counts = (2, 1, 1, 1)
        quota_plan = replace(
            local_plan,
            points=tuple(
                replace(
                    point,
                    desired_card_count=(
                        desired_counts[index]
                        if index < len(desired_counts)
                        else 0
                    ),
                )
                for index, point in enumerate(local_plan.points)
            ),
        )
        runtime = BeginnerAIProviderRuntimeSettings(
            provider_name="Fake",
            base_url="https://provider.invalid/v1",
            model="fake-model",
            api_key="session-secret",
        )
        provider_calls = []

        class FakeProvider:
            def complete_json(self, **kwargs):
                request = json.loads(kwargs["user_prompt"])
                provider_calls.append((kwargs["purpose"], request))
                if kwargs["purpose"] == "planner":
                    return {
                        "point_ids": [
                            point["point_id"] for point in request["points"]
                        ]
                    }
                if kwargs["purpose"] == "generate":
                    cards = []
                    for point in request["points"]:
                        for index in range(point["desired_card_count"]):
                            cards.append({
                                "point_id": point["point_id"],
                                "front": f"Question {index}: {point['title']}?",
                                "back": point["evidence"],
                                "source_excerpt": point["evidence"],
                            })
                    return {"cards": cards}
                raise AssertionError(f"unexpected purpose: {kwargs['purpose']}")

        client = FakeProvider()
        run = build_imported_generation_run(
            (result,),
            generation_settings=settings,
            level=IntelligenceLevel.STANDARD,
            request_id=40,
            learning_intent=intent,
            plan_override=quota_plan,
        )
        adapter = BoundedProviderGenerationAdapter(
            runtime_settings=runtime,
            generation_settings=settings,
            provider_client_factory=lambda: client,
        )
        completed = execute_generation_lifecycle(
            run,
            planner_callback=adapter.planner_callback,
            generator_callback=adapter,
            critic_callback=None,
            supplement_callback=None,
        ).run
        generation_requests = [
            request
            for purpose, request in provider_calls
            if purpose == "generate"
        ]
        self.assertGreater(len(generation_requests), 1)
        self.assertEqual(
            sum(request["max_cards"] for request in generation_requests),
            5,
        )
        self.assertEqual(len(completed.cards), 5)

        exhausted_plan = replace(
            quota_plan,
            points=(
                replace(quota_plan.points[0], desired_card_count=1),
                *(replace(point, desired_card_count=0) for point in quota_plan.points[1:]),
            ),
        )
        exhausted_run = build_imported_generation_run(
            (result,),
            generation_settings=settings,
            level=IntelligenceLevel.DEEP,
            request_id=41,
            learning_intent=intent,
            plan_override=exhausted_plan,
        )
        exhausted_run = transition_run(exhausted_run, GenerationStage.PLANNING)
        exhausted_run = transition_run(exhausted_run, GenerationStage.GENERATING)
        exhausted_run = reserve_run_call(exhausted_run, CallPurpose.GENERATE)
        exhausted_point = exhausted_plan.points[0]
        candidate_id = "card-feedfacefeedface"
        exhausted_card = {
            "candidate_id": candidate_id,
            "point_id": exhausted_point.point_id,
            "section_id": exhausted_point.section_id,
            "front": "Grounded question?",
            "back": "Grounded answer.",
            "source_excerpt": "Grounded",
            "recommended_template": exhausted_point.recommended_template,
        }
        for chunk in exhausted_run.chunks:
            exhausted_run = start_chunk(exhausted_run, chunk.chunk_id)
            exhausted_run = succeed_chunk(
                exhausted_run,
                chunk.chunk_id,
                (exhausted_card,)
                if chunk.chunk_id == exhausted_point.source_chunk_ids[0]
                else (),
            )
        exhausted_run = transition_run(
            exhausted_run,
            GenerationStage.REVIEWING,
        )
        exhausted_run = replace(
            exhausted_run,
            blocked_candidate_ids=(candidate_id,),
        )
        exhausted_run = transition_run(
            exhausted_run,
            GenerationStage.CHECKING_COVERAGE,
        )
        coverage = assess_generation_coverage(
            exhausted_plan.points,
            ({
                "candidate_id": candidate_id,
                "point_id": exhausted_point.point_id,
                "section_id": exhausted_point.section_id,
            },),
            section_ids=tuple(dict.fromkeys(
                point.section_id for point in exhausted_plan.points
            )),
            max_cards=settings.card_hard_max,
            blocked_candidate_ids=(candidate_id,),
        )
        exhausted_run = replace(exhausted_run, coverage_report=coverage)
        supplement_calls_before = len(provider_calls)
        budget_before = exhausted_run.call_budget

        after_supplement = apply_coverage_supplement(
            exhausted_run,
            supplement_callback=adapter.supplement_callback,
            continue_if_current=lambda: True,
        )

        self.assertEqual(len(provider_calls), supplement_calls_before)
        self.assertEqual(after_supplement.call_budget, budget_before)
        self.assertFalse(after_supplement.supplement_used)

    def test_paste_and_document_generation_both_project_the_active_request(self):
        ui = self.panel_module
        panel = object.__new__(ui.CardMakerPanel)
        panel.session = ui.BeginnerFlowSession()
        panel.session.update_material("原文内容。")
        panel.workbench_store = ui.WorkbenchSessionStore.from_legacy(panel.session)
        panel.session.begin_ai_candidate_generation()
        for paste, imported in ((8, None), (None, 9)):
            panel._generation_controller = SimpleNamespace(current_request_id=paste)
            panel._intelligent_generation_controller = SimpleNamespace(current_request_id=imported)
            self.assertEqual(panel._sync_workbench_state().generation.request_id, paste or imported)

    def test_provider_preview_handoff_requires_current_collection_and_no_prior_approval(self):
        from ankiforge_ai.ui.beginner_flow_models import BeginnerAICardDraft, BeginnerFlowSession

        ui = self.panel_module
        panel = object.__new__(ui.CardMakerPanel)
        panel._collection = object()
        panel._disposed = False
        panel.language = "zh"
        panel._document_queue_owns_material = False
        panel.session = BeginnerFlowSession()
        panel.session.update_material("匀速行驶的路程等于速度乘时间。")
        panel.session.apply_ai_candidate_card_drafts((
            BeginnerAICardDraft(id="draft1", front="匀速行驶时，怎样计算路程？",
                                back="速度乘时间。", source_excerpt=panel.session.material_text),
        ))
        panel._selected_deck = lambda: SimpleNamespace(id=13)
        panel._set_target_message = mock.Mock()
        panel.batch_combo = SimpleNamespace(currentIndex=lambda: 0)
        panel.learning_intent_selector = SimpleNamespace(goal_combo=SimpleNamespace(currentText=lambda: "考试"))
        panel.card_mode_combo = SimpleNamespace(currentText=lambda: "公式", currentData=lambda: "formula_rule")
        review = mock.Mock()
        module = SimpleNamespace(review_local=review)
        with mock.patch.dict(sys.modules, {"ankiforge_ai.ui.agent_controller": module}), \
                mock.patch.object(ui, "mw", SimpleNamespace(col=object())):
            panel._save_preview()
            review.assert_not_called()
            ui.mw.col = panel._collection
            panel._save_preview()
        review.assert_called_once()
        args = review.call_args.kwargs
        self.assertEqual(args["method"], "formula")
        self.assertEqual(args["goal"], "考试 · 公式")
        self.assertEqual(args["deck_id"], 13)
        self.assertEqual(args["items"][0]["quote"], panel.session.material_text)
        self.assertNotIn("confirmed", args)
        self.assertEqual(panel.session.candidate_review_decisions, {})

    def test_target_deck_change_disables_profile_and_invalidates_generation(self):
        profile = self.panel_module.DeckStyleProfile(
            enabled=True,
            selected_deck_id=7,
            selected_deck_label="Old deck",
        )

        class Session:
            def __init__(self):
                self.invalidations = []
                self.selected = None

            def invalidate_document_intelligence_artifacts(self, reason):
                self.invalidations.append(reason)

            def select_anki_deck(self, deck_id, name):
                self.selected = (deck_id, name)

            def clear_anki_deck_selection(self):
                self.selected = None

        panel = object.__new__(self.panel_module.CardMakerPanel)
        panel._deck_style_profile = profile
        panel.deck_style_btn = _Toggle(True)
        panel.session = Session()
        panel._selected_deck = lambda: SimpleNamespace(id=8, name="New deck")
        panel._render_deck_style_summary = lambda *_unused: None
        panel._update_optional_guidance_availability = lambda: None
        panel._after_upstream_change = lambda **_unused: None

        panel._on_deck_changed(1)

        self.assertFalse(panel._deck_style_profile.enabled)
        self.assertFalse(panel.deck_style_btn.isChecked())
        self.assertEqual(panel.session.selected, (8, "New deck"))
        self.assertEqual(
            panel.session.invalidations,
            ["deck_style_target_changed"],
        )

    def test_deck_style_stays_disabled_until_a_valid_target_deck_exists(self):
        panel = SimpleNamespace(
            _document_import_queue=SimpleNamespace(successful_results=()),
            knowledge_gap_btn=_Toggle(False),
            knowledge_gap_help_label=_Label(),
            deck_style_btn=_Toggle(False),
            _knowledge_gap_assessment=None,
            _knowledge_gap_adjustment=None,
            _collection=object(),
            t=lambda key: key,
        )
        update = self.panel_module.CardMakerPanel._update_optional_guidance_availability

        update(panel)
        self.assertFalse(panel.deck_style_btn.enabled)

        panel.deck_combo = object()
        panel._selected_deck = lambda: None
        update(panel)
        self.assertFalse(panel.deck_style_btn.enabled)

        panel._selected_deck = lambda: SimpleNamespace(id=8, name="Target")
        update(panel)
        self.assertTrue(panel.deck_style_btn.enabled)

    def test_document_queue_change_clears_plan_bound_gap_state(self):
        calls = []
        panel = SimpleNamespace(
            session=SimpleNamespace(
                mark_document_queue_changed=lambda: calls.append("session")
            ),
            _intelligent_generation_controller=SimpleNamespace(
                invalidate=lambda: calls.append("controller")
            ),
            _active_provider_generation_adapter=object(),
            _last_intelligence_run=object(),
            retry_failed_generation_btn=_Toggle(True),
            _knowledge_gap_assessment=object(),
            _knowledge_gap_adjustment=object(),
            _clear_generated_state=lambda: calls.append("generated"),
        )

        self.panel_module.CardMakerPanel._invalidate_generation_for_document_queue_change(
            panel
        )

        self.assertIsNone(panel._knowledge_gap_assessment)
        self.assertIsNone(panel._knowledge_gap_adjustment)
        self.assertEqual(calls, ["session", "controller", "generated"])

    def test_plan_preview_ignores_and_clears_a_stale_gap_adjustment(self):
        from ankiforge_ai.intelligence import (
            IntelligenceLevel,
            KnowledgeGapAssessment,
            KnowledgeStatus,
            LearningGoal,
            apply_knowledge_gap_assessment,
            estimate_generation,
            learning_intent_from_settings,
        )
        from ankiforge_ai.pipeline.generation_settings import GenerationSettings
        from ankiforge_ai.ui.universal_document_generation_adapter import (
            build_imported_knowledge_plan,
        )

        result = self._worker_result()
        result = replace(
            result,
            estimates=tuple(
                estimate_generation(
                    result.analysis,
                    result.chunks,
                    level=level,
                )
                for level in IntelligenceLevel
            ),
        )
        settings = GenerationSettings(card_mode="auto", card_count="fewer")
        current_intent = learning_intent_from_settings(settings)
        stale_intent = replace(current_intent, goal=LearningGoal.EXAM_REVIEW)
        stale_plan = build_imported_knowledge_plan(
            (result,), learning_intent=stale_intent
        )
        assessment = KnowledgeGapAssessment.for_plan(
            stale_plan,
            ((stale_plan.points[0].point_id, KnowledgeStatus.UNCERTAIN),),
        )
        stale_adjustment = apply_knowledge_gap_assessment(
            stale_plan,
            assessment,
        )
        label = _Label("stale summary")
        panel = SimpleNamespace(
            _document_import_queue=SimpleNamespace(successful_results=(result,)),
            _current_generation_settings=lambda: settings,
            _current_intelligence_level=lambda: IntelligenceLevel.FAST,
            _knowledge_gap_assessment=assessment,
            _knowledge_gap_adjustment=stale_adjustment,
            _deck_style_profile=self.panel_module.DeckStyleProfile(),
            _current_intelligence_estimate_view=None,
            language="en",
            plan_detail_label=label,
            t=lambda key, **_values: "fresh summary",
        )

        self.panel_module.CardMakerPanel._update_learning_plan_preview(panel)

        self.assertEqual(label.text(), "fresh summary")
        self.assertIsNone(panel._knowledge_gap_assessment)
        self.assertIsNone(panel._knowledge_gap_adjustment)

    def test_imported_run_snapshot_stays_frozen_after_ui_controls_change(self):
        from ankiforge_ai.intelligence import IntelligenceLevel, LearningGoal

        result = self._worker_result()
        panel = object.__new__(self.panel_module.CardMakerPanel)
        panel.card_mode_combo = _ValueControl("auto")
        panel.card_count_combo = _ValueControl("fewer")
        panel.answer_length_combo = _ValueControl("short")
        panel.output_language_combo = _ValueControl("en")
        panel.content_depth_combo = _ValueControl("core")
        panel.learning_intent_selector = SimpleNamespace(
            selected_goal=lambda: LearningGoal.EXAM_REVIEW
        )
        panel._document_import_queue = SimpleNamespace(successful_results=(result,))
        panel.knowledge_gap_btn = _Toggle(False)
        panel._knowledge_gap_assessment = None
        panel._knowledge_gap_adjustment = None
        panel._next_intelligence_request_id = 0
        panel._current_intelligence_level = lambda: IntelligenceLevel.FAST
        panel._update_learning_plan_preview = lambda: None
        panel._set_generation_message = lambda *_unused: None
        profile = self.panel_module.DeckStyleProfile(
            enabled=True,
            selected_deck_id=7,
            selected_deck_label="Frozen deck",
        )

        settings = panel._current_generation_settings()
        run = panel._prepare_intelligent_generation_run(
            settings,
            deck_style_profile=profile,
        )
        panel.card_count_combo.value = "more"
        panel.content_depth_combo.value = "detailed"
        panel.output_language_combo.value = "zh"
        panel._deck_style_profile = self.panel_module.DeckStyleProfile()

        self.assertEqual(run.settings_snapshot["generation_settings"]["card_count"], "fewer")
        self.assertEqual(run.settings_snapshot["generation_settings"]["content_depth"], "core")
        self.assertEqual(run.settings_snapshot["generation_settings"]["language"], "en")
        self.assertTrue(run.settings_snapshot["deck_style"]["enabled"])
        self.assertEqual(run.plan.learning_intent.goal, LearningGoal.EXAM_REVIEW)

    def test_discarding_only_card_recomputes_coverage_and_warns_without_generation(self):
        from ankiforge_ai.intelligence import (
            CardCountPreference,
            ContentDepth,
            IntelligenceLevel,
            LearningGoal,
            LearningIntent,
            create_generation_run,
        )
        from ankiforge_ai.intelligence.planning import KnowledgePlan
        from ankiforge_ai.ui.beginner_flow_models import (
            BeginnerAICardDraft,
            BeginnerFlowSession,
        )
        from tests.pipeline.test_knowledge_gap import _point

        point = _point(1)
        plan = KnowledgePlan(
            plan_id="plan-1234567890abcdef",
            document_id="document-coverage",
            source="local",
            chunk_ids=point.source_chunk_ids,
            points=(point,),
            learning_intent=LearningIntent(
                LearningGoal.CORE_UNDERSTANDING,
                ContentDepth.STANDARD,
                CardCountPreference(1, 1, 1),
            ),
        )
        run = create_generation_run(
            run_id="run-1234567890abcdef",
            request_id=1,
            document_id=plan.document_id,
            document_hash="a" * 64,
            document_snapshot={},
            settings_snapshot={},
            chunk_ids=plan.chunk_ids,
            level=IntelligenceLevel.FAST,
        )
        run = replace(run, plan=plan)
        session = BeginnerFlowSession()
        session.update_material("Grounded source material")
        session.apply_ai_candidate_card_drafts((
            BeginnerAICardDraft(
                id="draft-1",
                front="Question?",
                back="Answer.",
                source_excerpt="Grounded source material",
                source_candidate_id="card-1234567890abcdef",
                knowledge_point_id=point.point_id,
            ),
        ))
        card_id = session.candidate_card_previews[0].id

        class ReviewUseCases:
            def set_decision(self, candidate_id, decision):
                session.set_candidate_review_decision(
                    candidate_id,
                    "skip_for_now" if decision == "discard" else decision,
                )

        panel = object.__new__(self.panel_module.CardMakerPanel)
        panel.session = session
        panel.review_use_cases = ReviewUseCases()
        panel._last_intelligence_run = run
        panel._review_context_by_candidate_id = {
            card_id: {
                "point_id": point.point_id,
                "section_id": point.section_id,
            }
        }
        panel._review_coverage_report = None
        panel.review_coverage_label = _Label()
        panel._select_review_candidate = lambda *_unused: None
        panel._refresh_product_state = lambda: None
        panel._set_status_role = (
            lambda label, role: label.setProperty("role", role)
        )
        panel.t = lambda key, **values: (
            f"kept={values['kept']} uncovered={values['uncovered']}"
            if key == "review_coverage_summary"
            else "Core coverage is now incomplete"
        )

        panel._set_card_decision(card_id, "discard", True)

        self.assertIsNotNone(panel._review_coverage_report)
        self.assertEqual(panel.review_coverage_label.properties["role"], "warning")
        self.assertIn("uncovered=1", panel.review_coverage_label.text())
        self.assertIn("incomplete", panel.review_coverage_label.text())
        self.assertEqual(run.call_budget.call_count, 0)

    def test_kept_card_under_binding_cap_leaves_omitted_essential_uncovered(self):
        from ankiforge_ai.intelligence import (
            CardCountPreference,
            ContentDepth,
            CoverageStatus,
            IntelligenceLevel,
            LearningGoal,
            LearningIntent,
            create_generation_run,
        )
        from ankiforge_ai.intelligence.planning import (
            KnowledgePlan,
            OmittedKnowledgePointRecord,
        )
        from ankiforge_ai.ui.beginner_flow_models import (
            BeginnerAICardDraft,
            BeginnerFlowSession,
        )
        from tests.pipeline.test_knowledge_gap import _point

        selected = _point(1)
        capped_out = _point(2)
        omitted = OmittedKnowledgePointRecord(
            knowledge_point_id=capped_out.point_id,
            section_id=capped_out.section_id,
            source_chunk_ids=capped_out.source_chunk_ids,
            learning_goal=capped_out.learning_goal,
            priority=capped_out.priority,
            coverage_status=CoverageStatus.MISSING,
            reason_code="hard_cap_omitted",
        )
        plan = KnowledgePlan(
            plan_id="plan-1234567890abcdef",
            document_id="document-binding-cap",
            source="local",
            chunk_ids=(*selected.source_chunk_ids, *capped_out.source_chunk_ids),
            points=(selected,),
            learning_intent=LearningIntent(
                LearningGoal.CORE_UNDERSTANDING,
                ContentDepth.STANDARD,
                CardCountPreference(1, 1, 1),
            ),
            omitted_essential_points=(omitted,),
        )
        run = create_generation_run(
            run_id="run-1234567890abcdef",
            request_id=1,
            document_id=plan.document_id,
            document_hash="a" * 64,
            document_snapshot={},
            settings_snapshot={},
            chunk_ids=plan.chunk_ids,
            level=IntelligenceLevel.FAST,
        )
        run = replace(run, plan=plan)
        session = BeginnerFlowSession()
        session.update_material("Grounded source material")
        session.apply_ai_candidate_card_drafts((
            BeginnerAICardDraft(
                id="draft-1",
                front="Question?",
                back="Answer.",
                source_excerpt="Grounded source material",
                source_candidate_id="card-1234567890abcdef",
                knowledge_point_id=selected.point_id,
            ),
        ))
        card_id = session.candidate_card_previews[0].id
        session.set_candidate_review_decision(card_id, "looks_good")

        panel = object.__new__(self.panel_module.CardMakerPanel)
        panel.session = session
        panel._last_intelligence_run = run
        panel._review_context_by_candidate_id = {
            card_id: {
                "point_id": selected.point_id,
                "section_id": selected.section_id,
            }
        }
        panel._review_coverage_report = None
        panel.review_coverage_label = _Label()
        panel._set_status_role = (
            lambda label, role: label.setProperty("role", role)
        )
        panel.t = lambda key, **values: (
            f"kept={values['kept']} uncovered={values['uncovered']}"
            if key == "review_coverage_summary"
            else "Core coverage is now incomplete"
        )

        panel._update_review_coverage()

        report = panel._review_coverage_report
        self.assertIsNotNone(report)
        point_ids = tuple(
            result.knowledge_point_id for result in report.point_results
        )
        self.assertIn(omitted.point_id, point_ids)
        self.assertIs(report.point(selected.point_id).status, CoverageStatus.COVERED)
        self.assertIs(report.point(omitted.point_id).status, CoverageStatus.MISSING)
        self.assertIn(omitted.point_id, report.missing_high_priority_point_ids)
        self.assertIn(omitted.section_id, report.uncovered_section_ids)
        self.assertEqual(panel.review_coverage_label.properties["role"], "warning")
        self.assertIn("kept=1 uncovered=1", panel.review_coverage_label.text())
        self.assertEqual(run.call_budget.call_count, 0)

    def test_gap_question_rows_are_bounded_one_to_five_and_close_paths_clear(self):
        source = (Path(__file__).parents[2] / "ankiforge_ai" / "ui" / "knowledge_gap_dialog.py").read_text(encoding="utf-8")
        tree = ast.parse(source)
        values = {
            node.value for node in ast.walk(tree)
            if isinstance(node, ast.Constant) and isinstance(node.value, int)
        }
        self.assertIn(1, values)
        self.assertIn(5, values)
        for method in ("closeEvent", "reject"):
            body = self._function_source(source, method)
            self.assertIn("_clear_short_answers", body)

    def test_panel_freezes_intent_style_gap_and_uses_plan_override_only_for_imports(self):
        source = (Path(__file__).parents[2] / "ankiforge_ai" / "ui" / "card_maker_panel.py").read_text(encoding="utf-8")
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
        source = (Path(__file__).parents[2] / "ankiforge_ai" / "ui" / "card_maker_panel.py").read_text(encoding="utf-8")
        render = self._function_source(source, "_render_cards")
        completion = self._function_source(source, "_handle_intelligent_generation_completion")
        self.assertIn("_review_context_by_candidate_id", completion)
        self.assertIn("_review_context_by_candidate_id.get(card.id)", render)
        for forbidden in ("confidence", "critic_score", "diagnostic_answer"):
            self.assertNotIn(forbidden, render)

    def test_copy_inherits_review_context_and_paste_transition_clears_gap_state(self):
        source = (Path(__file__).parents[2] / "ankiforge_ai" / "ui" / "card_maker_panel.py").read_text(encoding="utf-8")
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
