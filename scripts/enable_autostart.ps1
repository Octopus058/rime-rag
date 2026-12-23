param(
    [switch]$StartNow
)

$ErrorActionPreference = "Stop"

$ProjectRoot = Split-Path -Parent $PSScriptRoot
$Pythonw = Join-Path $ProjectRoot ".venv\Scripts\pythonw.exe"
$Launcher = Join-Path $ProjectRoot "scripts\start_sidecar.pyw"
$StartupDir = [Environment]::GetFolderPath("Startup")
$ShortcutPath = Join-Path $StartupDir "rime_rag_sidecar.lnk"

if (-not (Test-Path $Pythonw)) {
    throw "pythonw.exe not found in .venv: $Pythonw (create .venv first)"
}
if (-not (Test-Path $Launcher)) {
    throw "Launcher script not found: $Launcher"
}

$WshShell = New-Object -ComObject WScript.Shell
$Shortcut = $WshShell.CreateShortcut($ShortcutPath)
$Shortcut.TargetPath = $Pythonw
$Shortcut.Arguments = "`"$Launcher`""
$Shortcut.WorkingDirectory = $ProjectRoot
$Shortcut.Description = "rime_rag Python Sidecar (background, windowless)"
$Shortcut.Save()

Write-Host "[OK] Enabled autostart shortcut: $ShortcutPath"

if ($StartNow) {
    Start-Process -FilePath $Pythonw -ArgumentList "`"$Launcher`"" -WorkingDirectory $ProjectRoot
    Write-Host "[OK] Started rime_rag Sidecar in background (windowless)."
} else {
    Write-Host "Tip: Run with -StartNow to start Sidecar immediately without rebooting."
}
