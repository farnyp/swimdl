"""Build the shareable apps.

    python packaging/build.py mac        -> dist/SwimDL-Mac.zip      (SwimDL.app inside)
    python packaging/build.py windows    -> dist/SwimDL-Windows.exe  (needs PyInstaller, run on Windows)
    python packaging/build.py all

The Mac app can be built on any OS: it is a plain app bundle whose launcher is a
shell script, zipped with the right Unix permissions.
"""

import os
import shutil
import stat
import subprocess
import sys
import time
import zipfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PKG = os.path.join(ROOT, "packaging")
DIST = os.path.join(ROOT, "dist")
VERSION = (os.environ.get("SWIMDL_VERSION") or time.strftime("%Y.%m.%d")).lstrip("v")

# SwimDL's own files, shipped inside both apps.
APP_FILES = ["app.py", "engine.py", "device.py", "amazon_music.py", "ui.html",
             "requirements.txt", "icon.png", "icon.ico",
             # Ready-made copy of the one library PyPI only has as source code, so
             # setup never compiles anything (on a Mac that would pop up Apple's
             # "install developer tools" offer).
             "packaging/wheels/proxy_tools-0.1.0-py3-none-any.whl"]


def _read(path, mode="rb"):
    with open(path, mode) as f:
        return f.read()


def build_mac():
    os.makedirs(DIST, exist_ok=True)
    out = os.path.join(DIST, "SwimDL-Mac.zip")
    plist = _read(os.path.join(PKG, "mac", "Info.plist"), "r").replace("@VERSION@", VERSION)
    launcher = _read(os.path.join(PKG, "mac", "SwimDL")).replace(b"\r\n", b"\n")
    entries = [
        ("SwimDL.app/Contents/Info.plist", plist.encode(), 0o644),
        ("SwimDL.app/Contents/PkgInfo", b"APPL????", 0o644),
        ("SwimDL.app/Contents/MacOS/SwimDL", launcher, 0o755),
        ("SwimDL.app/Contents/Resources/icon.icns", _read(os.path.join(ROOT, "icon.icns")), 0o644),
    ]
    for name in APP_FILES:
        entries.append((f"SwimDL.app/Contents/Resources/app/{os.path.basename(name)}",
                        _read(os.path.join(ROOT, name)), 0o644))
    stamp = time.localtime()[:6]
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
        dirs = set()
        for path, _, _ in entries:
            parts = path.split("/")[:-1]
            for i in range(1, len(parts) + 1):
                dirs.add("/".join(parts[:i]) + "/")
        for d in sorted(dirs):
            zi = zipfile.ZipInfo(d, stamp)
            zi.create_system = 3
            zi.external_attr = (stat.S_IFDIR | 0o755) << 16 | 0x10
            z.writestr(zi, b"")
        for path, data, mode in entries:
            zi = zipfile.ZipInfo(path, stamp)
            zi.create_system = 3  # Unix, so macOS keeps the executable bit
            zi.compress_type = zipfile.ZIP_DEFLATED
            zi.external_attr = (stat.S_IFREG | mode) << 16
            z.writestr(zi, data)
    print("built", out, os.path.getsize(out), "bytes")
    return out


def build_windows():
    os.makedirs(DIST, exist_ok=True)
    work = os.path.join(ROOT, "build", "pyinstaller")
    shutil.rmtree(work, ignore_errors=True)
    sep = ";" if os.name == "nt" else ":"
    cmd = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean", "--onefile", "--windowed",
           "--name", "SwimDL", "--icon", os.path.join(ROOT, "icon.ico"),
           "--distpath", work + "-dist", "--workpath", work, "--specpath", work]
    for name in APP_FILES:
        cmd += ["--add-data", f"{os.path.join(ROOT, name)}{sep}app"]
    cmd.append(os.path.join(PKG, "windows", "launcher.py"))
    subprocess.run(cmd, check=True)
    out = os.path.join(DIST, "SwimDL-Windows.exe")
    shutil.copy2(os.path.join(work + "-dist", "SwimDL.exe"), out)
    print("built", out, os.path.getsize(out), "bytes")
    return out


if __name__ == "__main__":
    what = sys.argv[1] if len(sys.argv) > 1 else "all"
    if what in ("mac", "all"):
        build_mac()
    if what in ("windows", "all"):
        build_windows()
