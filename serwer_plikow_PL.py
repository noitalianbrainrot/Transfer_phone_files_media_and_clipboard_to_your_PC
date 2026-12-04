# -*- coding: utf-8 -*-
"""
==========================================================================
 PRYWATNY SERWER PLIKÓW I MEDIÓW (LAN)  -  wersja 2.2
==========================================================================
 Program z oknem na PC, który uruchamia lokalny serwer WWW z kodem QR.
 Skanujesz kod telefonem i dostajesz nowoczesną aplikację w przeglądarce:
 przeglądanie dysków, galeria zdjęć, streaming filmów i muzyki, wysyłanie
 plików z telefonu na PC (także "wszystko z galerii"), pobieranie ZIP,
 wspólny schowek i więcej.

--------------------------------------------------------------------------
 UWAGA - PRZECZYTAJ PRZED PIERWSZYM URUCHOMIENIEM
--------------------------------------------------------------------------
 Ten plik .py wymaga Pythona. Jeśli chcesz z niego zrobić .exe, musisz
 mieć na swoim komputerze (tylko do budowania) Pythona + 2 biblioteki.

 Program SAM SPRAWDZA przy starcie (gdy uruchamiasz go jako .py), czy masz:
   - Pythona 3.9 lub nowszego,
   - moduł Tcl/Tk (tkinter) - okno programu,
   - bibliotekę segno (kod QR),
   - bibliotekę pyinstaller (potrzebna TYLKO do zrobienia pliku .exe).
 Jeśli czegoś brakuje, wyświetli ostrzeżenie i zaproponuje automatyczną
 instalację bibliotek. Jeśli NIE masz Pythona w ogóle, ten plik nie ruszy -
 zainstaluj najpierw Pythona (krok 1 poniżej).

--------------------------------------------------------------------------
 CO TRZEBA ZAINSTALOWAĆ (tylko na komputerze, na którym budujesz .exe)
--------------------------------------------------------------------------
 1) Python 3.9 lub nowszy  ->  https://www.python.org/downloads/
      - instalator zawiera Tcl/Tk (okno programu), zostaw domyślne opcje,
      - zaznaczenie "Add Python to PATH" NIE jest wymagane
        (wystarczy uruchamiać komendy przez "py -m ...").

 2) Dwie biblioteki (wpisz w CMD / PowerShell):
        py -m pip install segno pyinstaller
      - segno       = generowanie kodu QR (czysty Python),
      - pyinstaller = zamiana .py na .exe.
      (Gdyby w gotowym .exe nie było kodu QR, dodaj do komendy
       PyInstallera:  --collect-all segno )

 3) Budowanie pliku .exe (w folderze z tym plikiem .py):
        py -m PyInstaller --onefile --noconsole --collect-all segno --name SerwerPlikow serwer_plikow_PL.py
      Gotowy plik znajdziesz w folderze "dist" (SerwerPlikow.exe).

 Cała reszta to biblioteka standardowa Pythona (nic więcej do instalacji).

--------------------------------------------------------------------------
 DLA ODBIORCY GOTOWEGO PLIKU .EXE
--------------------------------------------------------------------------
 - NIE potrzebuje Pythona, PATH ani żadnych bibliotek - wszystko jest
   spakowane w .exe przez PyInstaller. Wystarczy Windows 10/11.
 - Komputer i telefon muszą być w tej samej sieci Wi-Fi / LAN.
 - Przy pierwszym uruchomieniu Zapora Windows zapyta o dostęp do sieci:
   kliknij "Zezwól" (sieć prywatna). Można też użyć przycisku
   "Napraw Zaporę" w zakładce Serwer.
 - Wszystkie pytania i odpowiedzi (Q&A) są w zakładce "Pomoc".

 Twórca: IG: @noitalianbrainrot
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

# Przy budowaniu z --noconsole stdout/stderr nie istnieją
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w")

# ==========================================================================
#  SPRAWDZANIE WYMAGAŃ PRZED STARTEM (tylko gdy uruchamiasz jako .py)
# ==========================================================================
PRE = {
    "title": "Sprawdzanie wymagań",
    "old_py": "Wykryto Pythona %s.\n\nTen program wymaga Pythona 3.9 lub nowszego.\nPobierz go z: https://www.python.org/downloads/",
    "no_tk": "Brak modułu Tcl/Tk (tkinter) - bez niego nie powstanie okno programu.\n\nUruchom instalator Pythona ponownie -> Modify -> zaznacz \"tcl/tk and IDLE\".\nPobierz Pythona z: https://www.python.org/downloads/",
    "missing": "Brakuje bibliotek:\n\n%s\n\nZainstalować je teraz automatycznie?\n(wymagane połączenie z internetem)",
    "m_segno": " - segno (kod QR w programie)",
    "m_pyi": " - pyinstaller (potrzebny TYLKO do zrobienia pliku .exe)",
    "ok": "Zainstalowano pomyślnie:\n\n%s\n\nProgram uruchomi się teraz.",
    "fail": "Instalacja nie powiodła się.\n\nWpisz ręcznie w CMD:\n    py -m pip install segno pyinstaller\n\nSzczegóły błędu:\n%s",
}


def _box(text, kind="warn"):
    """Okno komunikatu (działa bez tkinter). kind: ask / warn / info."""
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
            kw["creationflags"] = 0x08000000   # bez migającego okna CMD
        r = subprocess.run([sys.executable, "-m", "pip", "install", "--disable-pip-version-check"] + list(pkgs),
                           stdin=subprocess.DEVNULL, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=900, **kw)
        return r.returncode == 0, (r.stdout + "\n" + r.stderr)[-600:]
    except Exception as e:
        return False, repr(e)


def preflight():
    if getattr(sys, "frozen", False):      # w gotowym .exe wszystko jest już w środku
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
    import segno  # generator kodów QR
except ImportError:
    segno = None

VERSION = "2.2"
APP_NAME = "Prywatny Serwer Plików i Mediów (LAN)"
CREDIT = "Twórca: IG: @noitalianbrainrot"
CONFIG_FILE = os.path.join(os.path.expanduser("~"), ".lan_serwer_plikow.json")

ACCENTS = {
    "Niebieski": "#3b82f6", "Zielony": "#10b981", "Fioletowy": "#8b5cf6",
    "Pomarańczowy": "#f97316", "Różowy": "#ec4899", "Turkusowy": "#06b6d4",
}
PALETTES = {
    "dark": dict(bg="#0f1626", card="#17223a", card2="#1e2b48", line="#2a3a5c",
                 fg="#e8eefc", dim="#8fa0c0", entry="#0c1322"),
    "light": dict(bg="#f1f5fb", card="#ffffff", card2="#e8eef9", line="#cfd8ea",
                  fg="#16203a", dim="#5f6f8f", entry="#ffffff"),
}

# Poprawne typy MIME (rejestr Windows bywa wadliwy)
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
#  STRONY HTML (serwowane na telefon)
# ==========================================================================

LOGIN_HTML = r"""<!DOCTYPE html>
<html lang="pl"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Logowanie</title>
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
<div class="logo">🔒</div><h1>Prywatny serwer plików</h1>
<p>Wpisz PIN widoczny w oknie programu na komputerze</p>
<input name="pin" inputmode="numeric" autocomplete="off" maxlength="8" placeholder="••••••" autofocus>
<button type="submit">Zaloguj</button>
<div class="err">__MSG__</div></form></body></html>"""

WAIT_HTML = r"""<!DOCTYPE html>
<html lang="pl"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Oczekiwanie</title>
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
<h1>Czekam na zatwierdzenie</h1>
<p>Zatwierdź to urządzenie w oknie programu na komputerze.</p></div>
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
<html lang="pl"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="apple-mobile-web-app-capable" content="yes">
<meta name="theme-color" content="__ACCENT__">
<title>Serwer plików</title>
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
<div class="ht"><b id="host">__HOST__</b><small>Prywatny serwer plików</small></div>
<button id="tbtn" class="ib">🌓</button></header>

<section class="tab" id="tab-files">
  <div class="crumbs" id="crumbs"></div>
  <div class="chips" id="places" hidden></div>
  <div class="tools">
    <input type="search" id="q" placeholder="Filtruj… (Enter = szukaj w podfolderach)" autocomplete="off" enterkeyhint="search">
    <select id="sort">
      <option value="name">Nazwa A → Z</option><option value="namer">Nazwa Z → A</option>
      <option value="new">Najnowsze</option><option value="old">Najstarsze</option>
      <option value="big">Największe</option><option value="small">Najmniejsze</option>
    </select>
    <button class="ib" id="vbtn">▦</button>
    <button class="ib" id="selbtn">☑</button>
    <button class="ib" id="mkbtn" hidden>📁＋</button>
  </div>
  <div class="cnt" id="cnt"></div>
  <main id="list" class="list"></main>
</section>

<section class="tab" id="tab-up" hidden>
  <div class="card"><h2>⬆ Wyślij na komputer</h2>
    <p id="updesc"></p>
    <label class="big" id="drop">📷 Prześlij wszystko z galerii
      <br><small style="font-weight:400;color:var(--dim)">w oknie wyboru zaznacz wszystkie zdjęcia i filmy</small>
      <input type="file" id="fgal" accept="image/*,video/*" multiple hidden></label>
    <label class="big" id="drop2" style="margin-top:10px;border-style:solid;font-size:15px;padding:18px 10px">📄 Wybierz inne pliki
      <input type="file" id="fi" multiple hidden></label>
    <label class="chk2" id="skipRow"><input type="checkbox" id="skipdup" checked>
      Pomijaj pliki, które już wcześniej wysłałem</label>
    <label class="chk2" id="hereRow" hidden><input type="checkbox" id="here">
      Zapisz w folderze, który aktualnie przeglądam</label>
    <div class="cnt" id="usum" style="padding:10px 0 0"></div>
    <div id="uq"></div>
  </div>
