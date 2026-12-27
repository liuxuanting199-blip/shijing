@echo off
cd /d "%~dp0"
docker compose --env-file .runtime/team.env stop
if errorlevel 1 pause
