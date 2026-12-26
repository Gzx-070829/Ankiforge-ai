"""Read operation labels only from public prompts and a validated chart."""
import unittest

from ankiforge_ai.agent import collection, figure_windows as plots, templates
from ankiforge_ai.agent.portable_fields import validate_fields, PortableError
from tests.cards.test_pocket_guide import practice_image, Models, SimpleNamespace


class Reading(unittest.TestCase):
    def test_units_and_direction(self):
        for plot, question, operation, uncertainty in (
            (plots._EVENT, "400 ms 的 A−B，单位 μV", "400 ms · A − B", "均值 ± 1 SD"),
            (plots._EVENT, "−100 ms 时，B 减去 A 为多少？", "−100 ms · B − A", "均值 ± 1 SD"),
            (plots._FRONTAL, "求刺激后 320 ms 的 |A−B|。", "320 ms · |A − B|", "均值 ± 1 SE"),
            (plots._PZ, "225 毫秒时求 L−R 的绝对值。", "225 ms · |L − R|", "均值的 90% 置信区间"),
            (plots._PULSE, "240 ms 时求 C1′−C1 的有符号差。", "240 ms · C1′ − C1", ""),
            (plots._FCZ, "求 180 ms 时的 T-N。", "180 ms · T − N", "均值 ± 2 SE"),
        ):
            with self.subTest(prompt=question):
                self.assertEqual(plots.reading(plot, question), operation + "（μV）")
                self.assertEqual(plot.error, uncertainty)
        self.assertIn("T SE", plots._table(plots._FCZ))
        self.assertNotIn("T SD", plots._table(plots._FCZ))

    def test_unknown_or_ambiguous_never_inferred(self):
        self.assertFalse(plots.reading(None, "400 ms A−B"))
        for q in ("300–400 ms 求 A−B", "刺激前 100 ms 求 B−A", "0.2 s 和 400 ms 求 A−B",
                  "400 ms 时要用 A−B 还是 B−A？", "250 ms 求 A−B", "400 ms 不要用 B−A",
                  "400 ms 方差 A−A", "400 ms A−B+C", "400 ms 求 −(A−B)", "400 ms (A−B)²",
                  "400 ms |B−A| 的有符号差", "400 ms A−B (mV)", "100 ms 前 求 A−B"):
            with self.subTest(q=q):
                self.assertEqual(plots.reading(plots._EVENT, q), "")
        fragment = plots._context(None, "未知图 <a> & B−A")
        self.assertIn("回看题干", fragment)
        self.assertIn("&lt;a&gt; &amp;", fragment)
        self.assertNotIn("μV", fragment)

    def test_only_the_offline_window_group_is_permitted(self):
        model = templates.create_basic(SimpleNamespace(models=Models()), study=True, study_version=6)
        plan = templates.analyze(model)
        row = dict(schema=4, front="420 和 480 ms 的 C1−C1′ 都一样吗？", back="不能出现在图上",
                   extra="不得提前出现", png=practice_image("graph2.png"), evidence=[])
        original_key = collection.duplicate_key(row)
        front, *_, guide = collection.fields(row, plan=plan)
        self.assertNotIn(row["back"], front + guide)
        self.assertNotIn(row["extra"], front + guide)
        self.assertIn("回看题干", guide)
        self.assertEqual(guide.count('name="af-range-'), 3)
        self.assertEqual(original_key, collection.duplicate_key(row))
        validate_fields([guide])
        for changed in (guide.replace("af-range-", "window-"), guide.replace("af-window", "foreign"),
                        guide.replace("af-range-", "af-range-1")):
            with self.assertRaises(PortableError):
                validate_fields([changed])
