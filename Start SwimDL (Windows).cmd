@echo off
setlocal
title SwimDL
cd /d "%~dp0"

rem ---- find Python 3.11+ ----
set "PY="
py -3 -c "import sys; sys.exit(sys.version_info < (3,11))" >nul 2>nul && set "PY=py -3"
if not defined PY python -c "import sys; sys.exit(sys.version_info < (3,11))" >nul 2>nul && set "PY=python"
if not defined PY (
  echo.
  echo  SwimDL needs Python 3.11 or newer, which isn't installed.
  echo  Opening the download page. When installing, tick "Add python.exe to PATH",
  echo  then double-click this launcher again.
  echo.
  start "" https://www.python.org/downloads/windows/
  pause
  exit /b 1
)

rem ---- first run: private Python environment in .venv ----
if not exist ".venv\Scripts\python.exe" (
  echo.
  echo  First start: setting up SwimDL. This takes a minute or two, once.
  echo.
  %PY% -m venv .venv || goto :fail
  ".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -q --upgrade pip
  ".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -q --find-links packaging\wheels -r requirements.txt || goto :fail
  echo. > ".venv\last-update"
) else (
  rem Keep the YouTube downloader fresh - YouTube changes often. At most once a day.
  forfiles /p ".venv" /m last-update /d -1 >nul 2>nul && (
    echo  Checking for updates...
    ".venv\Scripts\python.exe" -m pip install --disable-pip-version-check -q --find-links packaging\wheels --upgrade -r requirements.txt
    echo. > ".venv\last-update"
  )
)

start "" ".venv\Scripts\pythonw.exe" app.py
exit /b 0

:fail
echo.
echo  Setup failed. Check your internet connection and try again.
echo  (To start over, delete the ".venv" folder next to this file.)
pause
exit /b 1
