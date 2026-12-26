@echo off
setlocal
pushd "%~dp0"
set "VENV=%LOCALAPPDATA%\PDCA\venv"
set "CHECK=import sys; sys.exit(sys.version_info < (3, 10))"
set "PY="
py -3 -c "%CHECK%" >nul 2>nul && set "PY=py -3"
if not defined PY python -c "%CHECK%" >nul 2>nul && set "PY=python"
if not defined PY (
  echo Python 3.10 or newer was not found. Please install Python and run this file again.
  goto fail
)
"%VENV%\Scripts\python.exe" -c "%CHECK%" >nul 2>nul || (
  echo Preparing for first use. This may take a minute...
  %PY% -m venv --clear "%VENV%" || goto fail
)
"%VENV%\Scripts\python.exe" -c "import pptx" >nul 2>nul || call :install || goto fail
"%VENV%\Scripts\python.exe" -X utf8 -m pdca %*
if errorlevel 1 goto fail
popd
exit /b 0

:install
if exist wheels "%VENV%\Scripts\python.exe" -m pip install --quiet --no-index --find-links wheels -r requirements.txt && exit /b 0
"%VENV%\Scripts\python.exe" -m pip install --quiet -r requirements.txt
exit /b %errorlevel%

:fail
echo.
echo PDCA could not start. Please send a screenshot of this window to the person who shared it.
pause
popd
exit /b 1
