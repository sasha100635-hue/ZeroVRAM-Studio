@echo off
chcp 65001 >nul
echo Workflow: data\workflow\iaaaamage_txt2img_animagine_fixed.json
echo Actual workflow dependency: WAI-Nsfw-Illustrious-15.safetensors.
echo CLIP and VAE are included in the checkpoint; no separate download is required.
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\release\Install-WorkflowModels.ps1" -WorkflowId wai_illustrious_t2i %*
if errorlevel 1 (
  pause
  exit /b 1
)
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\release\Check-GenerationDependencies.ps1" -WorkflowId wai_illustrious_t2i %*
if errorlevel 1 (
  pause
  exit /b 1
)
echo PASS: iaaaamage_txt2img_animagine_fixed.json is ready for generation.
echo Starting ComfyUI. You can generate from ZeroVRAM Studio after "To see the GUI go to" appears.
start "ComfyUI" "%~dp0START_COMFYUI.bat"
pause
