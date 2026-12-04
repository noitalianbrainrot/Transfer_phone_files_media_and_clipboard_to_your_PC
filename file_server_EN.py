# -*- coding: utf-8 -*-
"""
==========================================================================
 PRIVATE FILE & MEDIA SERVER (LAN)  -  version 2.2
==========================================================================
 A desktop program with a window that starts a local web server with a QR
 code. Scan the code with your phone and get a modern app in the browser:
 browse drives, photo gallery, video and music streaming, upload files from
 the phone to the PC (also "everything from the gallery"), ZIP download,
 shared clipboard and more.

--------------------------------------------------------------------------
 ATTENTION - READ BEFORE THE FIRST START
--------------------------------------------------------------------------
 This .py file requires Python. If you want to turn it into an .exe, you
 need Python + 2 libraries on your computer (only for building).

 When you run it as a .py file, the program CHECKS ITSELF at startup
 whether you have:
   - Python 3.9 or newer,
   - the Tcl/Tk module (tkinter) - the program window,
   - the segno library (QR code),
   - the pyinstaller library (needed ONLY to build the .exe file).
 If something is missing, it shows a warning and offers to install the
 libraries automatically. If you do NOT have Python at all, this file will
 not start - install Python first (step 1 below).

--------------------------------------------------------------------------
 WHAT TO INSTALL (only on the computer where you build the .exe)
--------------------------------------------------------------------------
 1) Python 3.9 or newer  ->  https://www.python.org/downloads/
      - the installer includes Tcl/Tk (the program window), keep defaults,
      - ticking "Add Python to PATH" is NOT required
        (just run commands through "py -m ...").

 2) Two libraries (type in CMD / PowerShell):
        py -m pip install segno pyinstaller
      - segno       = QR code generation (pure Python),
      - pyinstaller = turns .py into .exe.
      (If the finished .exe has no QR code, add to the PyInstaller
       command:  --collect-all segno )

 3) Building the .exe file (in the folder with this .py file):
        py -m PyInstaller --onefile --noconsole --collect-all segno --name FileServer file_server_EN.py
      The finished file is in the "dist" folder (FileServer.exe).

 Everything else is the Python standard library (nothing more to install).

--------------------------------------------------------------------------
 FOR THE RECIPIENT OF THE FINISHED .EXE FILE
--------------------------------------------------------------------------
 - Does NOT need Python, PATH or any libraries - everything is bundled
   into the .exe by PyInstaller. Windows 10/11 is enough.
 - The computer and the phone must be on the same Wi-Fi / LAN network.
 - On the first run Windows Firewall will ask for network access:
   click "Allow" (private network). You can also use the
   "Fix Firewall" button in the Server tab.
 - All questions and answers (Q&A) are in the "Help" tab.

 Creator: IG: @noitalianbrainrot
==========================================================================
"""

import os
import sys
import io
import re
import json
import time
import hmac
import base64
import queue
import shutil
import socket
import secrets
import zipfile
import platform
import threading
import mimetypes
import subprocess
import webbrowser
import html as htmllib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from http.cookies import SimpleCookie
from urllib.parse import urlparse, parse_qs, unquote, quote

# With a --noconsole build stdout/stderr do not exist
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w")

# ==========================================================================
#  REQUIREMENTS CHECK BEFORE START (only when you run it as a .py)
# ==========================================================================
PRE = {
    "title": "Requirements check",
    "old_py": "Detected Python %s.\n\nThis program requires Python 3.9 or newer.\nDownload it from: https://www.python.org/downloads/",
    "no_tk": "The Tcl/Tk module (tkinter) is missing - without it the program window cannot be created.\n\nRun the Python installer again -> Modify -> tick \"tcl/tk and IDLE\".\nDownload Python from: https://www.python.org/downloads/",
    "missing": "These libraries are missing:\n\n%s\n\nInstall them now automatically?\n(an internet connection is required)",
    "m_segno": " - segno (QR code in the program)",
    "m_pyi": " - pyinstaller (needed ONLY to build the .exe file)",
    "ok": "Installed successfully:\n\n%s\n\nThe program will start now.",
    "fail": "Installation failed.\n\nType manually in CMD:\n    py -m pip install segno pyinstaller\n\nError details:\n%s",
}


def _box(text, kind="warn"):
    """Message box (works without tkinter). kind: ask / warn / info."""
    if os.name == "nt":
        try:
            import ctypes
            flags = {"ask": 0x24, "warn": 0x30, "info": 0x40}[kind] | 0x40000
            return ctypes.windll.user32.MessageBoxW(0, text, PRE["title"], flags) == 6
        except Exception:
            pass
    print("\n=== %s ===\n%s\n" % (PRE["title"], text))
    if kind == "ask":
        try:
            return input("[y/n]: ").strip().lower() in ("y", "yes", "t", "tak")
        except Exception:
            return False
    return False


def _pip_install(pkgs):
    try:
        kw = {}
        if os.name == "nt":
            kw["creationflags"] = 0x08000000   # no flashing CMD window
        r = subprocess.run([sys.executable, "-m", "pip", "install", "--disable-pip-version-check"] + list(pkgs),
                           stdin=subprocess.DEVNULL, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=900, **kw)
        return r.returncode == 0, (r.stdout + "\n" + r.stderr)[-600:]
    except Exception as e:
        return False, repr(e)


def preflight():
    if getattr(sys, "frozen", False):      # in the finished .exe everything is already bundled
        return
    import importlib
    import importlib.util
    if sys.version_info < (3, 9):
        _box(PRE["old_py"] % sys.version.split()[0], "warn")
        sys.exit(1)
    if importlib.util.find_spec("tkinter") is None:
        _box(PRE["no_tk"], "warn")
        sys.exit(1)
    missing = []
    if importlib.util.find_spec("segno") is None:
        missing.append(("segno", PRE["m_segno"]))
    if importlib.util.find_spec("PyInstaller") is None:
        missing.append(("pyinstaller", PRE["m_pyi"]))
    if not missing:
        return
    names = "\n".join(m[1] for m in missing)
    if not _box(PRE["missing"] % names, "ask"):
        return
    ok, out = _pip_install([m[0] for m in missing])
    importlib.invalidate_caches()
    if ok:
        _box(PRE["ok"] % names, "info")
    else:
        _box(PRE["fail"] % out, "warn")


preflight()

import tkinter as tk
from tkinter import ttk, filedialog, messagebox

try:
    import segno  # QR code generator
except ImportError:
    segno = None

VERSION = "2.2"
APP_NAME = "Private File & Media Server (LAN)"
CREDIT = "Creator: IG: @noitalianbrainrot"
CONFIG_FILE = os.path.join(os.path.expanduser("~"), ".lan_file_server.json")

ACCENTS = {
    "Blue": "#3b82f6", "Green": "#10b981", "Purple": "#8b5cf6",
    "Orange": "#f97316", "Pink": "#ec4899", "Teal": "#06b6d4",
}
PALETTES = {
    "dark": dict(bg="#0f1626", card="#17223a", card2="#1e2b48", line="#2a3a5c",
                 fg="#e8eefc", dim="#8fa0c0", entry="#0c1322"),
    "light": dict(bg="#f1f5fb", card="#ffffff", card2="#e8eef9", line="#cfd8ea",
                  fg="#16203a", dim="#5f6f8f", entry="#ffffff"),
}

# Correct MIME types (the Windows registry is sometimes faulty)
for _ext, _mt in {
    ".mp4": "video/mp4", ".m4v": "video/mp4", ".webm": "video/webm",
    ".mov": "video/quicktime", ".mkv": "video/x-matroska", ".ogv": "video/ogg",
    ".mp3": "audio/mpeg", ".m4a": "audio/mp4", ".wav": "audio/wav",
    ".ogg": "audio/ogg", ".oga": "audio/ogg", ".opus": "audio/ogg",
    ".flac": "audio/flac", ".aac": "audio/aac",
    ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png",
    ".gif": "image/gif", ".webp": "image/webp", ".bmp": "image/bmp",
    ".svg": "image/svg+xml", ".avif": "image/avif",
    ".pdf": "application/pdf",
}.items():
    mimetypes.add_type(_mt, _ext)

IMG_EXT = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".bmp", ".svg", ".avif"}
VID_EXT = {".mp4", ".m4v", ".webm", ".mov", ".mkv", ".ogv"}
AUD_EXT = {".mp3", ".m4a", ".wav", ".ogg", ".oga", ".opus", ".flac", ".aac"}
TXT_EXT = {".txt", ".md", ".log", ".json", ".csv", ".xml", ".ini", ".cfg", ".conf",
           ".yml", ".yaml", ".py", ".js", ".html", ".htm", ".xhtml", ".css", ".bat",
           ".cmd", ".c", ".h", ".cpp", ".java", ".srt", ".sh", ".sql", ".php"}
ARC_EXT = {".zip", ".rar", ".7z", ".tar", ".gz"}
PROTECTED_WIN = {"windows", "program files", "program files (x86)", "programdata",
                 "users", "$recycle.bin", "system volume information", "recovery"}


def kind_of(name):
    ext = os.path.splitext(name)[1].lower()
    if ext in IMG_EXT:
        return "image"
    if ext in VID_EXT:
        return "video"
    if ext in AUD_EXT:
        return "audio"
    if ext in TXT_EXT:
        return "text"
    if ext == ".pdf":
        return "pdf"
    if ext in ARC_EXT:
        return "archive"
    return "other"


# ==========================================================================
#  HTML PAGES (served to the phone)
# ==========================================================================

