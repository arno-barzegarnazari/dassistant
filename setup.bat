@echo off
cd /d "%~dp0"
echo === Dassistant setup ===
set PY=py -3
where py >nul 2>nul || set PY=python
%PY% --version >nul 2>nul
if errorlevel 1 (
  echo Python is missing. Run this in PowerShell, then start setup.bat again:
  echo     winget install Python.Python.3.12
  pause
  exit /b 1
)
if not exist .venv %PY% -m venv .venv
.venv\Scripts\python.exe -m pip install --quiet --upgrade pip
.venv\Scripts\python.exe -m pip install -r requirements.txt
if errorlevel 1 (
  echo Installing the packages failed. Check your internet and try again.
  pause
  exit /b 1
)
if not exist .env copy .env.example .env >nul
echo.
echo Done. Now fill in the .env file that opens in Notepad, save it and close it.
notepad .env
pause
