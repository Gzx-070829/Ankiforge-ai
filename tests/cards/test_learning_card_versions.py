"""Both study layouts use identical data. Only complete, known pairs are trusted."""
from copy import deepcopy
from types import SimpleNamespace
import unittest

from ankiforge_ai.agent import templates
from ankiforge_ai.agent.collection import fields
from ankiforge_ai.ui.review_content import _side
from tests.cards.test_learning_card_fields import Models


class StudyVersions(unittest.TestCase):
    def setUp(self):
        self.col = SimpleNamespace(models=Models())
        self.legacy = templates.create_basic(self.col, study=True)
        self.initial = deepcopy(self.legacy)
        self.current = templates.create_basic(self.col, study=True, study_version=2)

    def test_opt_in_reuses_fields_and_preserves_customizations(self):
        self.assertEqual(self.legacy, self.initial)
        self.assertNotEqual(self.legacy["name"], self.current["name"])
        old, current = map(templates.analyze, (self.legacy, self.current))
        self.assertTrue(current.study)
        self.assertEqual(old, current)
        item = dict(schema=3, front="先求什么？", back=r"速度 \(v\)。", extra=r"\[v=s/t\]",
                    quote="速度等于路程除以时间。", locator="例题 1")
        self.assertEqual(fields(item, plan=old), fields(item, plan=current))
        self.current["css"] = "我的自定义样式"
        with self.assertRaises(templates.TemplateError):
            templates.create_basic(self.col, study=True, study_version=2)
        self.assertEqual(self.col.models[templates.card_faces.learning_2.NAME]["css"], "我的自定义样式")
        self.assertEqual(self.legacy, self.initial)

    def test_preview_isolated_and_never_trusts_partial_matches(self):
        css = self.current["css"]
        card, = self.current["tmpls"]
        self.assertEqual(card["qfmt"].count("{{"), 1)
        self.assertIn("{{Front}}", card["qfmt"])
        for side, key in (("question", "qfmt"), ("answer", "afmt")):
            face = {"ord": 0, side: f"<style>{css}</style>{card[key]}"}
            markup = _side(face, side, "预览", 0, "card nightMode", None)
            self.assertIn(f"#af-0-0-{side} .afs-sheet", markup)
            mixed = deepcopy(self.current)
            mixed["tmpls"][0][key] = self.legacy["tmpls"][0][key]
            with self.assertRaises(templates.TemplateError):
                templates.analyze(mixed)
        for rule in templates.scope_css(css, "#example").strip().rstrip("}").split("}"):
            for selector in rule.partition("{")[0].split(","):
                self.assertTrue(selector.strip().startswith("#example "))
        for altered in (self.legacy["css"], css + ".card{display:none}"):
            with self.assertRaises(templates.TemplateError):
                templates.analyze(dict(self.current, css=altered))
