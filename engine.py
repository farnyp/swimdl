"""SwimDL engine - find music and turn it into MP3s that any player can play.

  * search()        YouTube Music search (songs / videos / albums / playlists)
  * resolve()       turn a link into a track list
                      - YouTube / YouTube Music videos, playlists, albums
                      - Spotify tracks / albums / playlists (track list only;
                        audio comes from the matching YouTube Music song)
                      - Amazon Music (same idea, via amazon_music.py)
                      - anything else yt-dlp understands (SoundCloud, Bandcamp...)
  * find_match()    pick the best YouTube Music song for an artist/title/length
  * download_track() download + convert to MP3 (+ optional volume levelling) + tags

Also a small CLI:  python engine.py <url> [<url> ...] [--to DIR] [--bitrate 192k]
"""

import difflib
import html
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import urllib.parse
import urllib.request

APP_DIR = os.path.dirname(os.path.abspath(__file__))
IS_WIN = os.name == "nt"
IS_MAC = sys.platform == "darwin"

# python.org builds on macOS ship without CA certificates; use certifi's bundle
# for our own urllib calls (yt-dlp and requests already use certifi).
try:
    import certifi
    os.environ.setdefault("SSL_CERT_FILE", certifi.where())
except ImportError:
    pass

import yt_dlp  # noqa: E402
from yt_dlp.utils import DownloadCancelled  # noqa: E402

import amazon_music  # noqa: E402

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
BITRATES = ("128k", "192k", "256k", "320k")


# --------------------------------------------------------------------------
# Tools: ffmpeg (MP3 conversion) and deno (JS runtime yt-dlp needs for YouTube)
# --------------------------------------------------------------------------

def _find_ffmpeg():
    try:
        import imageio_ffmpeg
        exe = imageio_ffmpeg.get_ffmpeg_exe()
        if exe and os.path.exists(exe):
            return exe
    except Exception:
        pass
    return shutil.which("ffmpeg")


def _find_deno():
    try:
        import deno
        exe = deno.find_deno_bin()
        if exe and os.path.exists(exe):
            return exe
    except Exception:
        pass
    exe = shutil.which("deno")
    if exe:
        return exe
    home = os.path.expanduser("~")
    for cand in (os.path.join(home, ".deno", "bin", "deno.exe" if IS_WIN else "deno"),
                 "/opt/homebrew/bin/deno", "/usr/local/bin/deno"):
        if os.path.exists(cand):
            return cand
    return None


FFMPEG = _find_ffmpeg()
DENO = _find_deno()
COOKIES_BROWSER = ""   # e.g. "firefox": use that browser's YouTube sign-in (age-restricted songs)
COOKIE_BROWSERS = ("firefox", "chrome", "edge", "safari", "brave", "opera", "vivaldi", "chromium")


def tool_status():
    return {"ffmpeg": bool(FFMPEG), "deno": bool(DENO), "yt_dlp": yt_dlp.version.__version__}


def _ydl_base():
    opts = {
        "quiet": True, "no_warnings": True, "noprogress": True,
        "retries": 5, "fragment_retries": 5, "socket_timeout": 30,
        "logger": _SilentLogger(),
        # Only sites yt-dlp knows (YouTube, SoundCloud, Bandcamp...): never its
        # "any web page" fallback, which would fetch whatever a link points to.
        "allowed_extractors": ["default", "-generic"],
    }
    if FFMPEG:
        opts["ffmpeg_location"] = FFMPEG
    if DENO:
        opts["js_runtimes"] = {"deno": {"path": DENO}}
    if COOKIES_BROWSER in COOKIE_BROWSERS:
        opts["cookiesfrombrowser"] = (COOKIES_BROWSER,)
    return opts


class _SilentLogger:
    """Keep yt-dlp quiet; the last error is reported through the exception."""
    def debug(self, msg): pass
    def info(self, msg): pass
    def warning(self, msg): pass
    def error(self, msg): pass


