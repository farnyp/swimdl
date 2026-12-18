"""The local server: security rules, settings, queueing, copying to a device."""
import http.client
import json
import os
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
    monkeypatch.setattr(app, "settings", {**app.settings, "out_dir": str(music), "device_folder": ""})
    monkeypatch.setattr(app, "jobs", [])
    server = app.Server(("127.0.0.1", 0), app.Handler)
    monkeypatch.setattr(app, "PORT", server.server_port)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield server.server_port
    server.shutdown()
    server.server_close()


def call(port, path, body=None, header=True, host=None):
    c = http.client.HTTPConnection("127.0.0.1", port, timeout=10)
    headers = {"Host": host or f"127.0.0.1:{port}"}
    if body is not None:
        headers["Content-Type"] = "application/json"
        if header:
            headers["X-SwimDL"] = "1"
        c.request("POST", path, json.dumps(body), headers)
    else:
        c.request("GET", path, headers=headers)
    r = c.getresponse()
    data = r.read()
    c.close()
    try:
        return r.status, json.loads(data)
    except ValueError:
        return r.status, data.decode("utf-8", "replace")


def test_state(srv):
    code, s = call(srv, "/api/state")
    assert code == 200 and s["app"] == "SwimDL" and s["version"] == app.VERSION
    assert s["window"] is False and s["jobs"] == [] and s["copy"]["status"] == "idle"


def test_page_is_served(srv):
    code, page = call(srv, "/")
    assert code == 200 and "<title>SwimDL</title>" in page


def test_other_websites_cannot_drive_it(srv):
    assert call(srv, "/api/queue", {"text": "https://youtu.be/x"}, header=False)[0] == 403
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
    seen = []
    monkeypatch.setattr(app, "PORTS", [srv])
    monkeypatch.setattr(app, "_bring_existing_to_front", seen.append)
    assert app.open_server() is None
    assert seen == [f"http://127.0.0.1:{srv}"]


@pytest.mark.parametrize("err, want", [
    ("ERROR: [youtube] x: Sign in to confirm your age", "Age-restricted"),
    ("Sign in to confirm you're not a bot", "not a bot"),
    ("Private video", "private"),
    ("Video unavailable", "Not available"),
    ("<urlopen error [Errno 11001] getaddrinfo failed>", "Network problem"),
])
def test_friendly_errors(err, want):
    assert want in app._friendly(Exception(err))
