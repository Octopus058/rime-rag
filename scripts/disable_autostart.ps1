param(
    [switch]$StopNow
)

$ErrorActionPreference = "Stop"

$StartupDir = [Environment]::GetFolderPath("Startup")
$ShortcutPath = Join-Path $StartupDir "rime_rag_sidecar.lnk"

if (Test-Path $ShortcutPath) {
    Remove-Item -Path $ShortcutPath -Force
    Write-Host "[OK] Removed autostart shortcut: $ShortcutPath"
} else {
    Write-Host "[INFO] Autostart shortcut not found (already disabled)."
}

if ($StopNow) {
    & (Join-Path $PSScriptRoot "stop_sidecar.ps1")
}
