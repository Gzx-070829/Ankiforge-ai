"""Pixel geometry, without loading Qt, a profile or a collection."""
import base64
from contextlib import closing
from itertools import product
from math import nextafter
from random import Random
import sqlite3
import struct
import unittest
from unittest.mock import patch
import zlib

from ankiforge_ai.agent import picture_cut
from ankiforge_ai.agent.collection import Problem
from ankiforge_ai.agent.images import ImageError, normalize_image


class CutGeometry(unittest.TestCase):
    def test_four_directions_and_clipping(self):
        canvas = (17, 23, 817, 423)
        for x, y in product((0, 1), repeat=2):
            start = ((19, 815)[x], (24, 422)[y])
            end = ((815, 19)[x], (422, 24)[y])
            box = picture_cut.selection(canvas, start, end, 4000, 2000)
            self.assertEqual(box, dict(left=10, top=5, right=3990, bottom=1995,
                                       width=4000, height=2000))
        box = picture_cut.selection(canvas, (17, 23), (950, 222), 4000, 2000)
        self.assertEqual(box["bottom"], 995)
        self.assertEqual(box["right"], 4000)
        # Just above the boundary in image space. Do not snap outward.
        end = (817, nextafter(222.0, 0.0))
        self.assertEqual(picture_cut.selection(canvas, (17, 23), end, 4000, 2000)["bottom"], 994)

    def test_empty_small_whole_and_outside(self):
        for a, b in [((0, 0), (0, 0)), ((0, 0), (2.5, 100)), ((-1, 0), (800, 199)),
                     ((0, 0), (801, 400)), ((799, 100), (980, 390)), ((100, 100), (100, 10))]:
            self.assertIsNone(picture_cut.selection((0, 0, 800, 400), a, b, 4000, 2000))
        self.assertIsNone(picture_cut.selection((0, 0, 800, 400), (3, 5), (8, 10), 80, 40))

    def test_non_integer_scale(self):
        rng = Random(251)
        for _ in range(1000):
            w, h = rng.randrange(350, 1300), rng.randrange(280, 720)
            x, y, r, b = rng.randrange(120), rng.randrange(120), w-rng.randrange(120), h-rng.randrange(120)
            box = picture_cut.selection((0.125, 1.75, w+.125, h+1.75),
                                        (x+.125, y+1.75), (r+.125, b+1.75), 3197, 1753)
            self.assertTrue(0 <= box["left"] * w - x * 3197 < w)
            self.assertTrue(0 <= r * 3197 - box["right"] * w < w)
            self.assertTrue(0 <= box["top"] * h - y * 1753 < h)
            self.assertTrue(0 <= b * 1753 - box["bottom"] * h < h)

    def test_bounded_strict_rectangle_and_legacy(self):
        rect = dict(left=0, top=0, right=4000, bottom=995, width=4000, height=2000)
        self.assertEqual(picture_cut.bounds(rect, 4000, 2000), (0, 0, 4000, 995))
        legacy = dict(x=0, y=0, w=1000, h=497)
        self.assertEqual(picture_cut.bounds(legacy, 4000, 2000), (0, 0, 4000, 994))
        for invalid in [None, [], {}, legacy | dict(w=0), rect | legacy, rect | dict(left=False),
                        rect | dict(top=-1), rect | dict(right=4001), rect | dict(bottom=2000),
                        rect | dict(bottom=1), rect | dict(top=1000), rect | dict(left=1.0),
                        rect | dict(height=1999), rect | dict(width=3999)]:
            with self.subTest(invalid=invalid), self.assertRaises(Problem):
                picture_cut.bounds(invalid, 4000, 2000)

    def test_camera_size_and_format_guidance_before_decode(self):
        def chunk(kind, data):
            return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
        header = struct.pack(">IIBBBBB", 4032, 3024, 8, 2, 0, 0, 0)
        raw = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header)
        with self.assertRaisesRegex(ImageError, "本机.*3000.*800 万"):
            normalize_image(base64.b64encode(raw).decode())
        with self.assertRaisesRegex(ImageError, "HEIC.*导出.*PNG.*JPEG"):
            normalize_image(base64.b64encode(b"not an image").decode())

    def test_repeated_cut_keeps_the_root_and_rejects_substituted_original(self):
        row = dict(id="Q", png="root")
        task = dict(id="task", items=[row])
        command = dict(changes=[dict(id="Q", cut=dict(x=0, y=0, w=500, h=500))])
        with closing(sqlite3.connect(":memory:")) as db, patch.object(
                picture_cut, "cut_pixels", side_effect=["first", "second", "third"]):
            db.execute("CREATE TABLE picture_originals(task, item, png, PRIMARY KEY(task,item))")
            for name in ("first", "second"):
                req, (_, proof) = picture_cut.prepare(db, task, command)
                self.assertEqual(req["changes"][0], dict(id="Q", image=name, selected=False, caption=""))
                row.update(png=name, _cut_from=proof)
                self.assertTrue(picture_cut.from_original(row, "root"))
                self.assertEqual(db.execute("SELECT png FROM picture_originals").fetchall(), [("root",)])
            db.execute("UPDATE picture_originals SET png='unexpected'")
            with self.assertRaises(Problem):
                picture_cut.prepare(db, task, command)
            self.assertEqual(db.execute("SELECT png FROM picture_originals").fetchall(), [("unexpected",)])
