#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""CDP smoke test for the running desktop app (Windows).

Prerequisites:
  pip install websocket-client
  Build the app first (see README).
  Launch the app with WebView2 remote debugging enabled:
    PowerShell:
      $env:WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS="--remote-debugging-port=9225"
      Start-Process .\release\报销零花钱.exe
Run:
  python -I scripts/smoke_ui.py
Optional env:
  CDP_PORT=9225
  SMOKE_SHOTS=<dir>   save screenshots of key states
"""
import base64
import json
import os
import shutil
import sys
import tempfile
import time
import urllib.request
import zipfile

try:
    import websocket
except ImportError:
    sys.exit("pip install websocket-client")

PORT = os.environ.get("CDP_PORT", "9225")
SHOTS = os.environ.get("SMOKE_SHOTS", "")
BASE = "http://127.0.0.1:%s" % PORT
PASSED = 0


def ok(name, cond, detail=""):
    global PASSED
    if not cond:
        print("[FAIL]", name, detail)
        sys.exit(1)
    PASSED += 1
    print("[PASS]", name)


def get_target():
    try:
        raw = urllib.request.urlopen(BASE + "/json/list", timeout=3).read()
    except Exception as e:
        sys.exit("cannot reach %s (%s)\nLaunch the app with WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS=--remote-debugging-port=%s"
                 % (BASE, e, PORT))
    pages = [t for t in json.loads(raw) if t.get("type") == "page"]
    if not pages:
        sys.exit("no page target on %s" % BASE)
    return pages[0]["webSocketDebuggerUrl"]


class UI:
    def __init__(self, ws_url):
        self.ws = websocket.create_connection(ws_url, timeout=60)
        self.n = 0

    def call(self, method, params=None):
        self.n += 1
        self.ws.send(json.dumps({"id": self.n, "method": method, "params": params or {}}))
        while True:
            msg = json.loads(self.ws.recv())
            if msg.get("id") == self.n:
                return msg

    def ev(self, expr):
        r = self.call("Runtime.evaluate", {"expression": expr, "returnByValue": True})
        if "exceptionDetails" in r.get("result", {}):
            raise RuntimeError("JS error: %s" % r["result"]["exceptionDetails"])
        return r.get("result", {}).get("result", {}).get("value")

    def shot(self, name):
        if not SHOTS:
            return
        os.makedirs(SHOTS, exist_ok=True)
        r = self.call("Page.captureScreenshot", {"format": "png"})
        with open(os.path.join(SHOTS, name), "wb") as fh:
            fh.write(base64.b64decode(r["result"]["data"]))

    def set_input(self, selector, value, idx=0):
        js = ("(function(){const el=document.querySelectorAll(%s)[%d];"
              "if(!el) return false;"
              "const s=Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set;"
              "s.call(el,%s);el.dispatchEvent(new Event('input',{bubbles:true}));return true;})()"
              % (json.dumps(selector), idx, json.dumps(value)))
        return self.ev(js)

    def click(self, selector, idx=0):
        self.ev("(document.querySelectorAll(%s)[%d]||{click(){}}).click()" % (json.dumps(selector), idx))

    def click_text(self, text):
        self.ev("(function(){const b=Array.from(document.querySelectorAll('button')).find(b=>b.innerText.includes(%s));if(b)b.click();})()" % json.dumps(text))

    def text(self, selector):
        return self.ev("(document.querySelector(%s)||{}).innerText||''" % json.dumps(selector))

    def wait_result(self, timeout=90):
        t0 = time.time()
        while time.time() - t0 < timeout:
            if self.ev("!!document.querySelector('.result-box') && !document.querySelector('.primary').disabled"):
                return True
            if self.ev("!!document.querySelector('.error-box')"):
                return False
            time.sleep(0.3)
        return False

    def wait_idle(self, timeout=90):
        t0 = time.time()
        while time.time() - t0 < timeout:
            if not self.ev("document.querySelector('.primary').disabled"):
                return True
            time.sleep(0.25)
        return False


def main():
    out_root = tempfile.mkdtemp(prefix="expense_ui_smoke_")
    ui = UI(get_target())
    try:
        # clean persisted test state and reload
        ui.ev("localStorage.removeItem('expense-history-v1'); localStorage.removeItem('expense-out-dir');"
              "localStorage.removeItem('expense-preview-width'); localStorage.setItem('expense-theme','dark');")
        ui.call("Page.reload")
        time.sleep(2)

        ok("app title", ui.ev("document.title") == "报销零花钱")
        ok("two module cards", ui.ev("document.querySelectorAll('.tpl').length") == 2)
        ok("entry images loaded",
           ui.ev("Array.from(document.querySelectorAll('.tpl .thumb img')).every(i=>i.complete && i.naturalWidth>0)"))
        ok("splitter present", ui.ev("!!document.querySelector('.splitter')"))
        ok("history initially empty", not ui.ev("!!document.querySelector('.hist-badge')"))

        # help modal
        ui.click(".help-btn"); time.sleep(0.4)
        ok("help modal opens", ui.ev("!!document.querySelector('.help-modal')"))
        ok("help text loaded", "报销零花钱" in ui.text(".help-text") and "使用说明" in ui.text(".help-text"))
        ui.shot("01-help.png")
        ui.ev("document.dispatchEvent(new KeyboardEvent('keydown',{key:'Escape'}))"); time.sleep(0.3)
        ok("help closes on Esc", not ui.ev("!!document.querySelector('.help-modal')"))

        # about modal
        ui.click(".github-btn"); time.sleep(0.4)
        about = ui.text(".about-modal")
        ok("about modal opens", ui.ev("!!document.querySelector('.about-modal')"))
        ok("about has repo + version",
           "https://github.com/upchr/expense-studio" in about and "v" in about, about)
        ui.shot("02-about.png")
        ui.click(".about-modal .modal-close"); time.sleep(0.2)

        # theme toggle
        ui.click(".theme-btn"); time.sleep(0.3)
        ok("light theme toggles", ui.ev("document.querySelector('.app').classList.contains('light')"))
        ui.shot("03-light.png")
        ui.click(".theme-btn"); time.sleep(0.3)
        ok("dark theme restores", not ui.ev("document.querySelector('.app').classList.contains('light')"))

        # splitter drag: drag left 60px -> preview wider by ~60
        w0 = ui.ev("document.querySelector('.preview').getBoundingClientRect().width")
        r = json.loads(ui.ev("JSON.stringify(document.querySelector('.splitter').getBoundingClientRect())"))
        sx, sy = r["left"] + r["width"] / 2, 200
        ui.call("Input.dispatchMouseEvent", {"type": "mousePressed", "x": sx, "y": sy, "button": "left", "clickCount": 1})
        ui.call("Input.dispatchMouseEvent", {"type": "mouseMoved", "x": sx - 60, "y": sy, "button": "left"})
        time.sleep(0.15)
        ui.call("Input.dispatchMouseEvent", {"type": "mouseReleased", "x": sx - 60, "y": sy, "button": "left", "clickCount": 1})
        time.sleep(0.3)
        w1 = ui.ev("document.querySelector('.preview').getBoundingClientRect().width")
        ok("splitter resizes preview", abs((w1 - w0) - 60) <= 3, "%s -> %s" % (w0, w1))
        ok("splitter width persisted", ui.ev("!!localStorage.getItem('expense-preview-width')"))

        # gaode: sample + bill + zip -> one zip with 3 entries
        out1 = os.path.join(out_root, "gaode")
        ui.set_input(".out-row input", out1)
        ui.click_text("填入示例"); time.sleep(0.3)
        # precision radios: gaode range sec / trip min defaults + control step switching
        ok("gaode precision defaults",
           ui.ev("document.querySelector('input[name=\"gaode-range-prec\"]:checked').value") == "sec" and
           ui.ev("document.querySelector('input[name=\"gaode-trip-prec\"]:checked').value") == "min")
        ok("gaode range control step=1",
           ui.ev("document.querySelector('.form-panel .grid-2 input').step") == "1")
        ok("gaode trip control step=60",
           ui.ev("document.querySelector('.trip-grid input[type=datetime-local]').step") == "60")
        ok("gaode trip sample minute",
           ui.ev("document.querySelector('.trip-grid input[type=datetime-local]').value") == "2026-12-06T09:00",
           ui.ev("document.querySelector('.trip-grid input[type=datetime-local]').value"))
        ui.click('input[name="gaode-range-prec"][value="min"]'); time.sleep(0.3)
        ok("gaode range min switch",
           ui.ev("document.querySelector('.form-panel .grid-2 input').step") == "60" and
           ui.ev("document.querySelector('.form-panel .grid-2 input').value") == "2026-12-06T09:00",
           ui.ev("document.querySelector('.form-panel .grid-2 input').value"))
        ui.click('input[name="gaode-range-prec"][value="sec"]'); time.sleep(0.3)
        ok("gaode range sec switch",
           ui.ev("document.querySelector('.form-panel .grid-2 input').step") == "1" and
           ui.ev("document.querySelectorAll('.form-panel .grid-2 input')[1].min") == "2026-12-06T09:00:00",
           ui.ev("document.querySelectorAll('.form-panel .grid-2 input')[1].min"))
        ui.click('input[name="gaode-trip-prec"][value="sec"]'); time.sleep(0.3)
        ok("gaode trip sec switch",
           ui.ev("document.querySelector('.trip-grid input[type=datetime-local]').step") == "1" and
           ui.ev("document.querySelector('.trip-grid input[type=datetime-local]').min") == "2026-12-06T09:00:00",
           ui.ev("document.querySelector('.trip-grid input[type=datetime-local]').min"))
        ui.click_text("填入示例"); time.sleep(0.3)
        ui.click(".toggle-input"); time.sleep(0.2)
        ui.click(".zip-check input"); time.sleep(0.2)
        ui.click(".primary")
        ok("gaode + bill + zip generated", ui.wait_result(), ui.text(".error-box"))
        files = sorted(os.listdir(out1))
        ok("gaode zip only file", len(files) == 1 and files[0].endswith(".zip"), str(files))
        with zipfile.ZipFile(os.path.join(out1, files[0])) as z:
            names = sorted(z.namelist())
        ok("gaode zip has 3 entries", len(names) == 3 and any(n.endswith("账单详情.png") for n in names), str(names))
        ok("zip meta shown", "已打包 ZIP" in ui.text(".result-meta"))
        ok("preview tabs shown", ui.ev("document.querySelectorAll('.preview-tabs button').length") == 2)
        ui.shot("04-gaode-result.png")

        # validation: end before start
        ui.set_input(".form-panel .grid-2 input", "2026-12-06T08:00:00", 1)
        time.sleep(0.3)
        ok("range error shown inline", "结束时间不能早于开始时间" in ui.text(".field-error"))
        ui.click(".primary"); time.sleep(0.3)
        ok("range error blocks generation", "结束时间不能早于开始时间" in ui.text(".error-box"))

        # didi: bill requires manual dropoff time, then zip generated
        ui.click(".form-panel .seg button", 1); time.sleep(0.4)
        ok("didi accent", ui.ev("getComputedStyle(document.querySelector('.app')).getPropertyValue('--accent')").strip() == "#ff9b52")
        ok("didi trip precision default min",
           ui.ev("document.querySelector('input[name=\"didi-trip-prec\"]:checked').value") == "min")
        ui.click_text("填入示例"); time.sleep(0.3)
        ok("didi trip control step=60",
           ui.ev("document.querySelector('.trip-grid input[type=datetime-local]').step") == "60")
        ok("didi trip sample minute",
           ui.ev("document.querySelector('.trip-grid input[type=datetime-local]').value") == "2026-12-06T08:15",
           ui.ev("document.querySelector('.trip-grid input[type=datetime-local]').value"))
        ui.click('input[name="didi-trip-prec"][value="sec"]'); time.sleep(0.3)
        ok("didi trip sec switch",
           ui.ev("document.querySelector('.trip-grid input[type=datetime-local]').step") == "1" and
           ui.ev("document.querySelector('.trip-grid input[type=datetime-local]').min") == "2026-12-06T00:00:00",
           ui.ev("document.querySelector('.trip-grid input[type=datetime-local]').min"))
        ui.click_text("填入示例"); time.sleep(0.3)
        out2 = os.path.join(out_root, "didi")
        ui.set_input(".out-row input", out2)
        ui.click(".toggle-input"); time.sleep(0.2)
        ok("didi bill base precision default min",
           ui.ev("document.querySelector('input[name=\"didi-billbase-prec\"]:checked').value") == "min" and
           ui.ev("document.querySelector('.bill-box .field > input[type=datetime-local]').step") == "60")
        ui.click('input[name="didi-billbase-prec"][value="sec"]'); time.sleep(0.25)
        ok("didi bill base sec switch",
           ui.ev("document.querySelector('.bill-box .field > input[type=datetime-local]').step") == "1")
        ui.click('input[name="didi-billbase-prec"][value="min"]'); time.sleep(0.25)
        ui.click(".primary"); time.sleep(0.4)
        ok("didi missing dropoff prompt", "下车时间" in ui.text(".error-box"))
        ui.set_input('.bill-box .field > input[type="datetime-local"]', "2026-12-06T08:50:00")
        time.sleep(0.2)
        ui.click(".primary")
        ok("didi + bill + zip generated", ui.wait_result())
        files = sorted(os.listdir(out2))
        ok("didi zip only file", len(files) == 1 and files[0].endswith(".zip"), str(files))
        with zipfile.ZipFile(os.path.join(out2, files[0])) as z:
            names = sorted(z.namelist())
        ok("didi zip has 3 entries", len(names) == 3, str(names))

        # standalone bill
        ui.click(".tpl", 1); time.sleep(0.4)
        ok("bill mode hides zip checkbox", not ui.ev("!!document.querySelector('.zip-check')"))
        ui.click(".form-panel .seg button", 0); time.sleep(0.3)
        ui.click_text("填入示例"); time.sleep(0.3)
        out3 = os.path.join(out_root, "bill")
        ui.set_input(".out-row input", out3)
        ui.click(".primary")
        ok("standalone bill generated", ui.wait_result(), ui.text(".error-box"))
        files = sorted(os.listdir(out3))
        ok("bill png output", len(files) == 1 and files[0].endswith("账单详情.png"), str(files))
        ok("bill auto minus", "-23.45" in ui.text(".result-meta"), ui.text(".result-meta"))

        # history: entries recorded, apply, delete
        ui.click(".history-btn"); time.sleep(0.35)
        count = ui.ev("document.querySelectorAll('.history-item').length")
        ok("history recorded", count >= 3, str(count))
        ui.shot("05-history.png")
        ui.click(".history-item .hist-main", 1); time.sleep(0.4)
        ok("history apply closes panel", not ui.ev("!!document.querySelector('.history-panel')"))
        ok("history apply loads data", ui.ev("document.querySelector('h1').innerText") == "滴滴行程单",
           ui.ev("document.querySelector('h1').innerText"))
        ui.click(".history-btn"); time.sleep(0.45)
        before = ui.ev("document.querySelectorAll('.history-item').length")
        ui.click(".hist-del", 0); time.sleep(0.25)
        after = ui.ev("document.querySelectorAll('.history-item').length")
        ok("history delete one", after == before - 1, "%s -> %s" % (before, after))
        ui.click(".hist-clear"); time.sleep(0.25)
        ok("history clear all", ui.ev("document.querySelectorAll('.history-item').length") == 0)
        ui.ev("document.body.click()"); time.sleep(0.2)

        # canvas zoom
        ui.click(".tpl", 1); time.sleep(0.3)
        r = json.loads(ui.ev("JSON.stringify(document.querySelector('.canvas').getBoundingClientRect())"))
        cx, cy = r["left"] + r["width"] / 2, r["top"] + r["height"] / 2
        z0 = ui.text(".zoom-val")
        ui.call("Input.dispatchMouseEvent", {"type": "mouseWheel", "x": cx, "y": cy, "deltaX": 0, "deltaY": -120})
        time.sleep(0.3)
        z1 = ui.text(".zoom-val")
        ok("canvas wheel zoom", z0 != z1, "%s -> %s" % (z0, z1))
        ui.ev("document.querySelector('.zoom-val').click()"); time.sleep(0.2)
        ok("canvas zoom reset", ui.text(".zoom-val") == "100%")

        # leave clean state for the user
        ui.ev("localStorage.removeItem('expense-history-v1'); localStorage.removeItem('expense-out-dir');"
              "localStorage.removeItem('expense-preview-width'); localStorage.setItem('expense-theme','dark');")
        print("\nALL PASS (%d checks)" % PASSED)
    finally:
        shutil.rmtree(out_root, ignore_errors=True)
        ui.ws.close()


if __name__ == "__main__":
    main()
