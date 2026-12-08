@echo off
cd /d "%~dp0"

if not exist ".venv" (
    echo [Edelweiss] Creating virtual environment...
    python -m venv .venv
    .venv\Scripts\pip install --upgrade pip
    .venv\Scripts\pip install -e .
)

.venv\Scripts\edelweiss-dan.exe web %*
pause
