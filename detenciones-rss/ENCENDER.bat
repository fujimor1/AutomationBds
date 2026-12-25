@echo off
cd /d "%~dp0"
set PYTHONPATH=src
python -X utf8 -m detenciones_rss encender
pause
