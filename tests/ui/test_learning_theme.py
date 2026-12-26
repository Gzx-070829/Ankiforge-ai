"""Legibility and scope of both review shells."""
import unittest
from importlib.util import find_spec


def luminance(hexcode):
    channels = [int(hexcode[i:i+2], 16) / 255 for i in (1, 3, 5)]
    return sum(w * (c / 12.92 if c < .04045 else ((c+.055)/1.055)**2.4)
               for c, w in zip(channels, (.2126, .7152, .0722)))


class LearningThemeTests(unittest.TestCase):
    def test_legible_status_and_body_text_in_both_shells(self):
        self.assertTrue(find_spec("ankiforge_ai.ui.learning_theme"))
        from ankiforge_ai.ui.learning_theme import colors, html_style, qt_style
        for dark in (True, False):
            theme = colors(dark)
            for fg, bg in [("text","bg"), ("muted","panel"), ("text","input"), ("muted","bg"),
                           ("accent","soft"), ("primary-text","primary"), ("warn","warn-bg"), ("good","good-bg")]:
                a, b = sorted([luminance(theme[fg]), luminance(theme[bg])])
                self.assertGreaterEqual((b+.05)/(a+.05), 4.5, (fg, bg, dark))
            self.assertIn(theme["accent"], qt_style(dark))
            self.assertIn(theme["accent"], html_style(dark))
            self.assertNotIn(".card", html_style(dark))
        self.assertNotEqual(colors(True)["panel"], colors(False)["panel"])
