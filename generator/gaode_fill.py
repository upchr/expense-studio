#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Fill the blank 高德 itinerary template from a JSON data file.

Template: assets/高德行程单_空值模板.pdf   (labels + header + 1 empty row + notes)
Data    : 用户数据导入模板.json          (see assets/用户数据导入模板.json)

What it does:
  * redacts the blank 共计…合计… 元 skeleton and redraws the full line so any
    trip count / amount width fits;
  * draws rows 2..N with the same border geometry (pitch 30.8pt) and shifts the
    three footer notes down by (N-1)*30.8pt;
  * fills 申请日期 / 行程起止日期 / 行程人手机号;
  * fills every table cell centred on the header column centres;
  * reuses the template's embedded PingFang subset (choose the font whose
    rebuilt cmap & advances are valid) and falls back to Noto Sans SC 300 for
    glyphs missing from the subset;
  * renders the PDF to PNG at 150 dpi and names both files
    <服务商>_<行程开始日期>_行程单.{pdf,png}.

Run:
  python -I gaode_fill.py --data 用户数据.json --out-dir . [--template T.pdf]
"""
import argparse
import json
import os
import re
import sys
import tempfile
from decimal import Decimal, InvalidOperation

import pymupdf
from fontTools.ttLib import TTFont

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pdf_retype as pr  # noqa: E402

# ---- template geometry (pt), measured from 高德行程单_空值模板.pdf ----------
ROW_TOP = 335.5
ROW_PITCH = 30.8
ROW1_BASELINE = 353.07
ROW_SIZE = 7.26
INFO_SIZE = 7.71
DATE_ORG = (83.95, 268.70)
RANGE_ORG = (279.54, 268.70)
PHONE_ORG = (99.37, 282.26)
TOTAL_ORG = (225.57, 282.26)
NOTES_X = 40.25
NOTES_BASELINES = [402.02, 415.58, 429.14]
NOTES_TEXTS = [
    "1. 报销金额请以发票金额为准。",
    "2. 行程单金额可能包括路桥费、高速费、停车费、优惠券等附加费用金额。",
    "3. 发票发送时间可能与行程单不同，请耐心等候。",
]
GRAY = (0.4587, 0.4588, 0.4587)
MAX_ROWS = 10
HEADER_NAMES = ["序号", "服务商", "车型", "上车时间", "城市", "起点", "终点", "金额"]
HEADER_FALLBACK_X = {
    "序号": 52.7, "服务商": 91.75, "车型": 143.2, "上车时间": 207.55,
    "城市": 271.9, "起点": 349.1, "终点": 452.07, "金额": 529.29,
}


def die(msg):
    raise SystemExit("数据错误: " + msg)


def check_date(s, key):
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", str(s)):
        die("%s 应为 YYYY-MM-DD，得到 %r" % (key, s))
    return str(s)


def norm_datetime(s, key):
    """Normalise to YYYY-MM-DD HH:MM[:SS], preserving input precision
    (seconds kept only when the source string has them)."""
    import datetime as _dt
    s = str(s).strip()
    m = re.match(r"^(\d{4}-\d{2}-\d{2}) (\d{2}):(\d{2})(?::(\d{2}))?$", s)
    if not m:
        die("%s 应为 YYYY-MM-DD HH:MM 或 HH:MM:SS，得到 %r" % (key, s))
    has_sec = m.group(4) is not None
    full = "%s %s:%s:%s" % (m.group(1), m.group(2), m.group(3), m.group(4) or "00")
    try:
        _dt.datetime.strptime(full, "%Y-%m-%d %H:%M:%S")
    except ValueError:
        die("%s 不是合法时间: %r" % (key, s))
    return full if has_sec else full[:16]


def check_money(s, key):
    try:
        Decimal(str(s))
    except InvalidOperation:
        die("%s 不是数字: %r" % (key, s))
    if not re.match(r"^\d+(\.\d{1,2})?$", str(s)):
        die("%s 应为最多两位小数的金额，得到 %r" % (key, s))
    return str(s)


def load_data(path):
    with open(path, encoding="utf-8") as fh:
        data = json.load(fh)
    for k in ("申请日期", "服务商", "行程人手机号", "行程起止日期", "行程"):
        if k not in data:
            die("缺少字段 %s" % k)
    check_date(data["申请日期"], "申请日期")
    if not str(data["服务商"]).strip():
        die("服务商 不能为空")
    if not re.match(r"^1\d{10}$", str(data["行程人手机号"])):
        die("行程人手机号 应为 11 位数字")
    rg = data["行程起止日期"]
    if not isinstance(rg, dict) or "开始" not in rg or "结束" not in rg:
        die("行程起止日期 需要 {开始, 结束}")
    rg["开始"] = norm_datetime(rg["开始"], "行程起止日期.开始")
    rg["结束"] = norm_datetime(rg["结束"], "行程起止日期.结束")
    trips = data["行程"]
    if not isinstance(trips, list) or not trips:
        die("行程 至少要有 1 行")
    if len(trips) > MAX_ROWS:
        die("行程 最多 %d 行，当前 %d 行" % (MAX_ROWS, len(trips)))
    total_calc = Decimal("0")
    for i, t in enumerate(trips, 1):
        for k in ("车型", "上车时间", "城市", "起点", "终点", "金额"):
            if k not in t or str(t[k]).strip() == "":
                die("行程[%d] 缺少 %s" % (i, k))
        t["上车时间"] = norm_datetime(t["上车时间"], "行程[%d].上车时间" % i)
        check_money(t["金额"], "行程[%d].金额" % i)
        total_calc += Decimal(str(t["金额"]))
    if "共计" in data and data["共计"] not in (None, ""):
        try:
            n = int(data["共计"])
        except Exception:
            die("共计 应为整数")
        if n != len(trips):
            die("共计=%d 与行程行数=%d 不一致" % (n, len(trips)))
    if "合计" in data and str(data["合计"]).strip() != "":
        total = check_money(data["合计"], "合计")
        if abs(Decimal(total) - total_calc) > Decimal("0.005"):
            print("提示: 合计 %s 与各行金额之和 %.2f 不一致（按给定值写入）"
                  % (total, total_calc))
    else:
        total = "%.2f" % total_calc
    return data, total


def header_centers(spans):
    out = {}
    for name in HEADER_NAMES:
        cx = None
        for s in spans:
            if s["text"] == name or (name == "金额" and s["text"].startswith("金额")):
                cx = (s["bbox"][0] + s["bbox"][2]) / 2.0
                break
        out[name] = cx if cx is not None else HEADER_FALLBACK_X[name]
    return out


def pick_primary(doc, page, needed, adv):
    cands = []
    for f in page.get_fonts(full=True):
        xref, fname, base = f[0], f[4], f[3]
        try:
            buf = doc.extract_font(xref)[3]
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
        uni = pr.parse_unicode_map(stream)
        if not uni:
            continue
        cid2gid = pr.get_cid2gid(doc, xref)
        tmpdir = tempfile.mkdtemp(prefix="gaodefill_")
        cand = os.path.join(tmpdir, "cand.ttf")
        try:
            pr.patch_font(buf, uni, cand, cid2gid)
            t = TTFont(cand)
            cmap = t.getBestCmap() or {}
            hmtx, em = t["hmtx"], float(t["head"].unitsPerEm)
        except Exception:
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
            if a > 0.05 and abs(a - adv.get(ch, 1.0)) <= 0.15:
                good += 1
        cands.append((good, len(cmap), cand, set(cmap.keys()), base))
    cands.sort(key=lambda c: (-c[0], -c[1]))
    if cands and cands[0][0] > 0:
        return cands[0]
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", required=True)
    ap.add_argument("--template",
                    default=os.path.join(os.path.dirname(os.path.abspath(__file__)),
                                         "..", "assets", "高德行程单_空值模板.pdf"))
    ap.add_argument("--out-dir", default=".")
    ap.add_argument("--fallback", default=r"C:\Windows\Fonts\NotoSansSC-VF.ttf")
    ap.add_argument("--weight", type=int, default=300)
    ap.add_argument("--dpi", type=float, default=150)
    args = ap.parse_args()

    data, total = load_data(args.data)
    trips = data["行程"]
    service = str(data["服务商"]).strip()
    start_full = data["行程起止日期"]["开始"]
    start_date = start_full[:10]
    n = len(trips)

    base = "%s_%s_行程单" % (service, start_date)
    base = re.sub(r'[\\/:*?"<>|]+', "_", base)
    os.makedirs(args.out_dir, exist_ok=True)
    out_pdf = os.path.join(args.out_dir, base + ".pdf")
    out_png = os.path.join(args.out_dir, base + ".png")

    doc = pymupdf.open(args.template)
    page = doc[0]
    raw = page.get_text("rawdict")
    spans = []
    for b in raw["blocks"]:
        if b["type"]:
            continue
        for line in b["lines"]:
            for s in line["spans"]:
                s["text"] = "".join(c["c"] for c in s["chars"])
                spans.append(s)
    adv = pr.build_adv_table(spans)
    cols = header_centers(spans)

    # ---- texts to insert --------------------------------------------------
    date_text = data["申请日期"]
    range_text = "%s至%s" % (data["行程起止日期"]["开始"], data["行程起止日期"]["结束"])
    phone_text = data["行程人手机号"]
    total_text = "共计%d单行程，合计%s元" % (n, total)
    row_texts = []
    for i, t in enumerate(trips, 1):
        row_texts.append({
            "序号": str(i), "服务商": service, "车型": t["车型"],
            "上车时间": t["上车时间"], "城市": t["城市"], "起点": t["起点"],
            "终点": t["终点"], "金额": t["金额"],
        })
    notes = NOTES_TEXTS if n > 1 else []

    needed = set()
    for txt in [date_text, range_text, phone_text, total_text] + notes:
        needed.update(txt)
    for r in row_texts:
        for v in r.values():
            needed.update(v)

    picked = pick_primary(doc, page, needed, adv)
    primary_path = primary_cov = None
    if picked:
        good, _, cand, cm, name = picked
        primary_path, primary_cov = cand, cm
        print("primary font: %s (%d/%d needed chars)" % (name, good, len(needed)))
    else:
        print("primary font: none usable, fallback only")

    need_fb = primary_path is None or any(ord(c) not in primary_cov for c in needed)
    fallback_path = None
    if need_fb:
        fallback_path, _ = pr.load_fallback(args.fallback, args.weight)
        if not fallback_path:
            raise SystemExit("no primary and no fallback font")

    # ---- redactions: total skeleton line + notes (when rows > 1) ------------
    page.add_redact_annot(pymupdf.Rect(225.2, 273.0, 330.0, 286.5), fill=(1, 1, 1))
    if n > 1:
        for s in spans:
            if s["text"].startswith(("1. 报销", "2. 行程单", "3. 发票")):
                r = s["bbox"]
                page.add_redact_annot(pymupdf.Rect(r[0] - 0.3, r[1] - 0.3, r[2] + 0.3, r[3] + 0.3),
                                      fill=(1, 1, 1))
    page.apply_redactions(images=0, graphics=0, text=0)

    # ---- fonts (after redaction; unique resource names) ---------------------
    used = {f[4] for f in page.get_fonts(full=True)}

    def fresh(b):
        name, i = b, 0
        while name in used:
            i += 1
            name = "%s%d" % (b, i)
        used.add(name)
        return name

    names = {}
    if primary_path:
        names["primary"] = fresh("PRIM")
        page.insert_font(fontname=names["primary"], fontbuffer=open(primary_path, "rb").read())
    if fallback_path:
        names["fallback"] = fresh("FALL")
        page.insert_font(fontname=names["fallback"], fontbuffer=open(fallback_path, "rb").read())

    def insert_run(text, size, x, baseline):
        if primary_path and all(ord(c) in primary_cov for c in text):
            page.insert_text((x, baseline), text, fontname=names["primary"],
                             fontsize=size, color=(0, 0, 0))
            return
        if not primary_path:
            page.insert_text((x, baseline), text, fontname=names["fallback"],
                             fontsize=size, color=(0, 0, 0))
            return
        pen = x
        for c in text:
            if ord(c) in primary_cov:
                page.insert_text((pen, baseline), c, fontname=names["primary"],
                                 fontsize=size, color=(0, 0, 0))
            else:
                off = (0.6 - 0.555) / 2 * size if c.isdigit() else 0.0
                page.insert_text((pen + off, baseline), c, fontname=names["fallback"],
                                 fontsize=size, color=(0, 0, 0))
            pen += adv.get(c, 1.0) * size

    def put_left(text, size, x, baseline):
        insert_run(text, size, x, baseline)

    def put_center(text, size, cx, baseline):
        w = sum(adv.get(c, 1.0) for c in text) * size
        insert_run(text, size, cx - w / 2.0, baseline)

    # ---- extra row borders --------------------------------------------------
    if n > 1:
        bottom = ROW_TOP + n * ROW_PITCH
        for i in range(2, n + 1):
            y = ROW_TOP + i * ROW_PITCH - 0.45
            page.draw_line((39.4, y), (555.87, y), color=GRAY, width=0.85)
        page.draw_line((39.8, 366.3), (39.8, bottom), color=GRAY, width=0.85)
        page.draw_line((555.4, 366.3), (555.4, bottom), color=GRAY, width=0.85)

    # ---- info block ---------------------------------------------------------
    put_left(date_text, INFO_SIZE, DATE_ORG[0], DATE_ORG[1])
    put_left(range_text, INFO_SIZE, RANGE_ORG[0], RANGE_ORG[1])
    put_left(phone_text, INFO_SIZE, PHONE_ORG[0], PHONE_ORG[1])
    put_left(total_text, INFO_SIZE, TOTAL_ORG[0], TOTAL_ORG[1])

    # ---- table rows ---------------------------------------------------------
    COL_EDGES = [39.4, 65.99, 117.47, 168.94, 246.16, 297.64, 400.59, 503.54, 555.87]
    TIME_W = COL_EDGES[4] - COL_EDGES[3]
    for idx, r in enumerate(row_texts):
        baseline = ROW1_BASELINE + idx * ROW_PITCH
        for col in HEADER_NAMES:
            size = ROW_SIZE
            if col == "上车时间":
                w = sum(adv.get(c, 1.0) for c in r[col]) * size
                if w > TIME_W - 0.8:
                    size = size * (TIME_W - 0.8) / w
            put_center(r[col], size, cols[col], baseline)

    # ---- notes shifted down -------------------------------------------------
    if n > 1:
        dy = (n - 1) * ROW_PITCH
        for txt, base_y in zip(NOTES_TEXTS, NOTES_BASELINES):
            insert_run(txt, INFO_SIZE, NOTES_X, base_y + dy)

    doc.subset_fonts()
    doc.save(out_pdf, garbage=3, deflate=True)
    d2 = pymupdf.open(out_pdf)
    pix = d2[0].get_pixmap(matrix=pymupdf.Matrix(args.dpi / 72.0, args.dpi / 72.0), alpha=False)
    pix.save(out_png)
    print("pdf:", out_pdf)
    print("png:", out_png, "%dx%d" % (pix.width, pix.height))
    print("共计 %d 单，合计 %s 元；%d 行行程" % (n, total, n))


if __name__ == "__main__":
    sys.exit(main())
