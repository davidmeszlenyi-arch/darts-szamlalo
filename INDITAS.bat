@echo off
setlocal
cd /d "%~dp0"
title Darts szamlalo
if exist "kornyezet\kesz.txt" goto :run
echo.
echo  Elso inditas: telepites. Ehhez internet kell.
echo.
set "PY="
py -3 -c "import sys;sys.exit(sys.version_info<(3,10))" >nul 2>&1 && set "PY=py -3"
if not defined PY python -c "import sys;sys.exit(sys.version_info<(3,10))" >nul 2>&1 && set "PY=python"
if not defined PY (
  echo  A Python hianyzik, telepitem...
  winget install -e --id Python.Python.3.12 --scope user --accept-package-agreements --accept-source-agreements
  if exist "%LOCALAPPDATA%\Programs\Python\Python312\python.exe" set PY="%LOCALAPPDATA%\Programs\Python\Python312\python.exe"
)
if not defined PY (
  echo.
  echo  Nem sikerult a Python telepitese. Toltsd le innen: https://www.python.org/downloads/
  echo  Telepiteskor pipald be: Add python.exe to PATH. Utana inditsd ujra ezt a fajlt.
  pause
  exit /b 1
)
%PY% -m venv kornyezet || goto :err
"kornyezet\Scripts\python.exe" -m pip install --disable-pip-version-check -r requirements.txt || goto :err
echo ok> "kornyezet\kesz.txt"
:run
if not exist "kornyezet\ikon2.txt" (
  powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0ikonok.ps1" && echo ok> "kornyezet\ikon2.txt"
)
"kornyezet\Scripts\python.exe" start.py --inditas
echo.
pause
exit /b 0
:err
echo.
echo  A telepites nem sikerult. Ellenorizd az internetet, es probald ujra.
pause
exit /b 1
