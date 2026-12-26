"""The optional face is a fixed Basic layout, never a relaxation for custom models."""
from copy import deepcopy
from dataclasses import replace
from types import SimpleNamespace
import unittest

from ankiforge_ai.agent import templates
from ankiforge_ai.agent.collection import Problem, _stored_key, duplicate_key, fields
from ankiforge_ai.agent.existing import _body
from ankiforge_ai.ui.review_content import _side


class Models(dict):
    by_name = dict.get

    def new(self, name):
        return dict(name=name, type=0, flds=[], tmpls=[], req=[[0, "any", [0]]])

    def new_field(self, name):
        return dict(name=name)

    new_template = new_field

    def add_field(self, model, field):
        model["flds"].append(field)

    def add_template(self, model, template):
        model["tmpls"].append(template)

    def add(self, model):
        self[model["name"]] = model
        return SimpleNamespace(changes="added")


class StudyFace(unittest.TestCase):
    def setUp(self):
        self.col = SimpleNamespace(models=Models())
        self.old = templates.create_basic(self.col)
        self.original = deepcopy(self.col.models)
        self.model, self.changes = templates.create_basic(self.col, study=True, with_changes=True)

    def test_creation_is_separate_and_explicit(self):
        self.assertEqual(self.changes, "added")
        self.assertEqual(self.model["name"], "AnkiForge 学习卡")
        self.assertEqual(self.original["AnkiForge Basic"], self.old)
        self.assertEqual(replace(templates.analyze(self.model), study=False), templates.analyze(self.old))
        self.model["tmpls"][0]["afmt"] = "我的样式"
        with self.assertRaises(templates.TemplateError):
            templates.create_basic(self.col, study=True)
        self.assertEqual(self.col.models[self.model["name"]]["tmpls"][0]["afmt"], "我的样式")

    def test_semantic_fields_and_duplicate_keys_are_unchanged(self):
        item = dict(schema=3, front="会议中如何礼貌地打断？", back="May I jump in?",
                    extra="说话人想加入讨论。", quote="May I jump in?", locator="原创对话 <1>")
        result = fields(item, plan=templates.analyze(self.model))
        self.assertEqual(result, fields(item, plan=templates.analyze(self.old)))
        self.assertIn("&lt;1&gt;", result[3])
        self.assertNotIn("jump", result[0])
        with self.assertRaises(templates.TemplateError):
            templates.values(templates.analyze(self.model), "q", "a", reverse=True)

    def test_image_regions_refresh_only_on_the_opt_in_type(self):
        plan = templates.analyze(self.model)
        picture = ("iVBORw0KGgoAAAANSUhEUgAAAAIAAAABCAIAAAB7QOjdAAAAD0lEQVR4nGMQ"
                   "MglbffY9AAdZAwSh3xl9AAAAAElFTkSuQmCC")
        roi = dict(x=40, y=30, w=400, h=500)
        ref = dict(kind="image", locator="原图", roi=roi)
        item = dict(schema=3, front="这两条线有什么不同？", back="斜率不同。", png=picture,
                    evidence=[ref])
        raw = fields(item, plan=plan)
        self.assertIn("left:4%", raw[0])
        self.assertNotIn("left:4%", fields(item, plan=templates.analyze(self.old))[0])
        self.assertEqual(_stored_key(raw[0]), duplicate_key(item))
        update = dict(item, edit_target=dict(before=_body(item), raw=raw))
        self.assertEqual(fields(dict(update, back="答案修订。"), plan=plan)[0], raw[0])
        moved = dict(update, evidence=[dict(ref, roi=dict(roi, x=302))])
        for preview in (False, True):
            result = fields(moved, plan=plan, preview=preview)
            self.assertIn("left:30.2%", result[0])
            self.assertEqual(result[1:], raw[1:])
            self.assertEqual("data:image/png;base64" in result[0], preview)
        with self.assertRaises(Problem):
            fields(dict(item, evidence=[dict(ref, roi=dict(roi, x='4" onload="x'))]), plan=plan)

    def test_any_layout_exception_is_bound_to_exact_content_and_native_rules(self):
        for key, value in (("type", 1), ("req", [[0, "any", [1]]]),
                           ("css", self.model["css"] + " .card {display:none}"),
                           ("css", ""), ("flds", self.model["flds"][::-1]),
                           ("tmpls", self.model["tmpls"] * 2)):
            with self.subTest(key=key), self.assertRaises(templates.TemplateError):
                templates.analyze(dict(self.model, **{key: value}))
        for key, value in (("did", 23), ("ord", 1), ("afmt", "{{Back}}"), ("bqfmt", "<script>1</script>"),
                           ("qfmt", "<script>alert(1)</script>{{Front}}")):
            altered = deepcopy(self.model)
            altered["tmpls"][0][key] = value
            with self.subTest(key=key), self.assertRaises(templates.TemplateError):
                templates.analyze(altered)

    def test_real_preview_guard_scopes_each_rule_and_rejects_tampering(self):
        css = self.model["css"]
        scoped = templates.scope_css(css, "#safe")
        for rule in scoped.strip().rstrip("}").split("}"):
            for part in rule.split("{")[0].split(","):
                self.assertTrue(part.strip().startswith("#safe "), part)
        for style, selector in ((css, "#safe, body"), (css + "</style>", "#safe"),
                                (css + ".face{display:none}", "#safe")):
            with self.assertRaises(templates.TemplateError):
                templates.scope_css(style, selector)
        for side, key in (("question", "qfmt"), ("answer", "afmt")):
            markup = self.model["tmpls"][0][key]
            face = {"ord": 0, side: f"<style>{css}</style>{markup}"}
            _side(face, side, "卡面", 0, "card nightMode", None)
            face[side] += '<summary onclick="spoof()">x</summary>'
            with self.assertRaises(ValueError):
                _side(face, side, "卡面", 0, "card nightMode", None)
