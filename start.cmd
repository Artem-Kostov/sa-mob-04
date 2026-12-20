@echo off
cd /d "%~dp0"
if exist .venv\Scripts\python.exe goto deps
where py >nul 2>nul
if errorlevel 1 (python -m venv .venv) else (py -3 -m venv .venv)
if errorlevel 1 goto failed
:deps
.venv\Scripts\python.exe -c "import flask, yaml, pytest" >nul 2>nul
if not errorlevel 1 goto ready
.venv\Scripts\python.exe -m pip install -r requirements.txt
if errorlevel 1 goto failed
:ready
.venv\Scripts\python.exe -m pytest -q
.venv\Scripts\python.exe -m app.main
if not errorlevel 1 exit /b 0
:failed
echo Check Python 3.11+ and your internet connection.
pause
exit /b 1
