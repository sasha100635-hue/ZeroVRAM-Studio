@echo off
chcp 65001 >nul
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\release\Install-WorkflowModels.ps1" -WorkflowId animagine_i2i %*
if errorlevel 1 (
  pause
  exit /b 1
)
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\release\Check-GenerationDependencies.ps1" -WorkflowId animagine_i2i %*
if errorlevel 1 (
  pause
  exit /b 1
)
pause
