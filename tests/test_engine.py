"""Pure helpers in engine.py: file names, titles, links, matching."""
import os

import pytest

import engine


@pytest.mark.parametrize("raw, want", [
    ("Song: Live?", "Song Live"),
    ('AC/DC - "T.N.T."', "ACDC - T.N.T"),
    ("  spaced   out  ", "spaced out"),
    ("", "untitled"),
    (" ..", "untitled"),
    ("CON", "_CON"),
    ("nul.mp3", "_nul.mp3"),
    ("Beyoncé – Halo", "Beyoncé – Halo"),
    ("tab\there", "tab here"),
])
def test_sanitize(raw, want):
    assert engine.sanitize(raw) == want


def test_sanitize_is_short_and_safe_everywhere():
    name = engine.sanitize("x" * 500 + ".")
    assert len(name) <= 100
    for ch in '\\/:*?"<>|':
        assert ch not in engine.sanitize(f"a{ch}b")
    assert not engine.sanitize("ends with dot.").endswith(".")


@pytest.mark.parametrize("raw, want", [
    ("Levitating (Official Music Video)", "Levitating"),
    ("Song [HD]", "Song"),
    ("Song (Lyrics)", "Song"),
    ("Song (Official Audio) [4K]", "Song"),
    ("Song (Live at Wembley)", "Song (Live at Wembley)"),
])
def test_clean_title(raw, want):
    assert engine.clean_title(raw) == want


def test_split_artist_title():
    assert engine.split_artist_title("Duran Duran - Rio (Official Video)") == ("Duran Duran", "Rio")
    assert engine.split_artist_title("Rio", "Duran Duran - Topic") == ("Duran Duran", "Rio")
    assert engine.split_artist_title("Rio", "DuranDuranVEVO") == ("DuranDuran", "Rio")
    assert engine.track_label("A", "B") == "A - B"
    assert engine.track_label("", "B") == "B"


@pytest.mark.parametrize("url, kind, label", [
    ("https://music.youtube.com/watch?v=abc", "youtube", "YT Music"),
    ("https://www.youtube.com/playlist?list=PL1", "youtube", "YouTube"),
    ("https://youtu.be/abc", "youtube", "YouTube"),
    ("https://m.youtube.com/watch?v=abc", "youtube", "YouTube"),
    ("https://open.spotify.com/track/4uLU6hMCjMI75M1A2tKUQC", "spotify", "Spotify"),
    ("spotify:album:4aawyAB9vmqN3uQ7FjRGTy", "spotify", "Spotify"),
    ("https://spotify.link/abcdef", "spotify", "Spotify"),
    ("https://music.amazon.com/albums/B0", "amazon", "Amazon Music"),
    ("https://music.amazon.co.uk/albums/B0", "amazon", "Amazon Music"),
    ("https://soundcloud.com/a/b", "web", "SoundCloud"),
    ("https://artist.bandcamp.com/album/x", "web", "Bandcamp"),
    ("https://example.org/song", "web", "example.org"),
    ("not a link", None, "Link"),
])
def test_classify_and_label(url, kind, label):
    assert engine.classify(url) == kind
    assert engine.source_label(url) == label


@pytest.mark.parametrize("url, want", [
    ("https://open.spotify.com/playlist/37i9dQZF1DX4UtSsGT1Sbe?si=x", ("playlist", "37i9dQZF1DX4UtSsGT1Sbe")),
    ("https://open.spotify.com/intl-de/album/4aawyAB9vmqN3uQ7FjRGTy", ("album", "4aawyAB9vmqN3uQ7FjRGTy")),
    ("https://open.spotify.com/embed/track/4uLU6hMCjMI75M1A2tKUQC", ("track", "4uLU6hMCjMI75M1A2tKUQC")),
    ("spotify:track:4uLU6hMCjMI75M1A2tKUQC", ("track", "4uLU6hMCjMI75M1A2tKUQC")),
])
def test_spotify_links(url, want):
    assert engine._SP_RE.search(url).groups() == want


def _r(title, artist, dur):
    return {"title": title, "artists": [{"name": artist}], "duration_seconds": dur}


def test_matching_prefers_the_original():
    want = ("Levitating", "Dua Lipa", 203)
    good = engine._score(*want, _r("Levitating", "Dua Lipa", 204), 3)
    assert good > engine._score(*want, _r("Levitating (Karaoke Version)", "Sing King", 203), 0)
    assert good > engine._score(*want, _r("Levitating", "Some Cover Band", 203), 0)
    assert good > engine._score(*want, _r("Levitating", "Dua Lipa", 320), 0)  # wrong length
    assert good > engine._score(*want, _r("Physical", "Dua Lipa", 203), 0)


def test_partials_are_cleaned(tmp_path):
    stem = "01 - A - B"
    (tmp_path / (engine.temp_stem(stem) + ".webm.part")).write_bytes(b"x")
    (tmp_path / (engine.temp_stem(stem) + ".mp3")).write_bytes(b"x")
    (tmp_path / "02 - keep.mp3").write_bytes(b"x")
    engine.remove_partials(str(tmp_path), stem)
    assert os.listdir(tmp_path) == ["02 - keep.mp3"]
    engine.remove_partials(str(tmp_path / "missing"), stem)  # no error


def test_tools_are_available():
    t = engine.tool_status()
    assert t["ffmpeg"], "ffmpeg should come with imageio-ffmpeg"
    assert t["deno"], "deno should come with the deno package"
    assert t["yt_dlp"]


@pytest.mark.network
def test_search_youtube_music():
    r = engine.search("dua lipa levitating", "songs", limit=5)
    assert r and all(x["url"].startswith("https://music.youtube.com/") for x in r)
    assert any("levitating" in x["title"].lower() for x in r)


@pytest.mark.network
def test_spotify_playlist_track_list():
    plan = engine.resolve("https://open.spotify.com/album/4aawyAB9vmqN3uQ7FjRGTy")
    assert plan["is_list"] and len(plan["tracks"]) >= 10
