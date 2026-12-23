$ErrorActionPreference = "Stop"

$procs = Get-CimInstance Win32_Process | Where-Object {
    ($_.Name -match "^pythonw?\.exe$") -and
    ($_.CommandLine -match "start_sidecar\.pyw|sidecar\.main")
}

if (-not $procs) {
    Write-Host "[INFO] No running rime_rag Sidecar process found."
    exit 0
}

foreach ($p in $procs) {
    Stop-Process -Id $p.ProcessId -Force -ErrorAction SilentlyContinue
    Write-Host "[OK] Stopped rime_rag Sidecar (PID $($p.ProcessId))"
}
