#!/bin/bash
# SwimDL launcher for macOS. Double-click it in Finder.
cd "$(dirname "$0")" || exit 1
clear
echo "SwimDL"
echo

# ---- find Python 3.11+ ----
PY=""
for cand in python3 python3.13 python3.12 python3.11 \
            /Library/Frameworks/Python.framework/Versions/Current/bin/python3 \
            /opt/homebrew/bin/python3 /usr/local/bin/python3; do
  if command -v "$cand" >/dev/null 2>&1 && \
     "$cand" -c 'import sys; sys.exit(sys.version_info < (3,11))' >/dev/null 2>&1; then
    PY="$cand"; break
  fi
done
if [ -z "$PY" ]; then
  echo "SwimDL needs Python 3.11 or newer, which isn't installed."
  echo "Opening the download page. Install it, then double-click this launcher again."
  open "https://www.python.org/downloads/macos/"
  read -n 1 -s -r -p "Press any key to close."
  exit 1
fi

# ---- first run: private Python environment in .venv ----
if [ ! -x ".venv/bin/python" ]; then
  echo "First start: setting up SwimDL. This takes a minute or two, once."
  "$PY" -m venv .venv && \
  .venv/bin/python -m pip install --disable-pip-version-check -q --upgrade pip && \
  .venv/bin/python -m pip install --disable-pip-version-check -q --find-links packaging/wheels -r requirements.txt || {
    echo; echo "Setup failed. Check your internet connection and try again."
    echo "(To start over, delete the .venv folder next to this file.)"
    rm -rf .venv
    read -n 1 -s -r -p "Press any key to close."; exit 1; }
  touch .venv/last-update
elif [ -n "$(find .venv/last-update -mtime +0 2>/dev/null)" ] || [ ! -f .venv/last-update ]; then
  # Keep the YouTube downloader fresh - YouTube changes often. At most once a day.
  echo "Checking for updates..."
  .venv/bin/python -m pip install --disable-pip-version-check -q --find-links packaging/wheels --upgrade -r requirements.txt
  touch .venv/last-update
fi

echo
echo "SwimDL is opening in your browser."
echo "Keep this window open while you use it. Click Quit in the app (or close this window) to stop."
echo
exec .venv/bin/python app.py
