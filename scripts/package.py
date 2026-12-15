"""Assemble the portable zip: 报销零花钱/{报销零花钱.exe, WebView2Loader.dll, 使用说明.txt}."""
import os
import shutil
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
REL = os.path.join(ROOT, "release")
PKG_ROOT = os.path.join(ROOT, "build", "pkg")
PKG_DIR = os.path.join(PKG_ROOT, "报销零花钱")
VERSION = "1.5.0"
ZIP_PATH = os.path.join(REL, f"报销零花钱_便携版_v{VERSION}.zip")

src_exe = os.path.join(REL, "报销零花钱.exe")
src_dll = os.path.join(ROOT, "src-tauri", "target", "x86_64-pc-windows-gnu", "release", "WebView2Loader.dll")
doc = os.path.join(ROOT, "使用说明.txt")

if os.path.isdir(PKG_ROOT):
    shutil.rmtree(PKG_ROOT)
os.makedirs(PKG_DIR, exist_ok=True)
shutil.copy2(src_exe, os.path.join(PKG_DIR, "报销零花钱.exe"))
shutil.copy2(src_dll, os.path.join(PKG_DIR, "WebView2Loader.dll"))
shutil.copy2(doc, os.path.join(PKG_DIR, "使用说明.txt"))

if os.path.exists(ZIP_PATH):
    os.remove(ZIP_PATH)
with zipfile.ZipFile(ZIP_PATH, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
    for name in ("报销零花钱.exe", "WebView2Loader.dll", "使用说明.txt"):
        zf.write(os.path.join(PKG_DIR, name), arcname=f"报销零花钱/{name}")
print("ZIP:", ZIP_PATH, os.path.getsize(ZIP_PATH))
