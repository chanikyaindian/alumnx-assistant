@echo off
setlocal
cd /d "%~dp0"
set "PY=python"
if exist ".venv\Scripts\python.exe" set "PY=.venv\Scripts\python.exe"
"%PY%" -m scripts.index_knowledge
if errorlevel 1 exit /b 1
echo Open http://127.0.0.1:8766
"%PY%" -m uvicorn app.scale:app --host 127.0.0.1 --port 8766 --no-access-log
