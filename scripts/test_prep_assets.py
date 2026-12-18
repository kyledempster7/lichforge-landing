#!/usr/bin/env python3
"""Checks that the landing-page logo cannot show a black box on any browser (BL-16).

Run: python3 scripts/test_prep_assets.py   (needs Pillow)
"""
import random
import re
import sys
import unittest
from pathlib import Path

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
from prep_assets import NOISE, ROOT, black_to_alpha  # noqa: E402

LOGOS = [ROOT / "assets" / "lichforge-logo.png", ROOT / "assets" / "lichforge-logo.webp"]


class LogoTransparency(unittest.TestCase):
    def test_logo_has_alpha_and_clear_corners(self):
        for path in LOGOS:
            im = Image.open(path)
            self.assertEqual(im.mode, "RGBA", f"{path.name} must carry real transparency")
            w, h = im.size
            alpha = im.getchannel("A")
            ring = [(x, y) for x in range(w) for y in (0, h - 1)] + [(x, y) for y in range(h) for x in (0, w - 1)]
            opaque = [xy for xy in ring if alpha.getpixel(xy)]
            with self.subTest(logo=path.name):
                self.assertEqual(opaque, [], f"{len(opaque)} edge pixels are not fully transparent")

    def test_no_faint_veil_over_the_frame(self):
        # The source background is near-black noise (max 7/255). Kept as alpha 1..8 it became a
        # veil over almost the whole frame, so the image had no truly transparent background.
        for path in LOGOS:
            hist = Image.open(path).getchannel("A").histogram()
            with self.subTest(logo=path.name):
                self.assertEqual(sum(hist[1:NOISE + 1]), 0, f"{path.name} has a faint alpha veil")
                self.assertGreater(hist[0], sum(hist) // 2, "most of the frame is background")

    def test_normal_compositing_shows_the_backdrop_through_the_background(self):
        # Every source colour, drawn the plain way every browser draws a PNG (source-over).
        rnd = random.Random(1)
        cols = [(0, 0, 0), (7, 7, 7), (8, 0, 0), (9, 0, 0), (255, 255, 255), (3, 40, 44), (120, 200, 210)] + [
            tuple(rnd.randrange(256) for _ in range(3)) for _ in range(400)]
        src = Image.new("RGB", (len(cols), 1))
        src.putdata(cols)
        for c, (r, g, b, a) in zip(cols, black_to_alpha(src).getdata()):
            for bg in [(2, 5, 7), (6, 28, 35), (200, 30, 90)]:
                for ch, f, bk in zip(c, (r, g, b), bg):
                    normal = (1 - a / 255) * bk + (a / 255) * f
                    if max(c) <= NOISE:
                        self.assertEqual(normal, bk)  # background noise shows the backdrop untouched
                    else:
                        self.assertLessEqual(abs(normal - (ch + (1 - a / 255) * bk)), 1.5)

    def test_the_logo_does_not_depend_on_blending(self):
        # mix-blend-mode: screen made mobile compositors blend the logo box against the wrong layer.
        for sheet, rule in (("styles.css", ".logo"), ("guild.css", ".guild-logo")):
            css = (ROOT / sheet).read_text(encoding="utf-8")
            body = re.search(re.escape(rule) + r"\s*\{([^}]*)\}", css).group(1)
            with self.subTest(sheet=sheet):
                self.assertNotIn("mix-blend-mode", body)


if __name__ == "__main__":
    unittest.main(verbosity=2)
