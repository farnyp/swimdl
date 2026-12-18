"""SwimDL.exe - the Windows launcher.

Built into a single SwimDL.exe with PyInstaller (see packaging/build.py), with
SwimDL's own files bundled inside. The first time it runs it downloads what
SwimDL needs into %LOCALAPPDATA%\\SwimDL (a private copy of Python plus the
downloader libraries) while showing a small progress window. After that it
just opens SwimDL, refreshing the YouTube downloader at most once a day.
To uninstall: delete SwimDL.exe and %LOCALAPPDATA%\\SwimDL.
"""

import hashlib
import io
import os
import shutil
import subprocess
import sys
import threading
import time
import traceback
import urllib.request
import zipfile

UV_VERSION = "0.13.17"
# SHA-256 of the official uv downloads, from github.com/astral-sh/uv/releases.
# A download that doesn't match is never run.
UV_SHA256 = {
    "x86_64": "36f0b1614657755db8782842a627bc56f293a6275cfc5d14fa2d62b215646a55",
    "aarch64": "7f95115162af9e345304e9b4e3c7a24e0d0e1601220103b4fbffb7c1dd6adfe9",
}
# Always the Intel/AMD (x64) build of Python: ARM PCs run it through Windows'
# built-in emulation, and some libraries (deno) have no ARM build for Windows.
PY_VERSION = "cpython-3.12-windows-x86_64-none"
NO_WINDOW = 0x08000000
DETACHED = 0x00000008

BUNDLE = getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(__file__)))
PAYLOAD = os.path.join(BUNDLE, "app")
DATA = os.environ.get("SWIMDL_HOME") or os.path.join(
    os.environ.get("LOCALAPPDATA") or os.path.expanduser("~"), "SwimDL")
APP = os.path.join(DATA, "app")
UV = os.path.join(DATA, "bin", "uv.exe")
VENV = os.path.join(DATA, "venv")
PY = os.path.join(VENV, "Scripts", "python.exe")
PYW = os.path.join(VENV, "Scripts", "pythonw.exe")
LOG = os.path.join(DATA, "setup.log")
APP_LOG = os.path.join(DATA, "app.log")
# Only ready-made packages, never compile anything. The one library that's
# source-only on PyPI ships ready-made with the app (found via --find-links).
NO_BUILD = ("--only-binary", ":all:", "--find-links", APP)

ENV = dict(os.environ,
           UV_PYTHON_INSTALL_DIR=os.path.join(DATA, "python"),
           UV_CACHE_DIR=os.path.join(DATA, "cache"),
           UV_PYTHON_PREFERENCE="only-managed",
           UV_NO_CONFIG="1")


class SetupError(Exception):
    pass


def _log(msg):
    with open(LOG, "a", encoding="utf-8") as f:
        f.write(msg.rstrip() + "\n")


def _hash_dir(folder):
    h = hashlib.sha256()
    for name in sorted(os.listdir(folder)):
        with open(os.path.join(folder, name), "rb") as f:
            h.update(name.encode() + b"\0" + f.read())
    return h.hexdigest()


