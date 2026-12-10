@echo off
title Talos - speed up on this PC
set "ROOT=%~dp0"
set "FAST=%LOCALAPPDATA%\TalosFast"
echo This copies Talos's programs and AI models from the drive to THIS PC (about 3-6 GB, one time, a few minutes).
echo Talos then starts and answers faster, because it no longer reads everything from the USB drive.
echo Your settings, voice name, notes and logs still stay on the drive. Talos still stops when the drive is removed.
echo To undo: run "Remove speed-up from this PC.bat". Run this again after you re-run Setup.
echo.
if not exist "%ROOT%data\setup-done.txt" (
  echo Please run "Setup (run once).bat" first.
  pause
  exit /b 1
)
set /p OK=Copy now? Type Y and press Enter: 
if /i not "%OK%"=="Y" exit /b 0
for %%D in (python ollama app) do (
  robocopy "%ROOT%%%D" "%FAST%\%%D" /MIR /NFL /NDL /NJH /NJS /NP /R:2 /W:2
  if errorlevel 8 goto :failed
)
robocopy "%ROOT%data\hf" "%FAST%\hf" /MIR /NFL /NDL /NJH /NJS /NP /R:2 /W:2
if errorlevel 8 goto :failed
robocopy "%ROOT%data\ollama-models" "%FAST%\ollama-models" /MIR /NFL /NDL /NJH /NJS /NP /R:2 /W:2
if errorlevel 8 goto :failed
echo.
echo Done. Start Talos as usual with "Start Talos.bat": it now uses the fast copy on this PC.
pause
exit /b 0
:failed
echo.
echo The copy failed (is there enough free space on this PC's disk?). Talos still works from the drive as before.
rmdir /s /q "%FAST%" 2>nul
pause
exit /b 1
