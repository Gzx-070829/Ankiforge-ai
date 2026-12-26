"""Offline workbench retry tests using in-memory session and fake Qt controls."""

import importlib
import json
import sys
import unittest
from dataclasses import replace
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch

from ankiforge_ai.agent.workbench import LearningRequest
from ankiforge_ai.intelligence import IntelligenceLevel, estimate_generation
from ankiforge_ai.intelligence.call_budget import CallBudget
from ankiforge_ai.pipeline.generation_settings import GenerationSettings
from ankiforge_ai.ui.beginner_ai_card_drafts import BeginnerAIProviderRuntimeSettings
from ankiforge_ai.ui.beginner_flow_models import BeginnerFlowSession, BeginnerAICardDraft
from ankiforge_ai.ui.universal_document_generation_adapter import BoundedProviderGenerationAdapter
from tests.pipeline import test_v016_generation_integration as fixtures


def draft(key):
    return BeginnerAICardDraft(id=key, source_candidate_id=key, front=f"What is {key}?",
                               back="Original answer", source_excerpt="Original answer")


class RetryEditsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        modules = patch.dict(sys.modules)
        modules.start()
        cls.addClassCleanup(modules.stop)
        fixtures._install_gap_qt()
        sys.modules.pop("ankiforge_ai.ui.card_maker_panel", None)
        cls.ui = importlib.import_module("ankiforge_ai.ui.card_maker_panel")

    def setUp(self):
        p = self.panel = object.__new__(self.ui.CardMakerPanel)
        p._disposed = False
        p.language = "en"
        p.session = BeginnerFlowSession()
        p.session.update_material("Original answer")
        p.session.apply_ai_candidate_card_drafts((draft("A"), draft("B"), draft("C")))
        p._card_images = {"candidate-A": {"image": "synthetic"}}
        p._document_import_queue = NS(successful_results=())
        p._set_generation_message = Mock()
        p._refresh_product_state = Mock()
        p._render_cards = Mock()
        p._current_intelligence_estimate_view = None
        p._generation_controller = Mock(running=False)
        p._intelligent_generation_controller = Mock(running=False)
        p.share_preferences = fixtures._Fake()
        p.retry_failed_generation_btn = fixtures._Fake()
        p.generation_progress_label = fixtures._Fake()
        self.request = LearningRequest("concept", "original", {"budget": 5, "known": "old"}, True)
        self.settings = self.request.limit(GenerationSettings())
        p._ai_runtime_settings = BeginnerAIProviderRuntimeSettings(
            "fake", "https://example.invalid", "fixture", "dummy", learning_request=self.request)
        p._active_provider_generation_adapter = BoundedProviderGenerationAdapter(
            p._ai_runtime_settings, self.settings,
            provider_client_factory=lambda: NS(complete_json=lambda **kw: json.loads(kw["user_prompt"])))
        p._next_intelligence_request_id = 8
        self.run = p._last_intelligence_run = NS(
            run_id="same", request_id=8, cards=(1, 2, 3), failed_chunk_ids=("chunk",),
            settings_snapshot={"generation_settings": self.settings.to_safe_dict()},
            call_budget=CallBudget(call_count=1, reservations=((1, "generate"),)),
            plan=None, stage=self.ui.GenerationStage.COMPLETED, status=self.ui.GenerationRunStatus.COMPLETED,
        )

    def test_retry_authorization_and_original_limits(self):
        p = self.panel
        p._request_for_goal = lambda: LearningRequest("visual", "new", {"budget": 22, "known": "fresh"})
        box = NS(Yes=1, No=2, question=Mock(return_value=1))
        for share in (False, True):
            p.share_preferences.setChecked(share)
            with patch.object(self.ui, "failed_generation_retry_is_available", return_value=True), \
                    patch.object(self.ui, "QMessageBox", box):
                p._retry_failed_generation_chunks()
            self.assertIn("at most 2 cards", box.question.call_args.args[2])
            args = p._intelligent_generation_controller.retry_failed.call_args.kwargs
            self.assertIs(args["run_snapshot"], self.run)
            retry = args["retry_generator_callback"]
            sent = retry._complete(user_prompt="{}", system_prompt="test")["learning_request"]
            self.assertEqual(sent["goal"], "original")
            self.assertEqual(sent["preferences"], {"budget": 5, **({"known": "fresh"} if share else {})})
            self.assertFalse(p.share_preferences.isChecked())
        p._next_intelligence_request_id += 1
        p._retry_failed_generation_chunks()
        self.assertEqual(p._intelligent_generation_controller.retry_failed.call_count, 2)

    def test_retry_preserves_live_edits_and_discards(self):
        p, s = self.panel, self.panel.session
        original = s.ai_candidate_card_drafts
        s.replace_candidate_content("candidate-A", "Edited?", "Retain this")
        s.set_candidate_review_decision("candidate-B", "skip_for_now")
        s.replace_candidate_content("candidate-C", "", "blocked")
        self.assertEqual(s.discard_blocking_candidates(), 1)
        copy = s.copy_candidate("candidate-A")
        p._card_images[copy] = dict(p._card_images["candidate-A"])
        completed = NS(**vars(self.run))
        completed.call_budget = CallBudget(call_count=2, reservations=((1, "generate"), (2, "generate")))
        with patch.object(self.ui, "drafts_from_generation_run", side_effect=[(draft("D"), *original), original]), \
                patch.object(self.ui, "failed_generation_retry_is_available", return_value=False):
            p._handle_intelligent_generation_completion(NS(run=completed, error_code=None), retry_of=self.run)
        self.assertEqual([x.id for x in s.candidate_card_previews],
                         ["candidate-A", "candidate-B", copy, "candidate-D"])
        self.assertEqual(s.candidate_card_previews[0].back_preview, "Retain this")
        self.assertEqual(s.candidate_review_decisions["candidate-B"].value, "skip_for_now")
        self.assertEqual(p._card_images[copy]["image"], "synthetic")
        s.restore_candidate_content("candidate-A")
        self.assertEqual(s.candidate_card_previews[0].back_preview, "Original answer")

    def test_retry_rejects_reset_budget_or_wrong_request(self):
        p = self.panel
        for changes in (dict(call_budget=CallBudget()), dict(request_id=7), dict(run_id="other")):
            result = NS(**(vars(self.run) | changes))
            p._handle_intelligent_generation_completion(NS(run=result), retry_of=self.run)
            self.assertIs(p._last_intelligence_run, self.run)

    def test_failed_retry_does_not_clear_edits(self):
        p = self.panel
        p.session.replace_candidate_content("candidate-A", "Edited?", "Keep")
        before = p.session.candidate_card_previews
        with patch.object(self.ui, "drafts_from_generation_run", return_value=(draft("A"),)), \
                patch.object(self.ui, "failed_generation_retry_is_available", return_value=False):
            p._handle_intelligent_generation_completion(
                NS(run=self.run, error_code="background_task_failed"), retry_of=self.run)
        self.assertIs(p.session.candidate_card_previews, before)
        p._set_generation_message.assert_called_once_with("generation_failed")

    def test_paste_cap_is_consistent_in_guidance_and_generation(self):
        p = self.panel
        p._document_queue_owns_material = False
        p._document_imports_pending = lambda: False
        p._ai_settings_are_ready = lambda: True
        p._request_for_goal = lambda: LearningRequest("concept", "goal", {"budget": 28})
        p._current_generation_settings = GenerationSettings
        p._deck_style_profile = self.ui.DeckStyleProfile()
        p._endpoint_confirmations = Mock()
        p._endpoint_confirmations.is_confirmed.return_value = False
        p.generate_btn = Mock()
        p._generate_cards()
        submitted = p._generation_controller.submit.call_args.kwargs
        self.assertEqual(submitted["generation_settings"].card_hard_max, 10)
        data = submitted["runtime_settings"].learning_request.provider_data()
        self.assertEqual(data["preferences"]["budget"], 10)
        self.assertIn("最多 10 张", data["guidance"])

    def test_cancel_reconfiguration_preserves_session_and_estimate_uses_cap(self):
        p = self.panel
        result = fixtures.V016GenerationIntegrationTests._worker_result()
        result = replace(result, estimates=tuple(estimate_generation(
            result.analysis, result.chunks, level=level) for level in IntelligenceLevel))
        p._document_import_queue = NS(successful_results=(result,))
        p._document_queue_owns_material = True
        p._document_imports_pending = lambda: False
        p._ai_settings_are_ready = lambda: True
        p._request_for_goal = lambda: LearningRequest("concept", "goal", {"budget": 1})
        p._current_generation_settings = GenerationSettings
        p._current_intelligence_level = lambda: IntelligenceLevel.STANDARD
        p._deck_style_profile = self.ui.DeckStyleProfile()
        p._prepare_intelligent_generation_run = Mock(return_value=object())
        p._confirm_intelligence_generation = Mock(return_value=False)
        p.intelligence_level_combo = p.plan_detail_btn = p.intelligence_estimate_label = Mock()
        p.plan_detail_label = p.learning_intent_selector = Mock()
        p.content_depth_combo = fixtures._ValueControl("standard")
        p._update_optional_guidance_availability = Mock()
        p._update_learning_plan_preview = Mock()
        before = p.session.candidate_card_previews
        p._generate_cards()
        self.assertIs(p.session.candidate_card_previews, before)
        self.assertIs(p._last_intelligence_run, self.run)
        self.assertEqual(p._prepare_intelligent_generation_run.call_args.args[0].card_hard_max, 1)
        expected = self.ui.present_batch_intelligence_estimate(
            [e for e in result.estimates if e.level is IntelligenceLevel.STANDARD], language="en", card_limit=1)
        p._confirm_intelligence_generation.assert_called_once_with(expected)
        p._intelligent_generation_controller.submit.assert_not_called()
