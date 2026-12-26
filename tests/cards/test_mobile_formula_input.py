"""Offline phone-note parser regressions. Preserve the exact input for the project."""
import json
import unittest

from ankiforge_ai.agent.mobile_capture import parse_capture
from ankiforge_ai.agent.collection import Problem


def capture(text):
    return parse_capture(json.dumps(dict(format="ankiforge.capture.1", subject="数学",
                                         goal="比较条件", text=text)).encode())


class CaptureMath(unittest.TestCase):
    def test_comparisons(self):
        for text in ("x < y 且 z > 0", "x < y，y > z", "条件为 a < b 与 c > d。",
                     "x < y and z > 0", "A < B or C > D", "-2 < x 并且 y > -1.5",
                     "a < b 或 c > 0\nu < v, z > 3", "x < y", "x < 2", "x > y"):
            with self.subTest(text=text):
                self.assertEqual(capture(text)["source"], text)

    def test_markup_remains_blocked(self):
        for bad in ("<p>", "<img src=x>", "< img src=x >", "<a href='x'>",
                    "<b>1</b>", "</i>", "<!--note-->", "<?xml?>", "<br/>", "<x-y>",
                    "<y 且 z >", "< y >", "< y onclick=hello >", "＜画像＞<i>",
                    "＜ＩＭＧ　ＳＲＣ＝ｘ＞", "%3Cimg%20src=x%3E", "%3Cy%20and%20z%20%3E",
                    "https://test.invalid", "file:/tmp/x", "[sound:clip.mp3]", "data:image/png,a"):
            for text in ("x " + bad + " 0", "x < y 且 z > 0 " + bad, bad + " x < y 且 z > 0"):
                with self.subTest(text=text), self.assertRaises(Problem):
                    capture(text)

    def test_no_unspaced_tag_exception(self):
        for text in ("x <y and z > 0", "x <a or b > 0", "x<y 且 z>0", "x <b> 0"):
            with self.subTest(text=text), self.assertRaises(Problem):
                capture(text)
