@echo off
title Erase my Talos data
set "ROOT=%~dp0"
set "TALOS_HOME=%ROOT%data"
echo This permanently deletes YOUR data on this drive: settings, your name voice, notes, personas, logs, the activity history
echo and the permissions chosen on every PC. The programs and AI models stay, so nothing needs downloading again.
echo (To remove Talos completely, close it with "Stop Talos.bat" and delete this whole folder. Also run
echo "Remove speed-up from this PC.bat" and "Remove auto-start from this PC.bat" on any PC where you used them.)
echo.
set /p OK=Type ERASE and press Enter to continue: 
if /i not "%OK%"=="ERASE" (
  echo Nothing was deleted.
  pause
  exit /b 0
)
"%ROOT%python\python.exe" "%ROOT%app\app.py" erase
pause
