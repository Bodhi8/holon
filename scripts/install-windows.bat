@echo off
rem Installs Holon for this user and connects it to Claude Desktop.
rem Double-click this file. It changes nothing outside Python's packages and Claude Desktop's config (backed up first).
setlocal
cd /d "%~dp0.."
set "PY="
where py >nul 2>nul && set "PY=py -3"
if not defined PY where python >nul 2>nul && set "PY=python"
if not defined PY (
  echo Python was not found. Install Python 3.10 or newer from python.org, then run this again.
  pause
  exit /b 1
)
echo Installing Holon with %PY% ...
%PY% -m pip install --user --quiet -e ".[mcp]"
if errorlevel 1 (
  echo The install failed. The messages above say why.
  pause
  exit /b 1
)
%PY% scripts\setup_claude_desktop.py "%USERPROFILE%\Documents\GitHub\second-brain"
echo.
pause
