param(
    [switch]$NoShortcuts,
    [switch]$ShortcutsOnly,
    [switch]$AutoStart,
    [switch]$SkipOllamaInstall
)

$ErrorActionPreference = "Stop"
$PSNativeCommandUseErrorActionPreference = $false
$Root = $PSScriptRoot
Set-Location -LiteralPath $Root

function Write-Step([string]$Message) {
    Write-Host ""
    Write-Host "==> $Message" -ForegroundColor Cyan
}

function Write-Ok([string]$Message) {
    Write-Host "    [OK] $Message" -ForegroundColor Green
}

function Write-Warn([string]$Message) {
    Write-Host "    [!] $Message" -ForegroundColor Yellow
}

function Write-Fail([string]$Message) {
    Write-Host "    [X] $Message" -ForegroundColor Red
}

function Stop-WithError([string]$Message) {
    Write-Fail $Message
    exit 1
}

function Test-PythonCandidate {
    param(
        [string]$Exe,
        [string[]]$Arguments = @()
    )
    try {
        if ($Exe -match '[\\/]') {
            if (-not (Test-Path -LiteralPath $Exe)) { return $false }
        } else {
            if (-not (Get-Command $Exe -ErrorAction SilentlyContinue)) { return $false }
        }
        $code = "import sys; sys.exit(0 if sys.version_info >= (3, 11) and sys.maxsize > 2**32 else 1)"
        $null = & $Exe @Arguments -c $code 2>$null
        return ($LASTEXITCODE -eq 0)
    } catch {
        return $false
    }
}

function Find-Python {
    $known = @()
    if ($env:LOCALAPPDATA) {
        $known += (Join-Path $env:LOCALAPPDATA "Programs\Python\Python313\python.exe")
        $known += (Join-Path $env:LOCALAPPDATA "Programs\Python\Python312\python.exe")
        $known += (Join-Path $env:LOCALAPPDATA "Programs\Python\Python311\python.exe")
    }
    if ($env:ProgramFiles) {
        $known += (Join-Path $env:ProgramFiles "Python313\python.exe")
        $known += (Join-Path $env:ProgramFiles "Python312\python.exe")
        $known += (Join-Path $env:ProgramFiles "Python311\python.exe")
    }
    foreach ($path in $known) {
        if (Test-PythonCandidate -Exe $path) {
            return @{ Exe = $path; Args = @() }
        }
    }
    $commands = @(
        @{ Exe = "py"; Args = @("-3.12") },
        @{ Exe = "py"; Args = @("-3.11") },
        @{ Exe = "py"; Args = @("-3") },
        @{ Exe = "python"; Args = @() }
    )
    foreach ($candidate in $commands) {
        if (Test-PythonCandidate -Exe $candidate.Exe -Arguments $candidate.Args) {
            return $candidate
        }
    }
    return $null
}

function Find-Ollama {
    $cmd = Get-Command ollama -ErrorAction SilentlyContinue
    if ($cmd) {
        if ($cmd.Path) { return $cmd.Path }
        if ($cmd.Source) { return $cmd.Source }
    }
    $paths = @()
    if ($env:LOCALAPPDATA) {
        $paths += (Join-Path $env:LOCALAPPDATA "Programs\Ollama\ollama.exe")
        $paths += (Join-Path $env:LOCALAPPDATA "Ollama\ollama.exe")
    }
    if ($env:ProgramFiles) {
        $paths += (Join-Path $env:ProgramFiles "Ollama\ollama.exe")
    }
    foreach ($path in $paths) {
        if (Test-Path -LiteralPath $path) { return $path }
    }
    return $null
}

function Test-OllamaApi {
    try {
        $response = Invoke-WebRequest -Uri "http://127.0.0.1:11434/api/tags" -UseBasicParsing -TimeoutSec 2
        return ($response.StatusCode -eq 200)
    } catch {
        return $false
    }
}

