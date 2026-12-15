#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Generate an Alipay bill-detail PNG from the bundled blank template.

Integrated from skills/alipay-bill-retype (template + data -> PNG).
  platforms : 高德打车 (金额/支付时间/乘车时间) | 滴滴出行 (金额/支付时间)
  output    : <平台>_<支付日期YYYY-MM-DD>_账单详情.png
"""
import json
import os
import re
import sys

from PIL import Image

import bill_render as br

ROOT = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
ASSETS = os.path.join(ROOT, "assets", "bill")
TEMPLATES_JSON = os.path.join(ASSETS, "templates.json")

PLATFORM_ALIASES = {
    "高德打车": "高德打车", "高德": "高德打车", "gaode": "高德打车",
    "滴滴出行": "滴滴出行", "滴滴": "滴滴出行", "didi": "滴滴出行",
}
TIME_IN = re.compile(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}(:\d{2})?$")


def die(msg):
    raise SystemExit("数据错误: " + msg)


def norm_time(value, label):
    if not isinstance(value, str):
        die("%s 必须是字符串 YYYY-MM-DD HH:MM:SS" % label)
    text = value.strip()
    if not TIME_IN.match(text):
        die("%s=%r 格式不对（要 YYYY-MM-DD HH:MM:SS）" % (label, value))
    if len(text) == 16:
        text += ":00"
    return text


def pick(data, cn, en):
    if cn in data:
        return data[cn]
    if en in data:
        return data[en]
    return None


def generate_bill(data, out_dir, platform=None):
    """Validate data, render the bill template and return the output PNG path."""
    raw_platform = platform or pick(data, "平台", "platform")
    if not raw_platform:
        die("缺少 平台（高德打车 / 滴滴出行）")
    key = str(raw_platform).strip()
    plat = PLATFORM_ALIASES.get(key.lower()) or PLATFORM_ALIASES.get(key)
    if not plat:
        die("不认识的平台 %r（支持 高德打车 / 滴滴出行）" % raw_platform)

    with open(TEMPLATES_JSON, encoding="utf-8") as fh:
        templates = json.load(fh)
    if plat not in templates:
        die("没有平台模板: %s" % plat)
    tpl_info = templates[plat]
    tpl_path = os.path.join(ASSETS, tpl_info["template"])
    if not os.path.exists(tpl_path):
        die("模板文件不存在: %s" % tpl_path)
    slots = tpl_info["fields"]

    amount = pick(data, "金额", "amount")
    pay_time = norm_time(pick(data, "支付时间", "pay_time"), "支付时间")
    ride_raw = pick(data, "乘车时间", "ride_time")
    if amount is None or str(amount).strip() == "":
        die("缺少 金额")
    amount = str(amount).strip()
    if not br.AMOUNT_RE.match(amount):
        die("金额=%r 格式不对（例 23.45 或 -23.45）" % amount)
    # 支出账单统一显示负号：用户填 23.45 自动补成 -23.45
    if not amount.startswith("-"):
        amount = "-" + amount
    if plat == "高德打车":
        if ride_raw is None or str(ride_raw).strip() == "":
            die("高德打车缺少 乘车时间")
        ride_time = norm_time(str(ride_raw), "乘车时间")
    else:
        if ride_raw not in (None, ""):
            die("滴滴出行账单没有 乘车时间 字段，请删掉该字段")
        ride_time = None

    img = Image.open(tpl_path).convert("RGB")
    ref_w, _ = tpl_info["reference_size"]
    scale = img.width / float(ref_w)
    rgba = img.convert("RGBA")

    def scaled_box(box):
        return tuple(int(round(v * scale)) for v in box)

    br.erase_rect(rgba, scaled_box(slots["amount"]), scale)
    br.edit_field(rgba, scaled_box(slots["amount"]), amount, "amount", scale)
    br.erase_rect(rgba, scaled_box(slots["pay_time"]), scale)
    br.edit_field(rgba, scaled_box(slots["pay_time"]),
                  pay_time.replace("-", br.TIME_DASH), "time", scale)
    if ride_time is not None:
        br.erase_rect(rgba, scaled_box(slots["ride_time"]), scale)
        br.edit_field(rgba, scaled_box(slots["ride_time"]),
                      ride_time.replace("-", br.TIME_DASH), "time", scale)

    os.makedirs(out_dir, exist_ok=True)
    out_path = os.path.join(out_dir, "%s_%s_账单详情.png" % (plat, pay_time[:10]))
    rgba.convert("RGB").save(out_path)
    return {
        "path": out_path,
        "platform": plat,
        "amount": amount,
        "pay_time": pay_time,
        "ride_time": ride_time,
    }
