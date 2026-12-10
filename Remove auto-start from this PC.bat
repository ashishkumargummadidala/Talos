@echo off
title Talos auto-start removal
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\remove-watch.ps1"
pause
