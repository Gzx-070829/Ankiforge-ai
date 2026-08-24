import ast
from pathlib import Path
import unittest

from ankiforge_ai.eval.learning_intent_benchmark import (
    evaluate_learning_intent_suite,
)


ROOT = Path(__file__).resolve().parent / "fixtures"
MATRIX_FIXTURES = (
    "math_formula",
    "pandas_numpy",
    "machine_learning",
    "code_process_table_mixed",
)
GOALS = (
    "core_understanding",
    "systematic_learning",
    "exam_review",
    "deep_understanding",
)
DEPTHS = ("core", "standard", "detailed")


class LearningIntentBenchmarkTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.summary = evaluate_learning_intent_suite(ROOT)

    def test_suite_is_local_deterministic_and_exactly_48_matrix_cases(self):
        metrics = self.summary["metrics"]

        self.assertEqual(metrics["network_calls"], 0)
        self.assertEqual(metrics["provider_calls"], 0)
        self.assertEqual(metrics["anki_calls"], 0)
        self.assertEqual(metrics["goal_matrix_cases"], 48)
        self.assertEqual(metrics["depth_independence_failures"], ())
        self.assertEqual(metrics["ungrounded_point_ids"], ())
        self.assertEqual(metrics["deck_style_fact_changes"], 0)
        self.assertEqual(metrics["optional_point_overflow"], 0)
        self.assertEqual(metrics["duplicate_card_ids"], ())
        self.assertEqual(metrics["non_atomic_card_ids"], ())

    def test_four_fixture_goal_depth_matrix_is_monotonic_under_one_hard_cap(self):
        matrix = self.summary["goal_depth_matrix"]
        self.assertEqual(tuple(matrix), MATRIX_FIXTURES)

        for fixture_id in MATRIX_FIXTURES:
            for goal in GOALS:
                cases = matrix[fixture_id][goal]
                self.assertEqual(tuple(cases), DEPTHS)
                core = set(cases["core"]["point_ids"])
                standard = set(cases["standard"]["point_ids"])
                detailed = set(cases["detailed"]["point_ids"])
                self.assertLessEqual(core, standard)
                self.assertLessEqual(standard, detailed)
                self.assertTrue(
                    all(cases[depth]["hard_cap"] == 12 for depth in DEPTHS)
                )
                self.assertTrue(
                    all(len(cases[depth]["point_ids"]) <= 12 for depth in DEPTHS)
                )

    def test_literal_goal_semantics_select_exam_recall_and_deep_relationships(self):
        detailed = self.summary["goal_depth_matrix"]["machine_learning"]
        exam = detailed["exam_review"]["detailed"]
        deep = detailed["deep_understanding"]["detailed"]

        self.assertTrue({"formula", "mistake"}.issubset(exam["point_types"]))
        self.assertTrue(
            {"formula_rule", "mistake_trap"}.issubset(exam["template_ids"])
        )
        self.assertIn("mechanism_signal", deep["reason_codes"])
        self.assertIn("comparison", deep["point_types"])
        self.assertIn("compare_contrast", deep["template_ids"])
        self.assertTrue(exam["essential_point_ids"])
        self.assertTrue(deep["essential_point_ids"])

    def test_coverage_optional_bounds_and_template_routes_are_literal_outcomes(self):
        metrics = self.summary["metrics"]
        outcomes = self.summary["fixture_outcomes"]

        self.assertEqual(metrics["essential_coverage_failures"], ())
        self.assertGreater(metrics["max_optional_points_in_case"], 0)
        self.assertLessEqual(metrics["max_optional_points_in_case"], 12)
        self.assertEqual(outcomes["python"]["primary_route"], "code_understanding")
        self.assertEqual(outcomes["sql"]["primary_route"], "code_understanding")
        self.assertEqual(outcomes["process"]["primary_route"], "process_steps")
        self.assertEqual(outcomes["comparison"]["primary_route"], "compare_contrast")
        self.assertEqual(outcomes["pandas_numpy"]["contains_table"], True)
        self.assertEqual(outcomes["code_process_table_mixed"]["mixed_language"], True)
        self.assertEqual(outcomes["ppt"]["ppt_like"], True)
        self.assertEqual(outcomes["machine_learning"]["long_structured"], True)

    def test_deck_style_changes_prompt_target_only(self):
        comparison = self.summary["deck_style_comparison"]

        self.assertEqual(comparison["concise"]["point_ids"], comparison["detailed"]["point_ids"])
        self.assertEqual(
            comparison["concise"]["source_chunk_ids"],
            comparison["detailed"]["source_chunk_ids"],
        )
        self.assertNotEqual(
            comparison["concise"]["answer_target"],
            comparison["detailed"]["answer_target"],
        )
        self.assertNotIn("front", comparison["concise"])
        self.assertNotIn("back", comparison["detailed"])

    def test_gap_adjustment_is_bounded_to_five_user_self_assessments(self):
        gap = self.summary["knowledge_gap"]

        self.assertEqual(gap["assessed_point_count"], 5)
        self.assertEqual(gap["question_count"], 3)
        self.assertEqual(len(gap["status_point_ids"]), 5)
        self.assertEqual(gap["extra_provider_calls"], 0)
        self.assertEqual(gap["extra_network_calls"], 0)
        self.assertEqual(gap["source_chunk_changes"], 0)
        self.assertEqual(gap["mastered_skip_count"], 1)
        self.assertEqual(gap["needs_review_promotions"], 1)

    def test_benchmark_source_has_no_network_provider_or_anki_imports(self):
        source_path = (
            Path(__file__).resolve().parents[1]
            / "ankiforge_ai"
            / "eval"
            / "learning_intent_benchmark.py"
        )
        tree = ast.parse(source_path.read_text(encoding="utf-8"))
        imports = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                imports.update(alias.name for alias in node.names)
            elif isinstance(node, ast.ImportFrom) and node.module:
                imports.add(node.module)
        forbidden = ("aqt", "requests", "socket", "urllib", "http", "providers")
        self.assertFalse(
            tuple(name for name in imports if name.startswith(forbidden)),
            imports,
        )


if __name__ == "__main__":
    unittest.main()
