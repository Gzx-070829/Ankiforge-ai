import unittest

from ankiforge_ai.pipeline.generation_settings import (
    GenerationSettings,
    all_card_mode_profiles,
    card_limit_for_settings,
    coerce_generation_settings,
    get_card_mode_profile,
)


class GenerationSettingsTests(unittest.TestCase):
    def test_all_modes_are_enumerable_and_bilingual(self):
        profiles = all_card_mode_profiles()

        self.assertEqual(
            tuple(profile.mode_id for profile in profiles),
            (
                "concept",
                "definition",
                "exam",
                "quick_review",
                "compare_contrast",
                "process_steps",
                "formula_rule",
                "mistake_trap",
                "auto",
                "code_understanding",
                "table_relationship",
                "transcript_summary_candidate",
                "cloze_candidate",
            ),
        )
        for profile in profiles:
            self.assertTrue(profile.display_name_zh)
            self.assertTrue(profile.display_name_en)
            self.assertTrue(profile.description_zh)
            self.assertTrue(profile.description_en)
            self.assertTrue(profile.prompt_guidance)
            self.assertTrue(profile.quality_priorities)

    def test_defaults_match_product_contract(self):
        settings = GenerationSettings()

        self.assertEqual(settings.card_mode, "concept")
        self.assertEqual(settings.card_count, "balanced")
        self.assertEqual(settings.answer_length, "short")
        self.assertEqual(settings.language, "auto")
        self.assertEqual(card_limit_for_settings(settings), 8)
        self.assertEqual(settings.learning_goal, "core_understanding")
        self.assertEqual(settings.content_depth, "standard")
        self.assertEqual(
            (
                settings.preferred_card_min,
                settings.preferred_card_max,
                settings.card_hard_max,
            ),
            (4, 8, 8),
        )

    def test_card_count_presets_normalize_to_independent_ranges(self):
        expected_ranges = {
            "auto": (4, 8, 8),
            "fewer": (3, 5, 5),
            "balanced": (4, 8, 8),
            "more": (8, 16, 16),
        }

        for preset, expected in expected_ranges.items():
            with self.subTest(preset=preset):
                settings = GenerationSettings(card_count=preset)
                self.assertEqual(
                    (
                        settings.preferred_card_min,
                        settings.preferred_card_max,
                        settings.card_hard_max,
                    ),
                    expected,
                )
                self.assertEqual(card_limit_for_settings(settings), expected[-1])

    def test_content_depth_does_not_change_normalized_count_range(self):
        standard = GenerationSettings(card_count="more", content_depth="standard")
        detailed = GenerationSettings(card_count="more", content_depth="detailed")

        self.assertEqual(
            (
                standard.preferred_card_min,
                standard.preferred_card_max,
                standard.card_hard_max,
            ),
            (
                detailed.preferred_card_min,
                detailed.preferred_card_max,
                detailed.card_hard_max,
            ),
        )

    def test_count_bounds_must_be_given_together_and_be_ordered(self):
        with self.assertRaisesRegex(ValueError, "all"):
            GenerationSettings(preferred_card_min=3)
        with self.assertRaisesRegex(ValueError, "count"):
            GenerationSettings(
                preferred_card_min=6,
                preferred_card_max=5,
                card_hard_max=8,
            )

    def test_unknown_values_raise_clear_validation_errors(self):
        for field, value in (
            ("card_mode", "mystery"),
            ("card_count", "many"),
            ("answer_length", "essay"),
            ("language", "fr"),
        ):
            with self.subTest(field=field):
                with self.assertRaisesRegex(ValueError, field):
                    GenerationSettings(**{field: value})

        with self.assertRaisesRegex(ValueError, "card_mode"):
            get_card_mode_profile("unknown")

    def test_none_coerces_to_defaults_and_existing_instance_is_reused(self):
        default = coerce_generation_settings(None)
        explicit = GenerationSettings(card_mode="exam")

        self.assertEqual(default, GenerationSettings())
        self.assertIs(coerce_generation_settings(explicit), explicit)

    def test_repr_and_safe_dict_contain_only_nonsensitive_choices(self):
        settings = GenerationSettings(card_mode="exam", language="zh")
        rendered = repr(settings)

        self.assertIn("card_mode='exam'", rendered)
        self.assertEqual(
            settings.to_safe_dict(),
            {
                "card_mode": "exam",
                "card_count": "balanced",
                "answer_length": "short",
                "language": "zh",
                "learning_goal": "core_understanding",
                "content_depth": "standard",
                "preferred_card_min": 4,
                "preferred_card_max": 8,
                "card_hard_max": 8,
            },
        )
        for marker in ("api_key", "authorization", "bearer", "password"):
            self.assertNotIn(marker, rendered.casefold())


if __name__ == "__main__":
    unittest.main()
