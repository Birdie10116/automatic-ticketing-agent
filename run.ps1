$ErrorActionPreference = "Stop"
$root = Split-Path -Parent $MyInvocation.MyCommand.Path
Set-Location $root
$python = if (Test-Path ".venv\Scripts\python.exe") {
  ".venv\Scripts\python.exe"
} elseif (Test-Path "runtime\python\python.exe") {
  "runtime\python\python.exe"
} else {
  "python"
}
$env:PYTHONUTF8 = "1"
& $python run.py
