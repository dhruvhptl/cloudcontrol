@echo off
cd /d "%~dp0"
set "CLOUDCONTROL_PYTHON=python"
set "PYTHONUTF8=1"
if exist "%ProgramData%\anaconda3\python.exe" set "CLOUDCONTROL_PYTHON=%ProgramData%\anaconda3\python.exe"
"%CLOUDCONTROL_PYTHON%" -B server.py --port 8767 --qr auto --desktop-setup
pause
