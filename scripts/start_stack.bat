@echo off
rem Local dev launcher: API(8000) + Web(5173), one window each. Close a window to stop it.
rem Re-running frees ports 8000/5173 first.
cd /d D:\Project\yw_agent
powershell.exe -NoProfile -Command "Get-NetTCPConnection -LocalPort 8000,5173 -State Listen -ErrorAction SilentlyContinue | ForEach-Object { Stop-Process -Id $_.OwningProcess -Force -ErrorAction SilentlyContinue }"
timeout /t 2 /nobreak >nul
start "ywops-api" powershell.exe -NoProfile -ExecutionPolicy Bypass -File "D:\Project\yw_agent\scripts\run_api_local.ps1"
start "ywops-worker" powershell.exe -NoProfile -ExecutionPolicy Bypass -File "D:\Project\yw_agent\scripts\run_worker_local.ps1"
start "ywops-web" powershell.exe -NoProfile -ExecutionPolicy Bypass -File "D:\Project\yw_agent\scripts\run_web_local.ps1"
echo API:   http://127.0.0.1:8000/healthz
echo Web:   http://127.0.0.1:5173/
echo Login: admin / CHANGE_ME_ADMIN_PASSWORD
echo.
echo Keep both windows open. To stop: scripts\stop_stack.bat
