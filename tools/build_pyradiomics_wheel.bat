@echo off
rem Builds PyRadiomics 3.1.0 once into wheels\, so test PCs need no C++ compiler.
rem Run on the PC where setup_windows.bat already installed the C++ Build Tools and Git.
cd /d "%~dp0.."
if exist build\pyradiomics-src rmdir /s /q build\pyradiomics-src
rem A full clone (not shallow) so the package reports its real version, 3.1.0.
git clone --quiet --branch v3.1.0 https://github.com/AIM-Harvard/pyradiomics build\pyradiomics-src || goto :failed
uv build --wheel --python 3.12 --out-dir wheels build\pyradiomics-src || goto :failed
rmdir /s /q build\pyradiomics-src
echo.
echo Done:
dir /b wheels\pyradiomics-*.whl
exit /b 0

:failed
echo.
echo Building the PyRadiomics wheel failed. Scroll up for the error.
exit /b 1
