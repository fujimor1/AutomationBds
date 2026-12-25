@echo off
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0incidentes-rss\arranque\encender.ps1" 
if errorlevel 1 pause
