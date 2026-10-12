"""Adds labels with leader lines to the renders (scenes.py runs this).

    python Hardware/diagrams/annotate.py <render_dir> <img_dir>

For every <view>.png with a <view>.labels.json beside it, writes img/<view>.png: the render with
each label set in the nearer side margin, stacked so they don't overlap, and a line to its part.
"""
import json
import os
import sys

from PIL import Image, ImageDraw, ImageFont, ImageOps

SRC, DST = sys.argv[1], sys.argv[2]
MARGIN = 430             # px added on each side for the labels
GAP = 46                 # minimum vertical spacing between labels on one side
INK = (40, 40, 40)
LINE = (90, 90, 90)
WIDTH = 1600             # final image width


def font(size):
    for name in ("segoeui.ttf", "arial.ttf", "DejaVuSans.ttf"):
        try:
            return ImageFont.truetype(name, size)
        except OSError:
            pass
    return ImageFont.load_default()


def spread(ys, lo, hi):
    """Push sorted y positions apart to at least GAP, staying within [lo, hi]."""
    out = []
    for y in ys:
        out.append(max(y, out[-1] + GAP) if out else max(y, lo))
    over = out[-1] - hi if out else 0
    if over > 0:
        out = [y - over for y in out]
        for i in range(len(out) - 2, -1, -1):
            out[i] = min(out[i], out[i + 1] - GAP)
    return out


for name in sorted(os.listdir(SRC)):
    if not name.endswith(".labels.json"):
        continue
    view = name[: -len(".labels.json")]
    render = Image.open(os.path.join(SRC, view + ".png")).convert("RGB")
    w, h = render.size
    labels = json.load(open(os.path.join(SRC, name)))
    img = Image.new("RGB", (w + 2 * MARGIN, h), (255, 255, 255))
    img.paste(render, (MARGIN, 0))
    draw = ImageDraw.Draw(img)
    f = font(30)
    xs = sorted(l["x"] for l in labels)
    split = (xs[len(xs) // 2 - 1] + xs[len(xs) // 2]) / 2 if len(xs) > 1 else w / 2
    for side in ("left", "right"):
        group = [l for l in labels
                 if (l.get("side") or ("left" if l["x"] <= split else "right")) == side]
        group.sort(key=lambda l: l["y"])
        ys = spread([l["y"] for l in group], 30, h - 30)
        for l, ty in zip(group, ys):
            px, py = l["x"] + MARGIN, l["y"]
            tw = draw.textlength(l["text"], font=f)
            if side == "left":
                tx, end = 20, 20 + tw + 12
            else:
                tx, end = w + 2 * MARGIN - 20 - tw, w + 2 * MARGIN - 20 - tw - 12
            draw.line([(end, ty), (px, py)], fill=LINE, width=3)
            draw.ellipse([px - 6, py - 6, px + 6, py + 6], fill=LINE)
            draw.text((tx, ty), l["text"], font=f, fill=INK, anchor="lm")
    # crop the empty rows above and below the drawing
    ink = ImageOps.invert(img.convert("L")).point(lambda v: 255 if v > 8 else 0).getbbox()
    if ink:
        img = img.crop((0, max(0, ink[1] - 30), img.width, min(img.height, ink[3] + 30)))
    # 1600 px wide and 256 colours keeps each image a few hundred kB for the repo
    img = img.resize((WIDTH, round(img.height * WIDTH / img.width)), Image.LANCZOS)
    img = img.quantize(colors=256, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
    img.save(os.path.join(DST, view + ".png"), optimize=True)
    print(f"img/{view}.png: {len(labels)} labels")
