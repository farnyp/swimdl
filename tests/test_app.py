"""The local server: security rules, settings, queueing, copying to a device."""
import http.client
import json
import os
import re
import socket
import threading
import time

import pytest

import app
import device


@pytest.fixture
def srv(tmp_path, monkeypatch):
    music = tmp_path / "music"
    music.mkdir()
    monkeypatch.setattr(app, "CONFIG_PATH", str(tmp_path / "settings.json"))
    monkeypatch.setattr(app, "SESSION_PATH", str(tmp_path / ".swimdl-session"))
    monkeypatch.setattr(app, "settings", {**app.settings, "out_dir": str(music), "device_folder": ""})
    monkeypatch.setattr(app, "jobs", [])
    server = app.Server(("127.0.0.1", 0), app.Handler)
    monkeypatch.setattr(app, "PORT", server.server_port)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server.server_port
    server.shutdown()
    server.server_close()


def call(port, path, body=None, key=True, host=None, full=False):
    """key=True sends this launch's key, False none, or a string to send instead."""
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    headers = {"Host": host or f"127.0.0.1:{port}"}
    if key:
        headers["X-SwimDL"] = app.TOKEN if key is True else key
    if body is not None:
        headers["Content-Type"] = "application/json"
        c.request("POST", path, json.dumps(body), headers)
    else:
        c.request("GET", path, headers=headers)
    r = c.getresponse()
    data = r.read()
    c.close()
    try:
        out = json.loads(data)
    except ValueError:
        out = data.decode("utf-8", "replace")
    return (r.status, out, dict(r.getheaders())) if full else (r.status, out)


def test_state(srv):
    code, s = call(srv, "/api/state")
    assert code == 200 and s["app"] == "SwimDL" and s["version"] == app.VERSION
    assert s["window"] is False and s["jobs"] == [] and s["copy"]["status"] == "idle"


def test_page_is_served(srv):
    code, page = call(srv, "/")
    assert code == 200 and "<title>SwimDL</title>" in page


def test_other_websites_cannot_drive_it(srv):
    assert call(srv, "/api/queue", {"text": "https://youtu.be/x"}, key=False)[0] == 403
    assert call(srv, "/api/state", host="evil.example:80")[0] == 403        # DNS rebinding
    assert call(srv, "/api/quit", {}, host=f"evil.example:{srv}")[0] == 403
    assert call(srv, "/api/nope")[0] == 404


def test_settings_are_validated_and_saved(srv, tmp_path):
    code, r = call(srv, "/api/settings", {"out_dir": "relative/folder"})
    assert code == 400
    new = str(tmp_path / "new music")
    code, r = call(srv, "/api/settings", {"out_dir": new, "bitrate": "999k", "normalize": False,
                                          "device_folder": "../MUSIC/./Swim", "cookies_browser": "evil"})
    assert code == 200
    s = r["settings"]
    assert s["out_dir"] == new and os.path.isdir(new)
    assert s["bitrate"] == "192k" and s["normalize"] is False
    assert s["device_folder"] == "MUSIC/Swim" and s["cookies_browser"] == ""
    with open(app.CONFIG_PATH, encoding="utf-8") as f:
        assert json.load(f)["out_dir"] == new


def test_text_that_is_not_a_link(srv):
    code, r = call(srv, "/api/queue", {"text": "hello"})
    assert code == 200 and len(r["queued"]) == 1
    job = call(srv, "/api/state")[1]["jobs"][0]
    assert job["status"] == "error" and "isn't a link" in job["message"]
    assert call(srv, "/api/remove", {"id": job["id"]})[0] == 200
    assert call(srv, "/api/state")[1]["jobs"] == []


def test_copy_needs_a_real_device(srv):
    code, r = call(srv, "/api/copy", {"drive": os.path.expanduser("~"), "names": ["x"]})
    assert code == 400 and "plugged in" in r["error"]


