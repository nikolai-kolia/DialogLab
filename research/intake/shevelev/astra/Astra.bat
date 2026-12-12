@echo off
setlocal
chcp 65001 >nul
pushd "%~dp0" || exit /b 1
"runtime\python.exe" -I -X utf8 "Astra\open_qc.py" %*
set "QC_EXIT=%ERRORLEVEL%"
popd
if not "%QC_EXIT%"=="0" pause
exit /b %QC_EXIT%
