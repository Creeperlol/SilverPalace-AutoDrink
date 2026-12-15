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
where pythonw >nul 2>&1
if not errorlevel 1 goto use_pythonw
where pyw >nul 2>&1
if not errorlevel 1 goto use_pyw
echo Python not found. Install Python 3.10+ or set the PYTHONW environment variable.
pause
exit /b

:use_env
start "" "%PYTHONW%" "%~dp0autodrink_gui.py"
exit /b

:use_pythonw
start "" pythonw "%~dp0autodrink_gui.py"
exit /b

:use_pyw
start "" pyw -3 "%~dp0autodrink_gui.py"
exit /b
