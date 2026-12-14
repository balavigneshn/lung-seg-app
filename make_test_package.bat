@echo off
rem Makes dist\SegApp-test.zip: everything a test PC needs to run the app from source
rem with test_run.bat (no C++ compiler, no Git). Patient data is never included.
cd /d "%~dp0"

if not exist models\unet_r231-d5d2fc3d.pth (
    echo models\unet_r231-d5d2fc3d.pth is missing. Run: uv run python tools\fetch_models.py
    goto :failed
)
if not exist wheels\pyradiomics-*.whl (
    echo Building the PyRadiomics wheel first ^(once^)...
    call tools\build_pyradiomics_wheel.bat || goto :failed
)

set STAGE=build\test-package\SegApp
if exist build\test-package rmdir /s /q build\test-package
mkdir "%STAGE%\tools" "%STAGE%\models" "%STAGE%\wheels" "%STAGE%\assets" || goto :failed
xcopy /e /i /q segapp "%STAGE%\segapp" >nul || goto :failed
copy /y main.py "%STAGE%\" >nul
copy /y requirements-test.txt "%STAGE%\" >nul
copy /y test_run.bat "%STAGE%\" >nul
copy /y models\gmm_covid19.json "%STAGE%\models\" >nul
copy /y models\unet_r231-d5d2fc3d.pth "%STAGE%\models\" >nul
copy /y assets\logo.svg "%STAGE%\assets\" >nul
copy /y assets\logo.ico "%STAGE%\assets\" >nul
copy /y tools\speed_test.py "%STAGE%\tools\" >nul
copy /y wheels\pyradiomics-*.whl "%STAGE%\wheels\" >nul
for /d /r "%STAGE%" %%d in (__pycache__) do @if exist "%%d" rmdir /s /q "%%d"

if not exist dist mkdir dist
powershell -NoProfile -Command "Compress-Archive -Force -Path 'build\test-package\SegApp' -DestinationPath 'dist\SegApp-test.zip'" || goto :failed
echo.
echo Done: dist\SegApp-test.zip
echo On the test PC: unzip it, open the SegApp folder and double-click test_run.bat.
pause
exit /b 0

:failed
echo.
echo Making the test package failed. Scroll up for the error.
pause
exit /b 1
