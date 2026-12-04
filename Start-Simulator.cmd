@echo off
cd /d "%~dp0"
if not exist ".venv-windows\Scripts\python.exe" (
    echo The Windows simulator environment is missing.
    pause
    exit /b 1
)
".venv-windows\Scripts\python.exe" "sim\simulator.py" --effect "Spectrum bars" %*
if errorlevel 1 pause
