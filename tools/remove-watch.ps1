Remove-ItemProperty "HKCU:\Software\Microsoft\Windows\CurrentVersion\Run" -Name "TalosWatch" -ErrorAction SilentlyContinue
Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -like "*TalosWatch*watch.ps1*" } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }
Remove-Item (Join-Path $env:APPDATA "TalosWatch") -Recurse -Force -ErrorAction SilentlyContinue
Write-Host "Removed. Talos no longer starts by itself on this PC; use Start Talos.bat."
