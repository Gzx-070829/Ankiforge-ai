"""Status can count cards, but must not produce or reuse an approval preview."""

from copy import deepcopy
from random import Random
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from ankiforge_ai.agent import existing, templates
from ankiforge_ai.agent.collection import Problem, Target
from tests.cards.test_agent_images import encoded, png
from tests.cards.test_agent_templates import basic, cloze


class StatusTarget(unittest.TestCase):
    def setUp(self):
        self.note = SimpleNamespace(
            fields=[], add_tag=Mock(), cloze_numbers_in_fields=Mock(),
            ephemeral_card=Mock(return_value=SimpleNamespace(question=lambda: "Q", answer=lambda: "A")),
        )
        self.target = Target(SimpleNamespace(path=__file__, crt=1, new_note=lambda model: self.note))
        self.target.normalize = True
        self.target.model = basic()
        self.target.plan = templates.analyze(self.target.model)
        self.item = dict(schema=3, marker="local", front="Cafe\u0301", back="Coffee",
                         extra="", quote="", locator="", png=encoded(png()))

    def test_no_ephemeral_cards_or_inline_media_and_no_cached_results(self):
        for schema in (1, 2, 3):
            item = dict(self.item, schema=schema)
            original = deepcopy(item)
            with patch.object(self.note, "ephemeral_card", side_effect=AssertionError):
                faces = self.target.status_faces(item)
            self.assertEqual(faces, [dict(ord=0, direction="forward")])
            self.assertEqual(item, original)
            self.assertIn("Café", self.note.fields[0])
            self.assertNotIn(self.item["png"], self.note.fields[0])
            faces[0]["direction"] = "changed"
            full, = self.target.previews(item)
            self.assertEqual(full, dict(ord=0, direction="forward", question="Q", answer="A"))
            self.assertIn(self.item["png"], self.note.fields[0])
            with self.assertRaises(Problem):
                self.target.status_faces(dict(item, png="broken"))

    def test_native_numbering_and_per_note_preview_limits(self):
        self.target.plan = cloze()
        self.note.cloze_numbers_in_fields.return_value = [4, 2]
        item = dict(self.item, front="{{c4::red}} {{c2::blue}} {{c4::green}}")
        self.assertEqual(self.target.status_faces(item),
                         [dict(ord=1, direction="cloze"), dict(ord=3, direction="cloze")])
        self.note.cloze_numbers_in_fields.return_value = [4]
        self.reject_both(item, "Anki 识别")
        self.reject_both(dict(item, back="{{c1::hidden}}"), "补充或来源")
        self.reject_both(dict(item, front="{{c4::invalid"), "挖空格式")

        for count in (30, 31):
            numbers = list(range(1, count + 1))
            self.note.cloze_numbers_in_fields.return_value = numbers
            item["front"] = "".join("{{c%d::a}}" % n for n in numbers)
            if count == 31:
                self.reject_both(item, "卡片或重复图片太多")
            else:
                self.assertEqual(len(self.target.status_faces(item)), 30)
                row = Random(19)
                raw = b"".join(b"\0" + row.randbytes(1200) for _ in range(400))
                image = encoded(png(width=400, height=400, raw=raw))
                self.reject_both(dict(item, png=image), "卡片或重复图片太多")
        self.note.ephemeral_card.assert_not_called()

    def test_plain_fields_and_template_mismatches_remain_blocking(self):
        self.reject_both(dict(self.item, front="\n"), "非空")
        self.reject_both(dict(self.item, back=" "), "非空")
        self.reject_both(dict(self.item, reverse=True), "反向卡")
        self.reject_both(dict(self.item, occlusions=[{}]), "图片遮挡")

    def test_edit_preserves_reverse_gate_and_rejects_unwritable_supplements(self):
        model = self.target.model
        model["flds"].append(dict(name="Flip"))
        model["tmpls"].append(dict(qfmt="{{#Flip}}{{Meaning}}{{/Flip}}", afmt="{{Term}}"))
        model["req"].append([1, "all", [1, 2]])
        self.target.plan = templates.analyze(model)
        item = dict(self.item, png="", reverse=True)
        item["edit_target"] = dict(before=existing._body(item), raw=["Cafe&#769;", "Coffee", "yes"])
        item["back"] = "A coffee"
        self.assertEqual(self.target.status_faces(item),
                         [dict(ord=0, direction="forward"), dict(ord=1, direction="reverse")])
        self.assertEqual(self.note.fields[0], "Cafe&#769;")
        self.assertEqual(self.note.fields[2], "yes")
        self.reject_both(dict(item, extra="new"), "独立的补充")
        self.assertEqual(self.target.status_faces(dict(item, reverse=False)),
                         [dict(ord=0, direction="forward")])

    def reject_both(self, item, message):
        for call in (self.target.status_faces, self.target.previews):
            with self.assertRaisesRegex(Problem, message):
                call(item)
