@echo off
rem First-time setup: installs packages, creates the database and loads the demo school.
cd /d "%~dp0backend"
if not exist .env copy .env.example .env
python -m venv .venv || goto :failed
.venv\Scripts\python -m pip install -r requirements.txt || goto :failed
.venv\Scripts\python manage.py migrate || goto :failed
.venv\Scripts\python manage.py setup_demo
cd /d "%~dp0frontend"
call npm ci || goto :failed
echo.
echo Setup finished. Run start.cmd to open the system.
exit /b 0
:failed
echo.
echo Setup stopped. Read the message above, correct the problem and run setup.cmd again.
exit /b 1
