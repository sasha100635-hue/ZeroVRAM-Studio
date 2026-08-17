@echo off
setlocal EnableExtensions EnableDelayedExpansion
chcp 65001 >nul
cd /d "%~dp0"

set "MODEL_TAG=hf.co/HauhauCS/Qwen3.5-4B-Uncensored-HauhauCS-Aggressive:Q4_K_M"
set "OLLAMA_HOST_VALUE=127.0.0.1:11438"
set "OLLAMA_ENDPOINT=http://127.0.0.1:11438"
set "OLLAMA_DOWNLOAD_URL=https://ollama.com/download/OllamaSetup.exe"
set "YUMIKO_CONFIG=%~dp0config\app_settings.json"

set "OLLAMA_EXE="
set "OLLAMA_VERSION=UNKNOWN"
set "OLLAMA_STATUS=FAIL"
set "MODEL_INSTALLED=NO"
set "MODEL_AVAILABLE=FAIL"
set "CONFIG_MODEL=UNKNOWN"
set "CONFIG_MATCH=FAIL"
set "FINAL_EXIT=1"

echo ============================================================
echo  ZEROVRAM STUDIO — OLLAMA + QWEN 3.5 INSTALLER
echo ============================================================
echo.
echo MODEL: %MODEL_TAG%
echo ENDPOINT: %OLLAMA_ENDPOINT%
echo.

call :find_ollama

if defined OLLAMA_EXE (
    echo OLLAMA: FOUND
    echo PATH: !OLLAMA_EXE!
) else (
    echo OLLAMA: NOT FOUND
    echo.
    echo Downloading the official Ollama installer:
    echo %OLLAMA_DOWNLOAD_URL%

    set "OLLAMA_INSTALLER=%TEMP%\OllamaSetup_ZeroVRAMStudio_%RANDOM%_%RANDOM%.exe"
    set "OLLAMA_INSTALLER_ENV=!OLLAMA_INSTALLER!"

    powershell.exe -NoProfile -ExecutionPolicy Bypass -Command ^
      "$ErrorActionPreference='Stop';" ^
      "Invoke-WebRequest -UseBasicParsing -Uri '%OLLAMA_DOWNLOAD_URL%' -OutFile $env:OLLAMA_INSTALLER_ENV;" ^
      "if ((Get-Item -LiteralPath $env:OLLAMA_INSTALLER_ENV).Length -le 0) { throw 'Downloaded installer is empty.' }"

    if errorlevel 1 (
        echo.
        echo ERROR: failed to download the official Ollama installer.
        goto report
    )

    powershell.exe -NoProfile -ExecutionPolicy Bypass -Command ^
      "$signature=Get-AuthenticodeSignature -LiteralPath $env:OLLAMA_INSTALLER_ENV;" ^
      "Write-Host ('AUTHENTICODE: ' + $signature.Status);" ^
      "if ($signature.Status -ne 'Valid') { exit 1 }"

    if errorlevel 1 (
        echo.
        echo ERROR: the Ollama installer digital signature verification failed.
        del /q "!OLLAMA_INSTALLER!" >nul 2>&1
        goto report
    )

    echo.
    echo Starting the official Ollama installer...
    start "" /wait "!OLLAMA_INSTALLER!"
    set "INSTALL_RESULT=!ERRORLEVEL!"
    del /q "!OLLAMA_INSTALLER!" >nul 2>&1

    if not "!INSTALL_RESULT!"=="0" (
        echo.
        echo ERROR: Ollama installer exited with code !INSTALL_RESULT!.
        goto report
    )

    call :find_ollama

    if not defined OLLAMA_EXE (
        echo.
        echo ERROR: ollama.exe was not found after installation.
        goto report
    )

    echo.
    echo OLLAMA: INSTALLED
    echo PATH: !OLLAMA_EXE!
)

for /f "usebackq delims=" %%V in (`"!OLLAMA_EXE!" --version 2^>^&1`) do (
    set "OLLAMA_VERSION=%%V"
)

"!OLLAMA_EXE!" --version
if errorlevel 1 (
    echo.
    echo ERROR: ollama.exe was found, but --version failed.
    goto report
)

set "OLLAMA_STATUS=PASS"
set "OLLAMA_HOST=%OLLAMA_HOST_VALUE%"

call :check_endpoint
if errorlevel 1 (
    echo.
    echo Ollama endpoint %OLLAMA_ENDPOINT% is not running.
    echo Starting the ZeroVRAM Studio Ollama endpoint on port 11438...

    start "ZeroVRAM Studio Ollama 11438" /min "!OLLAMA_EXE!" serve
    call :wait_for_endpoint

    if errorlevel 1 (
        echo.
        echo ERROR: Ollama did not start at %OLLAMA_ENDPOINT%.
        goto report
    )
)

echo.
echo OLLAMA LIST:
"!OLLAMA_EXE!" list
if errorlevel 1 (
    echo.
    echo ERROR: ollama list failed.
    goto report
)

call :check_exact_model
if not errorlevel 1 (
    echo.
    echo QWEN: ALREADY INSTALLED
    set "MODEL_INSTALLED=YES"
    set "MODEL_AVAILABLE=PASS"
    goto configure_yumiko
)

echo.
echo The exact model is not installed.
echo Running:
echo ollama pull %MODEL_TAG%
echo.

"!OLLAMA_EXE!" pull "%MODEL_TAG%"
if errorlevel 1 (
    echo.
    echo ERROR: ollama pull failed.
    goto report
)

