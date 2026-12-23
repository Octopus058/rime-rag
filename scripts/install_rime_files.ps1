param(
    [switch]$ForcePatch
)

$ErrorActionPreference = "Stop"

$ProjectRoot = Split-Path -Parent $PSScriptRoot
$RimeUserDir = Join-Path $env:APPDATA "Rime"
$RimeLuaDir = Join-Path $RimeUserDir "lua"
$IpcDir = Join-Path $env:LOCALAPPDATA "rime_rag\ipc"

if (-not (Test-Path $RimeUserDir)) {
    throw "Rime user directory not found: $RimeUserDir"
}

New-Item -ItemType Directory -Force -Path $RimeLuaDir | Out-Null
New-Item -ItemType Directory -Force -Path $IpcDir | Out-Null

# 1. Copy Lua modules
Copy-Item -Path (Join-Path $ProjectRoot "rime\lua\rime_rag_*.lua") -Destination $RimeLuaDir -Force
Write-Host "[OK] Copied rime_rag_*.lua to $RimeLuaDir"

# 2. Install rime_ice.custom.yaml safely
$TargetCustom = Join-Path $RimeUserDir "rime_ice.custom.yaml"
$PatchSource = Join-Path $ProjectRoot "rime\rime_ice.custom.patch.yaml"

if (-not (Test-Path $TargetCustom) -or $ForcePatch) {
    Copy-Item -Path $PatchSource -Destination $TargetCustom -Force
    Write-Host "[OK] Installed $TargetCustom"
} else {
    Write-Warning "$TargetCustom already exists and was NOT overwritten. Please merge rules from $PatchSource manually, or rerun with -ForcePatch."
}

Write-Host ""
Write-Host "Next steps:"
Write-Host "  1. Right-click Weasel tray icon -> Re-deploy (重新部署)"
Write-Host "  2. Start Sidecar: .venv\Scripts\python.exe -m sidecar.main"
Write-Host "  3. In Chinese mode, type: urfxc"
