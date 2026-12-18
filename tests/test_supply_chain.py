"""What SwimDL downloads to set itself up, and how GitHub builds it."""
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _read(*p):
    return open(os.path.join(ROOT, *p), encoding="utf-8").read()


def test_windows_launcher_checks_the_uv_download():
    src = _read("packaging", "windows", "launcher.py")
    hashes = dict(re.findall(r'"(x86_64|aarch64)": "([0-9a-f]{64})"', src))
    assert set(hashes) == {"x86_64", "aarch64"}
    assert "hashlib.sha256(data).hexdigest()" in src and "UV_SHA256[arch]" in src


def test_mac_launcher_checks_the_uv_download():
    src = _read("packaging", "mac", "SwimDL")
    assert len(re.findall(r'UV_SHA="[0-9a-f]{64}"', src)) == 2
    assert 'shasum -a 256 "$TMP_TGZ"' in src
    # uv is only unpacked after the check, never piped straight from the network
    assert src.index('"$GOT_SHA" != "$UV_SHA"') < src.index('tar -xzf "$TMP_TGZ"')
    assert "| tar" not in src


def test_workflow_is_read_only_except_the_release():
    wf = _read(".github", "workflows", "build.yml")
    top = wf.split("\njobs:")[0]
    assert re.search(r"^permissions:\n  contents: read$", top, re.M)
    assert wf.count("contents: write") == 1
    assert wf.index("contents: write") > wf.index("\n  release:")
    assert "pull_request_target" not in wf


def test_workflow_actions_are_pinned_to_commits():
    wf = _read(".github", "workflows", "build.yml")
    uses = re.findall(r"uses:\s*(\S+)", wf)
    assert uses
    for u in uses:
        assert re.fullmatch(r"[\w.-]+/[\w.-]+@[0-9a-f]{40}", u), u


def test_workflow_never_puts_github_values_straight_into_scripts():
    # ${{ github.* }} inside run: can be abused (e.g. a branch name with shell
    # code in it); values reach scripts through env: instead.
    wf = _read(".github", "workflows", "build.yml")
    for block in re.findall(r"run: \|\n((?:\s{10,}.*\n)+)|run: (.*)\n", wf):
        assert "${{" not in "".join(block)


def test_setup_never_compiles_anything():
    # Compiling on a Mac makes macOS offer to install Apple's developer tools.
    mac = _read("packaging", "mac", "SwimDL")
    assert 'NO_BUILD=(--only-binary ":all:" --find-links "$APP")' in mac
    assert mac.count('"${NO_BUILD[@]}"') == 2
    assert mac.count("pip install") == 2
    win = _read("packaging", "windows", "launcher.py")
    assert 'NO_BUILD = ("--only-binary", ":all:", "--find-links", APP)' in win
    assert win.count("*NO_BUILD") == 2 and win.count('"pip", "install"') == 2


def test_the_source_only_library_ships_ready_made():
    import zipfile
    wheels = os.listdir(os.path.join(ROOT, "packaging", "wheels"))
    assert wheels == ["proxy_tools-0.1.0-py3-none-any.whl"]          # pure Python, any OS
    z = zipfile.ZipFile(os.path.join(ROOT, "packaging", "wheels", wheels[0]))
    assert all(n.startswith(("proxy_tools/", "proxy_tools-0.1.0.dist-info/")) for n in z.namelist())
    assert not any(n.endswith((".so", ".pyd", ".dylib", ".exe")) for n in z.namelist())
    assert "packaging/wheels/" + wheels[0] in _read("packaging", "build.py")


def test_windows_uses_the_x64_python():
    # deno has no Windows ARM build; ARM PCs run x64 Python through emulation.
    assert 'PY_VERSION = "cpython-3.12-windows-x86_64-none"' in _read("packaging", "windows", "launcher.py")