call :check_exact_model
if errorlevel 1 (
    echo.
    echo ERROR: the exact model tag was not found in ollama list after pull.
    goto report
)

set "MODEL_INSTALLED=YES"
set "MODEL_AVAILABLE=PASS"

:configure_yumiko
if not exist "%YUMIKO_CONFIG%" (
    echo.
    echo ERROR: ZeroVRAM Studio config was not found:
    echo %YUMIKO_CONFIG%
    goto report
)

set "YUMIKO_CONFIG_ENV=%YUMIKO_CONFIG%"
set "YUMIKO_MODEL_TAG=%MODEL_TAG%"
set "YUMIKO_ROOT_ENV=%~dp0"

powershell.exe -NoProfile -ExecutionPolicy Bypass -Command ^
  "$ErrorActionPreference='Stop';" ^
  "$path=$env:YUMIKO_CONFIG_ENV;" ^
  "$root=$env:YUMIKO_ROOT_ENV;" ^
  "$model=$env:YUMIKO_MODEL_TAG;" ^
  "$json=Get-Content -LiteralPath $path -Raw -Encoding UTF8 | ConvertFrom-Json;" ^
  "$backupRoot=Join-Path $root 'backups';" ^
  "$stamp=Get-Date -Format 'yyyyMMdd_HHmmss';" ^
  "$backupDir=Join-Path $backupRoot ('ollama_qwen_before_' + $stamp);" ^
  "New-Item -ItemType Directory -Path $backupDir -Force | Out-Null;" ^
  "Copy-Item -LiteralPath $path -Destination (Join-Path $backupDir 'app_settings.json') -Force;" ^
  "$json.selected_model=$model;" ^
  "$temp=$path + '.ollama_qwen.tmp';" ^
  "$utf8=New-Object System.Text.UTF8Encoding($false);" ^
  "$text=$json | ConvertTo-Json -Depth 100;" ^
  "[System.IO.File]::WriteAllText($temp,$text + [Environment]::NewLine,$utf8);" ^
  "Move-Item -LiteralPath $temp -Destination $path -Force;" ^
  "Write-Host ('CONFIG BACKUP: ' + $backupDir)"

if errorlevel 1 (
    echo.
    echo ERROR: failed to set selected_model safely in the ZeroVRAM Studio config.
    goto report
)

for /f "usebackq delims=" %%M in (`powershell.exe -NoProfile -Command ^
  "$j=Get-Content -LiteralPath $env:YUMIKO_CONFIG_ENV -Raw -Encoding UTF8 | ConvertFrom-Json; [string]$j.selected_model"`) do (
    set "CONFIG_MODEL=%%M"
)

if "!CONFIG_MODEL!"=="%MODEL_TAG%" (
    set "CONFIG_MATCH=PASS"
    set "FINAL_EXIT=0"
) else (
    set "CONFIG_MATCH=FAIL"
    set "FINAL_EXIT=1"
)

:report
echo.
echo ============================================================
echo  FINAL CHECK
echo ============================================================
echo.
echo OLLAMA:
echo !OLLAMA_STATUS!
echo.
echo OLLAMA VERSION:
echo !OLLAMA_VERSION!
echo.
echo OLLAMA PATH:
if defined OLLAMA_EXE (
    echo !OLLAMA_EXE!
) else (
    echo NOT FOUND
)
echo.
echo MODEL:
echo %MODEL_TAG%
echo.
echo MODEL INSTALLED:
echo !MODEL_INSTALLED!
echo.
echo MODEL AVAILABLE:
echo !MODEL_AVAILABLE!
echo.
echo ZEROVRAM STUDIO CONFIG MODEL:
echo !CONFIG_MODEL!
echo.
echo MATCH:
echo !CONFIG_MATCH!
echo.
echo ============================================================

if not "!FINAL_EXIT!"=="0" (
    echo.
    echo Installation or verification failed.
)

endlocal & exit /b %FINAL_EXIT%

:find_ollama
set "OLLAMA_EXE="

for /f "delims=" %%P in ('where.exe ollama.exe 2^>nul') do (
    if not defined OLLAMA_EXE set "OLLAMA_EXE=%%P"
)

if not defined OLLAMA_EXE (
    if exist "%LOCALAPPDATA%\Programs\Ollama\ollama.exe" (
        set "OLLAMA_EXE=%LOCALAPPDATA%\Programs\Ollama\ollama.exe"
    )
)

if not defined OLLAMA_EXE (
    if exist "%ProgramFiles%\Ollama\ollama.exe" (
        set "OLLAMA_EXE=%ProgramFiles%\Ollama\ollama.exe"
    )
)

exit /b 0

:check_endpoint
powershell.exe -NoProfile -ExecutionPolicy Bypass -Command ^
  "try { $null=Invoke-RestMethod -Uri '%OLLAMA_ENDPOINT%/api/tags' -TimeoutSec 3; exit 0 } catch { exit 1 }"
exit /b %ERRORLEVEL%

:wait_for_endpoint
for /l %%I in (1,1,30) do (
    call :check_endpoint
    if not errorlevel 1 exit /b 0
    timeout /t 1 /nobreak >nul
)
exit /b 1

:check_exact_model
set "MODEL_FOUND=0"

for /f "skip=1 tokens=1" %%M in ('"!OLLAMA_EXE!" list 2^>nul') do (
    if "%%M"=="%MODEL_TAG%" set "MODEL_FOUND=1"
)

if "!MODEL_FOUND!"=="1" exit /b 0
exit /b 1
