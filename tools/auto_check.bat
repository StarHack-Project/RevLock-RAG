@echo off
chcp 65001 >nul
cd /d "%~dp0.."
set PYTHONIOENCODING=utf-8
set OUT=logs\auto_check.txt
echo === probe (5 1 3 4) === > %OUT%
python tools\probe.py 5 1 3 4 >> %OUT% 2>&1
echo === DONE === >> %OUT%
