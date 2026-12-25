@echo off
setlocal
title DialogLab - backup
if not exist "%~dp0local.ps1" (
  echo Extract the full ZIP to a new local folder before running backup.bat
  pause
  exit /b 1
)
"%SystemRoot%\System32\WindowsPowerShell\v1.0\powershell.exe" -NoLogo -NoProfile -File "%~dp0local.ps1" -Action backup
set "rc=%ERRORLEVEL%"
if not "%rc%"=="0" echo See START.txt and diagnose.bat. Keep your data and backups.
pause
exit /b %rc%
