#!/usr/bin/env bash
# DeniableVault — Linux build
# Produces: dist/DeniableVault (ELF binary)
set -e

ROOT="$(cd "$(dirname "$0")" && pwd)"
VENV="$ROOT/.venv"

echo "[1/3] Setting up virtual environment..."
if [ ! -d "$VENV" ]; then
    python3 -m venv "$VENV"
fi
source "$VENV/bin/activate"

echo "[2/3] Installing dependencies..."
pip install -q -r "$ROOT/requirements.txt"
pip install -q pyinstaller

echo "[3/3] Building binary..."
pyinstaller \
    --onefile \
    --windowed \
    --name "DeniableVault" \
    --add-data "$VENV/lib/python*/site-packages/customtkinter:customtkinter" \
    --hidden-import customtkinter \
    --hidden-import argon2 \
    --hidden-import cryptography \
    --hidden-import PIL \
    "$ROOT/main.py"

echo ""
if [ -f "$ROOT/dist/DeniableVault" ]; then
    echo "OK  dist/DeniableVault"
else
    echo "FAILED — check output above"
    exit 1
fi
