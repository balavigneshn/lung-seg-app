@echo off
rem Builds the app for doctors:
rem   dist\LungDensitySeg-Setup-<version>.exe  installer with desktop and Start-menu shortcuts
rem   (needs Inno Setup 6; without it you get dist\LungDensitySeg-windows.zip instead)
rem Needs, once on this PC: setup_windows.bat (uv, Git, C++ Build Tools, Inno Setup).
cd /d "%~dp0"

if not exist models\unet_r231-d5d2fc3d.pth (
    echo models\unet_r231-d5d2fc3d.pth is missing. Run: uv run python tools\fetch_models.py
    goto :failed
)

uv sync || goto :failed
uv run python tools\make_icon.py || goto :failed
uv run pyinstaller --noconfirm --clean segapp.spec || goto :failed
for /f %%v in ('uv run python -c "import segapp; print(segapp.__version__)"') do set VERSION=%%v

set ISCC=
for %%p in ("%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" "%ProgramFiles%\Inno Setup 6\ISCC.exe" "%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe") do if exist %%p set ISCC=%%p
if defined ISCC (
    %ISCC% /Q /DAppVersion=%VERSION% installer.iss || goto :failed
    echo.
    echo Done. Give people dist\LungDensitySeg-Setup-%VERSION%.exe
    echo It installs without admin rights and adds desktop and Start-menu shortcuts.
) else (
    powershell -NoProfile -Command "Compress-Archive -Force -Path dist\LungDensitySeg -DestinationPath dist\LungDensitySeg-windows.zip" || goto :failed
    echo.
    echo Done, but Inno Setup 6 is not installed, so there is no installer and no desktop shortcut.
    echo Made dist\LungDensitySeg-windows.zip instead. Run setup_windows.bat to install Inno Setup.
)
pause
exit /b 0

:failed
echo.
echo Build failed. Scroll up for the error.
pause
exit /b 1
