@echo off
setlocal
cd /d "%~dp0"
set PYTHONUTF8=1
if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" -u -m scripts.benchmark --fresh --live
) else (
  python -u -m scripts.benchmark --fresh --live
)
set result=%errorlevel%
if not "%result%"=="0" echo Benchmark stopped before completion.
pause
exit /b %result%
