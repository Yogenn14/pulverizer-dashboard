@echo off
cd /d "%~dp0backend"
if not exist .venv\Scripts\python.exe (
  echo Creating virtual environment...
  python -m venv .venv
)
echo Installing / checking Python packages...
.venv\Scripts\python.exe -m pip install --upgrade pip >nul
.venv\Scripts\python.exe -m pip install -r requirements.txt
if errorlevel 1 (
  echo.
  echo Package install FAILED - see the error above.
  pause
  exit /b 1
)
echo Starting backend on http://localhost:8000 ...
.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
pause
