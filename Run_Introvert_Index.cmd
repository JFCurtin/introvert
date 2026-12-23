@echo off
setlocal
cd /d "%~dp0"
if errorlevel 1 (
    echo Could not open the Introvert Index folder.
    pause
    exit /b 1
)
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0Start-Introvert-Index.ps1" %*
if errorlevel 1 (
    echo.
    echo Introvert Index did not complete successfully. See the error above.
    pause
    exit /b 1
)
endlocal
