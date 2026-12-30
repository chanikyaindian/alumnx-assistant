@echo off
setlocal
cd /d "%~dp0"
set PYTHONUTF8=1
if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" -u -m scripts.check_live
) else (
  python -u -m scripts.check_live
)
set result=%errorlevel%
if not "%result%"=="0" echo One or more live checks did not pass.
pause
exit /b %result%
