# Local dev Celery worker launcher (Windows PowerShell 5.1)
# Usage: powershell -NoProfile -ExecutionPolicy Bypass -File scripts/run_worker_local.ps1
# The window closes automatically when the worker exits; pass -Pause to keep it open.
# -NoPause is accepted for backwards compatibility and is ignored.
# Consumes all v1.4 queues with the solo pool (Windows-safe). Existing env vars win.
# ASCII only on purpose: PowerShell 5.1 reads BOM-less scripts as GBK.

param([switch]$Pause, [switch]$NoPause)

$ErrorActionPreference = "Continue"
Set-Location (Split-Path -Parent $PSScriptRoot)
. (Join-Path $PSScriptRoot "load_dotenv.ps1")

if (-not $env:PYTHONWARNINGS) { $env:PYTHONWARNINGS = "ignore" }

$python = (Get-Command python -ErrorAction SilentlyContinue).Source
if (-not $python) { $python = "C:\Python314\python.exe" }
$root = Split-Path -Parent $PSScriptRoot
$logDir = $env:YW_LOG_DIR
if (-not $logDir) { $logDir = $root }
$log = Join-Path $logDir "_worker.log"

$queues = "q.ingest,q.episode,q.diagnosis,q.document,q.graph,q.metric,q.outbound,q.report,q.risk,q.maintenance,q.task,q.task.long"

Write-Host "[run_worker_local] python=$python queues=$queues log=$log"
Write-Host "[run_worker_local] starting... this window closes itself when the worker exits (log: $log)."

# 2>&1 keeps celery stderr in the log; the ForEach-Object turns ErrorRecords into
# plain strings so PowerShell does not render them as red NativeCommandError blocks.
# Beat is a separate process (Celery refuses "worker -B" on Windows): lease_recover /
# pending_rescan / retry_due / outbox scans live there. Without beat, a lost-lease job
# stays RUNNING forever and the task center looks stuck. stack_ctl starts
# run_beat_local.ps1 as its own component.
& $python -m celery -A backend.worker worker -Q $queues --pool=solo --loglevel=info -n "ywops-worker@local" 2>&1 |
    ForEach-Object { "$_" } |
    Tee-Object -FilePath $log -Append

$code = $LASTEXITCODE
Write-Host ""
Write-Host "[run_worker_local] worker exited, exit=$code"
if ($code -ne 0) {
    Write-Host "[run_worker_local] last 20 log lines:"
    try { Get-Content -Path $log -Tail 20 -Encoding UTF8 | ForEach-Object { Write-Host $_ } } catch { }
}
Write-Host "[run_worker_local] window closes now; use scripts\start_stack.bat to restart."
if ($Pause) { Read-Host "Press Enter to close" | Out-Null }
