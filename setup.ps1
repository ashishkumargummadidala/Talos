# Talos one-time setup. Run via "Setup (run once).bat". Needs internet. Everything is installed INSIDE this folder (the pendrive),
# nothing is installed on the PC. Takes a while (several GB: Python packages, the Ollama model, the speech model).
$ErrorActionPreference = "Stop"
$root = $PSScriptRoot
$py = Join-Path $root "python"
$data = Join-Path $root "data"
foreach ($d in "python","ollama","tmp","data\models","data\hf","data\ollama-models","data\fonts") { New-Item -ItemType Directory -Force -Path (Join-Path $root $d) | Out-Null }
$env:TEMP = Join-Path $root "tmp"; $env:TMP = $env:TEMP
$env:HF_HOME = Join-Path $data "hf"
$env:OLLAMA_MODELS = Join-Path $data "ollama-models"
$ProgressPreference = "SilentlyContinue"   # much faster downloads

function Get-File($url, $out) {
    Write-Host "  downloading $url"
    Invoke-WebRequest -Uri $url -OutFile $out -UseBasicParsing
}

Write-Host "[1/8] Python (portable)"
if (-not (Test-Path (Join-Path $py "python.exe"))) {
    $zip = Join-Path $env:TEMP "py.zip"
    Get-File "https://www.python.org/ftp/python/3.12.8/python-3.12.8-embed-amd64.zip" $zip
    Expand-Archive -Force $zip $py
    $pth = Get-ChildItem $py -Filter "python3*._pth" | Select-Object -First 1
    # let the embedded Python see site-packages (pip) and the app folder
    $lines = (Get-Content $pth.FullName) -replace "^#import site", "import site"
    Set-Content $pth.FullName ($lines + "..\app" + "Lib\site-packages")
}
Write-Host "[2/8] pip + packages"
if (-not (Test-Path (Join-Path $py "Lib\site-packages\pip"))) {
    $gp = Join-Path $env:TEMP "get-pip.py"
    Get-File "https://bootstrap.pypa.io/get-pip.py" $gp
    & (Join-Path $py "python.exe") $gp --no-warn-script-location
}
# A speed-up copy made earlier on this PC would now be out of date: remove it (run "Speed up on this PC" again afterwards).
Remove-Item -Recurse -Force (Join-Path $env:LOCALAPPDATA "TalosFast") -ErrorAction SilentlyContinue
# One package at a time, with retries (slow or flaky connections), so a single failure is named instead of aborting everything.
$pyexe = Join-Path $py "python.exe"
$pipArgs = @("--no-warn-script-location", "--retries", "10", "--timeout", "60")
$pkgs = Get-Content (Join-Path $root "app\requirements.txt") | Where-Object { $_.Trim() -and -not $_.StartsWith("#") }
$failed = @()
foreach ($p in $pkgs) {
    Write-Host "  installing $p"
    & $pyexe -m pip install @pipArgs $p
    if ($LASTEXITCODE -ne 0) { if ($p -like "rapidocr*") { Write-Host "  (optional - skipped; screen reading will use the slower picture model)" } else { $failed += $p } }
}
# OpenCV (cv2) normally arrives with mediapipe; add it only if it is missing.
$ErrorActionPreference = "Continue"   # a failed import prints to stderr, which must not abort the script
& $pyexe -c "import cv2" 2>$null
$cvOk = ($LASTEXITCODE -eq 0)
$ErrorActionPreference = "Stop"
if (-not $cvOk) {
    Write-Host "  installing opencv-python-headless"
    & $pyexe -m pip install @pipArgs opencv-python-headless
    if ($LASTEXITCODE -ne 0) { $failed += "opencv-python-headless" }
}
if ($failed.Count -gt 0) { throw ("These packages did not install: " + ($failed -join ", ") + ". Check your internet connection and run Setup again (it skips what is done). If it keeps failing, send the red error text above.") }

