####################################################################################
# CSC 3326                       Database Systems                        Fall 2026 #
#                                                                                  #
# Builds dist\GoStartup.exe, the double-click desktop edition of GoStartup.        #
# Needs the .venv made by setup.ps1 (or: py -3 -m venv .venv).                     #
#                                                                                  #
# Team 11, last updated: Dec 6, 2026                                               #
# Usage: powershell -ExecutionPolicy Bypass -File .\build_exe.ps1                  #
####################################################################################

$ErrorActionPreference = "Continue"
$Root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $Root
$VenvPython = Join-Path $Root ".venv\Scripts\python.exe"

if (-not (Test-Path $VenvPython)) {
    Write-Host "No .venv found. Run setup.cmd first (or: py -3 -m venv .venv)." -ForegroundColor Red
    exit 1
}

Write-Host "Installing the app and build packages (PyInstaller, Pillow)..."
& $VenvPython -m pip install --disable-pip-version-check -q -r requirements.txt -r requirements-build.txt
if ($LASTEXITCODE -ne 0) { Write-Host "pip failed." -ForegroundColor Red; exit 1 }

Write-Host "Building dist\GoStartup.exe (takes a minute)..."
& $VenvPython -m PyInstaller --noconfirm --clean --log-level WARN `
    --distpath (Join-Path $Root "dist") --workpath (Join-Path $Root "build") `
    (Join-Path $Root "packaging\gostartup.spec")
if ($LASTEXITCODE -ne 0 -or -not (Test-Path (Join-Path $Root "dist\GoStartup.exe"))) {
    Write-Host "The build failed (see the messages above)." -ForegroundColor Red
    exit 1
}

$size = [math]::Round((Get-Item (Join-Path $Root "dist\GoStartup.exe")).Length / 1MB, 1)
Write-Host ""
Write-Host "Built dist\GoStartup.exe ($size MB)." -ForegroundColor Green
Write-Host "Share that one file: double-click it to set up and start GoStartup."
