@echo off
setlocal
title Nexusclass Study Tools
if not exist "%~dp0.venv\Scripts\python.exe" (
    echo Please follow the setup instructions in README.md first.
    pause
    exit /b 1
)
"%~dp0.venv\Scripts\python.exe" -I -B "%~dp0client.py"
if errorlevel 1 (
    pause
    exit /b 1
)
