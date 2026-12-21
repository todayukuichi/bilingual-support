@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    py -3.12 -X utf8 scripts\setup_env.py --profile core
    if errorlevel 1 goto failed
)
".venv\Scripts\python.exe" -X utf8 -u run.py --open
if errorlevel 1 goto failed
exit /b 0
:failed
echo Check Python 3.12 and the console output. See README.md for help.
pause
exit /b 1
