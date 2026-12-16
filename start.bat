@echo off
rem ASCI one-click launcher for Windows: sets up anything missing, checks, starts, prints links.
rem Extra options pass through, e.g.  start.bat --open   or   start.bat --check
setlocal
cd /d "%~dp0"
set "PY="
for %%V in (3.12 3.13 3.11) do (
  if not defined PY (
    py -%%V -c "import sys" >nul 2>&1 && set "PY=py -%%V"
  )
)
if not defined PY (
  python -c "import sys; sys.exit(0 if (3,11) <= sys.version_info[:2] else 1)" >nul 2>&1 && set "PY=python"
)
if not defined PY (
  echo [FAIL] Python 3.11 - 3.13 was not found.
  echo        Install Python 3.12 from https://www.python.org/downloads/  ^(tick "Add python.exe to PATH"^), then run this again.
  pause
  exit /b 1
)
%PY% start.py %*
echo.
pause
