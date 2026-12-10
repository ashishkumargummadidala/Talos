@echo off
title Talos
set "ROOT=%~dp0"
if not exist "%ROOT%data\setup-done.txt" (
  echo Please run "Setup (run once).bat" first.
  pause
  exit /b 1
)
rem Marker that lets Talos notice when the drive is pulled out (Setup writes it; this covers drives set up by an older version).
if not exist "%ROOT%talos.drive" echo Talos drive. Do not delete: Talos stops when this file disappears.>"%ROOT%talos.drive"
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
  set "TALOS_OLLAMA_EXE=%RUN%ollama\ollama.exe"
  powershell -NoProfile -WindowStyle Hidden -Command "Start-Process -FilePath $env:TALOS_OLLAMA_EXE -ArgumentList 'serve' -WindowStyle Hidden"
)
if not exist "%RUN%python\pythonw.exe" (
  echo pythonw.exe is missing. Run "Setup (run once).bat" again, or use "Start Talos (show window, for problems).bat".
  pause
  exit /b 1
)
rem pythonw has no window and "start" detaches it, so closing this window does not stop Talos. Stop it from the tray icon (Quit) or with "Stop Talos.bat".
start "" "%RUN%python\pythonw.exe" "%RUN%app\app.py" run
echo Talos is starting in the background. A message appears near the clock when it is ready.
echo You can close this window: Talos keeps running. To stop it: tray icon ^> Quit, or double-click "Stop Talos.bat".
timeout /t 6 >nul
