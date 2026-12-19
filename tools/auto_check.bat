@echo off
chcp 65001 >nul
cd /d "%~dp0.."
set PYTHONIOENCODING=utf-8
set OUT=logs\auto_check.txt
echo === pytest === > %OUT%
python -m pytest tests -q >> %OUT% 2>&1
if errorlevel 1 (
  echo TESTLER BASARISIZ, commit atilmadi >> %OUT%
  goto done
)
echo === git === >> %OUT%
git add src/api src/eval tests ui >> %OUT% 2>&1
git commit -m "feat(translate): TranslateGemma with per-line checks, label masking, second translator, code normalization, any-language translate tab" >> %OUT% 2>&1
git add tools .gitignore >> %OUT% 2>&1
git commit -m "chore(tools): 30-question probe and check scripts; ignore local logs" >> %OUT% 2>&1
git add README.md eval/golden.jsonl >> %OUT% 2>&1
git commit -m "docs: README with setup, eval table, known limits and team" >> %OUT% 2>&1
git push >> %OUT% 2>&1
echo === git log === >> %OUT%
git status --short >> %OUT% 2>&1
git log --oneline -5 >> %OUT% 2>&1
:done
echo === DONE === >> %OUT%
