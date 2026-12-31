#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Single entry point bundled into the generator exe by PyInstaller.

Usage:
  gen.exe --kind gaode|didi --data data.json --out-dir DIR
          [--with-bill] [--bill-base-time "YYYY-MM-DD HH:MM:SS"] [--zip]
  gen.exe --kind bill_gaode|bill_didi --data bill.json --out-dir DIR

--with-bill additionally renders the Alipay bill PNG; --zip packs the outputs
(PDF + PNG, plus bill PNG when present) into one ZIP. In ZIP mode the caller
deletes the loose files after reading previews.
Prints RESULT_* lines; when --result-file is given, writes UTF-8 JSON.
"""
import argparse
import datetime
import json
import os
import random
import re
import sys
import zipfile
from decimal import Decimal

# Windows 管道默认按 cp936 输出，路径/报错含中文时外部按 UTF-8 解码会乱码。
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import gaode_fill
import didi_fill
import bill_gen

ROOT = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
ASSETS = os.path.join(ROOT, "assets")

DT_RE = re.compile(r"^(\d{4}-\d{2}-\d{2}) (\d{2}):(\d{2})(?::(\d{2}))?$")
SAFE_RE = re.compile(r'[\\/:*?"<>|]+')


def parse_dt(value, label):
    """Parse YYYY-MM-DD HH:MM[:SS]; return (datetime, has_seconds)."""
    text = str(value or "").strip()
    m = DT_RE.match(text)
    if not m:
        raise SystemExit("数据错误: %s 应为 YYYY-MM-DD HH:MM 或 HH:MM:SS，得到 %r" % (label, value))
    has_sec = m.group(4) is not None
    out = "%s %s:%s:%s" % (m.group(1), m.group(2), m.group(3), m.group(4) or "00")
    try:
        dt = datetime.datetime.strptime(out, "%Y-%m-%d %H:%M:%S")
    except ValueError:
        raise SystemExit("数据错误: %s 不是合法时间: %r" % (label, value))
    return dt, has_sec


def norm_dt(value, label):
    return parse_dt(value, label)[0].strftime("%Y-%m-%d %H:%M:%S")


DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def norm_date(value, label):
    text = str(value or "").strip()
    if not DATE_RE.match(text):
        raise SystemExit("数据错误: %s 应为 YYYY-MM-DD，得到 %r" % (label, value))
    try:
        datetime.datetime.strptime(text, "%Y-%m-%d")
    except ValueError:
        raise SystemExit("数据错误: %s 不是合法日期: %r" % (label, value))
    return text


def validate_range(kind, data):
    """Range order + every trip time must stay inside [start, end]."""
    rg = data.get("行程起止日期") or {}
    trips = data.get("行程") or []
    if kind == "gaode":
        start, _ = parse_dt(rg.get("开始"), "行程起止日期.开始")
        end, _ = parse_dt(rg.get("结束"), "行程起止日期.结束")
        if end < start:
            raise SystemExit("数据错误: 行程结束时间不能早于开始时间")
        start_min = start.replace(second=0, microsecond=0)
        end_min = end.replace(second=0, microsecond=0)
        for i, t in enumerate(trips, 1):
            d, has_sec = parse_dt(t.get("上车时间"), "行程[%d].上车时间" % i)
            # 到分精度按分钟粒度比较，避免 09:00 与 09:00:05 误判
            lo, hi = (start, end) if has_sec else (start_min, end_min)
            if d < lo:
                raise SystemExit("数据错误: 行程[%d] 上车时间不能早于行程开始时间" % i)
            if d > hi:
                raise SystemExit("数据错误: 行程[%d] 上车时间不能晚于行程结束时间" % i)
    else:
        start = norm_date(rg.get("开始"), "行程起止日期.开始")
        end = norm_date(rg.get("结束"), "行程起止日期.结束")
        if end < start:
            raise SystemExit("数据错误: 行程结束日期不能早于开始日期")
        start_dt = datetime.datetime.strptime(start + " 00:00:00", "%Y-%m-%d %H:%M:%S")
        end_dt = datetime.datetime.strptime(end + " 23:59:59", "%Y-%m-%d %H:%M:%S")
        for i, t in enumerate(trips, 1):
            d, _ = parse_dt(t.get("上车时间"), "行程[%d].上车时间" % i)
            if d < start_dt:
                raise SystemExit("数据错误: 行程[%d] 上车时间不能早于行程开始时间" % i)
            if d > end_dt:
                raise SystemExit("数据错误: 行程[%d] 上车时间不能晚于行程结束时间" % i)


def trip_total(data):
    total = Decimal("0")
    for t in data.get("行程") or []:
        total += Decimal(str(t.get("金额", "0")))
    return "%.2f" % total


def build_combined_bill(kind, data, base_arg):
    """Derive bill data from the itinerary: total amount + end time + 0..300s."""
    platform = "高德打车" if kind == "gaode" else "滴滴出行"
    base_raw = (base_arg or "").strip()
    if not base_raw and kind == "gaode":
        base_raw = str((data.get("行程起止日期") or {}).get("结束") or "")
    if not base_raw:
        raise SystemExit(
            "数据错误: 缺少下车时间/行程截止时间，无法计算支付时间，请在页面填写后再生成"
        )
    base = norm_dt(base_raw, "支付基准时间")
    base_dt = datetime.datetime.strptime(base, "%Y-%m-%d %H:%M:%S")
    offset = random.SystemRandom().randint(0, 300)
    pay_time = (base_dt + datetime.timedelta(seconds=offset)).strftime("%Y-%m-%d %H:%M:%S")
    total = trip_total(data)
    bill = {
        "平台": platform,
        "金额": "-" + total,
        "支付时间": pay_time,
    }
    ride_time = None
    if kind == "gaode":
        trips = data.get("行程") or []
        if not trips:
            raise SystemExit("数据错误: 行程为空，无法确定乘车时间")
        ride_time = norm_dt(trips[0].get("上车时间"), "行程[1].上车时间")
        bill["乘车时间"] = ride_time
    return bill, {"base": base, "offset": offset, "ride_time": ride_time}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--kind", required=True,
                    choices=["gaode", "didi", "bill_gaode", "bill_didi"])
    ap.add_argument("--data", required=True)
    ap.add_argument("--out-dir", required=True)
    ap.add_argument("--result-file", default=None)
    ap.add_argument("--with-bill", action="store_true")
    ap.add_argument("--bill-base-time", default=None)
    ap.add_argument("--zip", action="store_true", dest="with_zip")
    args = ap.parse_args()

    with open(args.data, encoding="utf-8") as fh:
        data = json.load(fh)

    res = {"kind": args.kind, "pdf": "", "png": "", "bill_png": "", "zip": "",
           "bill_platform": "", "bill_amount": "", "bill_pay_time": ""}

    if args.kind in ("bill_gaode", "bill_didi"):
        platform = "高德打车" if args.kind == "bill_gaode" else "滴滴出行"
        info = bill_gen.generate_bill(data, args.out_dir, platform=platform)
        res.update({
            "png": info["path"],
            "bill_png": info["path"],
            "bill_platform": info["platform"],
            "bill_amount": info["amount"],
            "bill_pay_time": info["pay_time"],
        })
    else:
        # Validate range/trip times and bill base time before writing anything,
        # so bad input never leaves partial files behind.
        validate_range(args.kind, data)
        combined = build_combined_bill(args.kind, data, args.bill_base_time) if args.with_bill else None
        noto = os.path.join(ASSETS, "NotoSansSC-Light.ttf")
        if args.kind == "gaode":
            tpl = os.path.join(ASSETS, "gaode_template.pdf")
            sys.argv = ["gaode_fill", "--data", args.data, "--out-dir", args.out_dir,
                        "--template", tpl, "--fallback", noto]
            gaode_fill.main()
            service = str(data.get("服务商") or "").strip()
        else:
            tpl = os.path.join(ASSETS, "didi_template.pdf")
            msyh = r"C:\Windows\Fonts\msyh.ttc"
            fb = msyh if os.path.exists(msyh) else noto
            sys.argv = ["didi_fill", "--data", args.data, "--out-dir", args.out_dir,
                        "--template", tpl, "--fallback", fb]
            didi_fill.main()
            service = str(data.get("服务商") or "滴滴出行").strip()

        start = data["行程起止日期"]["开始"][:10]
        base = SAFE_RE.sub("_", "%s_%s_行程单" % (service, start))
        res["pdf"] = os.path.join(args.out_dir, base + ".pdf")
        res["png"] = os.path.join(args.out_dir, base + ".png")

        if args.with_bill:
            bill_data, meta = combined
            info = bill_gen.generate_bill(bill_data, args.out_dir)
            res.update({
                "bill_png": info["path"],
                "bill_platform": info["platform"],
                "bill_amount": info["amount"],
                "bill_pay_time": info["pay_time"],
                "bill_base": meta["base"],
                "bill_offset_seconds": meta["offset"],
                "bill_ride_time": info.get("ride_time") or "",
            })
        if args.with_zip:
            suffix = "行程单及支付截图" if args.with_bill else "行程单"
            zip_base = SAFE_RE.sub("_", "%s_%s_%s" % (service, start, suffix))
            zip_path = os.path.join(args.out_dir, zip_base + ".zip")
            keys = ("pdf", "png", "bill_png") if args.with_bill else ("pdf", "png")
            with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
                for key in keys:
                    p = res.get(key)
                    if p and os.path.exists(p):
                        zf.write(p, arcname=os.path.basename(p))
            res["zip"] = zip_path

    if args.result_file:
        with open(args.result_file, "w", encoding="utf-8") as fh:
            json.dump(res, fh, ensure_ascii=False)
    print("RESULT_PDF=" + res["pdf"])
    print("RESULT_PNG=" + res["png"])
    if res["bill_png"]:
        print("RESULT_BILL_PNG=" + res["bill_png"])
        print("RESULT_BILL_PAY_TIME=" + res["bill_pay_time"])
    if res.get("zip"):
        print("RESULT_ZIP=" + res["zip"])


if __name__ == "__main__":
    main()
