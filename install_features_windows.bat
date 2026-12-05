@echo off
setlocal
set "CLIPPER_ROOT=%~dp0"
set "CLIPPER_PY=%CLIPPER_ROOT%runtime\python.exe"
set "CLIPPER_TOOLS=%CLIPPER_ROOT%runtime\addons"
set "PLAYWRIGHT_BROWSERS_PATH=%CLIPPER_ROOT%AppPayload\user_data\ms-playwright"
set "PATH=%CLIPPER_ROOT%runtime\ffmpeg;%PATH%"
if not exist "%CLIPPER_PY%" (
  echo Extract the entire archive before installing add-ons.
  pause
  exit /b 1
)
if not exist "%CLIPPER_TOOLS%" mkdir "%CLIPPER_TOOLS%"
set "CLIPPER_PROFILE=%~1"
if not defined CLIPPER_PROFILE set "CLIPPER_PROFILE=all"
if /I "%CLIPPER_PROFILE%"=="tools" goto tools
if /I "%CLIPPER_PROFILE%"=="ai" goto ai
if /I "%CLIPPER_PROFILE%"=="vision" goto vision
if /I "%CLIPPER_PROFILE%"=="browser" goto browser
if /I "%CLIPPER_PROFILE%"=="live" goto live
if /I "%CLIPPER_PROFILE%"=="all" goto all
echo Unknown add-on profile.
goto failed

:tools
"%CLIPPER_PY%" -m pip install --disable-pip-version-check --only-binary=:all: --upgrade --target "%CLIPPER_TOOLS%" yt-dlp certifi
if errorlevel 1 goto failed
goto ready
:ai
"%CLIPPER_PY%" -m pip install --disable-pip-version-check --only-binary=:all: --upgrade --target "%CLIPPER_TOOLS%" -r "%CLIPPER_ROOT%AppPayload\requirements-ai.txt"
if errorlevel 1 goto failed
goto ready
:vision
"%CLIPPER_PY%" -X utf8 -c "import cv2; from pathlib import Path; p=Path(cv2.data.haarcascades)/'haarcascade_frontalface_default.xml'; assert not cv2.CascadeClassifier(str(p)).empty(); print('Bundled OpenCV and face model are ready.')"
if errorlevel 1 goto failed
goto ready
:live
"%CLIPPER_PY%" -m pip install --disable-pip-version-check --only-binary=:all: --upgrade --target "%CLIPPER_TOOLS%" -r "%CLIPPER_ROOT%AppPayload\requirements-live.txt"
if errorlevel 1 goto failed
goto ready
:all
"%CLIPPER_PY%" -m pip install --disable-pip-version-check --only-binary=:all: --upgrade --target "%CLIPPER_TOOLS%" -r "%CLIPPER_ROOT%AppPayload\requirements-ai.txt" -r "%CLIPPER_ROOT%AppPayload\requirements-live.txt" -r "%CLIPPER_ROOT%AppPayload\requirements-browser.txt"
if errorlevel 1 goto failed
goto chromium
:browser
"%CLIPPER_PY%" -m pip install --disable-pip-version-check --only-binary=:all: --upgrade --target "%CLIPPER_TOOLS%" -r "%CLIPPER_ROOT%AppPayload\requirements-browser.txt"
if errorlevel 1 goto failed
:chromium
"%CLIPPER_PY%" -m playwright install chromium
if errorlevel 1 goto failed
:ready
echo Done. Restart Twitch_AI_Clipper.exe.
pause
exit /b 0
:failed
echo Add-on installation failed. See the error above.
pause
exit /b 1
