@echo off
title Talos auto-start
echo This makes Talos start by itself on THIS PC whenever THIS drive is plugged in.
echo It adds one small startup item for your Windows user (no administrator needed).
echo Only do this on a PC you own or trust. You can undo it with "Remove auto-start from this PC.bat".
echo.
pause
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\install-watch.ps1"
pause
