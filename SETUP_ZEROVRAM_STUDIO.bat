@echo off
setlocal EnableExtensions
chcp 65001 >nul
cd /d "%~dp0"

:menu
cls
echo ============================================================
echo  ZEROVRAM STUDIO - INSTALLATION AND SETUP
echo ============================================================
echo.
echo 1 - Install / verify Ollama + Qwen 3.5
echo 2 - Install ComfyUI
echo 3 - Install Animagine
echo 4 - Install Juggernaut
echo 5 - Install Custom Nodes
echo 6 - Check installation
echo 7 - Check generation dependencies
echo 8 - Start ZeroVRAM Studio
echo 0 - Exit
echo.
echo ============================================================
set "CHOICE="
set /p "CHOICE=Select an option: "

if "%CHOICE%"=="1" (
    call :run_bat "INSTALL_OLLAMA_QWEN.bat"
    goto menu
)
if "%CHOICE%"=="2" (
    call :run_bat "INSTALL_COMFYUI.bat"
    goto menu
)
if "%CHOICE%"=="3" (
    call :run_bat "INSTALL_WORKFLOW_ANIMAGINE.bat"
    goto menu
)
if "%CHOICE%"=="4" (
    call :run_bat "INSTALL_WORKFLOW_JUGGERNAUT.bat"
    goto menu
)
if "%CHOICE%"=="5" (
    call :run_bat "INSTALL_CUSTOM_NODES.bat"
    goto menu
)
if "%CHOICE%"=="6" (
    call :run_bat "CHECK_ZEROVRAM_STUDIO_INSTALL.bat"
    goto menu
)
if "%CHOICE%"=="7" (
    call :run_bat "CHECK_GENERATION_DEPENDENCIES.bat"
    goto menu
)
if "%CHOICE%"=="8" (
    call :run_bat "START_ZEROVRAM_STUDIO.bat"
    goto menu
)
if "%CHOICE%"=="0" goto end

echo.
echo ERROR: unknown menu option.
pause
goto menu

:run_bat
set "TARGET_BAT=%~1"
echo.
if not exist "%~dp0%TARGET_BAT%" (
    echo ERROR:
    echo %TARGET_BAT% was not found.
    echo.
    pause
    exit /b 0
)

echo Running: %TARGET_BAT%
echo ------------------------------------------------------------
call "%~dp0%TARGET_BAT%"
set "RESULT=%ERRORLEVEL%"
echo ------------------------------------------------------------
echo Exit code: %RESULT%
echo.
pause
exit /b 0

:end
endlocal
exit /b 0
