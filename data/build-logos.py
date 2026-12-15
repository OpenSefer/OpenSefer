#!/usr/bin/env python3
"""Build the OpenSefer logo asset set for the Sefaria fork.

REDESIGN of 2026-11-11 (night), superseding the navy-plaque
treatment of the same morning:

  * ONE transparent logo in ONE flat colour, no plaque, no
    dark/light variants — the colour is chosen to show up well on
    both the light and dark header grounds.
  * The wordmark is freshly typeset (not cropped from the master)
    at roughly half the mark's height.
  * The favicon family gets the same transparent single-colour
    treatment.
  * The masters are a concept reference only; the artwork is not a
    reproduction of them.

Art route: the mark (tree of life over an open book) is EXTRACTED
from the icon master by keying the navy field to alpha (the master is
clean two-colour line art, so luminance keying gives crisp edges);
the extracted alpha is then flattened to the single brand colour.
The wordmarks are typeset fresh: "OPENSEFER" in Noto Serif
Display SemiBold (letterspaced caps). The brand name is Latin in
both interfaces, so the Hebrew-UI lockup carries the same Latin
wordmark (the earlier Hebrew-wordmark lockup was retired with the
previous brand name).

THE COLOUR. One flat colour must read on both header grounds (the
header bar takes --page): light #FFFBF0 (relative luminance 0.9655)
and dark #2C1E10 (0.0150). No colour reaches 4.5:1 on both (the
luminance bands do not overlap); the balanced optimum in the
antique-gold/bronze family sits at luminance ~0.21. A scan of that
family (hue 32-52 deg) for the best balanced minimum contrast gives:

    BRONZE = #A17629   3.95:1 on #FFFBF0, 3.95:1 on #2C1E10

Masters (concept reference; copied verbatim from the OpenSefer
pipeline repo, adopted 2026-11-09) stay in theme/logos/source/:
  - logo-icon.png  the mark alone, gold on navy (624x624)
  - logo.png       full lockup, gold on navy (858x574)

Outputs (paths relative to static/ — see LOGOS.md for the
surface each one serves and why it lives at an upstream-relative path):
  img/library-logo-english.svg   header background + loading splash
  img/library-logo-hebrew.svg    same slot, Hebrew lockup (new)
  img/logo.svg                   account-dropdown logo (Header.jsx)
  img/logo-hebrew.png            account-dropdown logo, Hebrew UI
  icons/library/favicon.ico      16/32/48
  icons/library/favicon.png      96x96
  icons/library/favicon.svg      SVG embedding the 96px mark
  icons/library/apple-touch-icon.png  180x180 (transparent; iOS
                                 composites it onto black)
  icons/library/library-192.png  PWA manifest icon
  icons/library/library-512.png  PWA manifest icon
  icons/library/library-maskable.png  512x512, mark at ~78%
  otzar/logos/otzar-lockup.png   the English lockup, plain PNG
  otzar/logos/otzar-mark.png     512x512 mark (tablet header badge)
  img/library-logo-english.png        social-image header art
                                      (sefaria/image_generator.py)
  img/library-logo-english-white.png  social-image fallback art
  img/library-logo-hebrew.png         social-image header art, Hebrew
  img/library-logo-hebrew-white.png   social-image fallback, Hebrew

These 17 files are the whole brand set. There is no second copy
under sites/otzar/static/: that package is not an installed app,
so its static/ tree is never served, and the duplicates were
retired 2026-12-11 (layer-hack retirement item 8).

The header SVGs are real SVGs whose single <image> embeds the lockup
PNG: the artwork is raster line art, and this keeps it pixel-faithful
instead of tracing or redrawing it.

Run: python3 data/build-logos.py   (from the fork repo root)
"""

import base64
import io
import os

import numpy as np
from PIL import Image, ImageDraw, ImageFont

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
SRC = os.path.join(ROOT, "theme", "logos", "source")
STATIC = os.path.join(ROOT, "static")

BRONZE = (0xA1, 0x76, 0x29)  # #A17629 — see docstring for the math

LATIN_FONT = os.environ.get(
    "OPENSEFER_LATIN_FONT",
    "/usr/share/fonts/truetype/noto/NotoSerifDisplay-SemiBold.ttf",
)
HEBREW_FONT = os.environ.get(
    "OPENSEFER_HEBREW_FONT",
    "/usr/share/fonts/truetype/noto/NotoSerifHebrew-SemiBold.ttf",
)
LATIN_TEXT = "OPENSEFER"
HEBREW_TEXT = "OPENSEFER"  # Latin wordmark in both interfaces


