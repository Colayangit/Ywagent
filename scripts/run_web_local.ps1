# Local dev Web launcher (Windows PowerShell 5.1)
# Usage: powershell -NoProfile -ExecutionPolicy Bypass -File scripts/run_web_local.ps1
# Optional: -NoPause  (do not wait for Enter after exit; used for automation)
# Defaults to local API on 8000; override with VITE_API_TARGET.

param([switch]$NoPause)

$ErrorActionPreference = "Continue"
$root = Split-Path -Parent $PSScriptRoot
Set-Location (Join-Path $root "frontend")

$env:VITE_USE_MOCK = "false"
if (-not $env:VITE_API_TARGET) { $env:VITE_API_TARGET = "http://127.0.0.1:8000" }

$log = Join-Path $root "_web.log"
Write-Host "[run_web_local] vite 0.0.0.0:5173 api=$env:VITE_API_TARGET mock=$env:VITE_USE_MOCK"
Write-Host "[run_web_local] starting... keep this window open."
if (Test-Path $log) {
    try { Remove-Item $log -Force -ErrorAction SilentlyContinue } catch { }
}

& ".\node_modules\.bin\vite.cmd" --host 0.0.0.0 --port 5173 --strictPort 2>&1 |
    Tee-Object -FilePath $log -Append

$code = $LASTEXITCODE
Write-Host ""
Write-Host "[run_web_local] web exited, exit=$code"
if (-not $NoPause) { Read-Host "Press Enter to close" | Out-Null }