function New-JarvisShortcut {
    param(
        [string]$Folder,
        [string]$FileName,
        [string]$ScriptName = "run_jarvis.ps1",
        [string]$ScriptArgs = ""
    )
    if (-not (Test-Path -LiteralPath $Folder)) {
        New-Item -ItemType Directory -Path $Folder -Force | Out-Null
    }
    $shell = New-Object -ComObject WScript.Shell
    $shortcut = $shell.CreateShortcut((Join-Path $Folder $FileName))
    $powershell = Join-Path $env:SystemRoot "System32\WindowsPowerShell\v1.0\powershell.exe"
    $shortcut.TargetPath = $powershell
    $shortcut.Arguments = "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$Root\scripts\$ScriptName`" $ScriptArgs"
    $shortcut.WorkingDirectory = $Root
    $shortcut.IconLocation = (Join-Path $env:SystemRoot "System32\imageres.dll,109")
    $shortcut.Description = "J.A.R.V.I.S. - Asisten suara lokal SMK Nurul Jadid"
    $shortcut.Save()
}

function New-JarvisMenuShortcut {
    param(
        [string]$Folder,
        [string]$FileName
    )
    if (-not (Test-Path -LiteralPath $Folder)) {
        New-Item -ItemType Directory -Path $Folder -Force | Out-Null
    }
    $shell = New-Object -ComObject WScript.Shell
    $shortcut = $shell.CreateShortcut((Join-Path $Folder $FileName))
    $cmd = $env:ComSpec
    if (-not $cmd) { $cmd = Join-Path $env:SystemRoot "System32\cmd.exe" }
    $shortcut.TargetPath = $cmd
    $shortcut.Arguments = "/k `"$Root\menu.bat`""
    $shortcut.WorkingDirectory = $Root
    $shortcut.IconLocation = (Join-Path $env:SystemRoot "System32\imageres.dll,109")
    $shortcut.Description = "Menu CLI J.A.R.V.I.S. (server, crawler, dashboard)"
    $shortcut.Save()
}

function Install-JarvisShortcuts {
    Write-Step "Membuat shortcut aplikasi ..."
    $desktop = [Environment]::GetFolderPath("Desktop")
    if (-not $desktop) { $desktop = Join-Path $env:USERPROFILE "Desktop" }
    $programs = [Environment]::GetFolderPath("Programs")
    $startMenuFolder = $null
    if ($programs) {
        $startMenuFolder = Join-Path $programs "J.A.R.V.I.S."
    }

    try {
        New-JarvisShortcut -Folder $desktop -FileName "JARVIS.lnk"
        New-JarvisShortcut -Folder $desktop -FileName "JARVIS Kiosk.lnk" -ScriptArgs "-Kiosk"
        New-JarvisShortcut -Folder $desktop -FileName "JARVIS Restart.lnk" -ScriptName "restart_jarvis.ps1"
        New-JarvisShortcut -Folder $desktop -FileName "JARVIS Stop.lnk" -ScriptName "stop_jarvis.ps1"
        New-JarvisMenuShortcut -Folder $desktop -FileName "JARVIS Menu.lnk"
        Write-Ok "Shortcut Desktop dibuat: JARVIS, JARVIS Kiosk, JARVIS Restart, JARVIS Stop, dan JARVIS Menu"
    } catch {
        Write-Warn "Gagal membuat shortcut Desktop: $($_.Exception.Message)"
    }
    if ($startMenuFolder) {
        try {
            New-JarvisShortcut -Folder $startMenuFolder -FileName "JARVIS.lnk"
            New-JarvisShortcut -Folder $startMenuFolder -FileName "JARVIS Kiosk.lnk" -ScriptArgs "-Kiosk"
            New-JarvisShortcut -Folder $startMenuFolder -FileName "JARVIS Restart.lnk" -ScriptName "restart_jarvis.ps1"
            New-JarvisShortcut -Folder $startMenuFolder -FileName "JARVIS Stop.lnk" -ScriptName "stop_jarvis.ps1"
            New-JarvisMenuShortcut -Folder $startMenuFolder -FileName "JARVIS Menu.lnk"
            Write-Ok "Shortcut Start Menu dibuat di: $startMenuFolder"
        } catch {
            Write-Warn "Gagal membuat shortcut Start Menu: $($_.Exception.Message)"
        }
    }
    if ($AutoStart) {
        $startup = [Environment]::GetFolderPath("Startup")
        if (-not $startup) {
            $startup = Join-Path $env:APPDATA "Microsoft\Windows\Start Menu\Programs\Startup"
        }
        try {
            New-JarvisShortcut -Folder $startup -FileName "JARVIS Kiosk.lnk" -ScriptArgs "-Kiosk"
            Write-Ok "Autostart login aktif (mode kiosk)."
        } catch {
            Write-Warn "Gagal membuat shortcut autostart: $($_.Exception.Message)"
        }
    }
}

if ($ShortcutsOnly) {
    Install-JarvisShortcuts
    exit 0
}

Write-Host "============================================================" -ForegroundColor Cyan
Write-Host "   Instalasi Otomatis J.A.R.V.I.S. (Windows 10/11 64-bit)" -ForegroundColor Cyan
Write-Host "============================================================" -ForegroundColor Cyan

# 1. Python 3.11+ (64-bit)
Write-Step "Memeriksa Python 3.11+ (64-bit) ..."
$python = Find-Python
if (-not $python) {
    if (Get-Command winget -ErrorAction SilentlyContinue) {
        Write-Step "Python belum ada; memasang Python 3.12 lewat winget ..."
        try {
            & winget install --id Python.Python.3.12 -e --source winget --accept-package-agreements --accept-source-agreements
        } catch {
            Write-Warn "winget gagal: $($_.Exception.Message)"
        }
        $python = Find-Python
    }
}
if (-not $python) {
    Stop-WithError "Python 3.11+ (64-bit) tidak ditemukan. Pasang dari https://www.python.org/downloads/windows/ (centang 'Add python.exe to PATH'), lalu jalankan ulang install.bat."
}
$PythonExe = $python.Exe
$PythonArgs = $python.Args
Write-Ok "Python ditemukan: $PythonExe"

# 2. Virtualenv dan dependensi
$VenvDir = Join-Path $Root ".venv"
$VenvPython = Join-Path $VenvDir "Scripts\python.exe"
Write-Step "Menyiapkan virtual environment .venv ..."
if (Test-Path -LiteralPath $VenvPython) {
    if (-not (Test-PythonCandidate -Exe $VenvPython)) {
        Write-Warn "Virtual environment lama tidak kompatibel; membuat ulang .venv ..."
        Remove-Item -LiteralPath $VenvDir -Recurse -Force
    }
}
if (-not (Test-Path -LiteralPath $VenvPython)) {
    & $PythonExe @PythonArgs -m venv $VenvDir
    if ($LASTEXITCODE -ne 0 -or -not (Test-Path -LiteralPath $VenvPython)) {
        Stop-WithError "Gagal membuat virtual environment .venv."
    }
}
Write-Ok "Virtual environment siap: $VenvPython"

Write-Step "Memasang dependensi Python dari requirements.txt ..."
& $VenvPython -m pip install --upgrade pip
if ($LASTEXITCODE -ne 0) {
    Write-Warn "Pembaruan pip dilewati; melanjutkan dengan pip yang tersedia."
}
& $VenvPython -m pip install -r (Join-Path $Root "requirements.txt")
if ($LASTEXITCODE -ne 0) {
    Stop-WithError "Gagal memasang dependensi Python. Periksa koneksi internet lalu ulangi install.bat."
}
Write-Ok "Dependensi Python terpasang."

# 3. Ollama
Write-Step "Memeriksa Ollama ..."
$OllamaExe = Find-Ollama
if (-not $OllamaExe) {
    if ($SkipOllamaInstall) {
        Write-Warn "Ollama belum terpasang dan pemasangan dilewati (-SkipOllamaInstall)."
    } else {
        if (Get-Command winget -ErrorAction SilentlyContinue) {
            Write-Step "Ollama belum ada; memasang Ollama lewat winget ..."
            try {
                & winget install --id Ollama.Ollama -e --source winget --accept-package-agreements --accept-source-agreements
            } catch {
                Write-Warn "winget gagal: $($_.Exception.Message)"
            }
            $OllamaExe = Find-Ollama
        }
        if (-not $OllamaExe) {
            Write-Step "Mengunduh installer resmi Ollama ..."
            $installer = Join-Path $env:TEMP "OllamaSetup.exe"
            try {
                Invoke-WebRequest -Uri "https://ollama.com/download/OllamaSetup.exe" -OutFile $installer -UseBasicParsing
                Write-Host "    Installer Ollama akan dibuka; selesaikan pemasangan lalu kembali ke jendela ini." -ForegroundColor Yellow
                Start-Process -FilePath $installer -Wait
            } catch {
                Write-Warn "Installer Ollama gagal dijalankan: $($_.Exception.Message)"
            }
            $OllamaExe = Find-Ollama
        }
    }
}

$OllamaMissing = $false
if ($OllamaExe) {
    Write-Ok "Ollama ditemukan: $OllamaExe"
    $ollamaDir = Split-Path -Parent $OllamaExe
    $env:Path = "$ollamaDir;$env:Path"

    if (-not (Test-OllamaApi)) {
        Write-Step "Menjalankan layanan Ollama ..."
        $ollamaApp = Join-Path $ollamaDir "ollama app.exe"
        if (Test-Path -LiteralPath $ollamaApp) {
            Start-Process -FilePath $ollamaApp -WindowStyle Hidden
        } else {
            Start-Process -FilePath $OllamaExe -ArgumentList "serve" -WindowStyle Hidden
        }
        for ($i = 0; $i -lt 30; $i++) {
            Start-Sleep -Seconds 1
            if (Test-OllamaApi) { break }
        }
    }
    if (Test-OllamaApi) {
        Write-Ok "Layanan Ollama aktif di http://127.0.0.1:11434"
    } else {
        Write-Warn "Ollama belum merespons. Jalankan aplikasi Ollama lalu ulangi instalasi bila model belum terunduh."
    }
} else {
    $OllamaMissing = $true
    Write-Warn "Ollama belum terpasang. Pasang manual dari https://ollama.com/download/windows lalu jalankan install.bat lagi."
}

# 4. Model AI
Write-Step "Mengunduh model STT, TTS, dan LLM ..."
$setupModels = Join-Path $Root "scripts\setup_models.py"
$modelsOk = $false
if ($OllamaMissing) {
    & $VenvPython $setupModels --skip-ollama
    $modelsOk = ($LASTEXITCODE -eq 0)
    $allReady = $false
} else {
    & $VenvPython $setupModels
    $modelsOk = ($LASTEXITCODE -eq 0)
    $allReady = $modelsOk
}
if ($modelsOk) {
    Write-Ok "Model STT dan TTS siap."
} else {
    Write-Warn "Sebagian model belum siap; periksa pesan di atas."
}

# 5. Shortcut Desktop / Start Menu
if (-not $NoShortcuts) {
    Install-JarvisShortcuts
}

Write-Host ""
if ($allReady) {
    Write-Host "Instalasi selesai. Semua model siap untuk operasi offline." -ForegroundColor Green
} else {
    Write-Host "Instalasi selesai, tetapi model AI atau Ollama belum lengkap. Periksa pesan di atas." -ForegroundColor Yellow
}
Write-Host ""
Write-Host "Cara menjalankan:" -ForegroundColor Cyan
Write-Host "  - Klik ikon Desktop 'JARVIS' atau jalankan: start.bat"
Write-Host "  - Mode layar penuh: start.bat --kiosk"
Write-Host "  - Restart server: restart.bat"
Write-Host "  - Hentikan server: stop.bat"
Write-Host "  - Menu kontrol (server, crawler, dashboard): menu.bat"
Write-Host "  - Cek kesehatan: Invoke-RestMethod http://127.0.0.1:8000/api/health"
Write-Host "  - Log server: $Root\.jarvis\server.err.log"
Write-Host ""
Write-Host "Setelah semua model terunduh, cabut internet dan booth siap beroperasi offline."

if (-not $allReady) {
    exit 1
}
