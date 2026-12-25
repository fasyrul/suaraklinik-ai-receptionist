@echo off
setlocal
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
  echo Please run SETUP_RAG.cmd first to prepare the isolated environment.
  pause
  exit /b 1
)
set "VOICE_REQUIREMENTS=requirements-voice.txt"
if exist "requirements-voice-lock.txt" set "VOICE_REQUIREMENTS=requirements-voice-lock.txt"
".venv\Scripts\python.exe" -m pip install -r "%VOICE_REQUIREMENTS%"
if errorlevel 1 goto failed
".venv\Scripts\python.exe" -X utf8 setup_voice.py
if errorlevel 1 goto failed
echo Voice setup complete. Restart the prototype with START_RECEPTIONIST.cmd.
pause
exit /b 0
:failed
echo Voice setup did not finish. Keep the error output for checking.
pause
exit /b 1
