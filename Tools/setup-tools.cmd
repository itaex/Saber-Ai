@echo off
setlocal EnableDelayedExpansion
cd /d "%~dp0"
rem Sets PY to a python.exe (or leaves it empty). Shared by Start Saber.cmd and setup-python.cmd.
set "PY="
for /f "delims=" %%D in ('dir /b /ad /o-n "%LOCALAPPDATA%\Programs\Python\Python3*" 2^>nul') do (
  if not defined PY if exist "%LOCALAPPDATA%\Programs\Python\%%D\python.exe" set "PY=%LOCALAPPDATA%\Programs\Python\%%D\python.exe"
)
for /f "delims=" %%D in ('dir /b /ad /o-n "%ProgramFiles%\Python3*" 2^>nul') do (
  if not defined PY if exist "%ProgramFiles%\%%D\python.exe" set "PY=%ProgramFiles%\%%D\python.exe"
)
if not defined PY for /f "delims=" %%P in ('where python 2^>nul ^| findstr /v /i WindowsApps') do (
  if not defined PY set "PY=%%P"
)

if not defined PY (
  echo Install Python 3.11 or newer from https://www.python.org/downloads/ first
  echo ^(tick "Add python.exe to PATH"^), then run this again.
  pause
  exit /b 1
)
echo Using %PY%
set "FAILED="
for /f "usebackq delims=" %%R in ("requirements-tools.txt") do (
  echo.
  echo === %%R
  "%PY%" -m pip install --upgrade --target python_vendor --only-binary=:all: --disable-pip-version-check "%%R"
  if errorlevel 1 set "FAILED=!FAILED! %%R"
)
echo.
if defined FAILED (
  echo These could not be installed for this Python version:!FAILED!
  echo The rest is installed. If the list has av, numpy, comtypes, install Python 3.13 instead and run this again.
) else (
  echo Ready. Double-click "Start Tools.cmd".
)
pause
