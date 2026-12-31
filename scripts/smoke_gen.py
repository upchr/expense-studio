#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Smoke test for the bundled generator exe (build/gen/itinerary_gen.exe).

Prerequisites:
  python -I scripts/build_gen.py          # builds the generator exe
Run:
  python -I scripts/smoke_gen.py
Optional env:
  GEN_EXE=/path/to/itinerary_gen.exe
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import zipfile

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GEN = os.environ.get("GEN_EXE") or os.path.join(ROOT, "build", "gen", "itinerary_gen.exe")
if not os.path.exists(GEN):
    sys.exit("generator exe not found: %s\nRun: python -I scripts/build_gen.py" % GEN)

ENV = os.environ.copy()
ENV["PYTHONUTF8"] = "1"
PASSED = 0


def ok(name, cond, detail=""):
    global PASSED
    if not cond:
        print("[FAIL]", name, detail)
        sys.exit(1)
    PASSED += 1
    print("[PASS]", name)


def run_case(tmp, name, kind, data, extra=None):
    d = os.path.join(tmp, name)
    os.makedirs(d, exist_ok=True)
    data_path = os.path.join(tmp, name + ".json")
    with open(data_path, "w", encoding="utf-8") as fh:
        json.dump(data, fh, ensure_ascii=False)
    out_dir = os.path.join(d, "输出")
    os.makedirs(out_dir, exist_ok=True)
    result_path = os.path.join(d, "result.json")
    args = [GEN, "--kind", kind, "--data", data_path, "--out-dir", out_dir,
            "--result-file", result_path] + (extra or [])
    r = subprocess.run(args, capture_output=True, env=ENV)
    res = {}
    if os.path.exists(result_path):
        with open(result_path, encoding="utf-8") as fh:
            res = json.load(fh)
    return r, out_dir, res


GAODE = {
    "申请日期": "2026-12-06", "服务商": "示例出行", "行程人手机号": "13800138000",
    "行程起止日期": {"开始": "2026-12-06 09:00:05", "结束": "2026-12-06 21:36:48"},
    "行程": [
        {"车型": "特惠快车", "上车时间": "2026-12-06 09:00:05", "城市": "北京市",
         "起点": "示例大厦A座", "终点": "示例广场B座", "金额": "88.00"},
        {"车型": "经济型", "上车时间": "2026-12-06 21:10:48", "城市": "北京市",
         "起点": "示例广场B座", "终点": "示例大厦A座", "金额": "32.50"},
    ],
    "共计": 2, "合计": "120.50",
}
DIDI = {
    "申请日期": "2026-12-07", "行程人手机号": "13800138000",
    "行程起止日期": {"开始": "2026-12-06", "结束": "2026-12-07"},
    "行程": [
        {"车型": "特惠快车", "上车时间": "2026-12-06 08:15:22", "城市": "北京市",
         "起点": "示例大厦A座", "终点": "示例广场B座", "里程": "12.3", "金额": "32.10"},
    ],
    "共计": 1, "合计": "32.10",
}


