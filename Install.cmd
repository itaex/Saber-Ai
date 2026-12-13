@echo off
setlocal EnableDelayedExpansion
cd /d "%~dp0"
title Saber setup
echo.
echo   ==========================================
echo      SABER  -  one-time setup
echo   ==========================================
echo.

rem ---- 1. Python ------------------------------------------------------------
call :find_python
if not defined PY (
  echo   Python was not found. Installing Python 3.13 for your user account...
  where winget >nul 2>nul
  if errorlevel 1 (
    echo.
    echo   Could not install it automatically ^(winget is missing^).
    echo   Install Python 3.13 from https://www.python.org/downloads/
    echo   and tick "Add python.exe to PATH", then run Install.cmd again.
    pause
    exit /b 1
  )
  winget install -e --id Python.Python.3.13 --scope user --accept-package-agreements --accept-source-agreements
  call :find_python
)
if not defined PY (
  echo   Python is still missing. Restart your PC and run Install.cmd again.
  pause
  exit /b 1
)
echo   Python: %PY%

rem ---- 2. Saber's libraries ------------------------------------------------
echo.
echo   Installing Saber's libraries into python_vendor (a few minutes the first time)...
set "FAILED="
for /f "usebackq eol=# delims=" %%R in ("requirements-python.txt") do (
  echo     - %%R
  "%PY%" -m pip install --upgrade --target python_vendor --only-binary=:all: --disable-pip-version-check -q "%%R"
  if errorlevel 1 set "FAILED=!FAILED! %%R"
)
if defined FAILED (
  echo.
  echo   These could not be installed for this Python version:!FAILED!
  echo   Saber still runs; only the features that need them ^(microphone, speech^) are off.
  echo   Python 3.13 has the widest support if you want everything.
)

rem ---- 3. Ollama (her local brain) ------------------------------------------
echo.
set "OLLAMA="
where ollama >nul 2>nul && set "OLLAMA=1"
if exist "%LOCALAPPDATA%\Programs\Ollama\ollama.exe" set "OLLAMA=1"
if defined OLLAMA (
  echo   Ollama is installed. Saber downloads her model on first start.
) else (
  echo   Saber thinks with a free local AI called Ollama ^(or a cloud API key you add in Settings^).
  choice /c YN /m "  Install Ollama now"
  if not errorlevel 2 (
    winget install -e --id Ollama.Ollama --accept-package-agreements --accept-source-agreements
    if errorlevel 1 echo   Could not install it automatically. Get it from https://ollama.com/download
  )
)

rem ---- 4. Desktop shortcut -----------------------------------------------------
powershell -NoProfile -Command "$s=(New-Object -ComObject WScript.Shell).CreateShortcut([Environment]::GetFolderPath('Desktop')+'\Saber.lnk');$s.TargetPath='%~dp0Start Saber.cmd';$s.WorkingDirectory='%~dp0';$s.IconLocation='%~dp0animations\saber.ico';$s.WindowStyle=7;$s.Save()" >nul 2>nul && echo. && echo   Added a "Saber" shortcut to your desktop.

echo.
echo   All set. Starting Saber...
set "PYW=%PY:python.exe=pythonw.exe%"
if not exist "%PYW%" set "PYW=%PY%"
start "" "%PYW%" "%~dp0saber.py"
timeout /t 3 >nul
exit /b 0

:find_python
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
exit /b 0
