@echo off
rem Updates the voice engine's PyTorch so it can use newer NVIDIA cards (e.g. RTX 50xx).
call "%~dp0setup-voice-clone.cmd" gpu
