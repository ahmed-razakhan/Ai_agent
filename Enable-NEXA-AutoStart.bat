@echo off

setlocal

title Enable NEXA AutoStart

cd /d "%~dp0"

set "NEXA_START_FILE=%~dp0Start-NEXA.bat"

echo.
echo ========================================
echo        NEXA AUTO START SETUP
echo ========================================
echo.

if not exist "%NEXA_START_FILE%" (

    echo ERROR: Start-NEXA.bat not found.
    pause
    exit /b 1

)

echo Configuring Windows startup...
echo.

powershell -NoProfile -ExecutionPolicy Bypass -Command "$p=Join-Path ([Environment]::GetFolderPath('Startup')) 'NEXA.lnk'; $w=New-Object -ComObject WScript.Shell; $s=$w.CreateShortcut($p); $s.TargetPath=$env:NEXA_START_FILE; $s.WorkingDirectory=Split-Path $env:NEXA_START_FILE; $s.WindowStyle=1; $s.Description='Start NEXA automatically'; $s.Save()"

if errorlevel 1 (

    echo.
    echo ERROR: AutoStart setup failed.

) else (

    echo.
    echo ========================================
    echo   NEXA AUTO START ENABLED
    echo ========================================
    echo.
    echo NEXA will start when you sign in.
    echo Say: Hi NEXA, let's start work

)

echo.
pause