@echo off
setlocal
chcp 65001 >nul
pushd "%~dp0" || exit /b 1
"runtime\python.exe" -I -X utf8 "workstation.py" restore %*
set "QC_EXIT=%ERRORLEVEL%"
popd
pause
exit /b %QC_EXIT%