def rel_luminance(rgb):
    def lin(c):
        c = c / 255.0
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4
    return 0.2126 * lin(rgb[0]) + 0.7152 * lin(rgb[1]) + 0.0722 * lin(rgb[2])


def extract_mark(icon):
    """Key the icon master's navy field to alpha; flatten to BRONZE.

    The master is flat two-colour line art plus antialiasing, so a
    luminance ramp between the navy field and the gold stroke cores
    reproduces the stroke edges exactly. Returns an RGBA image cropped
    to the motif with a small pad.
    """
    arr = np.asarray(icon.convert("RGB")).astype(np.float64) / 255.0
    srgb = np.where(arr <= 0.04045, arr / 12.92,
                    ((arr + 0.055) / 1.055) ** 2.4)
    lum = 0.2126 * srgb[..., 0] + 0.7152 * srgb[..., 1] + 0.0722 * srgb[..., 2]
    h, w = lum.shape
    corners = np.concatenate([lum[:8, :8].ravel(), lum[:8, -8:].ravel(),
                              lum[-8:, :8].ravel(), lum[-8:, -8:].ravel()])
    l_navy = float(np.median(corners))
    l_gold = float(np.percentile(lum, 99.9))  # stroke cores
    alpha = np.clip((lum - l_navy - 0.008) / (l_gold - l_navy), 0.0, 1.0)
    alpha[alpha < 0.04] = 0.0  # clean transparency in the field
    out = np.zeros((h, w, 4), dtype=np.uint8)
    out[..., 0], out[..., 1], out[..., 2] = BRONZE
    out[..., 3] = np.round(alpha * 255).astype(np.uint8)
    im = Image.fromarray(out, "RGBA")
    bbox = im.getchannel("A").getbbox()
    bw, bh = bbox[2] - bbox[0], bbox[3] - bbox[1]
    dx, dy = int(bw * 0.035), int(bh * 0.035)
    box = (max(0, bbox[0] - dx), max(0, bbox[1] - dy),
           min(w, bbox[2] + dx), min(h, bbox[3] + dy))
    return im.crop(box)


def typeset(text, font_path, cap_target, tracking_em):
    """Render text in BRONZE with letterspacing; return RGBA cropped.

    Font size is solved so the measured cap height (the 'O'/'א' body)
    equals cap_target px — that is what makes the wordmark's size
    relative to the mark exact rather than eyeballed.
    """
    probe = ImageFont.truetype(font_path, 400)
    ref = "O" if text.isascii() else "א"
    bb = probe.getbbox(ref)
    cap400 = bb[3] - bb[1]
    size = max(8, round(400 * cap_target / cap400))
    font = ImageFont.truetype(font_path, size)
    asc, desc = font.getmetrics()
    if not text.isascii():
        # Hebrew: one shaped draw call (raqm) with direction=rtl —
        # per-character drawing would reverse the string.
        total = int(ImageDraw.Draw(Image.new("RGBA", (4, 4))).textlength(
            text, font=font, direction="rtl", language="he"))
        canvas = Image.new("RGBA", (total + 8, asc + desc + 8), (0, 0, 0, 0))
        d = ImageDraw.Draw(canvas)
        d.text((4, 4), text, font=font, fill=BRONZE + (255,),
               direction="rtl", language="he")
        return canvas.crop(canvas.getchannel("A").getbbox())
    tracking = round(tracking_em * size)
    widths = [font.getlength(ch) for ch in text]
    total = int(sum(widths) + tracking * (len(text) - 1))
    canvas = Image.new("RGBA", (total + 8, asc + desc + 8), (0, 0, 0, 0))
    d = ImageDraw.Draw(canvas)
    x = 4
    for ch, wd in zip(text, widths):
        d.text((x, 4), ch, font=font, fill=BRONZE + (255,))
        x += wd + tracking
    return canvas.crop(canvas.getchannel("A").getbbox())


