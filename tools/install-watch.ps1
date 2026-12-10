# Per-PC, per-user auto-start: a tiny hidden script that launches Talos when THIS drive appears. Remembers this drive's serial number,
# so a different USB stick that merely copies the file names is never started.
$ErrorActionPreference = "Stop"
$root = (Split-Path $PSScriptRoot -Parent).TrimEnd("\")
$letter = Split-Path $root -Qualifier
$rel = $root.Substring($letter.Length)
if (-not (Test-Path (Join-Path $root "talos.drive"))) { throw "Run Setup first (talos.drive is missing)." }
$serial = (Get-CimInstance Win32_LogicalDisk -Filter "DeviceID='$letter'").VolumeSerialNumber
if (-not $serial) { throw "Could not read this drive's serial number." }
$dir = Join-Path $env:APPDATA "TalosWatch"
New-Item -ItemType Directory -Force $dir | Out-Null
Copy-Item (Join-Path $PSScriptRoot "watch.ps1") $dir -Force
$list = Join-Path $dir "drives.txt"
$line = "$serial|$rel"
$have = @(); if (Test-Path $list) { $have = @(Get-Content $list) }
if ($have -notcontains $line) { Set-Content $list ($have + $line) }
$cmd = "powershell.exe -NoProfile -WindowStyle Hidden -ExecutionPolicy Bypass -File `"$dir\watch.ps1`""
Set-ItemProperty "HKCU:\Software\Microsoft\Windows\CurrentVersion\Run" -Name "TalosWatch" -Value $cmd
Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like "*TalosWatch*watch.ps1*" } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }
Start-Process powershell.exe -ArgumentList "-NoProfile","-WindowStyle","Hidden","-ExecutionPolicy","Bypass","-File","`"$dir\watch.ps1`"" -WindowStyle Hidden
Write-Host "Done. Talos will now start by itself on this PC when this drive is plugged in (and stops when you pull it out)."
