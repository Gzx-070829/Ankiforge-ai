"""Offline tests of the supported template grammar and field mapping."""
from types import SimpleNamespace
import unittest

from ankiforge_ai.agent.templates import TemplateError, analyze, ordinals, scope_css, values


def basic():
    return dict(type=0, css=".card {font-size: 23px; background: #eee; color: #112244;}",
                flds=[dict(name=n) for n in ("Term", "Meaning")],
                tmpls=[dict(qfmt='<div class="term">{{Term}}</div>',
                            afmt="{{FrontSide}}<hr id=answer>{{Meaning}}")],
                req=[[0, "any", [0]]])


def cloze():
    model = basic()
    model.update(type=1, tmpls=[dict(qfmt="{{cloze:Term}}", afmt="{{cloze:Term}}<br>{{Meaning}}")])
    return analyze(model)


class Templates(unittest.TestCase):
    def test_editing_only_answer_preserves_018_citation_bytes_when_folded_into_same_field(self):
        from ankiforge_ai.agent.collection import fields
        from ankiforge_ai.agent.existing import _body
        plan = analyze(basic())
        item = dict(front="小车前进了多久？", back="3 秒", extra="只看前半段。", schema=2,
                    evidence=[dict(kind="quote", locator="观察记录", quote="前进 3 秒。",
                                   origin="agent", line=2, offset=8)])
        original = fields(item, plan=plan)
        self.assertIn("观察记录 · 第 2 行，字符 9", original[1])
        edited = dict(item, back="三秒。", schema=3,
                      edit_target=dict(before=_body(item), raw=list(original)))
        for preview in (True, False):
            after = fields(edited, plan=plan, preview=preview)
            self.assertEqual(after, (original[0], original[1].replace(">3 秒</div>", ">三秒。</div>")))
        # A real citation change and a new note should use the new disclosure.
        moved = dict(edited, evidence=[dict(item["evidence"][0], locator="新的记录")])
        self.assertIn('class="af-location"', fields(moved, plan=plan)[1])
        self.assertNotIn("观察记录", fields(moved, plan=plan)[1])
        self.assertIn('class="af-location"', fields(dict(item, schema=3), plan=plan)[1])

    def test_styles_and_aliased_fields(self):
        model = basic()
        model["css"] += '/* 夜间 */ .nightMode.card { font-family: "Noto Sans", Arial; color: rgb(250,250,255); }'
        model["flds"].extend([dict(name="来源"), dict(name="补充说明")])
        model["tmpls"][0]["afmt"] += (
            "<small style='color: blue'>{{#补充说明}}补充：{{补充说明}}{{/补充说明}}</small>来源：{{来源}}")
        plan = analyze(model)
        self.assertEqual(values(plan, "Q", "A", "E", "S"), ["Q", "A", "S", "E"])

    def test_css_must_be_passive(self):
        for css in ("@import 'https://invalid';", ".card{color:red}</style><script>", "/*</style><script>*/",
                    ".card{display:none}", ".card{width:expression(alert())}",
                    ".card{background:url(https://invalid)}", r".card{background:\75rl(x)}"):
            with self.subTest(css=css), self.assertRaises(TemplateError):
                analyze(dict(basic(), css=css))

    def test_every_css_selector_stays_inside_the_card(self):
        css = ("/* reader */ .card, .hint, div {color: hsl(140 45% 70%); line-height: .95;}"
               ".nightMode .cloze, img {max-width: 100%;}")
        self.assertEqual(scope_css(css, "#face-1"), (
            "#face-1 .card, #face-1 .hint, #face-1 div {color: hsl(140 45% 70%); line-height: .95;}\n"
            "#face-1 .nightMode .cloze, #face-1 img {max-width: 100%;}"))
        self.assertEqual(scope_css(" .card {font-family: 'Microsoft YaHei', 微软雅黑, sans-serif;}", ".face"),
                         ".face .card {font-family: 'Microsoft YaHei', 微软雅黑, sans-serif;}")
        for invalid in (".face, .hint", "#face > div", "", "div", ".face~header", ".face</style>"):
            with self.subTest(invalid=invalid), self.assertRaises(TemplateError):
                scope_css(css, invalid)
        for invalid in ("/*</style>*/", ".card,body{color:red}", ".card + div{color:red}",
                        ".card{font-family:'Arial}", "@import 'x';", ".card{color:red} .hint{display:none}"):
            with self.subTest(invalid=invalid), self.assertRaises(TemplateError):
                scope_css(invalid, ".face")

    def test_template_changes_rejected_before_rendering(self):
        for change in (dict(did=99), dict(qfmt="{{Meaning}}"), dict(qfmt="{{type:Term}}"),
                       dict(qfmt="<div style='background:url(https://invalid)'>{{Term}}</div>"),
                       dict(qfmt='<div style="background:url(https://invalid)">{{Term}}</div>'),
                       dict(qfmt='<div class="{{Term}}"></div>'), dict(qfmt="<script>{{Term}}</script>"),
                       dict(qfmt='<span onclick="x()">{{Term}}</span>'), dict(afmt="{{Term}}"),
                       dict(qfmt="<div>{{Term}}"), dict(qfmt="{{#Meaning}}{{Term}}{{/Meaning}}")):
            with self.subTest(change=change), self.assertRaises(TemplateError):
                model = basic()
                model["tmpls"][0].update(change)
                analyze(model)
        with self.assertRaises(TemplateError):
            analyze(dict(basic(), req=[[0, "any", [1]]]))

    def test_optional_reverse_keeps_sources_off_question(self):
        model = basic()
        model["flds"].append(dict(name="Flip"))
        model["tmpls"].append(dict(qfmt="{{#Flip}}{{Meaning}}{{/Flip}}", afmt="{{FrontSide}}{{Term}}"))
        model["req"].append([1, "all", [1, 2]])
        plan = analyze(model)
        self.assertTrue(plan.warnings)
        for flag in (True, False):
            fields = values(plan, "Q", "A", "hint", "quote", reverse=flag)
            self.assertEqual(fields, ["Q", "A", "1" if flag else ""])
            self.assertEqual(ordinals(plan, SimpleNamespace(fields=fields)), (0, 1) if flag else (0,))

    def test_reverse_with_independent_supplement(self):
        model = basic()
        model["flds"].append(dict(name="Extra"))
        model["tmpls"].append(dict(qfmt="{{Meaning}}", afmt="{{Term}}"))
        model["req"].append([1, "any", [1]])
        with self.assertRaises(TemplateError):
            analyze(model)
        for template in model["tmpls"]:
            template["afmt"] += "{{Extra}}"
        plan = analyze(model)
        self.assertFalse(plan.warnings)
        self.assertEqual(values(plan, "Q", "A", "E", "S"), ["Q", "A", "ES"])

    def test_blank_or_wrong_direction(self):
        plan = analyze(basic())
        for args in (("<div><br></div>", "A"), ("Q", "&nbsp;"), ("Q", "A", "", "", True)):
            with self.subTest(args=args), self.assertRaises(TemplateError):
                values(plan, *args)

    def test_native_cloze_numbers_required_only_for_cloze(self):
        fields = ["{{c4::x}} + {{c4::y}} + {{c2::z::hint}} {{ jinja }}", "A"]
        note = SimpleNamespace(fields=fields)
        self.assertEqual(ordinals(analyze(basic()), note), (0,))
        note.cloze_numbers_in_fields = lambda: [4, 2]
        self.assertEqual(ordinals(cloze(), note), (1, 3))
        note.cloze_numbers_in_fields = lambda: [4]
        with self.assertRaises(TemplateError):
            ordinals(cloze(), note)

    def test_blank_malformed_unsupported_clozes(self):
        for text in ("{{ jinja }}", "{{c0::x}}", "{{c501::x}}", "{{c1::}}", "{{c1:: ::hint}}",
                     "{{c1::x}} {{c2::unclosed", "{{c1::a {{c2::b}}}}", "{{C1::X}}",
                     "{{c1::image-occlusion:rect:left=.1}}", "{{c2::<br>}}"):
            with self.subTest(text=text), self.assertRaises(TemplateError):
                ordinals(cloze(), SimpleNamespace(fields=[text, "A"]))
        with self.assertRaises(TemplateError):
            ordinals(cloze(), SimpleNamespace(fields=["{{c2::x}}", "{{c1::hidden}}"]))