def lockup(mark, wordmark):
    """Mark left, wordmark right, vertically centred on the mark."""
    H = mark.height
    gap = round(H * 0.20)
    W = mark.width + gap + wordmark.width
    canvas = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    canvas.alpha_composite(mark, (0, 0))
    canvas.alpha_composite(wordmark, (mark.width + gap,
                                      (H - wordmark.height) // 2))
    return canvas


def svg_wrapping(png_im, path):
    buf = io.BytesIO()
    png_im.save(buf, "PNG", optimize=True)
    b64 = base64.b64encode(buf.getvalue()).decode()
    w, h = png_im.size
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" '
           f'viewBox="0 0 {w} {h}">'
           f'<image width="{w}" height="{h}" '
           f'href="data:image/png;base64,{b64}"/></svg>')
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f:
        f.write(svg)
    print("wrote", os.path.relpath(path, ROOT), f"({len(svg)} bytes)")


def save(im, *parts):
    path = os.path.join(STATIC, *parts)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    im.save(path)
    print("wrote", os.path.relpath(path, ROOT), im.size)


def scaled(im, height):
    """Scale to a common height so both languages' lockups carry the
    mark and wordmark at the same physical size (widths differ —
    the Hebrew wordmark is shorter)."""
    return im.resize((round(im.width * height / im.height), height),
                     Image.LANCZOS)


def main():
    icon = Image.open(os.path.join(SRC, "logo-icon.png")).convert("RGB")
    mark = extract_mark(icon)  # motif, BRONZE on transparency
    print("mark:", mark.size)

    # --- lockups: wordmark cap height = 0.5 x mark height -----------
    MARK_H = 460
    mark_l = mark.resize((round(mark.width * MARK_H / mark.height), MARK_H),
                         Image.LANCZOS)
    cap = round(MARK_H * 0.50)
    wm_en = typeset(LATIN_TEXT, LATIN_FONT, cap, tracking_em=0.13)
    wm_he = typeset(HEBREW_TEXT,
                    LATIN_FONT if HEBREW_TEXT.isascii() else HEBREW_FONT,
                    cap, tracking_em=0.13)
    full_en, full_he = lockup(mark_l, wm_en), lockup(mark_l, wm_he)
    lockup_en, lockup_he = scaled(full_en, 200), scaled(full_he, 200)
    print("lockup en:", lockup_en.size, " he:", lockup_he.size)

    # --- shadow files at upstream-relative paths --------------------
    svg_wrapping(lockup_en, os.path.join(STATIC, "img",
                                         "library-logo-english.svg"))
    svg_wrapping(lockup_he, os.path.join(STATIC, "img",
                                         "library-logo-hebrew.svg"))
    svg_wrapping(lockup_en, os.path.join(STATIC, "img", "logo.svg"))
    save(lockup_he, "img", "logo-hebrew.png")

    # --- favicon family: the mark alone, same treatment -------------
    save(mark.resize((96, 96), Image.LANCZOS),
         "icons", "library", "favicon.png")
    svg_wrapping(mark.resize((96, 96), Image.LANCZOS),
                 os.path.join(STATIC, "icons", "library", "favicon.svg"))
    ico_path = os.path.join(STATIC, "icons", "library", "favicon.ico")
    mark.save(ico_path, sizes=[(16, 16), (32, 32), (48, 48)])
    print("wrote", os.path.relpath(ico_path, ROOT))
    # iOS composites transparency onto black: the bronze glyph on
    # black is the designed outcome (stated in LOGOS.md), no
    # background is painted here.
    save(mark.resize((180, 180), Image.LANCZOS),
         "icons", "library", "apple-touch-icon.png")
    save(mark.resize((192, 192), Image.LANCZOS),
         "icons", "library", "library-192.png")
    save(mark.resize((512, 512), Image.LANCZOS),
         "icons", "library", "library-512.png")
    maskable = Image.new("RGBA", (512, 512), (0, 0, 0, 0))
    inner = mark.resize((400, 400), Image.LANCZOS)
    maskable.alpha_composite(inner, (56, 56))
    save(maskable, "icons", "library", "library-maskable.png")

    # --- theme-served copies (otzar.css references the mark) --------
    save(lockup_en, "otzar", "logos", "otzar-lockup.png")
    save(mark.resize((512, 512), Image.LANCZOS),
         "otzar", "logos", "otzar-mark.png")

    # --- social-image art (sefaria/image_generator.py) --------------
    # Header art is the bronze lockup on transparency; the fallback
    # ("white") variant is the same silhouette in white. Sizes match
    # the upstream files these replaced.
    # Source is the 200px lockup, upscaled: that is how the shipped
    # social art was derived, so regeneration reproduces it exactly
    # instead of silently changing the artwork.
    for lang, art, regular_size, white_size in (
        ("english", lockup_en, (2061, 324), (2086, 328)),
        ("hebrew", lockup_he, (2029, 319), (2054, 323)),
    ):
        save(art.resize(regular_size, Image.LANCZOS), "img", f"library-logo-{lang}.png")
        white = Image.new("RGBA", white_size, "white")
        white.putalpha(art.resize(white_size, Image.LANCZOS).getchannel("A"))
        save(white, "img", f"library-logo-{lang}-white.png")


if __name__ == "__main__":
    main()
