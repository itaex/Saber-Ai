@echo off
setlocal
cd /d "%~dp0"
title Saber voice engine setup
echo.
echo   Installing Saber's voice engine (Chatterbox). One time only, about 3 GB.
echo   It runs in its own Python 3.11 so Saber herself stays light.
echo.
set "ENV=%~dp0Tools\voice-clone\env"

rem ---- Python 3.11 (the version Chatterbox supports) --------------------------
set "PY311="
py -3.11 -c "import sys" >nul 2>nul && set "PY311=py -3.11"
if not defined PY311 if exist "%LOCALAPPDATA%\Programs\Python\Python311\python.exe" set "PY311="%LOCALAPPDATA%\Programs\Python\Python311\python.exe""
if not defined PY311 (
  echo   Installing Python 3.11 for the voice engine...
  winget install -e --id Python.Python.3.11 --scope user --accept-package-agreements --accept-source-agreements
  if exist "%LOCALAPPDATA%\Programs\Python\Python311\python.exe" set "PY311="%LOCALAPPDATA%\Programs\Python\Python311\python.exe""
)
if not defined PY311 (
  echo   Could not find or install Python 3.11. Install it from https://www.python.org/downloads/ and run this again.
  pause
  exit /b 1
)

if "%~1"=="gpu" goto gpu
if not exist "%ENV%\Scripts\python.exe" %PY311% -m venv "%ENV%"
"%ENV%\Scripts\python.exe" -m pip install --upgrade pip
"%ENV%\Scripts\python.exe" -m pip install chatterbox-tts
if errorlevel 1 (
  echo   The voice engine could not be installed. See the messages above.
  pause
  exit /b 1
)

:gpu
rem NVIDIA cards (including RTX 50xx) need a recent PyTorch build with CUDA 12.8.
where nvidia-smi >nul 2>nul
if not errorlevel 1 (
  echo.
  echo   Installing GPU support for your NVIDIA card...
  "%ENV%\Scripts\python.exe" -m pip install --upgrade --force-reinstall --no-deps torch torchaudio --index-url https://download.pytorch.org/whl/cu128
)
echo.
echo   Voice engine ready. Restart Saber, then turn on her voice in Settings - Voice.
pause
