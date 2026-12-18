"""SwimDL - find music, save it as MP3 and copy it to any music player or USB drive.

Run it as a desktop app (python app.py --window, which the SwimDL apps do), or
in your browser (python app.py). The page is served on 127.0.0.1 only, so
nothing is reachable from other computers.

Security: every API call needs a secret key that's made fresh at each launch.
Only the window SwimDL opens is given it, and it's kept in a file only your own
user account can read (for a second launch to hand over). Other programs,
other people's accounts on the same computer, and websites can't drive SwimDL
or read its settings. Settings and logs are readable by you alone.
"""

import atexit
import hmac
import json
import os
import secrets
import socket
import sys
import threading
import time
import traceback
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import device
import engine

VERSION = "1.1.3"
HOST = "127.0.0.1"
PORTS = range(8642, 8652)  # first free one; 8642 unless another program has it
PORT = PORTS[0]
APP_DIR = os.path.dirname(os.path.abspath(__file__))
CONFIG_PATH = os.path.join(os.path.expanduser("~"), ".swimdl.json")
if "--config" in sys.argv[:-1]:  # alternate settings file (handy for testing)
    CONFIG_PATH = sys.argv[sys.argv.index("--config") + 1]
# Where a running SwimDL leaves its port and key for a second launch to find.
SESSION_PATH = os.path.join(os.path.dirname(os.path.abspath(CONFIG_PATH)), ".swimdl-session")
TOKEN = secrets.token_urlsafe(32)  # this launch's API key
PARALLEL_TRACKS = 3


def write_private(path, text):
    """Write a file that only the current user can read (mode 600 on Mac/Linux;
    on Windows the user's own profile folder already keeps others out)."""
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(text)
    if os.name != "nt":
        os.chmod(path, 0o600)  # in case the file already existed with looser rights

# --------------------------------------------------------------------------
# Settings
# --------------------------------------------------------------------------

MUSIC = os.path.join(os.path.expanduser("~"), "Music")
settings = {
    "out_dir": os.path.join(MUSIC, "SwimDL"),
    "bitrate": "192k",
    "normalize": True,
    "cookies_browser": "",
    "device_folder": "",   # folder on the device to copy into ("" = top level)
}
LEGACY_OUT = os.path.join(MUSIC, "OpenSwim")  # default folder before 1.1


def load_settings():
    try:
        with open(CONFIG_PATH, encoding="utf-8") as f:
            saved = json.load(f)
        for k in settings:
            if k in saved and isinstance(saved[k], type(settings[k])):
                settings[k] = saved[k]
    except (OSError, ValueError):
        saved = {}
    if "out_dir" not in saved and device.library(LEGACY_OUT):
        settings["out_dir"] = LEGACY_OUT  # keep using the music an earlier version downloaded
    engine.COOKIES_BROWSER = settings["cookies_browser"]


def save_settings():
    try:
        write_private(CONFIG_PATH, json.dumps(settings, indent=2))
    except OSError:
        pass


# --------------------------------------------------------------------------
# Download jobs
# --------------------------------------------------------------------------

jobs = []
jobs_lock = threading.Lock()
_next_id = [1]
download_queue_event = threading.Event()
resolver_pool = ThreadPoolExecutor(max_workers=2)


class Job:
    def __init__(self, url, hint=None):
        with jobs_lock:
            self.id = _next_id[0]
            _next_id[0] += 1
        self.url = url
        self.hint = hint or {}
        self.kind = engine.classify(url) or "unknown"
        self.source = engine.source_label(url)
        self.name = self.hint.get("title") or url
        self.status = "resolving"     # resolving > queued > running > done|partial|error|cancelled
        self.message = ""
        self.is_list = False
        self.folder = ""
        self.tracks = []
        self.cancel = threading.Event()
        self.added = time.time()

    def log(self, msg):
        self.message = msg

    def public(self):
        counts = {}
        for t in self.tracks:
            counts[t["status"]] = counts.get(t["status"], 0) + 1
        done = counts.get("done", 0) + counts.get("have", 0)
        active = [t for t in self.tracks if t["status"] in ("matching", "downloading")]
        progress = (done + sum(t["pct"] for t in active)) / len(self.tracks) if self.tracks else 0
        return {
            "id": self.id, "url": self.url, "kind": self.kind, "source": self.source, "name": self.name,
            "status": self.status, "message": self.message, "is_list": self.is_list,
            "total": len(self.tracks), "done": done,
            "failed": counts.get("failed", 0), "progress": round(progress, 4),
            "folder": os.path.basename(self.folder) if self.is_list else "",
            "tracks": [{k: t[k] for k in ("n", "title", "artist", "status", "pct", "note")}
                       for t in self.tracks],
        }


