#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Edit text in a text-based PDF and re-render it, keeping the original font.

Why not paint over a PNG: when the PDF is available its text carries the exact
font, size, colour and baseline. Redacting the old value and re-inserting at the
same origin with the same pt size reproduces the line exactly — same font, same
size, same spacing. Scanning pixels can only approximate that.

The embedded font is usually a subset (`EAAAAA+PingFangSCRegular`) with no cmap,
so FreeType/MuPDF cannot address it by unicode. This script rebuilds a cmap from
the PDF's ToUnicode CMap (code == GID under Identity-H), then uses that font for
every glyph it contains. Characters outside the subset fall back to a system
font of matching weight (Noto Sans SC at 300 by default), advanced on the
original font's metrics so the run keeps its width.

Requires: pymupdf, fonttools.

Spec:
{
  "replacements": [
    {"find": "2023-12-27", "replace": "2026-11-29"},
    {"find": "示例出行", "replace": "示例出行", "align": "center"},
    {"find": "示例大厦A座",
     "replace": "示例广场B座", "align": "center",
     "center_x": 349.11, "baseline": 353.068}
  ],
  "deletions": [{"rect": [22.0, 396.7, 573.2, 468.6]}],
  "fallback_font": "C:/Windows/Fonts/NotoSansSC-VF.ttf",
  "fallback_weight": 300,
  "dpi": 150
}

`deletions` removes whole bands (table rows no longer needed) including their
outlines; keep the rect below the previous row's bottom border so the table
still closes.

Run:
  python -I pdf_retype.py IN.pdf --spec spec.json --page 0 \
      --out-pdf OUT.pdf --out-png OUT.png
"""
import argparse
import json
import os
import re
import sys
import tempfile

import pymupdf
from fontTools.ttLib import TTFont, TTCollection, newTable
from fontTools.ttLib.tables._c_m_a_p import CmapSubtable
from fontTools.varLib.instancer import instantiateVariableFont

DEFAULT_ADV = {
    **{d: 0.6 for d in "0123456789"},
    "-": 0.605,
    " ": 0.333,
    ".": 0.258,
    ":": 0.258,
}


def parse_unicode_map(stream):
    """ToUnicode CMap -> {code: unicode codepoint} (BMP only)."""
    out = {}
    for block in re.findall(r"beginbfchar(.*?)endbfchar", stream, re.S):
        for code, uni in re.findall(r"<([0-9A-Fa-f]{2,4})>\s*<([0-9A-Fa-f]{4,8})>", block):
            if len(uni) == 4:
                out[int(code, 16)] = int(uni, 16)
    for block in re.findall(r"beginbfrange(.*?)endbfrange", stream, re.S):
        for lo, hi, uni in re.findall(r"<([0-9A-Fa-f]{2,4})>\s*<([0-9A-Fa-f]{2,4})>\s*<([0-9A-Fa-f]{4})>", block):
            base = int(uni, 16)
            for i in range(int(lo, 16), int(hi, 16) + 1):
                out[i] = base + i - int(lo, 16)
    return out


def patch_font(font_bytes, uni_map, out_path, cid2gid=None):
    """Add a cmap to a CID-keyed subset and save it at out_path.

    cid2gid: optional list from the PDF's CIDToGIDMap stream. When present, the
    content code is a CID, not a GID, so it must be translated before indexing
    the extracted glyph order.
    """
    src = tempfile.NamedTemporaryFile(suffix=".ttf", delete=False)
    src.write(font_bytes)
    src.close()
    f = TTFont(src.name)
    order = f.getGlyphOrder()
    mapping = {}
    for cid, u in uni_map.items():
        if u == 0xFFFF:
            continue
        gid = cid
        if cid2gid is not None:
            gid = cid2gid[cid] if cid < len(cid2gid) else 0
        if 0 < gid < len(order):
            mapping[u] = order[gid]
    cmap = newTable("cmap")
    cmap.tableVersion = 0
    sub = CmapSubtable.newSubtable(4)
    sub.platformID, sub.platEncID, sub.language, sub.format = 3, 1, 0, 4
    sub.cmap = dict(mapping)
    cmap.tables = [sub]
    f["cmap"] = cmap
    f.save(out_path)
    os.unlink(src.name)
    return set(mapping.keys())


def get_cid2gid(doc, type0_xref):
    """Read the descendant font's CIDToGIDMap stream, if the PDF has one."""
    key = doc.xref_get_key(type0_xref, "DescendantFonts")
    m = re.search(r"(\d+)\s+0\s+R", key[1] or "")
    if not m:
        return None
    desc = int(m.group(1))
    k = doc.xref_get_key(desc, "CIDToGIDMap")
    if k[0] != "xref" or not k[1].endswith(" 0 R"):
        return None
    data = doc.xref_stream(int(k[1].split()[0]))
    return [int.from_bytes(data[i:i + 2], "big") for i in range(0, len(data), 2)]


