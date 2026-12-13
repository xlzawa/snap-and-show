@echo off
chcp 65001 >nul
set PYTHONIOENCODING=utf-8
cd /d "%~dp0..\.."
if not exist ".venv\Scripts\python.exe" (
    echo [ERROR] .venv not found.
    pause
    exit /b 1
)
".venv\Scripts\python.exe" -u tests\camera_enum\server.py %*
if errorlevel 1 pause
