$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$PidFile = Join-Path $Root ".jarvis\server.pid"

if (-not (Test-Path -LiteralPath $PidFile)) {
    Write-Host "PID file tidak ditemukan; server mungkin tidak dijalankan lewat start.bat."
    exit 0
}

$serverPid = Get-Content -LiteralPath $PidFile -ErrorAction SilentlyContinue | Select-Object -First 1
if ($serverPid -match '^\d+$') {
    $process = Get-Process -Id ([int]$serverPid) -ErrorAction SilentlyContinue
    if ($process) {
        Stop-Process -Id $process.Id -Force
        Write-Host "Server J.A.R.V.I.S. dihentikan (PID $serverPid)."
    } else {
        Write-Host "Tidak ada server J.A.R.V.I.S. berjalan dari PID file."
    }
} else {
    Write-Host "Isi PID file tidak valid."
}
Remove-Item -LiteralPath $PidFile -Force -ErrorAction SilentlyContinue