</section>

<section class="tab" id="tab-clip" hidden>
  <div class="card"><h2>📋 Wspólny schowek</h2>
    <p>Wpisz lub wklej tekst/link i wyślij na komputer. Tekst wysłany z komputera pojawi się tutaj sam.</p>
    <textarea id="ct" rows="9" placeholder="Tutaj wpisz tekst…"></textarea>
    <div class="row"><button class="btn" id="csend">⬆ Wyślij na komputer</button>
    <button class="btn gray" id="ccopy">Kopiuj</button><button class="btn gray" id="cclear">Wyczyść</button></div>
  </div>
</section>

<section class="tab" id="tab-info" hidden>
  <div class="card"><h2>ℹ️ Informacje</h2><div id="inf"></div></div>
  <div class="card"><h2>💽 Miejsce na dyskach</h2><div id="dsk"></div></div>
  <div class="card"><button class="btn red" id="lo" style="width:100%">Wyloguj to urządzenie</button></div>
  <p style="text-align:center;color:var(--dim);font-size:13px;margin:6px 0 16px">Twórca: IG: @noitalianbrainrot</p>
</section>

<div id="selbar" hidden>
  <div id="selcnt">0</div>
  <button class="btn gray" id="sall">Wszystko</button>
  <button class="btn" id="szip">⬇ ZIP</button>
  <button class="btn gray" id="sren" hidden>✏️</button>
  <button class="btn red" id="sdel" hidden>🗑</button>
  <button class="btn gray" id="sx">✕</button>
</div>

<nav>
  <button data-t="files" class="on"><b>📁</b>Pliki</button>
  <button data-t="up"><b>⬆️</b>Wyślij</button>
  <button data-t="clip"><b>📋</b>Schowek</button>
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
  if(r.status===401){location.href="/login";throw new Error("Wylogowano")}
  let d={};try{d=await r.json()}catch(e){}
  if(!r.ok)throw new Error(d.error||("Błąd HTTP "+r.status));
  return d;
}
function op(o){return api("/api/op",{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(o)})}

/* ---------- motyw ---------- */
function applyTheme(){let t=LS.get("theme","auto");
  if(t==="auto")t=matchMedia("(prefers-color-scheme: light)").matches?"light":"dark";
  document.documentElement.dataset.t=t}
$("#tbtn").onclick=()=>{LS.set("theme",document.documentElement.dataset.t==="dark"?"light":"dark");applyTheme()};
applyTheme();

/* ---------- zakładki ---------- */
let curTab="files";
function tab(n){curTab=n;
  $$("section.tab").forEach(s=>s.hidden=s.id!=="tab-"+n);
  $$("nav button").forEach(b=>b.classList.toggle("on",b.dataset.t===n));
  if(n==="info")loadInfo();if(n==="clip")clipLoad(true);
  if(n==="up")updUp();scrollTo(0,0)}
$$("nav button").forEach(b=>b.onclick=()=>tab(b.dataset.t));

/* ---------- pliki ---------- */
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
  const q=$("#q").value.trim();if(!q)return;toast("Szukam…");
  try{const d=await api("/api/search?p="+encodeURIComponent(cur)+"&q="+encodeURIComponent(q));
    entries=d.entries;sr=true;sel.clear();draw();updSel();
    toast(d.truncated?"Pokazano pierwsze "+d.entries.length+" wyników":"Znaleziono: "+d.entries.length);
  }catch(e){toast(e.message)}
}
function crumbs(){
  const c=$("#crumbs");c.textContent="";
  const h=el("a","","🏠 Start");h.onclick=()=>go("");c.append(h);
  let acc="";
  cur.split("/").filter(Boolean).forEach(part=>{
    acc=acc?acc+"/"+part:part;const p=acc;c.append(el("span","sep","›"));
    const a=el("a","",part);a.onclick=()=>go(p);c.append(a)});
  if(cur!==""){const z=el("button","btn gray zipb","⬇ ZIP folderu");
    z.onclick=()=>{location.href="/zip?p="+encodeURIComponent(cur)};c.append(z)}
}
function sorted(list){
  const m=sortv,a=list.slice();
  a.sort((x,y)=>{
    if(x.dir!==y.dir)return x.dir?-1:1;let r=0;
    if(m==="name"||m==="namer")r=x.name.localeCompare(y.name,"pl",{numeric:true,sensitivity:"base"});
    else if(m==="new"||m==="old")r=x.mtime-y.mtime;else r=x.size-y.size;
    if(m==="namer"||m==="new"||m==="big")r=-r;return r});
  return a;
}
function draw(){
  const box=$("#list");box.textContent="";box.className=view;
  const f=$("#q").value.toLowerCase();
  const items=sorted(entries.filter(e=>(e.label||e.name).toLowerCase().includes(f)));
  shown=items;vlist=items.filter(e=>VIEWABLE.includes(e.kind));
  $("#cnt").textContent=(sr?"Wyniki wyszukiwania: ":"")+items.length+" elem.";
  $("#places").hidden=!(cur===""&&!sr&&$("#places").children.length>0);
  if(cur!==""&&!sr){
    const up=el("div","item");up.append(el("div","ico","⬆️"));
    const inf=el("div","info");inf.append(el("div","nm","..  (folder wyżej)"));up.append(inf);
    up.onclick=()=>{const a=cur.split("/");a.pop();go(a.join("/"))};box.append(up)}
  if(!items.length){box.append(el("div","empty","Brak plików"));return}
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
  if(!e.dir){const dt=e.mtime?new Date(e.mtime*1000).toLocaleDateString("pl-PL"):"";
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
function updSel(){const n=sel.size;$("#selbar").hidden=!selMode;$("#selcnt").textContent="Zaznaczono: "+n;
  $("#sren").hidden=!(CAN_MAN&&n===1);$("#sdel").hidden=!(CAN_MAN&&n>0);$("#szip").disabled=n===0}
$("#selbtn").onclick=()=>selMode?exitSel():enterSel();
$("#sx").onclick=exitSel;
$("#sall").onclick=()=>{shown.forEach(e=>sel.add(e.name));draw();updSel()};
$("#szip").onclick=()=>{location.href="/zip?p="+encodeURIComponent(cur)+[...sel].map(n=>"&n="+encodeURIComponent(n)).join("")};
$("#sdel").onclick=async()=>{
  if(!confirm("Usunąć zaznaczone elementy ("+sel.size+")? Tego nie można cofnąć."))return;
  try{const d=await op({op:"delete",p:cur,names:[...sel]});
    toast("Usunięto: "+d.done+(d.failed?"  (błędy: "+d.failed+")":""));exitSel();reloadCur()}
  catch(e){toast(e.message)}};
$("#sren").onclick=async()=>{
  const n=[...sel][0],nn=prompt("Nowa nazwa:",n.split("/").pop());if(!nn)return;
  try{await op({op:"rename",p:cur,name:n,new:nn});toast("Zmieniono nazwę");exitSel();reloadCur()}
  catch(e){toast(e.message)}};
if(CAN_MAN){$("#mkbtn").hidden=false;$("#mkbtn").onclick=async()=>{
  if(cur===""){toast("Wejdź najpierw do folderu");return}
  const n=prompt("Nazwa nowego folderu:");if(!n)return;
  try{await op({op:"mkdir",p:cur,name:n});toast("Utworzono folder");load(cur)}catch(e){toast(e.message)}}}

$("#sort").value=sortv;$("#sort").onchange=()=>{sortv=$("#sort").value;LS.set("sort",sortv);draw()};
function setViewBtn(){$("#vbtn").textContent=view==="list"?"▦":"☰"}
setViewBtn();
$("#vbtn").onclick=()=>{view=view==="list"?"grid":"list";LS.set("view",view);setViewBtn();draw()};
$("#q").addEventListener("input",()=>{if(sr&&$("#q").value==="")load(cur);else draw()});
$("#q").addEventListener("keydown",ev=>{if(ev.key==="Enter"){ev.preventDefault();$("#q").blur();search()}});

async function places(){try{const d=await api("/api/places");const b=$("#places");b.textContent="";
  d.places.forEach(p=>{const c=el("button","chip",p.label);c.onclick=()=>go(p.path);b.append(c)});
  if(cur===""&&!sr)$("#places").hidden=!d.places.length}catch(e){}}

/* ---------- przeglądarka mediów ---------- */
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
      if(p>5&&mm.duration&&p<mm.duration-10){mm.currentTime=p;toast("Wznowiono od "+tfmt(p))}
      mm.playbackRate=rate});
    let lt=0;
    mm.addEventListener("timeupdate",()=>{const n=Date.now();if(n-lt>3000){lt=n;LS.set(key,String(mm.currentTime))}});
    mm.addEventListener("ended",()=>{LS.set(key,"0");if(isa)nextOf("audio")});
    mm.src=u;curMedia=mm;
    if(isa){m=el("div","aud");m.append(el("div","","🎵"),mm)}else m=mm;
  }else{
    m=el("pre","txt","Wczytywanie…");
    fetch(u,{headers:{Range:"bytes=0-1048575"}}).then(r=>r.text()).then(t=>{m.textContent=t})
      .catch(()=>{m.textContent="Nie można wczytać pliku"});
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

/* ---------- wysyłanie na komputer ---------- */
const uq=[];let uBusy=false,tStart=0,baseBytes=0,sinceSave=0;
let sent=new Set();
try{sent=new Set(JSON.parse(LS.get("sent","[]")))}catch(e){}
function saveSent(){LS.set("sent",JSON.stringify([...sent].slice(-20000)))}
function fkey(f){return f.name+"|"+f.size+"|"+f.lastModified}
function updUp(){
  $("#updesc").textContent=CAN_UP?"Pliki trafią do folderu przeznaczonego na komputerze (domyślnie „Przeslane_z_telefonu”). Podczas wysyłania nie wygaszaj ekranu i nie przełączaj się do innej aplikacji.":"Wgrywanie plików jest wyłączone na komputerze.";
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
  $("#usum").textContent="Wysłano "+n+" z "+uq.length+"  •  "+fmt(done)+" / "+fmt(tot)+
    (uBusy?"  •  "+fmt(Math.max(0,sp))+"/s"+(left>1?"  •  zostało ok. "+tfmt(left):""):"");
}
function addFiles(fs){
  let skipped=0;const fr=document.createDocumentFragment();
  fs.forEach(f=>{
    const k=fkey(f);
    if($("#skipdup").checked&&sent.has(k)){skipped++;return}
    const row=el("div","urow"),s=el("div","us","oczekuje"),b=el("div","ub"),bf=el("i");
    b.append(bf);row.append(el("div","un",f.name),s,b);fr.append(row);
    uq.push({f,k,row,s,bf,st:"wait",ld:0})});
  $("#uq").prepend(fr);
  if(skipped)toast("Pominięto już wysłane: "+skipped);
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
    x.onerror=()=>rej(new Error("połączenie przerwane"));x.send(it.f)});
}
async function runQ(){
  if(uBusy)return;uBusy=true;
  tStart=Date.now();baseBytes=uq.reduce((a,i)=>a+(i.st==="ok"?i.f.size:0),0);
  let ok=0,bad=0;
  for(const it of uq){
    if(it.st!=="wait")continue;it.st="run";it.ld=0;it.s.textContent="0%";
    try{await sendOne(it);it.st="ok";ok++;sent.add(it.k);
      if(++sinceSave>=10){saveSent();sinceSave=0}
      it.s.textContent="✔ wysłano ("+fmt(it.f.size)+")";it.bf.style.width="100%";it.row.classList.add("ok")}
    catch(e){it.st="err";bad++;it.s.textContent="✖ "+e.message;it.row.classList.add("bad");
      const rb=el("button","mini","Ponów");
      rb.onclick=()=>{it.st="wait";it.row.classList.remove("bad");rb.remove();runQ()};it.row.append(rb)}
    updSum();
  }
  saveSent();uBusy=false;updSum();
  if(ok||bad)toast("Wysłano: "+ok+(bad?"  •  błędy: "+bad:""));
  if(uq.some(i=>i.st==="wait"))runQ();
  else if(CAN_MAN&&$("#here").checked&&ok)load(cur);
}

