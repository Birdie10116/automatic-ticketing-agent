@echo off
chcp 65001 >nul
cd /d "%~dp0"
set PYTHONUTF8=1
set "PYEXE="
if exist ".venv\Scripts\python.exe" (
  set "PYEXE=.venv\Scripts\python.exe"
) else if exist "runtime\python\python.exe" (
  set "PYEXE=runtime\python\python.exe"
)
if not defined PYEXE set "PYEXE=python"
"%PYEXE%" run.py
