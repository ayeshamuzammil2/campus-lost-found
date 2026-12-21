@echo off
REM Logical backup for Windows (Command Prompt). Needs Docker Desktop running.
if not exist "%~dp0dumps" mkdir "%~dp0dumps"
set FILE=%~dp0dumps\lostfound_backup.dump
docker exec campusfinder-db pg_dump -U postgres -Fc lostfound > "%FILE%"
echo Backup written to %FILE%