/* ---------- schowek ---------- */
let cver=-1;
async function clipLoad(force){
  if(!force&&document.activeElement===$("#ct"))return;
  try{const d=await api("/api/clip");if(d.ver!==cver){cver=d.ver;$("#ct").value=d.text}}catch(e){}}
$("#csend").onclick=async()=>{
  try{const d=await api("/api/clip",{method:"POST",headers:{"Content-Type":"application/json"},
    body:JSON.stringify({text:$("#ct").value})});cver=d.ver;toast("Wysłano na komputer")}
  catch(e){toast(e.message)}};
$("#ccopy").onclick=async()=>{const a=$("#ct");
  try{await navigator.clipboard.writeText(a.value)}catch(e){a.select();document.execCommand("copy")}
  toast("Skopiowano")};
$("#cclear").onclick=()=>{$("#ct").value=""};
setInterval(()=>{if(curTab==="clip")clipLoad(false)},3000);

/* ---------- informacje ---------- */
async function loadInfo(){
  try{const d=await api("/api/info");const b=$("#inf");b.textContent="";
    [["Komputer",d.host],["System",d.system],["To urządzenie",d.device],["Folder zapisu z telefonu",d.upload_dir],
     ["Wgrywanie",d.can_up?"włączone":"wyłączone"],["Zarządzanie plikami",d.can_man?"włączone":"wyłączone"],
     ["Serwer działa",d.uptime],["Wersja programu",d.ver]].forEach(r=>{
      const row=el("div","kv");row.append(el("span","k",r[0]),el("span","v",String(r[1])));b.append(row)});
    const k=$("#dsk");k.textContent="";
    d.drives.forEach(x=>{const w=el("div","drv");
      w.append(el("div","",x.name+"  —  wolne "+fmt(x.free)+" z "+fmt(x.total)));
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
#  FUNKCJE POMOCNICZE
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
        name = "plik"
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
    """Ścieżka dyskowa -> ścieżka używana w przeglądarce (np. C/Users/Jan)."""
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
        d = "Komputer z Windows"
    elif "Macintosh" in ua:
        d = "Mac"
    elif "CrOS" in ua:
        d = "Chromebook"
    elif "Linux" in ua:
        d = "Linux"
    else:
        d = "Nieznane urządzenie"
    for key, name in (("Edg/", "Edge"), ("OPR/", "Opera"), ("SamsungBrowser", "Samsung Internet"),
                      ("Firefox", "Firefox"), ("CriOS", "Chrome"), ("Chrome", "Chrome"),
                      ("Safari", "Safari")):
        if key in ua:
            return "%s • %s" % (d, name)
    return d


def set_awake(on):
    """Blokuje usypianie komputera, gdy serwer działa (Windows)."""
    if os.name != "nt":
        return
    try:
        import ctypes
        ctypes.windll.kernel32.SetThreadExecutionState(0x80000001 if on else 0x80000000)
    except Exception:
        pass


# ==========================================================================
#  STAN SERWERA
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
    """Ustawienia i stan aktualnie działającego serwera."""

    def __init__(self, mode, root, upload_dir, logq, pin, accent,
                 allow_upload, allow_manage, need_approval):
        self.mode = mode                  # "all" lub "folder"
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
        """Ścieżka z przeglądarki -> ścieżka dyskowa.
        Zwraca (pełna_ścieżka_lub_None, znormalizowana_względna).
        Rzuca ValueError przy próbie wyjścia poza udostępniony obszar."""
        parts = [p for p in rel.replace("\\", "/").split("/") if p not in ("", ".")]
        for p in parts:
            if p == ".." or ":" in p or "\x00" in p:
                raise ValueError("zła ścieżka")
        norm = "/".join(parts)

        if self.mode == "all" and os.name == "nt":
            if not parts:
                return None, ""
            d = parts[0]
            if len(d) != 1 or not d.isalpha():
                raise ValueError("zły dysk")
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
                raise ValueError("poza folderem")
        return full, norm

    def allowed(self, fp):
        """Czy plik (po rozwiązaniu dowiązań) leży w udostępnionym folderze."""
        if self.mode != "folder":
            return True
        try:
            rb = os.path.realpath(self.root)
            return os.path.commonpath([os.path.realpath(fp), rb]) == rb
        except ValueError:
            return False

    def protected(self, norm):
        """Ścieżki, których nie wolno usuwać ani zmieniać (dyski, system)."""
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
#  SERWER HTTP
# ==========================================================================

class ClientGone(Exception):
    pass


class ChunkWriter:
    """Zapis 'chunked' do gniazda - używany do strumieniowego ZIP-a."""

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
    allow_reuse_address = (os.name != "nt")   # na Windows grozi przejęciem portu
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

    # ---------- odpowiedzi ----------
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
            self._json(400, {"error": "Zły typ danych"}, close=True)
            return None
        try:
            n = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            n = 0
        if n <= 0 or n > limit:
            self._json(400, {"error": "Zły rozmiar danych"}, close=True)
            return None
        try:
            d = json.loads(self.rfile.read(n).decode("utf-8"))
            if isinstance(d, dict):
                return d
        except Exception:
            pass
        self._json(400, {"error": "Zły format danych"})
        return None

    # ---------- GET / HEAD ----------
    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        try:
            share = self.share
            if share.stopped:
                return self._send(503, "Serwer zatrzymany".encode("utf-8"),
                                  "text/plain; charset=utf-8", close=True)
            if self.ip() in share.blocked:
                return self._send(403, "Dostęp zablokowany".encode("utf-8"),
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
                    return self._json(401, {"error": "Brak autoryzacji"})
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
            return self._json(404, {"error": "Nie znaleziono"})
        except (ConnectionError, TimeoutError, OSError):
            self.close_connection = True
        except Exception as e:
            self.share.log("Błąd serwera: %r" % (e,))
            self.close_connection = True
            try:
                self._json(500, {"error": "Błąd wewnętrzny"}, close=True)
            except Exception:
                pass

    # ---------- logowanie ----------
    def route_login(self, q):
        ip = self.ip()
        share = self.share
        pin = (q.get("pin") or [""])[0].strip()
        msg = "Urządzenie zostało odrzucone na komputerze." if q.get("denied") else ""
        if pin:
            if share.locked(ip):
                return self._send(429, page_login("Zbyt wiele prób. Odczekaj 5 minut.", share.accent))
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
                    "Prośba o dostęp" if state == "pending" else "Zalogowano",
                    s.device, ip))
                return self._redirect("/", {
                    "Set-Cookie": "lansid=%s; Path=/; HttpOnly; SameSite=Lax; Max-Age=604800" % sid})
            share.add_fail(ip)
            share.log("Błędny PIN z %s" % ip)
            msg = "Nieprawidłowy PIN"
        return self._send(200, page_login(msg, share.accent))

    def route_logout(self):
        s = self.session()
        if s is not None:
            self.share.sessions.pop(s.sid, None)
            self.share.log("Wylogowano: %s (%s)" % (s.device, s.ip))
        self._redirect("/login", {"Set-Cookie": "lansid=; Path=/; HttpOnly; Max-Age=0"})

    # ---------- lista plików ----------
    def route_list(self, q):
        p = (q.get("p") or [""])[0]
        try:
            full, norm = self.share.resolve(p)
        except ValueError:
            return self._json(403, {"error": "Brak dostępu do tej ścieżki"})

        entries = []
        if full is None:  # wirtualny korzeń: lista dysków
            for d in list_drives():
                entries.append({"name": d, "label": "Dysk %s:" % d, "dir": True,
                                "kind": "dir", "size": 0, "mtime": 0})
            return self._json(200, {"path": "", "entries": entries})

        if not os.path.isdir(full):
            return self._json(404, {"error": "Folder nie istnieje"})
        try:
            with os.scandir(full) as it:
                for e in it:
                    try:
                        st = e.stat()
                        if getattr(st, "st_file_attributes", 0) & 6:  # ukryty / systemowy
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
            return self._json(403, {"error": "Brak uprawnień do tego folderu"})
        except OSError as e:
            return self._json(500, {"error": "Błąd odczytu: %s" % e.strerror})
        return self._json(200, {"path": norm, "entries": entries})

    # ---------- wyszukiwanie w podfolderach ----------
    def route_search(self, q):
        p = (q.get("p") or [""])[0]
        term = (q.get("q") or [""])[0].strip().lower()
        if not term:
            return self._json(400, {"error": "Wpisz szukaną frazę"})
        try:
            full, norm = self.share.resolve(p)
        except ValueError:
            return self._json(403, {"error": "Brak dostępu do tej ścieżki"})
        if full is None:
            return self._json(400, {"error": "Wejdź najpierw do dysku lub folderu"})
        if not os.path.isdir(full):
            return self._json(404, {"error": "Folder nie istnieje"})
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

    # ---------- szybki dostęp ----------
    def route_places(self):
        out = []
        if self.share.mode == "all":
            home = os.path.expanduser("~")
            cands = [
                ("🖥️ Pulpit", ["Desktop", "OneDrive/Desktop", "Pulpit", "OneDrive/Pulpit"]),
                ("📄 Dokumenty", ["Documents", "OneDrive/Documents", "Dokumenty", "OneDrive/Dokumenty"]),
                ("⬇️ Pobrane", ["Downloads", "Pobrane"]),
                ("🖼️ Zdjęcia", ["Pictures", "OneDrive/Pictures", "Obrazy", "Zdjęcia"]),
                ("🎬 Filmy", ["Videos", "Wideo", "Filmy"]),
                ("🎵 Muzyka", ["Music", "Muzyka"]),
            ]
            for label, opts in cands:
                for o in opts:
                    pth = os.path.join(home, *o.split("/"))
                    if os.path.isdir(pth):
                        out.append({"label": label, "path": fs_to_rel(pth)})
                        break
            up = self.share.upload_dir
            if os.path.isdir(up):
                out.append({"label": "📱 Z telefonu", "path": fs_to_rel(up)})
        return self._json(200, {"places": out})

    # ---------- informacje ----------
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

    # ---------- plik / streaming z obsługą Range ----------
    def route_file(self, rel, q, sess):
        share = self.share
        try:
            full, norm = share.resolve(rel)
        except ValueError:
            return self._json(403, {"error": "Brak dostępu"})
        if full is None or not os.path.isfile(full):
            return self._json(404, {"error": "Plik nie istnieje"})
        try:
            f = open(full, "rb")
        except OSError:
            return self._json(403, {"error": "Brak uprawnień do pliku"})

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
                share.log("%s: %s \u2192 %s" % (sess.device, "pobiera" if download else "odtwarza", norm))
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

    # ---------- ZIP (strumieniowo) ----------
    def route_zip(self, q, sess):
        share = self.share
        if self.command == "HEAD":
            return self._send(200, b"", "application/zip")
        p = (q.get("p") or [""])[0]
        names = q.get("n") or []
        try:
            base_full, base_norm = share.resolve(p)
        except ValueError:
            return self._json(403, {"error": "Brak dostępu"})

        targets = []   # (ścieżka_dyskowa, nazwa_w_zip)
        if names:
            for n in names[:2000]:
                try:
                    full, norm = share.resolve(base_norm + "/" + n if base_norm else n)
                except ValueError:
                    continue
                if full and os.path.exists(full):
                    targets.append((full, os.path.basename(full.rstrip("\\/")) or "dysk"))
            if len(targets) == 1:
                title = targets[0][1]
            else:
                title = os.path.basename(base_norm) or "pliki"
        else:
            if base_full is None or not os.path.isdir(base_full):
                return self._json(404, {"error": "Folder nie istnieje"})
            title = os.path.basename(base_norm) or "pliki"
            targets.append((base_full, title))
        if not targets:
            return self._json(404, {"error": "Nic do spakowania"})

        zip_name = sanitize_filename(title) + ".zip"
        ascii_name = zip_name.encode("ascii", "replace").decode("ascii").replace('"', "_")
        self.send_response(200)
        self.send_header("Content-Type", "application/zip")
        self.send_header("Transfer-Encoding", "chunked")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Disposition",
                         "attachment; filename=\"%s\"; filename*=UTF-8''%s" % (ascii_name, quote(zip_name)))
        self.end_headers()
        share.log("%s: pobiera ZIP \u2192 %s" % (sess.device, zip_name))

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
                return self._json(403, {"error": "Niedostępne"}, close=True)
            path = urlparse(self.path).path
            sess = self.authed()
            if sess is None:
                return self._json(401, {"error": "Brak autoryzacji"}, close=True)
            sess.last = time.time()
            if path == "/api/upload":
                return self.route_upload(sess)
            if path == "/api/op":
                return self.route_op(sess)
            if path == "/api/clip":
                return self.route_clip_post(sess)
            return self._json(404, {"error": "Nie znaleziono"}, close=True)
        except (ConnectionError, TimeoutError):
            self.close_connection = True
        except OSError as e:
            self.share.log("Błąd zapisu: %s" % e)
            self.close_connection = True
            try:
                self._json(500, {"error": "Błąd zapisu na dysku"}, close=True)
            except Exception:
                pass
        except Exception as e:
            self.share.log("Błąd serwera: %r" % (e,))
            self.close_connection = True
            try:
                self._json(500, {"error": "Błąd wewnętrzny"}, close=True)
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
        sh.log("%s: wysłał tekst do schowka (%d znaków)" % (sess.device, len(sh.clip)))
        self._json(200, {"ok": True, "ver": sh.clip_ver})

    def route_upload(self, sess):
        sh = self.share
        if not sh.allow_upload:
            return self._json(403, {"error": "Wgrywanie jest wyłączone na komputerze"}, close=True)
        if "X-Filename" not in self.headers:
            return self._json(400, {"error": "Brak nazwy pliku"}, close=True)
        try:
            length = int(self.headers.get("Content-Length", "-1"))
        except ValueError:
            length = -1
        if length < 0:
            return self._json(411, {"error": "Brak Content-Length"}, close=True)

        name = sanitize_filename(unquote(self.headers.get("X-Filename", "plik")))
        updir = sh.upload_dir
        dest = self.headers.get("X-Dest-Path")
        if dest is not None and sh.allow_manage:
            try:
                full, _ = sh.resolve(unquote(dest))
            except ValueError:
                return self._json(403, {"error": "Brak dostępu do folderu"}, close=True)
            if full is None or not os.path.isdir(full):
                return self._json(400, {"error": "Wejdź najpierw do folderu"}, close=True)
            updir = full
        os.makedirs(updir, exist_ok=True)
        target = unique_path(updir, name)
        tmp = target + ".part"
        sh.log("%s: wysyła plik %s (%s)" % (sess.device, name, fmt_size(length)))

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
            sh.log("Przerwano wysyłanie: %s" % name)
            return
        sh.log("Zapisano: %s" % target)
        self._json(200, {"ok": True, "saved_as": os.path.basename(target)})

    # ---------- operacje na plikach ----------
    def route_op(self, sess):
        sh = self.share
        if not sh.allow_manage:
            return self._json(403, {"error": "Zarządzanie plikami jest wyłączone na komputerze"}, close=True)
        d = self.read_json()
        if d is None:
            return
        try:
            base_full, base_norm = sh.resolve(str(d.get("p", "")))
        except ValueError:
            return self._json(403, {"error": "Brak dostępu do ścieżki"})
        if base_full is None:
            return self._json(403, {"error": "Wejdź najpierw do folderu"})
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
            sh.log("%s: usunięto %d elem. w %s (błędy: %d)" % (sess.device, done, base_norm or "/", failed))
            return self._json(200, {"ok": True, "done": done, "failed": failed})

        if op == "rename":
            old = str(d.get("name", ""))
            new_raw = str(d.get("new", "")).strip()
            if not new_raw:
                return self._json(400, {"error": "Podaj nową nazwę"})
            new = sanitize_filename(new_raw)
            try:
                full, norm = sh.resolve(sub(old))
            except ValueError:
                return self._json(403, {"error": "Brak dostępu"})
            if full is None or not os.path.exists(full):
                return self._json(404, {"error": "Element nie istnieje"})
            if sh.protected(norm):
                return self._json(403, {"error": "Ten element jest chroniony"})
            dst = os.path.join(os.path.dirname(full), new)
            if os.path.exists(dst):
                return self._json(409, {"error": "Taka nazwa już istnieje"})
            try:
                os.rename(full, dst)
            except OSError as e:
                return self._json(500, {"error": e.strerror or "Nie udało się zmienić nazwy"})
            sh.log("%s: zmieniono nazwę %s \u2192 %s" % (sess.device, old, new))
            return self._json(200, {"ok": True})

        if op == "mkdir":
            name = sanitize_filename(str(d.get("name", "")))
            try:
                os.mkdir(os.path.join(base_full, name))
            except FileExistsError:
                return self._json(409, {"error": "Taki folder już istnieje"})
            except OSError as e:
                return self._json(500, {"error": e.strerror or "Nie udało się utworzyć folderu"})
            sh.log("%s: utworzono folder %s" % (sess.device, name))
            return self._json(200, {"ok": True})

        return self._json(400, {"error": "Nieznana operacja"})


# ==========================================================================
#  SIEĆ I KONFIGURACJA
# ==========================================================================

def is_private_ip(ip):
    return (ip.startswith("192.168.") or ip.startswith("10.")
            or re.match(r"^172\.(1[6-9]|2\d|3[01])\.", ip) is not None)


def get_local_ips():
    ips = []
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("10.255.255.255", 1))     # nic nie wysyła, tylko wybiera interfejs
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
    return os.path.join(os.path.expanduser("~"), "Downloads", "Przeslane_z_telefonu")


def default_cfg():
    return {"mode": "all", "folder": os.path.expanduser("~"), "upload": default_upload_dir(),
            "port": 8080, "allow_upload": True, "allow_manage": False, "approval": False,
            "qr_pin": True, "awake": True, "autostart": False, "pin": "",
            "theme": "dark", "accent": "Niebieski"}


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
        messagebox.showerror(APP_NAME, "Nie można otworzyć folderu:\n%s" % e)


HELP_TEXT = """JAK UŻYWAĆ
1. W zakładce „Serwer” wybierz, co udostępnić (cały komputer albo jeden folder).
2. Kliknij URUCHOM SERWER.
3. Zeskanuj kod QR aparatem telefonu (telefon i komputer w tej samej sieci Wi-Fi).
4. W telefonie otworzy się aplikacja: pliki, galeria, wysyłanie, schowek, informacje.

CO POTRAFI APLIKACJA W TELEFONIE
 - przeglądanie dysków i folderów, szybki dostęp (Pulpit, Dokumenty, Pobrane...),
 - wyszukiwanie: wpisz frazę i naciśnij Enter, aby szukać także w podfolderach,
 - sortowanie, widok listy i galerii (miniatury zdjęć i filmów),
 - odtwarzacz filmów i muzyki z przewijaniem, zmianą prędkości i wznawianiem od
   miejsca, w którym skończyłeś; muzyka sama przechodzi do kolejnego utworu,
 - zaznaczanie (przytrzymaj element lub przycisk ☑) i pobieranie jako ZIP,
 - wysyłanie zdjęć, filmów i plików z telefonu na komputer z paskiem postępu,
   łącznym czasem do końca i pomijaniem plików, które już wysłałeś,
 - „Prześlij wszystko z galerii”: otwiera galerię telefonu, a Ty zaznaczasz
   zdjęcia (na Androidzie przytrzymaj zdjęcie i przeciągnij palcem; przy wielu
   tysiącach wysyłaj porcjami, np. albumami lub miesiącami),
 - wspólny schowek: tekst i linki między telefonem a komputerem,
 - jasny / ciemny motyw (przycisk 🌓 u góry).

BEZPIECZEŃSTWO
 - dostęp wymaga PIN-u; po 8 błędnych próbach blokada na 5 minut,
 - „Wymagaj zatwierdzenia” - każde nowe urządzenie musisz zaakceptować na PC,
 - w zakładce „Urządzenia” możesz wylogować lub zablokować dowolne urządzenie,
 - zarządzanie plikami (usuwanie, zmiana nazwy, nowy folder) jest domyślnie WYŁĄCZONE,
 - dyski i foldery systemowe są chronione przed usunięciem.

======================================================================
INSTALACJA: PYTHON, BIBLIOTEKI I BUDOWANIE PLIKU .EXE
======================================================================
(Dotyczy tylko osoby, która robi plik .exe. Odbiorca gotowego .exe nie
musi instalować NIC.)

SPRAWDZANIE AUTOMATYCZNE
Gdy uruchamiasz program jako plik .py, na starcie sam sprawdza: wersję
Pythona (min. 3.9), moduł tkinter oraz biblioteki segno i pyinstaller.
Jeśli czegoś brakuje, pokaże okno z ostrzeżeniem i zaproponuje
automatyczną instalację bibliotek (potrzebny internet).

KROK 1 - Python
 - Pobierz z https://www.python.org/downloads/ (wersja 3.9 lub nowsza).
 - W instalatorze zostaw zaznaczone „tcl/tk and IDLE” (to okno programu).
 - „Add Python to PATH” jest wygodne, ale niewymagane (używaj „py”).
 - Sprawdź w CMD:   py --version

KROK 2 - biblioteki (wpisz w CMD lub PowerShell)
   py -m pip install segno pyinstaller
 - segno       = kod QR,
 - pyinstaller = zamiana .py na .exe.
Aktualizacja pip (gdyby były błędy):   py -m pip install --upgrade pip

KROK 3 - test programu
   py serwer_plikow_PL.py
(Nazwa pliku zależy od tego, jak go zapisałeś.)

KROK 4 - budowanie pliku .exe (w folderze z plikiem .py)
   py -m PyInstaller --onefile --noconsole --collect-all segno --name SerwerPlikow serwer_plikow_PL.py
 - gotowy plik: folder „dist” -> SerwerPlikow.exe,
 - foldery „build” i plik „.spec” możesz potem usunąć,
 - własna ikona: dodaj  --icon ikona.ico,
 - szybszy start (wiele plików zamiast jednego): zamień --onefile na --onedir.

======================================================================
PYTANIA I ODPOWIEDZI (Q&A)
======================================================================

P: Czy osoba, która dostanie mój plik .exe, musi mieć Pythona?
O: Nie. Wszystko jest spakowane w .exe. Wystarczy Windows 10/11.

P: Wpisuję „py” i dostaję „nie jest rozpoznawane jako polecenie”.
O: Python nie jest zainstalowany albo nie ma „py launcher”. Zainstaluj
   Pythona z python.org. Możesz też spróbować „python” zamiast „py”, albo
   uruchomić instalator ponownie (Modify) i zaznaczyć „Add Python to PATH”.

P: Błąd „No module named tkinter”.
O: Brakuje Tcl/Tk. Uruchom instalator Pythona ponownie, wybierz Modify
   i zaznacz „tcl/tk and IDLE”.

P: Błąd „No module named segno” albo w programie nie ma kodu QR.
O: Wpisz:  py -m pip install segno . W gotowym .exe dodaj do komendy
   PyInstallera:  --collect-all segno . Bez QR program też działa:
   wpisz adres z okna ręcznie w przeglądarce telefonu.

P: „pip is not recognized” albo pip się nie uruchamia.
O: Używaj formy:  py -m pip install ... . Jeśli nadal błąd, spróbuj:
   py -m ensurepip --upgrade

P: Instalacja bibliotek się nie udaje (błędy sieci, SSL, proxy).
O: Sprawdź internet, wyłącz na chwilę VPN/proxy, otwórz nowe okno CMD
   i spróbuj ponownie. W sieci firmowej może być potrzebny proxy.

P: Antywirus lub SmartScreen ostrzega przed moim plikiem .exe.
O: To częsty fałszywy alarm przy programach z PyInstallera (plik jest
   niepodpisany). Zbudowałeś go sam z widocznego kodu. Kliknij „Więcej
   informacji” -> „Uruchom mimo to” albo dodaj wyjątek w antywirusie.
   Przesyłaj plik innym tylko osobom, które Ci ufają.

P: Telefon nie łączy się z komputerem.
O: 1) Oba urządzenia muszą być w tej samej sieci Wi-Fi.
   2) Kliknij „Napraw Zaporę” i zatwierdź okno UAC.
   3) Ustaw sieć Wi-Fi w Windows jako „Prywatna”.
   4) Wybierz właściwy adres z listy „Adres IP” (nie wirtualny).
   5) Wyłącz „izolację klientów” (AP isolation) w routerze.
   6) Nie używaj sieci dla gości - zwykle blokuje komunikację.
   7) Wyłącz VPN na telefonie i komputerze.

P: Kod QR się nie skanuje.
O: Powiększ okno programu lub zbliż/oddal telefon. Możesz też wpisać
   adres widoczny pod kodem (np. http://192.168.0.10:8080) i PIN ręcznie.

P: Zapomniałem PIN-u.
O: PIN jest zawsze widoczny w oknie programu (zakładka Serwer). Przycisk
   „Nowy PIN” losuje nowy i wylogowuje wszystkie urządzenia.

P: Czy ktoś z internetu może się dostać do moich plików?
O: Nie, serwer działa w Twojej sieci domowej (LAN). NIE przekierowuj
   portów na routerze. Ruch nie jest szyfrowany (zwykłe HTTP), więc nie
   używaj programu w publicznych sieciach Wi-Fi (kawiarnie, hotele).
   Najbezpieczniej: udostępniaj tylko jeden folder zamiast całego komputera.

P: Czy działa przez internet mobilny (LTE/5G)?
O: Nie. Telefon i komputer muszą być w tej samej sieci lokalnej.

P: Gdzie trafiają pliki wysłane z telefonu?
O: Do folderu „Zapis z telefonu” (domyślnie Pobrane\\Przeslane_z_telefonu).
   Przycisk „Otwórz” obok pola otwiera ten folder. Zmienisz go przyciskiem
   „Wybierz…”. Przy tej samej nazwie plik dostaje końcówkę (1), (2)...

P: Wysyłanie przerywa się, gdy telefon wygasi ekran.
O: Na czas wysyłania nie wygaszaj ekranu i nie przełączaj aplikacji.
   Przerwane pliki oznaczone są błędem - kliknij „Ponów”. Pliki już
   wysłane są pomijane przy kolejnej próbie (opcja „Pomijaj pliki...”).

P: Chcę wysłać kilka tysięcy zdjęć naraz.
O: Wysyłaj porcjami (albumami lub miesiącami). Przeglądarka telefonu ma
   limity pamięci, a duże porcje łatwiej wznowić po błędzie.

P: Film .mkv lub .avi się nie odtwarza.
O: Przeglądarka telefonu nie obsługuje wszystkich formatów. Użyj
   przycisku pobierania (⬇) i odtwórz plik w aplikacji typu VLC.

P: Czy mogę usuwać pliki z komputera przez telefon?
O: Tak, ale tylko jeśli włączysz opcję „Zezwalaj na zarządzanie
   plikami”. Domyślnie jest wyłączona. Dyski i foldery systemowe są
   chronione. Usuwanie jest NIEODWRACALNE (bez Kosza).

P: Co daje „Wymagaj zatwierdzenia każdego nowego urządzenia”?
O: Po wpisaniu PIN-u telefon czeka, aż klikniesz „Tak” w oknie na
   komputerze. Chroni to, gdy ktoś pozna PIN.

P: Port jest zajęty / serwer się nie uruchamia.
O: Program sam próbuje 20 kolejnych portów (8080-8099). Możesz też
   wpisać inny port w polu „Port” (1024-65535).

P: Adres IP komputera się zmienia i QR przestaje działać.
O: Router przydziela adresy automatycznie. Uruchom serwer ponownie i
   zeskanuj nowy QR albo ustaw w routerze stały adres IP dla komputera.

P: Czy program działa na Linuksie lub Macu?
O: Okno i serwer tak, ale „Napraw Zaporę”, litery dysków i blokada
   usypiania są przeznaczone dla Windows. Zalecany jest Windows 10/11.

P: Czy program uruchamia się razem z Windows?
O: Nie. Opcja „Uruchom serwer automatycznie po starcie programu”
   startuje serwer po otwarciu programu. Aby program startował z
   Windows, wrzuć skrót do .exe do folderu Autostart (Win+R -> shell:startup).

P: Gdzie program zapisuje ustawienia i jak je zresetować?
O: W pliku .lan_serwer_plikow.json w Twoim folderze użytkownika.
   Usuń ten plik, aby przywrócić ustawienia domyślne.

P: Jak odinstalować program?
O: Usuń plik .exe i (opcjonalnie) plik ustawień z poprzedniej odpowiedzi.
   Reguła Zapory „LAN Serwer Plikow” można usunąć w Zaporze Windows.

P: Czemu plik .exe jest duży albo wolno startuje?
O: Tryb --onefile rozpakowuje się przy każdym starcie. Użyj --onedir
   (szybszy start, ale wiele plików w folderze).

UWAGA: filmy .mkv i .avi mogą nie odtwarzać się w przeglądarce telefonu (to
ograniczenie przeglądarki) - wtedy użyj przycisku pobierania.

----------------------------------------------------------------------
Twórca: IG: @noitalianbrainrot
"""


# ==========================================================================
#  EKRAN STARTOWY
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
        c.create_text(W // 2, 170, text="Prywatny Serwer Plików i Mediów",
                      font=("Segoe UI", 18, "bold"), fill="#e8eefc")
        c.create_text(W // 2, 200, text="Twoje pliki i filmy w telefonie – przez Wi-Fi, bez internetu",
                      font=("Segoe UI", 10), fill="#8fa0c0")
        c.create_rectangle(80, 240, W - 80, 248, fill="#1c2a42", outline="")
        self.bar = c.create_rectangle(80, 240, 80, 248, fill=accent, outline="")
        self.msg = c.create_text(W // 2, 270, text="", font=("Segoe UI", 9), fill="#8fa0c0")
        c.create_text(W - 14, H - 12, text="v" + VERSION, anchor="e", font=("Segoe UI", 8), fill="#4b5b7a")
        c.create_text(14, H - 12, text="IG: @noitalianbrainrot", anchor="w", font=("Segoe UI", 8), fill="#4b5b7a")
        self.steps = ["Wczytywanie ustawień…", "Wykrywanie sieci…", "Przygotowywanie serwera…", "Gotowe!"]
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
#  OKNO PROGRAMU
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
        self.theme = tk.StringVar(value="Jasny" if c["theme"] == "light" else "Ciemny")
        self.accent = tk.StringVar(value=c["accent"] if c["accent"] in ACCENTS else "Niebieski")
        self.ip_var = tk.StringVar(value=self.ips[0])
        self.url_var = tk.StringVar(value="")
        self.alt_var = tk.StringVar(value="")
        self.pin_var = tk.StringVar(value="------")
        self.status_var = tk.StringVar(value="Serwer zatrzymany")
        self.clients_var = tk.StringVar(value="Aktywne urządzenia: 0")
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

    # ---------- motyw ----------
    def theme_key(self):
        return "light" if self.theme.get() == "Jasny" else "dark"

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

    # ---------- narzędzia widżetów ----------
    def L(self, parent, text="", **kw):
        return ttk.Label(parent, text=text, style="Card.TLabel", **kw)

    def D(self, parent, text="", **kw):
        return ttk.Label(parent, text=text, style="Dim.TLabel", **kw)

    def F(self, parent):
        return ttk.Frame(parent, style="Card.TFrame")

    # ---------- budowa okna ----------
    def build_ui(self):
        r = self.root
        self.hdr = tk.Frame(r)
        self.hdr.pack(fill="x")
        self.hdr_t = tk.Label(self.hdr, text="📁  Prywatny Serwer Plików i Mediów",
                              font=("Segoe UI", 17, "bold"), fg="#ffffff", anchor="w")
        self.hdr_t.pack(side="left", padx=16, pady=12)
        self.pill = tk.Label(self.hdr, text="●  ZATRZYMANY", font=("Segoe UI", 10, "bold"),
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
        self.nb.add(page, text="  🖥  Serwer  ")
        left = ttk.Frame(page)
        left.pack(side="left", fill="y")
        right = ttk.Frame(page)
        right.pack(side="left", fill="both", expand=True, padx=(12, 0))

        # ----- lewa kolumna: start + połączenie -----
        self.btn = ttk.Button(left, text="▶  URUCHOM SERWER", style="Accent.TButton", command=self.toggle)
        self.btn.pack(fill="x", pady=(0, 10))

        conn = ttk.LabelFrame(left, text=" Połącz z telefonu ", padding=10)
        conn.pack(fill="x")
        self.qr_label = tk.Label(conn, text="Kod QR pojawi się\npo uruchomieniu serwera",
                                 width=30, height=13, bg="#ffffff", fg="#64748b", font=("Segoe UI", 10))
        self.qr_label.pack(pady=(0, 8))
        uf = self.F(conn)
        uf.pack(fill="x")
        ttk.Entry(uf, textvariable=self.url_var, state="readonly", width=26).pack(side="left", fill="x", expand=True)
        ttk.Button(uf, text="Kopiuj", width=7, command=self.copy_url).pack(side="left", padx=(6, 0))
        self.D(conn, textvariable=self.alt_var).pack(anchor="w", pady=(4, 0))
        self.D(conn, "PIN:").pack(anchor="w", pady=(6, 0))
        pf = self.F(conn)
        pf.pack(fill="x")
        ttk.Label(pf, textvariable=self.pin_var, style="Pin.TLabel").pack(side="left")
        bf = self.F(pf)
        bf.pack(side="right")
        ttk.Button(bf, text="Nowy PIN", command=self.new_pin).pack(fill="x")
        ttk.Button(bf, text="Otwórz na PC", command=self.open_local).pack(fill="x", pady=(4, 0))
        self.L(conn, textvariable=self.status_var, font=("Segoe UI", 10, "bold")).pack(anchor="w", pady=(6, 0))
        self.L(conn, textvariable=self.clients_var).pack(anchor="w")
        ttk.Label(conn, textvariable=self.stats_var, style="Stat.TLabel", justify="left").pack(anchor="w", pady=(2, 0))

        # ----- prawa kolumna: ustawienia -----
        sf = ttk.LabelFrame(right, text=" Co udostępnić ", padding=8)
        sf.pack(fill="x")
        sf.columnconfigure(1, weight=1)
        r1 = self.F(sf)
        r1.grid(row=0, column=0, columnspan=3, sticky="w", pady=2)
        ttk.Radiobutton(r1, text="Cały komputer (wszystkie dyski)", variable=self.mode, value="all",
                        command=self.update_mode).pack(side="left", padx=(0, 14))
        ttk.Radiobutton(r1, text="Tylko wybrany folder", variable=self.mode, value="folder",
                        command=self.update_mode).pack(side="left")
        self.L(sf, "Folder:").grid(row=1, column=0, sticky="w", pady=3)
        self.folder_entry = ttk.Entry(sf, textvariable=self.folder)
        self.folder_entry.grid(row=1, column=1, sticky="ew", padx=6, pady=3)
        self.folder_btn = ttk.Button(sf, text="Wybierz…", command=self.pick_folder)
        self.folder_btn.grid(row=1, column=2, pady=3)
        self.L(sf, "Zapis z telefonu:").grid(row=2, column=0, sticky="w", pady=3)
        ttk.Entry(sf, textvariable=self.updir).grid(row=2, column=1, sticky="ew", padx=6, pady=3)
        b2 = self.F(sf)
        b2.grid(row=2, column=2, pady=3)
        ttk.Button(b2, text="Wybierz…", command=self.pick_updir).pack(side="left")
        ttk.Button(b2, text="Otwórz", command=lambda: open_folder(self.updir.get())).pack(side="left", padx=(4, 0))

        sec = ttk.LabelFrame(right, text=" Zabezpieczenia i uprawnienia ", padding=8)
        sec.pack(fill="x", pady=(8, 0))
        pr = self.F(sec)
        pr.pack(fill="x", pady=(0, 4))
        self.L(pr, "Własny PIN (4–8 cyfr, puste = losowy):").pack(side="left")
        self.pin_entry = ttk.Entry(pr, textvariable=self.pin_in, width=10)
        self.pin_entry.pack(side="left", padx=8)
        ttk.Button(pr, text="Losuj", command=lambda: self.pin_in.set("%06d" % secrets.randbelow(10 ** 6))).pack(side="left")
        ttk.Checkbutton(sec, text="Zezwalaj na wysyłanie plików z telefonu na komputer",
                        variable=self.allow_up).pack(anchor="w", pady=1)
        ttk.Checkbutton(sec, text="Zezwalaj na zarządzanie plikami z telefonu (usuwanie, zmiana nazwy, nowy folder)",
                        variable=self.allow_man).pack(anchor="w", pady=1)
        ttk.Checkbutton(sec, text="Wymagaj zatwierdzenia każdego nowego urządzenia na komputerze",
                        variable=self.approval).pack(anchor="w", pady=1)
        ttk.Checkbutton(sec, text="Kod QR zawiera PIN (logowanie jednym skanem)",
                        variable=self.qr_pin, command=self.refresh_qr).pack(anchor="w", pady=1)

        net = ttk.LabelFrame(right, text=" Sieć i wygląd ", padding=8)
        net.pack(fill="x", pady=(8, 0))
        n1 = self.F(net)
        n1.pack(fill="x", pady=2)
        self.L(n1, "Port:").pack(side="left")
        self.port_entry = ttk.Spinbox(n1, from_=1024, to=65535, width=7, textvariable=self.port)
        self.port_entry.pack(side="left", padx=(6, 14))
        self.L(n1, "Adres IP:").pack(side="left")
        self.ip_combo = ttk.Combobox(n1, textvariable=self.ip_var, values=self.ips, width=16, state="readonly")
        self.ip_combo.pack(side="left", padx=(6, 14))
        self.ip_combo.bind("<<ComboboxSelected>>", lambda e: self.refresh_qr())
        ttk.Button(n1, text="🛡 Napraw Zaporę", command=self.fix_firewall).pack(side="left")
        n2 = self.F(net)
        n2.pack(fill="x", pady=(6, 2))
        self.L(n2, "Motyw:").pack(side="left")
        cb = ttk.Combobox(n2, textvariable=self.theme, values=("Ciemny", "Jasny"), width=8, state="readonly")
        cb.pack(side="left", padx=(6, 14))
        cb.bind("<<ComboboxSelected>>", lambda e: self.apply_theme())
        self.L(n2, "Kolor:").pack(side="left")
        ca = ttk.Combobox(n2, textvariable=self.accent, values=list(ACCENTS.keys()), width=13, state="readonly")
        ca.pack(side="left", padx=6)
        ca.bind("<<ComboboxSelected>>", lambda e: self.apply_theme())
        self.D(n2, "(kolor dotyczy też aplikacji w telefonie)").pack(side="left", padx=6)
        ttk.Checkbutton(net, text="Nie usypiaj komputera, gdy serwer działa",
                        variable=self.awake).pack(anchor="w", pady=(6, 0))
        ttk.Checkbutton(net, text="Uruchom serwer automatycznie po starcie programu",
                        variable=self.autostart).pack(anchor="w")

    def build_tab_devices(self):
        page = ttk.Frame(self.nb, padding=10)
        self.nb.add(page, text="  📱  Urządzenia  ")
        ttk.Label(page, text="Urządzenia połączone z serwerem. Zaznacz wiersz, aby wylogować lub zablokować urządzenie."
                  ).pack(anchor="w", pady=(0, 6))
        cols = ("dev", "ip", "st", "act", "down", "up")
        self.tree = ttk.Treeview(page, columns=cols, show="headings", selectmode="extended")
        for cid, title, w in (("dev", "Urządzenie", 280), ("ip", "Adres IP", 120), ("st", "Status", 90),
                              ("act", "Aktywność", 100), ("down", "Pobrano", 80), ("up", "Wysłano", 80)):
            self.tree.heading(cid, text=title)
            self.tree.column(cid, width=w, anchor="w")
        self.tree.pack(fill="both", expand=True)
        bf = ttk.Frame(page)
        bf.pack(fill="x", pady=(8, 0))
        ttk.Button(bf, text="Wyloguj zaznaczone", command=self.kick_selected).pack(side="left")
        ttk.Button(bf, text="Zablokuj IP zaznaczonych",
                   command=lambda: self.kick_selected(True)).pack(side="left", padx=6)
        ttk.Button(bf, text="Odblokuj wszystkie IP", command=self.unblock_all).pack(side="left")
        ttk.Button(bf, text="Wyloguj wszystkich", command=self.kick_all).pack(side="right")

    def build_tab_clip(self):
        page = ttk.Frame(self.nb, padding=10)
        self.clip_page = page
        self.nb.add(page, text="  📋  Schowek  ")
        ttk.Label(page, text="Wspólny schowek: wyślij tekst lub link na telefon. "
                             "Tekst wysłany z telefonu pojawi się tutaj."
                  ).pack(anchor="w", pady=(0, 6))
        self.clip_text = tk.Text(page, height=12, wrap="word", font=("Segoe UI", 11), relief="flat",
                                 highlightthickness=1, padx=8, pady=8)
        self.clip_text.pack(fill="both", expand=True)
        bf = ttk.Frame(page)
        bf.pack(fill="x", pady=(8, 0))
        ttk.Button(bf, text="⬇ Wyślij na telefon", command=self.clip_send).pack(side="left")
        ttk.Button(bf, text="Wklej ze schowka Windows", command=self.clip_paste).pack(side="left", padx=6)
        ttk.Button(bf, text="Kopiuj do schowka Windows", command=self.clip_copy).pack(side="left")
        ttk.Button(bf, text="Wyczyść", command=lambda: self.clip_text.delete("1.0", "end")).pack(side="right")

    def build_tab_log(self):
        page = ttk.Frame(self.nb, padding=10)
        self.nb.add(page, text="  📜  Dziennik  ")
        self.log = tk.Text(page, state="disabled", wrap="none", font=("Consolas", 9), relief="flat",
                           highlightthickness=1)
        sb = ttk.Scrollbar(page, command=self.log.yview)
        self.log.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.log.pack(side="left", fill="both", expand=True)

    def build_tab_help(self):
        page = ttk.Frame(self.nb, padding=10)
        self.nb.add(page, text="  ❓  Pomoc  ")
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
                self.nb.tab(self.clip_page, text="  📋  Schowek  ")
        except tk.TclError:
            pass

    # ---------- ustawienia ----------
    def update_mode(self):
        st = "normal" if self.mode.get() == "folder" else "disabled"
        self.folder_entry.configure(state=st)
        self.folder_btn.configure(state=st)

    def pick_folder(self):
        d = filedialog.askdirectory(title="Wybierz folder do udostępnienia",
                                    initialdir=self.folder.get() or os.path.expanduser("~"))
        if d:
            self.folder.set(os.path.normpath(d))

    def pick_updir(self):
        d = filedialog.askdirectory(title="Gdzie zapisywać pliki z telefonu",
                                    initialdir=os.path.expanduser("~"))
        if d:
            self.updir.set(os.path.normpath(d))

    def copy_url(self):
        if self.url_var.get():
            self.root.clipboard_clear()
            self.root.clipboard_append(self.url_var.get())
            self.add_log("Adres skopiowany do schowka.")

    def open_local(self):
        if not (self.running and self.share):
            messagebox.showinfo(APP_NAME, "Najpierw uruchom serwer.")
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
            messagebox.showinfo(APP_NAME, "Ta funkcja działa tylko w Windows.")
            return
        try:
            port = int(self.port.get())
        except ValueError:
            port = 8080
        last = min(port + 19, 65535)
        rule = "LAN Serwer Plikow"
        args = ('/c netsh advfirewall firewall delete rule name="%s" >nul 2>&1 & '
                'netsh advfirewall firewall add rule name="%s" dir=in action=allow protocol=TCP '
                'localport=%d-%d profile=private,domain') % (rule, rule, port, last)
        try:
            import ctypes
            res = ctypes.windll.shell32.ShellExecuteW(None, "runas", "cmd.exe", args, None, 0)
            if res > 32:
                self.add_log("Dodano regułę Zapory dla portów %d-%d (sieć prywatna)." % (port, last))
                messagebox.showinfo(APP_NAME,
                                    "Zatwierdziłeś okno UAC? Reguła zostanie dodana w tle.\n\n"
                                    "Pamiętaj: sieć Wi-Fi musi mieć w Windows typ „Prywatna”.")
            else:
                messagebox.showwarning(APP_NAME, "Nie uzyskano uprawnień administratora.")
        except Exception as e:
            messagebox.showerror(APP_NAME, "Nie udało się dodać reguły:\n%s" % e)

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
            messagebox.showerror(APP_NAME, "Wybrany folder do udostępnienia nie istnieje.")
            return
        updir = self.updir.get().strip()
        if not updir:
            messagebox.showerror(APP_NAME, "Podaj folder zapisu plików z telefonu.")
            return
        try:
            os.makedirs(updir, exist_ok=True)
        except OSError as e:
            messagebox.showerror(APP_NAME, "Nie można utworzyć folderu zapisu:\n%s" % e)
            return
        try:
            port = int(self.port.get())
            if not 1024 <= port <= 65535:
                raise ValueError
        except ValueError:
            messagebox.showerror(APP_NAME, "Port musi być liczbą od 1024 do 65535.")
            return
        pin = self.pin_in.get().strip()
        if pin and not (pin.isdigit() and 4 <= len(pin) <= 8):
            messagebox.showerror(APP_NAME, "PIN musi składać się z 4–8 cyfr (albo zostaw puste pole).")
            return
        if not pin:
            pin = "%06d" % secrets.randbelow(10 ** 6)
        if mode == "all":
            if not messagebox.askyesno(
                    APP_NAME,
                    "Wybrano udostępnianie CAŁEGO komputera.\n\n"
                    "Każdy, kto zna PIN i jest w Twojej sieci, będzie mógł przeglądać "
                    "i pobierać wszystkie pliki z dysków.\n\nKontynuować?"):
                return
        if self.allow_man.get():
            if not messagebox.askyesno(
                    APP_NAME,
                    "Włączono zarządzanie plikami z telefonu.\n\n"
                    "Zalogowane urządzenie będzie mogło USUWAĆ i zmieniać nazwy plików.\n\nKontynuować?"):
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
            messagebox.showerror(APP_NAME, "Nie można uruchomić serwera na porcie %d:\n%s" % (port, last_err))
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

        self.btn.configure(text="■  ZATRZYMAJ SERWER", style="Stop.TButton")
        self.pill.configure(text="●  DZIAŁA", bg="#16a34a")
        self.set_controls(False)
        self.status_var.set("● Serwer działa")
        self.pin_var.set(share.pin)
        self.refresh_qr()
        self.add_log("Serwer uruchomiony na porcie %d." % port)
        self.add_log("Udostępniono: %s" % ("cały komputer" if mode == "all" else folder))
        self.add_log("Pliki z telefonu trafiają do: %s" % updir)
        self.add_log("Jeśli telefon się nie łączy: kliknij „Napraw Zaporę” lub zezwól w oknie Windows.")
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
        self.btn.configure(text="▶  URUCHOM SERWER", style="Accent.TButton")
        self.pill.configure(text="●  ZATRZYMANY", bg="#64748b")
        self.set_controls(True)
        self.status_var.set("Serwer zatrzymany")
        self.url_var.set("")
        self.alt_var.set("")
        self.pin_var.set("------")
        self.clients_var.set("Aktywne urządzenia: 0")
        self.stats_var.set("")
        self.qr_label.configure(image="", text="Kod QR pojawi się\npo uruchomieniu serwera",
                                width=30, height=13)
        self.qr_img = None
        self.refresh_devices()
        self.add_log("Serwer zatrzymany.")

    def refresh_qr(self):
        if not self.running or not self.share:
            return
        port = self.port.get()
        base = "http://%s:%s" % (self.ip_var.get(), port)
        self.url_var.set(base)
        self.alt_var.set("lub: http://%s:%s" % (socket.gethostname(), port))
        url = base + "/login" + (("?pin=" + self.share.pin) if self.qr_pin.get() else "")
        img = make_qr_photo(url)
        if img is not None:
            self.qr_img = img  # trzeba trzymać referencję
            self.qr_label.configure(image=img, text="", width=img.width(), height=img.height())
        else:
            self.qr_label.configure(image="", width=30, height=13,
                                    text="Brak biblioteki 'segno'\n(kod QR niedostępny)\n\nWpisz adres ręcznie\nw telefonie.")

    def new_pin(self):
        if not self.running or not self.share:
            return
        if not messagebox.askyesno(APP_NAME, "Wygenerować nowy PIN i wylogować wszystkie urządzenia?"):
            return
        sh = self.share
        sh.pin = "%06d" % secrets.randbelow(10 ** 6)
        sh.sessions.clear()
        self.pin_var.set(sh.pin)
        self.refresh_qr()
        self.add_log("Wygenerowano nowy PIN. Wszystkie urządzenia wylogowano.")

    # ---------- urządzenia ----------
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
                act = "teraz"
            elif ago < 90:
                act = "%d s temu" % ago
            elif ago < 5400:
                act = "%d min temu" % (ago // 60)
            else:
                act = "%d godz. temu" % (ago // 3600)
            status = {"ok": "aktywne", "pending": "oczekuje", "denied": "odrzucone"}.get(s.state, s.state)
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
                self.add_log("Wylogowano urządzenie: %s (%s)" % (s.device, s.ip))
                if block:
                    sh.blocked.add(s.ip)
                    for k in [k for k, v in list(sh.sessions.items()) if v.ip == s.ip]:
                        sh.sessions.pop(k, None)
                    self.add_log("Zablokowano adres IP: %s" % s.ip)
        self.refresh_devices()

    def kick_all(self):
        if self.share:
            self.share.sessions.clear()
            self.add_log("Wylogowano wszystkie urządzenia.")
            self.refresh_devices()

    def unblock_all(self):
        if self.share:
            self.share.blocked.clear()
            self.add_log("Odblokowano wszystkie adresy IP.")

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
                    APP_NAME, "Urządzenie chce się połączyć:\n\n%s\nAdres IP: %s\n\nZezwolić na dostęp?"
                    % (s.device, s.ip), parent=self.root)
                if s.state == "pending":
                    s.state = "ok" if ok else "denied"
                self.add_log("%s urządzenie: %s (%s)" % ("Zatwierdzono" if ok else "Odrzucono", s.device, s.ip))
                return

    # ---------- schowek ----------
    def clip_send(self):
        sh = self.share
        if not sh:
            messagebox.showinfo(APP_NAME, "Najpierw uruchom serwer.")
            return
        sh.clip = self.clip_text.get("1.0", "end-1c")
        sh.clip_ver += 1
        sh.clip_from = "pc"
        self.seen_clip = sh.clip_ver
        self.add_log("Tekst ze schowka wysłany na telefony (%d znaków)." % len(sh.clip))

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
        self.add_log("Skopiowano tekst do schowka Windows.")

    # ---------- pętla odświeżania ----------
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
                self.clients_var.set("Aktywne urządzenia: %d" % sh.active_clients())
                dt = now - self.last_t
                if dt >= 1.0:
                    self.speed = ((sh.out_bytes - self.last_out) / dt, (sh.in_bytes - self.last_in) / dt)
                    self.last_t, self.last_out, self.last_in = now, sh.out_bytes, sh.in_bytes
                self.stats_var.set("↓ do telefonów: %s/s   ↑ z telefonów: %s/s\nRazem wysłano: %s  •  odebrano: %s" % (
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
                        self.add_log("Odebrano tekst z telefonu (zakładka Schowek).")
                        if self.nb.index("current") != self.nb.index(self.clip_page):
                            self.nb.tab(self.clip_page, text="  📋  Schowek ●  ")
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
            if not messagebox.askyesno(APP_NAME, "Serwer działa. Zatrzymać go i zamknąć program?"):
                return
            self.stop()
        self.save()
        self.root.destroy()


def main():
    # --- UKRYWANIE OKNA CMD ---
    # (przy budowaniu z --noconsole nie ma czego ukrywać; podczas testów
    #  przez "py serwer_plikow.py" ta linijka ukryje też Twoje okno CMD -
    #  na czas testów możesz ten blok zakomentować)
    if os.name == "nt":
        try:
            import ctypes
            hwnd = ctypes.windll.kernel32.GetConsoleWindow()
            if hwnd:
                ctypes.windll.user32.ShowWindow(hwnd, 0)   # 0 = ukryj
        except Exception:
            pass
    # --------------------------
    if os.name == "nt":
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)   # ostre okno na ekranach HiDPI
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
#  Twórca: IG: @noitalianbrainrot
# ==========================================================================