def add_job(url, hint=None):
    job = Job(url, hint)
    with jobs_lock:
        jobs.append(job)
    if job.kind == "unknown":
        job.status, job.message = "error", "That isn't a link I can read."
        return job
    resolver_pool.submit(_resolve_job, job)
    return job


def _resolve_job(job):
    try:
        h = job.hint
        if h.get("single") and h.get("title"):
            # A song picked from search: we already know what it is.
            artist, title = h.get("artist", ""), h["title"]
            if h.get("kind") == "videos":
                a2, t2 = engine.split_artist_title(title, artist)
                artist, title = a2 or artist, t2
            # Spotify audio is copy-protected: a Spotify pick is matched on YouTube Music.
            src = None if job.kind == "spotify" else job.url
            plan = {"name": title, "is_list": False,
                    "tracks": [engine._track(title, artist, h.get("duration"), h.get("album"), src)]}
        else:
            job.message = "Reading track list..."
            plan = engine.resolve(job.url, log=job.log)
        if not plan["tracks"]:
            raise ValueError("No tracks found there.")
        job.name = plan["name"] or job.name
        job.is_list = plan["is_list"]
        out = settings["out_dir"]
        job.folder = os.path.join(out, engine.sanitize(job.name)) if job.is_list else out
        width = max(2, len(str(len(plan["tracks"]))))
        for i, t in enumerate(plan["tracks"], 1):
            label = engine.track_label(t["artist"], t["title"])
            stem = engine.sanitize(f"{i:0{width}d} - {label}" if job.is_list else label)
            job.tracks.append({**t, "n": i, "stem": stem, "status": "pending", "pct": 0, "note": ""})
        job.message = ""
        job.status = "queued"
        download_queue_event.set()
    except Exception as e:
        job.status, job.message = "error", _friendly(e)


_AGE = ("confirm your age", "age-restricted", "age restricted", "inappropriate for some users")
_GONE = ("video unavailable", "is not available", "private video", "copyright", "blocked it",
         "has been removed", "this video is unavailable")


def _friendly(e):
    msg = str(e).replace("ERROR: ", "").strip()
    low = msg.lower()
    if any(k in low for k in _AGE):
        if engine.COOKIES_BROWSER:
            return f"Age-restricted, and the {engine.COOKIES_BROWSER} sign-in didn't unlock it. Make sure you're signed in to YouTube there."
        return "Age-restricted on YouTube. Turn on \"Use my browser's YouTube sign-in\" in Settings to get it."
    if "not a bot" in low:
        return "YouTube asked to confirm you're not a bot. Wait a few minutes, then retry."
    if "cookie" in low and ("database" in low or "decrypt" in low or "could not" in low or "failed" in low):
        return (f"Couldn't read your {engine.COOKIES_BROWSER or 'browser'} sign-in. "
                "Close that browser and retry, or pick Firefox in Settings.")
    if "no suitable extractor" in low or "unsupported url" in low:
        return ("SwimDL doesn't download from that website. Use a link from YouTube, "
                "YouTube Music, Spotify, SoundCloud, Bandcamp or another music site.")
    if "private" in low:
        return "That playlist or video is private."
    if "unavailable" in low or "not available" in low:
        return "Not available (removed, private or region-locked)."
    if "urlopen error" in low or "getaddrinfo" in low or "timed out" in low or "connection" in low:
        return "Network problem. Check your internet connection."
    return msg.splitlines()[0][:220] if msg else e.__class__.__name__


def _try_another_version(err):
    low = str(err).lower()
    return any(k in low for k in _AGE + _GONE)


