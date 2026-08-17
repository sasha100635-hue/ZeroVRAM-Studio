@echo off
chcp 65001 >nul
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\release\Check-GenerationDependencies.ps1" %*
set RC=%ERRORLEVEL%
pause
exit /b %RC%

