@echo off
setlocal DisableDelayedExpansion
chcp 65001 >nul
pushd "%~dp0" || exit /b 1
"runtime\python.exe" -I -S -B -X utf8 "join_parts.py"
set "RC=%ERRORLEVEL%"
popd
if /I not "%~1"=="--check" pause
exit /b %RC%