def load_fallback(path, weight):
    if not path:
        return None
    if path.lower().endswith(".ttc"):
        # MuPDF wants a single face; take face 0 out of the collection
        coll = TTCollection(path)
        tmp = tempfile.NamedTemporaryFile(suffix=".ttf", delete=False)
        tmp.close()
        coll.fonts[0].save(tmp.name)
        path = tmp.name
    f = TTFont(path)
    if "fvar" in f and weight is not None:
        inst = instantiateVariableFont(f, {"wght": weight}, inplace=False, updateFontNames=True)
        tmp = tempfile.NamedTemporaryFile(suffix=".ttf", delete=False)
        tmp.close()
        inst.save(tmp.name)
        return tmp.name, f["head"].unitsPerEm
    return path, f["head"].unitsPerEm


def build_adv_table(spans):
    """Learn em advances from the document itself; document values win over
    the defaults, because digit/hyphen widths differ between PingFang and YaHei."""
    acc = {}
    for s in spans:
        chars = s["chars"]
        size = s["size"]
        for i, c in enumerate(chars):
            if i + 1 < len(chars):
                a = chars[i + 1]["origin"][0] - c["origin"][0]
            else:
                a = s["bbox"][2] - c["origin"][0]
            if a > 0:
                acc.setdefault(c["c"], []).append(a / size)
    adv = dict(DEFAULT_ADV)
    for ch, vals in acc.items():
        vals.sort()
        adv[ch] = vals[len(vals) // 2]  # median: robust against odd spans
    return adv


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("pdf")
    ap.add_argument("--spec", required=True)
    ap.add_argument("--page", type=int, default=0)
    ap.add_argument("--out-pdf", required=True)
    ap.add_argument("--out-png")
    ap.add_argument("--dpi", type=float, default=150)
    args = ap.parse_args()

    with open(args.spec, encoding="utf-8") as fh:
        spec = json.load(fh)
    replacements = spec["replacements"]

    doc = pymupdf.open(args.pdf)
    page = doc[args.page]
    raw = page.get_text("rawdict")
    spans = []
    for b in raw["blocks"]:
        if b["type"]:
            continue
        for line in b["lines"]:
            for s in line["spans"]:
                s["text"] = "".join(c["c"] for c in s["chars"])
                spans.append(s)
    adv = build_adv_table(spans)

    # primary font: the document's own, if it can be addressed after patching
    primary_path = None
    primary_cov = set()
    needed = set()
    for r in replacements:
        needed.update(r["replace"])

    # Pick the embedded font whose rebuilt cmap actually addresses the needed
    # glyphs. PDFs that went through a previous edit + subset_fonts() can carry
    # broken glyph tables (zero advances, shifted names) in their first font,
    # while a later embedded copy of the same face is intact.
    candidates = []
    for f in page.get_fonts(full=True):
        xref, fname = f[0], f[4]
        try:
            name, ext, typ, buf = doc.extract_font(xref)
        except Exception:
            continue
        if not buf:
            continue
        key = doc.xref_get_key(xref, "ToUnicode")
        if key[0] != "xref" or not key[1].endswith(" 0 R"):
            continue
        try:
            stream = doc.xref_stream(int(key[1].split()[0])).decode("latin-1")
        except Exception:
            continue
        uni = parse_unicode_map(stream)
        if not uni:
            continue
        cid2gid = get_cid2gid(doc, xref)
        tmpdir = tempfile.mkdtemp(prefix="pdfretype_")
        cand = os.path.join(tmpdir, "cand.ttf")
        try:
            cov = patch_font(buf, uni, cand, cid2gid)
            t = TTFont(cand)
            cmap = t.getBestCmap() or {}
            hmtx, em = t["hmtx"], float(t["head"].unitsPerEm)
        except Exception as exc:
            print("  font %-24s skipped (%s)" % (name, exc))
            continue
        good = 0
        for ch in needed:
            g = cmap.get(ord(ch))
            if not g:
                continue
            try:
                a = hmtx[g][0] / em
            except KeyError:
                continue
            # a valid glyph must have a sane advance and match the document's
            # learned width for that character
            if a > 0.05 and abs(a - adv.get(ch, 1.0)) <= 0.15:
                good += 1
        print("  font %-24s %-6s valid=%d/%d%s" %
              (name, fname, good, len(needed), " via CIDToGIDMap" if cid2gid else ""))
        candidates.append((good, len(cov), cand, set(cmap.keys()), name))

    if candidates:
        candidates.sort(key=lambda c: (-c[0], -c[1]))
        good, _, cand, cm, name = candidates[0]
        if good > 0:
            primary_path, primary_cov = cand, cm
            print("primary font: %s  valid chars %d/%d" % (name, good, len(needed)))
        else:
            print("no embedded font valid for the needed chars -> fallback only")

    # Only load / embed the fallback when the primary cannot cover every char;
    # an unused 10 MB Noto instance would otherwise bloat the output PDF.
    need_fb = primary_path is None or any(
        ord(ch) not in primary_cov for r in replacements for ch in r["replace"])
    fallback_path = None
    if need_fb:
        fallback_path, _ = load_fallback(spec.get("fallback_font"), spec.get("fallback_weight"))
    if primary_path is None and fallback_path is None:
        raise SystemExit("no primary font and no fallback_font given")

    def find_span(target, span_filter=None, size=None):
        cands = spans
        if span_filter:
            exact = [s for s in spans if s["text"] == span_filter]
            cands = exact or [s for s in spans if span_filter in s["text"]]
        for s in cands:
            if size is not None and abs(s["size"] - size) > 0.01:
                continue
            if target in s["text"]:
                return s, s["text"].index(target)
        raise SystemExit("text not found: %r (span filter %r, size %r)"
                         % (target, span_filter, size))

    # 0) optional whole-band deletions (table rows, stamp areas). graphics=1 also
    # removes the row outlines so the table closes at the previous row's border.
    deletions = spec.get("deletions", [])
    if deletions:
        for d in deletions:
            page.add_redact_annot(pymupdf.Rect(*d["rect"]), fill=(1, 1, 1))
        page.apply_redactions(images=0, graphics=1, text=0)
        print("deleted %d band(s)" % len(deletions))

    # 1) redact original runs
    plan = []
    for r in replacements:
        finds = r["find"] if isinstance(r["find"], list) else [r["find"]]
        first = None
        rects = []
        for f in finds:
            s, i = find_span(f, r.get("span"), r.get("size"))
            j = i + len(f)
            chars = s["chars"]
            x0 = chars[i]["origin"][0]
            x1 = chars[j]["origin"][0] if j < len(chars) else s["bbox"][2]
            y0 = min(c["bbox"][1] for c in chars[i:j])
            y1 = max(c["bbox"][3] for c in chars[i:j])
            rects.append(pymupdf.Rect(x0 - 0.4, y0 - 0.4, x1 + 0.4, y1 + 0.4))
            if first is None:
                first = (s, i, x0, chars[i]["origin"][1])
        plan.append({"r": r, "rects": rects, "first": first})

    for p in plan:
        for rect in p["rects"]:
            page.add_redact_annot(rect, fill=(1, 1, 1))
    page.apply_redactions(images=0, graphics=0, text=0)

    # 2) insert fonts after redaction: redaction rebuilds page resources.
    # Resource names must not collide with fonts already in the page (a PDF that
    # was itself produced by this tool already has PRIM/FALL and re-inserting
    # under the same name renders blank/wrong glyphs).
    used = {f[4] for f in page.get_fonts(full=True)}

    def fresh(base):
        name, i = base, 0
        while name in used:
            i += 1
            name = "%s%d" % (base, i)
        used.add(name)
        return name

    names = {}
    if primary_path:
        fn = fresh("PRIM")
        page.insert_font(fontname=fn, fontbuffer=open(primary_path, "rb").read())
        names["primary"] = fn
    if fallback_path:
        fn = fresh("FALL")
        page.insert_font(fontname=fn, fontbuffer=open(fallback_path, "rb").read())
        names["fallback"] = fn

    def width_of(text, size):
        return sum(adv.get(c, 1.0) for c in text) * size

    def insert_run(text, size, x, baseline, color=(0, 0, 0)):
        if primary_path and all(ord(c) in primary_cov for c in text):
            page.insert_text((x, baseline), text, fontname=names["primary"],
                             fontsize=size, color=color)
            return
        if not fallback_path:
            raise SystemExit("glyph missing from subset and no fallback_font: %r" % text)
        if not primary_path:
            # nothing reusable in the embedded subset: set the whole run in the
            # fallback face so spacing and text extraction stay natural
            page.insert_text((x, baseline), text, fontname=names["fallback"],
                             fontsize=size, color=color)
            return
        pen = x
        for c in text:
            if ord(c) in primary_cov:
                page.insert_text((pen, baseline), c, fontname=names["primary"],
                                 fontsize=size, color=color)
            else:
                off = (0.6 - 0.555) / 2 * size if c.isdigit() else 0.0
                page.insert_text((pen + off, baseline), c, fontname=names["fallback"],
                                 fontsize=size, color=color)
            pen += adv.get(c, 1.0) * size

    # 3) insert replacements
    for p in plan:
        r = p["r"]
        new = r["replace"]
        s, i, x_origin, baseline = p["first"]
        size = s["size"]
        align = r.get("align", "left")
        if align == "center":
            cx = r.get("center_x", (s["bbox"][0] + s["bbox"][2]) / 2)
            x = cx - width_of(new, size) / 2
            baseline = r.get("baseline", baseline)
        else:
            x = x_origin
            baseline = r.get("baseline", baseline)
        # keep the span's own paint: #333 info rows and #666 table rows are common,
        # hard-coding black makes the replacement visibly bolder than its neighbours
        cint = s.get("color", 0)
        color = (((cint >> 16) & 255) / 255.0,
                 ((cint >> 8) & 255) / 255.0,
                 (cint & 255) / 255.0)
        insert_run(new, size, x, baseline, color)
        print("replace %-28r -> %-28r  size=%.2fpt %s color=#%06x"
              % (r["find"], new, size, align, cint))

    doc.subset_fonts()
    if os.path.abspath(args.out_pdf) == os.path.abspath(args.pdf):
        # MuPDF refuses non-incremental save over the input; write beside it and swap.
        tmp_out = args.out_pdf + ".tmp.pdf"
        doc.save(tmp_out, garbage=3, deflate=True)
        doc.close()
        os.replace(tmp_out, args.out_pdf)
    else:
        doc.save(args.out_pdf, garbage=3, deflate=True)
    print("pdf saved:", args.out_pdf)

    if args.out_png:
        d = pymupdf.open(args.out_pdf)
        pix = d[0].get_pixmap(matrix=pymupdf.Matrix(args.dpi / 72.0, args.dpi / 72.0), alpha=False)
        pix.save(args.out_png)
        print("png saved: %s  %dx%d" % (args.out_png, pix.width, pix.height))
        txt = d[0].get_text().replace("\n", " | ")[:400]
        enc = sys.stdout.encoding or "utf-8"
        print("text check:", txt.encode(enc, "replace").decode(enc, "replace"))


if __name__ == "__main__":
    sys.exit(main())
