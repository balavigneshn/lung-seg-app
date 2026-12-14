@echo off
rem One-time setup of this PC. Double-click this file. See setup_windows.ps1 for the steps.
cd /d "%~dp0"
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0setup_windows.ps1"
