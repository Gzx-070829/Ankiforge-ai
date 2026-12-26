"""Regression tests for the opt-in layout, crop metadata and private rail."""
from copy import deepcopy
from types import SimpleNamespace
import unittest

from ankiforge_ai.agent import templates, inputs, dependencies, edits
from ankiforge_ai.agent.collection import Problem, duplicate_key, _stored_key, fields
from ankiforge_ai.anki_writer.field_content import plain_text_from_anki_html
from ankiforge_ai.ui.trial import Progress, navigation_name
from tests.cards.test_learning_card_fields import Models

IMAGE = ("iVBORw0KGgoAAAANSUhEUgAAAAIAAAABCAIAAAB7QOjdAAAAD0lEQVR4nGMQ"
         "MglbffY9AAdZAwSh3xl9AAAAAElFTkSuQmCC")
REF = dict(kind="image", locator="答案与文件名 · 第 9 页", roi=dict(x=30, y=100, w=750, h=540))


class LearningCardImages(unittest.TestCase):
    def setUp(self):
        col = SimpleNamespace(models=Models())
        self.old = templates.create_basic(col, study=True, study_version=2)
        self.model = templates.create_basic(col, study=True, study_version=3)
        self.plan = templates.analyze(self.model)
        self.row = dict(schema=3, front="读出数值", back="A & B\n也接受 <C>", png=IMAGE, evidence=[REF])

    def test_original_and_scoping(self):
        self.assertTrue(self.plan.layered)
        for rule in templates.scope_css(self.model["css"], "#face").rstrip("}").split("}"):
            for selector in rule.partition("{")[0].split(","):
                self.assertTrue(selector.strip().startswith("#face "))
        for key in ("qfmt", "afmt"):
            altered = deepcopy(self.model)
            altered["tmpls"][0][key] = self.old["tmpls"][0][key]
            with self.assertRaises(templates.TemplateError):
                templates.analyze(altered)
        self.assertNotIn("{{Back}}", self.model["tmpls"][0]["qfmt"])

    def test_retains_text_and_image_identity(self):
        cropped = dict(self.row, evidence=[dict(REF, practice_crop=True)])
        front, back, _, _ = fields(cropped, plan=self.plan)
        self.assertEqual(_stored_key(front), duplicate_key(cropped))
        self.assertEqual(front.count("<img"), 1)
        self.assertIn("afs-crop", front)
        self.assertNotIn("答案与文件名", front)
        self.assertNotIn("afs-crop", fields(cropped, plan=templates.analyze(self.old))[0])
        self.assertNotIn("afs-crop", fields(self.row, plan=self.plan)[0])
        self.assertNotEqual(dependencies.components(cropped), dependencies.components(self.row))
        self.assertEqual(plain_text_from_anki_html(back).strip(), self.row["back"])
        self.assertIn("afs-check", back)
        self.assertNotIn("afs-check", fields(dict(self.row, back="\\[a\n=b\\]"), plan=self.plan)[1])

    def test_multiline_response_is_not_split_at_the_greeting(self):
        prompt = "今天是周五。\n\n" + "Could you send the proofs before noon? " * 6 + "\n\n怎样委婉回应？"
        reply = "Hi Pat,\n\nI have a meeting this morning. Could I send the proofs after lunch?\n\nThanks,\nRae"
        body = reply + "\n\n自评时注意语气和可行的时间。"
        card = dict(schema=3, front=prompt, back=body)
        front, answer, _, _ = fields(card, plan=self.plan)
        self.assertIn("afs-passage", front)
        self.assertEqual(_stored_key(front), duplicate_key(card))
        self.assertEqual(plain_text_from_anki_html(answer).strip(), body)
        self.assertIn("afs-letter", answer)
        self.assertLess(answer.index("Rae"), answer.index("afs-check"))
        self.assertLess(answer.index("afs-check"), answer.index("自评"))

    def test_crop_must_be_explicit_unique_and_valid(self):
        crop = dict(REF, practice_crop=True)
        for refs in ([crop, crop], [dict(REF, practice_crop=1)], [dict(crop, roi=dict(REF["roi"], w=1000))],
                     [dict(kind="quote", locator="A", quote="B", practice_crop=True)],
                     [dict(kind="image", locator="A", practice_crop=True)]):
            with self.assertRaises(Problem):
                inputs._evidence(dict(evidence=refs), None, "agent", [])
        checked, = inputs._evidence(dict(evidence=[crop]), None, "agent", [])
        self.assertTrue(edits._editor_ref(checked)["practice_crop"])

    def test_rail_never_copies_text_and_rehides_after_edit(self):
        rows = [dict(self.row, selected=True, id=i, faces=[dict(ord=0, direction="forward")]) for i in "ab"]
        p = Progress(rows)
        aliases = {p.current.key: "温差"}
        def name():
            return navigation_name(p, p.queue[0], rows[0], "visual", aliases)
        self.assertEqual(name(), "看图练习")
        p.flip()
        self.assertEqual(name(), "图 · 9 页")
        p.move(1)
        p.flip()
        self.assertEqual(name(), "温差")
        self.assertNotIn("温差", str(p.snapshot()))
        rows[1]["faces"][0]["answer"] = "edited"
        p = Progress(rows, p.snapshot())
        self.assertEqual(name(), "图 · 9 页")
