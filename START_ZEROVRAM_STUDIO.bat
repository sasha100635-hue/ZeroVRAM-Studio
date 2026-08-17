@echo off
chcp 65001 >nul
if not exist "%~dp0ZeroVRAMStudio.exe" (
  echo ERROR: ZeroVRAMStudio.exe is missing next to this BAT file.
  pause
  exit /b 1
)
start "ZeroVRAM Studio" "%~dp0ZeroVRAMStudio.exe"
