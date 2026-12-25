@echo off
setlocal
cd /d "%~dp0"
set "FYP_CODE=%LOCALAPPDATA%\Programs\Microsoft VS Code\bin\code.cmd"
if exist "%FYP_CODE%" (
  call "%FYP_CODE%" --new-window "%~dp0Clinic_Receptionist.code-workspace"
) else (
  call code --new-window "%~dp0Clinic_Receptionist.code-workspace"
)
if errorlevel 1 (
  echo Open VS Code, select File - Open Folder, and choose this folder:
  echo %~dp0
  pause
)
