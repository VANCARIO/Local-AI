@echo off
setlocal
chcp 65001 >nul
title BUILD - Local AI EXE
cd /d "%~dp0"

echo ============================================================
echo   BUILD: Local AI Assistant -^> EXE (onedir)
echo ============================================================
echo.

:: 1. Check venv
echo [1/6] Activating virtual environment...
if not exist "venv\Scripts\python.exe" (
    echo ERROR: Virtual environment not found. Create it first (see README.md).
    pause
    exit /b 1
)
call "venv\Scripts\activate.bat"
if %ERRORLEVEL% NEQ 0 (
    echo ERROR: Cannot activate venv.
    pause
    exit /b 1
)

:: 2. Install PyInstaller (if missing)
echo [2/6] Checking PyInstaller...
python -c "import PyInstaller" 2>nul
if %ERRORLEVEL% NEQ 0 (
    echo Installing PyInstaller...
    python -m pip install pyinstaller --quiet
    if %ERRORLEVEL% NEQ 0 (
        echo ERROR: PyInstaller install failed.
        pause
        exit /b 1
    )
    echo PyInstaller installed.
) else (
    echo PyInstaller already installed.
)

:: 3. Clean previous build
echo [3/6] Cleaning previous build...
if exist build rmdir /s /q build
if exist dist  rmdir /s /q dist
if exist "LocalAI.spec" del /q "LocalAI.spec"

:: 4. Run PyInstaller
echo [4/6] Building EXE (this may take 5-15 minutes)...
echo.
python -m PyInstaller ^
    --onedir ^
    --windowed ^
    --name "LocalAI" ^
    --icon=NONE ^
    --add-data "config.json;." ^
    --add-data "profiles.json;." ^
    --hidden-import customtkinter ^
    --hidden-import chromadb ^
    --hidden-import sentence_transformers ^
    --hidden-import pymupdf ^
    --hidden-import llama_cpp ^
    --hidden-import sklearn ^
    --hidden-import numpy ^
    --hidden-import PIL ^
    --hidden-import sqlite3 ^
    --collect-all chromadb ^
    --collect-all sentence_transformers ^
    --collect-all customtkinter ^
    app.py

if %ERRORLEVEL% NEQ 0 (
    echo.
    echo ============================================================
    echo   BUILD FAILED. Check the log above.
    echo ============================================================
    pause
    exit /b 1
)

:: 5. Runtime folders (placeholders for user data)
echo [5/6] Creating runtime folders...
if not exist "dist\LocalAI\Docs"       mkdir "dist\LocalAI\Docs"
if not exist "dist\LocalAI\Models AI"  mkdir "dist\LocalAI\Models AI"
if not exist "dist\LocalAI\LoRA"       mkdir "dist\LocalAI\LoRA"
if not exist "dist\LocalAI\backups"    mkdir "dist\LocalAI\backups"
if not exist "dist\LocalAI\workspace"  mkdir "dist\LocalAI\workspace"

:: 6. Copy editable config/template next to EXE (frozen BASE_DIR = exe folder)
echo [6/6] Copying config.json and profiles.json...
copy /y "config.json" "dist\LocalAI\config.json" >nul
copy /y "profiles.json" "dist\LocalAI\profiles.json" >nul

echo.
echo ============================================================
echo   BUILD SUCCESS!
echo   EXE folder: dist\LocalAI\
echo   Run: dist\LocalAI\LocalAI.exe
echo.
echo   NOTE: Before first run, copy your GGUF models into
echo         dist\LocalAI\Models AI\
echo         and LoRA adapters into dist\LocalAI\LoRA\
echo ============================================================
echo.
pause
endlocal