def _download_one(job, t):
    if job.cancel.is_set():
        return
    t["retry_later"] = False
    target = os.path.join(job.folder, t["stem"] + ".mp3")
    if os.path.exists(target):
        t.update(status="have", pct=1, note="already downloaded")
        return

    def prog(frac, phase):
        t["pct"] = round(frac, 3)
        if phase == "converting":
            t["note"] = "converting to MP3" + (" + levelling volume" if settings["normalize"] else "")

    # Songs we matched ourselves (Spotify/Amazon) get up to 3 candidates: if the
    # best match is age-restricted or gone, the next-best version usually works.
    matched = not t["url"]
    tried = set()
    last_err = None
    for attempt in range(3 if matched else 1):
        try:
            src = t["url"]
            if matched:
                t.update(status="matching", pct=0,
                         note="finding on YouTube Music..." if attempt == 0 else "trying another version...")
                m = engine.find_match(t["title"], t["artist"], t["duration"], exclude=tried)
                if not m:
                    if last_err is None:
                        last_err = RuntimeError("Couldn't find this song on YouTube Music.")
                    break
                tried.add(m["id"])
                src = m["url"]
                t["match"] = f"from {engine.source_label(m['url'])}: {engine.track_label(m['artist'], m['title'])}"
                t["note"] = t["match"]
            t["status"] = "downloading"
            engine.download_track(
                src, job.folder, t["stem"], settings["bitrate"], settings["normalize"],
                tags={"title": t["title"], "artist": t["artist"],
                      "album": job.name if job.is_list else t["album"],
                      "tracknumber": t["n"] if job.is_list else ""},
                on_progress=prog, cancel=job.cancel)
            t.update(status="done", pct=1, note=t.get("match", ""))
            return
        except Exception as e:
            engine.remove_partials(job.folder, t["stem"])
            if job.cancel.is_set():
                t.update(status="cancelled", pct=0, note="")
                return
            last_err = e
            if not _try_another_version(e):
                break
    t.update(status="failed", pct=0, note=_friendly(last_err))
    t["retry_later"] = "not a bot" in str(last_err).lower()


def download_worker():
    while True:
        download_queue_event.wait()
        download_queue_event.clear()
        while True:
            with jobs_lock:
                job = next((j for j in jobs if j.status == "queued"), None)
                if job:
                    job.status = "running"
            if not job:
                break
            todo = [t for t in job.tracks if t["status"] in ("pending", "failed", "cancelled")]
            for t in todo:
                t.update(status="pending", pct=0, note="")
            with ThreadPoolExecutor(max_workers=PARALLEL_TRACKS) as pool:
                list(pool.map(lambda t: _download_one(job, t), todo))
            # YouTube's "are you a bot" check usually passes after a short pause.
            later = [t for t in job.tracks if t["status"] == "failed" and t.get("retry_later")]
            if later and not job.cancel.is_set():
                for t in later:
                    t.update(status="pending", note="YouTube asked to slow down. Retrying in a minute...")
                job.cancel.wait(60)
                for t in later:
                    _download_one(job, t)
            failed = sum(1 for t in job.tracks if t["status"] == "failed")
            ok = sum(1 for t in job.tracks if t["status"] in ("done", "have"))
            if job.cancel.is_set():
                job.status = "cancelled"
            elif failed and ok:
                job.status = "partial"
            elif failed:
                job.status = "error"
                job.message = job.tracks[0]["note"] if len(job.tracks) == 1 else "Nothing downloaded."
            else:
                job.status = "done"


# --------------------------------------------------------------------------
# Copying to a device
# --------------------------------------------------------------------------

copy_task = {"status": "idle", "pct": 0, "current": "", "files": 0, "message": ""}
copy_cancel = threading.Event()


def _drive_label(drive):
    return next((d["label"] for d in device.list_drives() if d["path"] == drive), "the device")


