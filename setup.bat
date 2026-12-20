@echo off
setlocal
cd /d "%~dp0"
title ZAICHANG Setup
echo.
echo   ZAICHANG - Complete setup (bundled runtime, no internet required)
echo.
powershell -NoProfile -ExecutionPolicy Bypass -File "scripts\setup_bundle.ps1"
set "RC=%ERRORLEVEL%"
if not "%RC%"=="0" (
  echo.
  echo Setup failed. See the messages above, or docs\INSTALL_BUNDLE.md.
)
pause
exit /b %RC%
