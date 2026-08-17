@echo off
chcp 65001 >nul
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\release\Install-CustomNodes.ps1" %*
if errorlevel 1 (
  pause
  exit /b 1
)
pause
