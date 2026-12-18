"""Fetch track metadata (artist/title lists) from public Amazon Music links.

Metadata only - no audio is fetched from Amazon and no DRM is touched.
Uses the same anonymous config.json bootstrap + skill API the web player uses.

Supported: /playlists/<id>, /user-playlists/<id>, /albums/<id>, /tracks/<id>
"""

import json
import random
import re
import time
import urllib.request

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/126.0.0.0 Safari/537.36")

REGIONS = {
    "music.amazon.com":    ("https://na.web.skill.music.a2z.com", "en_US", "USD"),
    "music.amazon.ca":     ("https://na.web.skill.music.a2z.com", "en_CA", "CAD"),
    "music.amazon.co.uk":  ("https://eu.web.skill.music.a2z.com", "en_GB", "GBP"),
    "music.amazon.de":     ("https://eu.web.skill.music.a2z.com", "de_DE", "EUR"),
    "music.amazon.fr":     ("https://eu.web.skill.music.a2z.com", "fr_FR", "EUR"),
    "music.amazon.it":     ("https://eu.web.skill.music.a2z.com", "it_IT", "EUR"),
    "music.amazon.es":     ("https://eu.web.skill.music.a2z.com", "es_ES", "EUR"),
    "music.amazon.in":     ("https://eu.web.skill.music.a2z.com", "en_IN", "INR"),
    "music.amazon.co.jp":  ("https://fe.web.skill.music.a2z.com", "ja_JP", "JPY"),
    "music.amazon.com.au": ("https://fe.web.skill.music.a2z.com", "en_AU", "AUD"),
}

KIND_API = {
    "playlists":      ("/api/showCatalogPlaylist", "playlists"),
    "user-playlists": ("/api/showLibraryPlaylist", "user-playlists"),
    "albums":         ("/api/showCatalogAlbum", "albums"),
    "tracks":         ("/api/cosmicTrack/displayCatalogTrack", "tracks"),
}

_config_cache = {}


def _http(url, data=None, headers=None, timeout=15):
    req = urllib.request.Request(url, data=data, headers=headers or {})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def _get_config(domain):
    cached = _config_cache.get(domain)
    if cached and time.time() - cached[0] < 300:
        return cached[1]
    cfg = _http(f"https://{domain}/config.json", headers={
        "accept": "*/*", "user-agent": UA, "referer": f"https://{domain}/",
    })
    _config_cache[domain] = (time.time(), cfg)
    return cfg


def _inner_headers(cfg, domain, language, currency, page_url):
    csrf = cfg.get("csrf") or {}
    return {
        "x-amzn-authentication": json.dumps({
            "interface": "ClientAuthenticationInterface.v1_0.ClientTokenElement",
            "accessToken": cfg.get("accessToken", ""),
        }),
        "x-amzn-device-model": "WEBPLAYER",
        "x-amzn-device-width": "1920",
        "x-amzn-device-family": "WebPlayer",
        "x-amzn-device-id": cfg.get("deviceId", ""),
        "x-amzn-user-agent": UA,
        "x-amzn-session-id": cfg.get("sessionId", ""),
        "x-amzn-device-height": "1080",
        "x-amzn-request-id": "%030x" % random.randrange(16 ** 30),
        "x-amzn-device-language": language,
        "x-amzn-currency-of-preference": currency,
        "x-amzn-os-version": "1.0",
        "x-amzn-application-version": cfg.get("version", ""),
        "x-amzn-device-time-zone": "America/New_York",
        "x-amzn-timestamp": str(int(time.time() * 1000)),
        "x-amzn-csrf": json.dumps({
            "interface": "CSRFInterface.v1_0.CSRFHeaderElement",
            "token": csrf.get("token", ""),
            "timestamp": str(csrf.get("ts", "")),
            "rndNonce": str(csrf.get("rnd", "")),
        }),
        "x-amzn-music-domain": domain,
        "x-amzn-referer": domain,
        "x-amzn-affiliate-tags": "",
        "x-amzn-ref-marker": "",
        "x-amzn-page-url": page_url,
        "x-amzn-weblab-id-overrides": "",
        "x-amzn-video-player-token": "",
        "x-amzn-feature-flags": "",
        "x-amzn-has-profile-id": "",
        "x-amzn-age-band": "",
    }


def _call_api(domain, kind, item_id):
    endpoint, path_seg = KIND_API[kind]
    skill, language, currency = REGIONS[domain]
    cfg = _get_config(domain)
    page_url = f"https://{domain}/{path_seg}/{item_id}"
    body = json.dumps({
        "id": item_id,
        "userHash": json.dumps({"level": "LIBRARY_MEMBER"}),
        "headers": json.dumps(_inner_headers(cfg, domain, language, currency, page_url)),
    }).encode("utf-8")
    return _http(skill + endpoint, data=body, headers={
        "accept": "*/*", "content-type": "text/plain;charset=UTF-8",
        "origin": f"https://{domain}", "referer": f"https://{domain}/",
        "user-agent": UA,
    })


def parse_url(url):
    m = re.search(
        r"(music\.amazon\.[a-z.]+)/(playlists|user-playlists|albums|tracks)/([A-Za-z0-9._-]+)",
        url)
    if not m:
        return None
    domain, kind, item_id = m.groups()
    if domain not in REGIONS:
        domain = "music.amazon.com"
    return domain, kind, item_id


def _template(data):
    methods = data.get("methods") or []
    for m in methods:
        if m.get("template"):
            return m["template"]
    raise ValueError("No template in Amazon response - link may be private or unavailable")


def fetch_tracks(url):
    """Return {'name': ..., 'tracks': [{'title','artist','album'}, ...]} for an Amazon Music URL."""
    parsed = parse_url(url)
    if not parsed:
        raise ValueError("Not a recognized Amazon Music link")
    domain, kind, item_id = parsed

    data = _call_api(domain, kind, item_id)
    tmpl = _template(data)

    header = tmpl.get("headerText")
    name = (header.get("text") if isinstance(header, dict) else header) or "Amazon Music"
    header_artist = tmpl.get("headerPrimaryText") or ""

    tracks = []
    if kind == "tracks":
        tracks.append({"title": name, "artist": header_artist, "album": ""})
    else:
        for widget in tmpl.get("widgets") or []:
            for item in widget.get("items") or []:
                title = item.get("primaryText")
                if isinstance(title, dict):
                    title = title.get("text")
                if not title:
                    continue
                # Album pages omit per-track artist; fall back to the album artist.
                tracks.append({
                    "title": title,
                    "artist": item.get("secondaryText1") or header_artist,
                    "album": item.get("secondaryText2") or "",
                })

    if not tracks:
        raise ValueError("No tracks found - the link may be private, empty, or region-locked")
    return {"name": name, "tracks": tracks}


if __name__ == "__main__":
    import sys
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    result = fetch_tracks(sys.argv[1])
    print(f"# {result['name']} ({len(result['tracks'])} tracks)")
    for t in result["tracks"]:
        print(f"{t['artist']} - {t['title']}")
