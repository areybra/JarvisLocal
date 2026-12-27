$ErrorActionPreference = "Stop"
$Root = Split-Path -Parent $PSScriptRoot
$VenvPython = Join-Path $Root ".venv\Scripts\python.exe"
$Cli = Join-Path $Root "scripts\jarvis_cli.py"

if ((Test-Path -LiteralPath $VenvPython) -and (Test-Path -LiteralPath $Cli)) {
    & $VenvPython $Cli server stop
    exit $LASTEXITCODE
}

# Cadangan bila virtual environment belum tersedia: cari proses server.py proyek.
$PidFile = Join-Path $Root ".jarvis\server.pid"
$pids = @()
$rootPattern = [regex]::Escape($Root)
try {
    $processes = Get-CimInstance Win32_Process -Filter "Name = 'python.exe' OR Name = 'pythonw.exe'" -ErrorAction Stop
    foreach ($proc in $processes) {
        $cmd = [string]$proc.CommandLine
        if ($cmd -match 'server\.py' -and ($cmd -match $rootPattern -or [string]$proc.ExecutablePath -match $rootPattern)) {
            $pids += [int]$proc.ProcessId
        }
    }
} catch {
}
if (Test-Path -LiteralPath $PidFile) {
    $filePid = Get-Content -LiteralPath $PidFile -ErrorAction SilentlyContinue | Select-Object -First 1
    if ($filePid -match '^\d+$') {
        $pids += [int]$filePid
    }
}
$pids = @($pids | Sort-Object -Unique)
if ($pids.Count -eq 0) {
    Write-Host "Server J.A.R.V.I.S. tidak sedang berjalan."
    Remove-Item -LiteralPath $PidFile -Force -ErrorAction SilentlyContinue
    exit 0
}
foreach ($procId in $pids) {
    if (Get-Process -Id $procId -ErrorAction SilentlyContinue) {
        Stop-Process -Id $procId -Force -ErrorAction SilentlyContinue
    }
}
Remove-Item -LiteralPath $PidFile -Force -ErrorAction SilentlyContinue
Write-Host "Server J.A.R.V.I.S. dihentikan (PID $($pids -join ', '))."
