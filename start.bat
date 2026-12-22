@echo off
rem Launch the control panel as administrator (the game only accepts clicks from elevated processes).
net session >nul 2>&1
if errorlevel 1 goto elevate
goto run

:elevate
powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
exit /b

:run
cd /d "%~dp0"
if defined PYTHONW goto use_env
if exist "%~dp0.venv\Scripts\pythonw.exe" goto use_venv
where uv >nul 2>&1
if not errorlevel 1 goto use_uv
where pythonw >nul 2>&1
if not errorlevel 1 goto use_pythonw
where pyw >nul 2>&1
if not errorlevel 1 goto use_pyw
echo uv or Python 3.10+ not found. Install uv or set the PYTHONW environment variable.
pause
exit /b

:use_env
start "" "%PYTHONW%" "%~dp0autodrink_gui.py"
exit /b

:use_venv
start "" "%~dp0.venv\Scripts\pythonw.exe" "%~dp0autodrink_gui.py"
exit /b

:use_uv
uv sync --frozen
if errorlevel 1 (
    echo Failed to sync environment with uv.
    pause
    exit /b
)
if exist "%~dp0.venv\Scripts\pythonw.exe" goto use_venv
echo .venv\Scripts\pythonw.exe not found after uv sync.
pause
exit /b

:use_pythonw
start "" pythonw "%~dp0autodrink_gui.py"
exit /b

:use_pyw
start "" pyw -3 "%~dp0autodrink_gui.py"
exit /b
