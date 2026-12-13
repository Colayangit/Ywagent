# Local dev API launcher (Windows PowerShell 5.1)
# Usage: powershell -NoProfile -ExecutionPolicy Bypass -File scripts/run_api_local.ps1
# The window closes automatically when uvicorn exits; pass -Pause to keep it open.
# -NoPause is accepted for backwards compatibility and is ignored.
# Defaults point to the dev environment; existing env vars win.
# ASCII only on purpose: PowerShell 5.1 reads BOM-less scripts as GBK.

param([switch]$Pause, [switch]$NoPause)

$ErrorActionPreference = "Continue"
Set-Location (Split-Path -Parent $PSScriptRoot)

if (-not $env:OPS_NEO4J_URI) { $env:OPS_NEO4J_URI = "bolt://192.168.27.129:17687" }
if (-not $env:OPS_NEO4J_PASSWORD) { $env:OPS_NEO4J_PASSWORD = "ywops-neo4j-2026" }
# Dev-only egress allowlist: the lab services live on 192.168.27.0/24.
# 127.0.0.1/32 + ::1/128 are allowed on purpose: on a dev box the only spare
# databases are often local ones, so datasources must be able to reach them.
# Purpose keys are case-sensitive: DATASOURCE (datasources) and model (model gateway).
# Production must set OPS_EGRESS_PRIVATE_ALLOW explicitly and keep it fail-closed.
if (-not $env:OPS_EGRESS_PRIVATE_ALLOW) {
    $env:OPS_EGRESS_PRIVATE_ALLOW = '{"DATASOURCE":["192.168.27.0/24","127.0.0.1/32","::1/128"],"model":["192.168.27.0/24"],"NOTIFY":["192.168.27.0/24"]}'
}
# Internal-component deny list. Empty here: in this lab the platform's own
# dependencies sit on 192.168.27.129, which is also where datasources live.
if (-not $env:OPS_EGRESS_INTERNAL_HOSTS) {
    $env:OPS_EGRESS_INTERNAL_HOSTS = ""
}
# Silence third-party warnings so PowerShell does not render stderr as red errors
if (-not $env:PYTHONWARNINGS) { $env:PYTHONWARNINGS = "ignore" }

$python = (Get-Command python -ErrorAction SilentlyContinue).Source
if (-not $python) { $python = "C:\Python314\python.exe" }
$root = Split-Path -Parent $PSScriptRoot
$logDir = $env:YW_LOG_DIR
if (-not $logDir) { $logDir = $root }
$log = Join-Path $logDir "_api.log"

. (Join-Path $PSScriptRoot "load_dotenv.ps1")
# PowerShell 5.1 has no ?? operator: resolve the port explicitly from .env.
$apiPort = if ($DotEnv["API_PORT"]) { $DotEnv["API_PORT"] } else { "8000" }

Write-Host "[run_api_local] python=$python port=$apiPort log=$log"
Write-Host "[run_api_local] starting... this window closes itself when uvicorn exits (log: $log)."
if (Test-Path $log) {
    try { Remove-Item $log -Force -ErrorAction SilentlyContinue } catch { }
}

# 2>&1 keeps uvicorn stderr in the log; the ForEach-Object turns ErrorRecords into
# plain strings so PowerShell does not render them as red NativeCommandError blocks.
& $python -m uvicorn --factory backend.app:create_app --host 0.0.0.0 --port $apiPort --log-level info 2>&1 |
    ForEach-Object { "$_" } |
    Tee-Object -FilePath $log -Append

$code = $LASTEXITCODE
Write-Host ""
Write-Host "[run_api_local] API exited, exit=$code"
if ($code -ne 0) {
    Write-Host "[run_api_local] Traceback above is also saved in $log"
    Write-Host "[run_api_local] Tailing the last 20 log lines:"
    try { Get-Content -Path $log -Tail 20 -Encoding UTF8 | ForEach-Object { Write-Host $_ } } catch { }
}
Write-Host "[run_api_local] window closes now; use scripts\start_stack.bat to restart."
if ($Pause) { Read-Host "Press Enter to close" | Out-Null }
