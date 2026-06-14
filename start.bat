@echo off
cd /d "%~dp0"

:: Check and install dependencies if missing
python -c "import PySide6, requests, flask, jwt" 2>nul
if errorlevel 1 (
    echo Installing dependencies...
    python -m pip install PySide6 requests flask PyJWT
    echo.
)

python -m src.main
pause
