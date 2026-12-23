param(
    [switch]$Foreground
)

$ErrorActionPreference = "Stop"

$ProjectRoot = Split-Path -Parent $PSScriptRoot
& (Join-Path $PSScriptRoot "stop_sidecar.ps1")
Start-Sleep -Milliseconds 200

if ($Foreground) {
    $Python = Join-Path $ProjectRoot ".venv\Scripts\python.exe"
    Set-Location $ProjectRoot
    & $Python -m sidecar.main --verbose
} else {
    $Pythonw = Join-Path $ProjectRoot ".venv\Scripts\pythonw.exe"
    $Launcher = Join-Path $ProjectRoot "scripts\start_sidecar.pyw"
    Start-Process -FilePath $Pythonw -ArgumentList "`"$Launcher`"" -WorkingDirectory $ProjectRoot
    Start-Sleep -Milliseconds 500
    $running = Get-CimInstance Win32_Process | Where-Object {
        ($_.Name -match "^pythonw?\.exe$") -and ($_.CommandLine -match "start_sidecar\.pyw|sidecar\.main")
    }
    if ($running) {
        Write-Host "[OK] Sidecar restarted in background (PID $($running[0].ProcessId))."
    } else {
        Write-Warning "Sidecar process did not stay alive. Check %LOCALAPPDATA%\rime_rag\sidecar.log"
    }
}
