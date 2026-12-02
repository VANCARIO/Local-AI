@echo off
chcp 65001 >nul
title LOCAL AI - Exoskeleton
cd /d "%~dp0"
echo Activating virtual environment...
call venv\Scripts\activate.bat
echo Starting GUI...
set PYTHONIOENCODING=utf-8
python app.py

if %ERRORLEVEL% NEQ 0 (
    echo.
    echo ====================================================
    echo ERROR OCCURRED. Check the log above.
    echo ====================================================
    pause
)
