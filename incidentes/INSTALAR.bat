@echo off
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0incidentes-rss\arranque\instalar.ps1" 
if errorlevel 1 pause
pause
