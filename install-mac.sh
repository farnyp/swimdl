#!/bin/bash
# Installs (or updates) SwimDL on a Mac, without the "Apple could not verify"
# warning. Paste this into Terminal:
#
#   curl -fsSL https://raw.githubusercontent.com/farnyp/swimdl/main/install-mac.sh | bash
#
# What it does: downloads SwimDL-Mac.zip from the latest GitHub release, checks
# it against the SHA-256 fingerprint GitHub publishes for that file, puts
# SwimDL.app in Applications and opens it. Files downloaded from Terminal
# aren't flagged by macOS, so there's no warning to click through.
set -euo pipefail

# Everything is inside main, which runs only after the whole script has
# arrived, so a dropped connection can't leave a half-run install.
main() {
REPO="farnyp/swimdl"
ASSET="SwimDL-Mac.zip"

say() { printf '%s\n' "$*"; }
die() { printf 'SwimDL install stopped: %s\n' "$*" >&2; exit 1; }

[ "$(uname -s)" = "Darwin" ] || die "this installer is for Macs."

say "Finding the latest SwimDL..."
JSON="$(curl -fsSL -H "Accept: application/vnd.github+json" \
  "https://api.github.com/repos/$REPO/releases/latest")" || die "couldn't reach GitHub. Check your internet connection."

# Parse with JavaScript for Automation, which every Mac has (no Python needed).
INFO="$(osascript -l JavaScript -e '
function run(argv) {
  var rel = JSON.parse(argv[0]);
  var a = (rel.assets || []).filter(function (x) { return x.name === argv[1]; })[0];
  if (!a) return "";
  return [rel.tag_name, a.browser_download_url, a.digest || ""].join(" ");
}' "$JSON" "$ASSET")"
read -r TAG URL DIGEST <<<"$INFO" || true
[ -n "${URL:-}" ] || die "the latest release has no $ASSET."
case "$URL" in
  "https://github.com/$REPO/releases/download/"*) ;;
  *) die "unexpected download address: $URL" ;;
esac
case "${DIGEST:-}" in
  sha256:????????????????????????????????????????????????????????????????) ;;
  *) die "GitHub didn't publish a fingerprint for $ASSET, so it can't be checked." ;;
esac

TMP="$(mktemp -d "${TMPDIR:-/tmp}/swimdl-install.XXXXXX")"
trap 'rm -rf "$TMP"' EXIT

say "Downloading SwimDL $TAG..."
curl -fsSL -o "$TMP/$ASSET" "$URL" || die "the download failed. Check your internet connection."

GOT="sha256:$(shasum -a 256 "$TMP/$ASSET" | cut -d' ' -f1)"
[ "$GOT" = "$DIGEST" ] || die "the download didn't match GitHub's fingerprint, so it wasn't installed."
say "Download checked."

ditto -x -k "$TMP/$ASSET" "$TMP/unzipped" || die "couldn't unzip the download."
[ -x "$TMP/unzipped/SwimDL.app/Contents/MacOS/SwimDL" ] || die "the download doesn't contain SwimDL.app."

DEST="/Applications"
if [ ! -w "$DEST" ]; then
  DEST="$HOME/Applications"
  mkdir -p "$DEST"
fi

# If SwimDL is running, ask it to quit first (it only listens to its own user's key).
if [ -f "$HOME/.swimdl-session" ]; then
  read -r PORT KEY <<<"$(osascript -l JavaScript -e '
function run(argv) { var s = JSON.parse(argv[0]); return s.port + " " + s.token; }' \
    "$(cat "$HOME/.swimdl-session")" 2>/dev/null)" || true
  if [ -n "${PORT:-}" ] && [ -n "${KEY:-}" ]; then
    curl -s -m 3 -X POST -H "X-SwimDL: $KEY" -H "Content-Type: application/json" -d '{}' \
      "http://127.0.0.1:$PORT/api/quit" >/dev/null 2>&1 && sleep 1 || true
  fi
fi

rm -rf "$DEST/SwimDL.app"
ditto "$TMP/unzipped/SwimDL.app" "$DEST/SwimDL.app"
xattr -dr com.apple.quarantine "$DEST/SwimDL.app" 2>/dev/null || true
say "Installed SwimDL $TAG in $DEST."

if [ -z "${SWIMDL_NO_OPEN:-}" ]; then
  say "Opening SwimDL. The first start takes a minute or two while it sets itself up."
  open "$DEST/SwimDL.app"
fi
}

main "$@"
