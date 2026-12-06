@echo off
rem Installs Holon for this user, then prints the entry to add to Claude Desktop.
rem Usage: install-windows.bat [vault folder]   (default: the example vault)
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
%PY% -m pip install --user --quiet --no-warn-script-location -e ".[mcp]"
if errorlevel 1 (
  echo The install failed. The messages above say why.
  pause
  exit /b 1
)
set "VAULT=%~1"
if "%VAULT%"=="" set "VAULT=%CD%\examples\harbor-bakery"
%PY% -m holon.cli --vault "%VAULT%" status
%PY% -m holon.cli --vault "%VAULT%" setup-claude
echo.
pause
