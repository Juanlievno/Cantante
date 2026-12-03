@echo off
setlocal
cd /d "%~dp0"
set "CANTANTE_HOME=%~dp0"
set "PYTHONPATH=%~dp0app"
set "PYGAME_HIDE_SUPPORT_PROMPT=1"
set "SD_ENABLE_ASIO=1"
set "PYTHONDONTWRITEBYTECODE=1"
".venv\Scripts\python.exe" -B -m cantante
if errorlevel 1 pause
