@echo off
chcp 65001 >nul
title BUILD - Local AI EXE
cd /d "%~dp0"

echo ============================================================
echo   BUILD: Local AI Assistant -> EXE (onedir)
echo ============================================================
echo.

:: 1. Activate venv
echo [1/5] Activating virtual environment...
call venv\Scripts\activate.bat
if %ERRORLEVEL% NEQ 0 (
    echo ERROR: Cannot activate venv.
    pause
    exit /b 1
)

:: 2. Install PyInstaller (if missing)
echo [2/5] Checking PyInstaller...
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
echo [3/5] Cleaning previous build...
if exist build rmdir /s /q build
if exist dist  rmdir /s /q dist
if exist "LocalAI.spec" del /q "LocalAI.spec"

:: 4. Run PyInstaller
echo [4/5] Building EXE (this may take 5-15 minutes)...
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

:: 5. Copy runtime folders (empty placeholders for user data)
echo [5/5] Copying runtime folders...
if not exist "dist\LocalAI\Docs"     mkdir "dist\LocalAI\Docs"
if not exist "dist\LocalAI\Models AI" mkdir "dist\LocalAI\Models AI"
if not exist "dist\LocalAI\LoRA"      mkdir "dist\LocalAI\LoRA"
if not exist "dist\LocalAI\backups"   mkdir "dist\LocalAI\backups"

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