def _copy_worker(names, drive):
    copy_cancel.clear()
    label = _drive_label(drive)
    try:
        todo = device.plan_copy(settings["out_dir"], names, drive, settings["device_folder"])
        free = device.shutil.disk_usage(drive).free
        need = sum(s for _, _, s in todo)
        if need > free - 5 * 1024 * 1024:
            copy_task.update(status="error", message=(
                f"Not enough room: this needs {need / 1e9:.1f} GB and {label} has {free / 1e9:.1f} GB free."))
            return
        if not todo:
            copy_task.update(status="done", pct=1, files=0, message=f"Already on {label}. Nothing to copy.")
            return
        copy_task.update(status="copying", pct=0, files=len(todo), message="")

        def prog(frac, i, name):
            copy_task.update(pct=round(frac, 4), current=f"{i + 1}/{len(todo)}  {name}")

        finished = device.copy_files(todo, prog, copy_cancel)
        if device.IS_MAC:
            device.clean_mac_junk(drive)
        if finished:
            copy_task.update(status="done", pct=1, current="",
                             message=f"Copied {len(todo)} track{'s' if len(todo) != 1 else ''} to {label}. "
                                     "Eject it before unplugging.")
        else:
            copy_task.update(status="cancelled", current="", message="Copy stopped.")
    except PermissionError:
        copy_task.update(status="error", current="", message=f"{label} is read-only or locked. Check its lock switch.")
    except OSError as e:
        copy_task.update(status="error", current="", message=(
            f"Copy stopped: {e.strerror or e}. Was {label} unplugged?"))
    except Exception as e:
        copy_task.update(status="error", current="", message=f"Copy failed: {e}")


def library_state(drive=None):
    drives = device.list_drives()
    items = device.library(settings["out_dir"])
    target = next((d for d in drives if d["path"] == drive), drives[0] if drives else None)
    if target:
        for it in items:
            try:
                it["missing"] = len(device.plan_copy(settings["out_dir"], [it["name"]], target["path"],
                                                     settings["device_folder"]))
            except OSError:
                it["missing"] = None
    return {"root": settings["out_dir"], "items": items, "drives": drives,
            "target": target["path"] if target else None}


# --------------------------------------------------------------------------
# HTTP
# --------------------------------------------------------------------------

class Server(ThreadingHTTPServer):
    """Local web server that owns its port.

    Windows lets a second program bind a port that's in use when SO_REUSEADDR is
    set (Python's default), so a second SwimDL would quietly share the port
    instead of handing over to the first. Ask for exclusive use there instead.
    """
    allow_reuse_address = os.name != "nt"
    daemon_threads = True

    def server_bind(self):
        if os.name == "nt":
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        super().server_bind()


def allowed_hosts():
    return {f"127.0.0.1:{PORT}", f"localhost:{PORT}"}


