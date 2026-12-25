@echo off
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0incidentes-rss\arranque\apagar.ps1" 
if errorlevel 1 pause
pause
