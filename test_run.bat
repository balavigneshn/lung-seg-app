@echo off
rem Runs the app from source on a test PC, to check changes before making the installer.
rem First run: installs uv (if needed), Python 3.12 and the packages into .venv-test (about 1.5 GB).
cd /d "%~dp0"
set PATH=%USERPROFILE%\.local\bin;%LOCALAPPDATA%\Microsoft\WinGet\Links;%PATH%
set PY=.venv-test\Scripts\python.exe

where uv >nul 2>nul
if errorlevel 1 (
    echo uv ^(a small Python installer, from astral.sh^) is needed and is not installed.
    choice /m "Install uv now for this user (no admin needed)"
    if errorlevel 2 goto :failed
    powershell -NoProfile -ExecutionPolicy Bypass -Command "irm https://astral.sh/uv/install.ps1 | iex" || goto :failed
)

if not exist %PY% (
    echo.
    echo === First run: installing Python 3.12 and the packages. This takes 5-15 minutes.
    uv venv .venv-test --python 3.12 || goto :failed
    uv pip install --python %PY% -r requirements-test.txt || goto :failed
    for %%f in (wheels\pyradiomics-*.whl) do uv pip install --python %PY% --no-deps "%%f" || goto :failed
)

:menu
echo.
echo   1  Start the app
echo   2  Speed test on one patient (then send speed_test_result.txt)
echo   3  Quit
choice /c 123 /n /m "Choose 1, 2 or 3: "
if errorlevel 3 exit /b 0
if errorlevel 2 (
    %PY% tools\speed_test.py
    goto :menu
)
echo Starting the app (this window can stay open; it shows errors if any)...
%PY% main.py
goto :menu

:failed
echo.
echo Something failed. Scroll up for the error, or send a photo of this window.
pause
exit /b 1
