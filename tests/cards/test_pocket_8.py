"""Pocket 8 is opt-in. Existing templates, approval and the HTML guard stay intact."""
from copy import deepcopy
from types import SimpleNamespace
import unittest

from ankiforge_ai.agent import collection, templates
from ankiforge_ai.agent.portable_fields import validate_fields
from ankiforge_ai.anki_writer.field_content import plain_text_from_anki_html
from ankiforge_ai.ui.review_content import PassiveHTML
from tests.cards.test_pocket_guide import Models, practice_image


class Pocket8(unittest.TestCase):
    def setUp(self):
        self.col = SimpleNamespace(models=Models())
        self.old = [templates.create_basic(self.col, study=True, study_version=n) for n in range(1, 8)]
        self.before = deepcopy(self.old)
        self.model = templates.create_basic(self.col, study=True, study_version=8)
        self.plan = templates.analyze(self.model)

    def test_only_exact_model_allowed(self):
        self.assertEqual(self.old, self.before)
        self.assertTrue(self.plan.pocket8 and self.plan.contextual and self.plan.portable)
        self.assertFalse(any(templates.analyze(old).pocket8 for old in self.old))
        with self.assertRaises(templates.TemplateError):
            templates.create_basic(self.col, study=True, study_version=8)
        for key, edit in (("afmt", "<script>0</script>"), ("qfmt", "{{Back}}")):
            copy = deepcopy(self.model)
            copy["tmpls"][0][key] += edit
            with self.assertRaises(templates.TemplateError):
                templates.analyze(copy)
        for token in ("safe-area-inset-" + side for side in ("top", "right", "bottom", "left")):
            self.assertIn(token, self.model["css"])

    def test_preview_cannot_execute_scripts(self):
        from ankiforge_ai.agent.card_faces.pocket_8 import SCRIPT
        with self.assertRaises(ValueError):
            PassiveHTML.checked(SCRIPT)
        self.assertNotIn("{{", SCRIPT)
        for token in ("fetch", "pycmd", "location", "localStorage", "innerHTML", "eval(", "http:"):
            self.assertNotIn(token, SCRIPT)
        prompt = "读图 420 ms 的 C1 − C1′，单位 μV"
        row = dict(schema=4, front=prompt, back="私有答案", png=practice_image("graph2.png"), evidence=[])
        front, back, extra, _, guide = collection.fields(row, plan=self.plan)
        self.assertNotIn("私有答案", front + guide)
        self.assertNotIn("script", front + guide)
        self.assertEqual(guide.count('name="af-range-'), 3)
        self.assertEqual(collection._stored_key(front), collection.duplicate_key(row))
        card = SimpleNamespace(question=lambda: "q" + SCRIPT, answer=lambda: "a" + SCRIPT)
        note = SimpleNamespace(ephemeral_card=lambda _: card, fields=[front, back])
        preview, = templates.render(self.plan, note)
        self.assertEqual((preview["question"], preview["answer"]), ("q", "a"))
        card.question = lambda: "<script>0</script>" + SCRIPT
        with self.assertRaises(ValueError):
            PassiveHTML.checked(templates.render(self.plan, note)[0]["question"])

    def test_terms_before_fold(self):
        from scripts.trial.course_questions import sample
        for seed, variant, expected in (("a7e9c623a704c9ee", None, "4-16=-12"),
                                        ("4083ad86b97cf82a", 0, "=-8"), ("bad274d99f0af098", 0, "=-6")):
            row = dict(sample("night_miss_" + seed, variant=variant), schema=4, locator="合成例题")
            front, back, *_ = collection.fields(row, plan=self.plan)
            validate_fields((front, back))
            self.assertEqual(plain_text_from_anki_html(front).strip(), row["front"])
            lead, proof = back.split('<details class="af-follow">')
            self.assertEqual(lead.count('class="af-pair"'), row["back"].count(r"\to "))
            self.assertIn(expected, lead)
            self.assertIn("零贡献示例", lead)
            self.assertIn(r"\times", proof)

    def test_preserve_unrecognized_lines(self):
        text = "草稿\n" + "请留在这里。" * 40 + "\n这也是正文\n" + r"\[x+" + "\n" + r"y\]"
        _, back, *_ = collection.fields(dict(schema=4, front="?", back=text), plan=self.plan)
        self.assertEqual(plain_text_from_anki_html(back).strip(), text)
        self.assertNotIn("<details", back)
