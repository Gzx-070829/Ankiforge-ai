"""Offline tests of the native Image Occlusion boundary."""
from __future__ import annotations

import base64
import hashlib
import struct
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import zlib

from ankiforge_ai.agent import occlusion as io


def image():
    def chunk(k, data):
        return struct.pack(">I", len(data)) + k + data + struct.pack(">I", zlib.crc32(k + data))
    header = struct.pack(">IIBBBBB", 2, 1, 8, 2, 0, 0, 0)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) +
            chunk(b"IDAT", zlib.compress(b"\x00\x12\x34\x56\xab\xcd\xef")) + chunk(b"IEND", b""))


class Occlusion(unittest.TestCase):
    def setUp(self):
        self.rects = [dict(x=0, y=0, w=500, h=1000), dict(x=500, y=0, w=500, h=1000)]
        self.png = base64.b64encode(image()).decode("ascii")
        self.name = "ankiforge-" + hashlib.sha256(image()).hexdigest() + ".png"
        self.card = dict(front="A < B & C", occlusions=self.rects, png=self.png)
        self.model = dict(id=7, flds=[{"name": name} for name in ("遮盖", "图片", "标题", "背面额外", "注释")])
        self.tag = f'<br><img src="data:image/png;base64,{self.png}" style="max-width:100%;height:auto">'
        self.answer = ('<div class="af-back">A</div><div class="af-caption">B</div>'
                       '<details class="af-source"><summary>依据 · 2 段</summary><div>text</div></details>')

    def test_thousandth_geometry_rejects_outside_empty_fractional_and_extra_keys(self):
        base = self.rects[0]
        for invalid in (None, [], {}, [None], [base] * 7, [dict(base, w=0)], [dict(base, h=-1)],
                        [dict(base, x=501)], [dict(base, y=1)], [dict(base, w=1.0)],
                        [dict(base, x=False)], [dict(base, h="1")], [dict(base, text="label")]):
            with self.subTest(invalid=invalid), self.assertRaises(io.OcclusionError):
                io.validate(invalid)

    def test_adjacent_rectangles_allowed_but_intersection_and_containment_rejected(self):
        self.assertEqual(io.validate(self.rects), self.rects)
        six = [dict(x=i*150, y=500, w=150, h=30) for i in range(6)]
        self.assertEqual(io.validate(six), six)
        for second in (dict(x=499, y=10, w=100, h=20), dict(x=1,y=1,w=1,h=1)):
            with self.assertRaises(io.OcclusionError):
                io.validate([self.rects[0], second])

    def test_fields_use_native_coordinates_escape_text_and_preserve_order(self):
        fields = io.fields(self.model, self.card, self.tag, self.answer)
        self.assertEqual(list(fields.values()), [
            "{{c1::image-occlusion:rect:left=0:top=0:width=0.5:height=1}}<br>"
            "{{c2::image-occlusion:rect:left=0.5:top=0:width=0.5:height=1}}",
            f'<img src="data:image/png;base64,{self.png}">', "A &lt; B &amp; C", self.answer, ""])
        stored = io.fields(self.model, self.card, f'<img src="{self.name}">', self.answer)
        self.assertEqual(stored["图片"], f'<img src="{self.name}">')
        self.assertEqual(stored["遮盖"], fields["遮盖"])

    def test_image_must_match_current_png(self):
        for tag in ("", None, '<img src="https://invalid">', self.tag + "<script></script>",
                    self.tag.replace(self.png, "AAAA"), f'<img src="{self.name.upper()}">'):
            with self.assertRaises(io.OcclusionError):
                io.fields(self.model, self.card, tag, self.answer)
        with self.assertRaises(io.OcclusionError):
            io.fields(self.model, dict(self.card, png="corrupt"), self.tag, self.answer)

    def test_new_occlusion_accepts_writer_location_details_without_accepting_arbitrary_html(self):
        from ankiforge_ai.agent.collection import fields
        from ankiforge_ai.agent.templates import Plan
        card = dict(self.card, schema=3, back="B", evidence=[
            dict(quote="A < B", locator="图 1", kind="quote", line=2, offset=5)])
        for preview in (False, True):
            written = fields(card, preview=preview, model=self.model, plan=Plan("occlusion", ()))
            self.assertIn('<details class="af-location"><summary>定位详情</summary>图 1 · 第 2 行，字符 6', written[3])
            self.assertIn('A &lt; B', written[3])
        for tag in ('<div class="af-location">x</div>', '<details class="af-other">x</details>',
                    '<details class="af-location" open>x</details>', '<details class="af-location">'):
            with self.subTest(tag=tag), self.assertRaises(io.OcclusionError):
                io.fields(self.model, self.card, self.tag, tag)

    def test_untrusted_back_and_extra_clozes_rejected(self):
        for text in ("{{c3::leak}}", "[sound:private.mp3]", "<script>alert(1)</script>",
                     '<b onclick="x()">click</b>', '<div style="position:absolute">text</div>',
                     io.MARKER, "<div>", "</details>"):
            with self.subTest(text=text), self.assertRaises(io.OcclusionError):
                io.fields(self.model, self.card, self.tag, text)

    def test_shape_ordinal_and_answer_class(self):
        self.assertIn('class="cloze" data-ordinal="2"', io.shapes(self.rects, 1, False))
        self.assertIn('class="cloze-inactive" data-ordinal="1"', io.shapes(self.rects, 1, False))
        self.assertIn('class="cloze-highlight" data-ordinal="1"', io.shapes(self.rects, 0, True))

    def test_native_render_must_be_exact_even_if_model_previously_accepted(self):
        note = SimpleNamespace(mid=7, fields=list(io.fields(self.model, self.card, self.tag, self.answer).values()),
                               cloze_numbers_in_fields=lambda: [1, 2],
                               ephemeral_card=lambda _: SimpleNamespace(question=lambda: "unexpected HTML"))
        with patch.object(io, "_stock", return_value={"css": "", "flds": self.model["flds"],
                                                      "tmpls": [{"qfmt": "question"}]}):
            with patch.object(io, "is_stock", return_value=True):
                with self.assertRaisesRegex(io.OcclusionError, "渲染"):
                    io.render(None, self.model, note, self.card)
                note.cloze_numbers_in_fields = lambda: [1]
                with self.assertRaisesRegex(io.OcclusionError, "编号"):
                    io.render(None, self.model, note, self.card)
