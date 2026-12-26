@echo off
setlocal enabledelayedexpansion
chcp 65001 >nul
title BUILD - llama-cpp-python (CUDA)
cd /d "%~dp0"

if not exist "venv\Scripts\python.exe" (
    echo [ERROR] venv\Scripts\python.exe not found.
    echo Create the virtual environment first and install dependencies from README.md.
    pause
    exit /b 1
)

set "VCVARS="
set "VSINSTALL="
set "VSWHERE=%ProgramFiles(x86)%\Microsoft Visual Studio\Installer\vswhere.exe"
if exist "%VSWHERE%" (
    for /f "usebackq tokens=*" %%i in (`"%VSWHERE%" -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath`) do set "VSINSTALL=%%i"
)
if defined VSINSTALL if exist "!VSINSTALL!\VC\Auxiliary\Build\vcvars64.bat" set "VCVARS=!VSINSTALL!\VC\Auxiliary\Build\vcvars64.bat"
if not defined VCVARS if defined VCINSTALLDIR if exist "%VCINSTALLDIR%VC\Auxiliary\Build\vcvars64.bat" set "VCVARS=%VCINSTALLDIR%VC\Auxiliary\Build\vcvars64.bat"
if not defined VCVARS if exist "%ProgramFiles%\Microsoft Visual Studio\18\Community\VC\Auxiliary\Build\vcvars64.bat" set "VCVARS=%ProgramFiles%\Microsoft Visual Studio\18\Community\VC\Auxiliary\Build\vcvars64.bat"
if not defined VCVARS (
    echo [ERROR] Visual Studio C++ Build Tools ^(vcvars64.bat^) not found.
    echo Install Visual Studio Build Tools with "Desktop development with C++" and CUDA Toolkit.
    pause
    exit /b 1
)
echo Using VC environment: !VCVARS!
call "!VCVARS!" >nul
if errorlevel 1 (
    echo [ERROR] Failed to initialize Visual Studio environment.
    pause
    exit /b 1
)

if not defined CUDA_ARCH set "CUDA_ARCH=75"
set "PATH=%~dp0venv\Scripts;%PATH%"
set "CMAKE_GENERATOR=Ninja"
set "CMAKE_ARGS=-DGGML_CUDA=ON -DGGML_NATIVE=OFF -DGGML_AVX512=OFF -DGGML_AVX512_VBMI=OFF -DGGML_AVX512_VNNI=OFF -DGGML_AVX512_BF16=OFF -DGGML_AVX=ON -DGGML_AVX2=ON -DGGML_FMA=ON -DGGML_F16C=ON -DCMAKE_CUDA_ARCHITECTURES=!CUDA_ARCH! -DCMAKE_CUDA_FLAGS=-allow-unsupported-compiler"
echo Building llama-cpp-python 0.3.20 with CUDA ^(arch !CUDA_ARCH!^)...
"%~dp0venv\Scripts\python.exe" -m pip install llama-cpp-python==0.3.20 --no-binary llama-cpp-python --no-build-isolation --force-reinstall --no-cache-dir
if errorlevel 1 (
    echo [ERROR] llama-cpp-python build failed.
    pause
    exit /b 1
)
echo Done. Set CUDA_ARCH before running this script to target another GPU (for example 86 or 89).
endlocal