def test_copy_to_a_device(srv, tmp_path, monkeypatch):
    music, dev = app.settings["out_dir"], tmp_path / "PLAYER"
    dev.mkdir()
    os.makedirs(os.path.join(music, "Mix"))
    for n in ("01 - A.mp3", "02 - B.mp3"):
        with open(os.path.join(music, "Mix", n), "wb") as f:
            f.write(b"\xff" * 2048)
    fake = [{"path": str(dev), "label": "PLAYER", "free": 10 ** 9, "total": 2 * 10 ** 9, "tracks": 0}]
    monkeypatch.setattr(device, "list_drives", lambda: fake)

    lib = call(srv, "/api/library?drive=" + str(dev))[1]
    assert lib["target"] == str(dev) and lib["items"][0]["missing"] == 2

    def copy():
        assert call(srv, "/api/copy", {"drive": str(dev), "names": ["Mix", "../evil"]})[0] == 200
        for _ in range(100):
            c = call(srv, "/api/state")[1]["copy"]
            if c["status"] != "copying":
                return c
            time.sleep(0.05)
        raise AssertionError("copy never finished")

    c = copy()
    assert c["status"] == "done" and "PLAYER" in c["message"]
    assert sorted(os.listdir(dev / "Mix")) == ["01 - A.mp3", "02 - B.mp3"]
    assert "Already on PLAYER" in copy()["message"]
    assert call(srv, "/api/library?drive=" + str(dev))[1]["items"][0]["missing"] == 0


def test_music_from_the_old_default_folder_is_kept(tmp_path, monkeypatch):
    legacy = tmp_path / "old"
    legacy.mkdir()
    (legacy / "Song.mp3").write_bytes(b"x")
    monkeypatch.setattr(app, "LEGACY_OUT", str(legacy))
    monkeypatch.setattr(app, "CONFIG_PATH", str(tmp_path / "none.json"))
    monkeypatch.setattr(app, "settings", {**app.settings, "out_dir": "default"})
    app.load_settings()
    assert app.settings["out_dir"] == str(legacy)


def test_a_busy_port_is_skipped(monkeypatch):
    busy = socket.socket()
    busy.bind(("127.0.0.1", 0))
    busy.listen()
    free = socket.socket()
    free.bind(("127.0.0.1", 0))
    free_port = free.getsockname()[1]
    free.close()
    monkeypatch.setattr(app, "PORTS", [busy.getsockname()[1], free_port])
    monkeypatch.setattr(app, "_probe", lambda port: "other")
    server = app.open_server()
    try:
        assert server is not None and app.PORT == free_port
    finally:
        server.server_close()
        busy.close()


def test_a_second_copy_hands_over_to_the_first(srv, monkeypatch):
    app.write_session()                 # what the running copy leaves for its own user
    opened = []
    monkeypatch.setattr(app.webbrowser, "open", opened.append)
    monkeypatch.setattr(app, "PORTS", [srv])
    assert app.open_server() is None
    # No window in this test, so the page opens in the browser, with the key.
    assert opened == [f"http://127.0.0.1:{srv}/#k={app.TOKEN}"]


def test_someone_elses_swimdl_is_left_alone(srv, monkeypatch):
    # Another user's SwimDL on this port: no key file of ours, so don't touch it.
    monkeypatch.setattr(app, "PORTS", [srv])
    monkeypatch.setattr(app.webbrowser, "open", lambda url: pytest.fail("opened " + url))
    with pytest.raises(SystemExit):
        app.open_server()               # the only port is taken: no free port left


# ---- privacy and security -------------------------------------------------

def test_the_api_needs_this_launchs_key(srv):
    for path in ("/api/state", "/api/library", "/api/search?q=x"):
        assert call(srv, path, key=False)[0] == 403
        assert call(srv, path, key="guess")[0] == 403
    for path in ("/api/settings", "/api/queue", "/api/open-folder", "/api/quit"):
        assert call(srv, path, {}, key=False)[0] == 403
        assert call(srv, path, {}, key="1")[0] == 403       # the old fixed header
    assert call(srv, "/api/state")[0] == 200


