"""Provider draft handoff: real session, no collection writes or real provider."""

import json
from dataclasses import replace
from types import SimpleNamespace
import unittest
from unittest.mock import Mock

from ankiforge_ai.document import SourceLocation, SourceSpan
from ankiforge_ai.ui.beginner_ai_card_drafts import parse_beginner_ai_card_drafts
from ankiforge_ai.ui.beginner_flow_models import BeginnerFlowSession
from ankiforge_ai.ui.workbench_factory import local_batch, local_decks, local_source


class WorkbenchFactoryTests(unittest.TestCase):
    def setUp(self):
        self.source = "借阅证可借书。阅览证只能在馆内阅读。"
        self.session = BeginnerFlowSession()
        self.session.update_material(self.source)
        result = parse_beginner_ai_card_drafts(json.dumps([
            {"front": "哪些证件可借书？", "back": "借阅证", "source_excerpt": "借阅证可借书。"},
            {"front": "只想在馆内阅读可用哪张证件？", "back": "阅览证"},
            {"front": "仅凭阅览证是否可以借书？", "back": "不可以。", "source_excerpt": "凭空生成"},
        ]))
        self.assertTrue(result.success)
        self.session.apply_ai_candidate_card_drafts(result.drafts)
        self.cards = self.session.candidate_card_previews

    def batch(self, select):
        return local_batch(self.session, self.session.candidate_card_previews,
                           self.source, [], "zh", select)

    def test_missing_and_unmatched_evidence_can_be_repaired_or_skipped_individually(self):
        select = Mock(side_effect=["阅览证只能在馆内阅读。", ""])
        self.session.replace_candidate_content(self.cards[0].id, "借书应使用哪张证件？", "借阅证。")
        source, items = self.batch(select)
        self.assertEqual(source, self.source)
        self.assertEqual(len(items), 2)
        self.assertEqual(items[0]["front"], "借书应使用哪张证件？")
        self.assertTrue(items[0]["selected"])
        self.assertEqual(items[1]["quote"], "阅览证只能在馆内阅读。")
        self.assertEqual([c.args[0].id for c in select.call_args_list], [c.id for c in self.cards[1:]])
        self.assertEqual(self.session.candidate_review_decisions, {})
        self.assertEqual(len(self.session.candidate_card_previews), 3)

    def test_discard_is_respected_and_cancel_preserves_all_edits(self):
        self.session.set_candidate_review_decision(self.cards[1].id, "skip_for_now")
        self.assertIsNone(self.batch(lambda *_: None))
        select = Mock(return_value="阅览证只能在馆内阅读。")
        source, items = self.batch(select)
        self.assertEqual(len(items), 2)
        select.assert_called_once_with(self.cards[2], source)

    def test_unsupported_manual_source_cannot_enter_draft(self):
        with self.assertRaises(ValueError):
            self.batch(lambda *_: "不在原文中")

    def test_full_import_retains_real_page_and_does_not_expose_path(self):
        block = SimpleNamespace(text=self.source, location=SourceLocation(page=7))
        first = SimpleNamespace(text="文" * 100001, location=None)
        doc = SimpleNamespace(source_label="private/path/example.pdf",
                              sections=[SimpleNamespace(blocks=[first, block])])
        full, positions = local_source("truncated", [doc])
        source, items = local_batch(self.session, self.cards[:1], full, positions, "zh", Mock())
        self.assertEqual(source, "借阅证可借书。")
        self.assertIn("第 7 页", items[0]["locator"])
        self.assertIn("100003", items[0]["locator"])
        self.assertIn("example.pdf", items[0]["locator"])
        self.assertNotIn("private", items[0]["locator"])

    def test_only_normal_decks_and_current_id_are_returned(self):
        decks = SimpleNamespace(
            all_names_and_ids=lambda: [SimpleNamespace(id=i, name=str(i)) for i in (1, 2, 3)],
            current=lambda: {"id": 3}, get=lambda i: {"dyn": i == 2},
        )
        choices, current = local_decks(SimpleNamespace(decks=decks))
        self.assertEqual([x.id for x in choices], [1, 3])
        self.assertEqual(current, 3)

    def test_repeated_excerpt_prefers_real_document_and_block_over_first_hit(self):
        def document(name, rows):
            blocks = [
                SimpleNamespace(block_id=f"b{n}", text=text, location=SourceLocation(page=n))
                for n, text in enumerate(rows, 1)
            ]
            return SimpleNamespace(document_id=name, source_label=name + ".pdf",
                                   sections=[SimpleNamespace(blocks=blocks)])

        quote = self.cards[0].source_excerpt
        source, positions = local_source("", [
            document("first", ["前言\r\n" + quote]),
            document("second", [quote, "示例\r\n" + quote]),
        ])
        span = SourceSpan(document_id="second", source_label="second.pdf", block_id="b2")
        for card in (replace(self.cards[0], source_span=span),
                     replace(self.cards[0], source_location=SourceLocation(page=2)),
                     replace(self.cards[0], source_span=replace(span, block_id=None,
                                                               locator_kind="page", locator_value="2"))):
            with self.subTest(card=card):
                text, (item,) = local_batch(self.session, [card], source, positions, "zh", Mock())
                self.assertNotIn("\r", text)
                self.assertEqual(item["offset"], text.rindex(quote))
                self.assertIn("second.pdf", item["locator"])
                self.assertIn("第 2 页", item["locator"])
                self.assertIn("多处匹配", item["locator"])

    def test_ambiguous_paste_uses_a_marked_first_match_with_normalized_offsets(self):
        card = replace(self.cards[0], source_excerpt="重复\r\n内容")
        source = "标题\r\n重复\r\n内容\r\n重复\r\n内容"
        text, (item,) = local_batch(self.session, [card], source, [], "zh", Mock())
        self.assertEqual(text, source.replace("\r\n", "\n"))
        self.assertEqual(item["quote"], "重复\n内容")
        self.assertEqual(item["offset"], len("标题\n"))
        self.assertIn("多处匹配", item["locator"])

    def test_stale_page_does_not_override_actual_evidence(self):
        old = SimpleNamespace(block_id="old", text="无关材料", location=SourceLocation(page=7))
        correct = SimpleNamespace(block_id="new", text=self.source, location=SourceLocation(page=9))
        doc = SimpleNamespace(document_id="guide", source_label="guide.pdf",
                              sections=[SimpleNamespace(blocks=[old, correct])])
        text, positions = local_source("", [doc])
        span = SourceSpan(document_id="guide", source_label="guide.pdf", block_id="old")
        card = replace(self.cards[0], source_span=span, source_location=old.location)
        _, (item,) = local_batch(self.session, [card], text, positions, "zh", Mock())
        self.assertIn("第 9 页", item["locator"])
        self.assertNotIn("第 7 页", item["locator"])
        self.assertEqual(item["offset"], len(old.text) + 1)

    def test_compact_payload_offsets_point_to_each_excerpt_not_original_text(self):
        quote = self.cards[0].source_excerpt
        source = "前" * 100001 + quote + "\n" + quote
        text, items = local_batch(self.session, [self.cards[0], self.cards[0]], source, [], "zh", Mock())
        self.assertEqual(text, quote + "\n" + quote)
        self.assertEqual([x["offset"] for x in items], [0, len(quote) + 1])
        for item in items:
            self.assertIn("原文 #100002", item["locator"])
            self.assertIn("多处匹配", item["locator"])
            self.assertLessEqual(len(item["locator"]), 100)
            self.assertTrue(text.startswith(quote, item["offset"]))

