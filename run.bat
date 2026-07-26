@echo off
REM Network Usage Widget launcher
REM Installs psutil if missing, then runs the widget.
setlocal
set "ROOT=%~dp0"

python -c "import psutil" 2>nul
if errorlevel 1 (
    echo [setup] psutil not found - installing...
    python -m pip install --quiet psutil || (
        echo [error] Failed to install psutil. Run: pip install -r requirements.txt
        pause
        exit /b 1
    )
)

start "" /B pythonw -m netwidget
endlocal
