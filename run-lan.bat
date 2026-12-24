@echo off
title Sovereign Studio - Local Wi-Fi
cd /d "%~dp0"

set "SOVEREIGN_STUDIO_LAN=1"
set "SOVEREIGN_STUDIO_HOST=0.0.0.0"
set "SOVEREIGN_STUDIO_AUTH_REQUIRED=1"
set "DATABASE_URL=sqlite:///%~dp0data\lan-auth.sqlite"

where python >nul 2>nul
if errorlevel 1 (
  echo Python tidak ditemukan. Pasang Python 3.10+ lalu jalankan: pip install -r requirements.txt
  pause
  exit /b 1
)

python "%~dp0app.py"
if errorlevel 1 pause
