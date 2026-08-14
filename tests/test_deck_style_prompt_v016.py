import json
import unittest

from ankiforge_ai.intelligence import (
    CallPurpose,
    DeckStyleProfile,
    GenerationStage,
    IntelligenceLevel,
    LearningIntent,
    build_safe_run_settings_snapshot,
    reserve_run_call,
    transition_run,
)
from ankiforge_ai.pipeline.generation_settings import GenerationSettings
from ankiforge_ai.pipeline.prompt_profile import build_prompt_profile
from ankiforge_ai.ui.beginner_ai_card_drafts import (
    BeginnerAIProviderRuntimeSettings,
    _build_payload,
)
from ankiforge_ai.ui.generation_task_controller import GenerationTaskController
from ankiforge_ai.ui.universal_document_generation_adapter import (
    BoundedProviderGenerationAdapter,
    build_imported_generation_run,
)


def style_profile(density):
    return DeckStyleProfile(
        enabled=True,
        selected_deck_id=123,
        selected_deck_label="Biology",
        sampled_note_count=2,
        field_names=("Front", "Back"),
        front_length_range=(8, 20),
        back_length_range=(20, 400),
        median_front_length=14,
        median_back_length=45 if density == "concise" else 260,
        bullet_ratio=0.5,
        html_ratio=0.0,
        common_layout_patterns=("plain", "bulleted"),
        common_tags=("biology",),
        preferred_template_hints=("basic",),
        question_style_patterns=("direct_question",),
        answer_density_band=density,
        language_tendency_band="en",
        real_sampling_enabled=True,
    )


class CapturingTaskman:
    def __init__(self):
        self.task = None

    def run_in_background(self, task, on_done, *, uses_collection=True):
        self.task = task
        self.uses_collection = uses_collection


class RecordingGenerator:
    calls = []

    def generate(self, **kwargs):
        self.calls.append(kwargs)
        return "ok"