# --------------------------------------------------------------------------
# Small helpers
# --------------------------------------------------------------------------

_RESERVED = re.compile(r"^(con|prn|aux|nul|com\d|lpt\d)(\..*)?$", re.I)


def sanitize(name, limit=100):
    """Make a string safe as a file name on Windows, macOS, Linux and FAT32/exFAT devices.

    Short enough that folder + file stay well inside Windows' 260-character path limit.
    """
    name = re.sub(r"[\t\r\n]", " ", name or "")
    name = re.sub(r'[\\/:*?"<>|\x00-\x1f\x7f]', "", name)
    name = re.sub(r"\s+", " ", name).strip(" .")
    name = name[:limit].strip(" .")
    if _RESERVED.match(name):
        name = "_" + name
    return name or "untitled"


_JUNK = re.compile(
    r"\s*[\(\[](?:official\s*)?(?:music\s*|lyric[s]?\s*|hd\s*|hq\s*|4k\s*)?"
    r"(?:video|audio|visuali[sz]er|lyrics?|clip|mv)(?:\s*(?:hd|hq|4k))?[\)\]]"
    r"|\s*[\(\[](?:official|hd|hq|4k|explicit|clean)[\)\]]",
    re.I)


def clean_title(title):
    """'Song (Official Music Video) [HD]' -> 'Song'."""
    return re.sub(r"\s{2,}", " ", _JUNK.sub("", title or "")).strip(" -|") or (title or "")


def split_artist_title(title, channel=""):
    """Best guess at (artist, title) for a plain YouTube video."""
    t = clean_title(title)
    m = re.match(r"^(.+?)\s+[-–—]\s+(.+)$", t)
    if m:
        return m.group(1).strip(), m.group(2).strip()
    channel = re.sub(r"\s*-\s*Topic$|VEVO$", "", channel or "").strip()
    return channel, t


def track_label(artist, title):
    return f"{artist} - {title}" if artist else title


def _norm(s):
    s = (s or "").lower()
    s = re.sub(r"[\(\[][^\)\]]*(remaster|feat\.?|ft\.|with |version|edit|mono|stereo)[^\)\]]*[\)\]]", " ", s)
    s = re.sub(r"\s-\s.*(remaster|version|edit|mono|stereo).*$", " ", s)
    s = re.sub(r"\b(feat\.?|ft\.?)\s.*$", " ", s)
    s = re.sub(r"[^\w]+", " ", s)
    return " ".join(s.split())


def _http_text(url):
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "en"})
    with urllib.request.urlopen(req, timeout=20) as resp:
        return resp.geturl(), resp.read().decode("utf-8", "replace")


# --------------------------------------------------------------------------
# Search (YouTube Music)
# --------------------------------------------------------------------------

_ytm_local = threading.local()


def _ytm():
    if not hasattr(_ytm_local, "client"):
        from ytmusicapi import YTMusic
        _ytm_local.client = YTMusic(language="en")
    return _ytm_local.client


def _thumb(e):
    thumbs = e.get("thumbnails") or []
    if not thumbs:
        return ""
    url = thumbs[-1].get("url", "")
    # googleusercontent thumbs are tiny by default; ask for a 120px version
    return re.sub(r"=w\d+-h\d+", "=w120-h120", url)


_SP_LOCK = threading.Lock()
_SP_READY = [False]


def _spotify_client():
    """Anonymous Spotify client (via spotDL). Used for song search and big playlists."""
    from spotdl.utils.config import DEFAULT_CONFIG
    from spotdl.utils.spotify import SpotifyClient, SpotifyError
    with _SP_LOCK:
        if not _SP_READY[0]:
            try:
                SpotifyClient.init(client_id=DEFAULT_CONFIG["client_id"],
                                   client_secret=DEFAULT_CONFIG["client_secret"],
                                   user_auth=False, no_cache=True)
            except SpotifyError:
                pass  # already initialised
            _SP_READY[0] = True
    return SpotifyClient()


