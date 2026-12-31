#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Fill the blank 滴滴出行 itinerary template from a JSON data file.

Template: assets/滴滴行程单_空值模板.pdf  (labels + header + 1 empty row)
Data    : assets/滴滴用户数据导入模板.json

Capabilities mirroring gaode_fill.py:
  * 申请日期 / 行程起止日期 / 行程人手机号 written at their original origins;
  * 共 N 笔行程， 合计 X 元 redrawn as a whole line (auto totals, or explicit);
  * table rows 1..N: borders cloned in the DiDi style (filled light-grey
    strips, pitch 35.775pt), weekday computed from 上车时间, columns centred
    on the header centres;
  * original Microsoft YaHei subset reused via CIDToGIDMap; rare chars fall
    back to system Microsoft YaHei (same family);
  * output <服务商>_<行程开始日期>_行程单.pdf/.png (150 dpi).

Data schema:
{
  "申请日期": "2026-11-29",
  "行程人手机号": "13800138000",
  "行程起止日期": {"开始": "2026-11-25", "结束": "2026-11-26"},
  "行程": [
    {"车型": "特惠快车", "上车时间": "2026-11-25 23:35", "城市": "北京市",
     "起点": "示例大厦A座", "终点": "示例广场B座",
     "里程": "31.8", "金额": "72.50", "备注": ""}
  ],
  "共计": 1,
  "合计": "72.50",
  "服务商": "滴滴出行"
}

Run:
  python -I didi_fill.py --data 滴滴数据.json --out-dir . [--template T.pdf]
