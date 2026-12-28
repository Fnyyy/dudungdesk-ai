@echo off
rem DudungDesk host agent launcher. Extra arguments go to the script, e.g.: start_dudung.bat -Tunnel tailscale
setlocal
cd /d "%~dp0"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0start_dudung.ps1" %*
set RC=%ERRORLEVEL%
if not "%RC%"=="0" (
  echo.
  echo Agent berhenti dengan kode %RC%.
  pause
)
exit /b %RC%