def search_spotify(query, limit=20):
    """Search Spotify songs (Spotify's anonymous search only covers songs)."""
    r = _spotify_client().search(query, type="track", limit=limit)
    out = []
    for t in (r.get("tracks") or {}).get("items") or []:
        if not t or not t.get("id"):
            continue
        album = t.get("album") or {}
        images = album.get("images") or []
        out.append({
            "kind": "songs", "source": "spotify",
            "title": t.get("name") or "",
            "artist": ", ".join(a["name"] for a in t.get("artists") or [] if a.get("name")),
            "album": album.get("name") or "",
            "duration": round((t.get("duration_ms") or 0) / 1000),
            "thumb": (images[-1] if images else {}).get("url", ""),
            "url": f"https://open.spotify.com/track/{t['id']}",
        })
        if len(out) >= limit:
            break
    return out


# Search results may only link to these sites (shown as "Listen" links and
# used for downloads); anything else is dropped.
RESULT_HOSTS = {"music.youtube.com", "www.youtube.com", "youtube.com", "m.youtube.com",
                "youtu.be", "open.spotify.com"}


def safe_result(r):
    """A search result with only known-good links, or None."""
    u = urllib.parse.urlsplit(str(r.get("url") or ""))
    if u.scheme != "https" or u.hostname not in RESULT_HOSTS or u.username or u.port:
        return None
    if not str(r.get("thumb") or "").startswith("https://"):
        r["thumb"] = ""
    return r


def search(query, kind="songs", limit=20, source="ytmusic"):
    """Search YouTube Music (songs | videos | albums | playlists) or Spotify (songs)."""
    return [r for r in map(safe_result, _search(query, kind, limit, source)) if r]


def _search(query, kind="songs", limit=20, source="ytmusic"):
    if source == "spotify":
        return search_spotify(query, limit)
    kind = kind if kind in ("songs", "videos", "albums", "playlists") else "songs"
    raw = _ytm().search(query, filter=kind, limit=limit)
    out = []
    for e in raw:
        artists = ", ".join(a["name"] for a in (e.get("artists") or []) if a.get("name"))
        item = {"kind": kind, "source": "ytmusic", "title": e.get("title") or "", "artist": artists,
                "thumb": _thumb(e)}
        if kind in ("songs", "videos"):
            if not e.get("videoId"):
                continue
            item.update(
                url=f"https://music.youtube.com/watch?v={e['videoId']}",
                duration=e.get("duration_seconds") or 0,
                album=(e.get("album") or {}).get("name") or "",
                views=e.get("views") or "")
        elif kind == "albums":
            pid = e.get("playlistId")
            if not pid and e.get("browseId"):
                try:
                    pid = _ytm().get_album(e["browseId"]).get("audioPlaylistId")
                except Exception:
                    pid = None
            if not pid:
                continue
            item.update(url=f"https://music.youtube.com/playlist?list={pid}",
                        year=e.get("year") or "", type=e.get("type") or "Album")
        else:  # playlists
            bid = e.get("browseId") or ""
            pid = bid[2:] if bid.startswith("VL") else bid
            if not pid:
                continue
            item.update(url=f"https://music.youtube.com/playlist?list={pid}",
                        artist=e.get("author") or artists, count=e.get("itemCount") or "")
        out.append(item)
    return out


# --------------------------------------------------------------------------
# Matching: Spotify/Amazon track -> YouTube Music song
# --------------------------------------------------------------------------

