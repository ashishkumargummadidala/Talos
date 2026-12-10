@echo off
title Talos setup
echo Installing Talos into this folder. Needs internet and several GB of space. Do not close this window.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0setup.ps1"
if errorlevel 1 (echo. & echo Setup stopped with an error. Read the message above, fix it, and run this again - it resumes. )
pause
