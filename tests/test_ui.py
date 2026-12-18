"""Static checks on the interface: accessible names, contrast, neutral wording."""
import os
import re
import shutil
import subprocess
from html.parser import HTMLParser

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
UI = open(os.path.join(ROOT, "ui.html"), encoding="utf-8").read()


class Tree(HTMLParser):
    """Collect elements with their attributes and text."""
    def __init__(self):
        super().__init__()
        self.stack, self.els, self.labels_for = [], [], set()

    def handle_starttag(self, tag, attrs):
        el = {"tag": tag, "attrs": dict(attrs), "text": "", "in_label": any(e["tag"] == "label" for e in self.stack)}
        self.els.append(el)
        if tag == "label" and el["attrs"].get("for"):
            self.labels_for.add(el["attrs"]["for"])
        if tag not in ("input", "img", "meta", "link", "br"):
            self.stack.append(el)

    def handle_endtag(self, tag):
        for i in range(len(self.stack) - 1, -1, -1):
            if self.stack[i]["tag"] == tag:
                del self.stack[i:]
                break

    def handle_data(self, data):
        for el in self.stack:
            el["text"] += data


def _tree():
    t = Tree()
    t.feed(UI)
    return t


def test_page_language_and_title():
    assert re.search(r'<html lang="en"', UI)
    assert "<title>SwimDL</title>" in UI


def test_every_button_has_a_name():
    for el in _tree().els:
        if el["tag"] == "button":
            name = el["attrs"].get("aria-label") or el["text"].strip()
            assert name, f"button without a name: {el['attrs']}"


def test_every_field_has_a_label():
    t = _tree()
    for el in t.els:
        if el["tag"] in ("input", "select", "textarea") and el["attrs"].get("type") != "hidden":
            a = el["attrs"]
            assert el["in_label"] or a.get("id") in t.labels_for or a.get("aria-label") or a.get("aria-labelledby"), \
                f"unlabelled field: {a}"


def test_images_have_alt_and_icons_are_hidden():
    for el in _tree().els:
        if el["tag"] == "img":
            assert "alt" in el["attrs"]
    for svg in re.findall(r"<svg[^>]*>", re.sub(r"<link [^>]*>", "", UI)):  # (the favicon is a link)
        assert 'aria-hidden="true"' in svg, svg


def _vars(block):
    return dict(re.findall(r"--([\w-]+):\s*(#[0-9a-fA-F]{6})", block))


def _lum(hexc):
    rgb = [int(hexc[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    rgb = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
    return 0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]


def _contrast(a, b):
    la, lb = sorted((_lum(a), _lum(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


LIGHT = _vars(UI.split("@media (prefers-color-scheme: dark)")[0])
DARK = {**LIGHT, **_vars(re.search(r"prefers-color-scheme: dark\)\s*\{(.*?)\n  \}", UI, re.S).group(1))}
PAIRS = [("text", "card"), ("text", "bg"), ("dim", "card"), ("dim", "bg"), ("faint", "card"), ("faint", "bg"),
         ("on-accent", "accent"), ("accent-d", "accent-bg"), ("accent-d", "card"), ("ok", "card"), ("ok", "ok-bg"),
         ("err", "card"), ("err", "err-bg"), ("yt", "yt-bg"), ("sp", "sp-bg"), ("am", "am-bg"), ("dim", "hover")]


@pytest.mark.parametrize("theme", ["light", "dark"])
@pytest.mark.parametrize("fg, bg", PAIRS)
def test_text_contrast_meets_wcag_aa(theme, fg, bg):
    v = LIGHT if theme == "light" else DARK
    ratio = _contrast(v[fg], v[bg])
    assert ratio >= 4.5, f"{theme}: --{fg} on --{bg} is {ratio:.2f}:1"


DEVICE_WORDS = re.compile(r"openswim|shokz", re.I)
USER_FACING = ["ui.html", "README.md", "engine.py", "device.py", "app.py", "amazon_music.py",
               "packaging/windows/launcher.py", "packaging/mac/SwimDL", "packaging/mac/Info.plist",
               "packaging/build.py", "docs/demo.html", ".github/workflows/build.yml"]


@pytest.mark.parametrize("path", USER_FACING)
def test_no_device_brand_names(path):
    full = os.path.join(ROOT, path)
    if not os.path.exists(full):
        pytest.skip("not present")
    for n, line in enumerate(open(full, encoding="utf-8"), 1):
        if "LEGACY_OUT" in line:  # the folder name older versions used, kept for upgrades
            continue
        assert not DEVICE_WORDS.search(line), f"{path}:{n}: {line.strip()}"


@pytest.mark.skipif(not shutil.which("node"), reason="Node.js not installed")
def test_page_script_parses(tmp_path):
    script = re.search(r"<script>(.*)</script>", UI, re.S).group(1)
    f = tmp_path / "ui.js"
    f.write_text(script, encoding="utf-8")
    r = subprocess.run(["node", "--check", str(f)], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr


# ---- security ---------------------------------------------------------------

def test_no_inline_event_handlers():
    # The page's security policy only runs SwimDL's own <script>, so handlers
    # written into the HTML (onclick="...") would be blocked; there must be none.
    assert not re.search(r"""\son[a-z]+\s*=\s*["']""", UI)
    assert not re.search(r"""(href|src|action)\s*=\s*["']\s*javascript:""", UI, re.I)


def test_outside_links_and_pictures_go_through_safe_url():
    for attr in ("href", "src"):
        for m in re.finditer(attr + r'="\$\{([^}]*)\}', UI):
            assert m.group(1).startswith("esc(safeUrl("), m.group(0)


@pytest.mark.skipif(not shutil.which("node"), reason="Node.js not installed")
def test_safe_url_only_allows_web_links(tmp_path):
    line = re.search(r"^const safeUrl = .*$", UI, re.M).group(0)
    f = tmp_path / "t.js"
    f.write_text(line + """
const cases = {"https://music.youtube.com/watch?v=x": true, "http://a.b/c": true,
  "javascript:alert(1)": false, " javascript:alert(1)": false, "JAVASCRIPT:x": false,
  "data:text/html,x": false, "file:///etc/passwd": false, "//evil.example": false, "": false};
for (const [u, ok] of Object.entries(cases))
  if ((safeUrl(u) !== "") !== ok) { console.error("wrong for", u); process.exit(1); }
""", encoding="utf-8")
    r = subprocess.run(["node", str(f)], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr
