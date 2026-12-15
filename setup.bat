@echo off
setlocal
set "ROOT=%~dp0"
if "%ROOT:~-1%"=="\" set "ROOT=%ROOT:~0,-1%"

echo ============================================
echo   Better Snipping Tool - One-Click Setup
echo ============================================
echo.

where python >nul 2>&1
if errorlevel 1 (
    echo [ERROR] Python 3.10+ was not found in PATH.
    echo Please install Python from https://www.python.org/downloads/ and re-run setup.bat.
    pause
    exit /b 1
)

if not exist "%ROOT%\.venv\Scripts\python.exe" (
    echo [1/3] Creating virtual environment (.venv)...
    python -m venv "%ROOT%\.venv"
    if errorlevel 1 (
        echo [ERROR] Failed to create virtual environment.
        pause
        exit /b 1
    )
) else (
    echo [1/3] Virtual environment (.venv) already exists.
)

echo [2/3] Installing dependencies (PySide6, mss, Pillow)...
"%ROOT%\.venv\Scripts\python.exe" -m pip install -r "%ROOT%\requirements.txt"
if errorlevel 1 (
    echo [ERROR] Failed to install dependencies.
    pause
    exit /b 1
)

echo [3/3] Creating taskbar-ready shortcut with custom icon...
powershell -NoProfile -ExecutionPolicy Bypass -Command ^
  "$s = New-Object -ComObject WScript.Shell; " ^
  "$sc = $s.CreateShortcut('%ROOT%\Better Snipping Tool.lnk'); " ^
  "$sc.TargetPath = '%ROOT%\.venv\Scripts\pythonw.exe'; " ^
  "$sc.Arguments = '\"%ROOT%\launch.pyw\"'; " ^
  "$sc.WorkingDirectory = '%ROOT%'; " ^
  "$sc.IconLocation = '%ROOT%\assets\app_icon.ico,0'; " ^
  "$sc.Description = 'Better Snipping Tool'; " ^
  "$sc.Save()"

"%ROOT%\.venv\Scripts\python.exe" "%ROOT%\tools\set_shortcut_appid.py" "BetterSnippingTool.App.1" "%ROOT%\Better Snipping Tool.lnk"

echo.
echo ============================================
echo   Setup Complete!
echo ============================================
echo - Double-click "Better Snipping Tool" to launch (no console window).
echo - To pin to your taskbar: right-click "Better Snipping Tool"
echo   -^> Show more options -^> Pin to taskbar.
echo.
pause
