"""Copying to a device, using a temporary folder as a stand-in drive."""
import os
import threading

import device


def _song(path, size=1000):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(os.urandom(size))


def _lib(tmp_path):
    lib = tmp_path / "lib"
    _song(str(lib / "Album" / "02 - B.mp3"))
    _song(str(lib / "Album" / "01 - A.mp3"))
    _song(str(lib / "Album" / "10 - J.mp3"))
    _song(str(lib / "Album" / "cover.jpg"))           # not music
    _song(str(lib / "Album" / ".hidden.mp3"))         # hidden partial
    _song(str(lib / "Single - Song.mp3"))
    os.makedirs(lib / "Empty")
    return str(lib)


def test_library_lists_music_only(tmp_path):
    items = device.library(_lib(tmp_path))
    assert [(i["name"], i["folder"], i["count"]) for i in items] == [
        ("Album", True, 3), ("Single - Song.mp3", False, 1)]
    assert device.library(str(tmp_path / "nope")) == []


def test_copy_in_play_order_and_skip_existing(tmp_path):
    lib, dev = _lib(tmp_path), str(tmp_path / "dev")
    os.makedirs(dev)
    todo = device.plan_copy(lib, ["Single - Song.mp3", "Album"], dev)
    names = [os.path.relpath(d, dev) for _, d, _ in todo]
    assert names == [os.path.join("Album", "01 - A.mp3"), os.path.join("Album", "02 - B.mp3"),
                     os.path.join("Album", "10 - J.mp3"), "Single - Song.mp3"]
    seen = []
    assert device.copy_files(todo, lambda f, i, n: seen.append(n))
    assert seen and seen[-1] == "Single - Song.mp3"
    assert device.count_audio(dev) == 4
    assert not any(f.endswith(".part") for _, _, fs in os.walk(dev) for f in fs)
    assert device.plan_copy(lib, ["Album", "Single - Song.mp3"], dev) == []  # nothing left to do


def test_copy_into_a_device_folder(tmp_path):
    lib, dev = _lib(tmp_path), str(tmp_path / "dev")
    os.makedirs(dev)
    todo = device.plan_copy(lib, ["Album"], dev, "MUSIC/Swim")
    assert all(d.startswith(os.path.join(dev, "MUSIC", "Swim")) for _, d, _ in todo)


def test_device_folder_cannot_escape_the_device():
    assert device.safe_subfolder("../../etc") == "etc"
    assert device.safe_subfolder("C:/Windows") == "Windows"
    assert device.safe_subfolder(" Music\\Swim ") == os.path.join("Music", "Swim")
    assert device.safe_subfolder("") == device.safe_subfolder("..") == ""


def test_cancel_leaves_no_half_files(tmp_path):
    lib, dev = _lib(tmp_path), str(tmp_path / "dev")
    _song(os.path.join(lib, "Big.mp3"), 5 << 20)
    stop = threading.Event()
    todo = device.plan_copy(lib, ["Big.mp3"], dev)
    assert device.copy_files(todo, lambda *a: stop.set(), stop) is False
    assert not os.path.exists(os.path.join(dev, "Big.mp3"))
    assert not os.path.exists(os.path.join(dev, "Big.mp3.part"))


def test_mac_junk_only_removed_next_to_real_files(tmp_path):
    _song(str(tmp_path / "a.mp3"))
    _song(str(tmp_path / "._a.mp3"))
    _song(str(tmp_path / "._orphan.mp3"))
    assert device.clean_mac_junk(str(tmp_path)) == 1
    assert sorted(os.listdir(tmp_path)) == ["._orphan.mp3", "a.mp3"]


def test_list_drives_never_crashes():
    drives = device.list_drives()
    assert isinstance(drives, list)
    for d in drives:
        assert {"path", "label", "free", "total", "tracks"} <= set(d)
    assert device.is_drive("") is False
    assert device.is_drive(os.path.expanduser("~")) is False  # the home folder is never a device
