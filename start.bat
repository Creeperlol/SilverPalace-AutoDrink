@echo off
:: 以系統管理員身分啟動控制面板
net session >nul 2>&1
if %errorlevel% neq 0 (
    powershell -NoProfile -Command "Start-Process -FilePath '%~f0' -Verb RunAs"
    exit /b
)
cd /d "%~dp0"

:: 依序尋找 pythonw：環境變數 PYTHONW、PATH 中的 pythonw、py 啟動器
if defined PYTHONW (
    start "" "%PYTHONW%" autodrink_gui.py
    exit /b
)
where pythonw >nul 2>&1
if %errorlevel% equ 0 (
    start "" pythonw autodrink_gui.py
    exit /b
)
where pyw >nul 2>&1
if %errorlevel% equ 0 (
    start "" pyw -3 autodrink_gui.py
    exit /b
)
echo Python not found. Install Python 3.10+ or set the PYTHONW environment variable.
pause
