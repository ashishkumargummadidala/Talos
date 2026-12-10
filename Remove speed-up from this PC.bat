@echo off
title Talos - remove speed-up
set "FAST=%LOCALAPPDATA%\TalosFast"
if exist "%FAST%" (
  rmdir /s /q "%FAST%"
  echo Removed the copy of Talos from this PC. Talos now runs from the drive again.
) else (
  echo There is no speed-up copy on this PC.
)
pause
