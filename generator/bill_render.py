#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Alipay bill-detail template renderer (PIL only, no numpy).

Adapted from skills/alipay-bill-retype/scripts/bill_retype.py for the bundled
generator exe. Only the template-fill primitives are kept:
  amount -> DIN Next LT Pro Medium (subset) 112px, tracking -4.8px
  time   -> PingFang SC Regular (subset) 43.8px, tracking +0.12px, ASCII '-'
  paint  -> #333333, 4x supersampling
"""
import os
import re
import sys

from PIL import Image, ImageDraw, ImageFont

ROOT = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
ASSETS = os.path.join(ROOT, "assets", "bill")
AMOUNT_FONT = os.path.join(ASSETS, "fonts", "DINNextLTPro-Medium-subset.ttf")
TIME_FONT = os.path.join(ASSETS, "fonts", "PingFangSC-Regular-subset.otf")

AMOUNT = dict(size=112.0, tracking=-4.8, color=(51, 51, 51))
TIME = dict(size=43.8, tracking=0.12, color=(51, 51, 51))
TIME_DASH = "-"

AMOUNT_RE = re.compile(r"^-?\d+(\.\d{1,2})?$")


def render_text(text, font_path, size, tracking, color, ss=4):
    """Render text with manual tracking; returns RGBA layer (ink cropped)."""
    if not os.path.exists(font_path):
        raise SystemExit("font not found: %s" % font_path)
    px = max(1, int(round(size * ss)))
    f = ImageFont.truetype(font_path, px)
    adv = [f.getlength(ch) for ch in text]
    tr = tracking * ss
    total = sum(adv) + tr * max(0, len(text) - 1)
    W = int(total + px * 2)
    H = int(px * 2.4)
    baseline = int(px * 1.5)
    img = Image.new("L", (W, H), 0)
    d = ImageDraw.Draw(img)
    pen = float(px * 0.5)
    for ch, a in zip(text, adv):
        d.text((pen, baseline), ch, font=f, fill=255, anchor="ls")
        pen += a + tr
    bbox = img.getbbox()
    if not bbox:
        raise SystemExit("empty render for %r" % text)
    img = img.crop(bbox)
    w1 = max(1, int(round(img.width / ss)))
    h1 = max(1, int(round(img.height / ss)))
    small = img.resize((w1, h1), Image.LANCZOS)
    rgba = Image.new("RGBA", small.size, tuple(color) + (255,))
    rgba.putalpha(small)
    return rgba


def ink_alpha_bbox(layer, thr=10):
    return layer.split()[3].point(lambda v: 255 if v > thr else 0).getbbox()


def _median(values):
    values = sorted(values)
    if not values:
        return 255
    return int(values[len(values) // 2])


def erase_rect(img, box, scale):
    """Erase a slot using the median colour of a 4px ring just outside it."""
    pad = max(4, int(round(8 * scale)))
    W, H = img.size
    x0 = max(0, box[0] - pad)
    y0 = max(0, box[1] - pad)
    x1 = min(W, box[2] + pad)
    y1 = min(H, box[3] + pad)

    rgb = img.convert("RGB")
    samples = []
    top = rgb.crop((x0, max(0, y0 - 4), x1, y0)) if y0 > 0 else None
    bot = rgb.crop((x0, y1, x1, min(H, y1 + 4))) if y1 < H else None
    for part in (top, bot):
        if part is not None and part.width > 0 and part.height > 0:
            samples.extend(part.getdata())
    if samples:
        bg = (_median([p[0] for p in samples]),
              _median([p[1] for p in samples]),
              _median([p[2] for p in samples]))
    else:
        bg = (255, 255, 255)
    if min(bg) < 245:
        bg = (255, 255, 255)
    img.paste(bg + (255,), (x0, y0, x1, y1))
    return (x0, y0, x1, y1)


def edit_field(img, box, text, kind, scale):
    """kind: 'amount' -> centred; 'time' -> left/baseline aligned."""
    if kind == "amount":
        cfg, font_path = AMOUNT, AMOUNT_FONT
    else:
        cfg, font_path = TIME, TIME_FONT
    layer = render_text(text, font_path, cfg["size"] * scale,
                        cfg["tracking"] * scale, cfg["color"])
    ib = ink_alpha_bbox(layer)
    if kind == "amount":
        cx = (box[0] + box[2]) / 2.0
        cy = (box[1] + box[3]) / 2.0
        px = int(round(cx - (ib[0] + ib[2]) / 2.0))
        py = int(round(cy - (ib[1] + ib[3]) / 2.0))
    else:
        px = int(round(box[0] - ib[0]))
        py = int(round(box[3] - ib[3]))
    img.alpha_composite(layer, (px, py))
