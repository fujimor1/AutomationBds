@echo off
cd /d "%~dp0"
set PYTHONPATH=src
python -X utf8 -m homicidios_rss encender
pause
