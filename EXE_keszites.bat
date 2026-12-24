@echo off
cd /d "%~dp0"
if not exist "kornyezet\kesz.txt" (
  echo Eloszor inditsd el egyszer az INDITAS.bat fajlt.
  pause
  exit /b 1
)
"kornyezet\Scripts\python.exe" -m pip install pyinstaller
"kornyezet\Scripts\python.exe" -m PyInstaller --noconfirm --onefile --name DartsSzamlalo --add-data "web;web" --hidden-import app.simulator start.py
echo.
echo Kesz: dist\DartsSzamlalo.exe
pause
