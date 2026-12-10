# Launches Talos once each time a registered Talos drive appears. Runs hidden, checks every 3 seconds, uses almost no CPU.
$dir = $PSScriptRoot
$list = Join-Path $dir "drives.txt"
$seen = @{}
while ($true) {
    $now = @{}
    if (Test-Path $list) {
        $want = @(Get-Content $list | Where-Object { $_ -match "\|" })
        foreach ($d in Get-CimInstance Win32_LogicalDisk) {
            foreach ($w in $want) {
                $serial, $rel = $w.Split("|", 2)
                if ($d.VolumeSerialNumber -ne $serial) { continue }
                $root = $d.DeviceID + $rel
                if (-not (Test-Path (Join-Path $root "talos.drive"))) { continue }
                $now[$w] = $true
                if (-not $seen.ContainsKey($w)) {   # it just appeared (or this script just started with it plugged in)
                    $bat = Join-Path $root "Start Talos.bat"
                    if (Test-Path $bat) { Start-Process -FilePath $bat -WorkingDirectory $root -WindowStyle Hidden }
                }
            }
        }
    }
    $seen = $now
    Start-Sleep -Seconds 3
}
