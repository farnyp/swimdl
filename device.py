"""Music players and USB drives: find them, list the library, copy music over.

Any device that shows up as a drive works: MP3 players, swim and sports
headphones, USB sticks, SD cards, car stereos' USB sticks. Many simple players
play files in the order they were written to the drive, so everything is
copied in name order (album and playlist tracks are numbered "01 - ...").
"""

import getpass
import glob
import os
import plistlib
import shutil
import string
import re
import subprocess
import sys

IS_WIN = os.name == "nt"
IS_MAC = sys.platform == "darwin"
AUDIO_EXT = (".mp3", ".m4a", ".aac", ".flac", ".wav", ".wma", ".ogg", ".opus")
_SKIP_DIRS = (".", "$", "System Volume", "LOST.DIR", "Android")


def _sortkey(name):
    return name.lower()


# --------------------------------------------------------------------------
# Drives
# --------------------------------------------------------------------------

DRIVE_REMOVABLE, DRIVE_FIXED = 2, 3
BUS_USB, BUS_SD, BUS_MMC = 7, 12, 13


def _win_bus_type(letter):
    """Bus type of a drive letter (7 = USB, 12 = SD), or None if it can't be read."""
    import ctypes
    from ctypes import wintypes
    k32 = ctypes.windll.kernel32
    k32.CreateFileW.restype = wintypes.HANDLE
    h = k32.CreateFileW(f"\\\\.\\{letter}:", 0, 3, None, 3, 0, None)  # no access, share r/w, open existing
    if h in (None, wintypes.HANDLE(-1).value):
        return None
    try:
        query = (ctypes.c_ulong * 3)(0, 0, 0)  # StorageDeviceProperty, PropertyStandardQuery
        out = ctypes.create_string_buffer(1024)
        got = wintypes.DWORD()
        ok = k32.DeviceIoControl(wintypes.HANDLE(h), 0x2D1400, query, ctypes.sizeof(query),
                                 out, ctypes.sizeof(out), ctypes.byref(got), None)
        if not ok or got.value < 32:
            return None
        return int.from_bytes(out.raw[28:32], "little")  # STORAGE_DEVICE_DESCRIPTOR.BusType
    finally:
        k32.CloseHandle(wintypes.HANDLE(h))


def _win_drives():
    import ctypes
    k32 = ctypes.windll.kernel32
    mask = k32.GetLogicalDrives()
    system = (os.environ.get("SystemDrive") or "C:")[:1].upper()
    out = []
    for i, letter in enumerate(string.ascii_uppercase):
        if not mask & (1 << i) or letter in "AB" or letter == system:
            continue
        root = f"{letter}:\\"
        kind = k32.GetDriveTypeW(root)
        if kind == DRIVE_FIXED:
            # Some players and every USB hard drive report "fixed": keep only USB/SD ones.
            try:
                if _win_bus_type(letter) not in (BUS_USB, BUS_SD, BUS_MMC):
                    continue
            except Exception:
                continue
        elif kind != DRIVE_REMOVABLE:
            continue
        label = ctypes.create_unicode_buffer(261)
        fs = ctypes.create_unicode_buffer(261)
        if not k32.GetVolumeInformationW(root, label, 261, None, None, None, fs, 261):
            continue  # empty card reader etc.
        out.append((root, label.value or f"USB drive ({letter}:)"))
    return out


_mac_cache = {}


def _mac_is_device(path):
    """True for USB drives and SD cards; False for disk images, network shares, the system disk."""
    try:
        key = (path, os.stat(path).st_dev)
    except OSError:
        return False
    if key not in _mac_cache:
        try:
            r = subprocess.run(["diskutil", "info", "-plist", path], capture_output=True, timeout=5)
            info = plistlib.loads(r.stdout) if r.returncode == 0 else {}
        except Exception:
            info = {}
        proto = str(info.get("BusProtocol") or info.get("DeviceProtocol") or "")
        internal = info.get("Internal", True)
        _mac_cache[key] = bool(info) and proto != "Disk Image" and (
            not internal or info.get("RemovableMedia") or info.get("Ejectable")
            or proto in ("USB", "Secure Digital"))
    return _mac_cache[key]


def _posix_drives():
    if IS_MAC:
        roots = glob.glob("/Volumes/*")
    else:
        user = os.environ.get("USER") or getpass.getuser()
        roots = glob.glob(f"/media/{user}/*") + glob.glob(f"/run/media/{user}/*") + glob.glob("/media/*/")
        roots = [r.rstrip("/") for r in roots if os.path.basename(r.rstrip("/")) != user]
    out = []
    for r in sorted(set(roots)):
        if os.path.islink(r) or not os.path.ismount(r):
            continue  # "Macintosh HD" is a symlink to /
        if IS_MAC and not _mac_is_device(r):
            continue
        out.append((r, os.path.basename(r)))
    return out


