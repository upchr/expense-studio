#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Capture real app screenshots for README (CDP; env CDP_PORT (default 9228))."""
import base64, json, os, sys, time, urllib.request
import websocket

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

BASE = "http://127.0.0.1:%s" % os.environ.get("CDP_PORT", "9228")
SHOTS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "build", "readme_shots")
OUT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "build", "readme_shots_out")
os.makedirs(SHOTS, exist_ok=True)
os.makedirs(OUT, exist_ok=True)

pages = [t for t in json.loads(urllib.request.urlopen(BASE + "/json/list").read()) if t.get("type") == "page"]
ws = websocket.create_connection(pages[0]["webSocketDebuggerUrl"], timeout=60)
n = [0]

def call(m, p=None):
    n[0] += 1
    ws.send(json.dumps({"id": n[0], "method": m, "params": p or {}}))
    while True:
        msg = json.loads(ws.recv())
        if msg.get("id") == n[0]:
            return msg

def ev(e):
    r = call("Runtime.evaluate", {"expression": e, "returnByValue": True})
    if "exceptionDetails" in r.get("result", {}):
        raise RuntimeError(r["result"]["exceptionDetails"])
    return r.get("result", {}).get("result", {}).get("value")

def sanitize():
    """把界面里的本机输出路径换成干净的虚拟路径（仅视觉，不影响已生成结果）。"""
    clean = "文档\\报销零花钱"
    js = ("(function(){"
          "var clean=%s;var dirty=%s;"
          "var inp=document.querySelector('.out-row input');if(inp)inp.value=clean;"
          "var walk=document.createTreeWalker(document.body,NodeFilter.SHOW_TEXT);var node;"
          "while(node=walk.nextNode()){"
          "if(node.nodeValue && node.nodeValue.indexOf(dirty)>=0){"
          "node.nodeValue=node.nodeValue.split(dirty).join(clean);}}"
          "return true;})()" % (json.dumps(clean), json.dumps(OUT)))
    return ev(js)

def shot(name):
    sanitize()
    time.sleep(0.2)
    r = call("Page.captureScreenshot", {"format": "png", "captureBeyondViewport": False})
    path = os.path.join(SHOTS, name)
    with open(path, "wb") as fh:
        fh.write(base64.b64decode(r["result"]["data"]))
    print("saved", path, os.path.getsize(path))

def setv(sel, val, idx=0):
    return ev("(function(){const el=document.querySelectorAll(%s)[%d];if(!el)return false;"
              "const s=Object.getOwnPropertyDescriptor(HTMLInputElement.prototype,'value').set;"
              "s.call(el,%s);el.dispatchEvent(new Event('input',{bubbles:true}));return true;})()"
              % (json.dumps(sel), idx, json.dumps(val)))

def click_txt(t):
    ev("(function(){const b=Array.from(document.querySelectorAll('button')).find(b=>b.innerText.includes(%s));if(b)b.click();})()" % json.dumps(t))

def wait_result(timeout=90):
    t0 = time.time()
    while time.time() - t0 < timeout:
        if ev("!!document.querySelector('.result-box') && !document.querySelector('.primary').disabled"):
            return True
        if ev("!!document.querySelector('.error-box')"):
            return False
        time.sleep(0.3)
    return False

# clean state
ev("localStorage.removeItem('expense-history-v1');localStorage.removeItem('expense-out-dir');"
   "localStorage.removeItem('expense-preview-width');localStorage.setItem('expense-theme','dark');")
call("Page.reload")
time.sleep(2)

# --- 1. 行程单 高德 深色（填示例 + 生成，带预览） ---
setv(".out-row input", OUT)
click_txt("填入示例")
time.sleep(0.3)
ev("document.querySelector('.primary').click()")
print("gaode generated:", wait_result())
time.sleep(2)
shot("app-itinerary-gaode.png")

# --- 2. 浅色主题 ---
ev("document.querySelector('.theme-btn').click()")
time.sleep(0.4)
shot("app-itinerary-light.png")
ev("document.querySelector('.theme-btn').click()")
time.sleep(0.3)

# --- 3. 滴滴 橙色主题（行程单） ---
ev("(document.querySelectorAll('.form-panel .seg button')[1]||{click(){}}).click()")
time.sleep(0.4)
click_txt("填入示例")
time.sleep(0.3)
ev("document.querySelector('.primary').click()")
print("didi generated:", wait_result())
time.sleep(2)
shot("app-itinerary-didi.png")

# --- 4. 支付账单模块（浅色） ---
ev("(document.querySelectorAll('.tpl')[1]||{click(){}}).click()")
time.sleep(0.3)
ev("document.querySelector('.theme-btn').click()")
time.sleep(0.3)
click_txt("填入示例")
time.sleep(0.3)
setv(".out-row input", OUT)
ev("document.querySelector('.primary').click()")
print("bill generated:", wait_result())
time.sleep(2)
shot("app-bill-light.png")

# leave clean
ev("localStorage.removeItem('expense-history-v1');localStorage.removeItem('expense-out-dir');"
   "localStorage.removeItem('expense-preview-width');localStorage.setItem('expense-theme','dark');")
ws.close()
