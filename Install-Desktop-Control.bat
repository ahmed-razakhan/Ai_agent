@echo off
setlocal
cd /d "%~dp0"
if not exist "voice\.venv\Scripts\python.exe" (
 echo ERROR: Put this file in D:\NEXA first. Python environment missing.
 pause
 exit /b 1
)
echo Installing NEXA Desktop GUI controls...
"voice\.venv\Scripts\python.exe" -m pip install pyautogui pywinauto
if errorlevel 1 (echo Installation failed.& pause& exit /b 1)
echo Desktop automation installation completed.
pause
