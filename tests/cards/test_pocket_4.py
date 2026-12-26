"""Model invariants only. Device rendering is an independent acceptance test."""
from copy import deepcopy
from types import SimpleNamespace
import unittest

from ankiforge_ai.agent import templates
from ankiforge_ai.agent.card_faces import pocket_4 as portable
from ankiforge_ai.agent.collection import fields, duplicate_key, _stored_key
from ankiforge_ai.ui.review_content import _side
from tests.cards.test_learning_card_fields import Models
from tests.cards.test_learning_card_images import IMAGE, REF


class PocketCardFields(unittest.TestCase):
    def test_authored_breaks_are_plain_text_and_operators_remain_typeset(self):
        from ankiforge_ai.agent.inputs import generated_field, _text, Problem
        expr = r"\(\operatorname{Var}(2X-Y)\)"
        self.assertEqual(generated_field("front", "求方差？<br />" + expr + "<BR>说明理由。"),
                         "求方差？\n" + expr + "\n说明理由。")
        literal = "哪种元素换行？<br>为什么？"
        self.assertEqual(_text("front", literal), literal)
        for subject in ("html 示例", "这个标签", "用 <br> 分段", "标记语言"):
            self.assertEqual(generated_field("front", literal, source=subject), literal)
        for content in ("写出 HTML。<br>是换行。", "答？<br>和<br>的区别", "答？<br class=a>说明", "答？<br>用" + chr(96)):
            self.assertEqual(generated_field("front", content), content)
        with self.assertRaises(Problem):
            generated_field("front", r"\(\operatorname{Var}\href{https://example.invalid}{x}\)")
        with self.assertRaises(Problem):
            generated_field("front", r"\(A.<br>B\)")

    def setUp(self):
        self.col = SimpleNamespace(models=Models())
        self.old = [templates.create_basic(self.col, study=True, study_version=i) for i in (1, 2, 3)]
        self.before = deepcopy(self.old)
        self.model = templates.create_basic(self.col, study=True, study_version=4)
        self.plan = templates.analyze(self.model)

    def test_distinct_and_opt_in(self):
        self.assertEqual(self.old, self.before)
        self.assertEqual(self.model["name"], portable.NAME)
        self.assertTrue(self.plan.layered and self.plan.study)
        self.assertEqual(len(self.col.models), 4)
        with self.assertRaises(templates.TemplateError):
            templates.create_basic(self.col, study=True, study_version=4)
        with self.assertRaises(templates.TemplateError):
            templates.create_basic(self.col, study_version=4)

    def test_fields_and_key_unchanged(self):
        card = dict(schema=3, front="读出数值", back="保密答案\n第二行", png=IMAGE,
                    evidence=[dict(REF, practice_crop=True)])
        front, *tail = fields(card, plan=self.plan)
        self.assertEqual([front] + tail, list(fields(card, plan=templates.analyze(self.old[-1]))))
        self.assertEqual(_stored_key(front), duplicate_key(card))
        self.assertEqual(front.count("<img"), 1)
        self.assertIn("afs-crop", front)
        self.assertNotIn("保密答案", front)
        self.assertNotIn(REF["locator"], front)

    def test_only_question_on_front(self):
        self.assertNotIn("查看原页", portable.QUESTION)
        self.assertIn("查看原页", portable.ANSWER)
        self.assertEqual(portable.QUESTION.count("{{"), 1)
        self.assertIn("{{Front}}", portable.QUESTION)
        for term in ("<script", "onclick=", "javascript:", "http:", "https:", "url(", "@import"):
            self.assertNotIn(term, (portable.QUESTION + portable.ANSWER + portable.CSS).lower())

    def test_scoped_preview_day_and_night(self):
        css = portable.CSS
        for rule in templates.scope_css(css, "#new").rstrip("}").split("}"):
            for selector in rule.partition("{")[0].split(","):
                self.assertTrue(selector.strip().startswith("#new "))
        for side, key in (("question", "qfmt"), ("answer", "afmt")):
            markup = self.model["tmpls"][0][key]
            face = {"ord": 0, side: f"<style>{css}</style>{markup}"}
            for classes in ("card", "card nightMode"):
                preview = _side(face, side, "卡面", 0, classes, None)
                self.assertIn('data-layout="portable"', preview)

    def test_trust_still_requires_exact_template(self):
        for key, value in (("qfmt", "{{Front}}{{Back}}"), ("afmt", "<script>0</script>{{Back}}"),
                           ("ord", 1), ("did", 19)):
            copy = deepcopy(self.model)
            copy["tmpls"][0][key] = value
            with self.assertRaises(templates.TemplateError):
                templates.analyze(copy)
        with self.assertRaises(templates.TemplateError):
            templates.analyze(dict(self.model, css=self.model["css"] + ".card{display:none}"))

    def test_portable_selectors_and_fallback_crop(self):
        for snippet in (".iphone .afs-sheet", ".ipad .afs-sheet", ".mac .afs-sheet",
                        "min-height:44px", "PingFang SC", ".afs-question .afs-prompt .afs-crop img",
                        ".afs-answer .afs-key mjx-container[display]", "overflow-x:auto"):
            self.assertIn(snippet, portable.CSS)

    def test_temporary_exercise_does_not_offer_uncropped_front(self):
        import ast
        from pathlib import Path
        from html import escape
        from ankiforge_ai.agent import collection
        from ankiforge_ai.agent.card_faces import learning_3
        from ankiforge_ai.ui.review_content import PassiveHTML
        path = Path(__file__).resolve().parents[2] / "ankiforge_ai/ui/studio_reading.py"
        func, = [n for n in ast.parse(path.read_text(encoding="utf-8")).body
                 if isinstance(n, ast.FunctionDef) and n.name == "single"]
        ns = dict(study=learning_3, portable=portable, collection=collection, templates=templates,
                  escape=escape, PassiveHTML=PassiveHTML)
        exec(compile(ast.Module(body=[func], type_ignores=[]), str(path), "exec"), ns)
        row = dict(front="只看图形", back="答案标记123", png=IMAGE, evidence=[dict(REF, practice_crop=True)])
        q = ns["single"](row, False, "变式提示456")
        a = ns["single"](row, True, "变式提示456")
        self.assertIn("afs-crop", q)
        for marker in ("查看原页", "答案标记123", "变式提示456"):
            self.assertNotIn(marker, q)
            self.assertIn(marker, a)