def _score(want_title, want_artist, want_dur, r, rank):
    r_title = r.get("title") or ""
    r_artists = ", ".join(a["name"] for a in (r.get("artists") or []) if a.get("name"))
    score = difflib.SequenceMatcher(None, _norm(want_title), _norm(r_title)).ratio() * 2.0
    wanted = [a.strip().lower() for a in re.split(r",|&| and | x ", want_artist or "") if a.strip()]
    hay = (r_artists + " " + r_title).lower()
    if wanted:
        hits = sum(1 for a in wanted if a in hay)
        score += 1.5 * hits / len(wanted)
    if want_dur and r.get("duration_seconds"):
        diff = abs(r["duration_seconds"] - want_dur)
        score -= min(diff, 90) / 15.0
    # Don't swap the original for a cover/karaoke/live take unless asked for.
    for bad in ("karaoke", "cover", "instrumental", "live", "remix", "8d", "sped up", "slowed"):
        if bad in r_title.lower() and bad not in (want_title or "").lower():
            score -= 1.2
    score -= rank * 0.05
    return score


def find_match(title, artist="", duration=0, exclude=()):
    """Return {'id','url','title','artist','duration'} for the best YouTube Music match, or None.

    exclude: video ids to skip (e.g. ones that turned out to be age-restricted).
    """
    query = f"{artist} {title}".strip()
    best, best_score = None, -99.0
    for flt in ("songs", "videos"):
        try:
            results = _ytm().search(query, filter=flt, limit=10)
        except Exception:
            results = []
        for rank, r in enumerate(results):
            if not r.get("videoId") or r["videoId"] in exclude:
                continue
            s = _score(title, artist, duration, r, rank) - (0.3 if flt == "videos" else 0)
            if s > best_score:
                best, best_score = r, s
        if best is not None and best_score >= 2.2:
            break
    if best is not None and best_score > 0.8:
        return {
            "id": best["videoId"],
            "url": f"https://music.youtube.com/watch?v={best['videoId']}",
            "title": best.get("title") or title,
            "artist": ", ".join(a["name"] for a in (best.get("artists") or []) if a.get("name")),
            "duration": best.get("duration_seconds") or 0,
        }
    # Last resort: plain YouTube search via yt-dlp.
    try:
        with yt_dlp.YoutubeDL({**_ydl_base(), "extract_flat": True}) as ydl:
            info = ydl.extract_info(f"ytsearch5:{query} audio", download=False)
        e = next((x for x in info.get("entries") or [] if x and x.get("id") and x["id"] not in exclude), None)
        if e:
            return {"id": e["id"], "url": f"https://www.youtube.com/watch?v={e['id']}",
                    "title": e.get("title") or title, "artist": e.get("channel") or "",
                    "duration": e.get("duration") or 0}
    except Exception:
        pass
    return None


# --------------------------------------------------------------------------
# Resolving links into track lists
# --------------------------------------------------------------------------

_SITE_NAMES = {
    "music.youtube.com": "YT Music", "youtube.com": "YouTube", "youtu.be": "YouTube",
    "spotify.com": "Spotify", "spotify.link": "Spotify", "soundcloud.com": "SoundCloud",
    "bandcamp.com": "Bandcamp", "vimeo.com": "Vimeo", "mixcloud.com": "Mixcloud",
    "audiomack.com": "Audiomack", "deezer.com": "Deezer", "archive.org": "Archive.org",
}


def source_label(url):
    """Short human name for where a link points ('YT Music', 'Spotify', 'SoundCloud'...)."""
    if url.startswith("spotify:"):
        return "Spotify"
    if re.search(r"music\.amazon\.", url):
        return "Amazon Music"
    host = (urllib.parse.urlparse(url).hostname or "").lower()
    host = re.sub(r"^(www|m|open)\.", "", host)
    for domain, name in _SITE_NAMES.items():
        if host == domain or host.endswith("." + domain):
            return name
    return host or "Link"


def classify(url):
    if re.search(r"(open\.spotify\.com|spotify\.link|spotify\.app\.link)/|^spotify:", url):
        return "spotify"
    if re.search(r"(youtube\.com|youtu\.be|youtube-nocookie\.com)/", url):
        return "youtube"
    if re.search(r"music\.amazon\.[a-z.]+/", url):
        return "amazon"
    if re.match(r"https?://", url):
        return "web"
    return None


