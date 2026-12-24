@echo off
cd /d "%~dp0"
if not exist "kornyezet\kesz.txt" (
  echo Eloszor inditsd el egyszer az INDITAS.bat fajlt.
  pause
  exit /b 1
)
"kornyezet\Scripts\python.exe" start.py --demo
pause
