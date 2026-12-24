@echo off
title Sovereign Studio - Stop
cd /d "%~dp0"

set "PY="
where python >nul 2>nul && set "PY=python"
if not defined PY if exist "C:\Python315\python.exe" set "PY=C:\Python315\python.exe"
if not defined PY (
  powershell -NoProfile -Command "Get-CimInstance Win32_Process | Where-Object { $_.Name -like 'python*' -and $_.CommandLine -like '*SovereignStudio*app.py*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }" >nul 2>nul
  echo Sovereign Studio dihentikan.
) else (
  %PY% "%~dp0stop.py"
)
ping -n 2 127.0.0.1 >nul