"""
import argparse
import datetime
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

# ---- template geometry (pt), measured from 滴滴行程单_空值模板.pdf --------
INFO_SIZE = 9.0
ROW_SIZE = 6.0
DATE_ORG = (72.33, 290.25)
RANGE_ORG = (344.28, 290.25)
PHONE_ORG = (90.33, 304.12)
TOTAL_ORG = (281.28, 304.12)
TOTAL_ERASE = (280.0, 294.0, 430.0, 308.0)

TABLE_TOP = 360.0
PITCH = 35.775
ROW1_BASE = 380.59
TIME1_DY = -3.86
WEEKDAY_DY = 3.90

TABLE_X0 = 22.125
TABLE_X1 = 573.15
COL_EDGES = [22.125, 44.1375, 77.175, 121.2, 154.238, 302.812, 445.913, 489.9, 528.413, 572.4]
COL_NAMES = ["序号", "车型", "上车时间", "城市", "起点", "终点", "里程", "金额", "备注"]
COL_CENTERS = [(COL_EDGES[i] + COL_EDGES[i + 1]) / 2.0 for i in range(9)]
BORDER_FILL = (0.92941, 0.92941, 0.92941)
INFO_COLOR = (0x33 / 255.0, 0x33 / 255.0, 0x33 / 255.0)
ROW_COLOR = (0x66 / 255.0, 0x66 / 255.0, 0x66 / 255.0)
MAX_ROWS = 10
WEEKDAYS = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]


def die(msg):
    raise SystemExit("数据错误: " + msg)


def check_date(s, key):
    if not re.match(r"^\d{4}-\d{2}-\d{2}$", str(s)):
        die("%s 应为 YYYY-MM-DD，得到 %r" % (key, s))
    try:
        datetime.date.fromisoformat(str(s))
    except ValueError:
        die("%s 不是合法日期: %r" % (key, s))
    return str(s)


def norm_datetime(s, key):
    """Normalise to YYYY-MM-DD HH:MM[:SS], preserving input precision
    (seconds kept only when the source string has them)."""
    s = str(s).strip()
    m = re.match(r"^(\d{4}-\d{2}-\d{2}) (\d{2}):(\d{2})(?::(\d{2}))?$", s)
    if not m:
        die("%s 应为 YYYY-MM-DD HH:MM 或 HH:MM:SS，得到 %r" % (key, s))
    has_sec = m.group(4) is not None
    full = "%s %s:%s:%s" % (m.group(1), m.group(2), m.group(3), m.group(4) or "00")
    try:
        datetime.datetime.strptime(full, "%Y-%m-%d %H:%M:%S")
    except ValueError:
        die("%s 不是合法时间: %r" % (key, s))
    return full if has_sec else full[:16]


def check_money(s, key):
    try:
        Decimal(str(s))
    except InvalidOperation:
        die("%s 不是数字: %r" % (key, s))
    if not re.match(r"^\d+(\.\d{1,2})?$", str(s)):
        die("%s 应为最多两位小数的金额/数字，得到 %r" % (key, s))
    return str(s)


def load_data(path):
    with open(path, encoding="utf-8") as fh:
        data = json.load(fh)
    for k in ("申请日期", "行程人手机号", "行程起止日期", "行程"):
        if k not in data:
            die("缺少字段 %s" % k)
    check_date(data["申请日期"], "申请日期")
    if not re.match(r"^1\d{10}$", str(data["行程人手机号"])):
        die("行程人手机号 应为 11 位数字")
    rg = data["行程起止日期"]
    if not isinstance(rg, dict) or "开始" not in rg or "结束" not in rg:
        die("行程起止日期 需要 {开始, 结束}")
    check_date(rg["开始"], "行程起止日期.开始")
    check_date(rg["结束"], "行程起止日期.结束")
    trips = data["行程"]
    if not isinstance(trips, list) or not trips:
        die("行程 至少要有 1 行")
    if len(trips) > MAX_ROWS:
        die("行程 最多 %d 行，当前 %d 行" % (MAX_ROWS, len(trips)))
    total_calc = Decimal("0")
    for i, t in enumerate(trips, 1):
        for k in ("车型", "上车时间", "城市", "起点", "终点", "里程", "金额"):
            if k not in t or str(t[k]).strip() == "":
                die("行程[%d] 缺少 %s" % (i, k))
        t["上车时间"] = norm_datetime(t["上车时间"], "行程[%d].上车时间" % i)
        check_money(t["里程"], "行程[%d].里程" % i)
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


def pick_primary(doc, page, needed, adv):
    cands = []
    for f in page.get_fonts(full=True):
        xref, base = f[0], f[3]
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
        tmpdir = tempfile.mkdtemp(prefix="didifill_")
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
                                         "..", "assets", "滴滴行程单_空值模板.pdf"))
    ap.add_argument("--out-dir", default=".")
    ap.add_argument("--fallback", default=r"C:\Windows\Fonts\msyh.ttc")
    ap.add_argument("--weight", type=int, default=None)
    ap.add_argument("--dpi", type=float, default=150)
    args = ap.parse_args()

    data, total = load_data(args.data)
    trips = data["行程"]
    service = str(data.get("服务商") or "滴滴出行").strip()
    start_date = data["行程起止日期"]["开始"][:10]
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

    # ---- texts to insert ---------------------------------------------------
    date_text = data["申请日期"]
    range_text = "%s 至 %s" % (data["行程起止日期"]["开始"], data["行程起止日期"]["结束"])
    phone_text = data["行程人手机号"]
    total_text = "共%d笔行程， 合计%s元" % (n, total)

    rows = []
    for i, t in enumerate(trips, 1):
        has_sec = len(t["上车时间"]) > 16
        fmt = "%Y-%m-%d %H:%M:%S" if has_sec else "%Y-%m-%d %H:%M"
        dt = datetime.datetime.strptime(t["上车时间"], fmt)
        rows.append({
            "序号": str(i),
            "车型": str(t["车型"]),
            "时间": dt.strftime("%m-%d %H:%M:%S" if has_sec else "%m-%d %H:%M"),
            "星期": WEEKDAYS[dt.weekday()],
            "城市": str(t["城市"]),
            "起点": str(t["起点"]),
            "终点": str(t["终点"]),
            "里程": str(t["里程"]),
            "金额": str(t["金额"]),
            "备注": str(t.get("备注") or ""),
        })

    needed = set()
    for txt in (date_text, range_text, phone_text, total_text):
        needed.update(txt)
    for r in rows:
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

    # ---- redact the total skeleton line ------------------------------------
    page.add_redact_annot(pymupdf.Rect(*TOTAL_ERASE), fill=(1, 1, 1))
    page.apply_redactions(images=0, graphics=0, text=0)

    # ---- fonts after redaction, unique names --------------------------------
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

    def insert_run(text, size, x, baseline, color):
        if primary_path and all(ord(c) in primary_cov for c in text):
            page.insert_text((x, baseline), text, fontname=names["primary"],
                             fontsize=size, color=color)
            return
        if not primary_path:
            page.insert_text((x, baseline), text, fontname=names["fallback"],
                             fontsize=size, color=color)
            return
        pen = x
        for c in text:
            if ord(c) in primary_cov:
                page.insert_text((pen, baseline), c, fontname=names["primary"],
                                 fontsize=size, color=color)
            else:
                off = (0.6 - 0.586) / 2 * size if c.isdigit() else 0.0
                page.insert_text((pen + off, baseline), c, fontname=names["fallback"],
                                 fontsize=size, color=color)
            pen += adv.get(c, 1.0) * size

    def put_left(text, size, x, baseline, color):
        insert_run(text, size, x, baseline, color)

    def put_center(text, size, cx, baseline, color):
        w = sum(adv.get(c, 1.0) for c in text) * size
        insert_run(text, size, cx - w / 2.0, baseline, color)

    # ---- extra row borders (DiDi style: filled light-grey strips) ----------
    if n > 1:
        bottom_strip_top = TABLE_TOP + n * PITCH
        for i in range(2, n + 1):
            y = TABLE_TOP + i * PITCH
            page.draw_rect(pymupdf.Rect(TABLE_X0, y, TABLE_X1, y + 0.75),
                           color=None, fill=BORDER_FILL)
        y_v0 = TABLE_TOP + PITCH + 0.75   # 396.525 = bottom of row1 verticals
        y_v1 = bottom_strip_top + 0.75
        for x in COL_EDGES:
            page.draw_rect(pymupdf.Rect(x, y_v0, x + 0.75, y_v1),
                           color=None, fill=BORDER_FILL)

    # ---- info block ---------------------------------------------------------
    put_left(date_text, INFO_SIZE, DATE_ORG[0], DATE_ORG[1], INFO_COLOR)
    put_left(range_text, INFO_SIZE, RANGE_ORG[0], RANGE_ORG[1], INFO_COLOR)
    put_left(phone_text, INFO_SIZE, PHONE_ORG[0], PHONE_ORG[1], INFO_COLOR)
    put_left(total_text, INFO_SIZE, TOTAL_ORG[0], TOTAL_ORG[1], INFO_COLOR)

    # ---- table rows ---------------------------------------------------------
    time_col_w = COL_EDGES[3] - COL_EDGES[2]
    for i, r in enumerate(rows):
        base_y = ROW1_BASE + i * PITCH
        put_center(r["序号"], ROW_SIZE, COL_CENTERS[0], base_y, ROW_COLOR)
        put_center(r["车型"], ROW_SIZE, COL_CENTERS[1], base_y, ROW_COLOR)
        tsize = ROW_SIZE
        tw = sum(adv.get(c, 1.0) for c in r["时间"]) * tsize
        if tw > time_col_w - 0.8:
            tsize = tsize * (time_col_w - 0.8) / tw
        put_center(r["时间"], tsize, COL_CENTERS[2], base_y + TIME1_DY, ROW_COLOR)
        put_center(r["星期"], ROW_SIZE, COL_CENTERS[2], base_y + WEEKDAY_DY, ROW_COLOR)
        put_center(r["城市"], ROW_SIZE, COL_CENTERS[3], base_y, ROW_COLOR)
        put_center(r["起点"], ROW_SIZE, COL_CENTERS[4], base_y, ROW_COLOR)
        put_center(r["终点"], ROW_SIZE, COL_CENTERS[5], base_y, ROW_COLOR)
        put_center(r["里程"], ROW_SIZE, COL_CENTERS[6], base_y, ROW_COLOR)
        put_center(r["金额"], ROW_SIZE, COL_CENTERS[7], base_y, ROW_COLOR)
        if r["备注"]:
            put_center(r["备注"], ROW_SIZE, COL_CENTERS[8], base_y, ROW_COLOR)

    doc.subset_fonts()
    doc.save(out_pdf, garbage=3, deflate=True)
    d2 = pymupdf.open(out_pdf)
    pix = d2[0].get_pixmap(matrix=pymupdf.Matrix(args.dpi / 72.0, args.dpi / 72.0), alpha=False)
    pix.save(out_png)
    print("pdf:", out_pdf)
    print("png:", out_png, "%dx%d" % (pix.width, pix.height))
    print("共 %d 笔，合计 %s 元；%d 行行程" % (n, total, n))


if __name__ == "__main__":
    sys.exit(main())
