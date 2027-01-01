@echo off
setlocal EnableExtensions
cd /d "%~dp0"

set "VENV=%~dp0.venv"
set "VPY=%VENV%\Scripts\python.exe"
set "PY="
if exist "%VPY%" set "PY=%VPY%"
if not defined PY call :find_python

if not defined PY (
  echo.
  echo Python 3.10 or newer was not found.
  where winget >nul 2>nul
  if errorlevel 1 goto :no_python
  choice /C YN /M "Install Python 3.12 now with winget"
  if errorlevel 2 goto :no_python
  winget install -e --id Python.Python.3.12 --scope user --accept-package-agreements --accept-source-agreements
  call :find_python
)

if not defined PY goto :no_python

"%PY%" -c "import tkinter" >nul 2>nul
if errorlevel 1 (
  echo.
  echo This Python has no tkinter. Reinstall Python from python.org with the tcl/tk option enabled.
  pause
  exit /b 1
)

if not exist "%VPY%" (
  echo Creating virtual environment in .venv ...
  "%PY%" -m venv "%VENV%"
  if errorlevel 1 goto :fail
)

"%VPY%" -c "import librosa, numpy, soundfile, sounddevice" >nul 2>nul
if errorlevel 1 (
  echo Installing requirements. This can take a few minutes on the first run ...
  "%VPY%" -m pip install --upgrade pip
  "%VPY%" -m pip install -r requirements.txt
  if errorlevel 1 goto :fail
)

set "VPYW=%VENV%\Scripts\pythonw.exe"
if exist "%VPYW%" (
  start "" "%VPYW%" "%~dp0app.py"
  exit /b 0
)
start "" "%VPY%" "%~dp0app.py"
exit /b 0

:find_python
set "PY="
for %%P in ("%LOCALAPPDATA%\Programs\Python\Python312\python.exe" "%LOCALAPPDATA%\Programs\Python\Python311\python.exe" "%LOCALAPPDATA%\Programs\Python\Python313\python.exe") do (
  if not defined PY if exist "%%~P" set "PY=%%~P"
)
if defined PY exit /b 0
py -3 -c "import sys; raise SystemExit(0 if sys.version_info >= (3,10) else 1)" >nul 2>nul
if not errorlevel 1 (
  for /f "delims=" %%P in ('py -3 -c "import sys; print(sys.executable)"') do if not defined PY set "PY=%%P"
)
if defined PY exit /b 0
python -c "import sys; raise SystemExit(0 if sys.version_info >= (3,10) else 1)" >nul 2>nul
if not errorlevel 1 (
  for /f "delims=" %%P in ('python -c "import sys; print(sys.executable)"') do if not defined PY set "PY=%%P"
)
exit /b 0

:no_python
echo.
echo Python 3.10 or newer is required.
echo Install Python 3.12 from https://www.python.org/downloads/windows/
echo Tick "Add python.exe to PATH" and keep the tcl/tk option enabled, then run run.bat again.
pause
exit /b 1

:fail
echo.
echo Setup failed. See the messages above.
pause
exit /b 1