def _track(title, artist="", duration=0, album="", url=None):
    return {"title": title or "", "artist": artist or "", "duration": int(duration or 0),
            "album": album or "", "url": url}


def resolve(url, log=print):
    """Turn a link into {'name', 'kind', 'is_list', 'tracks': [...]}.

    Tracks with url=None still need find_match() before downloading.
    """
    kind = classify(url)
    if kind == "spotify":
        return _resolve_spotify(url, log)
    if kind == "amazon":
        info = amazon_music.fetch_tracks(url)
        tracks = [_track(t["title"], t["artist"], album=t.get("album")) for t in info["tracks"]]
        single = "/tracks/" in url and len(tracks) == 1
        return {"name": info["name"], "kind": kind, "is_list": not single, "tracks": tracks}
    if kind in ("youtube", "web"):
        return _resolve_ytdlp(url, kind)
    raise ValueError("That doesn't look like a link.")


def _resolve_ytdlp(url, kind):
    # A watch link that is *also* in a playlist: just the one video.
    single_video = kind == "youtube" and re.search(r"[?&]v=|youtu\.be/|/shorts/", url)
    opts = {**_ydl_base(), "extract_flat": "in_playlist", "noplaylist": bool(single_video)}
    with yt_dlp.YoutubeDL(opts) as ydl:
        info = ydl.extract_info(url, download=False)
    entries = info.get("entries")
    if entries is None:
        artist = info.get("artist") or info.get("creator") or ""
        title = info.get("track") or ""
        if not (artist and title):
            artist, title = split_artist_title(info.get("title") or "", info.get("channel") or info.get("uploader") or "")
        return {"name": title, "kind": kind, "is_list": False,
                "tracks": [_track(title, artist, info.get("duration"),
                                  info.get("album") or "", info.get("webpage_url") or url)]}
    tracks = []
    for e in entries:
        if not e:
            continue
        link = e.get("url") or e.get("webpage_url")
        if e.get("ie_key") == "Youtube" or (link and not link.startswith("http")):
            link = f"https://www.youtube.com/watch?v={e.get('id')}"
        if not link:
            continue
        artist, title = split_artist_title(e.get("title") or "", e.get("channel") or e.get("uploader") or "")
        tracks.append(_track(title, artist, e.get("duration"), url=link))
    name = info.get("title") or "Playlist"
    name = re.sub(r"^Album - ", "", name)
    return {"name": name, "kind": kind, "is_list": True, "tracks": tracks}


_SP_RE = re.compile(r"(?:open\.spotify\.com/(?:intl-[a-z-]+/)?(?:embed/)?|spotify:)"
                    r"(track|album|playlist)[/:]([A-Za-z0-9]{10,})")


def _resolve_spotify(url, log):
    m = _SP_RE.search(url)
    if not m:  # spotify.link short links
        final, page = _http_text(url)
        m = _SP_RE.search(final) or _SP_RE.search(html.unescape(page))
        if not m:
            raise ValueError("Couldn't read that Spotify link.")
    sp_kind, sp_id = m.groups()

    _, page = _http_text(f"https://open.spotify.com/embed/{sp_kind}/{sp_id}")
    nd = re.search(r'<script id="__NEXT_DATA__" type="application/json">(.*?)</script>', page, re.S)
    if not nd:
        raise ValueError("Spotify didn't return a track list (is the playlist public?).")
    ent = json.loads(nd.group(1))["props"]["pageProps"]["state"]["data"]["entity"]
    name = ent.get("name") or ent.get("title") or "Spotify"

    if sp_kind == "track":
        artists = ", ".join(a["name"] for a in ent.get("artists") or [])
        return {"name": name, "kind": "spotify", "is_list": False,
                "tracks": [_track(name, artists, (ent.get("duration") or 0) / 1000)]}

    tracks = [_track(t.get("title"), (t.get("subtitle") or "").replace("\xa0", " "),
                     (t.get("duration") or 0) / 1000)
              for t in ent.get("trackList") or []]

    # The embed page stops at 100 tracks; spotDL's metadata reader gets them all.
    if len(tracks) >= 100:
        log("Big playlist - fetching the full track list...")
        full = _spotify_full_list(sp_kind, sp_id, log)
        if full:
            tracks = full
        else:
            log("Couldn't get past the first 100 tracks - downloading those.")
    return {"name": name, "kind": "spotify", "is_list": True, "tracks": tracks}


