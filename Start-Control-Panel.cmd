@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv-windows\Scripts\python.exe" (
    echo The Windows Python environment is missing.
    pause
    exit /b 1
)
echo Select your MIDI controller:
echo   1. MPK mini MK III
echo   2. MPK mini IV
choice /c 12 /n /m "Choose 1 or 2: "
set "LC_CONTROLLER=mk3"
if errorlevel 2 set "LC_CONTROLLER=mk4"
".venv-windows\Scripts\python.exe" "Control\panel\main.py" --controller %LC_CONTROLLER% --link teensy --dmx preview %*
if errorlevel 1 pause
