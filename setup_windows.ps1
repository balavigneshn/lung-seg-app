# One-time setup of this PC for running and building the app.
# Start it with setup_windows.bat (double-click). It is safe to run again:
# anything already installed is skipped.
#
# What it does:
#   1. Installs uv, Git, Microsoft C++ Build Tools and Inno Setup with winget (if missing).
#   2. Downloads the lungmask weights into models\.
#   3. Installs Python 3.12 and all packages into .venv (compiles PyRadiomics once).
#   4. Checks that the GMM gives identical labels to the original model.
#   5. Optionally puts a "Lung Density Seg" shortcut on the desktop.

$ErrorActionPreference = "Stop"
Set-Location -Path $PSScriptRoot
$log = Join-Path $PSScriptRoot "setup.log"
Start-Transcript -Path $log -Append | Out-Null

function Step($text) { Write-Host ""; Write-Host "=== $text" -ForegroundColor Cyan }
function Ok($text)   { Write-Host "    OK: $text" -ForegroundColor Green }
function Fail($text) {
    Write-Host ""; Write-Host "SETUP STOPPED: $text" -ForegroundColor Red
    Write-Host "The full log is in $log"
    Stop-Transcript | Out-Null
    Read-Host "Press Enter to close"
    exit 1
}

function Refresh-Path {
    # Pick up programs that winget just installed, without opening a new window.
    $machine = [Environment]::GetEnvironmentVariable("Path", "Machine")
    $user = [Environment]::GetEnvironmentVariable("Path", "User")
    $env:Path = "$machine;$user;$env:LOCALAPPDATA\Microsoft\WinGet\Links;$env:USERPROFILE\.local\bin"
}

function Has-Command($name) { [bool](Get-Command $name -ErrorAction SilentlyContinue) }

function Has-InnoSetup {
    foreach ($p in @("${env:ProgramFiles(x86)}\Inno Setup 6\ISCC.exe", "$env:ProgramFiles\Inno Setup 6\ISCC.exe",
                     "$env:LOCALAPPDATA\Programs\Inno Setup 6\ISCC.exe")) {
        if (Test-Path $p) { return $true }
    }
    return $false
}

function Has-BuildTools {
    $vswhere = Join-Path ${env:ProgramFiles(x86)} "Microsoft Visual Studio\Installer\vswhere.exe"
    if (-not (Test-Path $vswhere)) { return $false }
    $found = & $vswhere -products * -latest -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath
    return [bool]$found
}

# --------------------------------------------------------------------------
Step "Checking what is needed"
Refresh-Path
$needUv = -not (Has-Command "uv")
$needGit = -not (Has-Command "git")
$needBuildTools = -not (Has-BuildTools)
$needInno = -not (Has-InnoSetup)
$needWeights = -not (Test-Path "models\unet_r231-d5d2fc3d.pth")

Write-Host "    uv (Python package manager, about 20 MB):           $(if ($needUv) {'will install'} else {'already installed'})"
Write-Host "    Git (about 60 MB):                                  $(if ($needGit) {'will install'} else {'already installed'})"
Write-Host "    Microsoft C++ Build Tools (several GB, needs admin): $(if ($needBuildTools) {'will install'} else {'already installed'})"
Write-Host "    Inno Setup (makes the installer, about 10 MB):        $(if ($needInno) {'will install'} else {'already installed'})"
Write-Host "    lungmask weights (124 MB, from GitHub):             $(if ($needWeights) {'will download'} else {'already present'})"
Write-Host "    Python 3.12 and packages into .venv (about 1.5 GB):  will install or update"
Write-Host ""
Write-Host "Installing with winget accepts each program's license terms."
$answer = Read-Host "Continue? (Y/N)"
if ($answer -notmatch '^[Yy]') { Fail "Cancelled by user." }

# --------------------------------------------------------------------------
if ($needUv -or $needGit -or $needBuildTools -or $needInno) {
    if (-not (Has-Command "winget")) {
        Fail "winget is not available. Install 'App Installer' from the Microsoft Store, then run this again."
    }
}

