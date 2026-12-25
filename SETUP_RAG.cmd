@echo off
setlocal
cd /d "%~dp0"
set "CLINIC_SETUP_PY=%USERPROFILE%\.cache\codex-runtimes\codex-primary-runtime\dependencies\python\python.exe"
if not exist ".venv\Scripts\python.exe" (
  if exist "%CLINIC_SETUP_PY%" (
    "%CLINIC_SETUP_PY%" -m venv .venv
  ) else (
    py -3.12 -m venv .venv
  )
  if errorlevel 1 goto failed
)
set "CLINIC_REQUIREMENTS=requirements-rag.txt"
if exist "requirements-rag-lock.txt" set "CLINIC_REQUIREMENTS=requirements-rag-lock.txt"
".venv\Scripts\python.exe" -m pip install -r "%CLINIC_REQUIREMENTS%"
if errorlevel 1 goto failed
".venv\Scripts\python.exe" -X utf8 setup_rag.py
if errorlevel 1 goto failed
".venv\Scripts\python.exe" -X utf8 rag.py
if errorlevel 1 goto failed
echo RAG setup complete. Use START_RECEPTIONIST.cmd.
pause
exit /b 0
:failed
echo RAG setup did not finish. Keep this error output for checking.
pause
exit /b 1
