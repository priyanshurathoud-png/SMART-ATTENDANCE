@echo off
cd /d "%~dp0"
echo Starting SMART ATTENDANCE Server at http://127.0.0.1:8000 ...
".\.venv\Scripts\python.exe" -m alembic upgrade head
".\.venv\Scripts\python.exe" -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
pause
