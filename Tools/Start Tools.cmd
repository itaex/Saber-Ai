@echo off
setlocal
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
  echo.
  echo   Python is not installed on this PC.
  echo   1. Install Python 3.11 or newer from https://www.python.org/downloads/
  echo      and tick "Add python.exe to PATH" on the first screen.
  echo   2. Double-click setup-tools.cmd once.
  echo   3. Double-click this file again.
  echo.
  pause
  exit /b 1
)
if not exist "%~dp0python_vendor\av" (
  echo.
  echo   The video libraries are not installed yet. Double-click setup-tools.cmd once, then run this again.
  echo.
  pause
  exit /b 1
)
set "PYW=%PY:python.exe=pythonw.exe%"
if not exist "%PYW%" set "PYW=%PY%"
start "" "%PYW%" "%~dp0saber_tools.pyw"
