@echo off
setlocal
cd /d "%~dp0"
rem Finds python.exe, runs the one-time setup if needed, then starts Saber without a console window.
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

set "READY="
if exist "%~dp0python_vendor\requests" set "READY=1"
if not defined PY set "READY="
if not defined READY (
  echo First start: running the one-time setup...
  call "%~dp0Install.cmd"
  exit /b
)
set "PYW=%PY:python.exe=pythonw.exe%"
if not exist "%PYW%" set "PYW=%PY%"
start "" "%PYW%" "%~dp0saber.py"
