@echo off
setlocal

set "PROJECT_ROOT=%~dp0"

start "Dataton Backend" cmd /k "cd /d ""%PROJECT_ROOT%Backend"" && call venv\Scripts\activate.bat && python manage.py runserver 127.0.0.1:8000"

cd /d "%PROJECT_ROOT%Frontend"
call npm run dev
