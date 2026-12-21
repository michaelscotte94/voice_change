@echo off
setlocal
cd /d "%~dp0"
echo Installing US Voice for Calls...
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\install.ps1"
echo.
pause
