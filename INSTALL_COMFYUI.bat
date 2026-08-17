@echo off
chcp 65001 >nul
set "VARIANT=nvidia"
if not "%~1"=="" set "VARIANT=%~1"
if "%~2"=="" (
  powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\release\Install-ComfyUI.ps1" -Variant "%VARIANT%"
) else (
  powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\release\Install-ComfyUI.ps1" -Variant "%VARIANT%" -InstallBase "%~2"
)
if errorlevel 1 (
  pause
  exit /b 1
)
echo ComfyUI has been installed and verified.
pause
