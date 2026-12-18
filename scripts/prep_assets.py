#!/usr/bin/env python3
"""Deterministic asset prep for the Lichforge landing page (Pillow only).

Usage: python3 scripts/prep_assets.py "path/to/lichforge logo vert.png"
       python3 scripts/prep_assets.py --clean   (re-floor the committed logo; same pixels as a source run)
The 1024x1536 source logo is not kept in this repo (it would be served publicly).
Writes assets/lichforge-logo.{png,webp}, assets/lichforge-og.png, assets/favicon.png, favicon.ico.
"""
import sys
from pathlib import Path
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
NOISE = 8  # background noise ceiling: alpha at or below this is background

# Source is 1024x1536 on black. LICHFORGE lettering ends ~y=1090; the divider
# and LICHFORGE.STUDIO line start ~y=1115 (rows 1092-1113 are background, max 7).
# The black background is turned into real transparency (black_to_alpha). Its
# noise (max 7) is floored to alpha 0: kept as alpha 1..8 it was a veil over the
# whole frame. The page draws the logo plainly, with no mix-blend-mode (BL-16:
# phones blended the box against the wrong layer and showed a black square).
LOGO_BOX = (100, 270, 924, 1110)      # generous top/side padding for the teal smoke
FAVICON_BOX = (330, 330, 700, 700)    # tight square on the skull-anvil emblem

def save_png(im, path):
    im.save(path, format="PNG", optimize=False, compress_level=9)

def black_to_alpha(im):
    """RGB on black -> RGBA: alpha = brightest channel, colour un-premultiplied.

    Composited normally over a backdrop B this gives C + (1 - a) * B; with
    mix-blend-mode: screen it gives exactly C + B - C * B, the old look.
    """
    im = im.convert("RGB")
    px = []
    for r, g, b in im.getdata():
        a = max(r, g, b)
        if a <= NOISE:
            px.append((0, 0, 0, 0))
        else:
            px.append((min(255, round(r * 255 / a)), min(255, round(g * 255 / a)),
                       min(255, round(b * 255 / a)), a))
    out = Image.new("RGBA", im.size)
    out.putdata(px)
    return out

def clean(path):
    """Floor the background noise of an RGBA logo already made by black_to_alpha."""
    im = Image.open(path).convert("RGBA")
    im.putdata([p if p[3] > NOISE else (0, 0, 0, 0) for p in im.getdata()])
    return im

def save_logo(logo):
    save_png(logo, ROOT / "assets" / "lichforge-logo.png")
    logo.save(ROOT / "assets" / "lichforge-logo.webp", format="WEBP", quality=92, method=6)

def main():
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    if sys.argv[1] == "--clean":
        return save_logo(clean(ROOT / "assets" / "lichforge-logo.png"))
    src = Image.open(Path(sys.argv[1])).convert("RGB")
    # Link previews (og:image) keep the black background: preview cards may be white.
    save_png(src.crop(LOGO_BOX), ROOT / "assets" / "lichforge-og.png")
    save_logo(black_to_alpha(src.crop(LOGO_BOX)))

    fav = src.crop(FAVICON_BOX).resize((256, 256), Image.LANCZOS)
    save_png(fav, ROOT / "assets" / "favicon.png")
    fav.save(ROOT / "favicon.ico", format="ICO", sizes=[(16, 16), (32, 32), (48, 48)])

if __name__ == "__main__":
    main()