def _spotify_full_list(sp_kind, sp_id, log):
    try:
        _spotify_client()
        if sp_kind == "album":
            from spotdl.types.album import Album as Coll
        else:
            from spotdl.types.playlist import Playlist as Coll
        _, songs = Coll.get_metadata(f"https://open.spotify.com/{sp_kind}/{sp_id}")
        return [_track(s.name, ", ".join(s.artists), s.duration, s.album_name or "") for s in songs]
    except Exception as e:
        log(f"Full-list lookup failed: {e}")
        return None


# --------------------------------------------------------------------------
# Download + convert
# --------------------------------------------------------------------------

def temp_stem(stem):
    return f".{stem}.tmp"


def remove_partials(folder, stem):
    """Delete leftovers of an interrupted download of folder/stem."""
    prefix = temp_stem(stem) + "."
    try:
        for f in os.listdir(folder):
            if f.startswith(prefix):
                os.remove(os.path.join(folder, f))
    except OSError:
        pass


def download_track(source_url, folder, stem, bitrate="192k", normalize=False,
                   tags=None, on_progress=None, cancel=None):
    """Download one track as folder/stem.mp3. Returns the info dict from yt-dlp.

    on_progress(fraction 0..1, phase) is called while downloading/converting.
    cancel is a threading.Event; setting it aborts the download.
    """
    os.makedirs(folder, exist_ok=True)
    target = os.path.join(folder, stem + ".mp3")
    # Work under a hidden temp name; the real name only appears once the MP3
    # is complete, so a half-converted file never looks "already downloaded".
    tmp_stem = temp_stem(stem)
    tmp_mp3 = os.path.join(folder, tmp_stem + ".mp3")
    remove_partials(folder, stem)  # stale leftovers from an interrupted run

    def hook(d):
        if cancel is not None and cancel.is_set():
            raise DownloadCancelled("Cancelled")
        if on_progress and d.get("status") == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            if total:
                on_progress(min(d.get("downloaded_bytes", 0) / total, 1.0) * 0.85, "downloading")
        elif on_progress and d.get("status") == "finished":
            on_progress(0.88, "converting")


    opts = {
        **_ydl_base(),
        "format": "bestaudio/best",
        "outtmpl": os.path.join(folder, tmp_stem + ".src.%(ext)s"),
        "noplaylist": True,
        "overwrites": True,
        "progress_hooks": [hook],
    }
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(source_url, download=True)
        downloaded = [os.path.join(folder, f) for f in os.listdir(folder)
                      if f.startswith(tmp_stem + ".src.") and not f.endswith((".part", ".ytdl"))]
        if not downloaded:
            raise RuntimeError("The download didn't finish.")
        if cancel is not None and cancel.is_set():
            raise DownloadCancelled("Cancelled")
        to_mp3(downloaded[0], tmp_mp3, bitrate, normalize)
        check_mp3(tmp_mp3)
        _write_tags(tmp_mp3, tags or {})
        os.replace(tmp_mp3, target)
    finally:
        remove_partials(folder, stem)  # nothing but the finished MP3 stays
    if on_progress:
        on_progress(1.0, "done")
    return info


class NotAudio(RuntimeError):
    pass


