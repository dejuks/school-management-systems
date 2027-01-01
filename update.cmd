@echo off
rem Run after new files are copied in. Close the two server windows first.
netstat -ano | findstr /r /c:":3000 .*LISTENING" /c:":8000 .*LISTENING" >nul && goto :running
cd /d "%~dp0backend"
if exist db.sqlite3 copy /y db.sqlite3 db-before-update.sqlite3 || goto :failed
.venv\Scripts\python -m pip install -q -r requirements.txt || goto :failed
.venv\Scripts\python manage.py migrate || goto :failed
rem Example records for the new modules, only in the demo school. Does nothing on a real school.
.venv\Scripts\python manage.py add_demo_office
.venv\Scripts\python manage.py add_demo_more
rem The account above all schools, and a first list of places.
.venv\Scripts\python manage.py setup_platform || goto :failed
.venv\Scripts\python manage.py add_demo_schools
cd /d "%~dp0frontend"
call npm ci || goto :failed
echo.
echo Update finished. Run start.cmd to open the system.
exit /b 0
:failed
echo.
echo Update stopped. Read the message above. Your data is unchanged or saved in backend\db-before-update.sqlite3.
exit /b 1
:running
echo The system is still running. Close the ESMS windows (backend, messenger, frontend) and run update.cmd again.
echo Nothing was changed.
exit /b 1
