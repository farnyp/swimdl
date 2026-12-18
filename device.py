"""Find the OpenSwim Pro when it's plugged in, list the library, copy music over.

The OpenSwim Pro shows up as a USB drive. It plays files in the order they were
written to the drive, so everything is copied in name order (playlist tracks
are numbered "01 - ...", "02 - ...").
"""

import glob
import os
import re
import shutil
import string
import subprocess
import sys

IS_WIN = os.name == "nt"
IS_MAC = sys.platform == "darwin"
AUDIO_EXT = (".mp3", ".m4a", ".aac", ".flac", ".wav", ".wma")
_SWIM_RE = re.compile(r"swim|shokz|openswim", re.I)


def _sortkey(name):
    return name.lower()


# --------------------------------------------------------------------------
# Drives
# --------------------------------------------------------------------------

def _win_drives():
    import ctypes
    k32 = ctypes.windll.kernel32
    mask = k32.GetLogicalDrives()
    out = []
    for i, letter in enumerate(string.ascii_uppercase):
        if not mask & (1 << i) or letter in "AB":
            continue
        root = f"{letter}:\\"
        if k32.GetDriveTypeW(root) != 2:  # DRIVE_REMOVABLE
            continue
        label = ctypes.create_unicode_buffer(261)
        fs = ctypes.create_unicode_buffer(261)
        if not k32.GetVolumeInformationW(root, label, 261, None, None, None, fs, 261):
            continue  # empty card reader etc.
        out.append((root, label.value or "USB drive"))
    return out


def _posix_drives():
    roots = []
    if IS_MAC:
        roots = glob.glob("/Volumes/*")
    else:
        user = os.environ.get("USER", "")
        roots = glob.glob(f"/media/{user}/*") + glob.glob(f"/run/media/{user}/*")
    out = []
    for r in roots:
        if os.path.islink(r) or not os.path.ismount(r):
            continue  # "Macintosh HD" is a symlink to /
        out.append((r, os.path.basename(r)))
    return out


def list_drives():
    try:
        drives = _win_drives() if IS_WIN else _posix_drives()
    except Exception:
        drives = []
    result = []
    for root, label in drives:
        try:
            usage = shutil.disk_usage(root)
        except OSError:
            continue
        result.append({
            "path": root, "label": label,
            "free": usage.free, "total": usage.total,
            "openswim": bool(_SWIM_RE.search(label)),
            "tracks": count_audio(root),
        })
    result.sort(key=lambda d: not d["openswim"])
    return result


def is_drive(path):
    norm = os.path.normcase(os.path.abspath(path))
    return any(os.path.normcase(os.path.abspath(d["path"])) == norm for d in list_drives())


def count_audio(root, limit=20000):
    n = 0
    for dirpath, dirnames, files in os.walk(root):
        dirnames[:] = [d for d in dirnames if not d.startswith((".", "$", "System Volume"))]
        n += sum(1 for f in files if f.lower().endswith(AUDIO_EXT) and not f.startswith("._"))
        if n > limit:
            break
    return n


def eject(root):
    if IS_MAC:
        r = subprocess.run(["diskutil", "eject", root], capture_output=True, text=True)
        return r.returncode == 0, (r.stdout + r.stderr).strip()
    if IS_WIN:
        letter = root[:2]
        ps = ("$d=(New-Object -ComObject Shell.Application).Namespace(17).ParseName('%s');"
              "if($d){$d.InvokeVerb('Eject')}" % letter)
        subprocess.run(["powershell", "-NoProfile", "-Command", ps],
                       capture_output=True, creationflags=0x08000000)
        import time
        for _ in range(10):
            time.sleep(0.5)
            if not os.path.exists(root):
                return True, ""
        return False, "Windows didn't eject it - close any windows showing the drive and try again."
    r = subprocess.run(["udisksctl", "unmount", "-b", root], capture_output=True, text=True)
    return r.returncode == 0, r.stderr.strip()


# --------------------------------------------------------------------------
# Library
# --------------------------------------------------------------------------

def library(root):
    """Folders (playlists/albums) and loose tracks in the download folder."""
    items = []
    if not os.path.isdir(root):
        return items
    for name in sorted(os.listdir(root), key=_sortkey):
        path = os.path.join(root, name)
        if name.startswith("."):
            continue
        if os.path.isdir(path):
            files = [f for f in os.listdir(path) if f.lower().endswith(AUDIO_EXT) and not f.startswith(".")]
            if not files:
                continue
            size = sum(os.path.getsize(os.path.join(path, f)) for f in files)
            items.append({"name": name, "folder": True, "count": len(files), "size": size,
                          "mtime": os.path.getmtime(path)})
        elif name.lower().endswith(AUDIO_EXT):
            items.append({"name": name, "folder": False, "count": 1,
                          "size": os.path.getsize(path), "mtime": os.path.getmtime(path)})
    return items


def open_in_file_browser(path):
    os.makedirs(path, exist_ok=True)
    if IS_WIN:
        os.startfile(path)
    elif IS_MAC:
        subprocess.Popen(["open", path])
    else:
        subprocess.Popen(["xdg-open", path])


# --------------------------------------------------------------------------
# Copy to device
# --------------------------------------------------------------------------

def plan_copy(lib_root, names, device_root):
    """List (src, dst, size) pairs still missing on the device, in play order."""
    pairs = []
    for name in sorted(names, key=_sortkey):
        src = os.path.join(lib_root, name)
        if os.path.isdir(src):
            for f in sorted(os.listdir(src), key=_sortkey):
                if f.lower().endswith(AUDIO_EXT) and not f.startswith("."):
                    pairs.append((os.path.join(src, f), os.path.join(device_root, name, f)))
        elif os.path.isfile(src):
            pairs.append((src, os.path.join(device_root, name)))
    todo = []
    for src, dst in pairs:
        size = os.path.getsize(src)
        if os.path.exists(dst) and os.path.getsize(dst) == size:
            continue
        todo.append((src, dst, size))
    return todo


def copy_files(todo, on_progress=None, cancel=None):
    """Copy (src, dst, size) pairs. Data only - no macOS '._' metadata files."""
    total = sum(s for _, _, s in todo) or 1
    done = 0
    for i, (src, dst, size) in enumerate(todo):
        if cancel is not None and cancel.is_set():
            return False
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        tmp = dst + ".part"
        with open(src, "rb") as fi, open(tmp, "wb") as fo:
            while True:
                buf = fi.read(1 << 20)
                if not buf:
                    break
                fo.write(buf)
                done += len(buf)
                if on_progress:
                    on_progress(done / total, i, os.path.basename(dst))
            fo.flush()
            os.fsync(fo.fileno())
        if os.path.exists(dst):
            os.remove(dst)
        os.replace(tmp, dst)
    return True


def clean_mac_junk(device_root):
    """Remove macOS '._name' sidecar files (the player may try to play them).

    Only removes a '._x' file when the real 'x' sits next to it.
    """
    removed = 0
    for dirpath, dirnames, files in os.walk(device_root):
        dirnames[:] = [d for d in dirnames if not d.startswith((".", "$", "System Volume"))]
        names = set(files)
        for f in files:
            if f.startswith("._") and f[2:] in names | set(dirnames):
                try:
                    os.remove(os.path.join(dirpath, f))
                    removed += 1
                except OSError:
                    pass
    return removed
