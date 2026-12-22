@echo off
rem Build standalone Windows executable (no Python required for end users).
cd /d "%~dp0"
where uv >nul 2>&1
if errorlevel 1 (
    echo uv not found. Install uv first: https://docs.astral.sh/uv/
    pause
    exit /b 1
)
uv sync --frozen --group dev
if errorlevel 1 (
    echo Failed to sync dev dependencies with uv.
    pause
    exit /b 1
)
uv run --frozen --group dev pyinstaller --clean --noconfirm SilverPalace-AutoDrink.spec
if errorlevel 1 (
    echo PyInstaller build failed.
    pause
    exit /b 1
)
echo Build succeeded: dist\SilverPalace-AutoDrink.exe
exit /b 0
