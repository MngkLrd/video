@echo off
setlocal
set "PATH=%~dp0runtime\ffmpeg;%PATH%"
set "PLAYWRIGHT_BROWSERS_PATH=%~dp0runtime\ms-playwright"
if not exist "%~dp0runtime\python.exe" (
  echo Extract the entire archive first.
  pause
  exit /b 1
)
"%~dp0runtime\python.exe" -X utf8 "%~dp0AppPayload\main.py"
if errorlevel 1 pause