Write-Host "[3/8] Ollama (portable) - the local AI brain"
$ol = Join-Path $root "ollama"
if (-not (Test-Path (Join-Path $ol "ollama.exe"))) {
    $zip = Join-Path $env:TEMP "ollama.zip"
    Get-File "https://github.com/ollama/ollama/releases/latest/download/ollama-windows-amd64.zip" $zip
    Expand-Archive -Force $zip $ol
}
# Model sizes follow this PC's RAM (hw.py); the choice is saved in the settings so Talos uses what was downloaded.
$env:TALOS_HOME = $data
$rec = @((& $pyexe (Join-Path $root "app\hw.py") --apply 2>$null | Select-Object -Last 1) -split " ")
if ($LASTEXITCODE -ne 0 -or $rec.Count -lt 2) { $rec = @("small", "qwen2.5:3b") }
$wm, $om = $rec[0], $rec[1]
Write-Host "[4/8] AI model ($om) - chosen for this PC's memory"
$started = $false
if (-not (Get-Process ollama -ErrorAction SilentlyContinue)) {
    Start-Process (Join-Path $ol "ollama.exe") -ArgumentList "serve" -WindowStyle Hidden
    $started = $true
    Start-Sleep -Seconds 5
}
& (Join-Path $ol "ollama.exe") pull $om
if ($LASTEXITCODE -ne 0) { throw "Could not download the AI model. Check your internet and run Setup again." }
Write-Host "[5/8] Screen-reading model (optional, about 3 GB) - lets Talos read your screen when you ask"
$ans = Read-Host "Install it? Type Y or N, then Enter [Y]"
if ($ans -notmatch "^[nN]") {
    & (Join-Path $ol "ollama.exe") pull qwen2.5vl:3b
    if ($LASTEXITCODE -ne 0) { Write-Host "  The screen-reading model did not download. Talos works without it; run Setup again later to retry." }
}
if ($started) { Stop-Process -Name ollama -Force -ErrorAction SilentlyContinue }

Write-Host "[6/8] Speech recognition model (Whisper $wm)"
& (Join-Path $py "python.exe") -c "from faster_whisper import WhisperModel; WhisperModel('$wm', device='cpu', compute_type='int8'); print('ok')"

Write-Host "[7/8] Hand and face tracking models"
$base = "https://storage.googleapis.com/mediapipe-models"
Get-File "$base/hand_landmarker/hand_landmarker/float16/1/hand_landmarker.task" (Join-Path $data "models\hand_landmarker.task")
Get-File "$base/face_landmarker/face_landmarker/float16/1/face_landmarker.task" (Join-Path $data "models\face_landmarker.task")

Write-Host "[8/8] Fonts for the HUD (optional; Talos falls back to Windows fonts if this fails)"
foreach ($f in "Blinker:wght@600", "Ubuntu:wght@400", "Spline+Sans+Mono:wght@400") {
    try {
        $css = (Invoke-WebRequest -UseBasicParsing -UserAgent "Wget/1.21" -Uri "https://fonts.googleapis.com/css2?family=$f").Content
        $i = 0
        foreach ($m in [regex]::Matches($css, "url\((https://[^)]+\.ttf)\)")) {
            $i++
            Invoke-WebRequest -UseBasicParsing -Uri $m.Groups[1].Value -OutFile (Join-Path $data ("fonts\" + ($f -replace "[^A-Za-z]", "") + "$i.ttf"))
        }
    } catch { Write-Host "  skipped font $f" }
}

# The marker tells Talos it runs from its own drive, so it can stop when the drive is pulled out.
Set-Content (Join-Path $root "talos.drive") "Talos drive. Do not delete: Talos stops when this file disappears."
Write-Host "Checking the install (Doctor)..."
& (Join-Path $py "python.exe") -m pip freeze | Set-Content (Join-Path $data "installed-versions.txt")  # the exact versions that worked: pin requirements.txt to these
& (Join-Path $py "python.exe") (Join-Path $root "app\app.py") doctor
Set-Content (Join-Path $data "setup-done.txt") (Get-Date).ToString("s")
Write-Host ""
Write-Host "Setup finished. Double-click 'Start Talos.bat'."
