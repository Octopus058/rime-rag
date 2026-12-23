$ErrorActionPreference = "Stop"

$RimeUserDir = Join-Path $env:APPDATA "Rime"
$RimeLuaDir = Join-Path $RimeUserDir "lua"
$TargetCustom = Join-Path $RimeUserDir "rime_ice.custom.yaml"

Write-Host "=== rime_rag Uninstaller ==="

# 1. Disable autostart & stop running Sidecar
& (Join-Path $PSScriptRoot "disable_autostart.ps1") -StopNow

# 2. Remove rime_rag Lua hooks
foreach ($name in @("rime_rag_core.lua", "rime_rag_processor.lua", "rime_rag_translator.lua")) {
    $path = Join-Path $RimeLuaDir $name
    if (Test-Path $path) {
        Remove-Item -Path $path -Force
        Write-Host "[OK] Removed $path"
    }
}

# 3. Handle rime_ice.custom.yaml safely
if (Test-Path $TargetCustom) {
    $content = Get-Content -Path $TargetCustom -Raw -Encoding UTF8
    if ($content -match "rime_rag_processor" -and $content -match "rime_rag_translator") {
        $backup = "$TargetCustom.rime_rag_backup"
        Move-Item -Path $TargetCustom -Destination $backup -Force
        Write-Host "[OK] Moved $TargetCustom -> $backup"
        Write-Host "     (If you had other custom patches inside it, restore them from the backup file.)"
    }
}

Write-Host ""
Write-Host "=== Uninstalled ==="
Write-Host "Right-click Weasel tray icon -> Re-deploy (重新部署) to restore vanilla rime-ice."
