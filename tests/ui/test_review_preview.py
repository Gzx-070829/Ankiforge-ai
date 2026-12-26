"""Review annotations must never become card markup or endorsements."""
from __future__ import annotations

import unittest

from ankiforge_ai.ui.review_content import preview
from ankiforge_ai.ui.review_summary import answer_summary


def render(review, **changes):
    item = dict(selected=True, front="标记是什么颜色？", back="绿色", evidence=[])
    item.update(changes)
    face = dict(direction="forward", ord=0, question="原生题面", answer="原生背面")
    return preview(dict(item, review=review), 1, True, lambda _: "card", [face])


class ReviewPreviewTest(unittest.TestCase):
    def test_short_multiline_calculation_is_immediate_but_long_text_remains_expandable(self):
        short = "开头 3 分钟多进了 1 升。\n前 3 分钟：2 升/分 × 3 分 = 6 升\n接着 1 分钟：5 升/分 × 1 分 = 5 升\n相差 6 − 5 = 1 升"
        self.assertNotIn("展开完整答案", render({}, back=short))
        long = short + "\n" + ("演算细节" * 100)
        page = render({}, back=long)
        self.assertIn("展开完整答案", page)
        self.assertIn("演算细节" * 100, page)

    def test_recommendation_cannot_hide_partial_coverage_in_a_closed_section(self):
        record = dict(method="same_session", decision="keep", category="correct",
                      time="2026-12-12T20:53:52Z", uncovered="未核实原图。")
        page = render(dict(state="recorded", record=record))
        self.assertIn("建议保留 · 部分内容未核实</summary>", page)
        self.assertNotIn("部分内容未核实", render(dict(state="recorded", record=dict(record, uncovered=""))))

    def test_transport_reuses_only_exact_proof_image_after_validating_each_native_face(self):
        item = dict(selected=True, front="标记？", back="红色", png="YWJj")
        same = '<img src="data:image/png;base64,YWJj" style="max-width:100%;height:auto">'
        other = '<img src="data:image/png;base64,YWJk">'
        face = dict(direction="forward", ord=0, question=same, answer=same + other)
        page = preview(item, 1, True, lambda _: "card", [face])
        self.assertEqual(page.count("base64,YWJj"), 1)
        self.assertEqual(page.count("data-af-copy"), 2)
        self.assertIn(other, page)
        self.assertEqual(face["question"], same)
        for invalid in ('<img data-af-copy="">', same.replace("style=", "onclick=")):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                preview(item, 1, True, lambda _: "card", [dict(face, answer=invalid)])

    def test_cloze_summary_uses_native_ordinals_excluding_hints_and_explanations(self):
        item = dict(front="{{c1::甲::提示}}与{{c1::乙}}求{{c4::丙}}。", back="补充")
        faces = [dict(direction="cloze", ord=n) for n in (0, 3)]
        summary = answer_summary(item, faces)
        self.assertIn("甲、乙", summary)
        self.assertIn("c4", summary)
        self.assertIn("丙", summary)
        self.assertNotIn("提示", summary)
        self.assertNotIn("补充", summary)
        self.assertNotIn("{{c", summary)

    def test_stale_review_displays_reason_and_answer_without_old_verdict(self):
        review = dict(state="stale", reasons=["答案来自另一张图，请核对原图。"],
                      changes=["图片", "答案"], record=dict(reason="旧结论", decision="keep"))
        page = render(review)
        self.assertLess(page.index("绿色"), page.index("原生题面"))
        self.assertIn("答案来自另一张图", page)
        self.assertIn("图片、答案", page)
        self.assertNotIn("旧结论", page)
        self.assertNotIn("建议保留", page)

    def test_agent_text_is_inert_and_current_limits_are_visible(self):
        record = dict(method="same_session", decision="uncertain", category="unsupported",
                      time="2026-12-12T19:00:00Z", independent_answer="无法确定",
                      evidence="附图右侧", reason="缺单位", suggestion="请补充原图",
                      uncovered="图例缺失</summary><script>alert(1)</script>")
        page = render(dict(state="recorded", record=record), back="<img src=x>")
        self.assertIn("同一会话", page)
        self.assertIn("依据不足", page)
        self.assertIn("图例缺失&lt;", page)
        self.assertIn("&lt;img src=x&gt;", page)
        self.assertNotIn("<script>", page)
        self.assertNotIn("通过", page)

    def test_image_and_text_locations_distinguish_region_and_provenance(self):
        page = render(dict(state="unreviewed"), png="YWJj", evidence=[
            dict(kind="image", locator="标记右上", version="a" * 64, quote="",
                 roi=dict(x=703, y=10, w=226, h=177)),
            dict(kind="derived", locator="实验说明", line=2, offset=1615,
                 quote="温度不变", version="b" * 64)])
        self.assertIn("left:70.3%", page)
        self.assertIn("温度不变", page)
        self.assertIn("第 2 行", page)
        self.assertIn("标记右上", page)
        self.assertGreater(page.index("a" * 64), page.index("定位详情"))
        self.assertGreater(page.index("1616"), page.index("定位详情"))
        self.assertNotIn("定位详情", page[page.index('class="sides"'):])
