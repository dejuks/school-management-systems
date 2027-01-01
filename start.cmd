@echo off
rem Starts Django on port 8000, Next.js on port 3000, and the messenger that sends SMS and reminders, each in its own window.
start "ESMS backend" /d "%~dp0backend" cmd /k .venv\Scripts\python manage.py runserver 8000
start "ESMS messenger" /d "%~dp0backend" cmd /k .venv\Scripts\python manage.py messenger
start "ESMS frontend" /d "%~dp0frontend" cmd /k npm run dev
timeout /t 8 >nul
start http://localhost:3000
