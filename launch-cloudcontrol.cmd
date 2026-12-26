@echo off
setlocal
cd /d "%~dp0" || exit /b 1
set "PYTHONUTF8=1"
if not exist ".venv\cloudcontrol-ready" goto setup
if not exist ".venv\Scripts\python.exe" goto setup
goto launch

:setup
call ".\setup-cloudcontrol.cmd" --no-pause
if errorlevel 1 (
    pause
    exit /b 1
)

:launch
".venv\Scripts\python.exe" -B server.py --port 8767 --qr auto --desktop-setup
set "SERVER_EXIT_CODE=%ERRORLEVEL%"
pause
exit /b %SERVER_EXIT_CODE%
