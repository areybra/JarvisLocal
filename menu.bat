@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo Virtual environment .venv belum ada. Jalankan install.bat terlebih dahulu.
    pause
    exit /b 1
)
".venv\Scripts\python.exe" "scripts\jarvis_cli.py" %*
set EXITCODE=%ERRORLEVEL%
if not "%EXITCODE%"=="0" pause
exit /b %EXITCODE%
