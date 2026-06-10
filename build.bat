@echo off
REM ─────────────────────────────────────────────────────────────────
REM  DeniableVault — Build standalone EXE
REM  Resultado: dist\DeniableVault.exe
REM ─────────────────────────────────────────────────────────────────

set ROOT=%~dp0
set VENV=%ROOT%.venv

echo [1/3] Checking virtual environment...
if not exist "%VENV%" (
    echo Creating venv...
    python -m venv "%VENV%"
)
call "%VENV%\Scripts\activate.bat"

echo [2/3] Installing dependencies...
pip install -q -r "%ROOT%requirements.txt"
pip install -q pyinstaller

echo [3/3] Building EXE...
pyinstaller ^
    --onefile ^
    --windowed ^
    --name "DeniableVault" ^
    --icon "%ROOT%assets\icon.ico" ^
    --add-data "%VENV%\Lib\site-packages\customtkinter;customtkinter" ^
    --hidden-import customtkinter ^
    --hidden-import argon2 ^
    --hidden-import cryptography ^
    --hidden-import PIL ^
    "%ROOT%main.py"

echo.
if exist "%ROOT%dist\DeniableVault.exe" (
    echo OK  dist\DeniableVault.exe
) else (
    echo FAILED — check output above
)
pause
