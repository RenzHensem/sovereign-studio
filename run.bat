@echo off
title Sovereign Studio
cd /d "%~dp0"

set "PY="
where pythonw >nul 2>nul && set "PY=pythonw"
if not defined PY if exist "C:\Python315\pythonw.exe" set "PY=C:\Python315\pythonw.exe"
if not defined PY where python >nul 2>nul && set "PY=python"
if not defined PY (
  echo Python tidak ditemukan. Pasang Python 3.10+ lalu jalankan: pip install -r requirements.txt
  pause
  exit /b 1
)

start "" %PY% "%~dp0app.py"
echo Sovereign Studio sedang dijalankan. Jendela aplikasi akan terbuka otomatis.
ping -n 4 127.0.0.1 >nul
exit /b 0
