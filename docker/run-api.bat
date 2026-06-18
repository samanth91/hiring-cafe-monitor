@echo off
REM Windows CMD — start the REST API in Docker
cd /d "%~dp0.."
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0run-api.ps1"
pause