def page_csp(nonce):
    """Content Security Policy for the page: only SwimDL's own script runs (even if
    a song title somehow slipped HTML past the page's escaping), and the page can
    talk to this server only."""
    return ("default-src 'none'; "
            f"script-src 'nonce-{nonce}'; "
            "style-src 'unsafe-inline'; "
            "img-src https: data:; "
            "connect-src 'self'; "
            "base-uri 'none'; frame-ancestors 'none'")


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _send(self, code, body, ctype="application/json", headers=None):
        data = body if isinstance(body, bytes) else json.dumps(body).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype + "; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def _host_ok(self):
        # Blocks "DNS rebinding": a website pointing its own name at 127.0.0.1.
        return self.headers.get("Host", "") in allowed_hosts()

    def _key_ok(self):
        # Websites can't send this header without a CORS preflight (never
        # approved here), and other programs don't know the key.
        return hmac.compare_digest(self.headers.get("X-SwimDL", ""), TOKEN)

    def do_GET(self):
        if not self._host_ok():
            return self._send(403, {"error": "forbidden"})
        parsed = urllib.parse.urlparse(self.path)
        q = urllib.parse.parse_qs(parsed.query)
        path = parsed.path
        try:
            if path in ("/", "/index.html"):
                # The page itself holds nothing private; the key reaches it in the
                # address's #fragment, which browsers never send to a server.
                nonce = secrets.token_urlsafe(16)
                with open(os.path.join(APP_DIR, "ui.html"), "rb") as f:
                    page = f.read().replace(b"<script>", f'<script nonce="{nonce}">'.encode())
                return self._send(200, page, "text/html", {
                    "Content-Security-Policy": page_csp(nonce),
                    "X-Frame-Options": "DENY"})
            if path == "/api/hello":  # lets a second launch spot SwimDL; reveals nothing
                return self._send(200, {"app": "SwimDL"})
            if not self._key_ok():
                return self._send(403, {"error": "forbidden"})
            if path == "/api/state":
                with jobs_lock:
                    js = [j.public() for j in reversed(jobs)]
                return self._send(200, {"app": "SwimDL", "version": VERSION,
                                        "jobs": js, "settings": settings, "window": bool(WINDOW),
                                        "tools": engine.tool_status(), "copy": copy_task})
            if path == "/api/search":
                query = (q.get("q") or [""])[0].strip()
                kind = (q.get("kind") or ["songs"])[0]
                source = (q.get("source") or ["ytmusic"])[0]
                if not query:
                    return self._send(200, {"results": []})
                return self._send(200, {"results": engine.search(query, kind, source=source)})
            if path == "/api/library":
                return self._send(200, library_state((q.get("drive") or [None])[0]))
            return self._send(404, {"error": "not found"})
        except Exception as e:
            traceback.print_exc()
            return self._send(500, {"error": _friendly(e)})

    def do_POST(self):
        try:
            length = int(self.headers.get("Content-Length", 0) or 0)
        except ValueError:
            length = -1
        if not 0 <= length <= 1_000_000:
            self.close_connection = True
            return self._send(413, {"error": "too big"}, headers={"Connection": "close"})
        # Read the body before answering, even to refuse: answering with it
        # unread makes Windows reset the connection.
        raw = self.rfile.read(length)
        if not self._host_ok() or not self._key_ok():
            return self._send(403, {"error": "forbidden"})
        try:
            body = json.loads(raw or b"{}")
        except ValueError:
            return self._send(400, {"error": "bad json"})
        try:
            return self._post(self.path, body)
        except Exception as e:
            traceback.print_exc()
            return self._send(500, {"error": _friendly(e)})

    def _post(self, path, body):
        if path == "/api/queue":
            added = []
            for item in body.get("items") or []:
                url = (item.get("url") or "").strip()
                if url:
                    added.append(add_job(url, item).id)
            for url in (body.get("text") or "").split():
                if url.strip():
                    added.append(add_job(url.strip()).id)
            return self._send(200, {"queued": added})

        if path in ("/api/cancel", "/api/retry", "/api/remove"):
            with jobs_lock:
                job = next((j for j in jobs if j.id == body.get("id")), None)
            if not job:
                return self._send(404, {"error": "no such job"})
            if path == "/api/cancel":
                job.cancel.set()
                if job.status in ("queued", "resolving"):
                    job.status = "cancelled"
            elif path == "/api/retry":
                if job.status in ("partial", "error", "cancelled"):
                    job.cancel.clear()
                    job.message = ""
                    if job.tracks:
                        job.status = "queued"
                        download_queue_event.set()
                    else:
                        job.status = "resolving"
                        resolver_pool.submit(_resolve_job, job)
            else:
                with jobs_lock:
                    if job.status not in ("running", "resolving"):
                        jobs.remove(job)
            return self._send(200, {"ok": True})

        if path == "/api/clear":
            with jobs_lock:
                jobs[:] = [j for j in jobs if j.status in ("running", "queued", "resolving")]
            return self._send(200, {"ok": True})

        if path == "/api/settings":
            if "bitrate" in body and body["bitrate"] in engine.BITRATES:
                settings["bitrate"] = body["bitrate"]
            if "normalize" in body:
                settings["normalize"] = bool(body["normalize"])
            if "cookies_browser" in body:
                b = str(body["cookies_browser"] or "")
                settings["cookies_browser"] = b if b in engine.COOKIE_BROWSERS else ""
                engine.COOKIES_BROWSER = settings["cookies_browser"]
            if "out_dir" in body:
                d = os.path.expanduser(str(body["out_dir"]).strip())
                if not os.path.isabs(d):
                    return self._send(400, {"error": "Use a full folder path."})
                try:
                    os.makedirs(d, exist_ok=True)
                except OSError as e:
                    return self._send(400, {"error": f"Can't use that folder: {e}"})
                settings["out_dir"] = d
            if "device_folder" in body:
                settings["device_folder"] = device.safe_subfolder(body["device_folder"]).replace("\\", "/")
            save_settings()
            return self._send(200, {"settings": settings})

        if path == "/api/open-folder":
            target = settings["out_dir"]
            name = body.get("name")
            if (isinstance(name, str) and name not in (".", "..")
                    and not any(c in name for c in "/\\:")
                    and os.path.isdir(os.path.join(target, name))):
                target = os.path.join(target, name)
            if body.get("drive") and device.is_drive(body["drive"]):
                target = body["drive"]
            device.open_in_file_browser(target)
            return self._send(200, {"ok": True})

        if path == "/api/copy":
            drive = body.get("drive", "")
            names = [n for n in body.get("names") or [] if n and "/" not in n and "\\" not in n]
            if not device.is_drive(drive):
                return self._send(400, {"error": "That device isn't plugged in any more."})
            if copy_task["status"] == "copying":
                return self._send(409, {"error": "Already copying."})
            if not names:
                return self._send(400, {"error": "Pick something to copy."})
            copy_task.update(status="copying", pct=0, current="Getting ready...", message="")
            threading.Thread(target=_copy_worker, args=(names, drive), daemon=True).start()
            return self._send(200, {"ok": True})

        if path == "/api/cancel-copy":
            copy_cancel.set()
            return self._send(200, {"ok": True})

        if path == "/api/eject":
            drive = body.get("drive", "")
            if not device.is_drive(drive):
                return self._send(400, {"error": "Drive not found."})
            ok, msg = device.eject(drive)
            if ok:
                copy_task.update(status="idle", message="")
            return self._send(200, {"ok": ok, "message": msg})

        if path == "/api/focus":
            if WINDOW:
                try:
                    WINDOW[0].restore()
                    WINDOW[0].show()
                except Exception:
                    pass
            return self._send(200, {"window": bool(WINDOW)})

        if path == "/api/quit":
            self._send(200, {"ok": True})
            threading.Thread(target=lambda: (time.sleep(0.3), remove_session(), os._exit(0)),
                             daemon=True).start()
            return None

        return self._send(404, {"error": "not found"})


