param(
    [switch]$NoAutostart,
    [switch]$ForcePatch
)

$ErrorActionPreference = "Stop"

$ProjectRoot = Split-Path -Parent $PSScriptRoot
$VenvDir = Join-Path $ProjectRoot ".venv"
$VenvPython = Join-Path $VenvDir "Scripts\python.exe"
$VenvPip = Join-Path $VenvDir "Scripts\pip.exe"
$ConfigPath = Join-Path $ProjectRoot "config.json"
$ExampleConfig = Join-Path $ProjectRoot "config.example.json"

Write-Host "=== rime_rag Installer ==="

# 1. Check Python & create .venv
if (-not (Test-Path $VenvPython)) {
    $sysPython = Get-Command python -ErrorAction SilentlyContinue
    if (-not $sysPython) {
        throw "Python 3.10+ not found in PATH. Please install Python first."
    }
    Write-Host "[1/4] Creating virtual environment (.venv)..."
    & python -m venv $VenvDir
} else {
    Write-Host "[1/4] Using existing .venv."
}

# 2. Install minimal dependencies
Write-Host "[2/4] Installing dependencies from requirements.txt..."
$ReqFile = Join-Path $ProjectRoot "requirements.txt"
& $VenvPip install --quiet -r $ReqFile

# 3. Ensure config.json exists
if (-not (Test-Path $ConfigPath) -and (Test-Path $ExampleConfig)) {
    Copy-Item -Path $ExampleConfig -Destination $ConfigPath
    Write-Host "[3/4] Created config.json from config.example.json (active_kb=demo)."
} else {
    Write-Host "[3/4] Keeping existing config.json."
}

# 4. Install Rime Lua hooks & rime-ice patch
Write-Host "[4/4] Installing Rime Lua hooks and rime-ice patch..."
$installScript = Join-Path $PSScriptRoot "install_rime_files.ps1"
if ($ForcePatch) {
    & $installScript -ForcePatch
} else {
    & $installScript
}

# 5. Configure autostart and start Sidecar
if (-not $NoAutostart) {
    & (Join-Path $PSScriptRoot "enable_autostart.ps1")
}
& (Join-Path $PSScriptRoot "restart_sidecar.ps1")

Write-Host ""
Write-Host "=== Done ==="
Write-Host "Please right-click the Weasel tray icon -> Re-deploy (重新部署), then type 'urfxc' in Chinese mode."
