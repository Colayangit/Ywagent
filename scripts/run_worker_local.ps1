# Local dev Celery worker launcher (Windows PowerShell 5.1)
# Usage: powershell -NoProfile -ExecutionPolicy Bypass -File scripts/run_worker_local.ps1
# Consumes all v1.4 queues with the solo pool (Windows-safe). Existing env vars win.

param([switch]$NoPause)

$ErrorActionPreference = "Continue"
Set-Location (Split-Path -Parent $PSScriptRoot)

if (-not $env:OPS_DB_DSN) {
    $env:OPS_DB_DSN = "kingbase+psycopg2://ywops:local-test-kingbase@192.168.27.129:54321/yw_agent"
}
if (-not $env:OPS_REDIS_URL) { $env:OPS_REDIS_URL = "redis://192.168.27.129:16379/0" }
if (-not $env:OPS_MINIO_ENDPOINT) { $env:OPS_MINIO_ENDPOINT = "http://192.168.27.129:19000" }
if (-not $env:OPS_MINIO_ACCESS_KEY) { $env:OPS_MINIO_ACCESS_KEY = "ywops" }
if (-not $env:OPS_MINIO_SECRET_KEY) { $env:OPS_MINIO_SECRET_KEY = "local-test-minio" }
if (-not $env:OPS_MILVUS_URI) { $env:OPS_MILVUS_URI = "http://192.168.27.129:19530" }
if (-not $env:OPS_NEO4J_URI) { $env:OPS_NEO4J_URI = "bolt://192.168.27.129:17687" }
if (-not $env:OPS_NEO4J_PASSWORD) { $env:OPS_NEO4J_PASSWORD = "local-test-neo4j" }
if (-not $env:OPS_EGRESS_PRIVATE_ALLOW) {
    $env:OPS_EGRESS_PRIVATE_ALLOW = '{"DATASOURCE":["192.168.27.0/24"],"model":["192.168.27.0/24"]}'
}
if (-not $env:PYTHONWARNINGS) { $env:PYTHONWARNINGS = "ignore" }

$python = (Get-Command python -ErrorAction SilentlyContinue).Source
if (-not $python) { $python = "C:\Python314\python.exe" }
$root = Split-Path -Parent $PSScriptRoot
$logDir = $env:YW_LOG_DIR
if (-not $logDir) { $logDir = $root }
$log = Join-Path $logDir "_worker.log"

$queues = "q.ingest,q.episode,q.diagnosis,q.document,q.graph,q.metric,q.ticket,q.report,q.risk,q.maintenance,q.task,q.task.long"

Write-Host "[run_worker_local] python=$python queues=$queues log=$log"
Write-Host "[run_worker_local] starting... keep this window open; errors stay visible below."

& $python -m celery -A backend.worker worker -Q $queues --pool=solo --loglevel=info -n "ywops-worker@local" 2>&1 |
    Tee-Object -FilePath $log -Append

$code = $LASTEXITCODE
Write-Host ""
Write-Host "[run_worker_local] worker exited, exit=$code"
Write-Host "[run_worker_local] If a Traceback appears above, send it back for diagnosis."
if (-not $NoPause) { Read-Host "Press Enter to close" | Out-Null }
