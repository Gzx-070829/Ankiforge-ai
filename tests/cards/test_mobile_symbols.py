"""Phone notes retain the original spelling of unambiguous paired comparisons."""
import unittest

from tests.cards.test_mobile_formula_input import capture
from ankiforge_ai.agent.collection import Problem


class PhoneSymbols(unittest.TestCase):
    def test_export_and_import_corpus(self):
        from pathlib import Path
        import json
        examples = json.loads((Path(__file__).parents[1] / "fixtures/phone_symbols.json").read_text("utf8"))
        for value in examples["keep"]:
            with self.subTest(value=value):
                self.assertEqual(capture(value)["source"], value)
        for value in examples["reject"]:
            with self.subTest(value=value), self.assertRaises(Problem):
                capture(value)

    def test_statistics(self):
        for value in ("p < α 且 n > 30", "α < β 且 γ > 0", "均值 < 中位数 且 样本量 > 30",
                      "样本均值 < 中位数，偏度 > 0", "Δ < 0 and β > 1.5", "x < y 且 z > 0"):
            with self.subTest(value=value):
                self.assertEqual(capture(value)["source"], value)

    def test_separate_markup_still_excluded(self):
        for value in ("<b>标签</b>", "<均值>", "p < α 且 n > 30 <b>标签</b>",
                      "p < α 且 n > 30 https://test.invalid", "α <β 且 γ > 2"):
            with self.subTest(value=value), self.assertRaises(Problem):
                capture(value)

    def test_mixed_conditions_keep_original_script(self):
        for text in ("x ≤ y 且 z ≥ 0", "α₁ < β₂ 且 γ² > −1.5", "p < α and 样本量 > 30",
                     "−2 < μ₁ 且 χ² > 0", "x_1 < y_2 与 z^2 > -5", "均值 < μ 且 n ≥ 12"):
            with self.subTest(text=text):
                self.assertEqual(capture(text)["source"], text)
        for text in ("α<β 且 γ>0", "均值<中位数，样本量>30", "x < median 且 n > 30"):
            with self.subTest(text=text), self.assertRaisesRegex(Problem, "小于"):
                capture(text)
