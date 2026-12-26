@echo off
setlocal
cd /d "%~dp0" || goto failed

set "VENV_PYTHON=.venv\Scripts\python.exe"
if exist "%VENV_PYTHON%" (
    "%VENV_PYTHON%" -c "import sys; sys.exit(sys.version_info < (3, 10))" >nul 2>&1
    if not errorlevel 1 goto packages
)

set "PYTHON=python"
set "PYTHON_ARGS="
%PYTHON% -c "import sys; sys.exit(sys.version_info < (3, 10))" >nul 2>&1 && goto create_venv
set "PYTHON=py"
set "PYTHON_ARGS=-3"
%PYTHON% %PYTHON_ARGS% -c "import sys; sys.exit(sys.version_info < (3, 10))" >nul 2>&1 && goto create_venv
set "PYTHON=%LOCALAPPDATA%\Programs\Python\Python313\python.exe"
set "PYTHON_ARGS="
if exist "%PYTHON%" goto create_venv

where winget.exe >nul 2>&1
if errorlevel 1 goto python_missing
echo Installing Python 3.13 for this Windows user...
winget install --id Python.Python.3.13 --exact --source winget --scope user --accept-package-agreements --accept-source-agreements --disable-interactivity
if not exist "%PYTHON%" goto python_missing

:create_venv
echo Creating the CloudControl Python environment...
"%PYTHON%" %PYTHON_ARGS% -m venv .venv || goto failed

:packages
echo Installing CloudControl dependencies...
"%VENV_PYTHON%" -m pip install -r requirements.txt || goto failed

if exist "%ProgramFiles(x86)%\Microsoft\Edge\Application\msedge.exe" goto ready
if exist "%ProgramFiles%\Microsoft\Edge\Application\msedge.exe" goto ready
if exist "%LOCALAPPDATA%\Microsoft\Edge\Application\msedge.exe" goto ready
echo Installing Microsoft Edge...
"%VENV_PYTHON%" -m playwright install msedge
if errorlevel 1 (
    echo Install Microsoft Edge from https://www.microsoft.com/edge/download and retry.
    goto failed
)

:ready
type nul > ".venv\cloudcontrol-ready" || goto failed
echo CloudControl setup is complete.
if /i not "%~1"=="--no-pause" (
    echo Double-click launch-cloudcontrol.cmd to start.
    pause
)
exit /b 0

:python_missing
echo Install Python 3.10 or newer from https://www.python.org/downloads/windows/ and select Add Python to PATH.
echo Then run setup-cloudcontrol.cmd again.

:failed
echo CloudControl setup failed. See the message above.
if /i not "%~1"=="--no-pause" pause
exit /b 1