if ($needUv) {
    Step "Installing uv"
    winget install --id astral-sh.uv -e --accept-package-agreements --accept-source-agreements
    Refresh-Path
    if (-not (Has-Command "uv")) { Fail "uv was installed but cannot be found. Close this window and run setup again." }
}
Ok "uv $(uv --version)"

if ($needGit) {
    Step "Installing Git"
    winget install --id Git.Git -e --accept-package-agreements --accept-source-agreements
    Refresh-Path
    if (-not (Has-Command "git")) { Fail "Git was installed but cannot be found. Close this window and run setup again." }
}
Ok "$(git --version)"

if ($needBuildTools) {
    Step "Installing Microsoft C++ Build Tools (this can take 10-30 minutes)"
    Write-Host "    Windows will ask for administrator permission. Please click Yes."
    $override = "--passive --wait --norestart --add Microsoft.VisualStudio.Workload.VCTools --includeRecommended"
    winget install --id Microsoft.VisualStudio.BuildTools -e --override $override --accept-package-agreements --accept-source-agreements
    if (-not (Has-BuildTools)) {
        Write-Host "    Trying the 2022 version instead."
        winget install --id Microsoft.VisualStudio.2022.BuildTools -e --override $override --accept-package-agreements --accept-source-agreements
    }
    if (-not (Has-BuildTools)) { Fail "The C++ Build Tools could not be installed. See the log." }
}
Ok "C++ Build Tools found"

if ($needInno) {
    Step "Installing Inno Setup"
    winget install --id JRSoftware.InnoSetup -e --accept-package-agreements --accept-source-agreements
    if (-not (Has-InnoSetup)) { Write-Host "    Inno Setup could not be installed; build_windows.bat will make a zip instead." -ForegroundColor Yellow }
}

# --------------------------------------------------------------------------
Step "Installing Python 3.12 and the packages (first time: 5-15 minutes)"
uv sync
if ($LASTEXITCODE -ne 0) { Fail "Installing the packages failed. See the messages above." }
Ok "packages installed in .venv"

Step "Getting the lungmask weights"
uv run python tools\fetch_models.py
if ($LASTEXITCODE -ne 0) { Fail "Downloading the lungmask weights failed." }
Ok "models\unet_r231-d5d2fc3d.pth"

Step "Checking the GMM against the original model"
$original = "my-original-code\GMM_parameters_COVID-19.joblib"
if (Test-Path $original) {
    uv run --with scikit-learn --with joblib python tools\check_gmm.py $original
    if ($LASTEXITCODE -ne 0) { Fail "The GMM check did not pass. Do not use the app until this is solved." }
} else {
    Write-Host "    Skipped: $original not found."
}

Step "Checking that the app's parts load"
uv run python -c "import torch, lungmask, radiomics, SimpleITK, PySide6, pyqtgraph; print('torch', torch.__version__, '| CPU threads', torch.get_num_threads())"
if ($LASTEXITCODE -ne 0) { Fail "A package does not load. See the messages above." }
Ok "all parts load"

# --------------------------------------------------------------------------
Step "Desktop shortcut"
$answer = Read-Host "Put a 'Lung Density Seg' shortcut on the desktop? (Y/N)"
if ($answer -match '^[Yy]') {
    $shell = New-Object -ComObject WScript.Shell
    $link = $shell.CreateShortcut((Join-Path ([Environment]::GetFolderPath("Desktop")) "Lung Density Seg.lnk"))
    $link.TargetPath = Join-Path $PSScriptRoot "run_windows.bat"
    $link.WorkingDirectory = $PSScriptRoot
    $link.WindowStyle = 7  # start minimised; the app window opens on top
    $link.IconLocation = Join-Path $PSScriptRoot "assets\logo.ico"
    $link.Save()
    Ok "shortcut created"
}

Write-Host ""
Write-Host "SETUP FINISHED." -ForegroundColor Green
Write-Host "Start the app with run_windows.bat (or the desktop shortcut)."
Write-Host "To make the app for doctors, run build_windows.bat."
Stop-Transcript | Out-Null
$answer = Read-Host "Start the app now? (Y/N)"
if ($answer -match '^[Yy]') { Start-Process -FilePath (Join-Path $PSScriptRoot "run_windows.bat") -WorkingDirectory $PSScriptRoot }
