@echo off
setlocal
chcp 65001 >nul
pushd "%~dp0" || exit /b 1
"runtime\python.exe" -I -X utf8 "Full\import_qc.py" %*
set "RC=%ERRORLEVEL%"
popd
if not "%RC%"=="0" pause
exit /b %RC%
