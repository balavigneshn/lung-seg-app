@echo off
rem Starts the app from the source code. Run setup_windows.bat once first.
cd /d "%~dp0"
uv run main.py
if errorlevel 1 pause