WINDOW = []          # the native window, when running as a desktop app
WINDOW_MODE = "--window" in sys.argv
ICON = os.path.join(APP_DIR, "icon.png")
WINDOW_ICON = os.path.join(APP_DIR, "icon.ico" if os.name == "nt" else "icon.png")


def _probe(port):
    """What answers on this port: 'swimdl', 'other', or None (nothing)."""
    try:
        with urllib.request.urlopen(f"http://{HOST}:{port}/api/hello", timeout=2) as r:
            return "swimdl" if json.loads(r.read()).get("app") == "SwimDL" else "other"
    except urllib.error.HTTPError:
        return "other"
    except Exception:
        return None


def read_session():
    """The running SwimDL's {"port", "token"}, from the file only this user can read."""
    try:
        with open(SESSION_PATH, encoding="utf-8") as f:
            s = json.load(f)
        return s if isinstance(s.get("token"), str) and isinstance(s.get("port"), int) else None
    except (OSError, ValueError, AttributeError):
        return None


def write_session():
    try:
        write_private(SESSION_PATH, json.dumps({"port": PORT, "token": TOKEN}))
    except OSError:
        traceback.print_exc()


def remove_session():
    s = read_session()
    if s and s["token"] == TOKEN:  # leave another launch's file alone
        try:
            os.remove(SESSION_PATH)
        except OSError:
            pass


def page_url(port=None, token=None):
    return f"http://{HOST}:{port or PORT}/#k={token or TOKEN}"


