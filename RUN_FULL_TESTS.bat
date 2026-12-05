@echo off
setlocal
set "CLIPPER_PY=%~dp0runtime\python.exe"
set "PATH=%~dp0runtime\ffmpeg;%PATH%"
set "PLAYWRIGHT_BROWSERS_PATH=%~dp0runtime\ms-playwright"
pushd "%~dp0AppPayload"
if errorlevel 1 exit /b 1
"%CLIPPER_PY%" -X utf8 -m unittest -v tests.test_v0384_regression tests.test_v0385_regression tests.test_v0386_regression
set "RESULT=%ERRORLEVEL%"
popd
exit /b %RESULT%
