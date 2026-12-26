"""Batch scope must remain distinct from final write selection."""
from __future__ import annotations

import unittest

from ankiforge_ai.ui.batch_logic import matching, retain, restore, revision, content_status, request_status
from ankiforge_ai.ui.review_content import preview
from ankiforge_ai.ui.review_summary import needs_attention


def rows():
    return [
        dict(id="a", selected=True, front="请求建议", back="Any ideas?", section_title="口语",
             practice="主动表达", preview_cards=2, extra="保留助记"),
        dict(id="b", selected=True, front="请求建议", duplicate=True, preview_cards=1),
        dict(id="c", selected=False, front="拒绝建议", check={"decision": "uncertain", "reason": "语境不明"}),
        dict(id="d", selected=True, front="拒绝邀请", review={"changes": ["题面"]}),
    ]


class ScopeTest(unittest.TestCase):
    def test_trial_accepts_only_a_new_check_on_the_same_faces(self):
        from ankiforge_ai.ui.batch_logic import only_checks
        item = dict(rows()[0], faces=[dict(question="a", answer="b")])
        before = dict(id="one", version=1, state="draft", items=[item], snapshot="x")
        checked = dict(item, check=dict(decision="keep"))
        after = dict(before, version=2, items=[checked], snapshot="y")
        self.assertTrue(only_checks(before, after))
        local = dict(before, _rehearsal="before")
        updated = dict(after, _rehearsal="after")
        self.assertTrue(only_checks(local, updated))
        self.assertFalse(only_checks(local, after))
        self.assertFalse(only_checks(local, dict(updated, items=[item])))
        for field in (dict(faces=[]), dict(selected=False), dict(evidence=["other"]),
                      dict(_selection_basis="different"), dict(duplicate=True), dict(back="新答"), dict(conflict="已变更")):
            self.assertFalse(only_checks(before, dict(after, items=[checked | field])))
            self.assertFalse(only_checks(local, dict(updated, items=[checked | field])))
        for field in (dict(state="done"), dict(deck="new"), dict(waiting_edit={}), dict(version=3)):
            self.assertFalse(only_checks(before, after | field))

    def test_receipt_distinguishes_new_and_retained_cards(self):
        from ankiforge_ai.ui.batch_logic import card_receipt
        actual = [dict(status="updated", card_ids=[23, 25]), dict(status="created", card_ids=[45]),
                  dict(status="skipped", card_ids=[19])]
        self.assertEqual(card_receipt(actual), "新增 1 张卡 · 原位保留 2 张卡")
        self.assertEqual(card_receipt(actual[:1]), "新增 0 张卡 · 原位保留 2 张卡")
        self.assertEqual(card_receipt(actual[1:]), "共 1 张卡片")

    def test_pending_edit_is_distinct_from_confirmation_and_handles_expiry(self):
        task = dict(feedback=dict(reason="题意不清", count=2, note="请补背景"),
                    waiting_edit=dict(count=2, requirements="请保留原单位", action="condition",
                                      expires_at="2099-01-01T00:01:00Z"))
        message = request_status(task)
        for label in ("题意不清", "等待 Agent", "2 条笔记", "当前版", "作废", "请保留原单位"):
            self.assertIn(label, message)
        task["waiting_edit"]["positions"] = [2, 5]
        self.assertIn("第 2、5 条", request_status(task))
        incoming = request_status(task, incoming=8)
        self.assertNotIn("等待 Agent", incoming)
        self.assertIn("第 8 版", incoming)
        self.assertIn("题意不清", incoming)
        task["waiting_edit"]["expires_at"] = "2020-01-01T00:01:00Z"
        self.assertNotIn("等待 Agent", request_status(task))

    def test_query_combines_chapter_or_direction_with_state(self):
        items = rows()
        for mode, query, expected in [
            ("kept", "口语", [0]), ("all", "主动", [0]), ("all", "aNY", [0]),
            ("duplicate", "建议", [1]), ("excluded", "", [2]), ("attention", "", [2]),
            ("changed", "", [3]), ("kept", "", [0, 3]), ("all", "德语", []),
        ]:
            with self.subTest(mode=mode, query=query):
                self.assertEqual(matching(items, mode, query), expected)

    def test_undo_only_changes_marked_selection_not_interleaved_edits(self):
        items = rows()
        items[1]["front"] = "其他组的重复项"
        undo = retain(items, [0, 2], False)
        self.assertEqual([i["selected"] for i in items], [False, True, False, True])
        items[0]["extra"] = "手动修改"
        items[1]["selected"] = False
        restore(items, undo)
        self.assertEqual([i["selected"] for i in items], [True, False, False, True])
        self.assertEqual(items[0]["extra"], "手动修改")

    def test_disabling_a_group_winner_does_not_promote_a_hidden_duplicate(self):
        items = rows()
        undo = retain(items, [0], False)
        self.assertEqual([i["selected"] for i in items], [False, False, False, True])
        restore(items, undo)
        self.assertEqual(items, rows())

    def test_current_review_advice_and_result_are_separate(self):
        items = rows()
        items[0]["status"] = "created"
        items[0]["check"] = dict(decision="keep", uncovered="例句出处未核实")
        items[3]["status"] = "updated"
        items[3]["review"] = dict(state="recorded", record=dict(decision="optional"))
        self.assertTrue(needs_attention(items[0]))
        self.assertFalse(needs_attention(items[3]))
        status = content_status(items)
        self.assertIn("轻量 1", status)
        self.assertIn("增强 1", status)
        self.assertIn("待核对 1", status)
        self.assertNotIn("写入", status)
        self.assertNotIn("通过", status)

    def test_delta_matches_ids_and_only_shows_changes(self):
        a, b, *_ = rows()
        after = dict(a, back="What do you suggest?", preview_cards=1, reverse=False)
        diff = revision([b, dict(a, reverse=True)], after)
        self.assertEqual([c["field"] for c in diff["changes"]], ["back", "reverse"])
        self.assertEqual((diff["before"], diff["after"]), (2, 1))
        self.assertFalse(revision([b], after))
        self.assertFalse(revision([b, after], after))

    def test_ordinal_swap_is_a_structure_proposal_even_for_equal_counts(self):
        face = dict(direction="cloze", ord=2, question="待挖空", answer="原生背面")
        item = dict(selected=True, front="{{c3::采样}}", back="", edit_target={"ords": [0]},
                    target_note_id=12, diff=[dict(field="front", before="{{c1::采样}}", after="{{c3::采样}}")],
                    directions=[dict(ord=2, direction="cloze")])
        page = preview(item, 1, True, lambda _: "card", [face])
        self.assertIn("结构变更", page)
        self.assertIn("移除 c1", page)
        self.assertIn("新增 c3", page)
        self.assertNotIn("保留原有卡片和复习记录", page)

    def test_summary_contains_inert_practice_check_issues_and_cloze_context(self):
        item = dict(selected=True, front="建议 {{c2::recommend::动词}}", back="说明",
                    practice="<img src=x>", section_title="A & B",
                    check=dict(decision="revise", reason="缺上下文</p><script>",
                               category="goal", uncovered="正式场合未测试"))
        face = dict(direction="cloze", ord=1, question="原生正面", answer="原生背面")
        html = preview(item, 1, True, lambda _: "card", [face])
        self.assertIn("建议 [动词]", html)
        self.assertIn("目标偏离", html)
        self.assertIn("缺上下文&lt;", html)
        self.assertIn("正式场合未测试", html)
        self.assertIn("A &amp; B", html)
        self.assertIn("&lt;img src=x&gt;", html)
        self.assertNotIn("<script>", html)
        self.assertNotIn("{{c", html)
        self.assertNotIn("未测试", html[html.index('class="sides"'):])
