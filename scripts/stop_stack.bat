@echo off
rem Stop local dev services: API(8000) / Web(5173) / Celery worker.
for %%I in ("%~dp0stop_stack.ps1") do set "STOP_SCRIPT=%%~fI"
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%STOP_SCRIPT%"