def to_mp3(src, dst, bitrate="192k", normalize=False):
    """Encode the first audio stream of src into a brand-new MP3. Nothing else
    from the downloaded file (tags, pictures, attachments, other streams) is
    carried over, and it's always re-encoded, even if the site served an MP3."""
    if not FFMPEG:
        raise RuntimeError("ffmpeg is missing")
    cmd = [FFMPEG, "-nostdin", "-hide_banner", "-loglevel", "error", "-y", "-i", src,
           "-map", "0:a:0", "-map_metadata", "-1", "-map_chapters", "-1",
           "-vn", "-sn", "-dn", "-c:a", "libmp3lame", "-b:a", bitrate, "-ar", "44100"]
    if normalize:
        # Even out loudness between tracks (handy with water in your ears).
        cmd += ["-af", "loudnorm=I=-14:TP=-1.5:LRA=11"]
    cmd += ["-f", "mp3", dst]
    r = subprocess.run(cmd, capture_output=True, text=True, errors="replace",
                       creationflags=0x08000000 if os.name == "nt" else 0)  # no console window
    if r.returncode != 0 or not os.path.exists(dst):
        raise NotAudio("That wasn't a song (no audio in it), so it was deleted.")


def check_mp3(path):
    """Make sure a finished download really is a playable MP3, or raise NotAudio."""
    from mutagen.mp3 import MP3, HeaderNotFoundError
    try:
        info = MP3(path).info
    except (HeaderNotFoundError, Exception) as e:
        raise NotAudio("That wasn't a song (not valid audio), so it was deleted.") from e
    if not info.length or info.length < 1 or not info.bitrate or info.sketchy:
        raise NotAudio("That wasn't a song (not valid audio), so it was deleted.")


def _write_tags(path, tags):
    try:
        from mutagen.easyid3 import EasyID3
        from mutagen.mp3 import MP3
        mp3 = MP3(path)
        if mp3.tags is not None:
            mp3.delete()  # start clean: only the tags below end up in the file
        mp3 = MP3(path)
        mp3.add_tags()
        mp3.save()
        audio = EasyID3(path)
        for key in ("title", "artist", "album", "tracknumber"):
            if tags.get(key):
                audio[key] = str(tags[key])
        audio.save()
    except Exception:
        pass  # tags are a nicety; players play the files fine without them


# --------------------------------------------------------------------------
# CLI
# --------------------------------------------------------------------------

def _cli():
    import argparse
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description="Download music as MP3s for any music player")
    ap.add_argument("urls", nargs="+")
    ap.add_argument("--to", default=os.path.join(os.path.expanduser("~"), "Music", "SwimDL"))
    ap.add_argument("--bitrate", default="192k", choices=BITRATES)
    ap.add_argument("--normalize", action="store_true", help="even out volume between tracks")
    args = ap.parse_args()
    failures = 0
    for url in args.urls:
        plan = resolve(url)
        folder = os.path.join(args.to, sanitize(plan["name"])) if plan["is_list"] else args.to
        n = len(plan["tracks"])
        width = max(2, len(str(n)))
        print(f"== {plan['name']} ({n} track{'s' if n != 1 else ''})")
        for i, t in enumerate(plan["tracks"], 1):
            label = track_label(t["artist"], t["title"])
            stem = sanitize(f"{i:0{width}d} - {label}" if plan["is_list"] else label)
            if os.path.exists(os.path.join(folder, stem + ".mp3")):
                print(f"[{i}/{n}] have it: {stem}")
                continue
            try:
                src = t["url"] or (find_match(t["title"], t["artist"], t["duration"]) or {}).get("url")
                if not src:
                    raise RuntimeError("no match found")
                download_track(src, folder, stem, args.bitrate, args.normalize,
                               {"title": t["title"], "artist": t["artist"],
                                "album": plan["name"] if plan["is_list"] else t["album"],
                                "tracknumber": i if plan["is_list"] else ""})
                print(f"[{i}/{n}] OK   {stem}")
            except Exception as e:
                failures += 1
                print(f"[{i}/{n}] FAIL {label}: {e}")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    _cli()
