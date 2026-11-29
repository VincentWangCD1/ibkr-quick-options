@echo off
setlocal
cd /d "%~dp0"
set "QUICKOPTIONS_DATA_HOME=%~dp0"
if not exist ".venv\Scripts\pythonw.exe" (
  echo Run install.bat in this folder first.
  pause
  exit /b 1
)
start "" ".venv\Scripts\pythonw.exe" "%~dp0app.py"
