param(
    [switch]$Kiosk
)

$ErrorActionPreference = "Stop"
$PSNativeCommandUseErrorActionPreference = $false
$Root = Split-Path -Parent $PSScriptRoot
Set-Location -LiteralPath $Root

$VenvPython = Join-Path $Root ".venv\Scripts\python.exe"
if (-not (Test-Path -LiteralPath $VenvPython)) {
    Write-Host "Virtual environment .venv belum ada. Jalankan install.bat terlebih dahulu." -ForegroundColor Red
    exit 1
}

$port = 8000
try {
    $configOutput = & $VenvPython -c "import sys; sys.path.insert(0, '.'); from utils import load_config; print(int(load_config().get('port', 8000)))" 2>$null
    $lastLine = ($configOutput | Select-Object -Last 1)
    if ($lastLine -match '^\d+$') { $port = [int]$lastLine }
} catch {
    $port = 8000
}

$RuntimeDir = Join-Path $Root ".jarvis"
New-Item -ItemType Directory -Path $RuntimeDir -Force | Out-Null
$PidFile = Join-Path $RuntimeDir "server.pid"
$LogFile = Join-Path $RuntimeDir "server.log"
$ErrFile = Join-Path $RuntimeDir "server.err.log"

function Test-JarvisHealth {
    try {
        $response = Invoke-RestMethod -Uri "http://127.0.0.1:$port/api/health" -TimeoutSec 2
        return ($response.status -eq "ok")
    } catch {
        return $false
    }
}

if (Test-JarvisHealth) {
    Write-Host "Server J.A.R.V.I.S. sudah berjalan di http://127.0.0.1:$port"
} else {
    if (Test-Path -LiteralPath $PidFile) {
        $oldPid = Get-Content -LiteralPath $PidFile -ErrorAction SilentlyContinue | Select-Object -First 1
        if ($oldPid -match '^\d+$') {
            Get-Process -Id ([int]$oldPid) -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue
        }
        Remove-Item -LiteralPath $PidFile -Force -ErrorAction SilentlyContinue
    }

    Write-Host "Menjalankan server J.A.R.V.I.S. ..."
    $process = Start-Process -FilePath $VenvPython -ArgumentList "server.py" -WorkingDirectory $Root -WindowStyle Hidden -RedirectStandardOutput $LogFile -RedirectStandardError $ErrFile -PassThru
    Set-Content -LiteralPath $PidFile -Value $process.Id -Encoding ASCII

    $ready = $false
    for ($i = 0; $i -lt 90; $i++) {
        Start-Sleep -Seconds 1
        if (Test-JarvisHealth) {
            $ready = $true
            break
        }
        if ($process.HasExited) { break }
    }

    if (-not $ready) {
        Write-Host "Server J.A.R.V.I.S. gagal siap. Cuplikan log terakhir:" -ForegroundColor Red
        if (Test-Path -LiteralPath $ErrFile) {
            Get-Content -LiteralPath $ErrFile -Tail 20 | ForEach-Object { Write-Host $_ }
        }
        if (Test-Path -LiteralPath $LogFile) {
            Get-Content -LiteralPath $LogFile -Tail 20 | ForEach-Object { Write-Host $_ }
        }
        exit 1
    }
    Write-Host "Server J.A.R.V.I.S. siap di http://127.0.0.1:$port"
}

$url = "http://localhost:$port"
if ($Kiosk) {
    $browsers = @()
    if ($env:ProgramFiles) {
        $browsers += (Join-Path $env:ProgramFiles "Microsoft\Edge\Application\msedge.exe")
        $browsers += (Join-Path $env:ProgramFiles "Google\Chrome\Application\chrome.exe")
    }
    $pf86 = [Environment]::GetEnvironmentVariable("ProgramFiles(x86)")
    if ($pf86) {
        $browsers += (Join-Path $pf86 "Microsoft\Edge\Application\msedge.exe")
        $browsers += (Join-Path $pf86 "Google\Chrome\Application\chrome.exe")
    }
    $browser = $null
    foreach ($candidate in $browsers) {
        if (Test-Path -LiteralPath $candidate) {
            $browser = $candidate
            break
        }
    }
    if ($browser) {
        $profileDir = Join-Path $RuntimeDir "kiosk-profile"
        $kioskArgs = @(
            "--kiosk",
            "--autoplay-policy=no-user-gesture-required",
            "--use-fake-ui-for-media-stream",
            "--user-data-dir=$profileDir",
            $url
        )
        Start-Process -FilePath $browser -ArgumentList $kioskArgs
    } else {
        Write-Host "Edge/Chrome tidak ditemukan; membuka browser default." -ForegroundColor Yellow
        Start-Process $url
    }
} else {
    Start-Process $url
}
Write-Host "J.A.R.V.I.S. siap di $url" -ForegroundColor Green