def main():
    tmp = tempfile.mkdtemp(prefix="expense_smoke_")
    try:
        # 1. standalone bill: positive amount -> auto negative, PNG only
        r, out, res = run_case(tmp, "bill_gaode", "bill_gaode", {
            "平台": "高德打车", "金额": "23.45",
            "支付时间": "2026-12-06 10:20:30", "乘车时间": "2026-12-06 09:40:12",
        })
        files = os.listdir(out)
        ok("bill_gaode exit", r.returncode == 0, r.stderr.decode("utf-8", "replace"))
        ok("bill_gaode png", files == ["高德打车_2026-12-06_账单详情.png"], str(files))
        ok("bill_gaode auto minus", res.get("bill_amount") == "-23.45", str(res))

        # 2. itinerary without bill: PDF + PNG only; with --zip: single zip
        r, out, res = run_case(tmp, "gaode_plain", "gaode", GAODE)
        files = sorted(os.listdir(out))
        ok("gaode plain", r.returncode == 0 and files == [
            "示例出行_2026-12-06_行程单.pdf", "示例出行_2026-12-06_行程单.png"], str(files))
        r, out, res = run_case(tmp, "gaode_zip", "gaode", GAODE, ["--zip"])
        files = sorted(os.listdir(out))
        ok("gaode zip created", r.returncode == 0 and "示例出行_2026-12-06_行程单.zip" in files, str(files))
        with zipfile.ZipFile(os.path.join(out, "示例出行_2026-12-06_行程单.zip")) as z:
            names = sorted(z.namelist())
        ok("gaode zip entries", names == sorted([
            "示例出行_2026-12-06_行程单.pdf", "示例出行_2026-12-06_行程单.png"]), str(names))

        # 2b. precision: gaode range to seconds, trip times to minutes
        g_mix = json.loads(json.dumps(GAODE))
        g_mix["行程"][0]["上车时间"] = "2026-12-06 09:00"
        g_mix["行程"][1]["上车时间"] = "2026-12-06 21:30"
        r, out, res = run_case(tmp, "gaode_mixed", "gaode", g_mix)
        ok("gaode mixed precision generated", r.returncode == 0, r.stderr.decode("utf-8", "replace"))
        import pymupdf
        gdoc = pymupdf.open(os.path.join(out, "示例出行_2026-12-06_行程单.pdf"))
        gtext = gdoc[0].get_text()
        gdoc.close()
        ok("gaode range keeps seconds", "2026-12-06 09:00:05" in gtext, gtext[:120])
        ok("gaode trip minute precision",
           "2026-12-06 21:30" in gtext and "2026-12-06 21:30:" not in gtext, gtext[-200:])

        # 2c. precision: gaode range and trips both to minutes
        g_min = json.loads(json.dumps(GAODE))
        g_min["行程起止日期"] = {"开始": "2026-12-06 09:01", "结束": "2026-12-06 21:36"}
        g_min["行程"][0]["上车时间"] = "2026-12-06 09:10"
        g_min["行程"][1]["上车时间"] = "2026-12-06 21:30"
        r, out, res = run_case(tmp, "gaode_min", "gaode", g_min)
        ok("gaode all-minute generated", r.returncode == 0, r.stderr.decode("utf-8", "replace"))
        gdoc = pymupdf.open(os.path.join(out, "示例出行_2026-12-06_行程单.pdf"))
        gtext = gdoc[0].get_text()
        gdoc.close()
        ok("gaode range minute precision",
           "2026-12-06 09:01至2026-12-06 21:36" in gtext and "2026-12-06 09:01:00" not in gtext, gtext[:120])

        # 3. gaode + bill + zip: 3 entries, auto amount = -120.50, pay time within +300s
        r, out, res = run_case(tmp, "gaode_bill_zip", "gaode", GAODE, ["--with-bill", "--zip"])
        files = sorted(os.listdir(out))
        ok("gaode bill zip created", r.returncode == 0 and
           "示例出行_2026-12-06_行程单及支付截图.zip" in files, str(files))
        with zipfile.ZipFile(os.path.join(out, "示例出行_2026-12-06_行程单及支付截图.zip")) as z:
            names = sorted(z.namelist())
        ok("gaode bill zip entries", names == sorted([
            "示例出行_2026-12-06_行程单.pdf", "示例出行_2026-12-06_行程单.png",
            "高德打车_2026-12-06_账单详情.png"]), str(names))
        import datetime
        pay = res.get("bill_pay_time", "")
        base = datetime.datetime(2026, 12, 6, 21, 36, 48)
        if pay:
            delta = (datetime.datetime.strptime(pay, "%Y-%m-%d %H:%M:%S") - base).total_seconds()
            ok("gaode bill pay delta 0..300", 0 <= delta <= 300, "%s (%ss)" % (pay, delta))
            ok("gaode bill amount", res.get("bill_amount") == "-120.50", str(res.get("bill_amount")))
        else:
            ok("gaode bill pay delta 0..300", False, "bill_pay_time missing")

        # 4. didi + bill without base time: error, no partial files; with base -> zip
        r, out, res = run_case(tmp, "didi_missing_base", "didi", DIDI, ["--with-bill", "--zip"])
        ok("didi missing base rejected", r.returncode != 0 and os.listdir(out) == [],
           r.stderr.decode("utf-8", "replace"))
        r, out, res = run_case(tmp, "didi_bill_zip", "didi", DIDI, [
            "--with-bill", "--zip", "--bill-base-time", "2026-12-06 08:50:00"])
        files = sorted(os.listdir(out))
        ok("didi bill zip created", r.returncode == 0 and
           "滴滴出行_2026-12-06_行程单及支付截图.zip" in files, str(files))
        with zipfile.ZipFile(os.path.join(out, "滴滴出行_2026-12-06_行程单及支付截图.zip")) as z:
            names = sorted(z.namelist())
        ok("didi bill zip entries", names == sorted([
            "滴滴出行_2026-12-06_行程单.pdf", "滴滴出行_2026-12-06_行程单.png",
            "滴滴出行_2026-12-06_账单详情.png"]), str(names))
        with zipfile.ZipFile(os.path.join(out, "滴滴出行_2026-12-06_行程单及支付截图.zip")) as z:
            pbytes = z.read("滴滴出行_2026-12-06_行程单.pdf")
        pdoc = pymupdf.open(stream=pbytes, filetype="pdf")
        ptext = pdoc[0].get_text()
        pdoc.close()
        ok("didi trip keeps seconds when given", "12-06 08:15:22" in ptext, ptext[-200:])

        # 4b. didi trip time to minutes
        didi_min = json.loads(json.dumps(DIDI))
        didi_min["行程"][0]["上车时间"] = "2026-12-06 08:15"
        r, out, res = run_case(tmp, "didi_min", "didi", didi_min)
        ok("didi all-minute generated", r.returncode == 0, r.stderr.decode("utf-8", "replace"))
        pdoc = pymupdf.open(os.path.join(out, "滴滴出行_2026-12-06_行程单.pdf"))
        ptext = pdoc[0].get_text()
        pdoc.close()
        ok("didi trip minute precision",
           "12-06 08:15" in ptext and "12-06 08:15:" not in ptext, ptext[-200:])

        # 5. range/trip validation
        bad = json.loads(json.dumps(GAODE))
        bad["行程起止日期"] = {"开始": "2026-12-06 12:00:00", "结束": "2026-12-06 10:00:00"}
        r, out, res = run_case(tmp, "bad_range", "gaode", bad)
        ok("end before start rejected", r.returncode != 0 and os.listdir(out) == [] and
           "结束时间不能早于开始时间" in r.stderr.decode("utf-8", "replace"))
        bad = json.loads(json.dumps(GAODE))
        bad["行程"][0]["上车时间"] = "2026-12-06 08:00:00"
        r, out, res = run_case(tmp, "bad_trip", "gaode", bad)
        ok("trip before start rejected", r.returncode != 0 and os.listdir(out) == [] and
           "不能早于行程开始时间" in r.stderr.decode("utf-8", "replace"))

        print("\nALL PASS (%d checks)" % PASSED)
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    main()
