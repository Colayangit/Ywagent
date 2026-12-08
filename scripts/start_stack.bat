@echo off
rem Local dev launcher: API(8000), worker, and Web(5173); keep the three windows open.
for %%I in ("%~dp0..") do set "ROOT=%%~fI"
call "%ROOT%\scripts\stop_stack.bat"
timeout /t 2 /nobreak >nul
start "ywops-api" powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%ROOT%\scripts\run_api_local.ps1"
start "ywops-worker" powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%ROOT%\scripts\run_worker_local.ps1"
start "ywops-web" powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%ROOT%\scripts\run_web_local.ps1"
echo API:   http://127.0.0.1:8000/healthz
echo Web:   http://127.0.0.1:5173/
echo Login: admin / CHANGE_ME_ADMIN_PASSWORD
echo.
echo Keep both windows open. To stop: scripts\stop_stack.bat
