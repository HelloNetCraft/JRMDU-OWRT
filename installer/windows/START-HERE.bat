@echo off
setlocal EnableExtensions
pushd "%~dp0"

title JRDU4311 OpenWrt Installer

if not "%~1"=="" (
    powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0install.ps1" %*
    set "RC=%ERRORLEVEL%"
    popd
    exit /b %RC%
)

:menu
cls
echo ========================================================================
echo            COMTREND / JIO JRDU4311 OPENWRT INSTALLER
echo ========================================================================
echo.
echo   [1] Install OpenWrt on JRDU4311 (Recommended - Full 10-Stage Flow)
echo   [2] Resume Interrupted Installation (Non-Destructive Stages Only)
echo   [3] Verify Already-Installed OpenWrt (Read-Only Check)
echo   [4] Dry-Run Simulation (Walk through steps without flashing)
echo   [Q] Quit
echo.
set "CHOICE="
set /p "CHOICE=Select an option [1-4, Q] (default 1): "
if "%CHOICE%"=="" set "CHOICE=1"

if /I "%CHOICE%"=="1" set "MODE_FLAG=--install" & goto run
if /I "%CHOICE%"=="2" set "MODE_FLAG=--resume" & goto run
if /I "%CHOICE%"=="3" set "MODE_FLAG=--verify-only" & goto run
if /I "%CHOICE%"=="4" set "MODE_FLAG=--dry-run" & goto run
if /I "%CHOICE%"=="Q" popd & exit /b 0
echo Invalid selection "%CHOICE%".
timeout /t 2 >nul
goto menu

:run
echo.
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -File "%~dp0install.ps1" %MODE_FLAG%
set "RC=%ERRORLEVEL%"
echo.
if %RC% EQU 0 (
    echo ========================================================================
    echo   Installer finished cleanly (exit code 0).
    echo ========================================================================
) else (
    echo ========================================================================
    echo   Installer stopped or exited with error code %RC%.
    echo   Review the log inside the "logs" folder before retrying.
    echo ========================================================================
)
echo.
pause
popd
exit /b %RC%