LOGIN_HTML = r"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Login</title>
<style>
:root{--acc:__ACCENT__}
body{margin:0;min-height:100vh;display:flex;align-items:center;justify-content:center;
background:radial-gradient(circle at 20% 0%,#1e2f55,#0b1220 60%);color:#e8eefc;
font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif}
.box{background:#152033;padding:30px 26px;border-radius:22px;width:min(90vw,350px);text-align:center;
box-shadow:0 20px 50px rgba(0,0,0,.5);border:1px solid #2a3a58}
.logo{font-size:48px;margin-bottom:6px}
h1{font-size:20px;margin:0 0 6px}p{color:#8fa0c0;font-size:14px;margin:0 0 20px}
input{width:100%;box-sizing:border-box;padding:14px;font-size:26px;text-align:center;letter-spacing:8px;
border-radius:14px;border:1px solid #2a3a58;background:#0b1220;color:#fff}
button{margin-top:14px;width:100%;padding:15px;font-size:16px;border:0;border-radius:14px;
background:var(--acc);color:#fff;font-weight:700}
.err{color:#f87171;margin-top:12px;font-size:14px;min-height:18px}
</style></head><body><form class="box" method="get" action="/login">
<div class="logo">🔒</div><h1>Private file server</h1>
<p>Enter the PIN shown in the program window on your computer</p>
<input name="pin" inputmode="numeric" autocomplete="off" maxlength="8" placeholder="••••••" autofocus>
<button type="submit">Log in</button>
<div class="err">__MSG__</div></form></body></html>"""

WAIT_HTML = r"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Waiting</title>
<style>
:root{--acc:__ACCENT__}
body{margin:0;min-height:100vh;display:flex;align-items:center;justify-content:center;
background:radial-gradient(circle at 20% 0%,#1e2f55,#0b1220 60%);color:#e8eefc;
font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif;text-align:center}
.box{background:#152033;padding:34px 26px;border-radius:22px;width:min(90vw,350px);border:1px solid #2a3a58}
.sp{width:54px;height:54px;border-radius:50%;border:5px solid #2a3a58;border-top-color:var(--acc);
margin:0 auto 18px;animation:r 1s linear infinite}
@keyframes r{to{transform:rotate(360deg)}}
h1{font-size:19px;margin:0 0 8px}p{color:#8fa0c0;font-size:14px;margin:0}
</style></head><body><div class="box"><div class="sp"></div>
<h1>Waiting for approval</h1>
<p>Approve this device in the program window on your computer.</p></div>
<script>
async function chk(){
  try{const r=await fetch("/api/state");const d=await r.json();
    if(d.state==="ok"){location.href="/";return}
    if(d.state==="denied"||d.state==="none"){location.href="/login?denied=1";return}
  }catch(e){}
  setTimeout(chk,1500);
}
chk();
</script></body></html>"""

MAIN_HTML = r"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="theme-color" content="__ACCENT__">
<title>File server</title>
<style>
:root{--acc:__ACCENT__;--bg:#0b1220;--card:#152033;--card2:#1c2a42;--line:#2a3a58;--txt:#e8eefc;--dim:#8fa0c0;--red:#ef4444;--ok:#22c55e}
:root[data-t="light"]{--bg:#f2f5fb;--card:#ffffff;--card2:#e9eff9;--line:#d3dcee;--txt:#15203a;--dim:#5e6f8f}
*{box-sizing:border-box;-webkit-tap-highlight-color:transparent}
[hidden]{display:none!important}
html,body{margin:0}
body{background:var(--bg);color:var(--txt);font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif;
padding-bottom:calc(76px + env(safe-area-inset-bottom))}
header{background:linear-gradient(135deg,var(--acc),#1e293b);color:#fff;padding:12px 14px;
padding-top:calc(12px + env(safe-area-inset-top));display:flex;align-items:center;gap:12px;
position:sticky;top:0;z-index:10}
header .logo{font-size:30px}.ht{flex:1;min-width:0;display:flex;flex-direction:column}
.ht b{font-size:17px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}.ht small{opacity:.8;font-size:12px}
header .ib{background:rgba(255,255,255,.18);border:0;color:#fff}
.crumbs{display:flex;flex-wrap:wrap;gap:2px;align-items:center;padding:10px 12px 4px;font-size:14px}
.crumbs a{color:var(--acc);padding:4px 6px;border-radius:8px;cursor:pointer;font-weight:600}
.sep{color:var(--dim)}.zipb{margin-left:auto;padding:6px 10px;font-size:13px}
.chips{display:flex;gap:8px;overflow-x:auto;padding:6px 12px}
.chip{flex:none;border:1px solid var(--line);background:var(--card);color:var(--txt);border-radius:20px;padding:8px 14px;font-size:14px}
.tools{display:flex;flex-wrap:wrap;gap:8px;padding:6px 12px}
.tools input{flex:1 1 100%}
input[type=search],input[type=text],textarea,select{background:var(--card);color:var(--txt);
border:1px solid var(--line);border-radius:12px;padding:11px 12px;font-size:15px;font-family:inherit}
select{flex:1;min-width:0}
.ib{background:var(--card);color:var(--txt);border:1px solid var(--line);border-radius:12px;padding:10px 14px;font-size:16px}
.btn{background:var(--acc);color:#fff;border:0;border-radius:12px;padding:12px 16px;font-size:15px;font-weight:600}
.btn.gray{background:var(--card2);color:var(--txt)}.btn.red{background:var(--red)}
.btn:disabled{opacity:.4}.mini{background:var(--card2);color:var(--txt);border:0;border-radius:8px;padding:5px 10px;margin-top:6px}
.cnt{padding:2px 14px 6px;font-size:12px;color:var(--dim)}
main{padding:0 10px 20px}
.item{-webkit-touch-callout:none;user-select:none;position:relative;cursor:pointer}
.list .item{display:flex;align-items:center;gap:12px;padding:10px;border-radius:14px}
.list .item:active{background:var(--card2)}
.item.sel{background:var(--card2);outline:2px solid var(--acc)}
.ico{font-size:26px;width:40px;text-align:center;flex:none}
.list .thumb{width:44px;height:44px;object-fit:cover;border-radius:10px;flex:none;background:var(--card2)}
.info{flex:1;min-width:0}.nm{font-size:15px;word-break:break-word}.mt{font-size:12px;color:var(--dim);margin-top:2px}
.dl{color:var(--dim);text-decoration:none;font-size:20px;padding:6px 8px}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(105px,1fr));gap:8px}
.grid .item{background:var(--card);border-radius:14px;overflow:hidden;aspect-ratio:1;display:flex;
flex-direction:column;align-items:center;justify-content:center;text-align:center}
.grid .ico{font-size:40px;width:auto}
.grid .thumb{position:absolute;inset:0;width:100%;height:100%;object-fit:cover}
.grid .info{position:absolute;left:0;right:0;bottom:0;background:rgba(0,0,0,.62);color:#fff;padding:4px 6px}
.grid .nm{font-size:11px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis;word-break:normal}
.grid .mt,.grid .dl{display:none}
.chk{display:none;width:24px;height:24px;border-radius:50%;border:2px solid var(--dim);align-items:center;
justify-content:center;font-size:14px;flex:none;color:#fff;background:rgba(0,0,0,.25)}
body.selmode .chk{display:flex}.item.sel .chk{background:var(--acc);border-color:var(--acc)}
.grid .chk{position:absolute;top:6px;left:6px;z-index:2}
.empty{color:var(--dim);text-align:center;padding:50px 0}
.card{background:var(--card);border:1px solid var(--line);border-radius:18px;padding:16px;margin:12px}
.card h2{margin:0 0 8px;font-size:18px}.card p{margin:0 0 12px;color:var(--dim);font-size:14px}
.big{display:block;text-align:center;border:2px dashed var(--acc);border-radius:16px;padding:32px 10px;
font-size:17px;color:var(--acc);font-weight:700;cursor:pointer}
.chk2{display:flex;gap:8px;align-items:center;margin-top:12px;font-size:14px}
.urow{background:var(--card2);border-radius:12px;padding:10px;margin-top:8px;font-size:13px}
.urow .un{font-weight:600;word-break:break-all}.urow .us{color:var(--dim);margin-top:2px}
.urow.ok .us{color:var(--ok)}.urow.bad .us{color:var(--red)}
.ub{height:6px;background:var(--bg);border-radius:6px;overflow:hidden;margin-top:6px}
.ub i{display:block;height:100%;width:0;background:var(--acc)}
textarea{width:100%;resize:vertical}.row{display:flex;gap:8px;flex-wrap:wrap;margin-top:10px}
.kv{display:flex;justify-content:space-between;gap:10px;padding:8px 0;border-bottom:1px solid var(--line);font-size:14px}
.kv .k{color:var(--dim)}.kv .v{text-align:right;word-break:break-all}.drv{margin:10px 0;font-size:14px}
nav{position:fixed;left:0;right:0;bottom:0;display:flex;background:var(--card);border-top:1px solid var(--line);
padding-bottom:env(safe-area-inset-bottom);z-index:15}
nav button{flex:1;background:none;border:0;color:var(--dim);padding:9px 0 8px;font-size:11px;display:flex;
flex-direction:column;align-items:center;gap:2px}
nav button b{font-size:21px;font-weight:400}nav button.on{color:var(--acc);font-weight:700}
#selbar{position:fixed;left:8px;right:8px;bottom:calc(66px + env(safe-area-inset-bottom));background:var(--card);
border:1px solid var(--acc);border-radius:16px;padding:8px;display:flex;gap:6px;align-items:center;
flex-wrap:wrap;z-index:16;box-shadow:0 8px 24px rgba(0,0,0,.4)}
#selbar .btn{padding:9px 12px;font-size:14px}#selcnt{flex:1;font-size:14px;font-weight:600;padding-left:6px}
#viewer{position:fixed;inset:0;background:#000;z-index:30;display:flex;flex-direction:column}
#vtop{display:flex;align-items:center;gap:8px;padding:10px;padding-top:calc(10px + env(safe-area-inset-top));
background:#111;color:#fff}
#vtitle{flex:1;font-size:14px;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
#vtop a,#vtop button{color:#fff;background:#262626;border:0;border-radius:10px;padding:9px 13px;font-size:16px;text-decoration:none}
#vbody{flex:1;display:flex;align-items:center;justify-content:center;min-height:0;overflow:auto}
#vbody img,#vbody video{max-width:100%;max-height:100%;touch-action:pinch-zoom}
#vbody .aud{width:92%;text-align:center;color:#fff}#vbody .aud div{font-size:90px;margin-bottom:14px}
#vbody audio{width:100%}
#vbody .txt{align-self:stretch;width:100%;margin:0;padding:14px;color:#ddd;font:13px/1.5 ui-monospace,Consolas,monospace;
white-space:pre-wrap;word-break:break-word;overflow:auto;text-align:left}
.vnav{position:absolute;top:50%;transform:translateY(-50%);z-index:2;background:rgba(0,0,0,.45);color:#fff;
border:0;width:40px;height:64px;font-size:26px}
#vprev{left:0;border-radius:0 14px 14px 0}#vnext{right:0;border-radius:14px 0 0 14px}
#toast{position:fixed;left:50%;bottom:calc(90px + env(safe-area-inset-bottom));transform:translateX(-50%);
background:#334155;color:#fff;padding:10px 16px;border-radius:20px;font-size:14px;opacity:0;pointer-events:none;
transition:.3s;z-index:60;max-width:90vw;text-align:center}
#toast.show{opacity:1}
</style></head><body>
<header><div class="logo">📁</div>
<div class="ht"><b id="host">__HOST__</b><small>Private file server</small></div>
<button id="tbtn" class="ib">🌓</button></header>

<section class="tab" id="tab-files">
  <div class="crumbs" id="crumbs"></div>
  <div class="chips" id="places" hidden></div>
  <div class="tools">
    <input type="search" id="q" placeholder="Filter… (Enter = search subfolders)" autocomplete="off" enterkeyhint="search">
    <select id="sort">
      <option value="name">Name A → Z</option><option value="namer">Name Z → A</option>
      <option value="new">Newest</option><option value="old">Oldest</option>
      <option value="big">Largest</option><option value="small">Smallest</option>
    </select>
    <button class="ib" id="vbtn">▦</button>
    <button class="ib" id="selbtn">☑</button>
    <button class="ib" id="mkbtn" hidden>📁＋</button>
  </div>
  <div class="cnt" id="cnt"></div>
  <main id="list" class="list"></main>
</section>

<section class="tab" id="tab-up" hidden>
  <div class="card"><h2>⬆ Send to computer</h2>
    <p id="updesc"></p>
    <label class="big" id="drop">📷 Upload everything from gallery
      <br><small style="font-weight:400;color:var(--dim)">in the picker window select all photos and videos</small>
      <input type="file" id="fgal" accept="image/*,video/*" multiple hidden></label>
    <label class="big" id="drop2" style="margin-top:10px;border-style:solid;font-size:15px;padding:18px 10px">📄 Choose other files
      <input type="file" id="fi" multiple hidden></label>
    <label class="chk2" id="skipRow"><input type="checkbox" id="skipdup" checked>
      Skip files I have already uploaded</label>
    <label class="chk2" id="hereRow" hidden><input type="checkbox" id="here">
      Save in the folder I am currently browsing</label>
    <div class="cnt" id="usum" style="padding:10px 0 0"></div>
    <div id="uq"></div>
  </div>
</section>

<section class="tab" id="tab-clip" hidden>
  <div class="card"><h2>📋 Shared clipboard</h2>
    <p>Type or paste text/a link and send it to the computer. Text sent from the computer will appear here by itself.</p>
    <textarea id="ct" rows="9" placeholder="Type text here…"></textarea>
    <div class="row"><button class="btn" id="csend">⬆ Send to computer</button>
    <button class="btn gray" id="ccopy">Copy</button><button class="btn gray" id="cclear">Clear</button></div>
  </div>
</section>

<section class="tab" id="tab-info" hidden>
  <div class="card"><h2>ℹ️ Information</h2><div id="inf"></div></div>
  <div class="card"><h2>💽 Disk space</h2><div id="dsk"></div></div>
  <div class="card"><button class="btn red" id="lo" style="width:100%">Log out this device</button></div>
  <p style="text-align:center;color:var(--dim);font-size:13px;margin:6px 0 16px">Creator: IG: @noitalianbrainrot</p>
</section>

<div id="selbar" hidden>
  <div id="selcnt">0</div>
  <button class="btn gray" id="sall">All</button>
  <button class="btn" id="szip">⬇ ZIP</button>
  <button class="btn gray" id="sren" hidden>✏️</button>
  <button class="btn red" id="sdel" hidden>🗑</button>
  <button class="btn gray" id="sx">✕</button>
</div>

<nav>
  <button data-t="files" class="on"><b>📁</b>Files</button>
  <button data-t="up"><b>⬆️</b>Upload</button>
  <button data-t="clip"><b>📋</b>Clipboard</button>
  <button data-t="info"><b>ℹ️</b>Info</button>
</nav>

<div id="viewer" hidden>
  <div id="vtop"><div id="vtitle"></div><button id="vspd" hidden>1×</button>
  <a id="vdl" download>⬇</a><button id="vclose">✕</button></div>
  <div id="vbody"></div>
  <button class="vnav" id="vprev">‹</button><button class="vnav" id="vnext">›</button>
</div>
<div id="toast"></div>

<script>
const CAN_UP=__CANUP__,CAN_MAN=__CANMAN__;
const $=s=>document.querySelector(s),$$=s=>Array.from(document.querySelectorAll(s));
const LS={get(k,d){try{const v=localStorage.getItem(k);return v===null?d:v}catch(e){return d}},
  set(k,v){try{localStorage.setItem(k,v)}catch(e){}}};
function el(t,c,x){const e=document.createElement(t);if(c)e.className=c;if(x!==undefined)e.textContent=x;return e}
const ICON={dir:"📁",image:"🖼️",video:"🎬",audio:"🎵",text:"📝",pdf:"📕",archive:"🗜️",other:"📄"};
const VIEWABLE=["image","video","audio","text"];
function fmt(n){if(n<1024)return Math.round(n)+" B";const u=["KB","MB","GB","TB"];let i=-1;do{n/=1024;i++}while(n>=1024&&i<3);return n.toFixed(n<10?1:0)+" "+u[i]}
function tfmt(s){s=Math.floor(s);if(s>=3600)return Math.floor(s/3600)+" h "+Math.floor((s%3600)/60)+" min";return Math.floor(s/60)+":"+String(s%60).padStart(2,"0")}
function toast(m){const t=$("#toast");t.textContent=m;t.className="show";clearTimeout(toast.t);toast.t=setTimeout(()=>t.className="",3200)}
async function api(url,opt){
  const r=await fetch(url,opt);
  if(r.status===401){location.href="/login";throw new Error("Logged out")}
  let d={};try{d=await r.json()}catch(e){}
  if(!r.ok)throw new Error(d.error||("HTTP error "+r.status));
  return d;
}
function op(o){return api("/api/op",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(o)})}

/* ---------- theme ---------- */
function applyTheme(){let t=LS.get("theme","auto");
  if(t==="auto")t=matchMedia("(prefers-color-scheme: light)").matches?"light":"dark";
  document.documentElement.dataset.t=t}
$("#tbtn").onclick=()=>{LS.set("theme",document.documentElement.dataset.t==="dark"?"light":"dark");applyTheme()};
applyTheme();

/* ---------- tabs ---------- */
let curTab="files";
function tab(n){curTab=n;
  $$("section.tab").forEach(s=>s.hidden=s.id!=="tab-"+n);
  $$("nav button").forEach(b=>b.classList.toggle("on",b.dataset.t===n));
  if(n==="info")loadInfo();if(n==="clip")clipLoad(true);
  if(n==="up")updUp();scrollTo(0,0)}
$$("nav button").forEach(b=>b.onclick=()=>tab(b.dataset.t));

/* ---------- files ---------- */
let cur="",entries=[],shown=[],vlist=[],vi=-1,sr=false,selMode=false,rate=1,curMedia=null;
let view=LS.get("view","list"),sortv=LS.get("sort","name");
const sel=new Set();
function rel(n){return cur?cur+"/"+n:n}
function furl(n,dl){return "/file/"+rel(n).split("/").map(encodeURIComponent).join("/")+(dl?"?dl=1":"")}
function dlFile(n){const a=document.createElement("a");a.href=furl(n,true);a.download=n.split("/").pop();
  document.body.append(a);a.click();a.remove()}
function go(p){const h="#"+encodeURIComponent(p);
  if(location.hash===h||(h==="#"&&!location.hash))load(p);else location.hash=h}
addEventListener("hashchange",()=>{if(curTab!=="files")tab("files");load(decodeURIComponent(location.hash.slice(1)))});

const io=new IntersectionObserver(es=>es.forEach(en=>{
  if(en.isIntersecting){io.unobserve(en.target);en.target.src=en.target.dataset.src}}),{rootMargin:"250px"});

async function load(p){
  try{const d=await api("/api/list?p="+encodeURIComponent(p));
    cur=d.path;entries=d.entries;sr=false;sel.clear();$("#q").value="";
    crumbs();draw();updSel();scrollTo(0,0);
  }catch(e){toast(e.message)}
}
function reloadCur(){if(sr)search();else load(cur)}
async function search(){
  const q=$("#q").value.trim();if(!q)return;toast("Searching…");
  try{const d=await api("/api/search?p="+encodeURIComponent(cur)+"&q="+encodeURIComponent(q));
    entries=d.entries;sr=true;sel.clear();draw();updSel();
    toast(d.truncated?"Showing first "+d.entries.length+" results":"Found: "+d.entries.length);
  }catch(e){toast(e.message)}
}
function crumbs(){
  const c=$("#crumbs");c.textContent="";
  const h=el("a","","🏠 Start");h.onclick=()=>go("");c.append(h);
  let acc="";
  cur.split("/").filter(Boolean).forEach(part=>{
    acc=acc?acc+"/"+part:part;const p=acc;c.append(el("span","sep","›"));
    const a=el("a","",part);a.onclick=()=>go(p);c.append(a)});
  if(cur!==""){const z=el("button","btn gray zipb","⬇ ZIP folder");
    z.onclick=()=>{location.href="/zip?p="+encodeURIComponent(cur)};c.append(z)}
}
function sorted(list){
  const m=sortv,a=list.slice();
  a.sort((x,y)=>{
    if(x.dir!==y.dir)return x.dir?-1:1;let r=0;
    if(m==="name"||m==="namer")r=x.name.localeCompare(y.name,"en",{numeric:true,sensitivity:"base"});
    else if(m==="new"||m==="old")r=x.mtime-y.mtime;else r=x.size-y.size;
    if(m==="namer"||m==="new"||m==="big")r=-r;return r});
  return a;
}
function draw(){
  const box=$("#list");box.textContent="";box.className=view;
  const f=$("#q").value.toLowerCase();
  const items=sorted(entries.filter(e=>(e.label||e.name).toLowerCase().includes(f)));
  shown=items;vlist=items.filter(e=>VIEWABLE.includes(e.kind));
  $("#cnt").textContent=(sr?"Search results: ":"")+items.length+" items";
  $("#places").hidden=!(cur===""&&!sr&&$("#places").children.length>0);
  if(cur!==""&&!sr){
    const up=el("div","item");up.append(el("div","ico","⬆️"));
    const inf=el("div","info");inf.append(el("div","nm","..  (up one folder)"));up.append(inf);
    up.onclick=()=>{const a=cur.split("/");a.pop();go(a.join("/"))};box.append(up)}
  if(!items.length){box.append(el("div","empty","No files"));return}
  items.forEach(e=>box.append(mkItem(e)));
}
function mkItem(e){
  const it=el("div","item"+(sel.has(e.name)?" sel":""));
  it.append(el("div","chk","✓"));
  const ic=el("div","ico",ICON[e.kind]||ICON.other);it.append(ic);
  if(e.kind==="image"||(view==="grid"&&e.kind==="video")){
    const isv=e.kind==="video",m=el(isv?"video":"img","thumb");
    if(isv){m.muted=true;m.preload="metadata";m.setAttribute("playsinline","")}
    m.dataset.src=furl(e.name)+(isv?"#t=0.6":"");
    if(view==="list")ic.style.display="none";
    m.onerror=()=>{m.remove();ic.style.display=""};
    it.append(m);io.observe(m)}
  const inf=el("div","info");inf.append(el("div","nm",e.label||e.name));
  if(!e.dir){const dt=e.mtime?new Date(e.mtime*1000).toLocaleDateString("en-US"):"";
    inf.append(el("div","mt",fmt(e.size)+(dt?"  •  "+dt:"")))}
  it.append(inf);
  if(!e.dir&&view==="list"){const a=el("a","dl","⬇");a.href=furl(e.name,true);
    a.setAttribute("download",e.name.split("/").pop());a.onclick=ev=>ev.stopPropagation();it.append(a)}
  let lp=null,fired=false;
  it.addEventListener("touchstart",()=>{fired=false;lp=setTimeout(()=>{fired=true;enterSel();toggle(e,it);
    if(navigator.vibrate)navigator.vibrate(30)},500)},{passive:true});
  ["touchend","touchmove","touchcancel"].forEach(t=>it.addEventListener(t,()=>clearTimeout(lp),{passive:true}));
  it.oncontextmenu=ev=>ev.preventDefault();
  it.onclick=()=>{if(fired){fired=false;return}openItem(e,it)};
  return it;
}
function openItem(e,it){
  if(selMode){toggle(e,it);return}
  if(e.dir){go(rel(e.name));return}
  if(VIEWABLE.includes(e.kind)){openViewer(vlist.indexOf(e));return}
  if(e.kind==="pdf"){window.open(furl(e.name),"_blank");return}
  dlFile(e.name);
}
function toggle(e,it){if(sel.has(e.name))sel.delete(e.name);else sel.add(e.name);
  it.classList.toggle("sel",sel.has(e.name));updSel()}
function enterSel(){selMode=true;document.body.classList.add("selmode");updSel()}
function exitSel(){selMode=false;sel.clear();document.body.classList.remove("selmode");updSel();draw()}
function updSel(){const n=sel.size;$("#selbar").hidden=!selMode;$("#selcnt").textContent="Selected: "+n;
  $("#sren").hidden=!(CAN_MAN&&n===1);$("#sdel").hidden=!(CAN_MAN&&n>0);$("#szip").disabled=n===0}
$("#selbtn").onclick=()=>selMode?exitSel():enterSel();
$("#sx").onclick=exitSel;
$("#sall").onclick=()=>{shown.forEach(e=>sel.add(e.name));draw();updSel()};
$("#szip").onclick=()=>{location.href="/zip?p="+encodeURIComponent(cur)+[...sel].map(n=>"&n="+encodeURIComponent(n)).join("")};
$("#sdel").onclick=async()=>{
  if(!confirm("Delete the selected items ("+sel.size+")? This cannot be undone."))return;
  try{const d=await op({op:"delete",p:cur,names:[...sel]});
    toast("Deleted: "+d.done+(d.failed?"  (errors: "+d.failed+")":""));exitSel();reloadCur()}
  catch(e){toast(e.message)}};
$("#sren").onclick=async()=>{
  const n=[...sel][0],nn=prompt("New name:",n.split("/").pop());if(!nn)return;
  try{await op({op:"rename",p:cur,name:n,new:nn});toast("Renamed");exitSel();reloadCur()}
  catch(e){toast(e.message)}};
if(CAN_MAN){$("#mkbtn").hidden=false;$("#mkbtn").onclick=async()=>{
  if(cur===""){toast("First enter a folder");return}
  const n=prompt("New folder name:");if(!n)return;
  try{await op({op:"mkdir",p:cur,name:n});toast("Folder created");load(cur)}catch(e){toast(e.message)}}}

$("#sort").value=sortv;$("#sort").onchange=()=>{sortv=$("#sort").value;LS.set("sort",sortv);draw()};
function setViewBtn(){$("#vbtn").textContent=view==="list"?"▦":"☰"}
setViewBtn();
$("#vbtn").onclick=()=>{view=view==="list"?"grid":"list";LS.set("view",view);setViewBtn();draw()};
$("#q").addEventListener("input",()=>{if(sr&&$("#q").value==="")load(cur);else draw()});
$("#q").addEventListener("keydown",ev=>{if(ev.key==="Enter"){ev.preventDefault();$("#q").blur();search()}});

async function places(){try{const d=await api("/api/places");const b=$("#places");b.textContent="";
  d.places.forEach(p=>{const c=el("button","chip",p.label);c.onclick=()=>go(p.path);b.append(c)});
  if(cur===""&&!sr)$("#places").hidden=!d.places.length}catch(e){}}

/* ---------- media viewer ---------- */
function clearV(){if(curMedia){try{curMedia.pause();curMedia.removeAttribute("src");curMedia.load()}catch(e){}curMedia=null}
  $("#vbody").textContent=""}
function openViewer(i){if(i<0)return;vi=i;showV()}
function showV(){
  clearV();const e=vlist[vi],u=furl(e.name);let m;
  $("#vtitle").textContent=(vi+1)+"/"+vlist.length+"  "+e.name;$("#vdl").href=furl(e.name,true);
  $("#vspd").hidden=!(e.kind==="video"||e.kind==="audio");$("#vspd").textContent=rate+"×";
  if(e.kind==="image"){m=el("img");m.src=u}
  else if(e.kind==="video"||e.kind==="audio"){
    const isa=e.kind==="audio";
    const mm=el(e.kind);mm.controls=true;mm.autoplay=true;mm.setAttribute("playsinline","");
    const key="pos:"+rel(e.name);
    mm.addEventListener("loadedmetadata",()=>{
      const p=parseFloat(LS.get(key,"0"));
      if(p>5&&mm.duration&&p<mm.duration-10){mm.currentTime=p;toast("Resumed from "+tfmt(p))}
      mm.playbackRate=rate});
    let lt=0;
    mm.addEventListener("timeupdate",()=>{const n=Date.now();if(n-lt>3000){lt=n;LS.set(key,String(mm.currentTime))}});
    mm.addEventListener("ended",()=>{LS.set(key,"0");if(isa)nextOf("audio")});
    mm.src=u;curMedia=mm;
    if(isa){m=el("div","aud");m.append(el("div","","🎵"),mm)}else m=mm;
  }else{
    m=el("pre","txt","Loading…");
    fetch(u,{headers:{Range:"bytes=0-1048575"}}).then(r=>r.text()).then(t=>{m.textContent=t})
      .catch(()=>{m.textContent="Cannot load file"});
  }
  $("#vbody").append(m);$("#viewer").hidden=false;
}
function closeV(){clearV();$("#viewer").hidden=true}
function stepV(d){if(!vlist.length)return;vi=(vi+d+vlist.length)%vlist.length;showV()}
function nextOf(k){const n=vlist.length;for(let i=1;i<n;i++){const j=(vi+i)%n;if(vlist[j].kind===k){vi=j;showV();return}}}
$("#vclose").onclick=closeV;$("#vprev").onclick=()=>stepV(-1);$("#vnext").onclick=()=>stepV(1);
$("#vspd").onclick=()=>{const r=[1,1.25,1.5,2,0.75];rate=r[(r.indexOf(rate)+1)%r.length];
  $("#vspd").textContent=rate+"×";if(curMedia)curMedia.playbackRate=rate};
document.addEventListener("keydown",ev=>{if($("#viewer").hidden)return;
  if(ev.key==="Escape")closeV();if(ev.key==="ArrowLeft")stepV(-1);if(ev.key==="ArrowRight")stepV(1)});
let tx=null;
$("#vbody").addEventListener("touchstart",ev=>{tx=ev.touches.length===1?ev.touches[0].clientX:null},{passive:true});
$("#vbody").addEventListener("touchend",ev=>{
  if(tx===null)return;const dx=ev.changedTouches[0].clientX-tx;tx=null;
  if(Math.abs(dx)>80&&!(ev.target.tagName==="VIDEO"||ev.target.tagName==="AUDIO"))stepV(dx<0?1:-1)});

/* ---------- upload to computer ---------- */
const uq=[];let uBusy=false,tStart=0,baseBytes=0,sinceSave=0;
let sent=new Set();
try{sent=new Set(JSON.parse(LS.get("sent","[]")))}catch(e){}
function saveSent(){LS.set("sent",JSON.stringify([...sent].slice(-20000)))}
function fkey(f){return f.name+"|"+f.size+"|"+f.lastModified}
function updUp(){
  $("#updesc").textContent=CAN_UP?"Files go to the upload folder on the computer (default “Uploaded_from_phone”). While uploading, do not let the screen turn off and do not switch to another app.":"Uploading is disabled on the computer.";
  $("#drop").hidden=!CAN_UP;$("#drop2").hidden=!CAN_UP;$("#skipRow").hidden=!CAN_UP;
  $("#hereRow").hidden=!(CAN_UP&&CAN_MAN)}
["#fgal","#fi"].forEach(s=>$(s).addEventListener("change",ev=>{
  addFiles(Array.from(ev.target.files));ev.target.value=""}));
["dragover","drop"].forEach(t=>$("#drop").addEventListener(t,ev=>{ev.preventDefault();
  if(t==="drop"&&ev.dataTransfer)addFiles(Array.from(ev.dataTransfer.files))}));
addEventListener("beforeunload",ev=>{if(uBusy){ev.preventDefault();ev.returnValue=""}});

function updSum(){
  const tot=uq.reduce((a,i)=>a+i.f.size,0);
  const done=uq.reduce((a,i)=>a+(i.st==="ok"?i.f.size:(i.st==="run"?(i.ld||0):0)),0);
  const n=uq.filter(i=>i.st==="ok").length;
  const sp=(done-baseBytes)/Math.max(1,(Date.now()-tStart)/1000);
  const left=sp>0?(tot-done)/sp:0;
  $("#usum").textContent="Sent "+n+" of "+uq.length+"  •  "+fmt(done)+" / "+fmt(tot)+
    (uBusy?"  •  "+fmt(Math.max(0,sp))+"/s"+(left>1?"  •  about "+tfmt(left)+" left":""):"");
}
function addFiles(fs){
  let skipped=0;const fr=document.createDocumentFragment();
  fs.forEach(f=>{
    const k=fkey(f);
    if($("#skipdup").checked&&sent.has(k)){skipped++;return}
    const row=el("div","urow"),s=el("div","us","waiting"),b=el("div","ub"),bf=el("i");
    b.append(bf);row.append(el("div","un",f.name),s,b);fr.append(row);
    uq.push({f,k,row,s,bf,st:"wait",ld:0})});
  $("#uq").prepend(fr);
  if(skipped)toast("Skipped already sent: "+skipped);
  updSum();runQ();
}
function sendOne(it){
  return new Promise((res,rej)=>{
    const x=new XMLHttpRequest();x.open("POST","/api/upload");
    x.setRequestHeader("X-Filename",encodeURIComponent(it.f.name));
    if(CAN_MAN&&$("#here").checked)x.setRequestHeader("X-Dest-Path",encodeURIComponent(cur));
    x.upload.onprogress=e=>{if(e.lengthComputable){const p=e.loaded/e.total*100;it.ld=e.loaded;
      it.bf.style.width=p+"%";it.s.textContent=Math.round(p)+"%  •  "+fmt(e.loaded)+" / "+fmt(e.total);updSum()}};
    x.onload=()=>{if(x.status===200)res();else{let m="HTTP "+x.status;
      try{m=JSON.parse(x.responseText).error||m}catch(e){}rej(new Error(m))}};
    x.onerror=()=>rej(new Error("connection interrupted"));x.send(it.f)});
}
async function runQ(){
  if(uBusy)return;uBusy=true;
  tStart=Date.now();baseBytes=uq.reduce((a,i)=>a+(i.st==="ok"?i.f.size:0),0);
  let ok=0,bad=0;
  for(const it of uq){
    if(it.st!=="wait")continue;it.st="run";it.ld=0;it.s.textContent="0%";
    try{await sendOne(it);it.st="ok";ok++;sent.add(it.k);
      if(++sinceSave>=10){saveSent();sinceSave=0}
      it.s.textContent="✔ sent ("+fmt(it.f.size)+")";it.bf.style.width="100%";it.row.classList.add("ok")}
    catch(e){it.st="err";bad++;it.s.textContent="✖ "+e.message;it.row.classList.add("bad");
      const rb=el("button","mini","Retry");
      rb.onclick=()=>{it.st="wait";it.row.classList.remove("bad");rb.remove();runQ()};it.row.append(rb)}
    updSum();
  }
  saveSent();uBusy=false;updSum();
  if(ok||bad)toast("Sent: "+ok+(bad?"  •  errors: "+bad:""));
  if(uq.some(i=>i.st==="wait"))runQ();
  else if(CAN_MAN&&$("#here").checked&&ok)load(cur);
}

/* ---------- clipboard ---------- */
let cver=-1;
async function clipLoad(force){
  if(!force&&document.activeElement===$("#ct"))return;
  try{const d=await api("/api/clip");if(d.ver!==cver){cver=d.ver;$("#ct").value=d.text}}catch(e){}}
$("#csend").onclick=async()=>{
  try{const d=await api("/api/clip",{method:"POST",headers:{"Content-Type":"application/json"},
    body:JSON.stringify({text:$("#ct").value})});cver=d.ver;toast("Sent to computer")}
  catch(e){toast(e.message)}};
$("#ccopy").onclick=async()=>{const a=$("#ct");
  try{await navigator.clipboard.writeText(a.value)}catch(e){a.select();document.execCommand("copy")}
  toast("Copied")};
$("#cclear").onclick=()=>{$("#ct").value=""};
setInterval(()=>{if(curTab==="clip")clipLoad(false)},3000);

/* ---------- information ---------- */
async function loadInfo(){
  try{const d=await api("/api/info");const b=$("#inf");b.textContent="";
    [["Computer",d.host],["System",d.system],["This device",d.device],["Phone upload folder",d.upload_dir],
     ["Uploading",d.can_up?"enabled":"disabled"],["File management",d.can_man?"enabled":"disabled"],
     ["Server uptime",d.uptime],["Program version",d.ver]].forEach(r=>{
      const row=el("div","kv");row.append(el("span","k",r[0]),el("span","v",String(r[1])));b.append(row)});
    const k=$("#dsk");k.textContent="";
    d.drives.forEach(x=>{const w=el("div","drv");
      w.append(el("div","",x.name+"  —  free "+fmt(x.free)+" of "+fmt(x.total)));
      const bar=el("div","ub"),i=el("i");i.style.width=(x.total?(x.total-x.free)/x.total*100:0)+"%";
      bar.append(i);w.append(bar);k.append(w)});
  }catch(e){toast(e.message)}
}
$("#lo").onclick=()=>{location.href="/logout"};

places();
load(decodeURIComponent(location.hash.slice(1)));
</script></body></html>"""


def page_login(msg, accent):
    return (LOGIN_HTML.replace("__MSG__", htmllib.escape(msg))
            .replace("__ACCENT__", accent).encode("utf-8"))


# ==========================================================================
#  HELPER FUNCTIONS
# ==========================================================================

def list_drives():
    out = []
    if os.name == "nt":
        try:
            import ctypes
            mask = ctypes.windll.kernel32.GetLogicalDrives()
            for i in range(26):
                if mask & (1 << i):
                    out.append(chr(65 + i))
        except Exception:
            pass
    return out


def sanitize_filename(name):
    name = name.replace("\\", "/").split("/")[-1]
    bad = '<>:"/\\|?*'
    name = "".join(c for c in name if c not in bad and ord(c) >= 32)
    name = name.strip().strip(".")
    if not name:
        name = "file"
    if len(name) > 200:
        base, ext = os.path.splitext(name)
        name = base[:190] + ext[:10]
    return name


def unique_path(folder, name):
    target = os.path.join(folder, name)
    if not os.path.exists(target):
        return target
    base, ext = os.path.splitext(name)
    n = 1
    while True:
        cand = os.path.join(folder, "%s (%d)%s" % (base, n, ext))
        if not os.path.exists(cand):
            return cand
        n += 1


def fmt_size(n):
    n = float(n)
    for u in ("B", "KB", "MB", "GB", "TB"):
        if n < 1024 or u == "TB":
            return ("%d B" % n) if u == "B" else ("%.1f %s" % (n, u))
        n /= 1024.0


def fmt_dur(sec):
    sec = int(sec)
    h, rest = divmod(sec, 3600)
    m, s = divmod(rest, 60)
    if h:
        return "%d h %d min" % (h, m)
    if m:
        return "%d min %d s" % (m, s)
    return "%d s" % s


def fs_to_rel(path):
    """Disk path -> path used in the browser (e.g. C/Users/John)."""
    path = os.path.abspath(path)
    drive, rest = os.path.splitdrive(path)
    parts = [p for p in rest.replace("\\", "/").split("/") if p]
    if drive and len(drive) == 2:
        parts.insert(0, drive[0].upper())
    return "/".join(parts)


def is_reparse(path):
    try:
        st = os.lstat(path)
        return bool(getattr(st, "st_file_attributes", 0) & 0x400) or os.path.islink(path)
    except OSError:
        return False


def parse_device(ua):
    ua = ua or ""
    if "iPhone" in ua:
        d = "iPhone"
    elif "iPad" in ua:
        d = "iPad"
    elif "Android" in ua:
        m = re.search(r"Android [\d.]+; ([^;)]+)", ua)
        model = m.group(1).strip() if m else ""
        d = "Android" + (" (%s)" % model if len(model) > 1 else "")
    elif "Windows" in ua:
        d = "Windows computer"
    elif "Macintosh" in ua:
        d = "Mac"
    elif "CrOS" in ua:
        d = "Chromebook"
    elif "Linux" in ua:
        d = "Linux"
    else:
        d = "Unknown device"
    for key, name in (("Edg/", "Edge"), ("OPR/", "Opera"), ("SamsungBrowser", "Samsung Internet"),
                      ("Firefox", "Firefox"), ("CriOS", "Chrome"), ("Chrome", "Chrome"),
                      ("Safari", "Safari")):
        if key in ua:
            return "%s • %s" % (d, name)
    return d


def set_awake(on):
    """Prevents the computer from sleeping while the server runs (Windows)."""
    if os.name != "nt":
        return
    try:
        import ctypes
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000001 if on else 0x80000000)
    except Exception:
        pass


# ==========================================================================
#  SERVER STATE
# ==========================================================================

class Session:
    def __init__(self, sid, ip, ua, state):
        self.sid = sid
        self.ip = ip
        self.device = parse_device(ua)
        self.state = state            # ok / pending / denied
        self.created = time.time()
        self.last = time.time()
        self.down = 0
        self.up = 0
        self.asked = False


class Share:
    """Settings and state of the currently running server."""

    def __init__(self, mode, root, upload_dir, logq, pin, accent,
                 allow_upload, allow_manage, need_approval):
        self.mode = mode                  # "all" or "folder"
        self.root = root
        self.upload_dir = upload_dir
        self.logq = logq
        self.pin = pin
        self.accent = accent
        self.allow_upload = allow_upload
        self.allow_manage = allow_manage
        self.need_approval = need_approval
        self.sessions = {}
        self.blocked = set()
        self.fails = {}
        self.lock = threading.Lock()
        self.out_bytes = 0
        self.in_bytes = 0
        self.clip = ""
        self.clip_ver = 0
        self.clip_from = "pc"
        self.stopped = False
        self.started = time.time()

    def log(self, msg):
        self.logq.put("[%s] %s" % (time.strftime("%H:%M:%S"), msg))

    def add_out(self, sess, n):
        with self.lock:
            self.out_bytes += n
            if sess:
                sess.down += n

    def add_in(self, sess, n):
        with self.lock:
            self.in_bytes += n
            if sess:
                sess.up += n

    def active_clients(self):
        now = time.time()
        return sum(1 for s in list(self.sessions.values())
                   if s.state == "ok" and now - s.last < 60)

    def locked(self, ip):
        with self.lock:
            rec = self.fails.get(ip)
            if not rec:
                return False
            if time.time() - rec[1] > 300:
                del self.fails[ip]
                return False
            return rec[0] >= 8

    def add_fail(self, ip):
        with self.lock:
            rec = self.fails.get(ip)
            if not rec or time.time() - rec[1] > 300:
                self.fails[ip] = [1, time.time()]
            else:
                rec[0] += 1

    def clear_fail(self, ip):
        with self.lock:
            self.fails.pop(ip, None)

    def resolve(self, rel):
        """Browser path -> disk path.
        Returns (full_path_or_None, normalized_relative).
        Raises ValueError when trying to leave the shared area."""
        parts = [p for p in rel.replace("\\", "/").split("/") if p not in ("", ".")]
        for p in parts:
            if p == ".." or ":" in p or "\x00" in p:
                raise ValueError("bad path")
        norm = "/".join(parts)

        if self.mode == "all" and os.name == "nt":
            if not parts:
                return None, ""
            d = parts[0]
            if len(d) != 1 or not d.isalpha():
                raise ValueError("bad drive")
            base = d.upper() + ":\\"
            rest = parts[1:]
        elif self.mode == "all":
            base = "/"
            rest = parts
        else:
            base = self.root
            rest = parts

        full = os.path.join(base, *rest) if rest else base
        if self.mode != "all":
            real = os.path.realpath(full)
            rbase = os.path.realpath(base)
            if os.path.commonpath([real, rbase]) != rbase:
                raise ValueError("outside folder")
        return full, norm

    def allowed(self, fp):
        """Whether the file (after resolving links) lies inside the shared folder."""
        if self.mode != "folder":
            return True
        try:
            rb = os.path.realpath(self.root)
            return os.path.commonpath([os.path.realpath(fp), rb]) == rb
        except ValueError:
            return False

    def protected(self, norm):
        """Paths that must not be deleted or changed (drives, system)."""
        parts = [p for p in norm.split("/") if p]
        if not parts:
            return True
        if self.mode == "all" and len(parts) < 2:
            return True
        if self.mode == "all" and os.name == "nt":
            if len(parts) == 2 and parts[1].lower() in PROTECTED_WIN:
                return True
        return False


# ==========================================================================
#  HTTP SERVER
# ==========================================================================

class ClientGone(Exception):
    pass


class ChunkWriter:
    """Chunked write to the socket - used for streaming ZIP."""

    def __init__(self, wfile, share, sess):
        self.w = wfile
        self.share = share
        self.sess = sess
        self.buf = bytearray()

    def write(self, data):
        if self.share.stopped:
            raise ClientGone()
        self.buf += data
        if len(self.buf) >= 262144:
            self._flush()
        return len(data)

    def _flush(self):
        if not self.buf:
            return
        n = len(self.buf)
        try:
            self.w.write(b"%x\r\n" % n + bytes(self.buf) + b"\r\n")
        except OSError:
            raise ClientGone()
        self.share.add_out(self.sess, n)
        self.buf = bytearray()

    def flush(self):
        pass

    def finish(self):
        self._flush()
        try:
            self.w.write(b"0\r\n\r\n")
        except OSError:
            raise ClientGone()


class LanServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = (os.name != "nt")   # on Windows this risks port hijacking
    request_queue_size = 64


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "LanShare"
    sys_version = ""
    timeout = 300

    def log_message(self, *args):
        pass

    @property
    def share(self):
        return self.server.share

    def ip(self):
        return self.client_address[0]

    # ---------- responses ----------
    def _send(self, code, body=b"", ctype="text/html; charset=utf-8", headers=None, close=False):
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        if close:
            self.send_header("Connection", "close")
            self.close_connection = True
        self.end_headers()
        if self.command != "HEAD" and body:
            self.wfile.write(body)

    def _json(self, code, obj, close=False):
        self._send(code, json.dumps(obj).encode("utf-8"), "application/json; charset=utf-8", close=close)

    def _redirect(self, where, headers=None):
        h = {"Location": where}
        h.update(headers or {})
        self._send(302, b"", headers=h)

    def session(self):
        try:
            c = SimpleCookie(self.headers.get("Cookie", ""))
            m = c.get("lansid")
            if m:
                return self.share.sessions.get(m.value)
        except Exception:
            pass
        return None

    def authed(self):
        s = self.session()
        return s if (s is not None and s.state == "ok") else None

    def read_json(self, limit=1000000):
        if "application/json" not in self.headers.get("Content-Type", ""):
            self._json(400, {"error": "Wrong data type"}, close=True)
            return None
        try:
            n = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            n = 0
        if n <= 0 or n > limit:
            self._json(400, {"error": "Wrong data size"}, close=True)
            return None
        try:
            d = json.loads(self.rfile.read(n).decode("utf-8"))
            if isinstance(d, dict):
                return d
        except Exception:
            pass
        self._json(400, {"error": "Wrong data format"})
        return None

    # ---------- GET / HEAD ----------
    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        try:
            share = self.share
            if share.stopped:
                return self._send(503, "Server stopped".encode("utf-8"),
                                  "text/plain; charset=utf-8", close=True)
            if self.ip() in share.blocked:
                return self._send(403, "Access blocked".encode("utf-8"),
                                  "text/plain; charset=utf-8", close=True)
            u = urlparse(self.path)
            path = u.path
            q = parse_qs(u.query)

            if path == "/login":
                return self.route_login(q)
            if path == "/logout":
                return self.route_logout()
            if path == "/favicon.ico":
                return self._send(204)

            sess = self.session()
            if path == "/api/state":
                return self._json(200, {"state": sess.state if sess else "none"})
            if path == "/":
                if sess is None:
                    return self._redirect("/login")
                if sess.state == "pending":
                    return self._send(200, WAIT_HTML.replace("__ACCENT__", share.accent).encode("utf-8"))
                if sess.state != "ok":
                    return self._redirect("/login?denied=1")
                sess.last = time.time()
                page = (MAIN_HTML.replace("__CANUP__", "true" if share.allow_upload else "false")
                        .replace("__CANMAN__", "true" if share.allow_manage else "false")
                        .replace("__ACCENT__", share.accent)
                        .replace("__HOST__", htmllib.escape(socket.gethostname())))
                return self._send(200, page.encode("utf-8"))

            if sess is None or sess.state != "ok":
                if path.startswith("/api/") or path.startswith("/file/") or path == "/zip":
                    return self._json(401, {"error": "Unauthorized"})
                return self._redirect("/login")
            sess.last = time.time()

            if path == "/api/list":
                return self.route_list(q)
            if path == "/api/search":
                return self.route_search(q)
            if path == "/api/places":
                return self.route_places()
            if path == "/api/info":
                return self.route_info(sess)
            if path == "/api/clip":
                return self._json(200, {"text": share.clip, "ver": share.clip_ver})
            if path == "/zip":
                return self.route_zip(q, sess)
            if path.startswith("/file/"):
                return self.route_file(unquote(path[6:]), q, sess)
            return self._json(404, {"error": "Not found"})
        except (ConnectionError, TimeoutError, OSError):
            self.close_connection = True
        except Exception as e:
            self.share.log("Server error: %r" % (e,))
            self.close_connection = True
            try:
                self._json(500, {"error": "Internal error"}, close=True)
            except Exception:
                pass

    # ---------- login ----------
    def route_login(self, q):
        ip = self.ip()
        share = self.share
        pin = (q.get("pin") or [""])[0].strip()
        msg = "The device was rejected on the computer." if q.get("denied") else ""
        if pin:
            if share.locked(ip):
                return self._send(429, page_login("Too many attempts. Wait 5 minutes.", share.accent))
            if hmac.compare_digest(pin.encode("utf-8"), share.pin.encode("utf-8")):
                share.clear_fail(ip)
                old = self.session()
                if old is not None and old.state in ("ok", "pending"):
                    return self._redirect("/")
                sid = secrets.token_urlsafe(24)
                state = "pending" if share.need_approval else "ok"
                s = Session(sid, ip, self.headers.get("User-Agent", ""), state)
                with share.lock:
                    share.sessions[sid] = s
                share.log("%s: %s %s" % (
                    "Access request" if state == "pending" else "Logged in",
                    s.device, ip))
                return self._redirect("/", {
                    "Set-Cookie": "lansid=%s; Path=/; HttpOnly; SameSite=Lax; Max-Age=604800" % sid})
            share.add_fail(ip)
            share.log("Wrong PIN from %s" % ip)
            msg = "Incorrect PIN"
        return self._send(200, page_login(msg, share.accent))

    def route_logout(self):
        s = self.session()
        if s is not None:
            self.share.sessions.pop(s.sid, None)
            self.share.log("Logged out: %s (%s)" % (s.device, s.ip))
        self._redirect("/login", {"Set-Cookie": "lansid=; Path=/; HttpOnly; Max-Age=0"})

    # ---------- file list ----------
    def route_list(self, q):
        p = (q.get("p") or [""])[0]
        try:
            full, norm = self.share.resolve(p)
        except ValueError:
            return self._json(403, {"error": "No access to this path"})

        entries = []
        if full is None:  # virtual root: list of drives
            for d in list_drives():
                entries.append({"name": d, "label": "Drive %s:" % d, "dir": True,
                                "kind": "dir", "size": 0, "mtime": 0})
            return self._json(200, {"path": "", "entries": entries})

        if not os.path.isdir(full):
            return self._json(404, {"error": "Folder does not exist"})
        try:
            with os.scandir(full) as it:
                for e in it:
                    try:
                        st = e.stat()
                        if getattr(st, "st_file_attributes", 0) & 6:  # hidden / system
                            continue
                        isdir = e.is_dir()
                        entries.append({
                            "name": e.name, "dir": isdir,
                            "kind": "dir" if isdir else kind_of(e.name),
                            "size": 0 if isdir else st.st_size,
                            "mtime": int(st.st_mtime)})
                    except OSError:
                        continue
        except PermissionError:
            return self._json(403, {"error": "No permission for this folder"})
        except OSError as e:
            return self._json(500, {"error": "Read error: %s" % e.strerror})
        return self._json(200, {"path": norm, "entries": entries})

    # ---------- search in subfolders ----------
    def route_search(self, q):
        p = (q.get("p") or [""])[0]
        term = (q.get("q") or [""])[0].strip().lower()
        if not term:
            return self._json(400, {"error": "Enter a search phrase"})
        try:
            full, norm = self.share.resolve(p)
        except ValueError:
            return self._json(403, {"error": "No access to this path"})
        if full is None:
            return self._json(400, {"error": "First enter a drive or folder"})
        if not os.path.isdir(full):
            return self._json(404, {"error": "Folder does not exist"})
        found = []
        truncated = False
        deadline = time.time() + 5
        for dp, dns, fns in os.walk(full):
            dns[:] = [d for d in dns if not d.startswith("$") and d not in (".git", "node_modules", "__pycache__")]
            rel_dir = os.path.relpath(dp, full)
            for name in dns + fns:
                if term not in name.lower():
                    continue
                fp = os.path.join(dp, name)
                try:
                    st = os.stat(fp)
                except OSError:
                    continue
                isdir = os.path.isdir(fp)
                relname = name if rel_dir == "." else rel_dir.replace("\\", "/") + "/" + name
                found.append({"name": relname, "dir": isdir,
                              "kind": "dir" if isdir else kind_of(name),
                              "size": 0 if isdir else st.st_size, "mtime": int(st.st_mtime)})
                if len(found) >= 200:
                    truncated = True
                    break
            if truncated:
                break
            if time.time() > deadline:
                truncated = True
                break
        return self._json(200, {"entries": found, "truncated": truncated})

    # ---------- quick access ----------
    def route_places(self):
        out = []
        if self.share.mode == "all":
            home = os.path.expanduser("~")
            cands = [
                ("🖥️ Desktop", ["Desktop", "OneDrive/Desktop", "Pulpit", "OneDrive/Pulpit"]),
                ("📄 Documents", ["Documents", "OneDrive/Documents", "Dokumenty", "OneDrive/Dokumenty"]),
                ("⬇️ Downloads", ["Downloads", "Pobrane"]),
                ("🖼️ Pictures", ["Pictures", "OneDrive/Pictures", "Obrazy", "Zdjęcia"]),
                ("🎬 Videos", ["Videos", "Wideo", "Filmy"]),
                ("🎵 Music", ["Music", "Muzyka"]),
            ]
            for label, opts in cands:
                for o in opts:
                    pth = os.path.join(home, *o.split("/"))
                    if os.path.isdir(pth):
                        out.append({"label": label, "path": fs_to_rel(pth)})
                        break
            up = self.share.upload_dir
            if os.path.isdir(up):
                out.append({"label": "📱 From phone", "path": fs_to_rel(up)})
        return self._json(200, {"places": out})

    # ---------- information ----------
    def route_info(self, sess):
        sh = self.share
        targets = []
        if sh.mode == "all":
            if os.name == "nt":
                targets = [(d + ":", d + ":\\") for d in list_drives()]
            else:
                targets = [("/", "/")]
        else:
            targets = [(os.path.basename(sh.root.rstrip("\\/")) or sh.root, sh.root)]
        drives = []
        for label, p in targets:
            try:
                u = shutil.disk_usage(p)
                drives.append({"name": label, "total": u.total, "free": u.free})
            except OSError:
                pass
        return self._json(200, {
            "host": socket.gethostname(), "system": "%s %s" % (platform.system(), platform.release()),
            "device": sess.device, "upload_dir": sh.upload_dir, "can_up": sh.allow_upload,
            "can_man": sh.allow_manage, "uptime": fmt_dur(time.time() - sh.started),
            "ver": VERSION, "drives": drives})

    # ---------- file / streaming with Range support ----------
    def route_file(self, rel, q, sess):
        share = self.share
        try:
            full, norm = share.resolve(rel)
        except ValueError:
            return self._json(403, {"error": "No access"})
        if full is None or not os.path.isfile(full):
            return self._json(404, {"error": "File does not exist"})
        try:
            f = open(full, "rb")
        except OSError:
            return self._json(403, {"error": "No permission for the file"})

        with f:
            size = os.fstat(f.fileno()).st_size
            name = os.path.basename(full)
            kind = kind_of(name)
            ctype = mimetypes.guess_type(name)[0] or "application/octet-stream"
            if kind == "text":
                ctype = "text/plain; charset=utf-8"
            download = (q.get("dl") or ["0"])[0] == "1"

            start, end, status = 0, size - 1, 200
            rng = self.headers.get("Range")
            if rng and rng.startswith("bytes=") and size > 0:
                try:
                    a, _, b = rng[6:].split(",")[0].strip().partition("-")
                    if a == "":
                        start = max(0, size - int(b))
                    else:
                        start = int(a)
                        end = int(b) if b else size - 1
                    end = min(end, size - 1)
                    if start > end or start >= size:
                        return self._send(416, b"", headers={"Content-Range": "bytes */%d" % size})
                    status = 206
                except ValueError:
                    start, end, status = 0, size - 1, 200

            length = max(0, end - start + 1)
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(length))
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Cache-Control", "private, max-age=3600")
            if ctype == "image/svg+xml" or kind in ("text", "other"):
                self.send_header("Content-Security-Policy", "sandbox")
            if status == 206:
                self.send_header("Content-Range", "bytes %d-%d/%d" % (start, end, size))
            if download:
                ascii_name = name.encode("ascii", "replace").decode("ascii").replace('"', "_")
                self.send_header("Content-Disposition",
                                 "attachment; filename=\"%s\"; filename*=UTF-8''%s" % (ascii_name, quote(name)))
            self.end_headers()

            if self.command == "HEAD" or length == 0:
                return
            if start == 0 and (download or kind in ("video", "audio")):
                share.log("%s: %s \u2192 %s" % (sess.device, "downloads" if download else "plays", norm))
            try:
                f.seek(start)
                remaining = length
                while remaining > 0 and not share.stopped:
                    chunk = f.read(min(262144, remaining))
                    if not chunk:
                        break
                    self.wfile.write(chunk)
                    share.add_out(sess, len(chunk))
                    remaining -= len(chunk)
                if remaining > 0:
                    self.close_connection = True
            except (ConnectionError, TimeoutError, OSError):
                self.close_connection = True

    # ---------- ZIP (streamed) ----------
    def route_zip(self, q, sess):
        share = self.share
        if self.command == "HEAD":
            return self._send(200, b"", "application/zip")
        p = (q.get("p") or [""])[0]
        names = q.get("n") or []
        try:
            base_full, base_norm = share.resolve(p)
        except ValueError:
            return self._json(403, {"error": "No access"})

        targets = []   # (disk_path, name_in_zip)
        if names:
            for n in names[:2000]:
                try:
                    full, norm = share.resolve(base_norm + "/" + n if base_norm else n)
                except ValueError:
                    continue
                if full and os.path.exists(full):
                    targets.append((full, os.path.basename(full.rstrip("\\/")) or "drive"))
            if len(targets) == 1:
                title = targets[0][1]
            else:
                title = os.path.basename(base_norm) or "files"
        else:
            if base_full is None or not os.path.isdir(base_full):
                return self._json(404, {"error": "Folder does not exist"})
            title = os.path.basename(base_norm) or "files"
            targets.append((base_full, title))
        if not targets:
            return self._json(404, {"error": "Nothing to pack"})

        zip_name = sanitize_filename(title) + ".zip"
        ascii_name = zip_name.encode("ascii", "replace").decode("ascii").replace('"', "_")
        self.send_response(200)
        self.send_header("Content-Type", "application/zip")
        self.send_header("Transfer-Encoding", "chunked")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Disposition",
                         "attachment; filename=\"%s\"; filename*=UTF-8''%s" % (ascii_name, quote(zip_name)))
        self.end_headers()
        share.log("%s: downloads ZIP \u2192 %s" % (sess.device, zip_name))

        cw = ChunkWriter(self.wfile, share, sess)
        try:
            zf = zipfile.ZipFile(cw, "w", zipfile.ZIP_STORED, allowZip64=True, strict_timestamps=False)
            for full, arc in targets:
                if os.path.isdir(full):
                    for dp, dns, fns in os.walk(full):
                        rel_dir = os.path.relpath(dp, full)
                        prefix = arc if rel_dir == "." else arc + "/" + rel_dir.replace("\\", "/")
                        if not dns and not fns:
                            zf.writestr(prefix + "/", b"")
                        for fn in fns:
                            fp = os.path.join(dp, fn)
                            if not share.allowed(fp):
                                continue
                            try:
                                zf.write(fp, prefix + "/" + fn)
                            except (OSError, ValueError):
                                continue
                elif share.allowed(full):
                    try:
                        zf.write(full, arc)
                    except (OSError, ValueError):
                        pass
            zf.close()
            cw.finish()
        except ClientGone:
            self.close_connection = True
        except (ConnectionError, TimeoutError, OSError):
            self.close_connection = True

    # ---------- POST ----------
    def do_POST(self):
        try:
            share = self.share
            if share.stopped or self.ip() in share.blocked:
                return self._json(403, {"error": "Unavailable"}, close=True)
            path = urlparse(self.path).path
            sess = self.authed()
            if sess is None:
                return self._json(401, {"error": "Unauthorized"}, close=True)
            sess.last = time.time()
            if path == "/api/upload":
                return self.route_upload(sess)
            if path == "/api/op":
                return self.route_op(sess)
            if path == "/api/clip":
                return self.route_clip_post(sess)
            return self._json(404, {"error": "Not found"}, close=True)
        except (ConnectionError, TimeoutError):
            self.close_connection = True
        except OSError as e:
            self.share.log("Write error: %s" % e)
            self.close_connection = True
            try:
                self._json(500, {"error": "Disk write error"}, close=True)
            except Exception:
                pass
        except Exception as e:
            self.share.log("Server error: %r" % (e,))
            self.close_connection = True
            try:
                self._json(500, {"error": "Internal error"}, close=True)
            except Exception:
                pass

    def route_clip_post(self, sess):
        d = self.read_json(300000)
        if d is None:
            return
        sh = self.share
        sh.clip = str(d.get("text", ""))[:200000]
        sh.clip_ver += 1
        sh.clip_from = "phone"
        sh.log("%s: sent text to the clipboard (%d characters)" % (sess.device, len(sh.clip)))
        self._json(200, {"ok": True, "ver": sh.clip_ver})

    def route_upload(self, sess):
        sh = self.share
        if not sh.allow_upload:
            return self._json(403, {"error": "Uploading is disabled on the computer"}, close=True)
        if "X-Filename" not in self.headers:
            return self._json(400, {"error": "Missing file name"}, close=True)
        try:
            length = int(self.headers.get("Content-Length", "-1"))
        except ValueError:
            length = -1
        if length < 0:
            return self._json(411, {"error": "Missing Content-Length"}, close=True)

        name = sanitize_filename(unquote(self.headers.get("X-Filename", "file")))
        updir = sh.upload_dir
        dest = self.headers.get("X-Dest-Path")
        if dest is not None and sh.allow_manage:
            try:
                full, _ = sh.resolve(unquote(dest))
            except ValueError:
                return self._json(403, {"error": "No access to the folder"}, close=True)
            if full is None or not os.path.isdir(full):
                return self._json(400, {"error": "First enter a folder"}, close=True)
            updir = full
        os.makedirs(updir, exist_ok=True)
        target = unique_path(updir, name)
        tmp = target + ".part"
        sh.log("%s: is uploading file %s (%s)" % (sess.device, name, fmt_size(length)))

        remaining = length
        ok = False
        try:
            with open(tmp, "wb") as out:
                while remaining > 0 and not sh.stopped:
                    chunk = self.rfile.read(min(1048576, remaining))
                    if not chunk:
                        break
                    out.write(chunk)
                    remaining -= len(chunk)
                    sh.add_in(sess, len(chunk))
            ok = (remaining == 0)
        finally:
            if ok:
                os.replace(tmp, target)
            else:
                try:
                    os.remove(tmp)
                except OSError:
                    pass
        if not ok:
            self.close_connection = True
            sh.log("Upload interrupted: %s" % name)
            return
        sh.log("Saved: %s" % target)
        self._json(200, {"ok": True, "saved_as": os.path.basename(target)})

    # ---------- file operations ----------
    def route_op(self, sess):
        sh = self.share
        if not sh.allow_manage:
            return self._json(403, {"error": "File management is disabled on the computer"}, close=True)
        d = self.read_json()
        if d is None:
            return
        try:
            base_full, base_norm = sh.resolve(str(d.get("p", "")))
        except ValueError:
            return self._json(403, {"error": "No access to the path"})
        if base_full is None:
            return self._json(403, {"error": "First enter a folder"})
        op = d.get("op")

        def sub(n):
            return base_norm + "/" + n if base_norm else n

        if op == "delete":
            names = [str(n) for n in (d.get("names") or [])][:500]
            done = failed = 0
            for n in names:
                try:
                    full, norm = sh.resolve(sub(n))
                except ValueError:
                    failed += 1
                    continue
                if full is None or sh.protected(norm) or not os.path.exists(full):
                    failed += 1
                    continue
                try:
                    if os.path.isdir(full):
                        if is_reparse(full):
                            os.rmdir(full)
                        else:
                            shutil.rmtree(full)
                    else:
                        os.remove(full)
                    done += 1
                except OSError:
                    failed += 1
            sh.log("%s: deleted %d items in %s (errors: %d)" % (sess.device, done, base_norm or "/", failed))
            return self._json(200, {"ok": True, "done": done, "failed": failed})

        if op == "rename":
            old = str(d.get("name", ""))
            new_raw = str(d.get("new", "")).strip()
            if not new_raw:
                return self._json(400, {"error": "Enter a new name"})
            new = sanitize_filename(new_raw)
            try:
                full, norm = sh.resolve(sub(old))
            except ValueError:
                return self._json(403, {"error": "No access"})
            if full is None or not os.path.exists(full):
                return self._json(404, {"error": "Item does not exist"})
            if sh.protected(norm):
                return self._json(403, {"error": "This item is protected"})
            dst = os.path.join(os.path.dirname(full), new)
            if os.path.exists(dst):
                return self._json(409, {"error": "That name already exists"})
            try:
                os.rename(full, dst)
            except OSError as e:
                return self._json(500, {"error": e.strerror or "Could not rename"})
            sh.log("%s: renamed %s \u2192 %s" % (sess.device, old, new))
            return self._json(200, {"ok": True})

        if op == "mkdir":
            name = sanitize_filename(str(d.get("name", "")))
            try:
                os.mkdir(os.path.join(base_full, name))
            except FileExistsError:
                return self._json(409, {"error": "That folder already exists"})
            except OSError as e:
                return self._json(500, {"error": e.strerror or "Could not create the folder"})
            sh.log("%s: created folder %s" % (sess.device, name))
            return self._json(200, {"ok": True})

        return self._json(400, {"error": "Unknown operation"})


# ==========================================================================
#  NETWORK AND CONFIGURATION
# ==========================================================================

def is_private_ip(ip):
    return (ip.startswith("192.168.") or ip.startswith("10.")
            or re.match(r"^172\.(1[6-9]|2\d|3[01])\.", ip) is not None)


def get_local_ips():
    ips = []
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))     # sends nothing, only selects the interface
        ips.append(s.getsockname()[0])
        s.close()
    except Exception:
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            ip = info[4][0]
            if ip not in ips and not ip.startswith("127.") and not ip.startswith("169.254."):
                ips.append(ip)
    except Exception:
        pass
    ips = ips or ["127.0.0.1"]
    return sorted(ips, key=lambda x: (not is_private_ip(x)))


def default_upload_dir():
    return os.path.join(os.path.expanduser("~"), "Downloads", "Uploaded_from_phone")


def default_cfg():
    return {"mode": "all", "folder": os.path.expanduser("~"), "upload": default_upload_dir(),
            "port": 8080, "allow_upload": True, "allow_manage": False, "approval": False,
            "qr_pin": True, "awake": True, "autostart": False, "pin": "",
            "theme": "dark", "accent": "Blue"}


def load_config():
    cfg = default_cfg()
    try:
        with open(CONFIG_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        cfg.update({k: v for k, v in data.items() if k in cfg})
    except Exception:
        pass
    return cfg


def save_config(cfg):
    try:
        with open(CONFIG_FILE, "w", encoding="utf-8") as f:
            json.dump(cfg, f, ensure_ascii=False, indent=2)
    except Exception:
        pass


def make_qr_photo(url):
    if segno is None:
        return None
    try:
        qr = segno.make(url, error="m")
        buf = io.BytesIO()
        qr.save(buf, kind="png", scale=6, border=2, dark="#0f1626", light="#ffffff")
        return tk.PhotoImage(data=base64.b64encode(buf.getvalue()))
    except Exception:
        return None


def open_folder(path):
    try:
        os.makedirs(path, exist_ok=True)
        if os.name == "nt":
            os.startfile(path)
        elif sys.platform == "darwin":
            subprocess.Popen(["open", path])
        else:
            subprocess.Popen(["xdg-open", path])
    except Exception as e:
        messagebox.showerror(APP_NAME, "Cannot open the folder:\n%s" % e)


HELP_TEXT = """HOW TO USE
1. In the "Server" tab choose what to share (the whole computer or one folder).
2. Click START SERVER.
3. Scan the QR code with your phone camera (phone and computer on the same Wi-Fi).
4. An app opens on the phone: files, gallery, upload, clipboard, information.

WHAT THE PHONE APP CAN DO
 - browse drives and folders, quick access (Desktop, Documents, Downloads...),
 - search: type a phrase and press Enter to search subfolders too,
 - sorting, list and gallery view (photo and video thumbnails),
 - video and music player with seeking, speed control and resuming from the
   place where you stopped; music automatically moves on to the next track,
 - selecting (long-press an item or use the ☑ button) and downloading as ZIP,
 - uploading photos, videos and files from the phone to the computer with a
   progress bar, total time left and skipping files you already sent,
 - "Upload everything from gallery": opens the phone gallery and you select
   photos (on Android long-press a photo and drag your finger; for many
   thousands of files upload in batches, e.g. by album or by month),
 - shared clipboard: text and links between the phone and the computer,
 - light / dark theme (the 🌓 button at the top).

SECURITY
 - access requires a PIN; after 8 wrong attempts there is a 5-minute lockout,
 - "Require approval" - you must accept every new device on the PC,
 - in the "Devices" tab you can log out or block any device,
 - file management (delete, rename, new folder) is OFF by default,
 - drives and system folders are protected from deletion.

======================================================================
INSTALLATION: PYTHON, LIBRARIES AND BUILDING THE .EXE FILE
======================================================================
(Applies only to the person who builds the .exe. The recipient of the
finished .exe does not need to install ANYTHING.)

AUTOMATIC CHECK
When you run the program as a .py file, it checks at startup: the Python
version (min. 3.9), the tkinter module and the segno and pyinstaller
libraries. If something is missing, it shows a warning window and offers
to install the libraries automatically (internet required).

STEP 1 - Python
 - Download from https://www.python.org/downloads/ (version 3.9 or newer).
 - In the installer keep "tcl/tk and IDLE" ticked (it is the program window).
 - "Add Python to PATH" is convenient but not required (use "py").
 - Check in CMD:   py --version

STEP 2 - libraries (type in CMD or PowerShell)
   py -m pip install segno pyinstaller
 - segno       = QR code,
 - pyinstaller = turns .py into .exe.
Update pip (in case of errors):   py -m pip install --upgrade pip

STEP 3 - test the program
   py file_server_EN.py
(The file name depends on how you saved it.)

STEP 4 - building the .exe file (in the folder with the .py file)
   py -m PyInstaller --onefile --noconsole --collect-all segno --name FileServer file_server_EN.py
 - finished file: "dist" folder -> FileServer.exe,
 - you can delete the "build" folder and the ".spec" file afterwards,
 - custom icon: add  --icon icon.ico,
 - faster startup (many files instead of one): replace --onefile with --onedir.

======================================================================
QUESTIONS AND ANSWERS (Q&A)
======================================================================

Q: Does the person who gets my .exe file need Python?
A: No. Everything is packed inside the .exe. Windows 10/11 is enough.

Q: I type "py" and get "is not recognized as a command".
A: Python is not installed or has no "py launcher". Install Python from
   python.org. You can also try "python" instead of "py", or run the
   installer again (Modify) and tick "Add Python to PATH".

Q: Error "No module named tkinter".
A: Tcl/Tk is missing. Run the Python installer again, choose Modify
   and tick "tcl/tk and IDLE".

Q: Error "No module named segno" or there is no QR code in the program.
A: Type:  py -m pip install segno . In the finished .exe add to the
   PyInstaller command:  --collect-all segno . The program also works
   without the QR code: type the address from the window manually into the
   phone browser.

Q: "pip is not recognized" or pip does not start.
A: Use the form:  py -m pip install ... . If it still fails, try:
   py -m ensurepip --upgrade

Q: Installing the libraries fails (network, SSL, proxy errors).
A: Check your internet, turn off VPN/proxy for a moment, open a new CMD
   window and try again. A company network may require a proxy.

Q: Antivirus or SmartScreen warns about my .exe file.
A: This is a common false alarm for PyInstaller programs (the file is
   unsigned). You built it yourself from visible code. Click "More
   info" -> "Run anyway" or add an exception in your antivirus.
   Share the file only with people who trust you.

Q: The phone does not connect to the computer.
A: 1) Both devices must be on the same Wi-Fi network.
   2) Click "Fix Firewall" and approve the UAC window.
   3) Set the Wi-Fi network in Windows to "Private".
   4) Choose the correct address from the "IP address" list (not a virtual one).
   5) Turn off "client isolation" (AP isolation) in the router.
   6) Do not use a guest network - it usually blocks communication.
   7) Turn off VPN on the phone and on the computer.

