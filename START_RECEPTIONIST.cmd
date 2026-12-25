@echo off
setlocal
cd /d "%~dp0"
set "CLINIC_PY=%USERPROFILE%\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"
set "APP_PY=.venv\Scripts\python.exe"
if not exist "%APP_PY%" if exist "runtime-python.local" set /p "APP_PY="<"runtime-python.local"
if exist "%APP_PY%" (
  "%APP_PY%" -X utf8 prepare_launch.py
  if errorlevel 10 exit /b 0
  if errorlevel 1 (
    pause
    exit /b 1
  )
  "%APP_PY%" -X utf8 app.py --port 8766 --open
) else if exist "%CLINIC_PY%" (
  "%CLINIC_PY%" -X utf8 app.py --port 8766 --open
) else (
  py -3 app.py --port 8766 --open
)
if errorlevel 1 (
  echo.
  echo Could not start. This app requires Python 3.10 or newer. RAG setup uses Python 3.12.
  echo If the app is already running, open http://127.0.0.1:8766
  pause
)