class NativeWorkbenchTests(unittest.TestCase):
    def test_distinct_passages_and_unmatched_card_reach_service(self):
        from ankiforge_ai.agent.inputs import new_cards

        text = "白班核对记录。\r\n夜班检查设备。\r\n组长负责交接。"
        session = BeginnerFlowSession()
        session.update_material(text)
        output = parse_beginner_ai_card_drafts(json.dumps([
            dict(front="谁核对记录，谁交接？", back="白班核对，组长交接。",
                 source_excerpts=["白班核对记录。", "组长负责交接。"]),
            dict(front="谁检查设备？", back="夜班检查设备。", source_excerpt="错误摘录"),
            dict(front="谁维修设备？", back="维修班。"),
        ]))
        session.apply_ai_candidate_card_drafts(output.drafts)
        source, items = local_batch(session, session.candidate_card_previews, text, [], "zh")
        loaded = new_cards(dict(source=source, items=items), "workbench")
        self.assertEqual(["summary", "summary"], [r["kind"] for r in loaded[0]["evidence"]])
        self.assertEqual([1, 3], [r["line"] for r in loaded[0]["evidence"]])
        self.assertEqual("workbench", loaded[0]["evidence"][1]["origin"])
        for item in loaded[1:]:
            self.assertFalse(item["selected"])
            self.assertEqual("uncertain", item["evidence"][0]["kind"])
            self.assertIn("待核实", item["locator"])
        self.assertIn("夜班检查设备。", loaded[1]["quote"])
        self.assertNotIn("维修班", loaded[2]["quote"])

    def test_large_source_compaction_retains_multiple_evidence_and_photo(self):
        from ankiforge_ai.agent.workbench import local_task_id

        session = BeginnerFlowSession()
        session.update_material("甲项。乙项。")
        output = parse_beginner_ai_card_drafts(json.dumps([
            dict(front="哪些项？", back="甲乙。", source_excerpts=["甲项。", "乙项。"]),
        ]))
        session.apply_ai_candidate_card_drafts(output.drafts)
        cards = session.candidate_card_previews
        text, items = local_batch(session, cards, "甲项。" + "隔" * 100000 + "乙项。", [], "zh",
                                  images={cards[0].id: dict(image="fixture", caption="图注")})
        self.assertEqual("甲项。\n乙项。", text)
        self.assertEqual([0, 4], [r["offset"] for r in items[0]["evidence"]])
        self.assertEqual("fixture", items[0]["image"])
        self.assertEqual("图注", items[0]["caption"])
        request = dict(items=items, source=text, deck_id=9)
        key = local_task_id(request)
        self.assertEqual(key, local_task_id(json.loads(json.dumps(request, sort_keys=True))))
        self.assertNotEqual(key, local_task_id(dict(request, deck_id=10)))
        items[0]["caption"] = "改过"
        self.assertNotEqual(key, local_task_id(request))

    def test_provider_guidance_is_per_request_not_a_secret_or_path(self):
        from ankiforge_ai.agent.workbench import LearningRequest, method_for
        from ankiforge_ai.pipeline.generation_settings import GenerationSettings
        from ankiforge_ai.ui.beginner_ai_card_drafts import BeginnerAIProviderRuntimeSettings, _build_payload
        from ankiforge_ai.ui.universal_document_generation_adapter import BoundedProviderGenerationAdapter

        prefs = dict(level="beginner", known="private-123", budget=2, direction="recognition")
        goal = "请用英语主动表达"
        request = LearningRequest(method_for("concept", goal), goal, prefs)
        settings = request.limit(GenerationSettings())
        self.assertEqual((2, 2, 2), (settings.preferred_card_min, settings.preferred_card_max,
                                     settings.card_hard_max))
        runtime = BeginnerAIProviderRuntimeSettings("local", "https://example.invalid", "fixture",
                                                    "secret-code", learning_request=request)
        payload = _build_payload(runtime, "两句材料。", settings=settings)
        self.assertNotIn(goal, payload["messages"][0]["content"])
        self.assertIn("自己说完整句", payload["messages"][1]["content"])
        self.assertNotIn("private-123", str(payload))
        self.assertNotIn("secret-code", str(payload))
        self.assertNotIn(goal, repr(runtime) + str(runtime.to_safe_dict()))
        self.assertEqual("visual", method_for("concept", "看图解释曲线"))
        self.assertEqual("formula", method_for("formula_rule", "分析关系"))
        client = Mock()
        adapter = BoundedProviderGenerationAdapter(runtime, settings, provider_client_factory=lambda: client)
        adapter._complete(system_prompt="Generate", user_prompt='{"material":"abc"}', purpose="generate")
        data = json.loads(client.complete_json.call_args.kwargs["user_prompt"])
        self.assertEqual(request.provider_data(), data["learning_request"])
        self.assertNotIn("private-123", str(data))
        self.assertIn("private-123", str(replace(request, share_text=True).provider_data()))