def _bring_existing_to_front(port):
    """Another copy is already running: ask it to show its window (or open the page)."""
    s = read_session()
    if not s or s["port"] != port:
        # Another user's SwimDL, or ours from before it lost its file: can't use it.
        return False
    try:
        req = urllib.request.Request(f"http://{HOST}:{port}/api/focus", data=b"{}", method="POST",
                                     headers={"X-SwimDL": s["token"], "Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=3) as r:
            if not json.loads(r.read()).get("window"):
                webbrowser.open(page_url(port, s["token"]))
            return True
    except Exception:
        return False


def open_server():
    """Bind the first free port, or return None if SwimDL is already running."""
    global PORT
    for port in PORTS:
        try:
            server = Server((HOST, port), Handler)
        except OSError:
            if _probe(port) == "swimdl" and _bring_existing_to_front(port):
                return None
            continue  # some other program (or someone else's SwimDL) has this port
        PORT = port
        return server
    raise SystemExit("SwimDL couldn't find a free port (8642-8651).")


def _log_to_file():
    """The desktop apps start SwimDL without a console: keep its messages in a log."""
    path = os.environ.get("SWIMDL_LOG")
    if not path:
        return
    try:
        f = open(path, "a", encoding="utf-8", buffering=1)
        if os.name != "nt":
            os.chmod(path, 0o600)
        f.write(f"\n--- SwimDL {VERSION} {time.ctime()}\n")
        sys.stdout = sys.stderr = f
    except OSError:
        pass


def _mac_dress_up():
    """On macOS, show 'SwimDL' (not 'Python') in the menu bar and our icon in the Dock."""
    if sys.platform != "darwin":
        return
    try:
        from Foundation import NSBundle
        info = NSBundle.mainBundle().infoDictionary()
        info["CFBundleName"] = "SwimDL"
        info["CFBundleDisplayName"] = "SwimDL"
    except Exception:
        pass


def _mac_dock_icon():
    if sys.platform != "darwin" or not os.path.exists(ICON):
        return
    try:
        from AppKit import NSApplication, NSImage
        from PyObjCTools import AppHelper

        def set_icon():
            img = NSImage.alloc().initWithContentsOfFile_(ICON)
            if img:
                NSApplication.sharedApplication().setApplicationIconImage_(img)
        AppHelper.callAfter(set_icon)
    except Exception:
        pass


def main():
    _log_to_file()
    load_settings()
    try:
        os.makedirs(settings["out_dir"], mode=0o700, exist_ok=True)  # new folders: yours only
    except OSError:  # e.g. a folder on a drive that's gone: fall back to the default
        settings["out_dir"] = os.path.join(MUSIC, "SwimDL")
        os.makedirs(settings["out_dir"], mode=0o700, exist_ok=True)
    server = open_server()
    if server is None:
        return  # already running; its window was brought to the front
    write_session()
    atexit.register(remove_session)
    url = page_url()
    threading.Thread(target=download_worker, daemon=True).start()

    webview = None
    if WINDOW_MODE:
        try:
            import webview
        except Exception:
            traceback.print_exc()
            webview = None

    if webview is not None:
        # Desktop app: the page lives in its own window; closing it quits SwimDL.
        _mac_dress_up()
        win = webview.create_window("SwimDL", url, width=1200, height=840, min_size=(760, 560),
                                    background_color="#f4f7fa")
        WINDOW.append(win)  # before serving, so the API never reports "no window" by mistake
        threading.Thread(target=server.serve_forever, daemon=True).start()
        try:
            # On Windows insist on Edge WebView2: if it's missing, the browser is the better fallback.
            gui = "edgechromium" if os.name == "nt" else None
            webview.start(_mac_dock_icon, gui=gui, icon=WINDOW_ICON if os.path.exists(WINDOW_ICON) else None)
        except Exception:
            traceback.print_exc()
            # No usable web view on this machine - fall back to the browser.
            WINDOW.clear()
            webbrowser.open(url)
            while True:  # the server thread keeps running; Quit in the page stops it
                time.sleep(3600)
        remove_session()
        os._exit(0)

    if "--no-browser" not in sys.argv:
        threading.Thread(target=lambda: (time.sleep(0.6), webbrowser.open(url)), daemon=True).start()
    print(f"SwimDL is running at http://{HOST}:{PORT}")
    print(f"Music is saved to {settings['out_dir']}")
    print("Leave this window open while you use SwimDL. Use Quit in the app to stop it.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
