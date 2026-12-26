@echo off
setlocal
chcp 65001 >nul
title LOCAL AI - Exoskeleton
cd /d "%~dp0"

if not exist "venv\Scripts\python.exe" (
    echo ====================================================
    echo [ERROR] Virtual environment not found.
    echo Expected: venv\Scripts\python.exe
    echo Create it first and install the dependencies from README.md:
    echo     python -m venv venv
    echo ====================================================
    pause
    exit /b 1
)

echo Activating virtual environment...
call "venv\Scripts\activate.bat"
echo Starting GUI...
set "PYTHONIOENCODING=utf-8"
python app.py

if %ERRORLEVEL% NEQ 0 (
    echo.
    echo ====================================================
    echo ERROR OCCURRED. Check the log above.
    echo ====================================================
    pause
)
endlocal
