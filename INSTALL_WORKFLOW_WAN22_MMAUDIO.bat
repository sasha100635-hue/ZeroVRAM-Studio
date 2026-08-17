@echo off
chcp 65001 >nul
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\release\Install-WorkflowModels.ps1" -WorkflowId wan22_i2v_mmaudio %*
if errorlevel 1 (
  pause
  exit /b 1
)
echo Now run INSTALL_CUSTOM_NODES.bat, then CHECK_GENERATION_DEPENDENCIES.bat.
pause
