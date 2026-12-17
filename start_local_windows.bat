@echo off
cd /d "%~dp0sampling_web"
if not exist .venv python -m venv .venv
call .venv\Scripts\activate
python -m pip install -r requirements.txt
python manage.py migrate
if not exist .superuser_created.txt (
  echo Create your first administrator account now:
  python manage.py createsuperuser
  if errorlevel 1 pause & exit /b 1
  echo created>.superuser_created.txt
)
python manage.py runserver 127.0.0.1:8000
pause
