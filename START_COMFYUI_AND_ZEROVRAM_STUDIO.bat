@echo off
chcp 65001 >nul
start "ComfyUI" "%~dp0START_COMFYUI.bat"
timeout /t 5 /nobreak >nul
call "%~dp0START_ZEROVRAM_STUDIO.bat"
