# Local dev Web launcher (Windows PowerShell 5.1)
# Usage: powershell -NoProfile -ExecutionPolicy Bypass -File scripts/run_web_local.ps1
# The window closes automatically when vite exits; pass -Pause to keep it open.
# -NoPause is accepted for backwards compatibility and is ignored.
# Defaults to local API on 8000; override with VITE_API_TARGET.

param([switch]$Pause, [switch]$NoPause)

$ErrorActionPreference = "Continue"
$root = Split-Path -Parent $PSScriptRoot
Set-Location (Join-Path $root "frontend")

. (Join-Path $PSScriptRoot "..\scripts\load_dotenv.ps1")
$env:VITE_USE_MOCK = "false"
$env:VITE_API_TARGET = "http://127.0.0.1:" + ($(if ($DotEnv["API_PORT"]) { $DotEnv["API_PORT"] } else { "8000" }))
# PowerShell 5.1 has no ?? operator: resolve the port explicitly from .env.
$webPort = if ($DotEnv["WEB_PORT"]) { $DotEnv["WEB_PORT"] } else { "5173" }

$log = Join-Path $root "_web.log"
Write-Host "[run_web_local] vite 0.0.0.0:5173 api=$env:VITE_API_TARGET mock=$env:VITE_USE_MOCK"
Write-Host "[run_web_local] starting... this window closes itself when vite exits (log: $log)."
if (Test-Path $log) {
    try { Remove-Item $log -Force -ErrorAction SilentlyContinue } catch { }
}

# 2>&1 keeps vite stderr in the log; the ForEach-Object turns ErrorRecords into
# plain strings so PowerShell does not render proxy warnings as red errors.
& ".\node_modules\.bin\vite.cmd" --host 0.0.0.0 --port $webPort --strictPort 2>&1 |
    ForEach-Object { "$_" } |
    Tee-Object -FilePath $log -Append

$code = $LASTEXITCODE
Write-Host ""
Write-Host "[run_web_local] web exited, exit=$code"
if ($code -ne 0) {
    Write-Host "[run_web_local] last 20 log lines:"
    try { Get-Content -Path $log -Tail 20 -Encoding UTF8 | ForEach-Object { Write-Host $_ } } catch { }
}
Write-Host "[run_web_local] window closes now; use scripts\start_stack.bat to restart."
if ($Pause) { Read-Host "Press Enter to close" | Out-Null }
