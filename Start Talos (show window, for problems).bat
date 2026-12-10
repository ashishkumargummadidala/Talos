@echo off
title Talos (debug window) - closing this window stops Talos
set "ROOT=%~dp0"
if not exist "%ROOT%data\setup-done.txt" (
  echo Please run "Setup (run once).bat" first.
  pause
  exit /b 1
)
rem Marker that lets Talos notice when the drive is pulled out (Setup writes it; this covers drives set up by an older version).
if not exist "%ROOT%talos.drive" echo Talos drive. Do not delete: Talos stops when this file disappears.>"%ROOT%talos.drive"
rem Same as Start Talos.bat, but Talos runs in THIS window and prints what it hears. Use it to see errors; closing the window stops Talos.
rem Everything Talos stores stays on this drive. Nothing is installed on this PC.
rem Optional speed-up: programs and AI models copied to this PC by "Speed up on this PC (optional).bat" load much faster than from a USB drive.
rem Settings, your voice name, notes and logs always stay on the drive. The app folder is refreshed from the drive on every start.
set "RUN=%ROOT%"
set "HF_HOME=%ROOT%data\hf"
set "OLLAMA_MODELS=%ROOT%data\ollama-models"
set "FAST=%LOCALAPPDATA%\TalosFast"
if exist "%FAST%\python\python.exe" if exist "%FAST%\ollama\ollama.exe" if exist "%FAST%\ollama-models" (
  robocopy "%ROOT%app" "%FAST%\app" /MIR /NFL /NDL /NJH /NJS /NP >nul
  set "RUN=%FAST%\"
  set "HF_HOME=%FAST%\hf"
  set "OLLAMA_MODELS=%FAST%\ollama-models"
)
set "TALOS_HOME=%ROOT%data"
set "TEMP=%ROOT%tmp"
set "TMP=%ROOT%tmp"
set "PYTHONDONTWRITEBYTECODE=1"
set "PYTHONUTF8=1"
set "TALOS_OLLAMA_OURS="
tasklist /fi "imagename eq ollama.exe" | find /i "ollama.exe" >nul
if errorlevel 1 (
  rem Only an Ollama that Talos started is stopped later (Talos itself stops it, even if the drive is pulled out).
  set "TALOS_OLLAMA_OURS=1"
  start "" /min "%RUN%ollama\ollama.exe" serve
)
"%RUN%python\python.exe" "%RUN%app\app.py" run --debug
if defined TALOS_OLLAMA_OURS taskkill /im ollama.exe /f >nul 2>&1
echo.
echo Talos stopped. You can now safely eject the drive.
timeout /t 5 >nul
