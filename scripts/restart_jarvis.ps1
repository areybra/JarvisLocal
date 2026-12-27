param(
    [switch]$Kiosk
)

$ErrorActionPreference = "Stop"
$PSNativeCommandUseErrorActionPreference = $false
$Root = Split-Path -Parent $PSScriptRoot
$VenvPython = Join-Path $Root ".venv\Scripts\python.exe"
$Cli = Join-Path $Root "scripts\jarvis_cli.py"

if ((Test-Path -LiteralPath $VenvPython) -and (Test-Path -LiteralPath $Cli)) {
    $cliArgs = @("server", "restart")
    if ($Kiosk) { $cliArgs += "--kiosk" }
    & $VenvPython $Cli @cliArgs
    exit $LASTEXITCODE
}

& powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot "stop_jarvis.ps1")
$runArgs = @()
if ($Kiosk) { $runArgs += "-Kiosk" }
& powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $PSScriptRoot "run_jarvis.ps1") @runArgs
exit $LASTEXITCODE