class DeckStylePromptTests(unittest.TestCase):
    def setUp(self):
        RecordingGenerator.calls = []
        self.runtime = BeginnerAIProviderRuntimeSettings(
            provider_name="Fake",
            base_url="https://provider.example/v1",
            model="fake-model",
            api_key="fake-key",
        )

    def test_style_changes_guidance_without_changing_hard_quality_rules(self):
        settings = GenerationSettings()
        concise = build_prompt_profile(
            settings,
            deck_style_profile=style_profile("concise"),
        )
        detailed = build_prompt_profile(
            settings,
            deck_style_profile=style_profile("detailed"),
        )

        self.assertNotEqual(concise.answer_guidance, detailed.answer_guidance)
        self.assertIn("concise", concise.answer_guidance.lower())
        self.assertIn("bounded detail", detailed.answer_guidance.lower())
        self.assertEqual(concise.quality_rules, detailed.quality_rules)
        self.assertIn(
            "Do not invent facts beyond the supplied material.",
            concise.quality_rules,
        )

    def test_beginner_payload_contains_aggregate_style_label_and_same_source(self):
        private_front = "PRIVATE OLD FRONT"
        private_back = "PRIVATE OLD BACK"
        material = "ATP is the cell's energy carrier."
        concise = _build_payload(
            self.runtime,
            material,
            settings=GenerationSettings(),
            deck_style_profile=style_profile("concise"),
        )
        detailed = _build_payload(
            self.runtime,
            material,
            settings=GenerationSettings(),
            deck_style_profile=style_profile("detailed"),
        )
        concise_text = concise["messages"][1]["content"]
        detailed_text = detailed["messages"][1]["content"]

        self.assertIn(material, concise_text)
        self.assertIn(material, detailed_text)
        self.assertIn("style_preference_not_source", concise_text)
        self.assertIn('"answer_density_band": "concise"', concise_text)
        self.assertIn('"answer_density_band": "detailed"', detailed_text)
        rendered = json.dumps((concise, detailed), ensure_ascii=False)
        self.assertNotIn(private_front, rendered)
        self.assertNotIn(private_back, rendered)

    def test_imported_run_snapshot_is_aggregate_only_and_source_plan_is_unchanged(self):
        from tests.test_universal_document_ui_contract import (
            UniversalDocumentUIContractTests,
        )

        worker = UniversalDocumentUIContractTests.make_worker_result()
        plain = build_imported_generation_run(
            (worker,),
            generation_settings=GenerationSettings(),
            level=IntelligenceLevel.STANDARD,
            request_id=1,
        )
        styled = build_imported_generation_run(
            (worker,),
            generation_settings=GenerationSettings(),
            level=IntelligenceLevel.STANDARD,
            request_id=2,
            deck_style_profile=style_profile("concise"),
        )

        self.assertEqual(plain.document_snapshot, styled.document_snapshot)
        self.assertEqual(plain.plan.points, styled.plan.points)
        self.assertEqual(
            styled.settings_snapshot["deck_style"]["answer_density_band"],
            "concise",
        )
        self.assertEqual(
            styled.settings_snapshot["deck_style"]["role"],
            "style_preference_not_source",
        )
        rendered = repr(styled.settings_snapshot)
        self.assertNotIn("PRIVATE OLD FRONT", rendered)
        self.assertNotIn("PRIVATE OLD BACK", rendered)

    def test_background_generation_receives_only_the_immutable_profile_snapshot(self):
        taskman = CapturingTaskman()
        controller = GenerationTaskController(
            taskman,
            generator_factory=RecordingGenerator,
        )
        profile = style_profile("concise")
        controller.submit(
            material_text="new source",
            runtime_settings=self.runtime,
            generation_settings=GenerationSettings(),
            deck_style_profile=profile,
            on_complete=lambda _result: None,
        )

        self.assertFalse(taskman.uses_collection)
        taskman.task()
        self.assertIs(RecordingGenerator.calls[0]["deck_style_profile"], profile)

    def test_imported_provider_style_is_labeled_and_cannot_change_evidence(self):
        from tests.test_universal_document_ui_contract import (
            UniversalDocumentUIContractTests,
        )

        run = build_imported_generation_run(
            (UniversalDocumentUIContractTests.make_worker_result(),),
            generation_settings=GenerationSettings(),
            level=IntelligenceLevel.STANDARD,
            request_id=3,
        )
        run = transition_run(run, GenerationStage.PLANNING)
        run = transition_run(run, GenerationStage.GENERATING)
        run = reserve_run_call(run, CallPurpose.GENERATE)
        captured = []

        class CapturingClient:
            def complete_json(self, **kwargs):
                captured.append(json.loads(kwargs["user_prompt"]))
                return {"cards": []}

        for density in ("concise", "detailed"):
            adapter = BoundedProviderGenerationAdapter(
                runtime_settings=self.runtime,
                generation_settings=GenerationSettings(),
                provider_client_factory=CapturingClient,
                deck_style_profile=style_profile(density),
            )
            adapter.generate_batch(run, adapter.generation_batches(run)[0])

        concise, detailed = captured
        self.assertEqual(
            concise["deck_style"]["role"],
            "style_preference_not_source",
        )
        self.assertEqual(
            concise["deck_style"]["aggregate"]["answer_density_band"],
            "concise",
        )
        self.assertEqual(
            detailed["deck_style"]["aggregate"]["answer_density_band"],
            "detailed",
        )
        concise_without_style = dict(concise)
        detailed_without_style = dict(detailed)
        concise_without_style.pop("deck_style")
        detailed_without_style.pop("deck_style")
        self.assertEqual(concise_without_style, detailed_without_style)

    def test_safe_snapshot_accepts_only_the_exact_labeled_aggregate_wrapper(self):
        profile = style_profile("concise")
        snapshot = build_safe_run_settings_snapshot(
            generation_settings=GenerationSettings().to_safe_dict(),
            learning_intent=LearningIntent(),
            intelligence_level=IntelligenceLevel.STANDARD,
            document_count=1,
            deck_style_payload={
                "role": "style_preference_not_source",
                "aggregate": profile.to_provider_payload(),
            },
        )
        self.assertEqual(
            snapshot["deck_style"]["role"],
            "style_preference_not_source",
        )
        with self.assertRaises(ValueError):
            build_safe_run_settings_snapshot(
                generation_settings=GenerationSettings().to_safe_dict(),
                learning_intent=LearningIntent(),
                intelligence_level=IntelligenceLevel.STANDARD,
                document_count=1,
                deck_style_payload={
                    "role": "source_evidence",
                    "aggregate": profile.to_provider_payload(),
                },
            )


if __name__ == "__main__":
    unittest.main()