Q: The QR code does not scan.
A: Enlarge the program window or move the phone closer/farther. You can
   also type the address shown under the code (e.g. http://192.168.0.10:8080)
   and the PIN manually.

Q: I forgot the PIN.
A: The PIN is always visible in the program window (Server tab). The
   "New PIN" button generates a new one and logs out all devices.

Q: Can someone from the internet access my files?
A: No, the server works in your home network (LAN). Do NOT forward ports
   on the router. The traffic is not encrypted (plain HTTP), so do not
   use the program on public Wi-Fi (cafes, hotels).
   Safest: share only one folder instead of the whole computer.

Q: Does it work over mobile data (LTE/5G)?
A: No. The phone and the computer must be on the same local network.

Q: Where do files uploaded from the phone go?
A: To the "Save from phone" folder (default Downloads\\Uploaded_from_phone).
   The "Open" button next to the field opens that folder. You can change it
   with the "Choose..." button. If a file has the same name it gets a
   suffix (1), (2)...

Q: Uploading stops when the phone turns off its screen.
A: While uploading, do not let the screen turn off and do not switch apps.
   Interrupted files are marked with an error - click "Retry". Files
   already sent are skipped on the next attempt ("Skip files..." option).

Q: I want to upload several thousand photos at once.
A: Upload in batches (by album or by month). The phone browser has memory
   limits, and smaller batches are easier to resume after an error.

Q: A .mkv or .avi video does not play.
A: The phone browser does not support all formats. Use the download
   button (⬇) and play the file in an app such as VLC.

Q: Can I delete files from the computer through the phone?
A: Yes, but only if you enable "Allow file management". It is off by
   default. Drives and system folders are protected. Deletion is
   IRREVERSIBLE (no Recycle Bin).

Q: What does "Require approval of every new device" do?
A: After entering the PIN the phone waits until you click "Yes" in the
   window on the computer. It protects you if someone learns the PIN.

Q: The port is busy / the server does not start.
A: The program tries 20 consecutive ports on its own (8080-8099). You can
   also type a different port in the "Port" field (1024-65535).

Q: The computer's IP address changes and the QR stops working.
A: The router assigns addresses automatically. Start the server again and
   scan the new QR, or set a fixed IP address for the computer in the router.

Q: Does the program work on Linux or Mac?
A: The window and the server do, but "Fix Firewall", drive letters and the
   sleep block are meant for Windows. Windows 10/11 is recommended.

Q: Does the program start together with Windows?
A: No. The option "Start the server automatically when the program starts"
   starts the server when you open the program. To make the program start
   with Windows, put a shortcut to the .exe in the Startup folder
   (Win+R -> shell:startup).

Q: Where does the program store its settings and how do I reset them?
A: In the file .lan_file_server.json in your user folder.
   Delete that file to restore the defaults.

Q: How do I uninstall the program?
A: Delete the .exe file and (optionally) the settings file from the
   previous answer. The Firewall rule "LAN File Server" can be removed in
   Windows Firewall.

Q: Why is the .exe file big or slow to start?
A: The --onefile mode unpacks itself on every start. Use --onedir
   (faster start, but many files in the folder).

NOTE: .mkv and .avi videos may not play in the phone browser (it is a
browser limitation) - then use the download button.

----------------------------------------------------------------------
Creator: IG: @noitalianbrainrot
"""


# ==========================================================================
#  SPLASH SCREEN
# ==========================================================================

class Splash:
    def __init__(self, root, accent, done):
        self.done = done
        w = tk.Toplevel(root)
        self.w = w
        w.overrideredirect(True)
        w.configure(bg="#0b1220")
        W, H = 520, 300
        self.W = W
        x = (w.winfo_screenwidth() - W) // 2
        y = (w.winfo_screenheight() - H) // 2
        w.geometry("%dx%d+%d+%d" % (W, H, x, y))
        try:
            w.attributes("-topmost", True)
        except tk.TclError:
            pass
        c = tk.Canvas(w, width=W, height=H, bg="#0b1220", highlightthickness=0)
        c.pack()
        self.c = c
        c.create_rectangle(0, 0, W, 6, fill=accent, outline="")
        c.create_text(W // 2, 95, text="📁", font=("Segoe UI Emoji", 46), fill="#ffffff")
        c.create_text(W // 2, 170, text="Private File & Media Server",
                      font=("Segoe UI", 18, "bold"), fill="#e8eefc")
        c.create_text(W // 2, 200, text="Your files and videos on your phone – over Wi-Fi, no internet",
                      font=("Segoe UI", 10), fill="#8fa0c0")
        c.create_rectangle(80, 240, W - 80, 248, fill="#1c2a42", outline="")
        self.bar = c.create_rectangle(80, 240, 80, 248, fill=accent, outline="")
        self.msg = c.create_text(W // 2, 270, text="", font=("Segoe UI", 9), fill="#8fa0c0")
        c.create_text(W - 14, H - 12, text="v" + VERSION, anchor="e", font=("Segoe UI", 8), fill="#4b5b7a")
        c.create_text(14, H - 12, text="IG: @noitalianbrainrot", anchor="w", font=("Segoe UI", 8), fill="#4b5b7a")
        self.steps = ["Loading settings…", "Detecting network…", "Preparing server…", "Ready!"]
        self.step = 0
        self.tick()

    def tick(self):
        self.step += 1
        n = 40
        frac = min(1.0, self.step / float(n))
        self.c.coords(self.bar, 80, 240, 80 + (self.W - 160) * frac, 248)
        idx = min(len(self.steps) - 1, int(frac * len(self.steps)))
        self.c.itemconfigure(self.msg, text=self.steps[idx])
        if self.step >= n:
            self.w.after(250, self.finish)
        else:
            self.w.after(35, self.tick)

    def finish(self):
        self.w.destroy()
        self.done()


# ==========================================================================
#  PROGRAM WINDOW
# ==========================================================================

class App:
    def __init__(self, root):
        self.root = root
        root.title(APP_NAME)
        root.geometry("1000x810")
        root.minsize(960, 770)

        self.cfg = load_config()
        c = self.cfg
        self.logq = queue.Queue()
        self.share = None
        self.httpd = None
        self.thread = None
        self.qr_img = None
        self.running = False
        self.ips = get_local_ips()
        self.style = ttk.Style(root)
        self.built = False
        self.acc = "#3b82f6"
        self.P = PALETTES["dark"]

        self.mode = tk.StringVar(value=c["mode"])
        self.folder = tk.StringVar(value=c["folder"])
        self.updir = tk.StringVar(value=c["upload"])
        self.port = tk.StringVar(value=str(c["port"]))
        self.pin_in = tk.StringVar(value=str(c["pin"]))
        self.allow_up = tk.BooleanVar(value=bool(c["allow_upload"]))
        self.allow_man = tk.BooleanVar(value=bool(c["allow_manage"]))
        self.approval = tk.BooleanVar(value=bool(c["approval"]))
        self.qr_pin = tk.BooleanVar(value=bool(c["qr_pin"]))
        self.awake = tk.BooleanVar(value=bool(c["awake"]))
        self.autostart = tk.BooleanVar(value=bool(c["autostart"]))
        self.theme = tk.StringVar(value="Light" if c["theme"] == "light" else "Dark")
        self.accent = tk.StringVar(value=c["accent"] if c["accent"] in ACCENTS else "Blue")
        self.ip_var = tk.StringVar(value=self.ips[0])
        self.url_var = tk.StringVar(value="")
        self.alt_var = tk.StringVar(value="")
        self.pin_var = tk.StringVar(value="------")
        self.status_var = tk.StringVar(value="Server stopped")
        self.clients_var = tk.StringVar(value="Active devices: 0")
        self.stats_var = tk.StringVar(value="")

        self.last_t = time.time()
        self.last_out = 0
        self.last_in = 0
        self.speed = (0.0, 0.0)
        self.tick = 0
        self.seen_clip = 0

        self.apply_theme()
        self.build_ui()
        self.built = True
        self.apply_theme()
        root.protocol("WM_DELETE_WINDOW", self.on_close)
        self.poll()

    # ---------- theme ----------
    def theme_key(self):
        return "light" if self.theme.get() == "Light" else "dark"

    def apply_theme(self):
        P = PALETTES[self.theme_key()]
        acc = ACCENTS.get(self.accent.get(), "#3b82f6")
        self.P, self.acc = P, acc
        st = self.style
        try:
            st.theme_use("clam")
        except tk.TclError:
            pass
        self.root.configure(bg=P["bg"])
        st.configure(".", background=P["bg"], foreground=P["fg"], fieldbackground=P["entry"],
                     bordercolor=P["line"], lightcolor=P["line"], darkcolor=P["line"],
                     troughcolor=P["card2"], focuscolor=P["bg"], font=("Segoe UI", 10))
        st.configure("TFrame", background=P["bg"])
        st.configure("Card.TFrame", background=P["card"])
        st.configure("TLabel", background=P["bg"], foreground=P["fg"])
        st.configure("Card.TLabel", background=P["card"], foreground=P["fg"])
        st.configure("Dim.TLabel", background=P["card"], foreground=P["dim"])
        st.configure("Pin.TLabel", background=P["card"], foreground=acc, font=("Consolas", 30, "bold"))
        st.configure("Stat.TLabel", background=P["card"], foreground=P["dim"], font=("Segoe UI", 9))
        st.configure("TLabelframe", background=P["card"], bordercolor=P["line"])
        st.configure("TLabelframe.Label", background=P["card"], foreground=acc, font=("Segoe UI", 10, "bold"))
        for w in ("TCheckbutton", "TRadiobutton"):
            st.configure(w, background=P["card"], foreground=P["fg"])
            st.map(w, background=[("active", P["card"])], foreground=[("active", P["fg"])])
        st.configure("TButton", background=P["card2"], foreground=P["fg"], padding=(10, 5), borderwidth=1)
        st.map("TButton", background=[("active", P["line"]), ("disabled", P["card"])],
               foreground=[("disabled", P["dim"])])
        st.configure("Accent.TButton", background=acc, foreground="#ffffff",
                     font=("Segoe UI", 12, "bold"), padding=(10, 11))
        st.map("Accent.TButton", background=[("active", acc)])
        st.configure("Stop.TButton", background="#ef4444", foreground="#ffffff",
                     font=("Segoe UI", 12, "bold"), padding=(10, 11))
        st.map("Stop.TButton", background=[("active", "#dc2626")])
        st.configure("TEntry", fieldbackground=P["entry"], foreground=P["fg"], insertcolor=P["fg"])
        st.configure("TSpinbox", fieldbackground=P["entry"], foreground=P["fg"], arrowcolor=P["fg"])
        st.configure("TCombobox", fieldbackground=P["entry"], foreground=P["fg"], arrowcolor=P["fg"],
                     background=P["card2"])
        st.map("TCombobox", fieldbackground=[("readonly", P["entry"])], foreground=[("readonly", P["fg"])],
               selectbackground=[("readonly", P["entry"])], selectforeground=[("readonly", P["fg"])])
        st.configure("TNotebook", background=P["bg"], borderwidth=0)
        st.configure("TNotebook.Tab", background=P["card2"], foreground=P["dim"], padding=(16, 8))
        st.map("TNotebook.Tab", background=[("selected", P["card"])], foreground=[("selected", acc)])
        st.configure("Treeview", background=P["card"], fieldbackground=P["card"], foreground=P["fg"],
                     rowheight=28, borderwidth=0)
        st.configure("Treeview.Heading", background=P["card2"], foreground=P["fg"], relief="flat",
                     font=("Segoe UI", 10, "bold"))
        st.map("Treeview", background=[("selected", acc)], foreground=[("selected", "#ffffff")])
        st.configure("Vertical.TScrollbar", background=P["card2"], troughcolor=P["bg"], arrowcolor=P["fg"])
        if self.built:
            self.hdr.configure(bg=acc)
            self.hdr_t.configure(bg=acc)
            self.footer.configure(bg=P["bg"], fg=P["dim"])
            for t in (self.log, self.clip_text, self.help_text):
                t.configure(bg=P["entry"], fg=P["fg"], insertbackground=P["fg"],
                            highlightbackground=P["line"], selectbackground=acc)
            if self.running:
                self.btn.configure(style="Stop.TButton")

    # ---------- widget helpers ----------
    def L(self, parent, text="", **kw):
        return ttk.Label(parent, text=text, style="Card.TLabel", **kw)

    def D(self, parent, text="", **kw):
        return ttk.Label(parent, text=text, style="Dim.TLabel", **kw)

    def F(self, parent):
        return ttk.Frame(parent, style="Card.TFrame")

    # ---------- window layout ----------
    def build_ui(self):
        r = self.root
        self.hdr = tk.Frame(r)
        self.hdr.pack(fill="x")
        self.hdr_t = tk.Label(self.hdr, text="📁  Private File & Media Server",
                              font=("Segoe UI", 17, "bold"), fg="#ffffff", anchor="w")
        self.hdr_t.pack(side="left", padx=16, pady=12)
        self.pill = tk.Label(self.hdr, text="●  STOPPED", font=("Segoe UI", 10, "bold"),
                             fg="#ffffff", bg="#64748b", padx=12, pady=4)
        self.pill.pack(side="right", padx=16)

        self.footer = tk.Label(r, text=CREDIT, font=("Segoe UI", 9), pady=4)
        self.footer.pack(side="bottom", fill="x")

        self.nb = ttk.Notebook(r)
        self.nb.pack(fill="both", expand=True, padx=12, pady=(10, 4))
        self.build_tab_server()
        self.build_tab_devices()
        self.build_tab_clip()
        self.build_tab_log()
        self.build_tab_help()
        self.nb.bind("<<NotebookTabChanged>>", self.on_tab)
        self.update_mode()

    def build_tab_server(self):
        page = ttk.Frame(self.nb, padding=10)
        self.nb.add(page, text="  🖥  Server  ")
        left = ttk.Frame(page)
        left.pack(side="left", fill="y")
        right = ttk.Frame(page)
        right.pack(side="left", fill="both", expand=True, padx=(12, 0))

        # ----- left column: start + connection -----
        self.btn = ttk.Button(left, text="▶  START SERVER", style="Accent.TButton", command=self.toggle)
        self.btn.pack(fill="x", pady=(0, 10))

        conn = ttk.LabelFrame(left, text=" Connect from phone ", padding=10)
        conn.pack(fill="x")
        self.qr_label = tk.Label(conn, text="QR code will appear\nafter the server starts",
                                 width=30, height=13, bg="#ffffff", fg="#64748b", font=("Segoe UI", 10))
        self.qr_label.pack(pady=(0, 8))
        uf = self.F(conn)
        uf.pack(fill="x")
        ttk.Entry(uf, textvariable=self.url_var, state="readonly", width=26).pack(side="left", fill="x", expand=True)
        ttk.Button(uf, text="Copy", width=7, command=self.copy_url).pack(side="left", padx=(6, 0))
        self.D(conn, textvariable=self.alt_var).pack(anchor="w", pady=(4, 0))
        self.D(conn, "PIN:").pack(anchor="w", pady=(6, 0))
        pf = self.F(conn)
        pf.pack(fill="x")
        ttk.Label(pf, textvariable=self.pin_var, style="Pin.TLabel").pack(side="left")
        bf = self.F(pf)
        bf.pack(side="right")
        ttk.Button(bf, text="New PIN", command=self.new_pin).pack(fill="x")
        ttk.Button(bf, text="Open on PC", command=self.open_local).pack(fill="x", pady=(4, 0))
        self.L(conn, textvariable=self.status_var, font=("Segoe UI", 10, "bold")).pack(anchor="w", pady=(6, 0))
        self.L(conn, textvariable=self.clients_var).pack(anchor="w")
        ttk.Label(conn, textvariable=self.stats_var, style="Stat.TLabel", justify="left").pack(anchor="w", pady=(2, 0))

        # ----- right column: settings -----
        sf = ttk.LabelFrame(right, text=" What to share ", padding=8)
        sf.pack(fill="x")
        sf.columnconfigure(1, weight=1)
        r1 = self.F(sf)
        r1.grid(row=0, column=0, columnspan=3, sticky="w", pady=2)
        ttk.Radiobutton(r1, text="Whole computer (all drives)", variable=self.mode, value="all",
                        command=self.update_mode).pack(side="left", padx=(0, 14))
        ttk.Radiobutton(r1, text="Selected folder only", variable=self.mode, value="folder",
                        command=self.update_mode).pack(side="left")
        self.L(sf, "Folder:").grid(row=1, column=0, sticky="w", pady=3)
        self.folder_entry = ttk.Entry(sf, textvariable=self.folder)
        self.folder_entry.grid(row=1, column=1, sticky="ew", padx=6, pady=3)
        self.folder_btn = ttk.Button(sf, text="Choose…", command=self.pick_folder)
        self.folder_btn.grid(row=1, column=2, pady=3)
        self.L(sf, "Save from phone:").grid(row=2, column=0, sticky="w", pady=3)
        ttk.Entry(sf, textvariable=self.updir).grid(row=2, column=1, sticky="ew", padx=6, pady=3)
        b2 = self.F(sf)
        b2.grid(row=2, column=2, pady=3)
        ttk.Button(b2, text="Choose…", command=self.pick_updir).pack(side="left")
        ttk.Button(b2, text="Open", command=lambda: open_folder(self.updir.get())).pack(side="left", padx=(4, 0))

        sec = ttk.LabelFrame(right, text=" Security and permissions ", padding=8)
        sec.pack(fill="x", pady=(8, 0))
        pr = self.F(sec)
        pr.pack(fill="x", pady=(0, 4))
        self.L(pr, "Custom PIN (4–8 digits, empty = random):").pack(side="left")
        self.pin_entry = ttk.Entry(pr, textvariable=self.pin_in, width=10)
        self.pin_entry.pack(side="left", padx=8)
        ttk.Button(pr, text="Random", command=lambda: self.pin_in.set("%06d" % secrets.randbelow(10 ** 6))).pack(side="left")
        ttk.Checkbutton(sec, text="Allow uploading files from the phone to the computer",
                        variable=self.allow_up).pack(anchor="w", pady=1)
        ttk.Checkbutton(sec, text="Allow file management from the phone (delete, rename, new folder)",
                        variable=self.allow_man).pack(anchor="w", pady=1)
        ttk.Checkbutton(sec, text="Require approval of every new device on the computer",
                        variable=self.approval).pack(anchor="w", pady=1)
        ttk.Checkbutton(sec, text="QR code contains the PIN (one-scan login)",
                        variable=self.qr_pin, command=self.refresh_qr).pack(anchor="w", pady=1)

        net = ttk.LabelFrame(right, text=" Network and appearance ", padding=8)
        net.pack(fill="x", pady=(8, 0))
        n1 = self.F(net)
        n1.pack(fill="x", pady=2)
        self.L(n1, "Port:").pack(side="left")
        self.port_entry = ttk.Spinbox(n1, from_=1024, to=65535, width=7, textvariable=self.port)
        self.port_entry.pack(side="left", padx=(6, 14))
        self.L(n1, "IP address:").pack(side="left")
        self.ip_combo = ttk.Combobox(n1, textvariable=self.ip_var, values=self.ips, width=16, state="readonly")
        self.ip_combo.pack(side="left", padx=(6, 14))
        self.ip_combo.bind("<<ComboboxSelected>>", lambda e: self.refresh_qr())
        ttk.Button(n1, text="🛡 Fix Firewall", command=self.fix_firewall).pack(side="left")
        n2 = self.F(net)
        n2.pack(fill="x", pady=(6, 2))
        self.L(n2, "Theme:").pack(side="left")
        cb = ttk.Combobox(n2, textvariable=self.theme, values=("Dark", "Light"), width=8, state="readonly")
        cb.pack(side="left", padx=(6, 14))
        cb.bind("<<ComboboxSelected>>", lambda e: self.apply_theme())
        self.L(n2, "Color:").pack(side="left")
        ca = ttk.Combobox(n2, textvariable=self.accent, values=list(ACCENTS.keys()), width=13, state="readonly")
        ca.pack(side="left", padx=6)
        ca.bind("<<ComboboxSelected>>", lambda e: self.apply_theme())
        self.D(n2, "(the color also applies to the phone app)").pack(side="left", padx=6)
        ttk.Checkbutton(net, text="Keep the computer awake while the server runs",
                        variable=self.awake).pack(anchor="w", pady=(6, 0))
        ttk.Checkbutton(net, text="Start the server automatically when the program starts",
                        variable=self.autostart).pack(anchor="w")

    def build_tab_devices(self):
        page = ttk.Frame(self.nb, padding=10)
        self.nb.add(page, text="  📱  Devices  ")
        ttk.Label(page, text="Devices connected to the server. Select a row to log out or block a device."
                  ).pack(anchor="w", pady=(0, 6))
        cols = ("dev", "ip", "st", "act", "down", "up")
        self.tree = ttk.Treeview(page, columns=cols, show="headings", selectmode="extended")
        for cid, title, w in (("dev", "Device", 280), ("ip", "IP address", 120), ("st", "Status", 90),
                              ("act", "Activity", 100), ("down", "Downloaded", 80), ("up", "Uploaded", 80)):
            self.tree.heading(cid, text=title)
            self.tree.column(cid, width=w, anchor="w")
        self.tree.pack(fill="both", expand=True)
        bf = ttk.Frame(page)
        bf.pack(fill="x", pady=(8, 0))
        ttk.Button(bf, text="Log out selected", command=self.kick_selected).pack(side="left")
        ttk.Button(bf, text="Block IP of selected",
                   command=lambda: self.kick_selected(True)).pack(side="left", padx=6)
        ttk.Button(bf, text="Unblock all IPs", command=self.unblock_all).pack(side="left")
        ttk.Button(bf, text="Log out all", command=self.kick_all).pack(side="right")

    def build_tab_clip(self):
        page = ttk.Frame(self.nb, padding=10)
        self.clip_page = page
        self.nb.add(page, text="  📋  Clipboard  ")
        ttk.Label(page, text="Shared clipboard: send text or a link to the phone. "
                             "Text sent from the phone will appear here."
                  ).pack(anchor="w", pady=(0, 6))
        self.clip_text = tk.Text(page, height=12, wrap="word", font=("Segoe UI", 11), relief="flat",
                                 highlightthickness=1, padx=8, pady=8)
        self.clip_text.pack(fill="both", expand=True)
        bf = ttk.Frame(page)
        bf.pack(fill="x", pady=(8, 0))
        ttk.Button(bf, text="⬇ Send to phone", command=self.clip_send).pack(side="left")
        ttk.Button(bf, text="Paste from Windows clipboard", command=self.clip_paste).pack(side="left", padx=6)
        ttk.Button(bf, text="Copy to Windows clipboard", command=self.clip_copy).pack(side="left")
        ttk.Button(bf, text="Clear", command=lambda: self.clip_text.delete("1.0", "end")).pack(side="right")

    def build_tab_log(self):
        page = ttk.Frame(self.nb, padding=10)
        self.nb.add(page, text="  📜  Log  ")
        self.log = tk.Text(page, state="disabled", wrap="none", font=("Consolas", 9), relief="flat",
                           highlightthickness=1)
        sb = ttk.Scrollbar(page, command=self.log.yview)
        self.log.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.log.pack(side="left", fill="both", expand=True)

    def build_tab_help(self):
        page = ttk.Frame(self.nb, padding=10)
        self.nb.add(page, text="  ❓  Help  ")
        self.help_text = tk.Text(page, wrap="word", font=("Segoe UI", 10), relief="flat",
                                 highlightthickness=1, padx=10, pady=10)
        self.help_text.insert("1.0", HELP_TEXT)
        self.help_text.configure(state="disabled")
        sb = ttk.Scrollbar(page, command=self.help_text.yview)
        self.help_text.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.help_text.pack(side="left", fill="both", expand=True)

    def on_tab(self, event=None):
        try:
            if self.nb.index("current") == self.nb.index(self.clip_page):
                self.nb.tab(self.clip_page, text="  📋  Clipboard  ")
        except tk.TclError:
            pass

    # ---------- settings ----------
    def update_mode(self):
        st = "normal" if self.mode.get() == "folder" else "disabled"
        self.folder_entry.configure(state=st)
        self.folder_btn.configure(state=st)

    def pick_folder(self):
        d = filedialog.askdirectory(title="Choose the folder to share",
                                    initialdir=self.folder.get() or os.path.expanduser("~"))
        if d:
            self.folder.set(os.path.normpath(d))

    def pick_updir(self):
        d = filedialog.askdirectory(title="Where to save files from the phone",
                                    initialdir=os.path.expanduser("~"))
        if d:
            self.updir.set(os.path.normpath(d))

    def copy_url(self):
        if self.url_var.get():
            self.root.clipboard_clear()
            self.root.clipboard_append(self.url_var.get())
            self.add_log("Address copied to the clipboard.")

    def open_local(self):
        if not (self.running and self.share):
            messagebox.showinfo(APP_NAME, "Start the server first.")
            return
        webbrowser.open("http://127.0.0.1:%s/login?pin=%s" % (self.port.get(), self.share.pin))

    def add_log(self, msg):
        self.logq.put("[%s] %s" % (time.strftime("%H:%M:%S"), msg))

    def set_controls(self, enabled):
        st = "normal" if enabled else "disabled"
        self.port_entry.configure(state=st)
        self.pin_entry.configure(state=st)

    def fix_firewall(self):
        if os.name != "nt":
            messagebox.showinfo(APP_NAME, "This function works only on Windows.")
            return
        try:
            port = int(self.port.get())
        except ValueError:
            port = 8080
        last = min(port + 19, 65535)
        rule = "LAN File Server"
        args = ('/c netsh advfirewall firewall delete rule name="%s" >nul 2>&1 & '
                'netsh advfirewall firewall add rule name="%s" dir=in action=allow protocol=TCP '
                'localport=%d-%d profile=private,domain') % (rule, rule, port, last)
        try:
            import ctypes
            res = ctypes.windll.shell32.ShellExecuteW(None, "runas", "cmd.exe", args, None, 0)
            if res > 32:
                self.add_log("Added a Firewall rule for ports %d-%d (private network)." % (port, last))
                messagebox.showinfo(APP_NAME,
                                    "Did you approve the UAC window? The rule will be added in the background.\n\n"
                                    "Remember: the Wi-Fi network must be set to the “Private” type in Windows.")
            else:
                messagebox.showwarning(APP_NAME, "Administrator permission was not granted.")
        except Exception as e:
            messagebox.showerror(APP_NAME, "Could not add the rule:\n%s" % e)

    # ---------- start / stop ----------
    def toggle(self):
        if self.running:
            self.stop()
        else:
            self.start()

    def start(self):
        mode = self.mode.get()
        folder = self.folder.get().strip()
        if mode == "folder" and not os.path.isdir(folder):
            messagebox.showerror(APP_NAME, "The selected folder to share does not exist.")
            return
        updir = self.updir.get().strip()
        if not updir:
            messagebox.showerror(APP_NAME, "Enter the folder for files saved from the phone.")
            return
        try:
            os.makedirs(updir, exist_ok=True)
        except OSError as e:
            messagebox.showerror(APP_NAME, "Cannot create the save folder:\n%s" % e)
            return
        try:
            port = int(self.port.get())
            if not 1024 <= port <= 65535:
                raise ValueError
        except ValueError:
            messagebox.showerror(APP_NAME, "The port must be a number from 1024 to 65535.")
            return
        pin = self.pin_in.get().strip()
        if pin and not (pin.isdigit() and 4 <= len(pin) <= 8):
            messagebox.showerror(APP_NAME, "The PIN must consist of 4–8 digits (or leave the field empty).")
            return
        if not pin:
            pin = "%06d" % secrets.randbelow(10 ** 6)
        if mode == "all":
            if not messagebox.askyesno(
                    APP_NAME,
                    "Sharing the WHOLE computer was selected.\n\n"
                    "Anyone who knows the PIN and is on your network will be able to browse "
                    "and download all files from the drives.\n\nContinue?"):
                return
        if self.allow_man.get():
            if not messagebox.askyesno(
                    APP_NAME,
                    "File management from the phone is enabled.\n\n"
                    "A logged-in device will be able to DELETE and rename files.\n\nContinue?"):
                return

        share = Share(mode, folder, updir, self.logq, pin, ACCENTS.get(self.accent.get(), "#3b82f6"),
                      self.allow_up.get(), self.allow_man.get(), self.approval.get())
        httpd = None
        last_err = None
        for p in range(port, port + 20):
            try:
                httpd = LanServer(("0.0.0.0", p), Handler)
                port = p
                break
            except OSError as e:
                last_err = e
        if httpd is None:
            messagebox.showerror(APP_NAME, "Cannot start the server on port %d:\n%s" % (port, last_err))
            return

        httpd.share = share
        self.share, self.httpd = share, httpd
        self.port.set(str(port))
        self.thread = threading.Thread(target=httpd.serve_forever, kwargs={"poll_interval": 0.3}, daemon=True)
        self.thread.start()
        self.running = True
        self.last_t, self.last_out, self.last_in, self.seen_clip = time.time(), 0, 0, 0
        if self.awake.get():
            set_awake(True)

        self.btn.configure(text="■  STOP SERVER", style="Stop.TButton")
        self.pill.configure(text="●  RUNNING", bg="#16a34a")
        self.set_controls(False)
        self.status_var.set("● Server running")
        self.pin_var.set(share.pin)
        self.refresh_qr()
        self.add_log("Server started on port %d." % port)
        self.add_log("Shared: %s" % ("whole computer" if mode == "all" else folder))
        self.add_log("Files from the phone go to: %s" % updir)
        self.add_log("If the phone does not connect: click “Fix Firewall” or allow it in the Windows window.")
        self.save()

    def stop(self):
        sh = self.share
        if sh:
            sh.stopped = True
            sh.sessions.clear()
        try:
            if self.httpd:
                self.httpd.shutdown()
                self.httpd.server_close()
        except Exception:
            pass
        set_awake(False)
        self.httpd = None
        self.share = None
        self.running = False
        self.btn.configure(text="▶  START SERVER", style="Accent.TButton")
        self.pill.configure(text="●  STOPPED", bg="#64748b")
        self.set_controls(True)
        self.status_var.set("Server stopped")
        self.url_var.set("")
        self.alt_var.set("")
        self.pin_var.set("------")
        self.clients_var.set("Active devices: 0")
        self.stats_var.set("")
        self.qr_label.configure(image="", text="QR code will appear\nafter the server starts",
                                width=30, height=13)
        self.qr_img = None
        self.refresh_devices()
        self.add_log("Server stopped.")

    def refresh_qr(self):
        if not self.running or not self.share:
            return
        port = self.port.get()
        base = "http://%s:%s" % (self.ip_var.get(), port)
        self.url_var.set(base)
        self.alt_var.set("or: http://%s:%s" % (socket.gethostname(), port))
        url = base + "/login" + (("?pin=" + self.share.pin) if self.qr_pin.get() else "")
        img = make_qr_photo(url)
        if img is not None:
            self.qr_img = img  # the reference must be kept
            self.qr_label.configure(image=img, text="", width=img.width(), height=img.height())
        else:
            self.qr_label.configure(image="", width=30, height=13,
                                    text="The 'segno' library is missing\n(QR code unavailable)\n\nEnter the address\nmanually on the phone.")

    def new_pin(self):
        if not self.running or not self.share:
            return
        if not messagebox.askyesno(APP_NAME, "Generate a new PIN and log out all devices?"):
            return
        sh = self.share
        sh.pin = "%06d" % secrets.randbelow(10 ** 6)
        sh.sessions.clear()
        self.pin_var.set(sh.pin)
        self.refresh_qr()
        self.add_log("A new PIN was generated. All devices were logged out.")

    # ---------- devices ----------
    def refresh_devices(self):
        sel = self.tree.selection()
        self.tree.delete(*self.tree.get_children())
        sh = self.share
        if not sh:
            return
        now = time.time()
        for s in sorted(list(sh.sessions.values()), key=lambda x: -x.created):
            ago = int(now - s.last)
            if ago < 10:
                act = "now"
            elif ago < 90:
                act = "%d s ago" % ago
            elif ago < 5400:
                act = "%d min ago" % (ago // 60)
            else:
                act = "%d h ago" % (ago // 3600)
            status = {"ok": "active", "pending": "waiting", "denied": "rejected"}.get(s.state, s.state)
            self.tree.insert("", "end", iid=s.sid,
                             values=(s.device, s.ip, status, act, fmt_size(s.down), fmt_size(s.up)))
        for sid in sel:
            if self.tree.exists(sid):
                self.tree.selection_add(sid)

    def kick_selected(self, block=False):
        sh = self.share
        if not sh:
            return
        for sid in self.tree.selection():
            s = sh.sessions.pop(sid, None)
            if s:
                self.add_log("Logged out device: %s (%s)" % (s.device, s.ip))
                if block:
                    sh.blocked.add(s.ip)
                    for k in [k for k, v in list(sh.sessions.items()) if v.ip == s.ip]:
                        sh.sessions.pop(k, None)
                    self.add_log("Blocked IP address: %s" % s.ip)
        self.refresh_devices()

    def kick_all(self):
        if self.share:
            self.share.sessions.clear()
            self.add_log("All devices logged out.")
            self.refresh_devices()

    def unblock_all(self):
        if self.share:
            self.share.blocked.clear()
            self.add_log("All IP addresses unblocked.")

    def check_pending(self, sh):
        for s in list(sh.sessions.values()):
            if s.state != "pending":
                continue
            if time.time() - s.created > 120:
                s.state = "denied"
                continue
            if not s.asked:
                s.asked = True
                self.root.deiconify()
                self.root.lift()
                self.root.bell()
                ok = messagebox.askyesno(
                    APP_NAME, "A device wants to connect:\n\n%s\nIP address: %s\n\nAllow access?"
                    % (s.device, s.ip), parent=self.root)
                if s.state == "pending":
                    s.state = "ok" if ok else "denied"
                self.add_log("%s device: %s (%s)" % ("Approved" if ok else "Rejected", s.device, s.ip))
                return

    # ---------- clipboard ----------
    def clip_send(self):
        sh = self.share
        if not sh:
            messagebox.showinfo(APP_NAME, "Start the server first.")
            return
        sh.clip = self.clip_text.get("1.0", "end-1c")
        sh.clip_ver += 1
        sh.clip_from = "pc"
        self.seen_clip = sh.clip_ver
        self.add_log("Text from the clipboard sent to phones (%d characters)." % len(sh.clip))

    def clip_paste(self):
        try:
            txt = self.root.clipboard_get()
        except tk.TclError:
            txt = ""
        self.clip_text.delete("1.0", "end")
        self.clip_text.insert("1.0", txt)

    def clip_copy(self):
        self.root.clipboard_clear()
        self.root.clipboard_append(self.clip_text.get("1.0", "end-1c"))
        self.add_log("Text copied to the Windows clipboard.")

    # ---------- refresh loop ----------
    def drain_log(self):
        lines = []
        try:
            while True:
                lines.append(self.logq.get_nowait())
        except queue.Empty:
            pass
        if lines:
            self.log.configure(state="normal")
            self.log.insert("end", "\n".join(lines) + "\n")
            total = int(self.log.index("end-1c").split(".")[0])
            if total > 800:
                self.log.delete("1.0", "%d.0" % (total - 600))
            self.log.see("end")
            self.log.configure(state="disabled")

    def poll(self):
        try:
            self.drain_log()
            sh = self.share
            if self.running and sh:
                now = time.time()
                self.clients_var.set("Active devices: %d" % sh.active_clients())
                dt = now - self.last_t
                if dt >= 1.0:
                    self.speed = ((sh.out_bytes - self.last_out) / dt, (sh.in_bytes - self.last_in) / dt)
                    self.last_t, self.last_out, self.last_in = now, sh.out_bytes, sh.in_bytes
                self.stats_var.set("↓ to phones: %s/s   ↑ from phones: %s/s\nTotal sent: %s  •  received: %s" % (
                    fmt_size(self.speed[0]), fmt_size(self.speed[1]),
                    fmt_size(sh.out_bytes), fmt_size(sh.in_bytes)))
                self.check_pending(sh)
                self.tick += 1
                if self.tick % 2 == 0:
                    self.refresh_devices()
                if sh.clip_ver != self.seen_clip:
                    self.seen_clip = sh.clip_ver
                    if sh.clip_from == "phone":
                        self.clip_text.delete("1.0", "end")
                        self.clip_text.insert("1.0", sh.clip)
                        self.add_log("Received text from the phone (Clipboard tab).")
                        if self.nb.index("current") != self.nb.index(self.clip_page):
                            self.nb.tab(self.clip_page, text="  📋  Clipboard ●  ")
        except Exception:
            pass
        finally:
            self.root.after(500, self.poll)

    def save(self):
        save_config({
            "mode": self.mode.get(), "folder": self.folder.get(), "upload": self.updir.get(),
            "port": int(self.port.get()) if self.port.get().isdigit() else 8080,
            "allow_upload": bool(self.allow_up.get()), "allow_manage": bool(self.allow_man.get()),
            "approval": bool(self.approval.get()), "qr_pin": bool(self.qr_pin.get()),
            "awake": bool(self.awake.get()), "autostart": bool(self.autostart.get()),
            "pin": self.pin_in.get().strip(), "theme": self.theme_key(),
            "accent": self.accent.get(),
        })

    def after_start(self):
        if self.autostart.get():
            self.start()

    def on_close(self):
        if self.running:
            if not messagebox.askyesno(APP_NAME, "The server is running. Stop it and close the program?"):
                return
            self.stop()
        self.save()
        self.root.destroy()


def main():
    # --- HIDING THE CMD WINDOW ---
    # (with a --noconsole build there is nothing to hide; during tests
    #  via "py file_server_EN.py" this block also hides your CMD window -
    #  you can comment this block out while testing)
    if os.name == "nt":
        try:
            import ctypes
            hwnd = ctypes.windll.kernel32.GetConsoleWindow()
            if hwnd:
                ctypes.windll.user32.ShowWindow(hwnd, 0)   # 0 = hide
        except Exception:
            pass
    # --------------------------
    if os.name == "nt":
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)   # sharp window on HiDPI screens
        except Exception:
            pass
    root = tk.Tk()
    root.withdraw()
    app = App(root)

    def ready():
        root.deiconify()
        root.lift()
        app.after_start()

    Splash(root, app.acc, ready)
    root.mainloop()


if __name__ == "__main__":
    main()


# ==========================================================================
#  Creator: IG: @noitalianbrainrot
# ==========================================================================
