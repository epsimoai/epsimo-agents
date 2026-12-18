# Epsimo AI Agents CLI Installer for Windows
# Usage: download this file from a tagged release (not main), read it, then run it:
#   Install:   powershell -ExecutionPolicy Bypass -File .\install.ps1
#   Uninstall: powershell -ExecutionPolicy Bypass -File .\install.ps1 -Uninstall
# The npm package is the simpler path: npm install -g epsimo-cli@<version>
#
# The installer clones the release tag in EPSIMO_VERSION (default below), never a branch.
param([switch]$Uninstall)
$ErrorActionPreference = "Stop"

# Release tag to install. Keep in step with "version" in package.json.
$DefaultVersion = "v0.3.9"
$Version   = if ($env:EPSIMO_VERSION) { $env:EPSIMO_VERSION } else { $DefaultVersion }
$InstallDir = if ($env:EPSIMO_HOME) { $env:EPSIMO_HOME } else { "$env:USERPROFILE\.epsimo" }
$Repo      = "epsimoai/epsimo-agents"

# --- Uninstall ---
if ($Uninstall) {
    Write-Host "▸ Uninstalling Epsimo AI Agents CLI..." -ForegroundColor Green
    $BinDir = "$InstallDir\venv\Scripts"
    $UserPath = [Environment]::GetEnvironmentVariable("Path", "User")
    if ($UserPath -like "*$BinDir*") {
        $NewPath = ($UserPath.Split(";") | Where-Object { $_ -ne $BinDir }) -join ";"
        [Environment]::SetEnvironmentVariable("Path", $NewPath, "User")
        Write-Host "▸ Removed $BinDir from PATH" -ForegroundColor Green
    }
    if (Test-Path $InstallDir) {
        Remove-Item -Recurse -Force $InstallDir
        Write-Host "▸ Removed $InstallDir" -ForegroundColor Green
    }
    Write-Host "▸ ✅ Epsimo AI Agents CLI uninstalled." -ForegroundColor Green
    Write-Host "  Note: ~/.epsimo_token was preserved. Remove manually if desired."
    exit 0
}

Write-Host "▸ Epsimo AI Agents CLI Installer" -ForegroundColor Green
Write-Host ""

# --- Check Python 3.8+ ---
$Python = $null
foreach ($cmd in @("python", "python3", "py -3")) {
    try {
        $ver = & ($cmd.Split(" ")[0]) ($cmd.Split(" ") | Select-Object -Skip 1) -c "import sys; print(f'{sys.version_info.major}.{sys.version_info.minor}')" 2>$null
        $parts = $ver.Split(".")
        if ([int]$parts[0] -ge 3 -and [int]$parts[1] -ge 8) {
            $Python = $cmd
            Write-Host "▸ Using $cmd ($ver)" -ForegroundColor Green
            break
        }
    } catch { }
}
if (-not $Python) {
    Write-Host "✖ Python 3.8+ is required. Download from https://www.python.org/downloads/" -ForegroundColor Red
    exit 1
}

# --- Check git ---
if (-not (Get-Command git -ErrorAction SilentlyContinue)) {
    Write-Host "✖ git is required. Download from https://git-scm.com/download/win" -ForegroundColor Red
    exit 1
}

# --- Clone / Update ---
$RepoDir = "$InstallDir\repo"
if (Test-Path $RepoDir) {
    Write-Host "▸ Switching existing installation to release $Version..." -ForegroundColor Yellow
    git -C $RepoDir fetch --quiet --depth 1 origin tag $Version
    if ($LASTEXITCODE -ne 0) { Write-Host "✖ Release tag $Version not found." -ForegroundColor Red; exit 1 }
    git -C $RepoDir -c advice.detachedHead=false checkout --quiet "refs/tags/$Version"
    if ($LASTEXITCODE -ne 0) { exit 1 }
} else {
    Write-Host "▸ Installing release $Version to $InstallDir" -ForegroundColor Green
    New-Item -ItemType Directory -Path $InstallDir -Force | Out-Null
    git -c advice.detachedHead=false clone --quiet --depth 1 --branch $Version "https://github.com/$Repo.git" $RepoDir
    if ($LASTEXITCODE -ne 0) { Write-Host "✖ Could not clone release tag $Version." -ForegroundColor Red; exit 1 }
}
Write-Host "▸ Installed commit $(git -C $RepoDir rev-parse HEAD)" -ForegroundColor Green

# --- Venv ---
$Venv = "$InstallDir\venv"
if (-not (Test-Path $Venv)) {
    Write-Host "▸ Creating virtual environment..." -ForegroundColor Green
    & $Python.Split(" ")[0] ($Python.Split(" ") | Select-Object -Skip 1) -m venv $Venv
}

$PythonExe = "$Venv\Scripts\python.exe"
$EpsimoBin = "$Venv\Scripts\epsimo.exe"

Write-Host "▸ Installing epsimo package..." -ForegroundColor Green
# Native commands that write to stderr must not stop the script: in Windows
# PowerShell 5.1, with $ErrorActionPreference = "Stop", a redirected stderr line
# is a terminating error. pip.exe also cannot replace itself on Windows
# ("To modify pip, please run ... python -m pip"), so upgrade with python -m pip.
$ErrorActionPreference = "Continue"
& $PythonExe -m pip install --quiet --upgrade pip 2>$null
& $PythonExe -m pip install --quiet -e $RepoDir
$PipExit = $LASTEXITCODE
$ErrorActionPreference = "Stop"
if ($PipExit -ne 0 -or -not (Test-Path $EpsimoBin)) {
    Write-Host "✖ Could not install the epsimo package (pip exit code $PipExit)." -ForegroundColor Red
    exit 1
}

# --- Add to PATH ---
$UserPath = [Environment]::GetEnvironmentVariable("Path", "User")
$BinDir   = "$Venv\Scripts"

if ($UserPath -notlike "*$BinDir*") {
    [Environment]::SetEnvironmentVariable("Path", "$BinDir;$UserPath", "User")
    $env:Path = "$BinDir;$env:Path"
    Write-Host "▸ Added $BinDir to user PATH" -ForegroundColor Green
    Write-Host "  Restart your terminal for PATH changes to take effect." -ForegroundColor Yellow
}

# --- Done ---
Write-Host ""
Write-Host "▸ ✅ Epsimo AI Agents CLI installed successfully!" -ForegroundColor Green
Write-Host ""
Write-Host "  Get started:"
Write-Host "    epsimo auth          # Login to your account"
Write-Host "    epsimo init          # Initialize a project"
Write-Host "    epsimo chat          # Start chatting"
Write-Host "    epsimo tools         # List available tools"
Write-Host ""
Write-Host "  Uninstall:"
Write-Host "    powershell -ExecutionPolicy Bypass -File .\install.ps1 -Uninstall"
Write-Host ""
