@echo off
setlocal
cd /d "%~dp0"
set "PSARGS=%*"
if /I "%~1"=="--kiosk" set "PSARGS=-Kiosk"
if /I "%~1"=="kiosk" set "PSARGS=-Kiosk"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\restart_jarvis.ps1" %PSARGS%
set EXITCODE=%ERRORLEVEL%
if not "%EXITCODE%"=="0" pause
exit /b %EXITCODE%
