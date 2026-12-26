@echo off
cd /d "%~dp0"
set PYTHONPATH=src
python -X utf8 -m protestas_rss encender
pause
