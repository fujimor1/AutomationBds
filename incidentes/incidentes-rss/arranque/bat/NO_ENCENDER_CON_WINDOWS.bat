@echo off
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0incidentes-rss\arranque\inicio_con_windows.ps1" -Quitar
if errorlevel 1 pause
pause