def list_drives():
    """Plugged-in devices, ones that already hold music first."""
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
            "tracks": count_audio(root),
        })
    result.sort(key=lambda d: (d["tracks"] == 0, d["label"].lower()))
    return result


def is_drive(path):
    if not path:
        return False
    norm = os.path.normcase(os.path.abspath(path))
    return any(os.path.normcase(os.path.abspath(d["path"])) == norm for d in list_drives())


def count_audio(root, limit=20000):
    n = 0
    for dirpath, dirnames, files in os.walk(root):
        dirnames[:] = [d for d in dirnames if not d.startswith(_SKIP_DIRS)]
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
        if not re.fullmatch(r"[A-Za-z]:", letter):  # it goes into a PowerShell command
            return False, "That isn't a drive letter."
        ps = ("$d=(New-Object -ComObject Shell.Application).Namespace(17).ParseName('%s');"
              "if($d){$d.InvokeVerb('Eject')}" % letter)
        subprocess.run(["powershell", "-NoProfile", "-Command", ps],
                       capture_output=True, creationflags=0x08000000)
        import time
        for _ in range(10):
            time.sleep(0.5)
            if not os.path.exists(root):
                return True, ""
        return False, "Windows didn't eject it. Close any windows showing the drive and try again."
    r = subprocess.run(["udisksctl", "unmount", "-b", root], capture_output=True, text=True)
    if r.returncode != 0:  # udisksctl wants the block device; fall back to the mount point
        r = subprocess.run(["umount", root], capture_output=True, text=True)
    return r.returncode == 0, r.stderr.strip()


# --------------------------------------------------------------------------
# Library
# --------------------------------------------------------------------------

def _audio_files(folder):
    return [f for f in os.listdir(folder) if f.lower().endswith(AUDIO_EXT) and not f.startswith(".")]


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
            files = _audio_files(path)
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

def safe_subfolder(sub):
    """A folder inside the device given by the user ('Music', 'MUSIC/Swim'), or '' for the top."""
    parts = [p.strip() for p in str(sub or "").replace("\\", "/").split("/")]
    parts = [p for p in parts if p and p not in (".", "..") and ":" not in p]
    return os.path.join(*parts) if parts else ""


def plan_copy(lib_root, names, device_root, subfolder=""):
    """List (src, dst, size) items still missing on the device, in play order."""
    dest = os.path.join(device_root, safe_subfolder(subfolder))
    pairs = []
    for name in sorted(names, key=_sortkey):
        src = os.path.join(lib_root, name)
        if os.path.isdir(src):
            for f in sorted(_audio_files(src), key=_sortkey):
                pairs.append((os.path.join(src, f), os.path.join(dest, name, f)))
        elif os.path.isfile(src):
            pairs.append((src, os.path.join(dest, name)))
    todo = []
    for src, dst in pairs:
        size = os.path.getsize(src)
        if os.path.exists(dst) and os.path.getsize(dst) == size:
            continue
        todo.append((src, dst, size))
    return todo


def copy_files(todo, on_progress=None, cancel=None):
    """Copy (src, dst, size) items. Data only, no macOS '._' metadata files.

    Each file is written as 'name.part' and renamed when complete, so a pulled
    cable never leaves a half file that looks finished.
    """
    total = sum(s for _, _, s in todo) or 1
    done = 0
    for i, (src, dst, size) in enumerate(todo):
        if cancel is not None and cancel.is_set():
            return False
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        tmp = dst + ".part"
        try:
            with open(src, "rb") as fi, open(tmp, "wb") as fo:
                while True:
                    if cancel is not None and cancel.is_set():
                        break
                    buf = fi.read(1 << 20)
                    if not buf:
                        break
                    fo.write(buf)
                    done += len(buf)
                    if on_progress:
                        on_progress(done / total, i, os.path.basename(dst))
                fo.flush()
                os.fsync(fo.fileno())
            if cancel is not None and cancel.is_set():
                os.remove(tmp)
                return False
            if os.path.exists(dst):
                os.remove(dst)
            os.replace(tmp, dst)
        except BaseException:
            try:
                os.remove(tmp)
            except OSError:
                pass
            raise
    return True


def clean_mac_junk(device_root):
    """Remove macOS '._name' sidecar files (players may try to play them).

    Only removes a '._x' file when the real 'x' sits next to it.
    """
    removed = 0
    for dirpath, dirnames, files in os.walk(device_root):
        dirnames[:] = [d for d in dirnames if not d.startswith(_SKIP_DIRS)]
        names = set(files) | set(dirnames)
        for f in files:
            if f.startswith("._") and f[2:] in names:
                try:
                    os.remove(os.path.join(dirpath, f))
                    removed += 1
                except OSError:
                    pass
    return removed
