@echo off
rem Birim testlerini calistirir ve sonucu logs\auto_check.txt dosyasina yazar. Commit/push YAPMAZ.
chcp 65001 >nul
cd /d "%~dp0.."
set OUT=logs\auto_check.txt
echo === pytest === > %OUT%
python -m pytest -q >> %OUT% 2>&1
echo === git durumu === >> %OUT%
git status --short >> %OUT% 2>&1
git log --oneline -3 >> %OUT% 2>&1
echo === DONE === >> %OUT%