def _read(path):
    try:
        with open(path, encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return ""


def _write(path, text):
    with open(path, "w", encoding="utf-8") as f:
        f.write(text)


def _uv(*args):
    _log("> uv " + " ".join(args))
    with open(LOG, "a", encoding="utf-8") as log:
        r = subprocess.run([UV, *args], env=ENV, stdout=log, stderr=subprocess.STDOUT,
                           creationflags=NO_WINDOW)
    return r.returncode == 0


def plan():
    """What needs doing before SwimDL can open: (needs_setup, needs_refresh)."""
    req_hash = hashlib.sha256(open(os.path.join(PAYLOAD, "requirements.txt"), "rb").read()).hexdigest()
    needs_setup = (not os.path.exists(UV) or not os.path.exists(PYW)
                   or _read(os.path.join(DATA, "req-hash")) != req_hash)
    stamp = os.path.join(DATA, "last-update")
    needs_refresh = not os.path.exists(stamp) or time.time() - os.path.getmtime(stamp) > 86400
    return needs_setup, needs_refresh, req_hash


def install_app_files():
    """Copy SwimDL's own files out of the exe (only when this exe is newer)."""
    want = _hash_dir(PAYLOAD)
    if _read(os.path.join(DATA, "app-hash")) == want and os.path.exists(os.path.join(APP, "app.py")):
        return
    os.makedirs(APP, exist_ok=True)
    for name in os.listdir(PAYLOAD):
        shutil.copy2(os.path.join(PAYLOAD, name), os.path.join(APP, name))
    _write(os.path.join(DATA, "app-hash"), want)


def setup(needs_setup, needs_refresh, req_hash, status):
    req = os.path.join(APP, "requirements.txt")
    if not os.path.exists(UV):
        status("Downloading setup tools...")
        arch = "aarch64" if os.environ.get("PROCESSOR_ARCHITECTURE", "").upper() == "ARM64" else "x86_64"
        url = (f"https://github.com/astral-sh/uv/releases/download/{UV_VERSION}/"
               f"uv-{arch}-pc-windows-msvc.zip")
        _log("Downloading " + url)
        try:
            with urllib.request.urlopen(url, timeout=60) as r:
                data = r.read()
            got = hashlib.sha256(data).hexdigest()
            if got != UV_SHA256[arch]:
                _log(f"uv checksum mismatch: got {got}, expected {UV_SHA256[arch]}")
                raise SetupError("The setup download didn't match what was expected, so SwimDL "
                                 "didn't use it. Check your connection and try again later.")
            with zipfile.ZipFile(io.BytesIO(data)) as z:
                os.makedirs(os.path.dirname(UV), exist_ok=True)
                with open(UV, "wb") as f:
                    f.write(z.read("uv.exe"))
        except SetupError:
            raise
        except Exception as e:
            _log(traceback.format_exc())
            raise SetupError("Couldn't download setup tools. Check your internet connection.") from e
    if needs_setup:
        if not os.path.exists(PYW):
            status("Downloading Python...")
            if not _uv("venv", "--python", PY_VERSION, VENV):
                # A half-finished earlier attempt can trip uv up: start Python over once.
                shutil.rmtree(ENV["UV_PYTHON_INSTALL_DIR"], ignore_errors=True)
                shutil.rmtree(VENV, ignore_errors=True)
                if not _uv("venv", "--python", PY_VERSION, VENV):
                    raise SetupError("Couldn't download Python. Check your internet connection.")
        status("Downloading SwimDL's parts (about a minute)...")
        if not _uv("pip", "install", "--python", PY, *NO_BUILD, "-r", req):
            raise SetupError("Couldn't download SwimDL's parts. Check your internet connection.")
        _write(os.path.join(DATA, "req-hash"), req_hash)
        _write(os.path.join(DATA, "last-update"), time.ctime())
    elif needs_refresh:
        status("Checking for updates...")
        if _uv("pip", "install", "--python", PY, *NO_BUILD, "--upgrade", "-r", req):  # offline? carry on
            _write(os.path.join(DATA, "last-update"), time.ctime())


def launch():
    """Start SwimDL. Returns None once it's running, or an error message if it quit at once."""
    try:
        if os.path.getsize(APP_LOG) > 1_000_000:
            os.remove(APP_LOG)
    except OSError:
        pass
    env = dict(os.environ, SWIMDL_LOG=APP_LOG, PYTHONDONTWRITEBYTECODE="1")
    proc = subprocess.Popen([PYW, os.path.join(APP, "app.py"), "--window"], cwd=APP, env=env,
                            creationflags=DETACHED | NO_WINDOW, close_fds=True)
    for _ in range(40):  # it's up once it answers, or once it has run for a while
        time.sleep(0.25)
        code = proc.poll()
        if code is not None:
            return None if code == 0 else f"SwimDL stopped while starting (code {code})."
        try:
            with urllib.request.urlopen("http://127.0.0.1:8642/api/state", timeout=1):
                return None
        except Exception:
            pass
    return None


def _error_box(text, log):
    import tkinter as tk
    from tkinter import messagebox
    root = tk.Tk()
    root.withdraw()
    messagebox.showerror("SwimDL couldn't start", f"{text}\n\nDetails: {log}")
    root.destroy()


def run_with_window(work):
    """Run work(status) in a thread while showing a small progress window."""
    import tkinter as tk
    from tkinter import ttk, messagebox

    root = tk.Tk()
    root.title("SwimDL")
    try:
        root.iconbitmap(os.path.join(PAYLOAD, "icon.ico"))
    except Exception:
        pass
    root.resizable(False, False)
    root.configure(bg="#ffffff", padx=26, pady=22)
    tk.Label(root, text="Getting SwimDL ready", font=("Segoe UI Semibold", 13), bg="#ffffff",
             fg="#17222d").pack(anchor="w")
    msg = tk.StringVar(value="Starting...")
    tk.Label(root, textvariable=msg, font=("Segoe UI", 10), bg="#ffffff", fg="#66778a",
             width=46, anchor="w").pack(anchor="w", pady=(4, 12))
    bar = ttk.Progressbar(root, mode="indeterminate", length=380)
    bar.pack()
    bar.start(12)
    tk.Label(root, text="The first start takes a minute or two. It only happens once.",
             font=("Segoe UI", 9), bg="#ffffff", fg="#95a3b2").pack(anchor="w", pady=(12, 0))
    root.update_idletasks()
    x = (root.winfo_screenwidth() - root.winfo_width()) // 2
    y = (root.winfo_screenheight() - root.winfo_height()) // 3
    root.geometry(f"+{x}+{y}")

    result = {}

    def worker():
        try:
            work(lambda s: root.after(0, msg.set, s))
            result["ok"] = True
        except Exception as e:
            result["error"] = e
        root.after(0, root.quit)

    threading.Thread(target=worker, daemon=True).start()
    root.mainloop()
    root.withdraw()
    if "error" in result:
        e = result["error"]
        text = str(e) if isinstance(e, SetupError) else f"Something went wrong: {e}"
        messagebox.showerror("SwimDL couldn't start", f"{text}\n\nDetails: {LOG}")
        root.destroy()
        return False
    root.destroy()
    return True


def main():
    os.makedirs(DATA, exist_ok=True)
    _write(LOG, f"SwimDL launcher {time.ctime()}\n")
    install_app_files()
    needs_setup, needs_refresh, req_hash = plan()
    if needs_setup or needs_refresh:
        if not run_with_window(lambda status: setup(needs_setup, needs_refresh, req_hash, status)):
            sys.exit(1)
    err = launch()
    if err:
        _error_box(err + " Try opening it again.", APP_LOG)
        sys.exit(1)


if __name__ == "__main__":
    main()