def test_hello_reveals_nothing(srv):
    assert call(srv, "/api/hello", key=False) == (200, {"app": "SwimDL"})


def test_the_page_runs_only_its_own_script(srv):
    code, page, headers = call(srv, "/", key=False, full=True)
    assert code == 200
    csp = headers["Content-Security-Policy"]
    nonce = re.search(r"'nonce-([\w-]+)'", csp).group(1)
    assert page.count("<script") == 1 and f'<script nonce="{nonce}">' in page
    assert "default-src 'none'" in csp and "connect-src 'self'" in csp
    assert "unsafe-inline" not in csp.split("script-src")[1].split(";")[0]
    assert headers["X-Frame-Options"] == "DENY" and headers["X-Content-Type-Options"] == "nosniff"
    assert app.TOKEN not in page        # the key is never in the page itself
    other = call(srv, "/", key=False, full=True)[2]["Content-Security-Policy"]
    assert other != csp                 # a fresh nonce every time


def test_huge_requests_are_refused(srv):
    c = http.client.HTTPConnection("127.0.0.1", srv, timeout=10)
    c.putrequest("POST", "/api/queue", skip_host=True)
    c.putheader("Host", f"127.0.0.1:{srv}")
    c.putheader("X-SwimDL", app.TOKEN)
    c.putheader("Content-Length", "50000000")
    c.endheaders()
    assert c.getresponse().status == 413
    c.close()


def test_open_folder_stays_in_the_music_folder(srv, tmp_path, monkeypatch):
    opened = []
    monkeypatch.setattr(device, "open_in_file_browser", opened.append)
    music = app.settings["out_dir"]
    os.makedirs(os.path.join(music, "Album"))
    for name in ("..", ".", "../..", "..\\..", "Album/..", "C:"):
        call(srv, "/api/open-folder", {"name": name})
    call(srv, "/api/open-folder", {"name": "Album"})
    assert opened[:-1] == [music] * 6 and opened[-1] == os.path.join(music, "Album")


@pytest.mark.skipif(os.name == "nt", reason="Windows keeps a user's profile folder private already")
def test_settings_and_key_are_readable_only_by_you(srv, tmp_path):
    app.save_settings()
    app.write_session()
    for p in (app.CONFIG_PATH, app.SESSION_PATH):
        assert os.stat(p).st_mode & 0o777 == 0o600, p
    loose = tmp_path / "loose.json"
    loose.write_text("{}")
    os.chmod(loose, 0o644)
    app.write_private(str(loose), "{}")
    assert os.stat(loose).st_mode & 0o777 == 0o600


def test_key_file_is_removed_only_by_its_owner(srv):
    app.write_session()
    app.remove_session()
    assert not os.path.exists(app.SESSION_PATH)
    app.write_private(app.SESSION_PATH, json.dumps({"port": 1, "token": "another launch"}))
    app.remove_session()
    assert os.path.exists(app.SESSION_PATH)  # not ours: left alone


def test_eject_only_takes_a_drive_letter(monkeypatch):
    monkeypatch.setattr(device, "IS_WIN", True)
    monkeypatch.setattr(device, "IS_MAC", False)
    ran = []
    monkeypatch.setattr(device.subprocess, "run", lambda *a, **k: ran.append(a))
    ok, _ = device.eject("x');Start-Process calc;('")
    assert not ok and ran == []


@pytest.mark.parametrize("err, want", [
    ("ERROR: [youtube] x: Sign in to confirm your age", "Age-restricted"),
    ("Sign in to confirm you're not a bot", "not a bot"),
    ("Private video", "private"),
    ("ERROR: No suitable extractor found for URL https://example.com/x.exe", "doesn't download from that website"),
    ("Video unavailable", "Not available"),
    ("<urlopen error [Errno 11001] getaddrinfo failed>", "Network problem"),
])
def test_friendly_errors(err, want):
    assert want in app._friendly(Exception(err))
