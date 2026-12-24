@echo off
setlocal
chcp 65001 >nul
pushd "%~dp0" || exit /b 1
if /I "%~1"=="--check" goto check
"runtime\python.exe" -I -X utf8 "Owner\owner_qc.py"
if errorlevel 1 goto failed
call launcher.bat %*
set "EXIT_CODE=%ERRORLEVEL%"
popd
exit /b %EXIT_CODE%
:check
"runtime\python.exe" -I -X utf8 "Owner\owner_qc.py" --check
if errorlevel 1 goto failed
popd
exit /b 0
:failed
popd
pause
exit /b 1
