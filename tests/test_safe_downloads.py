"""Downloads can only ever leave a clean, real MP3 behind."""
import os
import subprocess

import pytest
import yt_dlp

import engine

pytestmark = pytest.mark.skipif(not engine.FFMPEG, reason="ffmpeg not available")


def _file_url(path):
    return "file:///" + os.path.abspath(path).replace("\\", "/").lstrip("/")


@pytest.fixture
def local_files(monkeypatch):
    """Let yt-dlp read local files for these tests (the app itself never does)."""
    base = engine._ydl_base
    monkeypatch.setattr(engine, "_ydl_base",
                        lambda: {**base(), "allowed_extractors": ["generic"], "enable_file_urls": True})


def _tone_mp3(path, seconds=3, bitrate="320k"):
    subprocess.run([engine.FFMPEG, "-y", "-loglevel", "error", "-f", "lavfi",
                    "-i", f"sine=frequency=440:duration={seconds}", "-b:a", bitrate,
                    "-metadata", "title=Not this", "-metadata", "comment=run me", str(path)], check=True)
    from mutagen.id3 import ID3, APIC, TXXX
    tags = ID3(str(path))
    tags.add(TXXX(desc="payload", text="<script>alert(1)</script>"))
    tags.add(APIC(mime="image/png", type=3, desc="cover", data=b"\x89PNG not really"))
    tags.save()


def test_a_downloaded_song_is_re_encoded_and_wiped_clean(tmp_path, local_files):
    src = tmp_path / "src" / "song.mp3"
    src.parent.mkdir()
    _tone_mp3(src)
    out = tmp_path / "music"
    engine.download_track(_file_url(src), str(out), "Song", bitrate="128k",
                          tags={"title": "Song", "artist": "Artist", "album": "Album"})
    assert sorted(os.listdir(out)) == ["Song.mp3"]          # nothing else left behind
    from mutagen.mp3 import MP3
    f = MP3(str(out / "Song.mp3"))
    assert set(f.tags.keys()) == {"TIT2", "TPE1", "TALB"}    # only our tags survive
    assert str(f.tags["TIT2"]) == "Song"
    assert abs(f.info.bitrate - 128000) < 16000              # re-encoded, not copied (source was 320k)


@pytest.mark.parametrize("payload", [
    b"MZ\x90\x00" + b"\x00" * 4000,                           # a Windows program
    b"#!/bin/sh\nrm -rf ~\n" * 200,                           # a script
    b"PK\x03\x04" + os.urandom(4000),                         # a zip
])
def test_something_that_isnt_audio_is_refused_and_deleted(tmp_path, local_files, payload):
    src = tmp_path / "src" / "song.mp3"                       # pretends to be a song
    src.parent.mkdir()
    src.write_bytes(payload)
    out = tmp_path / "music"
    with pytest.raises(Exception):
        engine.download_track(_file_url(src), str(out), "Song")
    assert os.listdir(out) == []


def test_check_mp3_rejects_fakes(tmp_path):
    fake = tmp_path / "x.mp3"
    fake.write_bytes(b"MZ" + os.urandom(5000))
    with pytest.raises(engine.NotAudio):
        engine.check_mp3(str(fake))


def test_random_websites_are_refused():
    # Only sites yt-dlp specifically supports; never "download whatever this page links to".
    with yt_dlp.YoutubeDL(engine._ydl_base()) as ydl:
        for url in ("https://example.com/free-song.exe", "http://192.168.1.1/song.mp3",
                    "file:///C:/Windows/notepad.exe"):
            with pytest.raises(yt_dlp.utils.DownloadError):
                ydl.extract_info(url, download=False)


@pytest.mark.parametrize("url, ok", [
    ("https://music.youtube.com/watch?v=abc", True),
    ("https://www.youtube.com/playlist?list=PL1", True),
    ("https://open.spotify.com/track/1", True),
    ("http://music.youtube.com/watch?v=abc", False),          # not https
    ("https://music.youtube.com.evil.example/watch", False),
    ("https://evil.example/song.exe", False),
    ("https://user@music.youtube.com/watch", False),
    ("javascript:alert(1)", False),
    ("", False),
])
def test_search_results_only_link_to_known_music_sites(url, ok):
    r = engine.safe_result({"url": url, "thumb": "http://img.example/x.jpg"})
    assert (r is not None) == ok
    if r:
        assert r["thumb"] == ""                                # pictures must be https too
