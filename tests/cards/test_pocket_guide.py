"""The optional Pocket 5 guide is a derived view of an unchanged question."""
from base64 import b64encode
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace
import unittest

from ankiforge_ai.agent import collection, existing, figure_windows, images, templates
from ankiforge_ai.agent.portable_fields import validate_fields, PortableError
from ankiforge_ai.ui.review_content import PassiveHTML, _side
from tests.cards.test_learning_card_fields import Models
from tests.cards.test_learning_card_images import IMAGE, REF


def practice_image(name):
    path = Path(__file__).resolve().parents[2] / "examples/figures" / name
    # Same pixels. Discard only the PNG density chunk in this test fixture.
    raw = path.read_bytes()
    return b64encode(raw[:8] + b"".join(c for k, c in images._chunks(raw) if k != b"pHYs")).decode()


class Figure(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.row = dict(schema=4, front="只读图形", back="解题结论\n第一步\n自查 此处不能泄漏",
                       extra="手写助记", png=practice_image("graph2.png"), evidence=[])
        col = SimpleNamespace(models=Models())
        cls.old = templates.create_basic(col, study=True, study_version=4)
        saved = deepcopy(cls.old)
        cls.model = templates.create_basic(col, study=True, study_version=5)
        assert cls.old == saved
        cls.plan = templates.analyze(cls.model)

    def test_opt_in_guide_never_authorizes_another_template(self):
        self.assertEqual(self.plan.roles, ("front", "back", "extra", "source", "guide"))
        for target in ("req", "css", "tmpls", "flds"):
            copy = deepcopy(self.model)
            if target == "req":
                copy[target][0][-1].append(4)
            elif target == "css":
                copy[target] += ".af-window {display:none}"
            elif target == "flds":
                copy[target][4]["name"] = "Untrusted"
            else:
                copy[target][0]["qfmt"] += "{{Back}}"
            with self.assertRaises(templates.TemplateError):
                templates.analyze(copy)

    def test_spoken_response_first_without_requiring_a_prefix_on_the_check(self):
        spoken = "We would need a direct comparison to answer that question."
        check = "我说清了这页证据的范围吗？"
        row = dict(self.row, back=spoken + "\n" + check)
        _, back, *_ = collection.fields(row, plan=self.plan)
        lead, follow = back.split('<details class="af-follow">')
        self.assertIn(spoken, lead)
        self.assertNotIn(check, lead)
        self.assertIn("<summary>核对意思</summary>" + check, follow)

    def test_unidentified_bitmap_has_no_guessed_data_or_answers(self):
        front, back, extra, source, guide = collection.fields(self.row, plan=self.plan)
        self.assertIn("af-follow", back)
        self.assertIn("第一步", back.split("<details")[0])
        self.assertIn("手写助记", extra)
        self.assertEqual(front, collection.fields(self.row, plan=templates.analyze(self.old))[0])
        self.assertEqual(collection._stored_key(front), collection.duplicate_key(self.row))
        self.assertEqual(guide.count('class="af-window"'), 3)
        self.assertIn("分段看图", guide)
        name = collection._image_name(self.row)
        self.assertEqual(guide.count(name), 6)
        for secret in ("<table", "ms", "数值", "均值", "μV", "自查", "助记", "不能泄漏", "结论"):
            self.assertNotIn(secret, guide + front)
        for refs in ([REF], [dict(REF, practice_crop=True)]):
            self.assertFalse(collection.fields(dict(self.row, evidence=refs), plan=self.plan)[-1])
        for png in (IMAGE, None):
            self.assertFalse(collection.fields(dict(self.row, png=png), plan=self.plan)[-1])

    def test_all_slices_must_bind_to_the_same_image(self):
        png = self.row["png"]
        front, *_, guide = collection.fields(self.row, preview=True, plan=self.plan)
        self.assertNotIn(png, guide)
        self.assertEqual(front.count(png), 1)
        rendered = _side(dict(ord=0, question="<style>"+self.model["css"]+"</style>"+front+guide),
                         "question", "图", 1, "card", png)
        self.assertEqual(rendered.count("data-af-copy"), 7)
        self.assertNotIn("ankiforge-", rendered)
        self.assertNotIn(png, rendered)
        for alias in (None, IMAGE):
            with self.assertRaises(ValueError):
                PassiveHTML.checked(guide, alias)
        for term in ("<img src", '<table onclick="bad()">', '<th scope="url">'):
            bad = guide + ('<img src="file:///tmp/image">' if term == "<img src" else term)
            with self.assertRaises(ValueError):
                PassiveHTML.checked(bad, png)
            with self.assertRaises(PortableError):
                validate_fields([bad])

    def test_edit_tracks_picture_not_the_answer(self):
        old = collection.fields(self.row, plan=self.plan)
        target = dict(raw=old, before=existing._body(self.row))
        changed = dict(self.row, back="改答案", edit_target=target)
        self.assertEqual(collection.fields(changed, plan=self.plan)[2:], old[2:])
        self.assertIn("改答案", collection.fields(changed, plan=self.plan)[1])
        self.assertFalse(collection.fields(dict(changed, png=IMAGE), plan=self.plan)[-1])
        self.assertFalse(collection.fields(dict(changed, evidence=[REF]), plan=self.plan)[-1])

    def test_known_values_are_exact_and_not_computed_solutions(self):
        # Verify the paper's means and SD from the independent CSV; the
        # installation check additionally binds the actual PNG and template.
        import csv
        path = Path(__file__).resolve().parents[2] / "examples/figures/graph1.csv"
        with path.open(encoding="utf-8-sig") as f:
            reader = csv.reader(f)
            next(reader)
            data = [tuple(map(float, row)) for row in reader]
        plot = figure_windows._EVENT
        self.assertEqual(data, [(plot.start + i * plot.step, *r) for i, r in enumerate(plot.rows)])
        table = figure_windows._table(plot)
        validate_fields([table])
        self.assertIn('<th scope="row">400</th><td>−2</td><td>1</td><td>4</td><td>0.7</td>', table)
        self.assertNotIn("−6", table)
        self.assertNotIn("A−B", table)
        for recorded in (figure_windows._PZ, figure_windows._FRONTAL):
            self.assertEqual(figure_windows._table(recorded).count('scope="col"'), 3)
