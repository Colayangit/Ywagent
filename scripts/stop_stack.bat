@echo off
rem Stop local dev services: API(8000) / Web(5173) / Celery worker.
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "D:\Project\yw_agent\scripts\stop_stack.ps1"
