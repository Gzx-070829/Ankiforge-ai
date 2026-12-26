"""Development counterexamples. Flags never certify the truth of an answer."""

import unittest

from ankiforge_ai.pipeline.card_quality import evaluate_card_quality
from ankiforge_ai.intelligence.critic import CriticAction, decide_card


class GroundingRegressions(unittest.TestCase):
    def inspect(self, front, back, source, **kwargs):
        result = evaluate_card_quality(front, back, source_text=source)
        decision = decide_card(card={"front": front, "back": back}, source_text=source, **kwargs)
        return result, decision

    def test_numeric_answers_need_no_minimum_word_length(self):
        for answer, source in (("4", "Two plus two equals 4."), ("-7", "结果是-7。"),
                               ("0.5", "The ratio is 0.5."), ("25%", "占比为25%。")):
            with self.subTest(answer=answer):
                quality, decision = self.inspect("What is the result?", answer, source, repair_attempted=True)
                self.assertNotIn("source_not_grounded_simple", quality.warning_ids)
                self.assertEqual(decision.action, CriticAction.PASS)

    def test_a_substring_is_not_a_matching_number(self):
        for answer, source in (("4", "14"), ("4", "-4"), ("4", "4.5"), ("4", "4%"),
                               ("4", "4e2"), ("120", "120.5"), ("100", "3,100")):
            with self.subTest(answer=answer, source=source):
                result, decision = self.inspect("What is the result?", answer, source)
                self.assertIn("source_not_grounded_simple", result.warning_ids)
                self.assertTrue(decision.local_blocking)

    def test_template_expression_and_literal_leak_are_distinct(self):
        for variable in ("color", "client", "x"):
            expression = "{{" + variable + "}}"
            result, decision = self.inspect(f"如何输出 Jinja 变量 {variable}？",
                                            expression, f"用 {expression} 输出变量。")
            self.assertEqual(result.warning_ids, ())
            self.assertEqual(decision.action, CriticAction.PASS)
        exposed = evaluate_card_quality("Is {{ color }} the right expression?", "{{color}}")
        self.assertIn("front_contains_answer_leak", exposed.warning_ids)

    def test_cloze_markers_remain_blocked_for_basic(self):
        for text in ("{{c1::red}}", "{{C2::red}}", "{{c0::red}}", "{{c1::red"):
            self.assertIn("unsupported_cloze", evaluate_card_quality("What color?", text).warning_ids)

    def test_conflicting_named_value_is_a_review_prompt_even_after_repair(self):
        for subject, correct, other in (("The capital of France", "Paris", "Berlin"),
                                        ("The lead author", "Dana", "Morgan")):
            with self.subTest(subject=subject):
                source = f"{subject} is {correct}."
                result, decision = self.inspect(f"What is {subject}?", f"{subject} is {other}.", source,
                                                model_decision="pass", repair_attempted=True)
                self.assertIn("source_value_mismatch", result.warning_ids)
                self.assertEqual(result.status, "review")
                self.assertEqual(decision.action, CriticAction.FLAG)
                self.assertFalse(decision.local_blocking)
                self.assertNotIn(other, repr(decision))
                self.assertNotIn("source_value_mismatch", self.inspect("Which name?", source, source)[0].warning_ids)

    def test_unrelated_claims_and_explicit_alternatives_do_not_trigger_the_name_hint(self):
        answer = "The lead author is Dana."
        for source in ("The lead author is listed on the cover.", "The editor is Morgan.",
                       "The lead author is Morgan. The lead author is Dana."):
            result, _ = self.inspect("Who is the lead author?", answer, source)
            self.assertNotIn("source_value_mismatch", result.warning_ids)

    def test_name_hint_cannot_override_a_model_rejection(self):
        _, decision = self.inspect("Who is the lead author?", "The lead author is Morgan.",
                                   "The lead author is Dana.", model_decision="reject")
        self.assertEqual(decision.action, CriticAction.REJECT)
